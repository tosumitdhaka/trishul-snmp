"""ASN.1 value encode/decode helpers for SNMP."""

from __future__ import annotations

import ipaddress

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
from trishul_snmp.wire.ber import _SINGLE_BYTE, decode_tlv, encode_tlv, expect_end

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

_NULL_TLV = b"\x05\x00"
_NO_SUCH_OBJECT_TLV = b"\x80\x00"
_NO_SUCH_INSTANCE_TLV = b"\x81\x00"
_END_OF_MIB_VIEW_TLV = b"\x82\x00"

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
    if isinstance(value, NullValue):
        return _NULL_TLV
    if isinstance(value, IntegerValue):
        return encode_tlv(_INTEGER_TAG, _encode_signed_integer(value.value))
    if isinstance(value, OctetStringValue):
        return encode_tlv(_OCTET_STRING_TAG, value.value)
    if isinstance(value, ObjectIdentifierValue):
        return encode_tlv(_OBJECT_IDENTIFIER_TAG, _encode_oid(value.value))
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
    if isinstance(value, Counter64Value):
        return encode_tlv(
            _COUNTER64_TAG,
            _encode_unsigned_integer(value.value, max_value=_UINT64_MAX, field="Counter64"),
        )
    if isinstance(value, IpAddressValue):
        return encode_tlv(_IP_ADDRESS_TAG, _encode_ip_address(value.value))
    if isinstance(value, OpaqueValue):
        return encode_tlv(_OPAQUE_TAG, value.value)
    if isinstance(value, NoSuchObjectValue):
        return _NO_SUCH_OBJECT_TLV
    if isinstance(value, NoSuchInstanceValue):
        return _NO_SUCH_INSTANCE_TLV
    if isinstance(value, EndOfMibViewValue):
        return _END_OF_MIB_VIEW_TLV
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
    if -128 <= value <= 127:
        return _SINGLE_BYTE[value & 0xFF]
    if value < _INT32_MIN or value > _INT32_MAX:
        raise ProtocolError(
            f"INTEGER value {value} out of Integer32 range ({_INT32_MIN}..{_INT32_MAX})"
        )
    if -32768 <= value <= 32767:
        return value.to_bytes(2, "big", signed=True)
    if -8388608 <= value <= 8388607:
        return value.to_bytes(3, "big", signed=True)
    return value.to_bytes(4, "big", signed=True)


def _decode_signed_integer(content: bytes | memoryview) -> int:
    n = len(content)
    if n == 1:
        b = content[0]
        return b - 256 if b >= 128 else b
    if n == 0:
        raise ProtocolError("INTEGER content cannot be empty")
    if (content[0] == 0x00 and (content[1] & 0x80) == 0) or (
        content[0] == 0xFF and (content[1] & 0x80) == 0x80
    ):
        raise ProtocolError("INTEGER content is not minimally encoded")
    if n > _MAX_INT32_BYTES:
        raise ProtocolError(
            f"INTEGER content exceeds Integer32 range ({n} > {_MAX_INT32_BYTES} bytes)"
        )
    return int.from_bytes(content, "big", signed=True)


