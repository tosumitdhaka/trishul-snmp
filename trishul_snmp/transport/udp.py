"""Async UDP client and server transports."""

from __future__ import annotations

import asyncio
import contextlib
import errno
import logging
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

from trishul_snmp.errors import RequestTimeoutError, TransportError
from trishul_snmp.types import SocketAddress

logger = logging.getLogger(__name__)

_DROP_LOG_INTERVAL_SECONDS = 5.0
_DEFAULT_QUEUE_CAPACITY = 1024
_SOCKET_CLS = socket.socket

# Transient ICMP port-unreachable errors on unconnected UDP sockets that must
# not abort unrelated in-flight requests.
_IGNORED_UDP_ERRNOS: frozenset[int] = frozenset(
    code
    for code in (
        errno.ECONNREFUSED,
        getattr(errno, "WSAECONNRESET", None),
    )
    if isinstance(code, int)
)


def _validate_port(port: int) -> None:
    if isinstance(port, bool) or not 0 <= port <= 65535:
        raise ValueError("port must be between 0 and 65535")


def _validate_buffer_size(name: str, value: int | None) -> None:
    if value is not None and (isinstance(value, bool) or value <= 0):
        raise ValueError(f"{name} must be > 0")


def _apply_socket_buffers(
    sock: socket.socket,
    *,
    rcvbuf: int | None,
    sndbuf: int | None,
) -> None:
    if rcvbuf is not None:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, rcvbuf)
    if sndbuf is not None:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, sndbuf)


def _is_transport_closing(transport: asyncio.DatagramTransport) -> bool:
    is_closing = getattr(transport, "is_closing", None)
    return bool(is_closing()) if callable(is_closing) else False


def _probe_udp_route(family: int, socktype: int, proto: int, sockaddr: object) -> None:
    """Verify kernel route reachability for *sockaddr* with a throwaway UDP socket.

    Calling ``connect()`` on a UDP socket performs a local route lookup without
    transmitting any datagram, allowing unreachable IPv6 candidates to fail fast
    and fall back to IPv4 before the unconnected ``DatagramTransport`` is built.
    """
    with _SOCKET_CLS(family, socktype, proto) as probe:
        probe.setblocking(False)
        probe.connect(sockaddr)  # type: ignore[arg-type]


@dataclass(frozen=True, slots=True)
class _ClientClosed:
    cause: Exception | None = None


@dataclass(frozen=True, slots=True)
class _ClientError:
    cause: Exception


class _ClientDatagramProtocol(asyncio.DatagramProtocol):
    def __init__(
        self,
        queue: asyncio.Queue[bytes | _ClientClosed | _ClientError],
        closed: asyncio.Future[None],
        *,
        max_datagram_size: int,
        remote_port: int,
        on_datagram: Callable[[bytes], bool] | None = None,
        on_close: Callable[[Exception | None], None] | None = None,
        on_error: Callable[[Exception], bool] | None = None,
        on_transport_lost: Callable[[_ClientDatagramProtocol, Exception | None], None]
        | None = None,
    ) -> None:
        self._queue = queue
        self._closed = closed
        self._max_datagram_size = max_datagram_size
        self._remote_port = remote_port
        self.on_datagram = on_datagram
        self.on_close = on_close
        self.on_error = on_error
        self._on_transport_lost = on_transport_lost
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
        if len(addr) < 2 or addr[1] != self._remote_port:
            logger.debug(
                "UDP client dropping datagram from unexpected source %r (expected port %d)",
                addr,
                self._remote_port,
            )
            return
        if len(data) > self._max_datagram_size:
            data = data[: self._max_datagram_size]
        handler = self.on_datagram
        if handler is not None and handler(data):
            return
        try:
            self._queue.put_nowait(data)
        except asyncio.QueueFull:
            logger.debug("UDP client receive queue is full; dropping inbound datagram")

    def error_received(self, exc: Exception) -> None:
        if isinstance(exc, OSError) and exc.errno in _IGNORED_UDP_ERRNOS:
            logger.debug("UDP client received transient socket error (ignored): %s", exc)
            return
        logger.debug("UDP client received socket error: %s", exc)
        if self._in_send:
            self._send_error = exc
            return
        error_handler = self.on_error
        if error_handler is not None and error_handler(exc):
            return
        try:
            self._queue.put_nowait(_ClientError(exc))
        except asyncio.QueueFull:
            logger.debug("UDP client receive queue is full; dropping socket error notification")

    def connection_lost(self, exc: Exception | None) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:  # noqa: PERF203
                break
        with contextlib.suppress(asyncio.QueueFull):
            self._queue.put_nowait(_ClientClosed(exc))
        try:
            if self._on_transport_lost is not None:
                self._on_transport_lost(self, exc)
            if self.on_close is not None:
                self.on_close(exc)
        finally:
            if not self._closed.done():
                # Keep shutdown waiters separate from errors reported to receivers.
                self._closed.set_result(None)


