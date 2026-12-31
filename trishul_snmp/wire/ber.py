"""Minimal BER helpers for SNMP."""

from __future__ import annotations

from trishul_snmp.errors import ProtocolError

_MAX_LENGTH_OCTETS = 8
_SINGLE_BYTE: tuple[bytes, ...] = tuple(bytes((i,)) for i in range(256))


def encode_length(length: int) -> bytes:
    """Encode a BER length field."""
    if 0 <= length < 0x80:
        return _SINGLE_BYTE[length]
    if length < 0:
        raise ProtocolError("BER length cannot be negative")
    if length < 0x100:
        return bytes((0x81, length))
    if length < 0x10000:
        return bytes((0x82, length >> 8, length & 0xFF))
    content = length.to_bytes((length.bit_length() + 7) // 8, "big")
    return _SINGLE_BYTE[0x80 | len(content)] + content


def decode_length(data: bytes | bytearray | memoryview, offset: int) -> tuple[int, int]:
    """Decode a BER length field."""
    if offset >= len(data):
        raise ProtocolError("BER length is truncated")
    first = data[offset]
    offset += 1
    if first < 0x80:
        return first, offset
    if first == 0xFF:
        raise ProtocolError("Reserved BER length byte 0xFF is not allowed")

    count = first & 0x7F
    if count == 0:
        raise ProtocolError("Indefinite BER lengths are not supported")
    if count > _MAX_LENGTH_OCTETS:
        raise ProtocolError(
            f"BER length uses too many octets ({count} exceeds maximum {_MAX_LENGTH_OCTETS})"
        )
    end = offset + count
    if end > len(data):
        raise ProtocolError("BER length payload is truncated")
    return int.from_bytes(data[offset:end], "big"), end


def encode_tlv(tag: int, content: bytes | bytearray) -> bytes:
    """Encode a BER TLV value."""
    length = len(content)
    if length < 0x80:
        return bytes((tag, length)) + content
    if length < 0x100:
        return bytes((tag, 0x81, length)) + content
    if length < 0x10000:
        return bytes((tag, 0x82, length >> 8, length & 0xFF)) + content
    return _SINGLE_BYTE[tag] + encode_length(length) + content


def append_tlv_header(buf: bytearray, tag: int, length: int) -> None:
    """Append a BER tag and length directly into *buf*."""
    if length < 0x80:
        buf.append(tag)
        buf.append(length)
    elif length < 0x100:
        buf.append(tag)
        buf.append(0x81)
        buf.append(length)
    elif length < 0x10000:
        buf.append(tag)
        buf.append(0x82)
        buf.append(length >> 8)
        buf.append(length & 0xFF)
    else:
        buf.append(tag)
        buf.extend(encode_length(length))


def append_tlv(buf: bytearray, tag: int, content: bytes | bytearray) -> None:
    """Append a BER TLV directly into *buf*."""
    append_tlv_header(buf, tag, len(content))
    buf.extend(content)


def decode_tlv_view(
    data: bytes | bytearray | memoryview, offset: int = 0
) -> tuple[int, memoryview, int]:
    """Decode a BER TLV value returning a zero-copy ``memoryview`` content slice."""
    mv = data if isinstance(data, memoryview) else memoryview(data)
    n = len(mv)
    if offset >= n:
        raise ProtocolError("BER tag is truncated")
    tag = mv[offset]
    len_offset = offset + 1
    if len_offset >= n:
        raise ProtocolError("BER length is truncated")
    first = mv[len_offset]
    if first < 0x80:
        content_offset = len_offset + 1
        end = content_offset + first
    else:
        length, content_offset = decode_length(mv, len_offset)
        end = content_offset + length
    if end > n:
        raise ProtocolError("BER content is truncated")
    return tag, mv[content_offset:end], end


def _decode_tlv_bounds(data: bytes, offset: int, limit: int) -> tuple[int, int, int]:
    """Return tag, content start and end within a containing immutable TLV."""
    if offset >= limit:
        raise ProtocolError("BER tag is truncated")
    tag = data[offset]
    length_at = offset + 1
    if length_at >= limit:
        raise ProtocolError("BER length is truncated")
    first = data[length_at]
    if first < 0x80:
        start = length_at + 1
        end = start + first
    else:
        # Usually the length bytes are wholly within the parent. If not, let
        # the same length decoder decide the exact error at the original bound.
        length_data: bytes | memoryview = data
        if length_at + 1 + (first & 0x7F) > limit:
            length_data = memoryview(data)[:limit]
        length, start = decode_length(length_data, length_at)
        end = start + length
    if end > limit:
        raise ProtocolError("BER content is truncated")
    return tag, start, end


def decode_tlv(data: bytes, offset: int = 0) -> tuple[int, bytes, int]:
    """Decode a BER TLV value."""
    n = len(data)
    if offset >= n:
        raise ProtocolError("BER tag is truncated")
    tag = data[offset]
    len_offset = offset + 1
    if len_offset >= n:
        raise ProtocolError("BER length is truncated")
    first = data[len_offset]
    if first < 0x80:
        content_offset = len_offset + 1
        end = content_offset + first
    else:
        length, content_offset = decode_length(data, len_offset)
        end = content_offset + length
    if end > n:
        raise ProtocolError("BER content is truncated")
    return tag, data[content_offset:end], end


def expect_end(data: bytes | bytearray | memoryview, offset: int) -> None:
    """Require *offset* to point at the end of *data*."""
    if offset != len(data):
        raise ProtocolError("Unexpected trailing BER content")
