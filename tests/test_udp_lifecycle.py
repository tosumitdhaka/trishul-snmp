"""Lifecycle races exercised without opening any network sockets."""

from __future__ import annotations

import asyncio
import socket
from dataclasses import replace
from unittest.mock import AsyncMock, Mock

import pytest

from trishul_snmp import UdpServer, V2cManager
from trishul_snmp.transport.pool import SharedUdpTransport
from trishul_snmp.wire.message import decode_message, encode_message
from trishul_snmp.wire.pdu import PduType


@pytest.mark.asyncio
async def test_cancelled_pool_close_starts_both_family_closes() -> None:
    pool = SharedUdpTransport()
    loop = asyncio.get_running_loop()
    v4, v6 = (Mock(spec=asyncio.DatagramTransport) for _ in range(2))
    v4_closed, v6_closed = loop.create_future(), loop.create_future()
    pool._v4_transport, pool._v4_closed = v4, v4_closed
    pool._v6_transport, pool._v6_closed = v6, v6_closed

    closing = asyncio.create_task(pool.close())
    await asyncio.sleep(0)  # close() has reached its first unfinished waiter.
    closing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await closing

    v4.close.assert_called_once_with()
    v6.close.assert_called_once_with()
    # Actual endpoint callbacks can still signal completion after cancellation.
    v4_closed.set_result(None)
    v6_closed.set_result(None)


@pytest.mark.asyncio
async def test_server_close_waits_for_bind(monkeypatch) -> None:
    server = UdpServer("127.0.0.1", 0)
    bind_started, finish_bind = asyncio.Event(), asyncio.Event()
    transport = Mock(spec=asyncio.DatagramTransport)
    transport.get_extra_info.return_value = None

    async def bind(factory, *, local_addr):
        bind_started.set()
        await finish_bind.wait()
        protocol = factory()
        transport.close.side_effect = lambda: protocol.connection_lost(None)
        return transport, protocol

    monkeypatch.setattr(asyncio.get_running_loop(), "create_datagram_endpoint", bind)
    opening = asyncio.create_task(server.open())
    await bind_started.wait()
    closing = asyncio.create_task(server.close())
    await asyncio.sleep(0)  # Let close() contend with the blocked bind.
    finish_bind.set()
    await asyncio.gather(opening, closing)
    transport.close.assert_called_once_with()
    assert server.local_address is None


@pytest.mark.asyncio
async def test_public_manager_reopens_and_gets_after_endpoint_loss(monkeypatch) -> None:
    loop = asyncio.get_running_loop()
    addr = ("127.0.0.1", 161)
    infos = [(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP, "", addr)]
    monkeypatch.setattr(loop, "getaddrinfo", AsyncMock(return_value=infos))
    monkeypatch.setattr(socket, "socket", Mock())
    protocols = []

    async def make_endpoint(factory, *, sock):
        protocol = factory()
        transport = Mock(spec=asyncio.DatagramTransport)
        transport.is_closing.return_value = False
        transport.close.side_effect = lambda: protocol.connection_lost(None)

        def reply(data, peer):
            message = decode_message(data)
            response = replace(message.pdu, pdu_type=PduType.RESPONSE)
            protocol.datagram_received(encode_message(replace(message, pdu=response)), peer)

        transport.sendto.side_effect = reply
        protocol.connection_made(transport)
        protocols.append(protocol)
        return transport, protocol

    monkeypatch.setattr(loop, "create_datagram_endpoint", make_endpoint)
    oid = (1, 3, 6, 1, 2, 1, 1, 1, 0)
    async with V2cManager(host=addr[0], community="public", retries=0) as manager:
        protocols[0].connection_lost(OSError("endpoint lost"))
        await manager.open()
        assert len(protocols) == 2
        assert (await manager.get(oid)).varbinds[0].oid == oid
