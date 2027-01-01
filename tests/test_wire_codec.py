from __future__ import annotations

from dataclasses import replace

import pytest

from trishul_snmp.types import IntegerValue, NullValue, OctetStringValue, TimeTicksValue
from trishul_snmp.wire.message import SnmpMessage, decode_message, encode_message
from trishul_snmp.wire.pdu import (
    Pdu,
    PduType,
    RawVarBind,
    build_null_varbinds,
    build_raw_varbinds,
    decode_pdu,
    encode_pdu,
)


def test_snmp_get_message_roundtrip() -> None:
    message = SnmpMessage(
        version=1,
        community="public",
        pdu=Pdu(
            pdu_type=PduType.GET,
            request_id=123,
            error_status=0,
            error_index=0,
            varbinds=(RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1, 3, 0), value=NullValue()),),
        ),
    )

    encoded = encode_message(message)
    decoded = decode_message(encoded)

    assert decoded.version == 1
    assert decoded.community == "public"
    assert decoded.pdu.pdu_type is PduType.GET
    assert decoded.pdu.request_id == 123
    assert decoded.pdu.varbinds[0].oid == (1, 3, 6, 1, 2, 1, 1, 3, 0)
    assert isinstance(decoded.pdu.varbinds[0].value, NullValue)


def test_snmp_response_message_roundtrip() -> None:
    message = SnmpMessage(
        version=1,
        community="public",
        pdu=Pdu(
            pdu_type=PduType.RESPONSE,
            request_id=99,
            error_status=0,
            error_index=0,
            varbinds=(
                RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1, 3, 0), value=TimeTicksValue(12345)),
                RawVarBind(
                    oid=(1, 3, 6, 1, 2, 1, 2, 2, 1, 2, 1),
                    value=OctetStringValue(b"eth0"),
                ),
            ),
        ),
    )

    encoded = encode_message(message)
    decoded = decode_message(encoded)

    assert decoded.pdu.pdu_type is PduType.RESPONSE
    assert decoded.pdu.request_id == 99
    assert isinstance(decoded.pdu.varbinds[0].value, TimeTicksValue)
    assert decoded.pdu.varbinds[0].value.value == 12345
    assert isinstance(decoded.pdu.varbinds[1].value, OctetStringValue)
    assert decoded.pdu.varbinds[1].value.value == b"eth0"


def test_snmp_message_community_latin1_roundtrip() -> None:
    message = SnmpMessage(
        version=1,
        community="\xff\xfe",
        pdu=Pdu(
            pdu_type=PduType.GET,
            request_id=1,
            error_status=0,
            error_index=0,
            varbinds=(RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1, 3, 0), value=NullValue()),),
        ),
    )

    encoded = encode_message(message)
    decoded = decode_message(encoded)

    assert decoded.community == "\xff\xfe"


def test_raw_varbind_builder_helpers() -> None:
    null_varbinds = build_null_varbinds(((1, 3, 6), (1, 3, 7)))
    explicit_varbinds = build_raw_varbinds(
        [
            ((1, 3, 6, 1), OctetStringValue(b"eth0")),
            ((1, 3, 6, 2), TimeTicksValue(42)),
        ]
    )

    assert len(null_varbinds) == 2
    assert isinstance(null_varbinds[0].value, NullValue)
    assert explicit_varbinds[0].oid == (1, 3, 6, 1)
    assert isinstance(explicit_varbinds[0].value, OctetStringValue)
    assert isinstance(explicit_varbinds[1].value, TimeTicksValue)


class _FalseRows(tuple[RawVarBind, ...]):
    def __bool__(self) -> bool:
        return False


class _UnsizedRows(tuple[RawVarBind, ...]):
    def __bool__(self) -> bool:
        raise AssertionError("codec consulted truth instead of iterating")

    def __len__(self) -> int:
        raise AssertionError("codec consulted length instead of iterating")


@pytest.mark.parametrize("rows_type", [tuple, _FalseRows, _UnsizedRows])
@pytest.mark.parametrize("row_count", [0, 1])
@pytest.mark.parametrize(
    ("version", "kind"), [(0, PduType.RESPONSE), (1, PduType.RESPONSE), (0, PduType.TRAP)]
)
def test_varbinds_encoded_by_iteration(
    version: int, kind: PduType, row_count: int, rows_type: type[tuple[RawVarBind, ...]]
) -> None:
    row = RawVarBind((1, 3, 6, 1, 2, 1, 1, 7, 0), IntegerValue(17))
    rows = (row,) * row_count
    if kind == PduType.TRAP:
        reference = Pdu(kind, 0, 0, 0, rows, enterprise=(1, 3, 6, 1, 4, 1, 8072))
    else:
        reference = Pdu(kind, 10, 0, 0, rows)
    # Use Pdu directly: the trap builder normalizes its iterable to a plain tuple.
    pdu = replace(reference, varbinds=rows_type(rows))
    encoded_pdu = encode_pdu(pdu)
    assert encoded_pdu == encode_pdu(reference)
    assert decode_pdu(encoded_pdu) == reference

    reference_message = SnmpMessage(version, "public", reference)
    encoded_message = encode_message(replace(reference_message, pdu=pdu))
    assert encoded_message == encode_message(reference_message)
    assert decode_message(encoded_message) == reference_message
