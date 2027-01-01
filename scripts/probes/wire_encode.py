"""Offline public community-encoder probe; fixtures are built before measurements."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

from trishul_snmp.types import (
    NULL_VALUE,
    IntegerValue,
    ObjectIdentifierValue,
    OctetStringValue,
    SnmpValueType,
)
from trishul_snmp.wire.message import SnmpMessage, encode_message
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind, build_trap_pdu

Case = tuple[str, Callable[[], object], Callable[[object], bytes]]
# Independent reference: 1.3.6.1.4.1.8072.9999; both enterprise arcs are base-128.
_ROOT = (1, 3, 6, 1, 4, 1, 8072, 9999)
_ROOT_BYTES = bytes.fromhex("2b06010401bf08ce0f")
_COMMUNITY = "café"


def _tlv(tag: int, payload: bytes) -> bytes:
    size = len(payload)
    long = size.to_bytes(max(1, (size.bit_length() + 7) // 8), "big")
    length = bytes((size,)) if size < 128 else bytes((128 + len(long),)) + long
    return bytes((tag,)) + length + payload


def _bind(fixture: str, msg: SnmpMessage, fields: bytes, rows: list[bytes]) -> Case:
    body = bytes((2, 1, msg.version)) + _tlv(4, b"caf\xc3\xa9")
    expected = _tlv(0x30, body + _tlv(int(msg.pdu.pdu_type), fields + _tlv(0x30, b"".join(rows))))

    def verify(actual: object) -> bytes:
        if type(actual) is not bytes or actual != expected:
            raise ValueError(f"{fixture}: encoded wire bytes/type differ from reference")
        return actual

    return "community-wire-v2-" + fixture, partial(encode_message, msg), verify


def prepare() -> dict[str, Case]:
    """Return fixed-input actions plus independent complete wire-byte oracles."""
    cases = {}
    specs = (
        ("v1-get-1", 0, PduType.GET, 1),
        ("v2c-get-1", 1, PduType.GET, 1),
        ("v2c-response-empty", 1, PduType.RESPONSE, 0),
        ("v2c-response-1", 1, PduType.RESPONSE, 1),
        ("v2c-oid-value-25", 1, PduType.RESPONSE, 25),
        ("v2c-response-20", 1, PduType.RESPONSE, 20),
        ("v2c-response-25", 1, PduType.RESPONSE, 25),
        ("v2c-octet-8192", 1, PduType.RESPONSE, 1),
        ("v1-trap-1", 0, PduType.TRAP, 1),
        ("v2c-trap-1", 1, PduType.SNMPV2_TRAP, 1),
    )
    for name, version, kind, count in specs:
        rows = []
        ref = []
        for n in range(1, count + 1):
            value: SnmpValueType
            if kind == PduType.GET:
                value, raw = NULL_VALUE, b"\x05\x00"
            elif name == "v2c-octet-8192":
                payload = bytes(range(256)) * 32
                value, raw = OctetStringValue(payload), _tlv(4, payload)
            elif name == "v2c-oid-value-25":
                value, raw = ObjectIdentifierValue((*_ROOT, n)), _tlv(6, _ROOT_BYTES + bytes((n,)))
            else:
                value, raw = IntegerValue(n), bytes((2, 1, n))
            rows.append(RawVarBind((*_ROOT, n), value))
            ref.append(_tlv(0x30, _tlv(6, _ROOT_BYTES + bytes((n,))) + raw))
        if kind == PduType.TRAP:
            pdu = build_trap_pdu(
                enterprise=_ROOT,
                agent_addr="127.0.0.1",
                generic_trap=6,
                specific_trap=129,
                timestamp=32768,
                varbinds=rows,
            )
            fields = _tlv(6, _ROOT_BYTES) + bytes.fromhex("40047f000001020106020200814303008000")
        else:
            pdu = Pdu(kind, -129, 0, 0, tuple(rows))
            fields = bytes.fromhex("0202ff7f020100020100")
        cases[name] = _bind(name, SnmpMessage(version, _COMMUNITY, pdu), fields, ref)
    return cases
