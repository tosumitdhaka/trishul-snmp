"""SNMP message models and codecs."""

from __future__ import annotations

from dataclasses import dataclass

from trishul_snmp.errors import ProtocolError
from trishul_snmp.wire.asn1 import _decode_signed_integer
from trishul_snmp.wire.ber import decode_tlv, encode_tlv, expect_end
from trishul_snmp.wire.pdu import Pdu, PduType, decode_pdu, encode_pdu

_SEQUENCE_TAG = 0x30
_INTEGER_TAG = 0x02
_OCTET_STRING_TAG = 0x04

SNMP_V1_VERSION = 0
SNMP_V2C_VERSION = 1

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
    content = b"".join(
        [
            _encode_integer(message.version),
            _encode_octet_string(_encode_community(message.community)),
            encode_pdu(message.pdu),
        ]
    )
    return encode_tlv(_SEQUENCE_TAG, content)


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
    pdu = decode_pdu(bytes([pdu_tag]) + _reencode_length_prefixed(pdu_content))
    inner_offset = pdu_offset
    expect_end(content, inner_offset)
    _validate_version_pdu(version, pdu.pdu_type)
    return SnmpMessage(version=version, community=community, pdu=pdu)


def _encode_integer(value: int) -> bytes:
    from trishul_snmp.types import IntegerValue
    from trishul_snmp.wire.asn1 import encode_value

    return encode_value(IntegerValue(value))


def _encode_octet_string(value: bytes) -> bytes:
    from trishul_snmp.types import OctetStringValue
    from trishul_snmp.wire.asn1 import encode_value

    return encode_value(OctetStringValue(value))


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


def _reencode_length_prefixed(content: bytes) -> bytes:
    from trishul_snmp.wire.ber import encode_length

    return encode_length(len(content)) + content
