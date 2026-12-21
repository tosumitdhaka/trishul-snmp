"""SNMPv3 USM (User-based Security Model) implementation."""

from __future__ import annotations

import hashlib
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from trishul_snmp.errors import ProtocolError
from trishul_snmp.security.usm_crypto import (
    _AUTH_LOCALIZED_KEY_LENGTHS,
    _AUTH_TAG_LENGTHS,
    _MAX_ENGINE_TIME,
    AuthProtocol,
    PrivProtocol,
    _AuthSpec,
    _ber_extent,
    _import_3des_algorithm,
    _require_cryptography,
    compute_auth_tag,
    decrypt_3des_ede,
    decrypt_aes_cfb,
    encrypt_3des_ede,
    encrypt_aes_cfb,
    get_auth_spec,
    get_priv_key_length,
    raise_des_unsupported,
    verify_auth_tag,
)
from trishul_snmp.security.usm_keys import (
    _KEY_CACHE_CAPACITY,
    _localize_key,
    _localize_key_rfc3414,
    _LocalizedKeyCache,
    _password_to_ku,
    derive_priv_key_3des,
    derive_priv_key_blumenthal,
    extend_localized_key,
)
from trishul_snmp.wire.pdu import Pdu, PduType
from trishul_snmp.wire.v3message import (
    MSG_FLAG_AUTH,
    MSG_FLAG_PRIV,
    MSG_FLAG_REPORTABLE,
    UsmParams,
    V3MessageView,
    decode_scoped_pdu,
    decode_v3_message,
    encode_scoped_pdu,
    encode_v3_message,
    encode_v3_message_with_auth_offset,
)

if TYPE_CHECKING:
    from trishul_snmp.transport.dispatcher import RequestDispatcher

__all__ = [
    "_AUTH_LOCALIZED_KEY_LENGTHS",
    "_AUTH_TAG_LENGTHS",
    "_KEY_CACHE_CAPACITY",
    "AuthProtocol",
    "PrivProtocol",
    "UsmLocalEngine",
    "UsmModel",
    "UsmUser",
    "_AuthSpec",
    "_LocalizedKeyCache",
    "_ber_extent",
    "_clamp_engine_time",
    "_import_3des_algorithm",
    "_localize_key",
    "_localize_key_rfc3414",
    "_password_to_ku",
    "_require_cryptography",
]

# usmStatsNotInTimeWindows.0 (RFC 3414 §5.2.3)
_USM_STATS_NOT_IN_TIME_WINDOWS_OID: tuple[int, ...] = (1, 3, 6, 1, 6, 3, 15, 1, 1, 2, 0)
_TIME_WINDOW_SECONDS = 150


def _clamp_engine_time(value: int) -> int:
    """Clamp an advanced engineTime to the 32-bit counter range.

    RFC 3414 defines engineTime as a 32-bit counter, but the BER INTEGER used
    on the wire is signed, so the representable maximum is ``2**31 - 1``.
    Callers are responsible for persisting engineBoots across restarts so the
    (boots, time) pair never needs to wrap mid-session.
    """
    if value < 0:
        return 0
    if value > _MAX_ENGINE_TIME:
        return _MAX_ENGINE_TIME
    return value


@dataclass(frozen=True, slots=True)
class UsmLocalEngine:
    """Explicit sender-authoritative engine state for outbound SNMPv3 traps.

    ``engine_time`` is the engineTime at the moment the state is supplied;
    senders advance it with a monotonic clock so repeated messages stay inside
    the receiver's ±150 s acceptance window. RFC 3414 defines engineTime as a
    32-bit counter that must not wrap mid-session; callers are responsible for
    persisting ``engine_boots`` across restarts.
    """

    engine_id: bytes
    engine_boots: int
    engine_time: int

    def __post_init__(self) -> None:
        if not 0 <= self.engine_boots <= _MAX_ENGINE_TIME:
            raise ProtocolError(
                f"engine_boots {self.engine_boots} must be between 0 and {_MAX_ENGINE_TIME}"
            )
        if not 0 <= self.engine_time <= _MAX_ENGINE_TIME:
            raise ProtocolError(
                f"engine_time {self.engine_time} must be between 0 and {_MAX_ENGINE_TIME}"
            )