class UdpClient:
    """Async UDP client built on ``loop.create_datagram_endpoint()``.

    Uses an unconnected bound UDP socket so it works uniformly on POSIX
    SelectorEventLoop and Windows ProactorEventLoop, tolerates multi-homed
    agents replying from a different interface address, and ignores transient
    ICMP ``ECONNREFUSED`` errors.
    """

    def __init__(
        self,
        host: str,
        port: int,
        *,
        max_datagram_size: int = 65535,
        rcvbuf: int | None = None,
        sndbuf: int | None = None,
        queue_capacity: int = _DEFAULT_QUEUE_CAPACITY,
    ) -> None:
        _validate_port(port)
        if isinstance(max_datagram_size, bool) or max_datagram_size <= 0:
            raise ValueError("max_datagram_size must be > 0")
        _validate_buffer_size("rcvbuf", rcvbuf)
        _validate_buffer_size("sndbuf", sndbuf)
        if isinstance(queue_capacity, bool) or queue_capacity < 1:
            raise ValueError("queue_capacity must be at least 1")

        self._host = host
        self._port = port
        self._max_datagram_size = max_datagram_size
        self._rcvbuf = rcvbuf
        self._sndbuf = sndbuf
        self._queue_capacity = queue_capacity
        self._open_lock = asyncio.Lock()
        self._transport: asyncio.DatagramTransport | None = None
        self._protocol: _ClientDatagramProtocol | None = None
        self._queue: asyncio.Queue[bytes | _ClientClosed | _ClientError] | None = None
        self._closed: asyncio.Future[None] | None = None
        self._remote_addr: SocketAddress | None = None
        self._connection_lost = False
        self._connection_lost_cause: Exception | None = None
        self._on_datagram: Callable[[bytes], bool] | None = None
        self._on_close: Callable[[Exception | None], None] | None = None
        self._on_error: Callable[[Exception], bool] | None = None

    @property
    def is_open(self) -> bool:
        """Whether the underlying datagram transport is open."""
        return self._transport is not None and not _is_transport_closing(self._transport)

    def _handle_transport_lost(
        self,
        protocol: _ClientDatagramProtocol,
        exc: Exception | None,
    ) -> None:
        if self._protocol is protocol:
            self._transport = None
            self._protocol = None
            self._queue = None
            self._closed = None
            self._remote_addr = None
            self._connection_lost = True
            self._connection_lost_cause = exc

    def set_datagram_handler(
        self,
        on_datagram: Callable[[bytes], bool] | None,
        on_close: Callable[[Exception | None], None] | None = None,
        on_error: Callable[[Exception], bool] | None = None,
    ) -> None:
        """Register an optional push callback for multiplexed dispatch."""
        self._on_datagram = on_datagram
        self._on_close = on_close
        self._on_error = on_error
        if self._protocol is not None:
            self._protocol.on_datagram = on_datagram
            self._protocol.on_close = on_close
            self._protocol.on_error = on_error

    def drain(self) -> int:
        """Discard any queued stale datagrams and return the count discarded."""
        queue = self._queue
        if queue is None:
            return 0
        drained = 0
        while True:
            try:
                item = queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            if isinstance(item, _ClientClosed):
                with contextlib.suppress(asyncio.QueueFull):
                    queue.put_nowait(item)
                break
            drained += 1
        return drained

    async def open(self) -> None:
        """Resolve the target and open the datagram endpoint with address fallback."""
        async with self._open_lock:
            if self.is_open:
                return

            # connection_lost fails pending requests in the shared dispatcher.
            # Let the old endpoint notify it before publishing a new endpoint.
            await self._wait_for_close()

            loop = asyncio.get_running_loop()
            try:
                infos = await loop.getaddrinfo(
                    self._host,
                    self._port,
                    type=socket.SOCK_DGRAM,
                    proto=socket.IPPROTO_UDP,
                )
            except OSError as exc:
                raise TransportError(
                    f"Unable to resolve UDP target {self._host}:{self._port}"
                ) from exc
            if not infos:
                raise TransportError(f"Unable to resolve UDP target {self._host}:{self._port}")

            last_error: OSError | None = None
            for family, socktype, proto, _, sockaddr in infos:
                sock: socket.socket | None = None
                try:
                    sock = socket.socket(family, socktype, proto)
                    sock.setblocking(False)
                    _apply_socket_buffers(sock, rcvbuf=self._rcvbuf, sndbuf=self._sndbuf)
                    if family == socket.AF_INET:
                        sock.bind(("0.0.0.0", 0))  # noqa: S104 - ephemeral outbound UDP bind
                    elif family == socket.AF_INET6:
                        sock.bind(("::", 0))
                    if isinstance(sock, _SOCKET_CLS):
                        _probe_udp_route(family, socktype, proto, sockaddr)

                    queue: asyncio.Queue[bytes | _ClientClosed | _ClientError] = asyncio.Queue(
                        maxsize=self._queue_capacity
                    )
                    closed = loop.create_future()
                    protocol = _ClientDatagramProtocol(
                        queue,
                        closed,
                        max_datagram_size=self._max_datagram_size,
                        remote_port=self._port,
                        on_datagram=self._on_datagram,
                        on_close=self._on_close,
                        on_error=self._on_error,
                        on_transport_lost=self._handle_transport_lost,
                    )

                    def _make_protocol(
                        proto: _ClientDatagramProtocol = protocol,
                    ) -> _ClientDatagramProtocol:
                        return proto

                    transport, _ = await loop.create_datagram_endpoint(
                        _make_protocol,
                        sock=sock,
                    )
                except OSError as exc:
                    last_error = exc
                    if sock is not None:
                        sock.close()
                    continue
                except BaseException:
                    if sock is not None:
                        sock.close()
                    raise

                self._transport = transport
                self._protocol = protocol
                self._queue = queue
                self._closed = closed
                self._remote_addr = cast(SocketAddress, sockaddr)
                self._connection_lost = False
                self._connection_lost_cause = None
                return

            raise TransportError(
                f"Unable to open UDP socket for {self._host}:{self._port}"
            ) from last_error

    async def close(self) -> None:
        """Close the underlying datagram transport if present."""
        async with self._open_lock:
            transport = self._transport
            self._transport = None
            self._protocol = None
            self._queue = None
            self._remote_addr = None
            self._connection_lost = False
            self._connection_lost_cause = None

            if transport is not None:
                transport.close()
            await self._wait_for_close()

    async def _wait_for_close(self) -> None:
        # A cancelled close or open must leave the completion future available
        # for the next caller to wait for the same endpoint.
        if self._closed is not None:
            await asyncio.shield(self._closed)
            self._closed = None

    async def send(self, data: bytes) -> None:
        """Send a datagram to the resolved remote target."""
        if (
            self._transport is None
            or self._protocol is None
            or self._remote_addr is None
            or _is_transport_closing(self._transport)
        ):
            raise TransportError("UDP client is not open")
        protocol = self._protocol
        protocol.begin_send()
        try:
            self._transport.sendto(data, self._remote_addr)
        except OSError as exc:
            raise TransportError("Failed to send UDP datagram") from exc
        finally:
            send_error = protocol.end_send()
        if send_error is not None:
            raise TransportError("Failed to send UDP datagram") from send_error

    async def receive(self, timeout: float) -> bytes:
        """Receive the next queued datagram with a timeout."""
        queue = self._queue
        if queue is None:
            if self._connection_lost:
                raise TransportError("UDP client is closed") from self._connection_lost_cause
            raise TransportError("UDP client is not open")
        try:
            item = await asyncio.wait_for(queue.get(), timeout=timeout)
        except (asyncio.TimeoutError, TimeoutError) as exc:
            raise RequestTimeoutError("SNMP request timed out waiting for a response") from exc
        if isinstance(item, _ClientClosed):
            # Re-enqueue sentinel so any other concurrent waiters also wake up.
            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait(item)
            raise TransportError("UDP client is closed") from item.cause
        if isinstance(item, _ClientError):
            raise TransportError("UDP transport error") from item.cause
        return item


