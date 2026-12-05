"""Listener-side SNMP notification helpers: shared drop taxonomy and v3 verdict mapping."""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from trishul_snmp.errors import ProtocolError
from trishul_snmp.security.usm import (
    AuthProtocol,
    PrivProtocol,
    UsmLocalEngine,
    UsmModel,
    UsmUser,
)
from trishul_snmp.types import Counter32Value, NullValue
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind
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
)

_MAX_MSG_SIZE = 65507
_DISCOVERY_PROBE_OID = (1, 3, 6, 1, 6, 3, 15, 1, 1, 4, 0)
_USM_STATS_UNKNOWN_ENGINE_IDS_OID = _DISCOVERY_PROBE_OID
_USM_STATS_NOT_IN_TIME_WINDOWS_OID = (1, 3, 6, 1, 6, 3, 15, 1, 1, 2, 0)
_NOTIFICATION_PDU_TYPES = frozenset({PduType.SNMPV2_TRAP, PduType.INFORM_REQUEST})

_TIME_WINDOW_SECONDS = 150.0
_SALT_CACHE_SIZE = 64
_MAX_ENGINES = 4096
_MAX_ENGINE_BOOTS = (1 << 31) - 1


@dataclass(frozen=True, slots=True)
class V3NotificationEnvelope:
    """Decoded inbound SNMPv3 notification plus v3 metadata."""

    view: V3MessageView
    pdu: Pdu
    context_engine_id: bytes
    context_name: bytes
    security_level: str


@dataclass(frozen=True, slots=True)
class V3DecodedDatagram:
    """Decoded SNMPv3 message header plus its raw datagram bytes.

    The notification consume path decodes the message header exactly once at
    the listener boundary and threads this structure through the verification
    helpers so no helper re-decodes the header of the same datagram.
    """

    data: bytes
    view: V3MessageView

    @classmethod
    def decode(cls, data: bytes) -> V3DecodedDatagram:
        """Decode the header of *data* into a shared decoded structure."""
        return cls(data=data, view=decode_v3_message(data))


class V3ReceiveVerdict(Enum):
    """Receive-side disposition for an inbound SNMPv3 notification.

    ``ACCEPT`` is the only pass verdict; every other member names the reason
    an RFC 3414 §3.2.7 receive-side check rejected the datagram. The reason
    stays available to callers (listener logging, future observability) so
    dropped notifications can be surfaced without re-deriving the cause.
    """

    ACCEPT = "accept"
    ENGINE_BOOTS_REPLAY = "engine-boots-replay"
    OUTSIDE_TIME_WINDOW = "outside-time-window"
    DUPLICATE_SALT = "duplicate-salt"


class DropReason(Enum):
    """Shared drop taxonomy for the v2c and v3 notification listeners.

    One member per reason a received datagram is discarded instead of being
    surfaced as a notification event. The replay/time-window members map
    one-to-one onto :class:`V3ReceiveVerdict`; the remaining members cover
    the v2c and v3 decode paths.
    """

    UNDECODABLE_BER = "undecodable-ber"
    WRONG_COMMUNITY = "wrong-community"
    UNSUPPORTED_VERSION = "unsupported-version"
    WRONG_USER = "wrong-user"
    NOT_NOTIFICATION = "not-notification"
    AUTHENTICATION_FAILED = "authentication-failed"
    UNKNOWN_ENGINE_ID = "unknown-engine-id"
    ENGINE_BOOTS_REPLAY = "engine-boots-replay"
    OUTSIDE_TIME_WINDOW = "outside-time-window"
    DUPLICATE_SALT = "duplicate-salt"


def drop_reason_from_verdict(verdict: V3ReceiveVerdict) -> DropReason:
    """Map a non-``ACCEPT`` :class:`V3ReceiveVerdict` onto the shared taxonomy."""
    if verdict is V3ReceiveVerdict.ENGINE_BOOTS_REPLAY:
        return DropReason.ENGINE_BOOTS_REPLAY
    if verdict is V3ReceiveVerdict.OUTSIDE_TIME_WINDOW:
        return DropReason.OUTSIDE_TIME_WINDOW
    if verdict is V3ReceiveVerdict.DUPLICATE_SALT:
        return DropReason.DUPLICATE_SALT
    raise ValueError(f"{verdict!r} is not a drop reason")


