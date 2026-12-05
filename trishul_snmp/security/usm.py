"""SNMPv3 USM (User-based Security Model) implementation."""

from __future__ import annotations

import hashlib
import hmac
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Any

from trishul_snmp.errors import AuthenticationError, ProtocolError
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

# usmStatsNotInTimeWindows.0 (RFC 3414 §5.2.3)
_USM_STATS_NOT_IN_TIME_WINDOWS_OID: tuple[int, ...] = (1, 3, 6, 1, 6, 3, 15, 1, 1, 2, 0)

# RFC 3414: engineTime / engineBoots / msgID are bounded by 2**31 - 1.
_MAX_ENGINE_TIME = (1 << 31) - 1
_TIME_WINDOW_SECONDS = 150
# Bounded-LRU capacity for localized-key derivations, mirroring the listener-side
# replay guard's salt cache. A listener reuses one UsmModel codec across
# datagrams; a flood of packets from many distinct engines must not grow the
# cache without bound.
_KEY_CACHE_CAPACITY = 64


def _require_cryptography() -> None:
    try:
        import cryptography  # noqa: F401
    except ImportError:
        raise ImportError(
            "SNMPv3 auth/priv requires the cryptography package: pip install trishul-snmp[v3]"
        ) from None


def _import_3des_algorithm() -> Any:
    """Return the 3DES algorithm class for the installed cryptography (lazy).

    TripleDES moved to ``hazmat.decrepit`` in cryptography 48.0.0; earlier
    releases exposed it (or the legacy DES3 name) in ``hazmat.primitives``.
    ``getattr`` rather than a ``__dict__`` membership test is required:
    releases >= 41 resolve these deprecated names through a module-level
    ``__getattr__``, so they may not appear in the module namespace.
    The fallbacks only apply to non-installed versions, so they are excluded
    from coverage.
    """
    import importlib

    try:
        module = importlib.import_module("cryptography.hazmat.decrepit.ciphers.algorithms")
    except ImportError:  # pragma: no cover - only on cryptography < 48
        module = importlib.import_module("cryptography.hazmat.primitives.ciphers.algorithms")
    algorithm = getattr(module, "TripleDES", None)
    if algorithm is not None:
        return algorithm
    return getattr(module, "DES3")  # noqa: B009 - lazily resolved via module __getattr__  # pragma: no cover - only on cryptography < 42


class AuthProtocol(Enum):
    """Supported USM authentication protocols.

    HMAC-MD5-96 and HMAC-SHA-1-96 (RFC 3414) plus the RFC 7860 HMAC-SHA-2
    variants (SHA-224/256/384/512). The truncated MAC length is per protocol:
    12 octets for MD5/SHA-1, 16/24/32/48 for the SHA-2 family (RFC 7860 §3.1).
    """

    NONE = "none"
    MD5 = "md5"
    SHA1 = "sha1"
    SHA224 = "sha224"
    SHA256 = "sha256"
    SHA384 = "sha384"
    SHA512 = "sha512"


class PrivProtocol(Enum):
    """Supported USM privacy protocols.

    AES-192/AES-256 follow net-snmp's default derivation from
    draft-blumenthal-aes-usm-04 §3.1.2: the engine-independent Ku stays at
    the auth digest length, plain RFC 3414 localization runs over it, and
    the localized key is truncated — or, only if shorter than the cipher
    key, extended — to the cipher key length.  3DES-EDE uses the chained
    password-to-key algorithm from draft-reeder-snmpv3-usm-3desede-00 when
    the auth digest is shorter than 32 octets, and plain RFC 3414
    localization otherwise.
    """

    NONE = "none"
    DES = "des"
    AES128 = "aes128"
    AES192 = "aes192"
    AES256 = "aes256"
    THREEDES_EDE = "3des-ede"


# Required length of an already-localized auth key per protocol (RFC 3414 / 7860):
# the localized key is exactly the hash digest length.
_AUTH_LOCALIZED_KEY_LENGTHS: dict[AuthProtocol, int] = {
    AuthProtocol.MD5: 16,
    AuthProtocol.SHA1: 20,
    AuthProtocol.SHA224: 28,
    AuthProtocol.SHA256: 32,
    AuthProtocol.SHA384: 48,
    AuthProtocol.SHA512: 64,
}