def _encode_unsigned_integer(
    value: int,
    *,
    max_value: int | None = None,
    field: str = "Unsigned integer",
) -> bytes:
    if 0 <= value < 0x80:
        if max_value is not None and value > max_value:
            raise ProtocolError(f"{field} value {value} exceeds maximum {max_value}")
        return _SINGLE_BYTE[value]
    if value < 0:
        raise ProtocolError("Unsigned SNMP values cannot be negative")
    if max_value is not None and value > max_value:
        raise ProtocolError(f"{field} value {value} exceeds maximum {max_value}")
    encoded = value.to_bytes((value.bit_length() + 7) // 8, "big")
    if encoded[0] & 0x80:
        return b"\x00" + encoded
    return encoded


def _decode_unsigned_integer(
    content: bytes | memoryview,
    *,
    max_value: int | None = None,
    field: str = "Unsigned integer",
) -> int:
    n = len(content)
    if n == 1:
        b = content[0]
        if (b & 0x80) != 0:
            raise ProtocolError(f"{field} content is not minimally encoded")
        if max_value is not None and b > max_value:
            raise ProtocolError(f"{field} value {b} exceeds maximum {max_value}")
        return b
    if n == 0:
        raise ProtocolError("Unsigned integer content cannot be empty")
    if (content[0] == 0x00 and (content[1] & 0x80) == 0) or (content[0] & 0x80) != 0:
        raise ProtocolError(f"{field} content is not minimally encoded")
    max_bytes = (
        ((max_value.bit_length() + 7) // 8 + 1) if max_value is not None else _MAX_UINT64_BYTES
    )
    if n > max_bytes:
        raise ProtocolError(f"{field} content exceeds maximum length ({n} > {max_bytes} bytes)")
    value = int.from_bytes(content, "big", signed=False)
    if max_value is not None and value > max_value:
        raise ProtocolError(f"{field} value {value} exceeds maximum {max_value}")
    return value


def _append_base128(buf: bytearray, value: int) -> None:
    """Append a multi-byte (>= 0x80) base-128 OID subidentifier directly to *buf*."""
    if value < 0x4000:
        buf.append(0x80 | (value >> 7))
        buf.append(value & 0x7F)
    elif value < 0x200000:
        buf.append(0x80 | (value >> 14))
        buf.append(0x80 | ((value >> 7) & 0x7F))
        buf.append(value & 0x7F)
    elif value < 0x10000000:
        buf.append(0x80 | (value >> 21))
        buf.append(0x80 | ((value >> 14) & 0x7F))
        buf.append(0x80 | ((value >> 7) & 0x7F))
        buf.append(value & 0x7F)
    else:
        buf.append(0x80 | (value >> 28))
        buf.append(0x80 | ((value >> 21) & 0x7F))
        buf.append(0x80 | ((value >> 14) & 0x7F))
        buf.append(0x80 | ((value >> 7) & 0x7F))
        buf.append(value & 0x7F)


def _encode_oid(oid: tuple[int, ...]) -> bytes:
    content = bytearray()
    _append_oid_payload(content, oid)
    return bytes(content)


def _append_oid_payload(content: bytearray, oid: tuple[int, ...]) -> None:
    n = len(oid)
    if n < 2:
        raise ProtocolError("OBJECT IDENTIFIER requires at least two arcs")
    if n > _MAX_OID_ARCS:
        raise ProtocolError(f"OBJECT IDENTIFIER exceeds maximum of {_MAX_OID_ARCS} arcs")
    first = oid[0]
    second = oid[1]
    if first < 0 or first > 2:
        raise ProtocolError("First OID arc must be 0, 1, or 2")
    if second < 0:
        raise ProtocolError("OID arcs cannot be negative")
    if first < 2 and second >= 40:
        raise ProtocolError("Second OID arc must be < 40 when the first arc is 0 or 1")
    if second > _OID_ARC_MAX:
        raise ProtocolError(f"OID arc {second} exceeds maximum {_OID_ARC_MAX}")

    # The first subidentifier packs arcs 0 and 1: first_arc * 40 + second_arc.
    # For first arc 2 the combined value is 80 + second_arc and may span
    # multiple base-128 bytes (second arcs >= 40 are valid).
    combined = first * 40 + second
    append = content.append
    if combined < 0x80:
        append(combined)
    else:
        _append_base128(content, combined)

    for i in range(2, n):
        arc = oid[i]
        if 0 <= arc < 0x80:
            append(arc)
        elif arc < 0:
            raise ProtocolError("OID arcs cannot be negative")
        elif arc > _OID_ARC_MAX:
            raise ProtocolError(f"OID arc {arc} exceeds maximum {_OID_ARC_MAX}")
        else:
            _append_base128(content, arc)


def _decode_oid(content: bytes | memoryview) -> tuple[int, ...]:
    n = len(content)
    if n == 0:
        raise ProtocolError("OBJECT IDENTIFIER content cannot be empty")
    # Inline 7-bit fast path for the first subidentifier.
    b0 = content[0]
    if b0 < 0x80:
        first = b0
        offset = 1
    else:
        first, offset = _decode_base128(content, 0)
    if first < 40:
        first_arc, second_arc = 0, first
    elif first < 80:
        first_arc, second_arc = 1, first - 40
    else:
        first_arc, second_arc = 2, first - 80
    if second_arc > _OID_ARC_MAX:
        raise ProtocolError(f"OID subidentifier {second_arc} exceeds maximum {_OID_ARC_MAX}")

    # A seven-bit byte is a complete subidentifier. The general path retains
    # range/count checks (and their error order) for all other encodings.
    if type(content) is bytes and n < _MAX_OID_ARCS and content.isascii():
        return (first_arc, second_arc, *content[1:])

    arcs = [first_arc, second_arc]
    append = arcs.append
    while offset < n:
        if len(arcs) >= _MAX_OID_ARCS:
            raise ProtocolError(f"OBJECT IDENTIFIER exceeds maximum of {_MAX_OID_ARCS} arcs")
        b = content[offset]
        if b < 0x80:
            append(b)
            offset += 1
        else:
            arc, offset = _decode_base128(content, offset)
            if arc > _OID_ARC_MAX:
                raise ProtocolError(f"OID subidentifier {arc} exceeds maximum {_OID_ARC_MAX}")
            append(arc)
    return tuple(arcs)


def _encode_base128(value: int) -> bytes:
    if value < 0x80:
        return _SINGLE_BYTE[value]
    buf = bytearray()
    _append_base128(buf, value)
    return bytes(buf)


def _decode_base128(content: bytes | memoryview, offset: int) -> tuple[int, int]:
    n = len(content)
    if offset >= n:
        raise ProtocolError("Truncated base-128 value")
    if content[offset] == 0x80:
        raise ProtocolError("OID base-128 subidentifier is not minimally encoded (leading 0x80)")
    value = 0
    octets = 0
    while True:
        if offset >= n:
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
    if any(not (part.isascii() and part.isdigit()) for part in parts):
        raise ProtocolError(f"IPv4 address contains a non-numeric octet: {value!r}")
    if any(not 0 <= int(part) <= 255 for part in parts):
        raise ProtocolError(f"IPv4 octets must be between 0 and 255: {value!r}")
    try:
        return ipaddress.IPv4Address(value).packed
    except (ipaddress.AddressValueError, ValueError) as exc:
        raise ProtocolError(f"Invalid IPv4 address: {value!r}") from exc


def _decode_ip_address(content: bytes | memoryview) -> str:
    if len(content) != 4:
        raise ProtocolError("IpAddress values must contain exactly four octets")
    return f"{content[0]}.{content[1]}.{content[2]}.{content[3]}"


def _require_empty(content: bytes | memoryview, *, tag: int) -> None:
    if content:
        raise ProtocolError(f"Zero-length value expected for tag 0x{tag:02x}")
