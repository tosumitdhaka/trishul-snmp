"""Bounded UDP receiver: accepted/dropped FIFO, metrics, and pending waiter behavior."""

from __future__ import annotations

import asyncio
from functools import partial
from unittest.mock import Mock, call

import pytest

from trishul_snmp import DropReason, TransportError, UdpServer, V2cNotificationListener
from trishul_snmp.notify import listener as listener_module
from trishul_snmp.wire.message import SnmpMessage, decode_message, encode_message
from trishul_snmp.wire.pdu import Pdu, PduType

_ADDR = ("127.0.0.1", 4162)


def _packet(
    request_id: int, kind: PduType = PduType.SNMPV2_TRAP, community: str = "public"
) -> bytes:
    return encode_message(SnmpMessage(1, community, Pdu(kind, request_id, 0, 0, ())))


def _bind_fake(monkeypatch):
    endpoints = []

    async def bind(factory, *, local_addr):
        protocol = factory()
        transport = Mock(spec=asyncio.DatagramTransport)
        transport.get_extra_info.return_value = None
        transport.close.side_effect = lambda: protocol.connection_lost(None)
        protocol.connection_made(transport)
        endpoints.append((transport, protocol))
        return transport, protocol

    monkeypatch.setattr(asyncio.get_running_loop(), "create_datagram_endpoint", bind)
    return endpoints


@pytest.mark.asyncio
@pytest.mark.parametrize("prefill", [0, 2, 4])
async def test_bounded_receive_fifo_with_valid_and_discarded_addresses(
    monkeypatch, prefill
) -> None:
    endpoints = _bind_fake(monkeypatch)
    server = UdpServer(host=_ADDR[0], port=0, queue_capacity=4)
    await server.open()
    try:
        _, protocol = endpoints[-1]
        total = prefill + 4
        for number in range(total):
            protocol.datagram_received(_packet(number), (_ADDR[0], _ADDR[1] + number))
        # Invalid addresses are rejected independently of queue fullness.
        for invalid in ((), (_ADDR[0],), (17, _ADDR[1]), (_ADDR[0], "port")):
            protocol.datagram_received(_packet(99), invalid)
        for number in range(4):
            item = await asyncio.wait_for(server.receive(), timeout=1)
            assert item.data == _packet(number)
            assert item.source_address == (_ADDR[0], _ADDR[1] + number)
        assert server.dropped == prefill

        # A drained slot immediately accepts the next datagram, not a stale one.
        protocol.datagram_received(_packet(100), _ADDR)
        item = await asyncio.wait_for(server.receive(), timeout=1)
        assert (item.data, item.source_address) == (_packet(100), _ADDR)
        assert server.dropped == prefill
    finally:
        await server.close()


@pytest.mark.asyncio
async def test_listener_overflow_preserves_ack_and_error_separation(monkeypatch) -> None:
    endpoints = _bind_fake(monkeypatch)
    monkeypatch.setattr(listener_module, "UdpServer", partial(UdpServer, queue_capacity=4))
    errors = Mock()
    listener = V2cNotificationListener(
        host=_ADDR[0], port=0, communities=["public"], on_error=errors
    )
    real_enrich = listener_module.notification_event_from_message
    enrichment_log = []

    def observe_enrich(message, **kwargs):
        transport, _ = endpoints[-1]
        enrichment_log.append((message.pdu.request_id, transport.sendto.call_count))
        return real_enrich(message, **kwargs)

    monkeypatch.setattr(listener_module, "notification_event_from_message", observe_enrich)
    wrong = _packet(1, community="other")
    inform = _packet(3, PduType.INFORM_REQUEST)
    trap = _packet(4)
    async with listener:
        transport, protocol = endpoints[-1]
        for data in (wrong, b"", inform, trap, _packet(5), _packet(6, PduType.INFORM_REQUEST)):
            protocol.datagram_received(data, _ADDR)
        assert listener.udp_queue_drops == 2
        assert listener.dropped == 0
        assert listener.drop_counts == {}
        errors.assert_not_called()
        transport.sendto.assert_not_called()

        first = await asyncio.wait_for(listener.receive(), timeout=1)
        second = await asyncio.wait_for(listener.receive(), timeout=1)
        assert (first.request_id, first.is_inform) == (3, True)
        assert (second.request_id, second.is_inform) == (4, False)
        assert enrichment_log == [(3, 1), (4, 1)]
        assert transport.sendto.call_count == 1
        ack, peer = transport.sendto.call_args.args
        assert peer == _ADDR
        expected_ack = SnmpMessage(1, "public", Pdu(PduType.RESPONSE, 3, 0, 0, ()))
        assert decode_message(ack) == expected_ack
        assert ack == encode_message(expected_ack)
        assert listener.udp_queue_drops == 2
        assert listener.dropped == 2
        assert listener.drop_counts == {
            DropReason.WRONG_COMMUNITY: 1,
            DropReason.UNDECODABLE_BER: 1,
        }
        assert errors.call_args_list == [
            call(DropReason.WRONG_COMMUNITY, _ADDR, wrong[:8]),
            call(DropReason.UNDECODABLE_BER, _ADDR, b""),
        ]

    async with listener:
        assert listener.udp_queue_drops == 2
        assert listener.dropped == 2


@pytest.mark.asyncio
async def test_full_queue_close_discards_payload_and_wakes_remaining_receivers(monkeypatch) -> None:
    endpoints = _bind_fake(monkeypatch)
    server = UdpServer(host=_ADDR[0], port=0, queue_capacity=1)
    await server.open()
    waiting = [asyncio.create_task(server.receive()) for _ in range(4)]
    try:
        await asyncio.sleep(0)
        _, protocol = endpoints[-1]
        # The first put wakes a waiter but no task runs until the next await.
        protocol.datagram_received(_packet(1), _ADDR)
        protocol.datagram_received(_packet(2), _ADDR)
        assert server.dropped == 1
        waiting[0].cancel()
        await server.close()
        results = await asyncio.wait_for(asyncio.gather(*waiting, return_exceptions=True), 1)
        assert isinstance(results[0], asyncio.CancelledError)
        assert all(
            isinstance(result, TransportError) and "UDP server is closed" in str(result)
            for result in results[1:]
        )

        # New endpoint accepts fresh traffic and retains cumulative drops.
        await server.open()
        _, active = endpoints[-1]
        active.datagram_received(_packet(3), _ADDR)
        assert (await asyncio.wait_for(server.receive(), 1)).data == _packet(3)
        assert server.dropped == 1
    finally:
        await server.close()
        for task in waiting:
            task.cancel()
        await asyncio.gather(*waiting, return_exceptions=True)
