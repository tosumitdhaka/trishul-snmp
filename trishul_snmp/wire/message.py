"""SNMP message models and codecs."""

from __future__ import annotations

from dataclasses import dataclass

from trishul_snmp.errors import ProtocolError
from trishul_snmp.wire.asn1 import _decode_signed_integer, _encode_signed_integer
from trishul_snmp.wire.ber import (
    append_tlv,
    append_tlv_header,
    decode_length,
    decode_tlv,
    decode_tlv_view,
    encode_length,
    encode_tlv,
    expect_end,
)
from trishul_snmp.wire.pdu import Pdu, PduType, decode_pdu_from, encode_pdu

_SEQUENCE_TAG = 0x30
_INTEGER_TAG = 0x02
_OCTET_STRING_TAG = 0x04

SNMP_V1_VERSION = 0
SNMP_V2C_VERSION = 1

_V1_VERSION_TLV = b"\x02\x01\x00"
_V2C_VERSION_TLV = b"\x02\x01\x01"

_V1_FORBIDDEN_PDUS = frozenset(
    {
        PduType.GET_BULK,
        PduType.INFORM_REQUEST,
        PduType.SNMPV2_TRAP,
        PduType.REPORT,
    }
)


@dataclass(frozen=True, slots=True)
class SnmpMessage:
    """Low-level SNMP message."""

    version: int
    community: str
    pdu: Pdu


def encode_message(message: SnmpMessage) -> bytes:
    """Encode an SNMP message."""
    return _encode_message_python(message)


def decode_message(data: bytes) -> SnmpMessage:
    """Decode an SNMP message."""
    return _decode_message_python(data)


def _validate_version(version: int) -> None:
    if version not in (SNMP_V1_VERSION, SNMP_V2C_VERSION):
        raise ProtocolError(f"Unsupported SNMP version {version}")


def _validate_version_pdu(version: int, pdu_type: PduType) -> None:
    _validate_version(version)
    if version == SNMP_V1_VERSION and pdu_type in _V1_FORBIDDEN_PDUS:
        raise ProtocolError(f"SNMPv1 cannot carry {pdu_type.name} PDU")
    if version == SNMP_V2C_VERSION and pdu_type is PduType.TRAP:
        raise ProtocolError("SNMPv2c cannot carry SNMPv1 TRAP PDU")


def _encode_message_python(message: SnmpMessage) -> bytes:
    _validate_version_pdu(message.version, message.pdu.pdu_type)
    buf = bytearray(_V2C_VERSION_TLV if message.version == SNMP_V2C_VERSION else _V1_VERSION_TLV)
    append_tlv(buf, _OCTET_STRING_TAG, _encode_community(message.community))
    buf.extend(encode_pdu(message.pdu))
    return encode_tlv(_SEQUENCE_TAG, bytes(buf))


def _tlv_content_budget(limit: int) -> int:
    """Largest content length whose single-tag TLV fits, or negative if none fits."""
    # Start with the minimum (short-form) header, then allow for long-form
    # lengths. At UDP sizes at most two extra length octets are needed.
    size = limit - 2
    while size >= 0 and 1 + len(encode_length(size)) + size > limit:
        size -= 1
    return size


def _split_envelope(
    encoded: bytes | memoryview, field_count: int
) -> tuple[int, memoryview, memoryview]:
    """Split our encoder's TLV into its fixed fields and final nested TLV."""
    tag, body, _ = decode_tlv_view(encoded)
    offset = 0
    for _ in range(field_count):
        length, start = decode_length(body, offset + 1)
        offset = start + length
    return tag, body[:offset], body[offset:]


def _fit_encoded_bulk_response(encoded: bytes, limit: int) -> tuple[int, bytes] | None:
    """Trim a locally encoded response, reusing varbind bytes and retaining whole TLVs."""
    msg_tag, msg_fields, pdu = _split_envelope(encoded, 2)  # version, community
    pdu_tag, pdu_fields, vb_list = _split_envelope(pdu, 3)  # request-id, status, index
    list_tag, rows, _ = decode_tlv_view(vb_list)

    # Work from the outside in: reserve each enclosing header at the size it
    # will actually need after truncation, not its pre-truncation size.
    pdu_budget = _tlv_content_budget(limit) - len(msg_fields)
    list_budget = _tlv_content_budget(pdu_budget) - len(pdu_fields)
    row_budget = _tlv_content_budget(list_budget)
    if row_budget < 0:
        return None

    end = count = 0
    while end < len(rows):
        length, start = decode_length(rows, end + 1)
        if start + length > row_budget:
            break
        end = start + length
        count += 1

    list_size = 1 + len(encode_length(end)) + end
    pdu_content_size = len(pdu_fields) + list_size
    pdu_size = 1 + len(encode_length(pdu_content_size)) + pdu_content_size
    header = bytearray()
    append_tlv_header(header, msg_tag, len(msg_fields) + pdu_size)
    header.extend(msg_fields)
    append_tlv_header(header, pdu_tag, pdu_content_size)
    header.extend(pdu_fields)
    append_tlv_header(header, list_tag, end)
    return count, b"".join((header, rows[:end]))


def _decode_message_python(data: bytes) -> SnmpMessage:
    tag, content, offset = decode_tlv(data, 0)
    if tag != _SEQUENCE_TAG:
        raise ProtocolError(f"Expected SNMP message SEQUENCE, found 0x{tag:02x}")
    expect_end(data, offset)

    inner_offset = 0
    version, inner_offset = _decode_integer(content, inner_offset)
    _validate_version(version)
    community, inner_offset = _decode_octet_string(content, inner_offset)
    pdu_tag, pdu_content, pdu_offset = decode_tlv(content, inner_offset)
    pdu = decode_pdu_from(pdu_tag, pdu_content)
    expect_end(content, pdu_offset)
    _validate_version_pdu(version, pdu.pdu_type)
    return SnmpMessage(version=version, community=community, pdu=pdu)


def _encode_integer(value: int) -> bytes:
    return encode_tlv(_INTEGER_TAG, _encode_signed_integer(value))


def _encode_octet_string(value: bytes) -> bytes:
    return encode_tlv(_OCTET_STRING_TAG, value)


def _decode_integer(data: bytes, offset: int) -> tuple[int, int]:
    tag, content, new_offset = decode_tlv(data, offset)
    if tag != _INTEGER_TAG:
        raise ProtocolError(f"Expected INTEGER tag, found 0x{tag:02x}")
    return _decode_signed_integer(content), new_offset


def _decode_octet_string(data: bytes, offset: int) -> tuple[str, int]:
    tag, content, new_offset = decode_tlv(data, offset)
    if tag != _OCTET_STRING_TAG:
        raise ProtocolError(f"Expected OCTET STRING tag, found 0x{tag:02x}")
    try:
        community = content.decode("utf-8")
    except UnicodeDecodeError:
        community = content.decode("latin-1")
    return community, new_offset


def _encode_community(community: str) -> bytes:
    try:
        return community.encode("utf-8")
    except UnicodeEncodeError:
        return community.encode("latin-1")