@dataclass(frozen=True, slots=True)
class UsmUser:
    """USM credentials for a single user.

    *auth_key* is normally a passphrase; the RFC 3414 password-to-key
    derivation runs at message time.  Set *auth_key_localized=True* to
    skip derivation and use the key bytes directly (e.g. when supplying
    an already-localized key from an external credential store).

    Raises :class:`ProtocolError` at construction when a non-NONE auth or
    priv protocol is configured without key material, when a localized
    auth key is not the protocol's digest length, when privacy is enabled
    without authentication (``noAuthPriv``), or when unimplemented
    :attr:`PrivProtocol.DES` is requested.
    """

    username: str
    auth_protocol: AuthProtocol = AuthProtocol.NONE
    auth_key: bytes = field(default=b"", repr=False)
    auth_key_localized: bool = False
    priv_protocol: PrivProtocol = PrivProtocol.NONE
    priv_key: bytes = field(default=b"", repr=False)

    def __post_init__(self) -> None:
        if self.priv_protocol is not PrivProtocol.NONE and self.auth_protocol is AuthProtocol.NONE:
            raise ProtocolError("SNMPv3 privacy requires authentication (noAuthPriv is forbidden)")
        if self.priv_protocol is PrivProtocol.DES:
            raise_des_unsupported()
        if self.auth_protocol is not AuthProtocol.NONE and not self.auth_key:
            raise ProtocolError(
                f"auth_key: empty/missing key with auth_protocol={self.auth_protocol.name}; "
                f"supply a passphrase or a {_AUTH_LOCALIZED_KEY_LENGTHS[self.auth_protocol]}-octet "
                "localized key"
            )
        if self.auth_protocol is not AuthProtocol.NONE and self.auth_key_localized:
            required = _AUTH_LOCALIZED_KEY_LENGTHS[self.auth_protocol]
            if len(self.auth_key) != required:
                raise ProtocolError(
                    f"auth_key: localized key must be {required} octets for "
                    f"auth_protocol={self.auth_protocol.name}, got {len(self.auth_key)}"
                )
        if self.priv_protocol is not PrivProtocol.NONE and not self.priv_key:
            raise ProtocolError(
                f"priv_key: empty/missing key with priv_protocol={self.priv_protocol.name}; "
                "supply a passphrase"
            )