@dataclass(frozen=True, slots=True)
class ReceivedDatagram:
    """Inbound UDP datagram received by a bound server transport."""

    data: bytes
    source_address: SocketAddress


@dataclass(frozen=True, slots=True)
class _ServerClosed:
    cause: Exception | None = None


class _QueueingDatagramProtocol(asyncio.DatagramProtocol):
    def __init__(
        self,
        queue: asyncio.Queue[ReceivedDatagram | _ServerClosed],
        closed: asyncio.Future[None],
        on_drop: Callable[[], None] | None = None,
    ) -> None:
        self._queue = queue
        self._closed = closed
        self._on_drop = on_drop
        self.transport: asyncio.DatagramTransport | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = cast(asyncio.DatagramTransport, transport)

    def datagram_received(self, data: bytes, addr: tuple[object, ...]) -> None:
        if not (len(addr) >= 2 and isinstance(addr[0], str) and isinstance(addr[1], int)):
            return
        try:
            self._queue.put_nowait(
                ReceivedDatagram(
                    data=data,
                    source_address=cast(SocketAddress, addr),
                )
            )
        except asyncio.QueueFull:
            # Overflow policy: drop the inbound datagram and surface the
            # loss through the owner-provided hook (counter + warning log).
            if self._on_drop is not None:
                self._on_drop()

    def error_received(self, exc: Exception) -> None:
        logger.debug("UDP server received socket error: %s", exc)

    def connection_lost(self, exc: Exception | None) -> None:
        # Drain the queue so the close sentinel always has room: a full
        # queue must never prevent pending receivers from being woken.
        while True:
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:  # noqa: PERF203
                break
        with contextlib.suppress(asyncio.QueueFull):
            self._queue.put_nowait(_ServerClosed(exc))
        if not self._closed.done():
            if exc is None:
                self._closed.set_result(None)
            else:
                self._closed.set_exception(exc)


