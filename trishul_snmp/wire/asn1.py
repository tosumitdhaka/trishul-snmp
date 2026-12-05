"""ASN.1 value encode/decode helpers for SNMP."""

from __future__ import annotations

from trishul_snmp.errors import ProtocolError
from trishul_snmp.types import (
    END_OF_MIB_VIEW_VALUE,
    NO_SUCH_INSTANCE_VALUE,
    NO_SUCH_OBJECT_VALUE,
    NULL_VALUE,
    Counter32Value,
    Counter64Value,
    EndOfMibViewValue,
    Gauge32Value,
    IntegerValue,
    IpAddressValue,
    NoSuchInstanceValue,
    NoSuchObjectValue,
    NullValue,
    ObjectIdentifierValue,
    OctetStringValue,
    OpaqueValue,
    SnmpValueType,
    TimeTicksValue,
)
from trishul_snmp.wire.ber import decode_tlv, encode_tlv, expect_end

_INTEGER_TAG = 0x02
_OCTET_STRING_TAG = 0x04
_NULL_TAG = 0x05
_OBJECT_IDENTIFIER_TAG = 0x06
_IP_ADDRESS_TAG = 0x40
_COUNTER32_TAG = 0x41
_GAUGE32_TAG = 0x42
_TIMETICKS_TAG = 0x43
_OPAQUE_TAG = 0x44
_COUNTER64_TAG = 0x46
_NO_SUCH_OBJECT_TAG = 0x80
_NO_SUCH_INSTANCE_TAG = 0x81
_END_OF_MIB_VIEW_TAG = 0x82

_INT32_MIN = -(1 << 31)
_INT32_MAX = (1 << 31) - 1
_MAX_INT32_BYTES = 4
_UINT32_MAX = (1 << 32) - 1
_UINT64_MAX = (1 << 64) - 1
_MAX_UINT64_BYTES = 9
_OID_ARC_MAX = (1 << 32) - 1
_MAX_OID_ARCS = 128
# Maximum base-128 octets for a 32-bit OID arc (or 80 + 2**32 - 1 <= 33 bits -> ceil(33/7) = 5).
_MAX_BASE128_OCTETS = 5


def encode_value(value: SnmpValueType) -> bytes:
    """Encode an SNMP value object to BER."""
    if isinstance(value, IntegerValue):
        return encode_tlv(_INTEGER_TAG, _encode_signed_integer(value.value))
    if isinstance(value, OctetStringValue):
        return encode_tlv(_OCTET_STRING_TAG, value.value)
    if isinstance(value, NullValue):
        return encode_tlv(_NULL_TAG, b"")
    if isinstance(value, ObjectIdentifierValue):
        return encode_tlv(_OBJECT_IDENTIFIER_TAG, _encode_oid(value.value))
    if isinstance(value, IpAddressValue):
        return encode_tlv(_IP_ADDRESS_TAG, _encode_ip_address(value.value))
    if isinstance(value, Counter32Value):
        return encode_tlv(
            _COUNTER32_TAG,
            _encode_unsigned_integer(value.value, max_value=_UINT32_MAX, field="Counter32"),
        )
    if isinstance(value, Gauge32Value):
        return encode_tlv(
            _GAUGE32_TAG,
            _encode_unsigned_integer(value.value, max_value=_UINT32_MAX, field="Gauge32"),
        )
    if isinstance(value, TimeTicksValue):
        return encode_tlv(
            _TIMETICKS_TAG,
            _encode_unsigned_integer(value.value, max_value=_UINT32_MAX, field="TimeTicks"),
        )
    if isinstance(value, OpaqueValue):
        return encode_tlv(_OPAQUE_TAG, value.value)
    if isinstance(value, Counter64Value):
        return encode_tlv(
            _COUNTER64_TAG,
            _encode_unsigned_integer(value.value, max_value=_UINT64_MAX, field="Counter64"),
        )
    if isinstance(value, NoSuchObjectValue):
        return encode_tlv(_NO_SUCH_OBJECT_TAG, b"")
    if isinstance(value, NoSuchInstanceValue):
        return encode_tlv(_NO_SUCH_INSTANCE_TAG, b"")
    if isinstance(value, EndOfMibViewValue):
        return encode_tlv(_END_OF_MIB_VIEW_TAG, b"")
    raise ProtocolError(f"Unsupported SNMP value type: {type(value)!r}")


