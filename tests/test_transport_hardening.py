from __future__ import annotations

import asyncio
import logging
import socket
from typing import cast

import pytest

from trishul_snmp.errors import RequestTimeoutError, TransportError
from trishul_snmp.security.community import CommunityModel
from trishul_snmp.transport.dispatcher import RequestDispatcher
from trishul_snmp.transport.udp import (
    UdpClient,
    UdpServer,
    _QueueingDatagramProtocol,
    _ServerClosed,
)
from trishul_snmp.types import NullValue
from trishul_snmp.wire.pdu import PduType, RawVarBind


class _ResolveFailLoop:
    async def getaddrinfo(self, *args, **kwargs):
        del args, kwargs
        raise OSError("dns failed")


class _FakeSocket:
    def __init__(self, *, bind_error: OSError | None = None) -> None:
        self.blocking: bool | None = None
        self.bound_addr: tuple[str, int] | None = None
        self.sockopts: list[tuple[int, int, int]] = []
        self.closed = False
        self._bind_error = bind_error

    def setblocking(self, blocking: bool) -> None:
        self.blocking = blocking

    def setsockopt(self, level: int, optname: int, value: int) -> None:
        self.sockopts.append((level, optname, value))

    def bind(self, addr: tuple[str, int]) -> None:
        if self._bind_error is not None:
            raise self._bind_error
        self.bound_addr = addr

    def close(self) -> None:
        self.closed = True


class _FakeDatagramTransport:
    def __init__(self, *, sockname: tuple[str, int] = ("127.0.0.1", 40161)) -> None:
        self.sockname = sockname
        self.closed = False
        self.sendto_calls: list[tuple[bytes, tuple[str, int]]] = []
        self.protocol: asyncio.DatagramProtocol | None = None

    def get_extra_info(self, name: str):
        if name == "sockname":
            return self.sockname
        return None

    def sendto(self, data: bytes, addr: tuple[str, int]) -> None:
        self.sendto_calls.append((data, addr))

    def close(self) -> None:
        self.closed = True
        if self.protocol is not None:
            self.protocol.connection_lost(None)


class _ExplodingDatagramTransport(_FakeDatagramTransport):
    def sendto(self, data: bytes, addr: tuple[str, int]) -> None:
        del data, addr
        raise OSError("send failed")


class _HappyLoop:
    def __init__(self, *, transport: _FakeDatagramTransport | None = None) -> None:
        self.transport = transport or _FakeDatagramTransport()
        self.getaddrinfo_calls: list[tuple[str, int, int, int]] = []
        self.endpoint_socks: list[object] = []

    def create_future(self):
        return asyncio.Future()

    async def getaddrinfo(
        self,
        host: str,
        port: int,
        *,
        type: int,
        proto: int,
    ) -> list[tuple[int, int, int, str, tuple[str, int]]]:
        self.getaddrinfo_calls.append((host, port, type, proto))
        return [
            (socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP, "", ("127.0.0.1", port)),
        ]

    async def create_datagram_endpoint(self, factory, *, sock=None):
        self.endpoint_socks.append(sock)
        protocol = factory()
        self.transport.protocol = cast(asyncio.DatagramProtocol, protocol)
        self.transport.protocol.connection_made(self.transport)
        return self.transport, protocol


class _NoInfoLoop:
    async def getaddrinfo(self, *args, **kwargs):
        del args, kwargs
        return []


class _EndpointFailLoop(_HappyLoop):
    async def create_datagram_endpoint(self, factory, *, sock=None):
        del factory, sock
        raise OSError("endpoint failed")


class _BindLoop:
    def __init__(self, transport: _FakeDatagramTransport) -> None:
        self.transport = transport
        self.endpoint_calls: list[tuple[str, int]] = []

    def create_future(self):
        return asyncio.Future()

    async def create_datagram_endpoint(self, factory, *, local_addr: tuple[str, int]):
        self.endpoint_calls.append(local_addr)
        protocol = factory()
        self.transport.protocol = cast(asyncio.DatagramProtocol, protocol)
        self.transport.protocol.connection_made(self.transport)
        return self.transport, protocol