class UdpServer:
    """Bound UDP server transport for inbound receive and reply flows.

    The receive queue is bounded at *queue_capacity* datagrams. Datagrams
    arriving while the queue is full are dropped, counted in the public
    ``dropped`` attribute, and reported through a rate-limited warning log
    (at most one per ``_DROP_LOG_INTERVAL_SECONDS``). Closing the server
    discards any queued datagrams and wakes all pending receivers even when
    the queue is full.
    """

    def __init__(
        self,
        host: str,
        port: int,
        *,
        queue_capacity: int = _DEFAULT_QUEUE_CAPACITY,
        clock: Callable[[], float] = time.monotonic,
        rcvbuf: int | None = None,
        sndbuf: int | None = None,
    ) -> None:
        _validate_port(port)
        if isinstance(queue_capacity, bool) or queue_capacity < 1:
            raise ValueError("queue_capacity must be at least 1")
        _validate_buffer_size("rcvbuf", rcvbuf)
        _validate_buffer_size("sndbuf", sndbuf)
        self._host = host
        self._port = port
        self._queue_capacity = queue_capacity
        self._clock = clock
        self._rcvbuf = rcvbuf
        self._sndbuf = sndbuf
        self._dropped = 0
        self._last_drop_warning: float | None = None
        self._open_lock = asyncio.Lock()
        self._transport: asyncio.DatagramTransport | None = None
        self._queue: asyncio.Queue[ReceivedDatagram | _ServerClosed] | None = None
        self._closed: asyncio.Future[None] | None = None

    @property
    def dropped(self) -> int:
        """Number of inbound datagrams dropped because the queue was full."""
        return self._dropped

    def _note_drop(self) -> None:
        self._dropped += 1
        now = self._clock()
        last = self._last_drop_warning
        if last is None or (now - last) >= _DROP_LOG_INTERVAL_SECONDS:
            self._last_drop_warning = now
            logger.warning(
                "UDP receive queue is full (capacity %d); dropping inbound datagrams",
                self._queue_capacity,
            )

    @property
    def local_address(self) -> SocketAddress | None:
        if self._transport is None:
            return None
        sockname = self._transport.get_extra_info("sockname")
        if (
            isinstance(sockname, tuple)
            and len(sockname) >= 2
            and isinstance(sockname[0], str)
            and isinstance(sockname[1], int)
        ):
            return cast(SocketAddress, sockname)
        return None

    async def open(self) -> None:
        """Bind the UDP server socket."""
        async with self._open_lock:
            if self._transport is not None:
                return

            loop = asyncio.get_running_loop()
            queue: asyncio.Queue[ReceivedDatagram | _ServerClosed] = asyncio.Queue(
                maxsize=self._queue_capacity
            )
            closed = loop.create_future()
            transport: asyncio.DatagramTransport | None = None
            try:
                transport, _ = await loop.create_datagram_endpoint(
                    lambda: _QueueingDatagramProtocol(queue, closed, on_drop=self._note_drop),
                    local_addr=(self._host, self._port),
                )
                sock = transport.get_extra_info("socket")
                if sock is not None and hasattr(sock, "setsockopt"):
                    _apply_socket_buffers(sock, rcvbuf=self._rcvbuf, sndbuf=self._sndbuf)
            except OSError as exc:
                if transport is not None:
                    transport.close()
                raise TransportError(
                    f"Unable to bind UDP server socket on {self._host}:{self._port}"
                ) from exc
            except BaseException:
                if transport is not None:
                    transport.close()
                raise

            self._transport = transport
            self._queue = queue
            self._closed = closed

    async def close(self) -> None:
        """Close the bound UDP server socket."""
        async with self._open_lock:
            transport = self._transport
            closed = self._closed
            self._transport = None
            self._queue = None
            self._closed = None

            if transport is None:
                return

            transport.close()
            if closed is not None:
                try:
                    await closed
                except Exception:
                    return

    async def sendto(self, data: bytes, addr: SocketAddress) -> None:
        """Send a datagram to a specific remote peer."""
        if self._transport is None:
            raise TransportError("UDP server is not open")
        try:
            self._transport.sendto(data, addr)
        except OSError as exc:
            raise TransportError("Failed to send UDP datagram") from exc

    async def receive(self) -> ReceivedDatagram:
        """Wait for the next inbound datagram."""
        queue = self._queue
        if queue is None:
            raise TransportError("UDP server is not open")

        item = await queue.get()
        if isinstance(item, _ServerClosed):
            # Re-enqueue the close sentinel so every concurrent waiter wakes up.
            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait(item)
            raise TransportError("UDP server is closed") from item.cause
        return item
