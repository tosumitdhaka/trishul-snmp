"""CLI value, varbind, OID, and hex-payload parsing helpers."""

from __future__ import annotations

import ipaddress
from collections.abc import Callable

from trishul_snmp.mib.bundle import MibBundle
from trishul_snmp.mib.registry import parse_oid
from trishul_snmp.types import (
    Counter32Value,
    Counter64Value,
    Gauge32Value,
    IntegerValue,
    IpAddressValue,
    NullValue,
    ObjectIdentifierValue,
    OctetStringValue,
    OpaqueValue,
    SnmpValueType,
    TimeTicksValue,
)

_INT32_MIN = -(2**31)
_INT32_MAX = 2**31 - 1
_UINT32_MAX = 2**32 - 1
_UINT64_MAX = 2**64 - 1


def parse_notification_varbinds(
    values: list[str] | None,
    *,
    bundle: MibBundle | None,
) -> tuple[tuple[str, SnmpValueType], ...]:
    """Parse repeated CLI notification varbind specifications."""
    if not values:
        return ()
    return tuple(parse_notification_varbind(value, bundle=bundle) for value in values)


def parse_notification_varbind(
    value: str,
    *,
    bundle: MibBundle | None,
) -> tuple[str, SnmpValueType]:
    """Parse a single ``OID=TYPE:VALUE`` CLI varbind specification."""
    oid_text, sep, value_spec = value.partition("=")
    oid_target = oid_text.strip()
    if not sep or not oid_target:
        raise ValueError(f"Varbind must use OID=TYPE:VALUE form: {value}")
    return oid_target, parse_snmp_value(value_spec.lstrip(), bundle=bundle)


def _parse_ipv4_value(raw_value: str, _bundle: MibBundle | None) -> SnmpValueType:
    ip_text = raw_value.strip()
    try:
        addr = ipaddress.IPv4Address(ip_text)
    except ipaddress.AddressValueError as exc:
        raise ValueError(f"Invalid IPv4 address: {ip_text}") from exc
    return IpAddressValue(str(addr))


_VALUE_PARSERS: dict[str, Callable[[str, MibBundle | None], SnmpValueType]] = {
    "int": lambda raw, _b: IntegerValue(
        _parse_bounded_int(raw, field="integer", low=_INT32_MIN, high=_INT32_MAX)
    ),
    "integer": lambda raw, _b: IntegerValue(
        _parse_bounded_int(raw, field="integer", low=_INT32_MIN, high=_INT32_MAX)
    ),
    "str": lambda raw, _b: OctetStringValue(raw.encode("utf-8")),
    "string": lambda raw, _b: OctetStringValue(raw.encode("utf-8")),
    "hex": lambda raw, _b: OctetStringValue(parse_hex_bytes(raw)),
    "oid": lambda raw, b: ObjectIdentifierValue(resolve_oid_target(raw.strip(), bundle=b)),
    "ip": _parse_ipv4_value,
    "ip-address": _parse_ipv4_value,
    "counter32": lambda raw, _b: Counter32Value(
        _parse_bounded_int(raw, field="counter32", low=0, high=_UINT32_MAX)
    ),
    "gauge32": lambda raw, _b: Gauge32Value(
        _parse_bounded_int(raw, field="gauge32", low=0, high=_UINT32_MAX)
    ),
    "timeticks": lambda raw, _b: TimeTicksValue(
        _parse_bounded_int(raw, field="timeticks", low=0, high=_UINT32_MAX)
    ),
    "opaque": lambda raw, _b: OpaqueValue(parse_hex_bytes(raw)),
    "counter64": lambda raw, _b: Counter64Value(
        _parse_bounded_int(raw, field="counter64", low=0, high=_UINT64_MAX)
    ),
}


def parse_snmp_value(value: str, *, bundle: MibBundle | None) -> SnmpValueType:
    """Parse a typed CLI value specification."""
    type_name, sep, raw_value = value.partition(":")
    normalized_type = type_name.strip().lower()
    if not normalized_type:
        raise ValueError(f"Value type cannot be empty: {value}")

    if normalized_type == "null":
        if sep and raw_value.strip():
            raise ValueError("null values must not include a payload")
        return NullValue()

    if not sep:
        raise ValueError(f"Value must use TYPE:VALUE form: {value}")

    parser = _VALUE_PARSERS.get(normalized_type)
    if parser is None:
        raise ValueError(f"Unsupported value type: {type_name.strip()}")
    return parser(raw_value, bundle)


def resolve_oid_target(target: str, *, bundle: MibBundle | None) -> tuple[int, ...]:
    """Resolve a numeric or symbolic OID target for CLI inputs."""
    if "::" in target:
        if bundle is None:
            raise ValueError(f"Symbolic OID requires --bundle: {target}")
        return bundle.resolve(target)
    return parse_oid(target)


def parse_hex_bytes(value: str) -> bytes:
    """Parse raw hex bytes while tolerating common separators."""
    normalized = (
        value.strip()
        .removeprefix("0x")
        .replace(" ", "")
        .replace("\n", "")
        .replace("\t", "")
        .replace(":", "")
        .replace("-", "")
    )
    if len(normalized) % 2 != 0:
        raise ValueError(f"Hex payload must contain an even number of digits: {value}")
    try:
        return bytes.fromhex(normalized)
    except ValueError as exc:
        raise ValueError(f"Invalid hex payload: {value}") from exc


def _parse_int(value: str, *, field: str) -> int:
    try:
        return int(value.strip(), 10)
    except ValueError as exc:
        raise ValueError(f"Invalid {field} value: {value}") from exc


def _parse_bounded_int(value: str, *, field: str, low: int, high: int) -> int:
    parsed = _parse_int(value, field=field)
    if parsed < low or parsed > high:
        raise ValueError(f"{field} value out of range [{low}, {high}]: {value}")
    return parsed
