"""Public decoding of notification OBJECTS against actual wire positions."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from tests.test_notification_listener import (
    _FakeDatagram,
    _FakeServer,
    _notification_payload,
    _write_json,
)
from trishul_snmp import (
    IntegerValue,
    ObjectIdentifierValue,
    TimeTicksValue,
    V2cNotificationListener,
    decode_notification,
    load_bundle,
)
from trishul_snmp.notify import listener as listener_module
from trishul_snmp.wire.message import SnmpMessage, decode_message, encode_message
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind

_BASE = (1, 3, 6, 1, 4, 1, 32473)
_NOTE = (1, 3, 6, 1, 6, 3, 1, 1, 5, 3)
_UP = (1, 3, 6, 1, 2, 1, 1, 3, 0)
_TRAP = (1, 3, 6, 1, 6, 3, 1, 1, 4, 1, 0)
_OIDS = {"parent": (*_BASE, 1), "child": (*_BASE, 1, 2), "other": (*_BASE, 2)}


@pytest.mark.parametrize(
    ("declared", "wire", "expected"),
    [
        # A broad prefix takes the earliest match, even if the next member is more specific.
        (("parent", "child", "parent"), ("child", "parent", "child"), (0, 2, 1)),
        # Out-of-order holes and their eventual removal from the remaining prefix.
        (
            ("other", "other", "child", "parent"),
            ("child", "other", "parent", "other"),
            (1, 3, 0, 2),
        ),
        # Resolved-but-absent cannot fall back. An unresolved member gets exactly its
        # own position when still free, never the next unused entry.
        (
            ("missing", "other", "child", "missing", "child", "missing"),
            ("child", "other", "parent", "parent", "parent"),
            (None, 1, 0, 3, None, None),
        ),
        (("missing", "missing", "child"), ("other", "child"), (0, None, 1)),
        (("child", "child", "missing"), ("parent", "parent", "other"), (None, None, 2)),
        (("missing",), (), (None,)),
        ((), ("parent",), ()),
    ],
)
def test_decode_notification_matches_first_unused_payload(
    tmp_path: Path,
    declared: tuple[str, ...],
    wire: tuple[str, ...],
    expected: tuple[int | None, ...],
) -> None:
    module = _notification_payload()
    module["objects"] = {
        symbol: {
            "oid": ".".join(map(str, oid)),
            "oid_path": list(oid),
            "object_type": "OBJECT-TYPE",
            "class": "objecttype",
            "nodetype": "column",
            "syntax": "Integer32",
        }
        for symbol, oid in _OIDS.items()
    }
    module["notifications"]["linkDown"]["members"] = [
        {"module": "NOTIF-MIB", "object": symbol} for symbol in declared
    ]
    path = tmp_path / "NOTIF-MIB.json"
    _write_json(path, module)
    bundle = load_bundle(path)
    header = (
        RawVarBind(_UP, TimeTicksValue(42)),
        RawVarBind(_TRAP, ObjectIdentifierValue(_NOTE)),
    )
    # Place both reserved OIDs in the middle, too: binding never counts these as payload.
    rows = tuple(RawVarBind((*_OIDS[name], 7), IntegerValue(i)) for i, name in enumerate(wire))
    fields = (*header, *rows[:1], *header, *rows[1:])
    message = SnmpMessage(1, "public", Pdu(PduType.SNMPV2_TRAP, 31, 0, 0, fields))
    addr = ("127.0.0.1", 4162)
    event = decode_notification(encode_message(message), bundle=bundle, source_address=addr)
    payload = [vb for vb in event.varbinds if vb.oid not in (_UP, _TRAP)]
    assert event.uptime == 42
    assert event.notification_name == "NOTIF-MIB::linkDown"
    assert event.source_address == addr
    assert [b.member.object for b in event.member_bindings] == list(declared)
    assert len(event.member_bindings) == len(expected)
    for binding, idx in zip(event.member_bindings, expected, strict=True):
        assert binding.varbind is (None if idx is None else payload[idx])


@pytest.mark.parametrize("pdu_type", [PduType.SNMPV2_TRAP, PduType.INFORM_REQUEST])
def test_listener_orders_reply_before_event_enrichment(
    monkeypatch: pytest.MonkeyPatch, pdu_type: PduType
) -> None:
    addr = ("127.0.0.1", 4162)
    fields = (RawVarBind(_TRAP, ObjectIdentifierValue(_NOTE)),)
    request = SnmpMessage(1, "public", Pdu(pdu_type, 42, 0, 0, fields))
    packet = encode_message(request)
    server = _FakeServer([_FakeDatagram(packet, addr)])
    original = listener_module.notification_event_from_message
    entries = []

    def observe(*args, **kwargs):
        entries.append(tuple(server.sent))
        return original(*args, **kwargs)

    monkeypatch.setattr(listener_module, "notification_event_from_message", observe)
    listener = V2cNotificationListener(communities=["public"])
    listener._server = server
    assert asyncio.run(listener.receive()) == decode_notification(packet, source_address=addr)
    assert entries == [tuple(server.sent)]
    if pdu_type is PduType.INFORM_REQUEST:
        [(ack, destination)] = server.sent
        assert destination == addr
        assert decode_message(ack) == SnmpMessage(
            1, "public", Pdu(PduType.RESPONSE, 42, 0, 0, fields)
        )
    else:
        assert server.sent == []