def decode_value_from(tag: int, content: bytes | memoryview) -> SnmpValueType:
    """Decode an SNMP value object from an already-parsed BER tag and content."""
    if tag == _INTEGER_TAG:
        return IntegerValue(_decode_signed_integer(content))
    if tag == _OCTET_STRING_TAG:
        raw = content.tobytes() if isinstance(content, memoryview) else content
        return OctetStringValue(raw)
    if tag == _NULL_TAG:
        _require_empty(content, tag=tag)
        return NULL_VALUE
    if tag == _OBJECT_IDENTIFIER_TAG:
        return ObjectIdentifierValue(_decode_oid(content))
    if tag == _IP_ADDRESS_TAG:
        return IpAddressValue(_decode_ip_address(content))
    if tag == _COUNTER32_TAG:
        return Counter32Value(
            _decode_unsigned_integer(content, max_value=_UINT32_MAX, field="Counter32")
        )
    if tag == _GAUGE32_TAG:
        return Gauge32Value(
            _decode_unsigned_integer(content, max_value=_UINT32_MAX, field="Gauge32")
        )
    if tag == _TIMETICKS_TAG:
        return TimeTicksValue(
            _decode_unsigned_integer(content, max_value=_UINT32_MAX, field="TimeTicks")
        )
    if tag == _OPAQUE_TAG:
        raw = content.tobytes() if isinstance(content, memoryview) else content
        return OpaqueValue(raw)
    if tag == _COUNTER64_TAG:
        return Counter64Value(
            _decode_unsigned_integer(content, max_value=_UINT64_MAX, field="Counter64")
        )
    if tag == _NO_SUCH_OBJECT_TAG:
        _require_empty(content, tag=tag)
        return NO_SUCH_OBJECT_VALUE
    if tag == _NO_SUCH_INSTANCE_TAG:
        _require_empty(content, tag=tag)
        return NO_SUCH_INSTANCE_VALUE
    if tag == _END_OF_MIB_VIEW_TAG:
        _require_empty(content, tag=tag)
        return END_OF_MIB_VIEW_VALUE
    raise ProtocolError(f"Unsupported SNMP value tag 0x{tag:02x}")


def decode_value(data: bytes) -> SnmpValueType:
    """Decode a BER-encoded SNMP value object."""
    tag, content, offset = decode_tlv(data, 0)
    expect_end(data, offset)
    return decode_value_from(tag, content)


