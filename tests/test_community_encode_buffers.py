"""Public encoding keeps immutable, independently specified bytes at BER length boundaries."""

import pytest

from trishul_snmp.types import NULL_VALUE, ObjectIdentifierValue, OctetStringValue
from trishul_snmp.wire.message import SnmpMessage, decode_message, encode_message
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind


def _tlv(tag: int, data: bytes) -> bytes:
    size = len(data)
    width = max(1, (size.bit_length() + 7) // 8)
    length = bytes((size,)) if size < 128 else bytes((128 + width,)) + size.to_bytes(width, "big")
    return bytes((tag,)) + length + data


def _encoded_response(rows: tuple[RawVarBind, ...], reference_rows: bytes) -> bytes:
    msg = SnmpMessage(1, "tést", Pdu(PduType.RESPONSE, -129, 0, 0, rows))
    pdu = _tlv(0xA2, bytes.fromhex("0202ff7f020100020100") + _tlv(0x30, reference_rows))
    actual = encode_message(msg)
    assert type(actual) is bytes
    assert actual == _tlv(0x30, bytes.fromhex("020101040574c3a97374") + pdu)
    assert decode_message(actual) == msg
    return actual


@pytest.mark.parametrize("size", [127, 128, 255, 256])
def test_public_encoding_preserves_short_long_short_oid_rows(size: int) -> None:
    # 1.3 encodes as 0x2b; a 2**28 arc encodes as 81 80 80 80 00.
    big, tail = divmod(size - 1, 5)
    oid = (1, 3) + (1 << 28,) * big + (1,) * tail
    payload = b"\x2b" + b"\x81\x80\x80\x80\x00" * big + b"\x01" * tail
    first = RawVarBind((0, 0), NULL_VALUE)
    last = RawVarBind((1, 3), NULL_VALUE)
    middle = RawVarBind(oid, ObjectIdentifierValue(oid))
    single = _encoded_response((first,), bytes.fromhex("30050601000500"))
    expected = bytes.fromhex("30050601000500") + _tlv(0x30, _tlv(6, payload) * 2)
    _encoded_response((first, middle, last), expected + bytes.fromhex("300506012b0500"))
    assert single == _encoded_response((first,), bytes.fromhex("30050601000500"))


@pytest.mark.parametrize("size", [0, 127, 128, 255, 256, 65535, 65536])
def test_public_encoding_preserves_octet_value_length_and_immutable_result(size: int) -> None:
    payload = b"x" * size
    _encoded_response(
        (RawVarBind((1, 3), OctetStringValue(payload)),),
        _tlv(0x30, bytes.fromhex("06012b") + _tlv(4, payload)),
    )


def test_public_encoding_keeps_empty_varbind_list() -> None:
    _encoded_response((), b"")
