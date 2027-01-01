"""Listener loss accounting with a real bounded queue and no network socket."""

from __future__ import annotations

import asyncio
from functools import partial
from unittest.mock import Mock, call

import pytest

from trishul_snmp import DropReason, UdpServer, V2cNotificationListener
from trishul_snmp.notify import listener as listener_module
from trishul_snmp.wire.message import SNMP_V2C_VERSION, SnmpMessage, encode_message
from trishul_snmp.wire.pdu import Pdu, PduType


@pytest.mark.asyncio
async def test_queue_overflow_is_separate_from_decode_and_filter_drops(monkeypatch) -> None:
    transport = Mock(spec=asyncio.DatagramTransport)
    transport.get_extra_info.return_value = None

    async def bind(factory, *, local_addr):
        protocol = factory()
        protocol.connection_made(transport)
        transport.get_protocol.return_value = protocol
        transport.close.side_effect = lambda: protocol.connection_lost(None)
        return transport, protocol

    monkeypatch.setattr(asyncio.get_running_loop(), "create_datagram_endpoint", bind)
    monkeypatch.setattr(listener_module, "UdpServer", partial(UdpServer, queue_capacity=3))
    on_error = Mock()
    listener = V2cNotificationListener(communities=["public"], on_error=on_error)
    addr = ("127.0.0.1", 12345)
    pdu = Pdu(PduType.SNMPV2_TRAP, request_id=7, error_status=0, error_index=0, varbinds=())
    wrong = encode_message(SnmpMessage(SNMP_V2C_VERSION, "other", pdu))
    accepted = encode_message(SnmpMessage(SNMP_V2C_VERSION, "public", pdu))
    async with listener:
        deliver = transport.get_protocol().datagram_received
        for data in (b"", wrong, accepted):
            deliver(data, addr)
        assert listener.udp_queue_drops == 0
        for count in (1, 2):
            deliver(accepted, addr)
            assert listener.udp_queue_drops == count
        assert listener.dropped == 0
        assert listener.drop_counts == {}
        on_error.assert_not_called()

        event = await asyncio.wait_for(listener.receive(), timeout=1)
        assert event.request_id == 7
        assert listener.dropped == 2
        assert listener.drop_counts == {
            DropReason.UNDECODABLE_BER: 1,
            DropReason.WRONG_COMMUNITY: 1,
        }
        assert on_error.call_args_list == [
            call(DropReason.UNDECODABLE_BER, addr, b""),
            call(DropReason.WRONG_COMMUNITY, addr, wrong[:8]),
        ]

    assert listener.udp_queue_drops == 2
    async with listener:
        assert listener.udp_queue_drops == 2
