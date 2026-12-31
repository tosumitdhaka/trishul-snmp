"""Public responder semantics for accepted int subclasses and simulation rules."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from trishul_snmp import InMemoryObjectSource, IntegerValue, V2cResponder
from trishul_snmp.types import NULL_VALUE, ErrorStatus
from trishul_snmp.wire.message import SnmpMessage, decode_message, encode_message
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind

ROOT = (1, 3, 6, 1, 2, 1, 2, 2, 1, 1)
PEER = ("127.0.0.1", 12345)


def test_batch_value_is_installed_before_comparing_accepted_oid_arcs() -> None:
    source = InMemoryObjectSource(objects=[((*ROOT, 2), IntegerValue(2))])
    target = (*ROOT, 3)
    observed = []

    class ObservedArc(int):
        def observe(self, other):
            if other == 2:
                observed.append(source.lookup_exact(target))

        def __lt__(self, other):
            self.observe(other)
            return super().__lt__(other)

        def __gt__(self, other):
            self.observe(other)
            return super().__gt__(other)

    assert source.set_objects([((*ROOT, ObservedArc(3)), IntegerValue(3))]) == (target,)
    assert observed and all(value == IntegerValue(3) for value in observed)
    assert source.oids == ((*ROOT, 2), target)
    assert source.lookup_exact(target) == IntegerValue(3)


def test_delete_uses_key_equality_without_requiring_orderable_target() -> None:
    class NonOrderableArc(int):
        def __gt__(self, other):
            raise RuntimeError("this otherwise equal int does not support ordering")

    source = InMemoryObjectSource(
        objects=[((*ROOT, key), IntegerValue(key)) for key in range(1, 101)]
    )
    target = (*ROOT, 80)
    # parse_oid accepts this subclass; equality and hash match the stored int.
    assert source.delete_object((*ROOT, NonOrderableArc(80))) is True
    assert source.lookup_exact(target) is None
    assert target not in source.oids
    assert len(source.oids) == 99
    assert source.lookup_next((*ROOT, 79)) == ((*ROOT, 81), IntegerValue(81))


def test_bulk_rule_can_change_subsequent_oid_comparison_behavior() -> None:
    armed = False
    events = []

    class CallbackArc(int):
        def check(self, other):
            if armed and other in (3, 4, 5, 6, 7, 8):
                events.append("compared")
                raise RuntimeError("comparison observes simulation state")

        def __lt__(self, other):
            self.check(other)
            return super().__lt__(other)

        def __gt__(self, other):
            self.check(other)
            return super().__gt__(other)

    class Rule:
        def get_value(self):
            nonlocal armed
            events.append("callback")
            armed = True
            return IntegerValue(1)

    class Packet:
        def __init__(self, query):
            self.item = SimpleNamespace(data=query, source_address=PEER)
            self.reply = None
            self.received = False

        async def receive(self):
            assert not self.received
            self.received = True
            return self.item

        async def sendto(self, data, address):
            assert address == PEER
            self.reply = data

    source = InMemoryObjectSource(
        objects=[((*ROOT, CallbackArc(1)), Rule())]
        + [((*ROOT, key), IntegerValue(key)) for key in range(2, 9)]
    )
    request = SnmpMessage(
        version=1,
        community="public",
        pdu=Pdu(
            pdu_type=PduType.GET_BULK,
            request_id=282,
            error_status=0,
            error_index=4,
            varbinds=(RawVarBind(oid=ROOT, value=NULL_VALUE),),
        ),
    )
    responder = V2cResponder(source=source)
    packet = Packet(encode_message(request))
    responder._server = packet  # type: ignore[assignment]
    asyncio.run(responder.handle_request())
    assert packet.reply is not None
    response = decode_message(packet.reply)
    assert response.pdu.request_id == request.pdu.request_id
    assert response.pdu.error_status == int(ErrorStatus.GEN_ERR)
    assert response.pdu.varbinds == request.pdu.varbinds
    assert events == ["callback", "compared"]