def _encode_signed_integer(value: int) -> bytes:
    if value < _INT32_MIN or value > _INT32_MAX:
        raise ProtocolError(
            f"INTEGER value {value} out of Integer32 range ({_INT32_MIN}..{_INT32_MAX})"
        )
    if value == 0:
        return b"\x00"
    length = max(1, (value.bit_length() + 8) // 8)
    encoded = value.to_bytes(length, "big", signed=True)
    while len(encoded) > 1 and (
        (encoded[0] == 0x00 and (encoded[1] & 0x80) == 0)
        or (encoded[0] == 0xFF and (encoded[1] & 0x80) == 0x80)
    ):
        encoded = encoded[1:]
    return encoded


def _decode_signed_integer(content: bytes | memoryview) -> int:
    if not content:
        raise ProtocolError("INTEGER content cannot be empty")
    if len(content) > 1 and (
        (content[0] == 0x00 and (content[1] & 0x80) == 0)
        or (content[0] == 0xFF and (content[1] & 0x80) == 0x80)
    ):
        raise ProtocolError("INTEGER content is not minimally encoded")
    if len(content) > _MAX_INT32_BYTES:
        raise ProtocolError(
            f"INTEGER content exceeds Integer32 range ({len(content)} > {_MAX_INT32_BYTES} bytes)"
        )
    return int.from_bytes(content, "big", signed=True)


def _encode_unsigned_integer(
    value: int,
    *,
    max_value: int | None = None,
    field: str = "Unsigned integer",
) -> bytes:
    if value < 0:
        raise ProtocolError("Unsigned SNMP values cannot be negative")
    if max_value is not None and value > max_value:
        raise ProtocolError(f"{field} value {value} exceeds maximum {max_value}")
    if value == 0:
        return b"\x00"
    encoded = value.to_bytes((value.bit_length() + 7) // 8, "big")
    if encoded[0] & 0x80:
        encoded = b"\x00" + encoded
    return encoded


def _decode_unsigned_integer(
    content: bytes | memoryview,
    *,
    max_value: int | None = None,
    field: str = "Unsigned integer",
) -> int:
    if not content:
        raise ProtocolError("Unsigned integer content cannot be empty")
    if (len(content) > 1 and content[0] == 0x00 and (content[1] & 0x80) == 0) or (
        content[0] & 0x80
    ) != 0:
        raise ProtocolError(f"{field} content is not minimally encoded")
    max_bytes = (
        ((max_value.bit_length() + 7) // 8 + 1) if max_value is not None else _MAX_UINT64_BYTES
    )
    if len(content) > max_bytes:
        raise ProtocolError(
            f"{field} content exceeds maximum length ({len(content)} > {max_bytes} bytes)"
        )
    value = int.from_bytes(content, "big", signed=False)
    if max_value is not None and value > max_value:
        raise ProtocolError(f"{field} value {value} exceeds maximum {max_value}")
    return value


def _encode_oid(oid: tuple[int, ...]) -> bytes:
    if len(oid) < 2:
        raise ProtocolError("OBJECT IDENTIFIER requires at least two arcs")
    if len(oid) > _MAX_OID_ARCS:
        raise ProtocolError(f"OBJECT IDENTIFIER exceeds maximum of {_MAX_OID_ARCS} arcs")
    if oid[0] < 0 or oid[0] > 2:
        raise ProtocolError("First OID arc must be 0, 1, or 2")
    if oid[1] < 0:
        raise ProtocolError("OID arcs cannot be negative")
    if oid[0] < 2 and oid[1] >= 40:
        raise ProtocolError("Second OID arc must be < 40 when the first arc is 0 or 1")
    if oid[1] > _OID_ARC_MAX:
        raise ProtocolError(f"OID arc {oid[1]} exceeds maximum {_OID_ARC_MAX}")

    # The first subidentifier packs arcs 0 and 1: first_arc * 40 + second_arc.
    # For first arc 2 the combined value is 80 + second_arc and may span
    # multiple base-128 bytes (second arcs >= 40 are valid).
    combined = oid[0] * 40 + oid[1] if oid[0] < 2 else 80 + oid[1]
    content = bytearray(_encode_base128(combined))
    for arc in oid[2:]:
        if arc < 0:
            raise ProtocolError("OID arcs cannot be negative")
        if arc > _OID_ARC_MAX:
            raise ProtocolError(f"OID arc {arc} exceeds maximum {_OID_ARC_MAX}")
        content.extend(_encode_base128(arc))
    return bytes(content)


def _decode_oid(content: bytes | memoryview) -> tuple[int, ...]:
    if not content:
        raise ProtocolError("OBJECT IDENTIFIER content cannot be empty")
    # The first subidentifier may span multiple base-128 bytes, so decode it
    # like every other subidentifier and then split the combined value.
    first, offset = _decode_base128(content, 0)
    if first < 40:
        first_arc, second_arc = 0, first
    elif first < 80:
        first_arc, second_arc = 1, first - 40
    else:
        first_arc, second_arc = 2, first - 80
    if second_arc > _OID_ARC_MAX:
        raise ProtocolError(f"OID subidentifier {second_arc} exceeds maximum {_OID_ARC_MAX}")

    arcs = [first_arc, second_arc]
    while offset < len(content):
        if len(arcs) >= _MAX_OID_ARCS:
            raise ProtocolError(f"OBJECT IDENTIFIER exceeds maximum of {_MAX_OID_ARCS} arcs")
        arc, offset = _decode_base128(content, offset)
        if arc > _OID_ARC_MAX:
            raise ProtocolError(f"OID subidentifier {arc} exceeds maximum {_OID_ARC_MAX}")
        arcs.append(arc)
    return tuple(arcs)


def _encode_base128(value: int) -> bytes:
    if value == 0:
        return b"\x00"
    chunks: list[int] = []
    while value:
        chunks.append(value & 0x7F)
        value >>= 7
    encoded = bytearray()
    for index, chunk in enumerate(reversed(chunks)):
        if index < len(chunks) - 1:
            encoded.append(0x80 | chunk)
        else:
            encoded.append(chunk)
    return bytes(encoded)


def _decode_base128(content: bytes | memoryview, offset: int) -> tuple[int, int]:
    if offset >= len(content):
        raise ProtocolError("Truncated base-128 value")
    if content[offset] == 0x80:
        raise ProtocolError("OID base-128 subidentifier is not minimally encoded (leading 0x80)")
    value = 0
    octets = 0
    while True:
        if offset >= len(content):
            raise ProtocolError("Truncated base-128 value")
        octets += 1
        if octets > _MAX_BASE128_OCTETS:
            raise ProtocolError(
                f"OID base-128 subidentifier exceeds maximum length ({_MAX_BASE128_OCTETS} octets)"
            )
        byte = content[offset]
        offset += 1
        value = (value << 7) | (byte & 0x7F)
        if (byte & 0x80) == 0:
            return value, offset


def _encode_ip_address(value: str) -> bytes:
    parts = value.split(".")
    if len(parts) != 4:
        raise ProtocolError(f"IPv4 address must contain four octets: {value!r}")
    try:
        octets = [int(part) for part in parts]
    except ValueError as exc:
        raise ProtocolError(f"IPv4 address contains a non-numeric octet: {value!r}") from exc
    if any(octet < 0 or octet > 255 for octet in octets):
        raise ProtocolError(f"IPv4 octets must be between 0 and 255: {value!r}")
    return bytes(octets)


def _decode_ip_address(content: bytes | memoryview) -> str:
    if len(content) != 4:
        raise ProtocolError("IpAddress values must contain exactly four octets")
    return ".".join(str(octet) for octet in content)


def _require_empty(content: bytes | memoryview, *, tag: int) -> None:
    if content:
        raise ProtocolError(f"Zero-length value expected for tag 0x{tag:02x}")
