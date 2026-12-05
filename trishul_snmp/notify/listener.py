"""Async SNMP notification listeners."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping, Sequence
from types import TracebackType

from trishul_snmp.errors import AuthenticationError, ProtocolError, TransportError
from trishul_snmp.mib.bundle import MibBundle
from trishul_snmp.notify.events import (
    NotificationEvent,
    notification_event_from_message,
    notification_event_from_v3_envelope,
)
from trishul_snmp.notify.v3 import (
    _MAX_ENGINE_BOOTS,
    _TIME_WINDOW_SECONDS,
    DropReason,
    V3DecodedDatagram,
    V3NotificationEnvelope,
    V3ReceiveVerdict,
    V3ReplayGuard,
    classify_v3_unmatched,
    decode_v3_notification_message,
    drop_reason_from_verdict,
    encode_discovery_report,
    encode_inform_response,
    encode_not_in_time_windows_report,
    encode_unknown_engine_id_report,
    is_discovery_probe,
)
from trishul_snmp.security.usm import (
    UsmLocalEngine,
    UsmModel,
    UsmUser,
    _clamp_engine_time,
)
from trishul_snmp.transport.udp import UdpServer
from trishul_snmp.types import SocketAddress
from trishul_snmp.wire.asn1 import _decode_signed_integer
from trishul_snmp.wire.ber import decode_tlv
from trishul_snmp.wire.message import (
    SNMP_V1_VERSION,
    SNMP_V2C_VERSION,
    SnmpMessage,
    decode_message,
    encode_message,
)
from trishul_snmp.wire.pdu import Pdu, PduType
from trishul_snmp.wire.v3message import MSG_FLAG_AUTH, MSG_FLAG_REPORTABLE

logger = logging.getLogger(__name__)

_DROP_LOG_INTERVAL_SECONDS = 5.0


class _BaseNotificationListener:
    def __init__(
        self,
        *,
        host: str,
        port: int,
        bundle: MibBundle | None,
        on_error: Callable[[DropReason, SocketAddress, bytes], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._bundle = bundle
        self._server = UdpServer(host, port)
        self._closed = False
        self._on_error = on_error
        self._clock = clock
        self._drop_total = 0
        self._drop_counts: dict[DropReason, int] = {}
        self._drop_log_last: dict[DropReason, float] = {}

    async def __aenter__(self) -> _BaseNotificationListener:
        await self.open()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        del exc_type, exc, tb
        await self.close()

    def __aiter__(self) -> _BaseNotificationListener:
        return self

    async def __anext__(self) -> NotificationEvent:
        try:
            return await self.receive()
        except TransportError:
            if self._closed:
                raise StopAsyncIteration from None
            raise

    @property
    def local_address(self) -> SocketAddress | None:
        return self._server.local_address

    async def open(self) -> None:
        """Bind the listener socket."""
        self._closed = False
        await self._server.open()

    async def close(self) -> None:
        """Close the listener socket."""
        self._closed = True
        await self._server.close()

    async def receive(self) -> NotificationEvent:
        raise NotImplementedError

    @property
    def dropped(self) -> int:
        """Total number of datagrams dropped since this listener was created."""
        return self._drop_total

    @property
    def drop_counts(self) -> Mapping[DropReason, int]:
        """Per-reason drop counts for every drop reason observed so far."""
        return dict(self._drop_counts)

    def _handle_drop(
        self,
        *,
        reason: DropReason,
        source_address: SocketAddress,
        data: bytes,
    ) -> None:
        """Count, warn about, and report a datagram that must be dropped."""
        self._drop_total += 1
        self._drop_counts[reason] = self._drop_counts.get(reason, 0) + 1
        self._log_drop(reason=reason, source_address=source_address, data=data)
        self._notify_drop(reason=reason, source_address=source_address, data=data)

    def _log_drop(
        self,
        *,
        reason: DropReason,
        source_address: SocketAddress,
        data: bytes,
    ) -> None:
        now = self._clock()
        last = self._drop_log_last.get(reason)
        if last is not None and now - last < _DROP_LOG_INTERVAL_SECONDS:
            return
        self._drop_log_last[reason] = now
        logger.warning(
            "Dropping SNMP notification from %s: reason=%s, data_prefix=0x%s",
            _format_source(source_address),
            reason.value,
            data[:8].hex(),
        )

    def _notify_drop(
        self,
        *,
        reason: DropReason,
        source_address: SocketAddress,
        data: bytes,
    ) -> None:
        if self._on_error is None:
            return
        try:
            self._on_error(reason, source_address, data[:8])
        except Exception:
            logger.debug("on_error callback failed for %s drop", reason.value, exc_info=True)


class SnmpNotificationListener(_BaseNotificationListener):
    """Async iterator-style SNMPv1 and SNMPv2c trap and inform listener.

    The same listener serves both community-based versions: v2c traps and
    informs surface unchanged, and v1 Trap-PDUs from legacy devices surface
    with their Trap-PDU metadata. Community allow-listing applies to both
    versions.
    """

    def __init__(
        self,
        *,
        host: str = "0.0.0.0",
        port: int = 162,
        communities: Sequence[str] | None = None,
        bundle: MibBundle | None = None,
        on_error: Callable[[DropReason, SocketAddress, bytes], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(
            host=host,
            port=port,
            bundle=bundle,
            on_error=on_error,
            clock=clock,
        )
        self._communities = _normalize_communities(communities)

    async def receive(self) -> NotificationEvent:
        """Wait for the next matching trap or inform event."""
        while True:
            datagram = await self._server.receive()
            try:
                message = decode_message(datagram.data)
            except ProtocolError:
                self._handle_drop(
                    reason=_classify_v2c_drop(datagram.data),
                    source_address=datagram.source_address,
                    data=datagram.data,
                )
                continue
            if not _community_allowed(communities=self._communities, community=message.community):
                self._handle_drop(
                    reason=DropReason.WRONG_COMMUNITY,
                    source_address=datagram.source_address,
                    data=datagram.data,
                )
                continue
            if message.pdu.pdu_type not in {
                PduType.TRAP,
                PduType.SNMPV2_TRAP,
                PduType.INFORM_REQUEST,
            }:
                self._handle_drop(
                    reason=DropReason.NOT_NOTIFICATION,
                    source_address=datagram.source_address,
                    data=datagram.data,
                )
                continue
            if message.pdu.pdu_type is PduType.INFORM_REQUEST:
                await self._send_inform_ack(message, datagram.source_address)
            return notification_event_from_message(
                message,
                source_address=datagram.source_address,
                bundle=self._bundle,
            )

    async def _send_inform_ack(self, message: SnmpMessage, addr: SocketAddress) -> None:
        response = SnmpMessage(
            version=message.version,
            community=message.community,
            pdu=Pdu(
                pdu_type=PduType.RESPONSE,
                request_id=message.pdu.request_id,
                error_status=0,
                error_index=0,
                varbinds=message.pdu.varbinds,
            ),
        )
        await self._server.sendto(encode_message(response), addr)


class V3NotificationListener(_BaseNotificationListener):
    """Async iterator-style SNMPv3 notification listener for one configured user."""

    def __init__(
        self,
        *,
        host: str = "0.0.0.0",
        port: int = 162,
        user: UsmUser,
        local_engine: UsmLocalEngine,
        bundle: MibBundle | None = None,
        on_error: Callable[[DropReason, SocketAddress, bytes], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(
            host=host,
            port=port,
            bundle=bundle,
            on_error=on_error,
            clock=clock,
        )
        self._user = user
        self._local_engine = local_engine
        # The replay guard shares the listener's clock so a sender advancing
        # engineTime with the same (possibly fake/test) clock stays inside the
        # ±150 s acceptance window.
        self._replay_guard = V3ReplayGuard(clock=self._clock)
        # Persistent USM codec: its localized-key caches survive across
        # datagrams so the RFC 3414 key derivations run once per engine
        # instead of once per packet (decode, discovery REPORT, inform
        # RESPONSE). Caches are bounded LRU per engine.
        self._codec = UsmModel(user=user, local_engine=local_engine)
        # Monotonic anchor for the local authoritative engine time; discovery
        # REPORTs and inform RESPONSEs carry the configured time advanced by
        # the elapsed monotonic time so they stay inside the receiver's
        # ±150 s acceptance window.
        self._local_engine_anchor: float = self._clock()
        self._unknown_engine_ids_count: int = 0
        self._not_in_time_windows_count: int = 0

    def _current_engine_time(self) -> int:
        """Advance the configured local engine time with the monotonic clock.

        RFC 3414 requires the authoritative engine's current time in every
        message; anchoring the configured ``engine_time`` to the listener's
        monotonic clock keeps discovery REPORTs and inform RESPONSEs advancing
        in lockstep with the receiver's :class:`V3ReplayGuard` window. The
        counter is clamped to ``2**31 - 1``; callers are responsible for
        persisting ``engine_boots`` across restarts.
        """
        elapsed = int(self._clock() - self._local_engine_anchor)
        return _clamp_engine_time(self._local_engine.engine_time + elapsed)

    def _next_unknown_engine_ids_count(self) -> int:
        self._unknown_engine_ids_count = (self._unknown_engine_ids_count + 1) & 0xFFFFFFFF
        return self._unknown_engine_ids_count

    def _next_not_in_time_windows_count(self) -> int:
        self._not_in_time_windows_count = (self._not_in_time_windows_count + 1) & 0xFFFFFFFF
        return self._not_in_time_windows_count

    async def receive(self) -> NotificationEvent:
        """Wait for the next matching SNMPv3 trap or inform event."""
        while True:
            datagram = await self._server.receive()
            try:
                decoded = V3DecodedDatagram.decode(datagram.data)
            except ProtocolError:
                self._handle_drop(
                    reason=DropReason.UNDECODABLE_BER,
                    source_address=datagram.source_address,
                    data=datagram.data,
                )
                continue
            if is_discovery_probe(decoded):
                try:
                    report = encode_discovery_report(
                        decoded,
                        local_engine=self._local_engine,
                        engine_time=self._current_engine_time(),
                        unknown_engine_ids_count=self._next_unknown_engine_ids_count(),
                    )
                except ProtocolError:
                    self._handle_drop(
                        reason=DropReason.UNDECODABLE_BER,
                        source_address=datagram.source_address,
                        data=datagram.data,
                    )
                    continue
                await self._server.sendto(report, datagram.source_address)
                continue

            try:
                envelope = decode_v3_notification_message(
                    decoded,
                    user=self._user,
                    codec=self._codec,
                )
            except AuthenticationError:
                view = decoded.view
                if (
                    (view.msg_flags[0] & MSG_FLAG_REPORTABLE)
                    and view.usm_params.username == self._user.username.encode()
                    and view.usm_params.engine_id != self._local_engine.engine_id
                ):
                    report = encode_unknown_engine_id_report(
                        view,
                        request_id=0,
                        local_engine=self._local_engine,
                        engine_time=self._current_engine_time(),
                        count=self._next_unknown_engine_ids_count(),
                    )
                    await self._server.sendto(report, datagram.source_address)
                    self._handle_drop(
                        reason=DropReason.AUTHENTICATION_FAILED,
                        source_address=datagram.source_address,
                        data=datagram.data,
                    )
                    continue
                self._handle_drop(
                    reason=DropReason.AUTHENTICATION_FAILED,
                    source_address=datagram.source_address,
                    data=datagram.data,
                )
                continue
            except ProtocolError:
                self._handle_drop(
                    reason=DropReason.UNDECODABLE_BER,
                    source_address=datagram.source_address,
                    data=datagram.data,
                )
                continue
            if envelope is None:
                self._handle_drop(
                    reason=classify_v3_unmatched(decoded, user=self._user),
                    source_address=datagram.source_address,
                    data=datagram.data,
                )
                continue

            params = envelope.view.usm_params
            flags = envelope.view.msg_flags[0]

            if envelope.pdu.pdu_type is PduType.INFORM_REQUEST:
                # Receiver-authoritative rules (RFC 3414 §3.2.3 & §3.2.7):
                # INFORM_REQUEST must address our local engine_id and fall within
                # our local (engine_boots, engine_time) ± 150s window.
                if params.engine_id != self._local_engine.engine_id:
                    report = encode_unknown_engine_id_report(
                        envelope.view,
                        request_id=envelope.pdu.request_id,
                        context_name=envelope.context_name,
                        local_engine=self._local_engine,
                        engine_time=self._current_engine_time(),
                        count=self._next_unknown_engine_ids_count(),
                    )
                    await self._server.sendto(report, datagram.source_address)
                    self._handle_drop(
                        reason=DropReason.ENGINE_BOOTS_REPLAY,
                        source_address=datagram.source_address,
                        data=datagram.data,
                    )
                    continue
                if flags & MSG_FLAG_AUTH:
                    local_boots = self._local_engine.engine_boots
                    local_time = self._current_engine_time()
                    if (
                        local_boots >= _MAX_ENGINE_BOOTS
                        or params.engine_boots != local_boots
                        or abs(params.engine_time - local_time) > _TIME_WINDOW_SECONDS
                    ):
                        report = encode_not_in_time_windows_report(
                            envelope,
                            user=self._user,
                            local_engine=self._local_engine,
                            codec=self._codec,
                            engine_time=local_time,
                            count=self._next_not_in_time_windows_count(),
                        )
                        await self._server.sendto(report, datagram.source_address)
                        drop_reason = (
                            DropReason.ENGINE_BOOTS_REPLAY
                            if local_boots >= _MAX_ENGINE_BOOTS
                            or params.engine_boots != local_boots
                            else DropReason.OUTSIDE_TIME_WINDOW
                        )
                        self._handle_drop(
                            reason=drop_reason,
                            source_address=datagram.source_address,
                            data=datagram.data,
                        )
                        continue
                    replay_verdict = self._replay_guard.check_replay_token(
                        engine_id=params.engine_id,
                        engine_boots=params.engine_boots,
                        engine_time=params.engine_time,
                        username=self._user.username,
                        salt=params.priv_params,
                        msg_id=envelope.view.msg_id,
                        auth_params=params.auth_params,
                    )
                    if replay_verdict is not V3ReceiveVerdict.ACCEPT:
                        self._handle_drop(
                            reason=drop_reason_from_verdict(replay_verdict),
                            source_address=datagram.source_address,
                            data=datagram.data,
                        )
                        continue
                await self._send_inform_ack(envelope, datagram.source_address)
            else:
                # Sender-authoritative rules for SNMPV2_TRAP.
                verdict = self._replay_guard.check(
                    engine_id=params.engine_id,
                    engine_boots=params.engine_boots,
                    engine_time=params.engine_time,
                    username=self._user.username,
                    salt=params.priv_params,
                    flags=flags,
                    msg_id=envelope.view.msg_id,
                    auth_params=params.auth_params,
                )
                if verdict is not V3ReceiveVerdict.ACCEPT:
                    self._handle_drop(
                        reason=drop_reason_from_verdict(verdict),
                        source_address=datagram.source_address,
                        data=datagram.data,
                    )
                    continue

            return notification_event_from_v3_envelope(
                envelope,
                source_address=datagram.source_address,
                bundle=self._bundle,
            )

    async def _send_inform_ack(
        self,
        envelope: V3NotificationEnvelope,
        addr: SocketAddress,
    ) -> None:
        response = encode_inform_response(
            envelope,
            user=self._user,
            local_engine=self._local_engine,
            codec=self._codec,
            engine_time=self._current_engine_time(),
        )
        await self._server.sendto(response, addr)


V2cNotificationListener = SnmpNotificationListener


def _normalize_communities(communities: Sequence[str] | None) -> frozenset[str] | None:
    if communities is None:
        return None
    return frozenset(value for value in communities if value)


def _community_allowed(*, communities: frozenset[str] | None, community: str) -> bool:
    if communities is None:
        return True
    return community in communities


def _format_source(addr: SocketAddress) -> str:
    return f"{addr[0]}:{addr[1]}"


def _classify_v2c_drop(data: bytes) -> DropReason:
    """Pick the reason a datagram failed the v1/v2c decode path."""
    try:
        version = _peek_message_version(data)
    except ProtocolError:
        return DropReason.UNDECODABLE_BER
    if version not in (SNMP_V1_VERSION, SNMP_V2C_VERSION):
        return DropReason.UNSUPPORTED_VERSION
    return DropReason.UNDECODABLE_BER


def _peek_message_version(data: bytes) -> int:
    """Decode just the version INTEGER of a message, without a full decode."""
    tag, content, _offset = decode_tlv(data, 0)
    if tag != 0x30:
        raise ProtocolError(f"Expected SNMP message SEQUENCE, found 0x{tag:02x}")
    tag, raw, _offset = decode_tlv(content, 0)
    if tag != 0x02:
        raise ProtocolError(f"Expected version INTEGER, found 0x{tag:02x}")
    return _decode_signed_integer(raw)
