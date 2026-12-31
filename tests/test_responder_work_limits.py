"""Responder byte and object views must agree, including discarded callbacks."""

from __future__ import annotations

from dataclasses import replace
from typing import Any
from unittest.mock import patch

import pytest

from trishul_snmp import CallbackObjectSource, V2cResponder
from trishul_snmp.errors import ProtocolError
from trishul_snmp.responder import server as responder_server
from trishul_snmp.types import (
    END_OF_MIB_VIEW_VALUE,
    NULL_VALUE,
    OID,
    Counter32Value,
    IntegerValue,
    OctetStringValue,
    SnmpValueType,
)
from trishul_snmp.wire.message import SnmpMessage, decode_message, encode_message
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind

ROOT = (1, 3, 6, 1, 4, 1, 99999)


def bulk(keys: tuple[int, ...], non: int, reps: int) -> SnmpMessage:
    return SnmpMessage(
        1,
        "public",
        Pdu(
            PduType.GET_BULK, 37, non, reps, tuple(RawVarBind((*ROOT, k), NULL_VALUE) for k in keys)
        ),
    )


def test_oversized_middle_row_excludes_small_tail_without_skipping_callbacks() -> None:
    calls: list[int] = []
    values = (IntegerValue(1), OctetStringValue(b"m" * 600), IntegerValue(3))

    def next_row(oid: OID) -> tuple[OID, SnmpValueType]:
        calls.append(oid[-1])
        return (*ROOT, oid[-1] + 1), values[oid[-1]]

    server = V2cResponder(
        source=CallbackObjectSource(exact_lookup=lambda _: None, next_lookup=next_row),
        max_response_bytes=484,
    )
    req = bulk((0,), 0, 3)
    expected = replace(
        req, pdu=Pdu(PduType.RESPONSE, 37, 0, 0, (RawVarBind((*ROOT, 1), values[0]),))
    )
    assert server._build_response_bytes(req) == encode_message(expected)
    assert calls == [0, 1, 2]
    calls.clear()
    assert server._build_response_message(req) == expected
    assert calls == [0, 1, 2]


def test_all_callbacks_precede_validation_of_discarded_values() -> None:
    calls: list[int] = []

    def next_row(oid: OID) -> tuple[OID, SnmpValueType]:
        n = oid[-1]
        calls.append(n)
        if n == 3:
            raise LookupError("last source callback")
        value = Counter32Value(2**32) if n == 1 else OctetStringValue(b"s" * 600)
        return (*ROOT, n + 1), value

    server = V2cResponder(
        source=CallbackObjectSource(exact_lookup=lambda _: None, next_lookup=next_row),
        max_response_bytes=484,
    )
    with pytest.raises(LookupError, match="last source callback"):
        server._build_response_bytes(bulk((0,), 0, 4))
    assert calls == [0, 1, 2, 3]
    calls.clear()
    with pytest.raises(ProtocolError):
        server._build_response_bytes(bulk((0,), 0, 3))
    assert calls == [0, 1, 2]


@pytest.mark.parametrize(
    ("non", "reps", "limit", "calls_expected"),
    [
        (0, 5, 2, [1, 10]),
        (1, 5, 1, [1]),
        (1, 0, 3, [1]),
        (0, 0, 3, []),
        (4, 5, 2, [1, 10]),
        (0, 3, 9, [1, 10, 20, 11, 21, 22]),
    ],
)
def test_reachable_columns_and_fixed_stride(
    non: int, reps: int, limit: int, calls_expected: list[int]
) -> None:
    calls: list[int] = []

    def next_row(oid: OID) -> tuple[OID, IntegerValue] | None:
        n = oid[-1]
        calls.append(n)
        if n in (1, 11, 22):
            return None
        return (*ROOT, n + 1), IntegerValue(n + 1)

    server = V2cResponder(
        source=CallbackObjectSource(exact_lookup=lambda _: None, next_lookup=next_row),
        max_bulk_varbinds=limit,
    )
    req = bulk((1, 10, 20), non, reps)
    raw = server._build_response_bytes(req)
    assert raw is not None
    assert calls == calls_expected
    decoded = decode_message(raw)
    calls.clear()
    assert server._build_response_message(req) == decoded
    assert calls == calls_expected
    if limit == 9:
        assert tuple((v.oid[-1], v.value) for v in decoded.pdu.varbinds) == (
            (1, END_OF_MIB_VIEW_VALUE),
            (11, IntegerValue(11)),
            (21, IntegerValue(21)),
            (1, END_OF_MIB_VIEW_VALUE),
            (11, END_OF_MIB_VIEW_VALUE),
            (22, IntegerValue(22)),
            (1, END_OF_MIB_VIEW_VALUE),
            (11, END_OF_MIB_VIEW_VALUE),
            (22, END_OF_MIB_VIEW_VALUE),
        )


def test_fitting_bulk_object_view_retains_same_untrimmed_response() -> None:
    original = SnmpMessage(
        1, "public", Pdu(PduType.RESPONSE, 37, 0, 0, (RawVarBind(ROOT, IntegerValue(1)),))
    )
    server = V2cResponder()
    fitted = server._truncate_bulk_response_with_bytes(original)
    assert fitted is not None
    assert fitted[0] is original
    assert fitted[1] == encode_message(original)
    assert server._truncate_bulk_response(original) is original


