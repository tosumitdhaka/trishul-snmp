"""Matched responder bytes workloads and independent normal wire encoder controls.

The integer 484-byte cap gives different row counts on the published releases;
it is deliberately not timed here. The 20-byte fixed-string fixture gives a
byte-identical 12-row, 476-byte prefix on all four builds.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from trishul_snmp import V2cResponder
from trishul_snmp.responder.sources import InMemoryObjectSource
from trishul_snmp.types import NULL_VALUE, IntegerValue, OctetStringValue, SnmpValueType
from trishul_snmp.wire.message import SnmpMessage, decode_message, encode_message
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind

_ROOT = (1, 3, 6, 1, 4, 1, 99999, 1)
Case = tuple[str, Callable[[], bytes | None], Callable[[bytes | None], bytes]]


def _request(kind: PduType, starts: Iterable[int], non: int, reps: int) -> SnmpMessage:
    return SnmpMessage(
        1,
        "public",
        Pdu(
            kind,
            1,
            non,
            reps,
            tuple(RawVarBind((*_ROOT, i), NULL_VALUE) for i in starts),
        ),
    )


def _octets(i: int) -> OctetStringValue:
    return OctetStringValue(f"row-{i:04d}".encode().ljust(20, b"x"))


def _builder(
    name: str,
    kind: PduType,
    starts: Iterable[int],
    non: int,
    reps: int,
    capacity: int,
    cap: int,
    value: Callable[[int], SnmpValueType],
    indices: Iterable[int],
    exact: int | None = None,
) -> Case:
    source = InMemoryObjectSource(objects=[((*_ROOT, i), value(i)) for i in range(1, 1501)])
    server = V2cResponder(source=source, max_bulk_varbinds=capacity, max_response_bytes=cap)
    req = _request(kind, starts, non, reps)
    rows = tuple(RawVarBind((*_ROOT, i), value(i)) for i in indices)
    expected = SnmpMessage(1, "public", Pdu(PduType.RESPONSE, 1, 0, 0, rows))
    wire = encode_message(expected)
    if exact is not None and len(wire) != exact:
        raise ValueError(f"{name}: unexpected fixture size")

    def action() -> bytes | None:
        return server._build_response_bytes(req)

    def check(raw: bytes | None) -> bytes:
        if raw is None or raw != wire or decode_message(raw) != expected:
            raise ValueError(f"{name}: wrong ordered or encoded reply")
        return raw

    return name, action, check


def _tlv(tag: int, payload: bytes) -> bytes:
    size = len(payload)
    long = size.to_bytes(max(1, (size.bit_length() + 7) // 8), "big")
    length = bytes((size,)) if size < 128 else bytes((128 + len(long),)) + long
    return bytes((tag,)) + length + payload


def _wire_case(name: str, kind: PduType, count: int) -> Case:
    # Independent ordinary encoder reference; these fixtures also guard
    # potential changes to the generic row writer.
    items = []
    reference = []
    for n in range(1, count + 1):
        value: SnmpValueType = NULL_VALUE if kind is PduType.GET else IntegerValue(n)
        items.append(RawVarBind((1, 3, 6, 1, 4, 1, 8072, 9999, n), value))
        raw = b"\x05\x00" if kind is PduType.GET else bytes((2, 1, n))
        reference.append(
            _tlv(0x30, _tlv(6, bytes.fromhex("2b06010401bf08ce0f") + bytes((n,))) + raw)
        )
    message = SnmpMessage(1, "café", Pdu(kind, -129, 0, 0, tuple(items)))
    expected = _tlv(
        0x30,
        b"\x02\x01\x01"
        + _tlv(4, b"caf\xc3\xa9")
        + _tlv(int(kind), bytes.fromhex("0202ff7f020100020100") + _tlv(0x30, b"".join(reference))),
    )

    def action() -> bytes:
        return encode_message(message)

    def check(raw: bytes | None) -> bytes:
        if raw is None or raw != expected or decode_message(raw) != message:
            raise ValueError(f"{name}: ordinary packet changed")
        return raw

    return name, action, check


def prepare() -> dict[str, Case]:
    """Return fixed work and complete packet/decoded output verifiers."""
    get = PduType.GET
    bulk = PduType.GET_BULK
    return {
        "get1": _builder("get1", get, [750], 0, 0, 256, 4096, IntegerValue, [750], 45),
        "fit25": _builder(
            "fit25", bulk, [750], 0, 25, 256, 4096, IntegerValue, range(751, 776), 507
        ),
        "cap12": _builder("cap12", bulk, [750], 0, 25, 256, 484, _octets, range(751, 763), 476),
        "wide8": _builder(
            "wide8", bulk, range(750, 814), 0, 25, 8, 4096, IntegerValue, range(751, 759)
        ),
        "nonrep8": _builder(
            "nonrep8", bulk, range(750, 814), 8, 25, 8, 4096, IntegerValue, range(751, 759)
        ),
        "zero": _builder("zero", bulk, range(750, 814), 0, 0, 256, 4096, IntegerValue, []),
        "mixed": _builder(
            "mixed",
            bulk,
            [750, 800, 850],
            1,
            3,
            256,
            4096,
            IntegerValue,
            [751, 801, 851, 802, 852, 803, 853],
        ),
        "cap4wide": _builder(
            "cap4wide",
            bulk,
            [750],
            0,
            32,
            256,
            484,
            lambda i: OctetStringValue(bytes([i % 256]) * 96),
            range(751, 755),
            484,
        ),
        "wire-get1": _wire_case("wire-get1", PduType.GET, 1),
        "wire-response25": _wire_case("wire-response25", PduType.RESPONSE, 25),
        "wire-trap1": _wire_case("wire-trap1", PduType.SNMPV2_TRAP, 1),
    }