class _BindFailLoop:
    def create_future(self):
        return asyncio.Future()

    async def create_datagram_endpoint(self, factory, *, local_addr: tuple[str, int]):
        del factory, local_addr
        raise OSError("bind failed")


class _JunkThenSilenceClient:
    """Yields undecodable datagrams at a fixed cadence, then falls silent."""

    def __init__(self, junk_count: int, *, junk_interval: float) -> None:
        self._junk_remaining = junk_count
        self._junk_interval = junk_interval
        self.junk_delivered = 0
        self.sent: list[bytes] = []

    async def send(self, data: bytes) -> None:
        self.sent.append(data)

    async def receive(self, timeout: float) -> bytes:
        if self._junk_remaining > 0:
            self._junk_remaining -= 1
            self.junk_delivered += 1
            await asyncio.sleep(min(timeout, self._junk_interval))
            return b"\x30\x03\x02\x01\xff"
        await asyncio.sleep(timeout)
        raise RequestTimeoutError("timed out")


def test_udp_client_open_wraps_resolution_failure(monkeypatch) -> None:
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: _ResolveFailLoop())
    client = UdpClient("bad.example.invalid", 161)

    async def scenario() -> None:
        with pytest.raises(TransportError, match="Unable to resolve UDP target"):
            await client.open()

    asyncio.run(scenario())


def test_udp_client_send_and_receive_require_open_socket() -> None:
    client = UdpClient("127.0.0.1", 161)

    async def send_scenario() -> None:
        with pytest.raises(TransportError, match="UDP client is not open"):
            await client.send(b"test")

    async def receive_scenario() -> None:
        with pytest.raises(TransportError, match="UDP client is not open"):
            await client.receive(timeout=0.1)

    asyncio.run(send_scenario())
    asyncio.run(receive_scenario())


def test_udp_client_open_send_receive_and_close_success(monkeypatch) -> None:
    transport = _FakeDatagramTransport()
    loop = _HappyLoop(transport=transport)
    fake_socket = _FakeSocket()
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: loop)

    client = UdpClient("127.0.0.1", 161, max_datagram_size=2048, rcvbuf=65536, sndbuf=32768)

    async def scenario() -> None:
        with monkeypatch.context() as context:
            context.setattr(
                socket,
                "socket",
                lambda family, socktype, proto, fileno=None: fake_socket,
            )
            await client.open()
            await client.open()
        await client.send(b"payload")
        assert transport.protocol is not None
        transport.protocol.datagram_received(b"response-bytes", ("127.0.0.1", 161))
        data = await client.receive(timeout=0.25)
        assert data == b"response-bytes"
        await client.close()
        await client.close()

    asyncio.run(scenario())

    assert loop.getaddrinfo_calls == [("127.0.0.1", 161, socket.SOCK_DGRAM, socket.IPPROTO_UDP)]
    assert fake_socket.blocking is False
    assert fake_socket.bound_addr == ("0.0.0.0", 0)
    assert (socket.SOL_SOCKET, socket.SO_RCVBUF, 65536) in fake_socket.sockopts
    assert (socket.SOL_SOCKET, socket.SO_SNDBUF, 32768) in fake_socket.sockopts
    assert loop.endpoint_socks == [fake_socket]
    assert transport.sendto_calls == [(b"payload", ("127.0.0.1", 161))]
    assert transport.closed is True


def test_udp_client_open_wraps_empty_resolution_result(monkeypatch) -> None:
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: _NoInfoLoop())
    client = UdpClient("missing.example.invalid", 161)

    async def scenario() -> None:
        with pytest.raises(TransportError, match="Unable to resolve UDP target"):
            await client.open()

    asyncio.run(scenario())