@dataclass
class UsmModel:
    """SNMPv3 USM SecurityModel.

    Stateful: caches engine_id / engine_boots / engine_time after discovery.
    ``wrap_pdu`` / ``unwrap_message`` are synchronous.
    ``prepare(dispatcher)`` is async (duck-typed, not in SecurityModel protocol)
    and performs engine discovery via a single RFC 3414 probe.
    """

    user: UsmUser
    context_name: bytes = b""
    local_engine: UsmLocalEngine | None = None
    ku_cache: _LocalizedKeyCache | None = field(default=None, repr=False)

    # peer engine state — populated by prepare()
    _peer_engine_id: bytes = field(default=b"", init=False, repr=False)
    _peer_engine_boots: int = field(default=0, init=False, repr=False)
    _peer_engine_time: int = field(default=0, init=False, repr=False)
    _msg_id_counter: int = field(default=0, init=False, repr=False)
    _username_bytes: bytes = field(default=b"", init=False, repr=False)

    # RFC 3414 §2.6 KDF caches — see _ku() / _localize_key().
    _ku_cache: _LocalizedKeyCache = field(
        default_factory=_LocalizedKeyCache, init=False, repr=False
    )
    _localized_cache: _LocalizedKeyCache = field(
        default_factory=_LocalizedKeyCache, init=False, repr=False
    )
    _localized_priv_cache: _LocalizedKeyCache = field(
        default_factory=_LocalizedKeyCache, init=False, repr=False
    )
    _monotonic_ref: float | None = field(default=None, init=False, repr=False)
    _local_engine_monotonic_ref: float | None = field(default=None, init=False, repr=False)
    _last_cbc_salt_first_octet: int | None = field(default=None, init=False, repr=False)
    _engine_recovery_needed: bool = field(default=False, init=False, repr=False)
    _engine_recovery_epoch: int = field(default=0, init=False, repr=False)

    def __post_init__(self) -> None:
        self._username_bytes = self.user.username.encode()
        if self.ku_cache is not None:
            self._ku_cache = self.ku_cache
        if self.local_engine is not None:
            self._local_engine_monotonic_ref = time.monotonic()

    def _next_msg_id(self) -> int:
        """Return the next msgID in 1..2147483647 (RFC 3412 §6)."""
        self._msg_id_counter = (self._msg_id_counter % _MAX_ENGINE_TIME) + 1
        return self._msg_id_counter

    # ── SecurityModel protocol ────────────────────────────────────────────

    def wrap_pdu(self, pdu: Pdu) -> bytes:
        """Encode a PDU into an SNMPv3 USM message."""
        engine = self._select_outbound_engine(pdu.pdu_type)
        flags = self._msg_flags(pdu.pdu_type)
        msg_id = self._next_msg_id()

        scoped_bytes = encode_scoped_pdu(engine.engine_id, self.context_name, pdu)

        if self.user.priv_protocol is not PrivProtocol.NONE:
            _require_cryptography()
            priv_params, scoped_bytes = self._encrypt_scoped_pdu(scoped_bytes, engine)
        else:
            priv_params = b""

        auth_params = b"\x00" * self._auth_tag_len() if self._auth_enabled() else b""

        usm = UsmParams(
            engine_id=engine.engine_id,
            engine_boots=engine.engine_boots,
            engine_time=engine.engine_time,
            username=self._username_bytes,
            auth_params=auth_params,
            priv_params=priv_params,
        )
        if self._auth_enabled():
            buf, auth_offset = encode_v3_message_with_auth_offset(
                msg_id=msg_id,
                msg_max_size=65507,
                flags=flags,
                usm_params=usm,
                msg_data_bytes=scoped_bytes,
            )
            tag = self._compute_auth_tag(buf, engine.engine_id)
            buf[auth_offset : auth_offset + len(tag)] = tag
            return bytes(buf)

        return encode_v3_message(
            msg_id=msg_id,
            msg_max_size=65507,
            flags=flags,
            usm_params=usm,
            msg_data_bytes=scoped_bytes,
        )

    def unwrap_message(self, data: bytes, *, _view: V3MessageView | None = None) -> Pdu | None:
        """Decode and authenticate an inbound SNMPv3 USM message.

        Returns ``None`` for messages that belong to a different user or
        engine, or for handled REPORT PDUs. Raises :class:`AuthenticationError`
        on HMAC failure and :class:`ProtocolError` on security-level downgrade
        or RFC 3414 §3.2.7 timeliness/boot-latch violations.
        """
        if _view is not None:
            view = _view
        else:
            try:
                view = decode_v3_message(data)
            except ProtocolError:
                return None

        if view.usm_params.username != self._username_bytes:
            return None

        if self._peer_engine_id and view.usm_params.engine_id != self._peer_engine_id:
            return None

        auth_flag, priv_flag = self._validate_inbound_flags(view)
        priv_enabled = self.user.priv_protocol is not PrivProtocol.NONE

        if self._auth_enabled():
            self._verify_auth(
                data,
                view.auth_params_offset,
                view.usm_params.auth_params,
                view.usm_params.engine_id,
            )

        msg_data = self._extract_scoped_pdu_bytes(view, priv_flag=priv_flag)

        try:
            _engine_id, _ctx, pdu = decode_scoped_pdu(msg_data)
        except ProtocolError:
            return None

        if priv_enabled and not priv_flag and not (auth_flag and pdu.pdu_type is PduType.REPORT):
            # RFC 3414 §3.2.7: allow cleartext payloads ONLY for authenticated REPORTs.
            raise ProtocolError("Unencrypted non-REPORT PDU rejected for authPriv user")

        if pdu.pdu_type is PduType.REPORT:
            self._handle_inbound_report(pdu, view)
            return None

        if self._auth_enabled():
            self._check_response_timeliness(view.usm_params)

        return pdu

    def _validate_inbound_flags(self, view: V3MessageView) -> tuple[bool, bool]:
        flags = view.msg_flags[0]
        auth_flag = bool(flags & MSG_FLAG_AUTH)
        priv_flag = bool(flags & MSG_FLAG_PRIV)

        if not auth_flag and view.usm_params.auth_params:
            raise ProtocolError("Non-empty auth_params with MSG_FLAG_AUTH clear")
        if not priv_flag and view.usm_params.priv_params:
            raise ProtocolError("Non-empty priv_params with MSG_FLAG_PRIV clear")

        if auth_flag != self._auth_enabled():
            raise ProtocolError(
                "USM authentication flag mismatch: "
                f"expected auth={self._auth_enabled()}, received auth={auth_flag}"
            )
        return auth_flag, priv_flag

    def _extract_scoped_pdu_bytes(self, view: V3MessageView, *, priv_flag: bool) -> bytes:
        if not priv_flag:
            return view.msg_data_bytes
        if self.user.priv_protocol is PrivProtocol.NONE:
            raise ProtocolError("Encrypted PDU received for non-privacy user")
        _require_cryptography()
        return self._decrypt_scoped_pdu(
            view.msg_data_bytes,
            view.usm_params.priv_params,
            view.usm_params.engine_id,
            view.usm_params.engine_boots,
            view.usm_params.engine_time,
        )

    # ── engine discovery ──────────────────────────────────────────────────

    async def prepare(self, dispatcher: RequestDispatcher) -> None:
        """Perform RFC 3414 engine discovery and cache engine parameters."""
        probe = self._build_discovery_probe()
        expected_msg_id = self._msg_id_counter
        response_data = await dispatcher.send_raw_and_receive(probe)
        self._parse_discovery_response(response_data, expected_msg_id=expected_msg_id)

    # ── compatibility aliases / engine selection ─────────────────────────

    @property
    def _engine_id(self) -> bytes:
        return self._peer_engine_id

    @_engine_id.setter
    def _engine_id(self, value: bytes) -> None:
        self._peer_engine_id = value

    @property
    def _engine_boots(self) -> int:
        return self._peer_engine_boots

    @_engine_boots.setter
    def _engine_boots(self, value: int) -> None:
        self._peer_engine_boots = value

    @property
    def _engine_time(self) -> int:
        return self._peer_engine_time

    @_engine_time.setter
    def _engine_time(self, value: int) -> None:
        self._peer_engine_time = value

    @property
    def peer_engine_discovered(self) -> bool:
        """Whether peer engine discovery has populated authoritative peer state."""
        return bool(self._peer_engine_id)

    @property
    def engine_recovery_needed(self) -> bool:
        """Whether a usmStatsNotInTimeWindows REPORT awaits a client-side retry."""
        return self._engine_recovery_needed

    @property
    def engine_recovery_epoch(self) -> int:
        """Monotonic count of adopted usmStatsNotInTimeWindows REPORT recoveries."""
        return self._engine_recovery_epoch

    def clear_engine_recovery(self) -> None:
        """Acknowledge engine recovery; subsequent wraps use the adopted state."""
        self._engine_recovery_needed = False

    def _select_outbound_engine(self, pdu_type: PduType) -> UsmLocalEngine:
        if pdu_type is PduType.SNMPV2_TRAP:
            if self.local_engine is None:
                raise ProtocolError(
                    "SNMPv3 traps require local_engine authoritative state "
                    "(engine_id, engine_boots, engine_time)"
                )
            return self._advance_local_engine(self.local_engine)
        return UsmLocalEngine(
            engine_id=self._peer_engine_id,
            engine_boots=self._peer_engine_boots,
            engine_time=self._current_engine_time(),
        )

    def _advance_local_engine(self, engine: UsmLocalEngine) -> UsmLocalEngine:
        """Return *engine* with engineTime advanced by the elapsed monotonic time."""
        anchor = self._local_engine_monotonic_ref
        if anchor is None:
            anchor = time.monotonic()
            self._local_engine_monotonic_ref = anchor
        elapsed = int(time.monotonic() - anchor)
        return UsmLocalEngine(
            engine_id=engine.engine_id,
            engine_boots=engine.engine_boots,
            engine_time=_clamp_engine_time(engine.engine_time + elapsed),
        )

    def _current_engine_time(self) -> int:
        """Peer engine time now: discovery value plus elapsed monotonic time."""
        if self._monotonic_ref is None:
            return self._peer_engine_time
        elapsed = int(time.monotonic() - self._monotonic_ref)
        return _clamp_engine_time(self._peer_engine_time + elapsed)

    # ── RFC 3414 key derivation ───────────────────────────────────────────

    def _ku(self, password: bytes) -> bytes:
        """RFC 3414 §2.6 step 1: engine-independent user key Ku, cached."""
        cache_key = (self.user.auth_protocol, password)
        cached = self._ku_cache.get(cache_key)
        if cached is not None:
            return cached
        ku = self._password_to_ku(password)
        self._ku_cache.set(cache_key, ku)
        return ku

    def _password_to_ku(self, password: bytes) -> bytes:
        """RFC 3414 §2.6 step 1 without caching: hash *password* padded to 1 MiB."""
        return _password_to_ku(password, self.user.auth_protocol)

    def _localize_key(self, password: bytes, engine_id: bytes) -> bytes:
        """Derive a localised key from a passphrase per RFC 3414 §2.6."""
        if self.user.auth_protocol is AuthProtocol.NONE:
            raise ProtocolError("Cannot localize key without an auth protocol")
        cache_key = (engine_id, password)
        cached = self._localized_cache.get(cache_key)
        if cached is not None:
            return cached
        ku = self._ku(password)
        localized = _localize_key(ku, engine_id, self.user.auth_protocol)
        self._localized_cache.set(cache_key, localized)
        return localized

    def _msg_flags(self, pdu_type: PduType) -> int:
        _unconfirmed = {PduType.SNMPV2_TRAP, PduType.RESPONSE, PduType.REPORT}
        flags = 0 if pdu_type in _unconfirmed else MSG_FLAG_REPORTABLE
        if self._auth_enabled():
            flags |= MSG_FLAG_AUTH
        if self.user.priv_protocol is not PrivProtocol.NONE:
            flags |= MSG_FLAG_PRIV
        return flags

    # ── auth helpers ──────────────────────────────────────────────────────

    def _auth_enabled(self) -> bool:
        return self.user.auth_protocol is not AuthProtocol.NONE

    def _auth_tag_len(self) -> int:
        """Truncated HMAC tag length for the configured auth protocol (RFC 7860 §3.1)."""
        return get_auth_spec(self.user.auth_protocol).tag_len

    def _hash_engine(self) -> Callable[[bytes], hashlib._Hash]:
        """Return the hashlib constructor for the configured auth protocol."""
        return get_auth_spec(self.user.auth_protocol).hash_fn

    def _hmac_key(self, engine_id: bytes | None = None) -> bytes:
        """Return the localised HMAC key."""
        if not self.user.auth_key:
            return b""
        if self.user.auth_key_localized:
            return self.user.auth_key
        selected_engine_id = self._peer_engine_id if engine_id is None else engine_id
        return self._localize_key(self.user.auth_key, selected_engine_id)

    def _compute_auth_tag(self, msg: bytes | bytearray, engine_id: bytes | None = None) -> bytes:
        """Compute the per-protocol truncated HMAC over *msg* using the localised auth key."""
        return compute_auth_tag(self.user.auth_protocol, self._hmac_key(engine_id), msg)

    def _stamp_auth(self, raw: bytes, engine_id: bytes | None = None) -> bytes:
        """Replace the zero auth_params placeholder with the real HMAC tag."""
        tag = self._compute_auth_tag(raw, engine_id)
        view = decode_v3_message(raw)
        offset = view.auth_params_offset
        tag_len = self._auth_tag_len()
        return raw[:offset] + tag + raw[offset + tag_len :]

    def _verify_auth(
        self,
        raw: bytes,
        auth_params_offset: int,
        received_tag: bytes,
        engine_id: bytes,
    ) -> None:
        """Verify the per-protocol auth tag; raise AuthenticationError on mismatch."""
        verify_auth_tag(
            self.user.auth_protocol,
            self._hmac_key(engine_id),
            raw,
            auth_params_offset,
            received_tag,
        )

    # ── priv helpers ─────────────────────────────────────────────────────

    def _encrypt_scoped_pdu(
        self, scoped_bytes: bytes, engine: UsmLocalEngine
    ) -> tuple[bytes, bytes]:
        """Encrypt a ScopedPDU. Returns (priv_params, encrypted_msg_data_bytes)."""
        _require_cryptography()
        proto = self.user.priv_protocol
        if proto is PrivProtocol.AES128:
            return self._encrypt_aes128(
                scoped_bytes,
                engine.engine_id,
                engine.engine_boots,
                engine.engine_time,
            )
        if proto in {PrivProtocol.AES192, PrivProtocol.AES256}:
            return self._encrypt_aes_cfb(
                self._priv_key_length(),
                scoped_bytes,
                engine.engine_id,
                engine.engine_boots,
                engine.engine_time,
            )
        if proto is PrivProtocol.THREEDES_EDE:
            return self._encrypt_3des_ede(scoped_bytes, engine.engine_id)
        if proto is PrivProtocol.DES:
            return self._encrypt_des(scoped_bytes)
        raise ProtocolError(f"Unsupported priv protocol: {proto}")

    def _decrypt_scoped_pdu(
        self,
        msg_data: bytes,
        priv_params: bytes,
        engine_id: bytes,
        msg_engine_boots: int,
        msg_engine_time: int,
    ) -> bytes:
        """Decrypt an encryptedPDU. Returns plain ScopedPDU bytes."""
        _require_cryptography()
        proto = self.user.priv_protocol
        if proto is PrivProtocol.AES128:
            return self._decrypt_aes128(
                msg_data, priv_params, engine_id, msg_engine_boots, msg_engine_time
            )
        if proto in {PrivProtocol.AES192, PrivProtocol.AES256}:
            return self._decrypt_aes_cfb(
                self._priv_key_length(),
                msg_data,
                priv_params,
                engine_id,
                msg_engine_boots,
                msg_engine_time,
            )
        if proto is PrivProtocol.THREEDES_EDE:
            return self._decrypt_3des_ede(msg_data, priv_params, engine_id)
        if proto is PrivProtocol.DES:
            return self._decrypt_des(msg_data, priv_params)
        raise ProtocolError(f"Unsupported priv protocol: {proto}")

    def _encrypt_aes128(
        self,
        plaintext: bytes,
        engine_id: bytes,
        engine_boots: int,
        engine_time: int,
    ) -> tuple[bytes, bytes]:
        return self._encrypt_aes_cfb(16, plaintext, engine_id, engine_boots, engine_time)

    def _encrypt_aes_cfb(
        self,
        key_length: int,
        plaintext: bytes,
        engine_id: bytes,
        engine_boots: int,
        engine_time: int,
    ) -> tuple[bytes, bytes]:
        return encrypt_aes_cfb(
            self._priv_key(engine_id), key_length, plaintext, engine_boots, engine_time
        )

    def _decrypt_aes128(
        self,
        msg_data: bytes,
        priv_params: bytes,
        engine_id: bytes,
        msg_engine_boots: int,
        msg_engine_time: int,
    ) -> bytes:
        return self._decrypt_aes_cfb(
            16, msg_data, priv_params, engine_id, msg_engine_boots, msg_engine_time
        )

    def _decrypt_aes_cfb(
        self,
        key_length: int,
        msg_data: bytes,
        priv_params: bytes,
        engine_id: bytes,
        msg_engine_boots: int,
        msg_engine_time: int,
    ) -> bytes:
        return decrypt_aes_cfb(
            self._priv_key(engine_id),
            key_length,
            msg_data,
            priv_params,
            msg_engine_boots,
            msg_engine_time,
        )

    def _encrypt_3des_ede(self, plaintext: bytes, engine_id: bytes) -> tuple[bytes, bytes]:
        return encrypt_3des_ede(self._priv_key(engine_id), plaintext, self._fresh_cbc_salt())

    def _decrypt_3des_ede(self, msg_data: bytes, priv_params: bytes, engine_id: bytes) -> bytes:
        return decrypt_3des_ede(self._priv_key(engine_id), msg_data, priv_params)

    def _priv_key_aes128(self, engine_id: bytes) -> bytes:
        return self._priv_key(engine_id)

    def _priv_key(self, engine_id: bytes) -> bytes:
        """Localized privacy key for the configured protocol, at its full key length."""
        if not self.user.priv_key:
            raise ProtocolError(f"{self.user.priv_protocol.name} privacy requires a priv_key")
        if self.user.priv_protocol in {PrivProtocol.AES192, PrivProtocol.AES256}:
            return self._localize_priv_key_blumenthal(self.user.priv_key, engine_id)
        if self.user.priv_protocol is PrivProtocol.THREEDES_EDE:
            return self._localize_priv_key_3des(self.user.priv_key, engine_id)
        return self._localize_priv_key(self.user.priv_key, engine_id)[:16]

    def _localize_priv_key(self, password: bytes, engine_id: bytes) -> bytes:
        if self.user.auth_protocol is AuthProtocol.NONE:
            raise ProtocolError("Cannot derive priv key without an auth protocol")
        return self._localize_key(password, engine_id)

    def _priv_key_length(self) -> int:
        return get_priv_key_length(self.user.priv_protocol)

    def _extend_localized_key(self, key: bytes, length: int) -> bytes:
        return extend_localized_key(key, length, self.user.auth_protocol)

    def _localize_priv_key_blumenthal(self, password: bytes, engine_id: bytes) -> bytes:
        if self.user.auth_protocol is AuthProtocol.NONE:
            raise ProtocolError("Cannot derive priv key without an auth protocol")
        cache_key = (self.user.priv_protocol, engine_id, password)
        cached = self._localized_priv_cache.get(cache_key)
        if cached is not None:
            return cached
        kul = self._localize_key(password, engine_id)
        key = derive_priv_key_blumenthal(kul, self.user.priv_protocol, self.user.auth_protocol)
        self._localized_priv_cache.set(cache_key, key)
        return key

    def _localize_priv_key_3des(self, password: bytes, engine_id: bytes) -> bytes:
        if self.user.auth_protocol is AuthProtocol.NONE:
            raise ProtocolError("Cannot derive priv key without an auth protocol")
        cache_key = (self.user.priv_protocol, engine_id, password)
        cached = self._localized_priv_cache.get(cache_key)
        if cached is not None:
            return cached
        kul = self._localize_key(password, engine_id)
        key = derive_priv_key_3des(
            kul,
            engine_id,
            self.user.auth_protocol,
            password_to_ku=self._password_to_ku,
        )
        self._localized_priv_cache.set(cache_key, key)
        return key

    def _fresh_cbc_salt(self) -> bytes:
        salt = os.urandom(8)
        last = self._last_cbc_salt_first_octet
        if last is not None and salt[0] == last:
            salt = bytes([salt[0] ^ 0x01]) + salt[1:]
        self._last_cbc_salt_first_octet = salt[0]
        return salt

    def _encrypt_des(self, plaintext: bytes) -> tuple[bytes, bytes]:
        raise_des_unsupported()

    def _decrypt_des(self, ciphertext: bytes, priv_params: bytes) -> bytes:
        raise_des_unsupported()

    # ── discovery helpers ─────────────────────────────────────────────────

    def _build_discovery_probe(self) -> bytes:
        """Build a standard RFC 3414 empty-varbind noAuthNoPriv discovery probe."""
        msg_id = self._next_msg_id()
        pdu = Pdu(
            pdu_type=PduType.GET,
            request_id=msg_id,
            error_status=0,
            error_index=0,
            varbinds=(),
        )
        scoped_bytes = encode_scoped_pdu(b"", b"", pdu)
        usm = UsmParams(
            engine_id=b"",
            engine_boots=0,
            engine_time=0,
            username=b"",
            auth_params=b"",
            priv_params=b"",
        )
        return encode_v3_message(
            msg_id=msg_id,
            msg_max_size=65507,
            flags=MSG_FLAG_REPORTABLE,
            usm_params=usm,
            msg_data_bytes=scoped_bytes,
        )

    def _parse_discovery_response(
        self,
        data: bytes,
        *,
        expected_msg_id: int | None = None,
    ) -> None:
        """Parse a discovery REPORT and cache engine parameters."""
        try:
            view = decode_v3_message(data)
        except ProtocolError as exc:
            raise ProtocolError(f"Engine discovery: invalid response: {exc}") from exc

        if expected_msg_id is not None and view.msg_id != expected_msg_id:
            raise ProtocolError(
                f"Engine discovery: msgID mismatch (expected {expected_msg_id}, got {view.msg_id})"
            )

        if view.msg_flags[0] & MSG_FLAG_PRIV:
            raise ProtocolError("Engine discovery: REPORT cannot be encrypted")

        try:
            _engine_id, _ctx, pdu = decode_scoped_pdu(view.msg_data_bytes)
        except ProtocolError as exc:
            raise ProtocolError(f"Engine discovery: cannot decode ScopedPDU: {exc}") from exc

        if pdu.pdu_type is not PduType.REPORT:
            raise ProtocolError(
                f"Engine discovery: expected REPORT PDU (0x{int(PduType.REPORT):02x}), "
                f"found 0x{int(pdu.pdu_type):02x}"
            )

        p = view.usm_params
        if not p.engine_id:
            raise ProtocolError("Engine discovery: REPORT contained empty engineID")
        if len(p.engine_id) > 32:
            raise ProtocolError(
                f"Engine discovery: engineID length {len(p.engine_id)} exceeds RFC 3411 max of 32"
            )
        self._adopt_engine_state(p.engine_id, p.engine_boots, p.engine_time)

    # ── engine-state adoption and report handling ──────────────────────────

    def _adopt_engine_state(self, engine_id: bytes, boots: int, engine_time: int) -> None:
        """Record authoritative peer engine state and reset the time base."""
        if engine_id != self._peer_engine_id or boots != self._peer_engine_boots:
            self._localized_cache.clear()
            self._localized_priv_cache.clear()
        self._peer_engine_id = engine_id
        self._peer_engine_boots = boots
        self._peer_engine_time = engine_time
        self._monotonic_ref = time.monotonic()

    def _check_response_timeliness(self, params: UsmParams) -> None:
        """Enforce RFC 3414 §3.2.7(b) non-authoritative timeliness and monotonic advance."""
        if params.engine_boots >= _MAX_ENGINE_TIME or self._peer_engine_boots >= _MAX_ENGINE_TIME:
            raise ProtocolError("USM authoritative engineBoots is latched at 2147483647")
        if not self._peer_engine_id:
            return
        local_boots = self._peer_engine_boots
        local_time = self._current_engine_time()
        if params.engine_boots < local_boots:
            raise ProtocolError(
                f"USM response engineBoots {params.engine_boots} is behind {local_boots}"
            )
        if params.engine_boots == local_boots:
            if params.engine_time > local_time:
                self._peer_engine_time = params.engine_time
                self._monotonic_ref = time.monotonic()
                return
            if local_time - params.engine_time > _TIME_WINDOW_SECONDS:
                raise ProtocolError(
                    f"USM response engineTime {params.engine_time} is outside "
                    f"{_TIME_WINDOW_SECONDS}s window behind {local_time}"
                )
            return
        # Authenticated response with higher engineBoots: peer rebooted, advance monotonically.
        self._adopt_engine_state(params.engine_id, params.engine_boots, params.engine_time)

    def _handle_inbound_report(self, pdu: Pdu, view: V3MessageView) -> None:
        """Adopt peer engine state from an authenticated usmStatsNotInTimeWindows REPORT."""
        if not (view.msg_flags[0] & MSG_FLAG_AUTH):
            return
        if not any(varbind.oid == _USM_STATS_NOT_IN_TIME_WINDOWS_OID for varbind in pdu.varbinds):
            return
        params = view.usm_params
        if params.engine_boots >= _MAX_ENGINE_TIME:
            return
        if self._peer_engine_id and params.engine_id == self._peer_engine_id:
            current_pair = (self._peer_engine_boots, self._current_engine_time())
            report_pair = (params.engine_boots, params.engine_time)
            if report_pair <= current_pair:
                return
        self._adopt_engine_state(
            params.engine_id,
            params.engine_boots,
            params.engine_time,
        )
        self._engine_recovery_needed = True
        self._engine_recovery_epoch += 1
