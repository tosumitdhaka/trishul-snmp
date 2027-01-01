"""Lifecycle races exercised without opening any network sockets."""

from __future__ import annotations

import asyncio
import socket
from dataclasses import replace
from unittest.mock import AsyncMock, Mock

import pytest

from trishul_snmp import SnmpClientPool, TransportError, UdpServer, UsmUser, V2cManager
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


def _fake_pool_endpoints(monkeypatch):
    endpoints, sent = [], asyncio.Queue()

    async def make_endpoint(factory, *, sock):
        protocol = factory()
        transport = Mock(spec=asyncio.DatagramTransport)
        transport.is_closing.return_value = False
        transport.sendto.side_effect = lambda data, peer: sent.put_nowait((data, peer))
        transport.close.side_effect = lambda: protocol.connection_lost(None)
        protocol.connection_made(transport)
        endpoints.append((transport, protocol))
        return transport, protocol

    monkeypatch.setattr(socket, "socket", Mock())
    monkeypatch.setattr(asyncio.get_running_loop(), "create_datagram_endpoint", make_endpoint)
    return endpoints, sent


@pytest.mark.asyncio
@pytest.mark.parametrize("version", [1, 2])
async def test_pool_releases_request_id_on_encode_error(monkeypatch, version) -> None:
    endpoints, _ = _fake_pool_endpoints(monkeypatch)
    failure = ValueError("local encoder failed")
    encode = Mock(side_effect=failure)
    monkeypatch.setattr("trishul_snmp.transport.pool.encode_message", encode)
    async with SnmpClientPool(retries=1) as pool:
        with pytest.raises(ValueError, match="local encoder failed") as error:
            await pool.get("127.0.0.1", "1.3.6.1.2.1.1.1.0", community="public", version=version)

        assert error.value is failure
        encode.assert_called_once()
        endpoints[0][0].sendto.assert_not_called()
        assert not pool._transport._issued_request_ids
        assert not pool._transport._pending_v12


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["community", "discovery", "v3"])
async def test_cancelled_pool_close_does_not_fail_replacement_get(monkeypatch, stage) -> None:
    endpoints, sent = _fake_pool_endpoints(monkeypatch)
    oid = (1, 3, 6, 1, 2, 1, 1, 1, 0)
    credentials = {"community": "public"} if stage == "community" else {"user": UsmUser("ops")}
    async with SnmpClientPool(retries=0) as pool:
        if stage == "v3":
            # Start at the ordinary noAuthNoPriv request, rather than its discovery probe.
            async def discovered(*, model, **kwargs):
                model._adopt_engine_state(b"test-engine", 1, 0)

            monkeypatch.setattr(pool._transport, "discover_v3_engine", discovered)

        first, retired = endpoints[0]
        closing = asyncio.Event()
        first.close.side_effect = closing.set
        old_get = asyncio.create_task(pool.get("127.0.0.1", oid, **credentials))
        await asyncio.wait_for(sent.get(), 1)
        close_task = asyncio.create_task(pool.close())
        await asyncio.wait_for(closing.wait(), 1)
        close_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await close_task
        with pytest.raises(TransportError, match="closed"):
            await old_get

        await pool.open()
        _, active = endpoints[1]
        new_get = asyncio.create_task(pool.get("127.0.0.1", oid, **credentials))
        data, peer = await asyncio.wait_for(sent.get(), 1)
        retired.connection_lost(OSError("retired socket lost"))
        assert pool.is_open
        if stage == "community":
            message = decode_message(data)
            response = replace(message.pdu, pdu_type=PduType.RESPONSE)
            active.datagram_received(encode_message(replace(message, pdu=response)), peer)
            assert (await new_get).varbinds[0].oid == oid
        else:
            # The *current* socket must still fail the request, with its own cause.
            loss = OSError("current socket lost")
            active.connection_lost(loss)
            with pytest.raises(TransportError, match="closed") as error:
                await new_get
            assert error.value.__cause__ is loss


@pytest.mark.asyncio
async def test_pool_loss_completes_waiter_if_cleanup_raises(monkeypatch) -> None:
    endpoints, _ = _fake_pool_endpoints(monkeypatch)
    pool = SnmpClientPool()
    failure = Mock(side_effect=RuntimeError("cleanup failed"))
    monkeypatch.setattr(pool._transport, "_handle_family_closed", failure)
    await pool.open()
    transport, protocol = endpoints[0]
    with pytest.raises(RuntimeError, match="cleanup failed"):
        protocol.connection_lost(None)
    transport.close.side_effect = None  # The endpoint's loss callback has already run.
    await asyncio.wait_for(pool.close(), 1)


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
@pytest.mark.parametrize("loss_mode", ["already-lost", "closing", "cancelled-close"])
async def test_public_manager_reopens_and_gets_after_endpoint_loss(monkeypatch, loss_mode) -> None:
    loop = asyncio.get_running_loop()
    addr = ("127.0.0.1", 161)
    infos = [(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP, "", addr)]
    monkeypatch.setattr(loop, "getaddrinfo", AsyncMock(return_value=infos))
    monkeypatch.setattr(socket, "socket", Mock())
    endpoints = []
    first_sent, first_closing = asyncio.Event(), asyncio.Event()

    async def make_endpoint(factory, *, sock):
        protocol = factory()
        transport = Mock(spec=asyncio.DatagramTransport)
        transport.is_closing.return_value = False

        def start_close():
            transport.is_closing.return_value = True
            first_closing.set()

        def reply(data, peer):
            message = decode_message(data)
            response = replace(message.pdu, pdu_type=PduType.RESPONSE)
            protocol.datagram_received(encode_message(replace(message, pdu=response)), peer)

        if not endpoints:
            transport.close.side_effect = start_close
            transport.sendto.side_effect = lambda data, peer: first_sent.set()
        else:
            transport.close.side_effect = lambda: protocol.connection_lost(None)
            transport.sendto.side_effect = reply
        protocol.connection_made(transport)
        endpoints.append((transport, protocol))
        return transport, protocol

    monkeypatch.setattr(loop, "create_datagram_endpoint", make_endpoint)
    oid = (1, 3, 6, 1, 2, 1, 1, 1, 0)
    async with V2cManager(host=addr[0], community="public", retries=0) as manager:
        first_transport, first_protocol = endpoints[0]
        old_request = asyncio.create_task(manager.get(oid))
        await asyncio.wait_for(first_sent.wait(), 1)
        loss = OSError("endpoint lost")
        if loss_mode == "already-lost":
            first_protocol.connection_lost(loss)
            await manager.open()
        else:
            if loss_mode == "cancelled-close":
                close_task = asyncio.create_task(manager.close())
                await asyncio.wait_for(first_closing.wait(), 1)
                close_task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await close_task
            else:
                first_transport.is_closing.return_value = True

            reopening = asyncio.create_task(manager.open())
            await asyncio.sleep(0)
            opened_before_loss_callback = len(endpoints) > 1
            first_protocol.connection_lost(loss)
            await asyncio.wait_for(reopening, 1)

        with pytest.raises(TransportError, match="UDP client is closed") as error:
            await old_request
        assert error.value.__cause__ is loss
        if loss_mode != "already-lost":
            assert not opened_before_loss_callback
        assert len(endpoints) == 2
        assert (await manager.get(oid)).varbinds[0].oid == oid
