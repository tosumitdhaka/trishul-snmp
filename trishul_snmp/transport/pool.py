"""Shared-socket async UDP transport for multiplexed multi-host SNMP polling."""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import ipaddress
import logging
import math
import os
import socket
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from trishul_snmp.errors import (
    AuthenticationError,
    EngineRecoveryReportError,
    ProtocolError,
    RequestTimeoutError,
    TransportError,
)
from trishul_snmp.security.usm import UsmModel
from trishul_snmp.transport._timeout import _expire_request
from trishul_snmp.transport.udp import (
    _IGNORED_UDP_ERRNOS,
    _SOCKET_CLS,
    _apply_socket_buffers,
    _is_transport_closing,
    _probe_udp_route,
    _validate_buffer_size,
    _validate_port,
)
from trishul_snmp.types import SocketAddress
from trishul_snmp.wire.asn1 import _decode_signed_integer
from trishul_snmp.wire.ber import decode_tlv
from trishul_snmp.wire.message import SnmpMessage, decode_message, encode_message
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind
from trishul_snmp.wire.v3message import V3MessageView, decode_v3_message

logger = logging.getLogger(__name__)

_REQUEST_ID_MASK = (1 << 31) - 1
_MSG_ID_MAX = (1 << 31) - 1


def _normalize_peer_ip(host: str) -> str:
    """Normalize an IPv4/IPv6 peer address (unwrapping IPv4-mapped IPv6)."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return str(ip.ipv4_mapped)
    return str(ip)


def _arm_timeout(
    loop: asyncio.AbstractEventLoop,
    future: asyncio.Future[Any],
    timeout: float,
    message: str,
) -> asyncio.TimerHandle:
    return loop.call_later(timeout, _expire_request, future, message)


def _peek_snmp_version(data: bytes) -> int | None:
    """Return the SNMP message version (0, 1, or 3) without full PDU decoding."""
    try:
        tag, content, offset = decode_tlv(data, 0)
        if tag != 0x30 or offset != len(data):
            return None
        ver_tag, ver_content, _ = decode_tlv(content, 0)
        if ver_tag != 0x02:
            return None
        return _decode_signed_integer(ver_content)
    except ProtocolError:
        return None


@dataclass(slots=True)
class _PendingCommunityRequest:
    peer_ip: str
    peer_port: int
    expected_version: int
    expected_community_bytes: bytes
    family: int
    future: asyncio.Future[Pdu]


@dataclass(slots=True)
class _PendingV3Request:
    request_id: int
    model: UsmModel
    family: int
    future: asyncio.Future[Pdu]


@dataclass(slots=True)
class _PendingDiscovery:
    family: int
    future: asyncio.Future[bytes]


class _PoolDatagramProtocol(asyncio.DatagramProtocol):
    def __init__(
        self,
        *,
        family: int,
        max_datagram_size: int,
        closed: asyncio.Future[None],
        is_current: Callable[[_PoolDatagramProtocol], bool],
        on_datagram: Callable[[bytes, str, int], None],
        on_close: Callable[[int, Exception | None], None],
    ) -> None:
        self._family = family
        self._max_datagram_size = max_datagram_size
        self._closed = closed
        self._is_current = is_current
        self._on_datagram = on_datagram
        self._on_close = on_close
        self.transport: asyncio.DatagramTransport | None = None
        self._in_send = False
        self._send_error: Exception | None = None

    def begin_send(self) -> None:
        self._in_send = True
        self._send_error = None

    def end_send(self) -> Exception | None:
        self._in_send = False
        err = self._send_error
        self._send_error = None
        return err

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = cast(asyncio.DatagramTransport, transport)

    def datagram_received(self, data: bytes, addr: tuple[object, ...]) -> None:
        if len(addr) < 2 or not isinstance(addr[0], str) or not isinstance(addr[1], int):
            return
        if len(data) > self._max_datagram_size:
            data = data[: self._max_datagram_size]
        self._on_datagram(data, addr[0], addr[1])

    def error_received(self, exc: Exception) -> None:
        if isinstance(exc, OSError) and exc.errno in _IGNORED_UDP_ERRNOS:
            logger.debug("Shared UDP pool received transient socket error (ignored): %s", exc)
            return
        logger.debug("Shared UDP pool received socket error: %s", exc)
        if self._in_send:
            self._send_error = exc

    def connection_lost(self, exc: Exception | None) -> None:
        try:
            if self._is_current(self):
                self._on_close(self._family, exc)
        finally:
            if not self._closed.done():
                self._closed.set_result(None)


class SharedUdpTransport:
    """Shared unconnected UDP transport multiplexing requests across arbitrary hosts.

    Opens a single IPv4 UDP socket on :meth:`open` and lazily opens a single
    IPv6 UDP socket only when an IPv6 target is polled, maintaining O(1) file
    descriptors regardless of fleet size.
    """

    def __init__(
        self,
        *,
        max_datagram_size: int = 65535,
        rcvbuf: int | None = None,
        sndbuf: int | None = None,
    ) -> None:
        if isinstance(max_datagram_size, bool) or max_datagram_size <= 0:
            raise ValueError("max_datagram_size must be > 0")
        _validate_buffer_size("rcvbuf", rcvbuf)
        _validate_buffer_size("sndbuf", sndbuf)

        self._max_datagram_size = max_datagram_size
        self._rcvbuf = rcvbuf
        self._sndbuf = sndbuf

        self._lock = asyncio.Lock()
        self._v4_transport: asyncio.DatagramTransport | None = None
        self._v4_protocol: _PoolDatagramProtocol | None = None
        self._v4_closed: asyncio.Future[None] | None = None

        self._v6_transport: asyncio.DatagramTransport | None = None
        self._v6_protocol: _PoolDatagramProtocol | None = None
        self._v6_closed: asyncio.Future[None] | None = None

        self._opened = False
        self._issued_request_ids: set[int] = set()
        self._pending_v12: dict[int, _PendingCommunityRequest] = {}
        self._pending_v3: dict[tuple[str, int, int], _PendingV3Request] = {}
        self._pending_discovery: dict[tuple[str, int, int], _PendingDiscovery] = {}
        self._v3_msg_id_counter: int = (int.from_bytes(os.urandom(4), "big") & _MSG_ID_MAX) or 1
        self._addr_cache: dict[tuple[str, int], tuple[int, SocketAddress]] = {}

    @property
    def is_open(self) -> bool:
        """Whether the shared transport is currently open."""
        return self._opened and (
            (self._v4_transport is not None and not _is_transport_closing(self._v4_transport))
            or (self._v6_transport is not None and not _is_transport_closing(self._v6_transport))
        )

    @property
    def socket_count(self) -> int:
        """Number of currently open underlying UDP sockets (at most 1 IPv4 + 1 IPv6)."""
        count = 0
        if self._v4_transport is not None and not _is_transport_closing(self._v4_transport):
            count += 1
        if self._v6_transport is not None and not _is_transport_closing(self._v6_transport):
            count += 1
        return count

    async def open(self) -> None:
        """Open the shared IPv4 UDP datagram transport."""
        async with self._lock:
            if self._opened:
                return
            transport, protocol, closed = await self._open_family_socket(socket.AF_INET)
            self._v4_transport = transport
            self._v4_protocol = protocol
            self._v4_closed = closed
            self._opened = True

    async def close(self) -> None:
        """Close all open shared UDP sockets and fail any remaining in-flight futures."""
        async with self._lock:
            self._opened = False
            v4_transport, v4_closed = self._v4_transport, self._v4_closed
            v6_transport, v6_closed = self._v6_transport, self._v6_closed
            self._v4_transport = None
            self._v4_protocol = None
            self._v4_closed = None
            self._v6_transport = None
            self._v6_protocol = None
            self._v6_closed = None
            self._addr_cache.clear()

        self._fail_all_pending(TransportError("Shared UDP pool transport is closed"))

        # Start both closes before cancellation can interrupt a wait for either family.
        for transport in (v4_transport, v6_transport):
            if transport is not None:
                transport.close()
        for closed in (v4_closed, v6_closed):
            if closed is not None:
                with contextlib.suppress(Exception):
                    await asyncio.shield(closed)

    def _is_current_protocol(self, protocol: _PoolDatagramProtocol) -> bool:
        # A retired endpoint can still receive callbacks after its family socket reopens.
        return protocol is self._v4_protocol or protocol is self._v6_protocol

    async def _open_family_socket(
        self, family: int
    ) -> tuple[asyncio.DatagramTransport, _PoolDatagramProtocol, asyncio.Future[None]]:
        loop = asyncio.get_running_loop()
        sock: socket.socket | None = None
        try:
            sock = socket.socket(family, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            sock.setblocking(False)
            _apply_socket_buffers(sock, rcvbuf=self._rcvbuf, sndbuf=self._sndbuf)
            if family == socket.AF_INET:
                sock.bind(("0.0.0.0", 0))  # noqa: S104 - ephemeral outbound UDP bind
            elif family == socket.AF_INET6:
                sock.bind(("::", 0))
            else:
                raise TransportError(f"Unsupported address family: {family}")

            closed: asyncio.Future[None] = loop.create_future()
            protocol = _PoolDatagramProtocol(
                family=family,
                max_datagram_size=self._max_datagram_size,
                closed=closed,
                is_current=self._is_current_protocol,
                on_datagram=self._handle_inbound_datagram,
                on_close=self._handle_family_closed,
            )

            def _make_protocol(proto: _PoolDatagramProtocol = protocol) -> _PoolDatagramProtocol:
                return proto

            transport, _ = await loop.create_datagram_endpoint(_make_protocol, sock=sock)
        except OSError as exc:
            if sock is not None:
                sock.close()
            raise TransportError(f"Unable to open shared UDP socket (family={family})") from exc
        except BaseException:
            if sock is not None:
                sock.close()
            raise
        return transport, protocol, closed

    async def _ensure_socket(
        self, family: int
    ) -> tuple[asyncio.DatagramTransport, _PoolDatagramProtocol]:
        if not self._opened:
            raise TransportError("Shared UDP pool transport is not open")
        if family == socket.AF_INET:
            if self._v4_transport is None or self._v4_protocol is None:
                raise TransportError("Shared IPv4 UDP socket is not open")
            return self._v4_transport, self._v4_protocol
        if family == socket.AF_INET6:
            if self._v6_transport is not None and self._v6_protocol is not None:
                return self._v6_transport, self._v6_protocol
            async with self._lock:
                if not self._opened:
                    raise TransportError("Shared UDP pool transport is not open")
                if self._v6_transport is None or self._v6_protocol is None:
                    transport, protocol, closed = await self._open_family_socket(socket.AF_INET6)
                    self._v6_transport = transport
                    self._v6_protocol = protocol
                    self._v6_closed = closed
                return self._v6_transport, self._v6_protocol
        raise TransportError(f"Unsupported address family: {family}")

    async def resolve_target(self, host: str, port: int) -> tuple[int, SocketAddress]:
        """Resolve *(host, port)* to ``(family, sockaddr)`` with IP literal fast paths."""
        _validate_port(port)
        key = (host, port)
        cached = self._addr_cache.get(key)
        if cached is not None:
            return cached

        # Fast path for IPv4 literal
        try:
            socket.inet_pton(socket.AF_INET, host)
        except OSError:
            pass
        else:
            resolved: tuple[int, SocketAddress] = (socket.AF_INET, (host, port))
            self._addr_cache[key] = resolved
            return resolved

        # Fast path for IPv6 literal
        try:
            socket.inet_pton(socket.AF_INET6, host)
        except OSError:
            pass
        else:
            resolved = (socket.AF_INET6, (host, port, 0, 0))
            self._addr_cache[key] = resolved
            return resolved

        loop = asyncio.get_running_loop()
        try:
            infos = await loop.getaddrinfo(
                host,
                port,
                type=socket.SOCK_DGRAM,
                proto=socket.IPPROTO_UDP,
            )
        except OSError as exc:
            raise TransportError(f"Unable to resolve UDP target {host}:{port}") from exc
        if not infos:
            raise TransportError(f"Unable to resolve UDP target {host}:{port}")

        last_error: OSError | None = None
        for family, socktype, proto, _, sockaddr in infos:
            if family not in (socket.AF_INET, socket.AF_INET6):
                continue
            try:
                if _SOCKET_CLS is socket.socket:
                    _probe_udp_route(family, socktype, proto, sockaddr)
            except OSError as exc:
                last_error = exc
                continue
            resolved = (family, cast(SocketAddress, sockaddr))
            self._addr_cache[key] = resolved
            return resolved

        raise TransportError(f"Unable to route UDP target {host}:{port}") from last_error

    def _new_request_id(self) -> int:
        while True:
            request_id = int.from_bytes(os.urandom(4), "big") & _REQUEST_ID_MASK
            if request_id != 0 and request_id not in self._issued_request_ids:
                self._issued_request_ids.add(request_id)
                return request_id

    def _next_v3_msg_id_seed(self) -> int:
        """Return a pool-unique seed so ``UsmModel._next_msg_id()`` never collides."""
        seed = self._v3_msg_id_counter
        self._v3_msg_id_counter = (seed % _MSG_ID_MAX) + 1
        return seed

    def _send_datagram(
        self,
        transport: asyncio.DatagramTransport,
        protocol: _PoolDatagramProtocol,
        data: bytes,
        addr: SocketAddress,
    ) -> None:
        if _is_transport_closing(transport):
            raise TransportError("Shared UDP pool transport is closed")
        protocol.begin_send()
        try:
            transport.sendto(data, addr)
        except OSError as exc:
            raise TransportError("Failed to send UDP datagram") from exc
        finally:
            send_error = protocol.end_send()
        if send_error is not None:
            raise TransportError("Failed to send UDP datagram") from send_error

    async def send_community_pdu(
        self,
        *,
        host: str,
        port: int,
        version: int,
        community: str,
        pdu_type: PduType,
        varbinds: tuple[RawVarBind, ...],
        error_status: int = 0,
        error_index: int = 0,
        timeout: float,
        retries: int,
    ) -> Pdu:
        """Send an SNMPv1 or SNMPv2c PDU over the shared socket and await its response."""
        self._validate_retry_params(timeout, retries)
        family, addr = await self.resolve_target(host, port)
        peer_ip = _normalize_peer_ip(addr[0])
        transport, protocol = await self._ensure_socket(family)

        request_id = self._new_request_id()
        try:
            pdu = Pdu(
                pdu_type=pdu_type,
                request_id=request_id,
                error_status=error_status,
                error_index=error_index,
                varbinds=varbinds,
            )
            encoded = encode_message(SnmpMessage(version=version, community=community, pdu=pdu))
            community_bytes = community.encode("utf-8", errors="surrogateescape")

            attempts = retries + 1
            last_timeout: RequestTimeoutError | None = None
            loop = asyncio.get_running_loop()
            for _ in range(attempts):
                future: asyncio.Future[Pdu] = loop.create_future()
                pending = _PendingCommunityRequest(
                    peer_ip=peer_ip,
                    peer_port=port,
                    expected_version=version,
                    expected_community_bytes=community_bytes,
                    family=family,
                    future=future,
                )
                self._pending_v12[request_id] = pending
                timer = _arm_timeout(
                    loop,
                    future,
                    timeout,
                    "SNMP request timed out waiting for a response",
                )
                try:
                    self._send_datagram(transport, protocol, encoded, addr)
                    try:
                        return await future
                    except RequestTimeoutError as exc:
                        last_timeout = exc
                finally:
                    timer.cancel()
                    if self._pending_v12.get(request_id) is pending:
                        del self._pending_v12[request_id]
            if last_timeout is None:
                raise RuntimeError("SNMP retry loop exited without timeout")
            raise last_timeout
        finally:
            self._issued_request_ids.discard(request_id)

    async def discover_v3_engine(
        self,
        *,
        host: str,
        port: int,
        model: UsmModel,
        timeout: float,
        retries: int,
    ) -> None:
        """Perform RFC 3414 engine discovery for *model* over the shared socket."""
        self._validate_retry_params(timeout, retries)
        family, addr = await self.resolve_target(host, port)
        peer_ip = _normalize_peer_ip(addr[0])
        transport, protocol = await self._ensure_socket(family)

        attempts = retries + 1
        last_timeout: RequestTimeoutError | None = None
        loop = asyncio.get_running_loop()
        for _ in range(attempts):
            model._msg_id_counter = self._next_v3_msg_id_seed()
            probe = model._build_discovery_probe()
            expected_msg_id = model._msg_id_counter
            key = (peer_ip, port, expected_msg_id)
            future: asyncio.Future[bytes] = loop.create_future()
            entry = _PendingDiscovery(family=family, future=future)
            self._pending_discovery[key] = entry
            timer = _arm_timeout(
                loop,
                future,
                timeout,
                "SNMP discovery timed out waiting for a response",
            )
            try:
                self._send_datagram(transport, protocol, probe, addr)
                try:
                    response_data = await future
                except RequestTimeoutError as exc:
                    last_timeout = exc
                    continue
                model._parse_discovery_response(response_data, expected_msg_id=expected_msg_id)
                return
            finally:
                timer.cancel()
                if self._pending_discovery.get(key) is entry:
                    del self._pending_discovery[key]
        if last_timeout is None:
            raise RuntimeError("SNMP discovery retry loop exited without timeout")
        raise last_timeout

    async def send_v3_pdu(
        self,
        *,
        host: str,
        port: int,
        model: UsmModel,
        pdu_type: PduType,
        varbinds: tuple[RawVarBind, ...],
        error_status: int = 0,
        error_index: int = 0,
        timeout: float,
        retries: int,
    ) -> Pdu:
        """Send an SNMPv3 USM PDU over the shared socket with fresh msgID per retry."""
        self._validate_retry_params(timeout, retries)
        family, addr = await self.resolve_target(host, port)
        peer_ip = _normalize_peer_ip(addr[0])
        transport, protocol = await self._ensure_socket(family)

        request_id = self._new_request_id()
        pdu = Pdu(
            pdu_type=pdu_type,
            request_id=request_id,
            error_status=error_status,
            error_index=error_index,
            varbinds=varbinds,
        )

        attempts = retries + 1
        last_timeout: RequestTimeoutError | None = None
        loop = asyncio.get_running_loop()
        try:
            for _ in range(attempts):
                model._msg_id_counter = self._next_v3_msg_id_seed()
                encoded = model.wrap_pdu(pdu)
                msg_id = model._msg_id_counter
                key = (peer_ip, port, msg_id)
                future: asyncio.Future[Pdu] = loop.create_future()
                pending = _PendingV3Request(
                    request_id=request_id,
                    model=model,
                    family=family,
                    future=future,
                )
                self._pending_v3[key] = pending
                timer = _arm_timeout(
                    loop,
                    future,
                    timeout,
                    "SNMP request timed out waiting for a response",
                )
                try:
                    self._send_datagram(transport, protocol, encoded, addr)
                    try:
                        return await future
                    except RequestTimeoutError as exc:
                        last_timeout = exc
                finally:
                    timer.cancel()
                    if self._pending_v3.get(key) is pending:
                        del self._pending_v3[key]
            if last_timeout is None:
                raise RuntimeError("SNMP retry loop exited without timeout")
            raise last_timeout
        finally:
            self._issued_request_ids.discard(request_id)

    @staticmethod
    def _validate_retry_params(timeout: float, retries: int) -> None:
        if isinstance(timeout, bool) or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be > 0 and finite")
        if isinstance(retries, bool) or retries < 0:
            raise ValueError("retries cannot be negative")

    def _handle_inbound_datagram(self, data: bytes, source_ip: str, source_port: int) -> None:
        if not self._pending_v12 and not self._pending_v3 and not self._pending_discovery:
            return

        normalized_ip = _normalize_peer_ip(source_ip)
        # With no other protocol in flight, the community decoder validates the
        # envelope/version itself; retain the version router for mixed workloads.
        if self._pending_v12 and not self._pending_v3 and not self._pending_discovery:
            self._dispatch_community_datagram(data, normalized_ip, source_port)
            return
        version = _peek_snmp_version(data)
        if version in (0, 1):
            self._dispatch_community_datagram(data, normalized_ip, source_port)
        elif version == 3:
            self._dispatch_v3_datagram(data, normalized_ip, source_port)

    def _dispatch_community_datagram(self, data: bytes, source_ip: str, source_port: int) -> None:
        if not self._pending_v12:
            return
        try:
            message = decode_message(data)
        except ProtocolError:
            return
        pending = self._pending_v12.get(message.pdu.request_id)
        if pending is None or pending.peer_port != source_port or pending.peer_ip != source_ip:
            return
        if message.version != pending.expected_version:
            return
        incoming_community = message.community.encode("utf-8", errors="surrogateescape")
        if not hmac.compare_digest(incoming_community, pending.expected_community_bytes):
            return
        if message.pdu.pdu_type != PduType.RESPONSE:
            if not pending.future.done():
                pending.future.set_exception(
                    ProtocolError(f"Expected RESPONSE PDU, received {message.pdu.pdu_type.name}")
                )
            return
        if not pending.future.done():
            pending.future.set_result(message.pdu)

    def _dispatch_v3_datagram(self, data: bytes, source_ip: str, source_port: int) -> None:
        if not self._pending_v3 and not self._pending_discovery:
            return
        try:
            view = decode_v3_message(data)
        except ProtocolError:
            return

        key = (source_ip, source_port, view.msg_id)
        disc_entry = self._pending_discovery.get(key)
        if disc_entry is not None:
            if not disc_entry.future.done():
                disc_entry.future.set_result(data)
            return

        pending = self._pending_v3.get(key)
        if pending is not None:
            self._resolve_v3_pending(pending, data, view=view)

    @staticmethod
    def _resolve_v3_pending(
        pending: _PendingV3Request,
        data: bytes,
        *,
        view: V3MessageView | None = None,
    ) -> None:
        epoch_before = pending.model.engine_recovery_epoch
        try:
            pdu = pending.model.unwrap_message(data, _view=view)
        except AuthenticationError as exc:
            if not pending.future.done():
                pending.future.set_exception(exc)
            return
        except ProtocolError:
            return

        if pdu is None:
            if pending.model.engine_recovery_epoch > epoch_before and not pending.future.done():
                pending.future.set_exception(
                    EngineRecoveryReportError(
                        "SNMPv3 engine-recovery REPORT received; retry the request "
                        "after adopting the peer's engine state",
                        report=data,
                    )
                )
            return

        if pdu.request_id != pending.request_id or pending.future.done():
            return
        if pdu.pdu_type != PduType.RESPONSE:
            pending.future.set_exception(
                ProtocolError(f"Expected RESPONSE PDU, received {pdu.pdu_type.name}")
            )
            return
        pending.future.set_result(pdu)

    def _handle_family_closed(self, family: int, exc: Exception | None) -> None:
        err = TransportError("Shared UDP pool transport is closed")
        if exc is not None:
            err.__cause__ = exc

        for req_id, pending_c in list(self._pending_v12.items()):
            if pending_c.family == family:
                if not pending_c.future.done():
                    pending_c.future.set_exception(err)
                self._pending_v12.pop(req_id, None)
        for key, pending_v3 in list(self._pending_v3.items()):
            if pending_v3.family == family:
                if not pending_v3.future.done():
                    pending_v3.future.set_exception(err)
                self._pending_v3.pop(key, None)
        for key, disc_entry in list(self._pending_discovery.items()):
            if disc_entry.family == family:
                if not disc_entry.future.done():
                    disc_entry.future.set_exception(err)
                self._pending_discovery.pop(key, None)

    def _fail_all_pending(self, exc: Exception) -> None:
        for pending_c in list(self._pending_v12.values()):
            if not pending_c.future.done():
                pending_c.future.set_exception(exc)
        self._pending_v12.clear()
        for pending_v3 in list(self._pending_v3.values()):
            if not pending_v3.future.done():
                pending_v3.future.set_exception(exc)
        self._pending_v3.clear()
        for disc_entry in list(self._pending_discovery.values()):
            if not disc_entry.future.done():
                disc_entry.future.set_exception(exc)
        self._pending_discovery.clear()