def test_udp_client_open_wraps_socket_creation_failure(monkeypatch) -> None:
    loop = _HappyLoop()
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: loop)

    def _raise_socket_error(*args, **kwargs):
        del args, kwargs
        raise OSError("socket failed")

    client = UdpClient("127.0.0.1", 161)

    async def scenario() -> None:
        with monkeypatch.context() as context:
            context.setattr(socket, "socket", _raise_socket_error)
            with pytest.raises(TransportError, match="Unable to open UDP socket"):
                await client.open()

    asyncio.run(scenario())


def test_udp_client_open_wraps_endpoint_failure_and_closes_socket(monkeypatch) -> None:
    loop = _EndpointFailLoop()
    fake_socket = _FakeSocket()
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: loop)
    client = UdpClient("127.0.0.1", 161)

    async def scenario() -> None:
        with monkeypatch.context() as context:
            context.setattr(
                socket,
                "socket",
                lambda family, socktype, proto, fileno=None: fake_socket,
            )
            with pytest.raises(TransportError, match="Unable to open UDP socket"):
                await client.open()

    asyncio.run(scenario())

    assert fake_socket.closed is True


def test_udp_client_send_wraps_socket_oserror(monkeypatch) -> None:
    transport = _ExplodingDatagramTransport()
    loop = _HappyLoop(transport=transport)
    fake_socket = _FakeSocket()
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: loop)
    client = UdpClient("127.0.0.1", 161)

    async def scenario() -> None:
        with monkeypatch.context() as context:
            context.setattr(
                socket,
                "socket",
                lambda family, socktype, proto, fileno=None: fake_socket,
            )
            await client.open()
        with pytest.raises(TransportError, match="Failed to send UDP datagram"):
            await client.send(b"payload")

    asyncio.run(scenario())


def test_udp_client_receive_wraps_timeout(monkeypatch) -> None:
    async def _raise_timeout(awaitable, *, timeout: float):
        del timeout
        close = getattr(awaitable, "close", None)
        if close is not None:
            close()
        raise TimeoutError("timed out")

    monkeypatch.setattr(asyncio, "wait_for", _raise_timeout)
    client = UdpClient("127.0.0.1", 161)
    client._queue = asyncio.Queue()

    async def scenario() -> None:
        with pytest.raises(RequestTimeoutError, match="timed out waiting for a response"):
            await client.receive(timeout=0.1)

    asyncio.run(scenario())


def test_udp_client_receive_wraps_distinct_asyncio_timeout(monkeypatch) -> None:
    class _AsyncTimeoutError(Exception):
        pass

    monkeypatch.setattr(asyncio, "TimeoutError", _AsyncTimeoutError)

    async def _raise_timeout(awaitable, *, timeout: float):
        del timeout
        close = getattr(awaitable, "close", None)
        if close is not None:
            close()
        raise _AsyncTimeoutError("timed out")

    monkeypatch.setattr(asyncio, "wait_for", _raise_timeout)
    client = UdpClient("127.0.0.1", 161)
    client._queue = asyncio.Queue()

    async def scenario() -> None:
        with pytest.raises(RequestTimeoutError, match="timed out waiting for a response"):
            await client.receive(timeout=0.1)

    asyncio.run(scenario())


def test_udp_client_receive_raises_transport_error_on_close(monkeypatch) -> None:
    transport = _FakeDatagramTransport()
    loop = _HappyLoop(transport=transport)
    fake_socket = _FakeSocket()
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: loop)
    client = UdpClient("127.0.0.1", 161)

    async def scenario() -> None:
        with monkeypatch.context() as context:
            context.setattr(
                socket,
                "socket",
                lambda family, socktype, proto, fileno=None: fake_socket,
            )
            await client.open()
        assert transport.protocol is not None
        transport.protocol.connection_lost(OSError("recv failed"))
        with pytest.raises(TransportError, match="UDP client is closed"):
            await client.receive(timeout=0.1)

    asyncio.run(scenario())