# Truncated HMAC tag length per protocol (RFC 3414 §3.3.2 / RFC 7860 §3.1):
# MD5 and SHA-1 truncate the HMAC to 12 octets; the SHA-2 variants keep more.
_AUTH_TAG_LENGTHS: dict[AuthProtocol, int] = {
    AuthProtocol.MD5: 12,
    AuthProtocol.SHA1: 12,
    AuthProtocol.SHA224: 16,
    AuthProtocol.SHA256: 24,
    AuthProtocol.SHA384: 32,
    AuthProtocol.SHA512: 48,
}


class _LocalizedKeyCache:
    """Bounded LRU of localized-key derivations keyed by (engine_id, password).

    A listener-side :class:`UsmModel` codec is reused across datagrams so the
    RFC 3414 key derivations run once per authoritative engine; a flood of
    packets from many distinct engines must not grow the cache without bound,
    so the least-recently-used entries are evicted at *capacity* (mirroring
    the bounded salt cache in ``trishul_snmp.notify.v3``).
    """

    __slots__ = ("_entries", "_capacity")

    def __init__(self, capacity: int = _KEY_CACHE_CAPACITY) -> None:
        self._entries: OrderedDict[tuple[object, ...], bytes] = OrderedDict()
        self._capacity = capacity

    def get(self, key: tuple[object, ...]) -> bytes | None:
        value = self._entries.get(key)
        if value is not None:
            self._entries.move_to_end(key)
        return value

    def set(self, key: tuple[object, ...], value: bytes) -> None:
        self._entries[key] = value
        self._entries.move_to_end(key)
        if len(self._entries) > self._capacity:
            self._entries.popitem(last=False)

    def clear(self) -> None:
        self._entries.clear()

    def __len__(self) -> int:
        return len(self._entries)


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
            raise ProtocolError(
                "DES-CBC privacy requires a single-DES primitive, which the installed "
                "cryptography package no longer exposes (DES/DES3 removed in cryptography 42); "
                "use AES-128-CFB or AES-192/256 instead"
            )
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

    # peer engine state — populated by prepare()
    _peer_engine_id: bytes = field(default=b"", init=False, repr=False)
    _peer_engine_boots: int = field(default=0, init=False, repr=False)
    _peer_engine_time: int = field(default=0, init=False, repr=False)
    _msg_id_counter: int = field(default=0, init=False, repr=False)

    # RFC 3414 §2.6 KDF caches — see _ku() / _localize_key().
    # Ku (engine-independent user key) is derived once per (auth protocol, password);
    # localized keys once per (engine_id, password), invalidated by _adopt_engine_state().
    # The extended privacy keys — AES-192/AES-256 (draft-blumenthal-aes-usm-04) and
    # 3DES-EDE (draft-reeder-snmpv3-usm-3desede-00) — are cached per
    # (priv protocol, engine_id, password), staying distinct from the digest-length
    # localized keys and dropped whenever the authoritative engine changes.
    # Localized-key caches are bounded LRU so a listener-side codec reused across
    # datagrams cannot grow without bound when many engines are heard from.
    _ku_cache: dict[tuple[AuthProtocol, bytes], bytes] = field(
        default_factory=dict, init=False, repr=False
    )
    _localized_cache: _LocalizedKeyCache = field(
        default_factory=_LocalizedKeyCache, init=False, repr=False
    )
    _localized_priv_cache: _LocalizedKeyCache = field(
        default_factory=_LocalizedKeyCache, init=False, repr=False
    )
    # time.monotonic() reference taken when authoritative engine state was adopted;
    # lets wrap_pdu() advance engineTime between messages without a new discovery probe.
    _monotonic_ref: float | None = field(default=None, init=False, repr=False)
    # time.monotonic() reference for the local authoritative engine (traps): lets
    # wrap_pdu() advance the configured local engineTime without mutating the
    # caller's UsmLocalEngine configuration.
    _local_engine_monotonic_ref: float | None = field(default=None, init=False, repr=False)
    # first octet of the last CBC (DES/3DES) privacy salt, to keep consecutive
    # message IVs distinct per RFC 3414 §8.1.1
    _last_cbc_salt_first_octet: int | None = field(default=None, init=False, repr=False)
    # set when a usmStatsNotInTimeWindows REPORT was received and adopted
    _engine_recovery_needed: bool = field(default=False, init=False, repr=False)
    # monotonic counter incremented each time a usmStatsNotInTimeWindows REPORT is adopted
    _engine_recovery_epoch: int = field(default=0, init=False, repr=False)

    def __post_init__(self) -> None:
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
            username=self.user.username.encode(),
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

    def unwrap_message(self, data: bytes) -> Pdu | None:
        """Decode and authenticate an inbound SNMPv3 USM message.

        Returns ``None`` for messages that belong to a different user or
        engine, or for handled REPORT PDUs. Raises :class:`AuthenticationError`
        on HMAC failure and :class:`ProtocolError` on security-level downgrade
        or RFC 3414 §3.2.7 timeliness/boot-latch violations.
        """
        try:
            view = decode_v3_message(data)
        except ProtocolError:
            return None

        if view.usm_params.username != self.user.username.encode():
            return None

        # Reject messages from a different authoritative engine.
        # Skip the check during discovery (cached engine_id is still empty).
        if self._peer_engine_id and view.usm_params.engine_id != self._peer_engine_id:
            return None

        flags = view.msg_flags[0]
        auth_flag = bool(flags & MSG_FLAG_AUTH)
        priv_flag = bool(flags & MSG_FLAG_PRIV)
        priv_enabled = self.user.priv_protocol is not PrivProtocol.NONE

        if not auth_flag and view.usm_params.auth_params:
            raise ProtocolError("Non-empty auth_params with MSG_FLAG_AUTH clear")
        if not priv_flag and view.usm_params.priv_params:
            raise ProtocolError("Non-empty priv_params with MSG_FLAG_PRIV clear")

        if auth_flag != self._auth_enabled():
            raise ProtocolError(
                "USM authentication flag mismatch: "
                f"expected auth={self._auth_enabled()}, received auth={auth_flag}"
            )

        if self._auth_enabled():
            self._verify_auth(
                data,
                view.auth_params_offset,
                view.usm_params.auth_params,
                view.usm_params.engine_id,
            )

        if priv_flag:
            if not priv_enabled:
                raise ProtocolError("Encrypted PDU received for non-privacy user")
            _require_cryptography()
            msg_data = self._decrypt_scoped_pdu(
                view.msg_data_bytes,
                view.usm_params.priv_params,
                view.usm_params.engine_id,
                view.usm_params.engine_boots,
                view.usm_params.engine_time,
            )
        else:
            msg_data = view.msg_data_bytes

        try:
            _engine_id, _ctx, pdu = decode_scoped_pdu(msg_data)
        except ProtocolError:
            return None

        if priv_enabled and not priv_flag:
            # RFC 3414 §3.2.7: agents send usmStatsNotInTimeWindows REPORTs in
            # cleartext (authNoPriv) even for authPriv users. Allow unencrypted
            # payloads ONLY when authenticated AND the PDU is a REPORT.
            if not (auth_flag and pdu.pdu_type is PduType.REPORT):
                raise ProtocolError("Unencrypted non-REPORT PDU rejected for authPriv user")

        if pdu.pdu_type is PduType.REPORT:
            self._handle_inbound_report(pdu, view)
            return None

        if self._auth_enabled():
            self._check_response_timeliness(view.usm_params)

        return pdu

    # ── engine discovery ──────────────────────────────────────────────────

    async def prepare(self, dispatcher: RequestDispatcher) -> None:
        """Perform RFC 3414 engine discovery and cache engine parameters.

        Sends a noAuthNoPriv probe with empty engine_id; parses the REPORT
        response to extract engineID, engineBoots, and engineTime.
        """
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
        """Whether a usmStatsNotInTimeWindows REPORT awaits a client-side retry.

        The report is swallowed by the dispatcher as a non-matching datagram,
        so the manager re-issues the pending request after the model adopts the
        peer's authoritative engine state carried in the report.
        """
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
        """Return *engine* with engineTime advanced by the elapsed monotonic time.

        RFC 3414 requires the authoritative engine's current time in every
        message; a trap sender that reuses the configured value verbatim is
        rejected once the receiver's ±150 s window passes (the receiver anchors
        engineTime to its own monotonic clock). The anchor is captured when the
        model is created so the first message carries the configured time and
        later messages advance in lockstep with the receiver. The counter is
        clamped to ``2**31 - 1`` (see :func:`_clamp_engine_time`).
        """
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
        """Peer engine time now: discovery value plus elapsed monotonic time.

        RFC 3414 §3.2 requires the authoritative engine's current time in every
        message.  Reusing the discovery value verbatim means a session idle for
        longer than the agent's ±150 s window is rejected with
        ``usmStatsNotInTimeWindows`` and never recovers.
        """
        if self._monotonic_ref is None:
            return self._peer_engine_time
        elapsed = int(time.monotonic() - self._monotonic_ref)
        return _clamp_engine_time(self._peer_engine_time + elapsed)

    # ── RFC 3414 key derivation ───────────────────────────────────────────

    def _ku(self, password: bytes) -> bytes:
        """RFC 3414 §2.6 step 1: engine-independent user key Ku, cached.

        Ku depends only on the auth protocol and the passphrase, so the 1 MiB
        cyclic-hash loop runs once per (protocol, password) instead of once
        per message.
        """
        cache_key = (self.user.auth_protocol, password)
        cached = self._ku_cache.get(cache_key)
        if cached is not None:
            return cached
        ku = self._password_to_ku(password)
        self._ku_cache[cache_key] = ku
        return ku

    def _password_to_ku(self, password: bytes) -> bytes:
        """RFC 3414 §2.6 step 1 without caching: hash *password* padded to 1 MiB.

        Exposed separately so the 3DES-EDE chain (draft-reeder-snmpv3-usm-3desede-00
        §2.1) can re-run the password-to-key algorithm over a *localized* key.
        Those inputs are engine-dependent, so they must not share the
        engine-independent ``_ku_cache``.
        """
        if not password:
            raise ProtocolError("USM password cannot be empty")
        plen = len(password)
        target = 1048576
        chunk_size = 65536
        repeats = max(1, (chunk_size + plen - 1) // plen)
        chunk = password * repeats
        clen = len(chunk)
        hasher = self._hash_engine()(b"")
        remaining = target
        while remaining >= clen:
            hasher.update(chunk)
            remaining -= clen
        if remaining:
            hasher.update(chunk[:remaining])
        return hasher.digest()

    def _localize_key(self, password: bytes, engine_id: bytes) -> bytes:
        """Derive a localised key from a passphrase per RFC 3414 §2.6.

        The localized key is cached per (engine_id, password) and dropped by
        ``_adopt_engine_state`` whenever the authoritative engine id or boots
        change.
        """
        if self.user.auth_protocol is AuthProtocol.NONE:
            raise ProtocolError("Cannot localize key without an auth protocol")
        cache_key = (engine_id, password)
        cached = self._localized_cache.get(cache_key)
        if cached is not None:
            return cached
        ku = self._ku(password)
        localized = self._hash_engine()(ku + engine_id + ku).digest()
        self._localized_cache.set(cache_key, localized)
        return localized

    def _msg_flags(self, pdu_type: PduType) -> int:
        # RFC 3412 §7.1.9: reportableFlag set only for confirmed-class PDUs.
        # SNMPV2-TRAP, RESPONSE, and REPORT must have it cleared.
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
        proto = self.user.auth_protocol
        try:
            return _AUTH_TAG_LENGTHS[proto]
        except KeyError:
            raise ProtocolError(f"Unsupported auth protocol: {proto}") from None

    def _hash_engine(self) -> Callable[[bytes], hashlib._Hash]:
        """Return the hashlib constructor for the configured auth protocol."""
        proto = self.user.auth_protocol
        if proto is AuthProtocol.MD5:
            return lambda data: hashlib.md5(data)  # noqa: S324
        if proto is AuthProtocol.SHA1:
            return lambda data: hashlib.sha1(data)  # noqa: S324
        if proto is AuthProtocol.SHA224:
            return lambda data: hashlib.sha224(data)
        if proto is AuthProtocol.SHA256:
            return lambda data: hashlib.sha256(data)
        if proto is AuthProtocol.SHA384:
            return lambda data: hashlib.sha384(data)
        if proto is AuthProtocol.SHA512:
            return lambda data: hashlib.sha512(data)
        raise ProtocolError(f"Unsupported auth protocol: {proto}")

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
        proto = self.user.auth_protocol
        if proto is AuthProtocol.MD5:
            alg = "md5"
        elif proto is AuthProtocol.SHA1:
            alg = "sha1"
        elif proto is AuthProtocol.SHA224:
            alg = "sha224"
        elif proto is AuthProtocol.SHA256:
            alg = "sha256"
        elif proto is AuthProtocol.SHA384:
            alg = "sha384"
        elif proto is AuthProtocol.SHA512:
            alg = "sha512"
        else:
            raise ProtocolError(f"Unsupported auth protocol: {proto}")

        mac = hmac.new(self._hmac_key(engine_id), msg, alg).digest()
        return mac[: self._auth_tag_len()]

    def _stamp_auth(self, raw: bytes, engine_id: bytes | None = None) -> bytes:
        """Replace the zero auth_params placeholder with the real HMAC tag."""
        tag = self._compute_auth_tag(raw, engine_id)
        # decode to find the auth_params_offset in the just-encoded message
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
        tag_len = self._auth_tag_len()
        if len(received_tag) != tag_len:
            raise AuthenticationError(
                f"USM authentication tag length mismatch: expected {tag_len}, "
                f"got {len(received_tag)}"
            )
        zeroed = raw[:auth_params_offset] + b"\x00" * tag_len + raw[auth_params_offset + tag_len :]
        expected = self._compute_auth_tag(zeroed, engine_id)
        if not hmac.compare_digest(expected, received_tag):
            raise AuthenticationError("USM authentication verification failed")

    # ── priv helpers ─────────────────────────────────────────────────────

    def _encrypt_scoped_pdu(
        self, scoped_bytes: bytes, engine: UsmLocalEngine
    ) -> tuple[bytes, bytes]:
        """Encrypt a ScopedPDU.  Returns (priv_params, encrypted_msg_data_bytes)."""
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
        """Decrypt an encryptedPDU.  Returns plain ScopedPDU bytes."""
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
        """AES-128-CFB variant of the shared CFB path."""
        return self._encrypt_aes_cfb(16, plaintext, engine_id, engine_boots, engine_time)

    def _encrypt_aes_cfb(
        self,
        key_length: int,
        plaintext: bytes,
        engine_id: bytes,
        engine_boots: int,
        engine_time: int,
    ) -> tuple[bytes, bytes]:
        """Encrypt a ScopedPDU with AES-CFB using a *key_length*-byte key.

        AES-128/192/256 share the exact wire format (RFC 3826 §3): the
        privacyParameters are an 8-octet random salt, and the 16-octet IV is
        ``engineBoots || engineTime || salt``.
        """
        import os
        import struct

        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

        if not (0 <= engine_boots <= _MAX_ENGINE_TIME and 0 <= engine_time <= _MAX_ENGINE_TIME):
            raise ProtocolError("AES-CFB engine_boots/engine_time out of 0..2147483647 range")
        aes_key = self._priv_key(engine_id)
        if len(aes_key) != key_length:
            raise ProtocolError(
                f"AES-{key_length * 8} privacy key must be {key_length} octets, got {len(aes_key)}"
            )
        local_iv = os.urandom(8)
        iv = struct.pack(">I", engine_boots) + struct.pack(">I", engine_time) + local_iv
        cipher = Cipher(algorithms.AES(aes_key), modes.CFB(iv))
        enc = cipher.encryptor()
        ciphertext = enc.update(plaintext) + enc.finalize()
        from trishul_snmp.wire.ber import encode_tlv as _enc_tlv

        return local_iv, _enc_tlv(0x04, ciphertext)

    def _decrypt_aes128(
        self,
        msg_data: bytes,
        priv_params: bytes,
        engine_id: bytes,
        msg_engine_boots: int,
        msg_engine_time: int,
    ) -> bytes:
        """AES-128-CFB variant of the shared CFB path."""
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
        import struct

        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

        from trishul_snmp.wire.ber import decode_tlv as _dec_tlv

        tag, ciphertext, _ = _dec_tlv(msg_data, 0)
        if tag != 0x04:
            raise ProtocolError(f"Expected encryptedPDU OCTET STRING, found 0x{tag:02x}")
        if len(priv_params) != 8:
            raise ProtocolError(
                f"AES-{key_length * 8} privacyParameters must be exactly 8 octets, "
                f"got {len(priv_params)}"
            )
        if not (
            0 <= msg_engine_boots <= _MAX_ENGINE_TIME and 0 <= msg_engine_time <= _MAX_ENGINE_TIME
        ):
            raise ProtocolError("AES-CFB engine_boots/engine_time out of 0..2147483647 range")

        aes_key = self._priv_key(engine_id)
        local_iv = priv_params[:8]
        # IV uses boots/time from the inbound message header, not the cached local state.
        iv = struct.pack(">I", msg_engine_boots) + struct.pack(">I", msg_engine_time) + local_iv
        cipher = Cipher(algorithms.AES(aes_key), modes.CFB(iv))
        dec = cipher.decryptor()
        return dec.update(ciphertext) + dec.finalize()

    def _encrypt_3des_ede(self, plaintext: bytes, engine_id: bytes) -> tuple[bytes, bytes]:
        """Encrypt a ScopedPDU with 3DES-EDE-CBC (draft-reeder usm3DESEDEPrivProtocol).

        The 32-octet localized key splits into a 24-octet 3DES-EDE key and an
        8-octet pre-IV; the CBC IV is ``pre-IV XOR salt`` where *salt* is the
        8-octet privacyParameters.  The plaintext uses PKCS#7 padding (the
        RFC 3414 DES-CBC scheme inherited by the draft).
        """
        from cryptography.hazmat.primitives.ciphers import Cipher, modes
        from cryptography.hazmat.primitives.padding import PKCS7

        from trishul_snmp.wire.ber import encode_tlv as _enc_tlv

        des3 = _import_3des_algorithm()
        key_material = self._priv_key(engine_id)
        des_key = key_material[:24]
        pre_iv = key_material[24:32]
        salt = self._fresh_cbc_salt()
        iv = bytes(a ^ b for a, b in zip(pre_iv, salt, strict=True))
        padder = PKCS7(64).padder()
        padded = padder.update(plaintext) + padder.finalize()
        cipher = Cipher(des3(des_key), modes.CBC(iv))
        enc = cipher.encryptor()
        ciphertext = enc.update(padded) + enc.finalize()
        return salt, _enc_tlv(0x04, ciphertext)

    def _decrypt_3des_ede(self, msg_data: bytes, priv_params: bytes, engine_id: bytes) -> bytes:
        from cryptography.hazmat.primitives.ciphers import Cipher, modes

        from trishul_snmp.wire.ber import decode_tlv as _dec_tlv

        des3 = _import_3des_algorithm()
        tag, ciphertext, _ = _dec_tlv(msg_data, 0)
        if tag != 0x04:
            raise ProtocolError(f"Expected encryptedPDU OCTET STRING, found 0x{tag:02x}")
        if len(priv_params) != 8:
            raise ProtocolError(
                f"3DES-EDE privacyParameters must be exactly 8 octets, got {len(priv_params)}"
            )
        if not ciphertext or len(ciphertext) % 8 != 0:
            raise ProtocolError(
                f"3DES-EDE ciphertext length must be a positive multiple of 8, "
                f"got {len(ciphertext)}"
            )
        key_material = self._priv_key(engine_id)
        des_key = key_material[:24]
        pre_iv = key_material[24:32]
        iv = bytes(a ^ b for a, b in zip(pre_iv, priv_params, strict=True))
        cipher = Cipher(des3(des_key), modes.CBC(iv))
        dec = cipher.decryptor()
        padded = dec.update(ciphertext) + dec.finalize()
        # draft-reeder-snmpv3-usm-3desede-00 §5.1.3: "When decrypting, the
        # padding is ignored."  The plaintext is a BER ScopedPDU whose own
        # length field already declares its extent, so truncate to that extent
        # instead of requiring a particular padding scheme: RFC 3414 senders
        # (e.g. pysnmp) zero-pad to the block boundary and never emit PKCS#7.
        # Garbage from a wrong key still fails the ScopedPDU BER decode
        # downstream, matching the AES paths.
        extent = _ber_extent(padded)
        if extent is not None and extent <= len(padded):
            return padded[:extent]
        return padded

    def _priv_key_aes128(self, engine_id: bytes) -> bytes:
        """Derive the 16-byte AES-128 privacy key (first 16 bytes of the localized priv key)."""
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
        """Localize a priv passphrase using the same cached RFC 3414 KDF as the auth key."""
        if self.user.auth_protocol is AuthProtocol.NONE:
            raise ProtocolError("Cannot derive priv key without an auth protocol")
        return self._localize_key(password, engine_id)

    def _priv_key_length(self) -> int:
        """Required localized privacy key length for the configured protocol."""
        proto = self.user.priv_protocol
        if proto in {PrivProtocol.AES128, PrivProtocol.DES}:
            return 16
        if proto is PrivProtocol.AES192:
            return 24
        if proto in {PrivProtocol.AES256, PrivProtocol.THREEDES_EDE}:
            return 32
        raise ProtocolError(f"Unsupported priv protocol: {proto}")

    def _extend_localized_key(self, key: bytes, length: int) -> bytes:
        """Extend a LOCALIZED key to *length* octets (draft-blumenthal-aes-usm-04 §3.1.2.2).

        A key already at or above the target length is truncated; a shorter
        key is extended by repeatedly appending ``H(accumulated buffer)`` —
        the hash input is the whole buffer built so far (e.g. ``Kul ||
        H(Kul) || H(Kul || H(Kul))``) — then truncated to exactly *length*.
        The engine-independent Ku is never extended.
        """
        if len(key) >= length:
            return key[:length]
        extended = bytearray(key)
        h = self._hash_engine()
        while len(extended) < length:
            extended.extend(h(bytes(extended)).digest())
        return bytes(extended[:length])

    def _localize_priv_key_blumenthal(self, password: bytes, engine_id: bytes) -> bytes:
        """AES-192/AES-256 privacy key per draft-blumenthal-aes-usm-04 §3.1.2.

        This is net-snmp's default AES-192/AES-256 derivation: the
        engine-independent Ku is derived at the auth digest length (never
        pre-extended), localized with the plain RFC 3414 formula, and only
        then truncated or extended to the cipher key length.
        """
        if self.user.auth_protocol is AuthProtocol.NONE:
            raise ProtocolError("Cannot derive priv key without an auth protocol")
        cache_key = (self.user.priv_protocol, engine_id, password)
        cached = self._localized_priv_cache.get(cache_key)
        if cached is not None:
            return cached
        kul = self._localize_key(password, engine_id)
        key = self._extend_localized_key(kul, self._priv_key_length())
        self._localized_priv_cache.set(cache_key, key)
        return key

    def _localize_priv_key_3des(self, password: bytes, engine_id: bytes) -> bytes:
        """3DES-EDE key material per draft-reeder-snmpv3-usm-3desede-00 §2.1.

        With an auth digest of at least 32 octets (SHA-256/384/512) the
        plain RFC 3414 localized key already supplies the 32-octet key
        material (truncated if longer).  With a shorter digest the draft
        chains the password-to-key algorithm: the first block is the
        localized key itself, and a second invocation treats that localized
        key as a new passphrase.

            K1 = P2K(password, engineID)          (the localized key)
            K2 = P2K(K1, engineID)                (hash K1 as a passphrase, then localize)
            key = K1 | K2, truncated to 32 octets
        """
        if self.user.auth_protocol is AuthProtocol.NONE:
            raise ProtocolError("Cannot derive priv key without an auth protocol")
        cache_key = (self.user.priv_protocol, engine_id, password)
        cached = self._localized_priv_cache.get(cache_key)
        if cached is not None:
            return cached
        kul = self._localize_key(password, engine_id)
        if len(kul) >= self._priv_key_length():
            key = kul[: self._priv_key_length()]
        else:
            ku_prime = self._password_to_ku(kul)
            kul_prime = self._hash_engine()(ku_prime + engine_id + ku_prime).digest()
            key = (kul + kul_prime)[: self._priv_key_length()]
        self._localized_priv_cache.set(cache_key, key)
        return key

    def _fresh_cbc_salt(self) -> bytes:
        """8-octet random salt whose first octet differs from the previous message's.

        RFC 3414 §8.1.1 and draft-reeder require the first salt octet to change
        between successive CBC messages so the IV (pre-IV XOR salt) cannot be
        reused.
        """
        import os

        salt = os.urandom(8)
        last = self._last_cbc_salt_first_octet
        if last is not None and salt[0] == last:
            salt = bytes([salt[0] ^ 0x01]) + salt[1:]
        self._last_cbc_salt_first_octet = salt[0]
        return salt

    def _encrypt_des(self, plaintext: bytes) -> tuple[bytes, bytes]:
        raise ProtocolError(
            "DES-CBC privacy requires a single-DES primitive, which the installed "
            "cryptography package no longer exposes (DES/DES3 removed in cryptography 42); "
            "use AES-128-CFB or AES-192/256 instead"
        )

    def _decrypt_des(self, ciphertext: bytes, priv_params: bytes) -> bytes:
        raise ProtocolError(
            "DES-CBC privacy requires a single-DES primitive, which the installed "
            "cryptography package no longer exposes (DES/DES3 removed in cryptography 42); "
            "use AES-128-CFB or AES-192/256 instead"
        )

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
        """Parse a discovery REPORT and cache engine parameters.

        Raises :class:`ProtocolError` unless the response is a syntactically
        valid SNMPv3 USM message whose ScopedPDU contains a REPORT PDU
        (tag 0xA8), with valid msgID and non-empty engineID.
        """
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
        """Record authoritative peer engine state and reset the time base.

        Localized keys depend only on engine_id; a change to the engine id or a
        reported reboot (boots change) invalidates them so the next wrap
        re-derives against the fresh engine parameters.
        """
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
        """Adopt peer engine state from an authenticated usmStatsNotInTimeWindows REPORT.

        Requires ``MSG_FLAG_AUTH`` and monotonic forward advance of
        ``(engine_boots, engine_time)`` (with non-latched boots) so spoofed or
        replayed REPORTs cannot roll back or corrupt session timing.
        """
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


def _ber_extent(data: bytes) -> int | None:
    """Return the BER extent of *data*: tag + length header + declared content.

    Parses only the leading TLV header (definite-length form, as produced by
    this codebase's encoder).  Returns ``None`` when *data* does not begin
    with a well-formed header, so callers can leave the bytes for downstream
    rejection.  Used to strip 3DES-EDE-CBC encryption padding: every padding
    convention — RFC 3414 zero-padding, PKCS#7, or no padding at all for a
    block-aligned plaintext — leaves the padding outside the declared extent.
    """
    from trishul_snmp.wire.ber import decode_length

    if not data:
        return None
    try:
        length, content_offset = decode_length(data, 1)
    except ProtocolError:
        return None
    return content_offset + length


def _localize_key_rfc3414(password: bytes, engine_id: bytes, auth_protocol: AuthProtocol) -> bytes:
    """Module-level RFC 3414 key localisation for use in tests with known vectors."""
    dummy = UsmModel(
        user=UsmUser(
            username="",
            auth_protocol=auth_protocol,
            auth_key=b"unused-passphrase",  # validation only; _localize_key() uses *password*
        ),
    )
    dummy._engine_id = engine_id
    return dummy._localize_key(password, engine_id)