def classify_v3_unmatched(decoded: V3DecodedDatagram | bytes, *, user: UsmUser) -> DropReason:
    """Classify a v3 datagram that decoded to no notification for *user*.

    ``decode_v3_notification_message`` returns ``None`` both when the
    message names a different user and when it is a well-formed message
    that is not a notification PDU; this helper picks the drop reason
    between the two.
    """
    try:
        datagram = _as_decoded(decoded)
    except ProtocolError:
        return DropReason.UNDECODABLE_BER
    if datagram.view.usm_params.username != user.username.encode():
        return DropReason.WRONG_USER
    return DropReason.NOT_NOTIFICATION


def _as_decoded(decoded: V3DecodedDatagram | bytes) -> V3DecodedDatagram:
    """Normalize raw datagram bytes into a decoded datagram structure."""
    if isinstance(decoded, bytes):
        return V3DecodedDatagram.decode(decoded)
    return decoded


@dataclass(frozen=True, slots=True)
class _EngineBaseline:
    """Snapshot of an authoritative engine's boots/time and its monotonic anchor."""

    engine_boots: int
    engine_time: int
    monotonic: float


class _SaltCache:
    """Bounded LRU of recently seen (engine_boots, engine_time, token) tuples.

    Mirrors the RFC 3414 §3.2.7 privacy salt cache and also deduplicates
    ``authNoPriv`` messages by ``(engine_boots, engine_time, msg_id/auth_params)``.
    Entries are keyed by the full tuple so a salt may be legitimately reused
    once either boots or time advances.
    """

    __slots__ = ("_capacity", "_entries")

    def __init__(self, capacity: int) -> None:
        self._entries: OrderedDict[tuple[int, int, bytes], None] = OrderedDict()
        self._capacity = capacity

    def check_and_record(self, *, engine_boots: int, engine_time: int, salt: bytes) -> bool:
        """Record *salt* unless already seen for the same boots/time.

        Returns ``True`` when the salt is fresh, ``False`` when the exact
        (engine_boots, engine_time, salt) tuple was seen before (replay).
        """
        key = (engine_boots, engine_time, salt)
        if key in self._entries:
            self._entries.move_to_end(key)
            return False
        self._entries[key] = None
        if len(self._entries) > self._capacity:
            self._entries.popitem(last=False)
        return True

    def clear(self) -> None:
        """Drop all recorded salts (called when the engine reboots)."""
        self._entries.clear()