def test_udp_server_send_and_receive_require_open() -> None:
    server = UdpServer("127.0.0.1", 162)

    async def send_scenario() -> None:
        with pytest.raises(TransportError, match="UDP server is not open"):
            await server.sendto(b"payload", ("127.0.0.1", 40000))

    async def receive_scenario() -> None:
        with pytest.raises(TransportError, match="UDP server is not open"):
            await server.receive()

    asyncio.run(send_scenario())
    asyncio.run(receive_scenario())


def test_udp_server_open_receive_send_and_close_success(monkeypatch) -> None:
    transport = _FakeDatagramTransport()
    loop = _BindLoop(transport)
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: loop)
    server = UdpServer("127.0.0.1", 0)

    async def scenario() -> None:
        await server.open()
        assert server.local_address == ("127.0.0.1", 40161)

        assert transport.protocol is not None
        transport.protocol.datagram_received(b"payload", ("127.0.0.1", 40000))
        received = await server.receive()
        assert received.data == b"payload"
        assert received.source_address == ("127.0.0.1", 40000)

        await server.sendto(b"reply", ("127.0.0.1", 40000))
        await server.close()
        await server.close()

    asyncio.run(scenario())

    assert loop.endpoint_calls == [("127.0.0.1", 0)]
    assert transport.sendto_calls == [(b"reply", ("127.0.0.1", 40000))]
    assert transport.closed is True


def test_udp_server_open_wraps_bind_failure(monkeypatch) -> None:
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: _BindFailLoop())
    server = UdpServer("127.0.0.1", 162)

    async def scenario() -> None:
        with pytest.raises(TransportError, match="Unable to bind UDP server socket"):
            await server.open()

    asyncio.run(scenario())


def test_queueing_datagram_protocol_ignores_invalid_addr_and_reports_close_error() -> None:
    async def scenario() -> None:
        queue: asyncio.Queue = asyncio.Queue()
        closed: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        protocol = _QueueingDatagramProtocol(queue, closed)
        transport = _FakeDatagramTransport()

        protocol.connection_made(transport)
        protocol.datagram_received(b"payload", ("bad",))
        assert queue.empty()

        error = RuntimeError("boom")
        protocol.connection_lost(error)

        marker = await queue.get()
        assert isinstance(marker, _ServerClosed)
        assert marker.cause is error
        with pytest.raises(RuntimeError, match="boom"):
            await closed

    asyncio.run(scenario())


def test_udp_server_local_address_open_short_circuit_and_closed_queue() -> None:
    server = UdpServer("127.0.0.1", 162)
    assert server.local_address is None

    server._transport = _FakeDatagramTransport(sockname=("127.0.0.1", "bad"))  # type: ignore[arg-type]
    assert server.local_address is None

    async def scenario() -> None:
        await server.open()

    asyncio.run(scenario())


def test_udp_server_close_sendto_and_receive_cover_error_paths() -> None:
    async def scenario() -> None:
        server = UdpServer("127.0.0.1", 162)
        server._transport = _ExplodingDatagramTransport()
        server._closed = asyncio.get_running_loop().create_future()
        server._closed.set_exception(RuntimeError("close failed"))

        with pytest.raises(TransportError, match="Failed to send UDP datagram"):
            await server.sendto(b"payload", ("127.0.0.1", 40000))

        await server.close()

        server._queue = asyncio.Queue()
        await server._queue.put(_ServerClosed(RuntimeError("boom")))
        with pytest.raises(TransportError, match="UDP server is closed"):
            await server.receive()

    asyncio.run(scenario())


def test_dispatcher_junk_datagrams_cannot_extend_timeout_beyond_deadline() -> None:
    client = _JunkThenSilenceClient(junk_count=5, junk_interval=0.1)
    dispatcher = RequestDispatcher(
        client, security=CommunityModel("public"), timeout=0.3, retries=0
    )

    async def scenario() -> None:
        loop = asyncio.get_running_loop()
        start = loop.time()
        with pytest.raises(RequestTimeoutError, match="timed out"):
            await dispatcher.send_pdu(
                PduType.GET,
                (RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1, 3, 0), value=NullValue()),),
            )
        elapsed = loop.time() - start
        # Junk datagrams were skipped without resetting the window: the request
        # times out after ≈ one timeout, not timeout × junk datagrams.
        assert client.junk_delivered >= 3
        assert elapsed < 0.6

    asyncio.run(scenario())


