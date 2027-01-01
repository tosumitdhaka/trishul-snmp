"""GETBULK prefix selection against the ordinary (uncapped) wire encoder."""

from dataclasses import replace
from unittest.mock import patch

import pytest

from trishul_snmp.errors import ProtocolError
from trishul_snmp.responder.server import V2cResponder
from trishul_snmp.responder.sources import CallbackObjectSource
from trishul_snmp.types import NULL_VALUE, OID, Counter32Value, IntegerValue, OctetStringValue
from trishul_snmp.wire import pdu as wire_pdu
from trishul_snmp.wire.ber import decode_tlv
from trishul_snmp.wire.message import SnmpMessage, _fit_encoded_bulk_response, encode_message
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind

_ROOT = (1, 3, 6, 1, 4, 1, 99999)


def _wire(rows: tuple[RawVarBind, ...]) -> bytes:
    return encode_message(SnmpMessage(1, "tést", Pdu(PduType.RESPONSE, -32769, 0, 0, rows)))


def _envelope_sizes(encoded: bytes) -> dict[str, int]:
    _, msg, _ = decode_tlv(encoded)
    _, _, offset = decode_tlv(msg)
    _, _, offset = decode_tlv(msg, offset)
    _, pdu, _ = decode_tlv(msg, offset)
    offset = 0
    for _ in range(3):
        _, _, offset = decode_tlv(pdu, offset)
    _, rows, _ = decode_tlv(pdu, offset)
    return {"message": len(msg), "pdu": len(pdu), "list": len(rows)}


@pytest.mark.parametrize("level", ["message", "pdu", "list"])
@pytest.mark.parametrize("length", [127, 128, 255, 256])
def test_ber_prefix_at_nested_length_boundaries(level: str, length: int) -> None:
    # Exercise the codec below the responder's public 484-byte minimum, too.
    first = RawVarBind((*_ROOT, 1), IntegerValue(7))
    for width in range(length):
        rows = (first, RawVarBind((*_ROOT, 2), OctetStringValue(b"x" * width)))
        exact = _wire(rows)
        if _envelope_sizes(exact)[level] == length:
            break
    else:
        pytest.fail(f"fixture did not reach {level} length {length}")
    full = _wire((*rows, RawVarBind((*_ROOT, 3), OctetStringValue(b"y" * 300))))
    assert _fit_encoded_bulk_response(full, len(exact) - 1) == (1, _wire((first,)))
    assert _fit_encoded_bulk_response(full, len(exact)) == (2, exact)
    assert _fit_encoded_bulk_response(full, len(exact) + 1) == (2, exact)


def test_bulk_mixed_prefix_keeps_callback_order_and_single_encoding() -> None:
    # First column is a non-repeater; stop mid-repetition at the varbind cap.
    # Returned values depend on callback order, including those later discarded.
    starts = (0, 10, 20)
    expected_calls = [0, 10, 20, 11, 21, 12]
    widths = [128, 256, 24, 31, 127, 255]
    rows = tuple(
        RawVarBind((*_ROOT, arc + 1), OctetStringValue(bytes((i,)) * widths[i]))
        for i, arc in enumerate(expected_calls)
    )
    calls: list[int] = []

    def lookup(oid: OID) -> tuple[OID, OctetStringValue]:
        i = len(calls)
        calls.append(oid[-1])
        return (*_ROOT, oid[-1] + 1), OctetStringValue(bytes((i,)) * widths[i])

    source = CallbackObjectSource(exact_lookup=lambda _: None, next_lookup=lookup)
    req = SnmpMessage(
        1,
        "tést",
        Pdu(
            PduType.GET_BULK,
            -32769,
            1,
            99,
            tuple(RawVarBind((*_ROOT, n), NULL_VALUE) for n in starts),
        ),
    )
    cap = len(_wire(rows[:4]))
    for delta, keep in ((-1, 3), (0, 4), (1, 4)):
        calls.clear()
        responder = V2cResponder(source=source, max_bulk_varbinds=6, max_response_bytes=cap + delta)
        with patch.object(
            wire_pdu, "_append_oid_payload", wraps=wire_pdu._append_oid_payload
        ) as encode_oid:
            actual = responder._build_response_bytes(req)
        assert calls == expected_calls
        assert encode_oid.call_count == len(rows)
        assert actual == _wire(rows[:keep])


def test_empty_prefix_and_unencodable_discarded_tail() -> None:
    response = SnmpMessage(
        1,
        "c" * 480,
        Pdu(PduType.RESPONSE, 1, 0, 0, (RawVarBind(_ROOT, OctetStringValue(b"x" * 600)),)),
    )
    empty = replace(response, pdu=replace(response.pdu, varbinds=()))
    cap = len(encode_message(empty))
    assert (
        V2cResponder(max_response_bytes=cap - 1)._truncate_bulk_response_with_bytes(response)
        is None
    )
    responder = V2cResponder(max_response_bytes=cap)
    assert responder._truncate_bulk_response_with_bytes(response) == (empty, encode_message(empty))
    # The uncapped builder would reject this value. Hiding it behind a byte cap
    # must not silently turn the error into a successful truncated reply.
    bad = replace(
        response.pdu, varbinds=(*response.pdu.varbinds, RawVarBind(_ROOT, Counter32Value(2**32)))
    )
    with pytest.raises(ProtocolError):
        responder._truncate_bulk_response_with_bytes(replace(response, pdu=bad))