class V3ReplayGuard:
    """RFC 3414 §3.2.7 receive-side replay and time-window checks.

    Tracks the authoritative engine (boots, time) baseline per engine_id in a
    bounded LRU, anchored to :func:`time.monotonic`, plus a bounded LRU of
    per-(engine_id, username) replay caches. Notifications that fail a check
    are dropped by the caller; the returned :class:`V3ReceiveVerdict` carries
    the reason.
    """

    __slots__ = (
        "_baselines",
        "_clock",
        "_max_engines",
        "_salt_cache_size",
        "_salt_caches",
        "_time_window",
    )

    def __init__(
        self,
        *,
        time_window: float = _TIME_WINDOW_SECONDS,
        salt_cache_size: int = _SALT_CACHE_SIZE,
        max_engines: int = _MAX_ENGINES,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_engines < 1:
            raise ValueError("max_engines must be at least 1")
        self._baselines: OrderedDict[bytes, _EngineBaseline] = OrderedDict()
        self._salt_caches: OrderedDict[tuple[bytes, str], _SaltCache] = OrderedDict()
        self._time_window = time_window
        self._salt_cache_size = salt_cache_size
        self._max_engines = max_engines
        self._clock = clock

    def check(
        self,
        *,
        engine_id: bytes,
        engine_boots: int,
        engine_time: int,
        username: str,
        salt: bytes,
        flags: int | None = None,
        msg_id: int | None = None,
        auth_params: bytes = b"",
    ) -> V3ReceiveVerdict:
        """Return ``ACCEPT`` for a fresh message, otherwise the drop reason."""
        if flags is not None:
            auth_flag = bool(flags & MSG_FLAG_AUTH)
            priv_flag = bool(flags & MSG_FLAG_PRIV)
            if priv_flag and not auth_flag:
                raise ProtocolError(
                    "SNMPv3 privacy requires authentication (noAuthPriv is forbidden)"
                )
            if not priv_flag and salt:
                raise ProtocolError("Non-empty priv_params with MSG_FLAG_PRIV clear")
            if not auth_flag and auth_params:
                raise ProtocolError("Non-empty auth_params with MSG_FLAG_AUTH clear")
        else:
            auth_flag = True

        # RFC 3414 §3.2.7: timeliness and replay checks apply only to authenticated messages.
        if not auth_flag:
            return V3ReceiveVerdict.ACCEPT

        if engine_boots < 0 or engine_boots >= _MAX_ENGINE_BOOTS:
            return V3ReceiveVerdict.ENGINE_BOOTS_REPLAY
        if engine_time < 0 or engine_time > _MAX_ENGINE_BOOTS:
            return V3ReceiveVerdict.OUTSIDE_TIME_WINDOW

        verdict = self._check_boots_and_time(
            engine_id=engine_id,
            engine_boots=engine_boots,
            engine_time=engine_time,
        )
        if verdict is not V3ReceiveVerdict.ACCEPT:
            return verdict

        dedup_token = _build_dedup_token(salt=salt, msg_id=msg_id, auth_params=auth_params)
        if dedup_token and not self._check_salt(
            engine_id=engine_id,
            username=username,
            engine_boots=engine_boots,
            engine_time=engine_time,
            salt=dedup_token,
        ):
            return V3ReceiveVerdict.DUPLICATE_SALT
        return V3ReceiveVerdict.ACCEPT

    def check_replay_token(
        self,
        *,
        engine_id: bytes,
        engine_boots: int,
        engine_time: int,
        username: str,
        salt: bytes,
        msg_id: int | None = None,
        auth_params: bytes = b"",
    ) -> V3ReceiveVerdict:
        """Check only the replay/salt cache (used for receiver-authoritative INFORMs)."""
        dedup_token = _build_dedup_token(salt=salt, msg_id=msg_id, auth_params=auth_params)
        if dedup_token and not self._check_salt(
            engine_id=engine_id,
            username=username,
            engine_boots=engine_boots,
            engine_time=engine_time,
            salt=dedup_token,
        ):
            return V3ReceiveVerdict.DUPLICATE_SALT
        return V3ReceiveVerdict.ACCEPT

    def _check_boots_and_time(
        self, *, engine_id: bytes, engine_boots: int, engine_time: int
    ) -> V3ReceiveVerdict:
        now = self._clock()
        baseline = self._baselines.get(engine_id)
        if baseline is None:
            self._set_baseline(engine_id, engine_boots, engine_time, now)
            return V3ReceiveVerdict.ACCEPT
        self._baselines.move_to_end(engine_id)
        if engine_boots < baseline.engine_boots:
            return V3ReceiveVerdict.ENGINE_BOOTS_REPLAY
        if engine_boots == baseline.engine_boots:
            expected_time = baseline.engine_time + (now - baseline.monotonic)
            if abs(engine_time - expected_time) > self._time_window:
                return V3ReceiveVerdict.OUTSIDE_TIME_WINDOW
            # Monotonically advance baseline on in-window forward drift so long-lived
            # senders do not slowly drift out of the ±150s window.
            if engine_time > expected_time:
                self._set_baseline(engine_id, engine_boots, engine_time, now)
            return V3ReceiveVerdict.ACCEPT
        # engine rebooted: accept and rebase the baseline (and the salt cache)
        self._set_baseline(engine_id, engine_boots, engine_time, now)
        self._reset_salt_caches(engine_id)
        return V3ReceiveVerdict.ACCEPT

    def _set_baseline(
        self, engine_id: bytes, engine_boots: int, engine_time: int, now: float
    ) -> None:
        self._baselines[engine_id] = _EngineBaseline(
            engine_boots=engine_boots,
            engine_time=engine_time,
            monotonic=now,
        )
        self._baselines.move_to_end(engine_id)
        if len(self._baselines) > self._max_engines:
            self._baselines.popitem(last=False)

    def _check_salt(
        self,
        *,
        engine_id: bytes,
        username: str,
        engine_boots: int,
        engine_time: int,
        salt: bytes,
    ) -> bool:
        key = (engine_id, username)
        cache = self._salt_caches.get(key)
        if cache is None:
            cache = _SaltCache(self._salt_cache_size)
            self._salt_caches[key] = cache
            if len(self._salt_caches) > self._max_engines:
                self._salt_caches.popitem(last=False)
        else:
            self._salt_caches.move_to_end(key)
        return cache.check_and_record(engine_boots=engine_boots, engine_time=engine_time, salt=salt)

    def _reset_salt_caches(self, engine_id: bytes) -> None:
        for (cached_engine_id, _username), cache in self._salt_caches.items():
            if cached_engine_id == engine_id:
                cache.clear()


def _build_dedup_token(*, salt: bytes, msg_id: int | None, auth_params: bytes) -> bytes:
    """Build a replay deduplication token for authPriv (salt) or authNoPriv."""
    if msg_id is not None and not 0 <= msg_id <= _MAX_ENGINE_BOOTS:
        raise ProtocolError(f"msgID {msg_id} must be between 0 and {_MAX_ENGINE_BOOTS}")
    if salt:
        return salt
    if auth_params and msg_id is not None:
        return b"auth:" + msg_id.to_bytes(4, "big") + auth_params
    if auth_params:
        return b"auth:" + auth_params
    if msg_id is not None:
        return b"id:" + msg_id.to_bytes(4, "big")
    return b""


def decode_v3_notification_message(
    decoded: V3DecodedDatagram | bytes,
    *,
    user: UsmUser,
    codec: UsmModel | None = None,
) -> V3NotificationEnvelope | None:
    """Decode an inbound SNMPv3 trap or inform for a single configured user.

    Accepts either the raw datagram bytes or a :class:`V3DecodedDatagram`
    that was already decoded at the listener boundary. Returns ``None`` for
    wrong-user or non-notification messages. Raises :class:`ProtocolError` or
    :class:`AuthenticationError` for malformed or auth-failed messages that
    otherwise target the configured user.

    ``codec`` supplies a persistent :class:`UsmModel` whose localized-key
    caches survive across datagrams — the listener hot path passes its own
    codec so the RFC 3414 key derivations run once per engine instead of once
    per packet. Offline/CLI use omits it and gets a fresh one-shot model.
    """
    datagram = _as_decoded(decoded)
    view = datagram.view
    if view.usm_params.username != user.username.encode():
        return None

    flags = view.msg_flags[0]
    _validate_security_level(flags, user=user)

    if not (flags & MSG_FLAG_AUTH) and view.usm_params.auth_params:
        raise ProtocolError("Non-empty auth_params with MSG_FLAG_AUTH clear")
    if not (flags & MSG_FLAG_PRIV) and view.usm_params.priv_params:
        raise ProtocolError("Non-empty priv_params with MSG_FLAG_PRIV clear")

    codec = _usm_codec(user=user) if codec is None else codec
    if flags & MSG_FLAG_AUTH:
        expected_auth_len = codec._auth_tag_len()
        if len(view.usm_params.auth_params) != expected_auth_len:
            raise ProtocolError(
                f"USM auth parameters must be exactly {expected_auth_len} octets "
                f"for {user.auth_protocol.name}, "
                f"got {len(view.usm_params.auth_params)}"
            )
        codec._verify_auth(
            datagram.data,
            view.auth_params_offset,
            view.usm_params.auth_params,
            view.usm_params.engine_id,
        )

    msg_data = view.msg_data_bytes
    if flags & MSG_FLAG_PRIV:
        msg_data = codec._decrypt_scoped_pdu(
            msg_data,
            view.usm_params.priv_params,
            view.usm_params.engine_id,
            view.usm_params.engine_boots,
            view.usm_params.engine_time,
        )

    context_engine_id, context_name, pdu = decode_scoped_pdu(msg_data)
    if pdu.pdu_type not in _NOTIFICATION_PDU_TYPES:
        return None
    _validate_notification_reportable_flag(flags, pdu.pdu_type)

    return V3NotificationEnvelope(
        view=view,
        pdu=pdu,
        context_engine_id=context_engine_id,
        context_name=context_name,
        security_level=_security_level_from_flags(flags),
    )


def is_discovery_probe(decoded: V3DecodedDatagram | bytes) -> bool:
    """Whether *decoded* is a standard RFC 3414 empty-engineID discovery probe."""
    try:
        datagram = _as_decoded(decoded)
    except ProtocolError:
        return False
    view = datagram.view
    if not _has_probe_header(view):
        return False

    try:
        context_engine_id, context_name, probe = decode_scoped_pdu(view.msg_data_bytes)
    except ProtocolError:
        return False
    return _has_probe_payload(context_engine_id, context_name, probe)


def _has_probe_header(view: V3MessageView) -> bool:
    if view.msg_flags[0] != MSG_FLAG_REPORTABLE:
        return False
    params = view.usm_params
    return not (
        params.engine_id
        or params.engine_boots != 0
        or params.engine_time != 0
        or params.username
        or params.auth_params
        or params.priv_params
    )


def _has_probe_payload(
    context_engine_id: bytes,
    context_name: bytes,
    probe: Pdu,
) -> bool:
    if context_engine_id or context_name or probe.pdu_type is not PduType.GET:
        return False
    # Accept standard RFC 3414 empty-varbind discovery probes as well as
    # legacy single-varbind usmStatsUnknownEngineIDs.0 probes.
    if not probe.varbinds:
        return True
    if len(probe.varbinds) == 1:
        varbind = probe.varbinds[0]
        return varbind.oid == _DISCOVERY_PROBE_OID and isinstance(varbind.value, NullValue)
    return False


def encode_discovery_report(
    decoded: V3DecodedDatagram | bytes,
    *,
    local_engine: UsmLocalEngine,
    engine_time: int | None = None,
    unknown_engine_ids_count: int = 1,
) -> bytes:
    """Encode an RFC 3414 discovery REPORT for an empty-engineID probe.

    Sets ``contextEngineID = local_engine.engine_id`` and populates
    ``usmStatsUnknownEngineIDs.0`` with *unknown_engine_ids_count*.
    """
    view, _context_engine_id, context_name, probe = _decode_discovery_probe(decoded)
    return encode_unknown_engine_id_report(
        view,
        request_id=probe.request_id,
        context_name=context_name,
        local_engine=local_engine,
        engine_time=engine_time,
        count=unknown_engine_ids_count,
    )


def encode_unknown_engine_id_report(
    view: V3MessageView,
    *,
    request_id: int,
    local_engine: UsmLocalEngine,
    context_name: bytes = b"",
    engine_time: int | None = None,
    count: int = 1,
) -> bytes:
    """Encode a ``usmStatsUnknownEngineIDs`` REPORT message."""
    effective_engine_time = engine_time if engine_time is not None else local_engine.engine_time
    report_pdu = Pdu(
        pdu_type=PduType.REPORT,
        request_id=request_id,
        error_status=0,
        error_index=0,
        varbinds=(
            RawVarBind(
                oid=_USM_STATS_UNKNOWN_ENGINE_IDS_OID,
                value=Counter32Value(count & 0xFFFFFFFF),
            ),
        ),
    )
    scoped = encode_scoped_pdu(local_engine.engine_id, context_name, report_pdu)
    return encode_v3_message(
        msg_id=view.msg_id,
        msg_max_size=_MAX_MSG_SIZE,
        flags=0,
        usm_params=UsmParams(
            engine_id=local_engine.engine_id,
            engine_boots=local_engine.engine_boots,
            engine_time=effective_engine_time,
            username=b"",
            auth_params=b"",
            priv_params=b"",
        ),
        msg_data_bytes=scoped,
    )


def encode_not_in_time_windows_report(
    envelope: V3NotificationEnvelope,
    *,
    user: UsmUser,
    local_engine: UsmLocalEngine,
    codec: UsmModel | None = None,
    engine_time: int | None = None,
    count: int = 1,
) -> bytes:
    """Encode an authenticated cleartext ``usmStatsNotInTimeWindows`` REPORT."""
    effective_engine_time = engine_time if engine_time is not None else local_engine.engine_time
    report_pdu = Pdu(
        pdu_type=PduType.REPORT,
        request_id=envelope.pdu.request_id,
        error_status=0,
        error_index=0,
        varbinds=(
            RawVarBind(
                oid=_USM_STATS_NOT_IN_TIME_WINDOWS_OID,
                value=Counter32Value(count & 0xFFFFFFFF),
            ),
        ),
    )
    scoped = encode_scoped_pdu(local_engine.engine_id, envelope.context_name, report_pdu)
    codec = _usm_codec(user=user, local_engine=local_engine) if codec is None else codec
    auth_enabled = user.auth_protocol is not AuthProtocol.NONE
    flags = MSG_FLAG_AUTH if auth_enabled else 0
    auth_params = b"\x00" * codec._auth_tag_len() if auth_enabled else b""
    raw = encode_v3_message(
        msg_id=envelope.view.msg_id,
        msg_max_size=_MAX_MSG_SIZE,
        flags=flags,
        usm_params=UsmParams(
            engine_id=local_engine.engine_id,
            engine_boots=local_engine.engine_boots,
            engine_time=effective_engine_time,
            username=user.username.encode(),
            auth_params=auth_params,
            priv_params=b"",
        ),
        msg_data_bytes=scoped,
    )
    if auth_enabled:
        raw = codec._stamp_auth(raw, local_engine.engine_id)
    return raw


def encode_inform_response(
    envelope: V3NotificationEnvelope,
    *,
    user: UsmUser,
    local_engine: UsmLocalEngine,
    codec: UsmModel | None = None,
    engine_time: int | None = None,
) -> bytes:
    """Encode a USM RESPONSE that acknowledges an INFORM request.

    ``codec`` supplies a persistent :class:`UsmModel` so the listener hot path
    reuses its localized-key caches across informs (a fresh one-shot model is
    built when omitted, as in offline use). ``engine_time`` overrides
    ``local_engine.engine_time`` — the listener passes its monotonic-advanced
    current engine time; it is used both for the message header and for the
    privacy IV, so the receiver can decrypt the response.
    """
    if envelope.pdu.pdu_type is not PduType.INFORM_REQUEST:
        raise ProtocolError(
            f"Inform response requires INFORM-REQUEST, found {envelope.pdu.pdu_type.name}"
        )

    flags = envelope.view.msg_flags[0]
    _validate_security_level(flags, user=user)

    response_pdu = Pdu(
        pdu_type=PduType.RESPONSE,
        request_id=envelope.pdu.request_id,
        error_status=0,
        error_index=0,
        varbinds=envelope.pdu.varbinds,
    )
    msg_data = encode_scoped_pdu(
        envelope.context_engine_id,
        envelope.context_name,
        response_pdu,
    )

    codec = _usm_codec(user=user, local_engine=local_engine) if codec is None else codec
    effective_engine_time = engine_time if engine_time is not None else local_engine.engine_time
    outbound_engine = UsmLocalEngine(
        engine_id=local_engine.engine_id,
        engine_boots=local_engine.engine_boots,
        engine_time=effective_engine_time,
    )
    priv_params = b""
    if flags & MSG_FLAG_PRIV:
        priv_params, msg_data = codec._encrypt_scoped_pdu(msg_data, outbound_engine)

    auth_params = b"\x00" * codec._auth_tag_len() if flags & MSG_FLAG_AUTH else b""
    raw = encode_v3_message(
        msg_id=envelope.view.msg_id,
        msg_max_size=_MAX_MSG_SIZE,
        flags=flags & (MSG_FLAG_AUTH | MSG_FLAG_PRIV),
        usm_params=UsmParams(
            engine_id=outbound_engine.engine_id,
            engine_boots=outbound_engine.engine_boots,
            engine_time=outbound_engine.engine_time,
            username=user.username.encode(),
            auth_params=auth_params,
            priv_params=priv_params,
        ),
        msg_data_bytes=msg_data,
    )

    if flags & MSG_FLAG_AUTH:
        raw = codec._stamp_auth(raw, outbound_engine.engine_id)
    return raw


def _security_level_from_flags(flags: int) -> str:
    if flags & MSG_FLAG_PRIV:
        return "authPriv"
    if flags & MSG_FLAG_AUTH:
        return "authNoPriv"
    return "noAuthNoPriv"


def _validate_security_level(flags: int, *, user: UsmUser) -> None:
    if (flags & MSG_FLAG_PRIV) and not (flags & MSG_FLAG_AUTH):
        raise ProtocolError("SNMPv3 privacy requires authentication")
    actual = flags & (MSG_FLAG_AUTH | MSG_FLAG_PRIV)
    expected = _expected_security_flags(user)
    if actual != expected:
        raise ProtocolError(
            "Configured user requires "
            f"{_security_level_from_flags(expected)} messages, "
            f"received {_security_level_from_flags(actual)}"
        )


def _expected_security_flags(user: UsmUser) -> int:
    expected = 0
    if user.auth_protocol is not AuthProtocol.NONE:
        expected |= MSG_FLAG_AUTH
    if user.priv_protocol is not PrivProtocol.NONE:
        expected |= MSG_FLAG_PRIV
    return expected


def _validate_notification_reportable_flag(flags: int, pdu_type: PduType) -> None:
    reportable = bool(flags & MSG_FLAG_REPORTABLE)
    if pdu_type is PduType.SNMPV2_TRAP and reportable:
        raise ProtocolError("SNMPv3 trap notifications must clear reportableFlag")
    if pdu_type is PduType.INFORM_REQUEST and not reportable:
        raise ProtocolError("SNMPv3 inform notifications must set reportableFlag")


def _usm_codec(*, user: UsmUser, local_engine: UsmLocalEngine | None = None) -> UsmModel:
    # Reuse the shared USM auth/priv primitives without carrying over the
    # client-side discovery state machine into the listener-side path.
    return UsmModel(user=user, local_engine=local_engine)


def _decode_discovery_probe(
    decoded: V3DecodedDatagram | bytes,
) -> tuple[V3MessageView, bytes, bytes, Pdu]:
    try:
        datagram = _as_decoded(decoded)
    except ProtocolError as exc:
        raise ProtocolError(f"Invalid discovery probe: {exc}") from exc
    view = datagram.view
    if not _has_probe_header(view):
        raise ProtocolError("Invalid discovery probe")
    try:
        context_engine_id, context_name, probe = decode_scoped_pdu(view.msg_data_bytes)
    except ProtocolError as exc:
        raise ProtocolError(f"Invalid discovery probe: {exc}") from exc
    if not _has_probe_payload(context_engine_id, context_name, probe):
        raise ProtocolError("Invalid discovery probe")

    return (
        view,
        context_engine_id,
        context_name,
        probe,
    )