# --- Bounded receive queue (issue #32) ---


def test_udp_server_queue_capacity_validation() -> None:
    with pytest.raises(ValueError, match="queue_capacity"):
        UdpServer("127.0.0.1", 162, queue_capacity=0)


def test_udp_server_drops_and_counts_when_queue_full(monkeypatch) -> None:
    transport = _FakeDatagramTransport()
    loop = _BindLoop(transport)
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: loop)
    server = UdpServer("127.0.0.1", 0, queue_capacity=1)

    async def scenario() -> None:
        await server.open()
        assert transport.protocol is not None
        transport.protocol.datagram_received(b"first", ("127.0.0.1", 40000))
        transport.protocol.datagram_received(b"second", ("127.0.0.1", 40000))
        transport.protocol.datagram_received(b"third", ("127.0.0.1", 40000))

        received = await server.receive()
        assert received.data == b"first"
        assert server.dropped == 2

        await server.close()

    asyncio.run(scenario())


def test_udp_server_overflow_warning_is_rate_limited(monkeypatch, caplog) -> None:
    transport = _FakeDatagramTransport()
    loop = _BindLoop(transport)
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: loop)
    fake_now = {"t": 0.0}
    server = UdpServer("127.0.0.1", 0, queue_capacity=1, clock=lambda: fake_now["t"])

    async def scenario() -> None:
        await server.open()
        assert transport.protocol is not None
        with caplog.at_level(logging.WARNING, logger="trishul_snmp.transport.udp"):
            for step in range(12):
                fake_now["t"] = 0.5 * step
                transport.protocol.datagram_received(b"flood", ("127.0.0.1", 40000))
        assert server.dropped == 11
        # One warning at the first drop (~0.5s) and one after the 5s window
        # elapses (~5.5s); the drops in between stay silent.
        warnings = [
            record
            for record in caplog.records
            if record.levelno == logging.WARNING and "dropping" in record.getMessage()
        ]
        assert len(warnings) == 2

        await server.close()

    asyncio.run(scenario())


def test_queueing_datagram_protocol_drains_full_queue_on_close() -> None:
    async def scenario() -> None:
        queue: asyncio.Queue = asyncio.Queue(maxsize=1)
        closed: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        protocol = _QueueingDatagramProtocol(queue, closed)

        protocol.datagram_received(b"first", ("127.0.0.1", 40000))
        protocol.datagram_received(b"second", ("127.0.0.1", 40000))  # dropped: full
        assert queue.qsize() == 1

        protocol.connection_lost(None)
        marker = await queue.get()
        assert isinstance(marker, _ServerClosed)
        assert marker.cause is None
        assert queue.empty()

    asyncio.run(scenario())


def test_udp_server_close_wakes_pending_receiver(monkeypatch) -> None:
    transport = _FakeDatagramTransport()
    loop = _BindLoop(transport)
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: loop)
    server = UdpServer("127.0.0.1", 0, queue_capacity=2)

    async def scenario() -> None:
        await server.open()
        assert transport.protocol is not None
        # Saturate the queue, drain it through receive(), then park a
        # receiver before closing: close() must still wake it promptly.
        transport.protocol.datagram_received(b"one", ("127.0.0.1", 40000))
        transport.protocol.datagram_received(b"two", ("127.0.0.1", 40000))
        transport.protocol.datagram_received(b"three", ("127.0.0.1", 40000))  # dropped
        assert (await server.receive()).data == b"one"
        assert (await server.receive()).data == b"two"

        receiver = asyncio.ensure_future(server.receive())
        await asyncio.sleep(0)
        await server.close()

        with pytest.raises(TransportError, match="UDP server is closed"):
            await asyncio.wait_for(receiver, timeout=1.0)

    asyncio.run(scenario())