@pytest.mark.parametrize("kind", [PduType.GET, PduType.GET_NEXT, PduType.SET])
def test_nonbulk_toobig_and_oversized_empty_envelope(kind: PduType) -> None:
    value = OctetStringValue(b"x" * 600)
    rows = (RawVarBind((*ROOT, 1), value),)
    source = CallbackObjectSource(
        exact_lookup=lambda _: value, next_lookup=lambda _: ((*ROOT, 1), value)
    )
    server = V2cResponder(source=source, max_response_bytes=484)
    req = SnmpMessage(1, "public", Pdu(kind, 37, 0, 0, rows))
    expected = replace(req, pdu=Pdu(PduType.RESPONSE, 37, 1, 0, ()))
    assert server._build_response_with_bytes(req) == (expected, encode_message(expected))
    assert server._build_response_bytes(req) == encode_message(expected)
    assert server._build_response_message(req) == expected
    req = replace(req, community="c" * 480)
    assert server._build_response_with_bytes(req) is None
    assert server._build_response_bytes(req) is None
    assert server._build_response_message(req) is None


def test_empty_bulk_envelope_and_discarded_tail_validation_precedence() -> None:
    seen: list[int] = []

    def lookup(oid: OID) -> tuple[OID, SnmpValueType]:
        seen.append(oid[-1])
        value = Counter32Value(2**32) if oid[-1] == 1 else OctetStringValue(b"x" * 600)
        return (*ROOT, oid[-1] + 1), value

    server = V2cResponder(
        source=CallbackObjectSource(exact_lookup=lambda _: None, next_lookup=lookup),
        max_response_bytes=484,
    )
    req = replace(bulk((0,), 0, 1), community="c" * 480)
    assert server._build_response_bytes(req) is None
    assert seen == [0]
    seen.clear()
    req = replace(req, pdu=replace(req.pdu, error_index=2))
    with pytest.raises(ProtocolError):
        server._build_response_bytes(req)
    assert seen == [0, 1]


@pytest.mark.parametrize(
    ("non", "reps", "limit", "expected"),
    [
        (1, 1, 3, [1, 10, 20]),
        (1, 1, 2, [1, 10]),
        (1, 0, 4, [1]),
        (0, 1, 2, [1, 10]),
        (2, 1, 2, [1, 10]),
    ],
)
def test_bulk_one_or_zero_rep_partial_and_source_errors(
    non: int, reps: int, limit: int, expected: list[int]
) -> None:
    calls: list[int] = []
    fail = False

    def lookup(oid: OID) -> tuple[OID, IntegerValue]:
        n = oid[-1]
        calls.append(n)
        if fail and n == expected[-1]:
            raise RuntimeError("reachable callback failure")
        return (*ROOT, n + 1), IntegerValue(n + 1)

    server = V2cResponder(
        source=CallbackObjectSource(exact_lookup=lambda _: None, next_lookup=lookup),
        max_bulk_varbinds=limit,
    )
    req = bulk((1, 10, 20, 30), non, reps)
    expected_result = replace(
        req,
        pdu=Pdu(
            PduType.RESPONSE,
            37,
            0,
            0,
            tuple(RawVarBind((*ROOT, n + 1), IntegerValue(n + 1)) for n in expected),
        ),
    )
    assert server._build_response_bytes(req) == encode_message(expected_result)
    assert calls == expected
    calls.clear()
    fail = True
    with pytest.raises(RuntimeError, match="reachable callback failure"):
        server._build_response_bytes(req)
    assert calls == expected


def test_live_capped_bytes_do_not_replace_response_objects() -> None:
    value = OctetStringValue(b"x" * 250)
    source = CallbackObjectSource(
        exact_lookup=lambda _: None, next_lookup=lambda oid: ((*ROOT, oid[-1] + 1), value)
    )
    server = V2cResponder(source=source, max_response_bytes=484)
    req = bulk((0,), 0, 3)
    expected = replace(req, pdu=Pdu(PduType.RESPONSE, 37, 0, 0, (RawVarBind((*ROOT, 1), value),)))
    with patch.object(responder_server, "replace", wraps=replace) as replace_response:
        assert server._build_response_bytes(req) == encode_message(expected)
        replace_response.assert_not_called()
        assert server._build_response_message(req) == expected
        assert replace_response.call_count == 2


@pytest.mark.parametrize(
    ("non", "reps", "cap", "reads"),
    [
        (0, 25, 8, 8),
        (8, 25, 8, 8),
        (0, 0, 256, 0),
    ],
)
def test_unreachable_input_oids_are_not_prepared(non: int, reps: int, cap: int, reads: int) -> None:
    touched: list[OID] = []

    class TrackedVarBind(RawVarBind):
        def __getattribute__(self, name: str) -> Any:
            value = super().__getattribute__(name)
            if name == "oid":
                touched.append(value)
            return value

    req = SnmpMessage(
        1,
        "public",
        Pdu(
            PduType.GET_BULK,
            37,
            non,
            reps,
            tuple(TrackedVarBind((*ROOT, n), NULL_VALUE) for n in range(64)),
        ),
    )
    server = V2cResponder(max_bulk_varbinds=cap)
    response = server._build_response_bytes(req)
    assert response is not None
    assert len(touched) == reads
    assert touched == [(*ROOT, n) for n in range(reads)]
    expected = tuple(RawVarBind((*ROOT, n), END_OF_MIB_VIEW_VALUE) for n in range(reads))
    assert decode_message(response).pdu.varbinds == expected
