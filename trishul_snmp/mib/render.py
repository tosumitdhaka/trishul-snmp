"""Basic post-response enrichment helpers."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from trishul_snmp.errors import InvalidOidError, UnknownOidError
from trishul_snmp.mib.bundle import MibBundle
from trishul_snmp.mib.models import MibNode
from trishul_snmp.types import (
    Counter32Value,
    Counter64Value,
    Gauge32Value,
    IntegerValue,
    ObjectIdentifierValue,
    OctetStringValue,
    OidMatch,
    TimeTicksValue,
    VarBind,
)

_INTEGER_SNMP_VALUES = (
    IntegerValue,
    Counter32Value,
    Gauge32Value,
    TimeTicksValue,
    Counter64Value,
)

_OCTET_HINT_FORMATS = frozenset({"d", "x", "o", "a", "t"})


@dataclass(frozen=True, slots=True)
class _OctetHintSpec:
    repeat: bool
    length: int
    fmt: str
    sep: str | None = None
    term: str | None = None


def enrich_varbinds(bundle: MibBundle | None, varbinds: tuple[VarBind, ...]) -> tuple[VarBind, ...]:
    """Attach symbolic names and value metadata when a bundle is available."""
    if bundle is None:
        return tuple(
            VarBind(
                oid=varbind.oid,
                value=varbind.value,
                display_name=None,
                display_value=varbind.value.to_display_string(),
            )
            for varbind in varbinds
        )

    enriched: list[VarBind] = []
    for varbind in varbinds:
        try:
            match = bundle.display_match(bundle.lookup(varbind.oid))
        except (UnknownOidError, InvalidOidError):
            match = None
        metadata = bundle.lookup_metadata(varbind.oid) if match is not None else None
        enum_label = (
            _resolve_enum_label(bundle, match, value=varbind.value.value)
            if isinstance(varbind.value, IntegerValue) and match is not None
            else None
        )
        enriched.append(
            VarBind(
                oid=varbind.oid,
                value=varbind.value,
                match=match,
                display_name=_render_name(bundle, match=match),
                display_value=_render_value(
                    bundle,
                    varbind,
                    match=match,
                    enum_label=enum_label,
                ),
                enum_label=enum_label,
                units=metadata.units if metadata is not None else None,
            )
        )
    return tuple(enriched)


def _render_name(bundle: MibBundle, *, match: OidMatch | None) -> str | None:
    if match is None:
        return None
    return bundle.display_symbolic_from_match(match)


def _render_value(
    bundle: MibBundle,
    varbind: VarBind,
    *,
    match: OidMatch | None,
    enum_label: str | None,
) -> str:
    if isinstance(varbind.value, ObjectIdentifierValue):
        try:
            return bundle.translate(varbind.value.value)
        except (UnknownOidError, InvalidOidError):
            return varbind.value.to_display_string()

    if isinstance(varbind.value, IntegerValue) and enum_label is not None:
        return f"{enum_label}({varbind.value.value})"

    if isinstance(varbind.value, OctetStringValue) and match is not None:
        bits = _resolve_bits_labels(bundle, match, value=varbind.value.value)
        if bits is not None:
            return " ".join(f"{label}({bit})" for label, bit in bits)

    if match is not None:
        hinted = _render_with_display_hint(bundle, match, varbind)
        if hinted is not None:
            return hinted

    return varbind.value.to_display_string()


def _render_with_display_hint(
    bundle: MibBundle,
    match: OidMatch,
    varbind: VarBind,
) -> str | None:
    """Format *varbind* using its textual convention's RFC 2579 DISPLAY-HINT, if any."""
    node = _resolve_node(bundle, match)
    if node is None or node.syntax is None:
        return None
    type_record = bundle.resolve_type(match.module, node.syntax)
    if type_record is None or not type_record.display_hint:
        return None
    hint = type_record.display_hint

    if isinstance(varbind.value, _INTEGER_SNMP_VALUES):
        return format_integer_display_hint(hint, varbind.value.value)
    if isinstance(varbind.value, OctetStringValue):
        return format_octet_display_hint(hint, varbind.value.value)
    return None


def format_integer_display_hint(hint: str, value: int) -> str | None:
    """Apply an RFC 2579 §3.1 integer DISPLAY-HINT (d, d-N, x, o, b)."""
    normalized = hint.strip()
    if normalized == "d":
        return str(value)
    if normalized == "x":
        return format(value, "x")
    if normalized == "o":
        return format(value, "o")
    if normalized == "b":
        return format(value, "b")
    if normalized.startswith("d-"):
        scale_text = normalized[2:]
        if scale_text and scale_text.isascii() and scale_text.isdigit():
            scale = int(scale_text)
            if scale == 0:
                return str(value)
            sign = "-" if value < 0 else ""
            digits = str(abs(value)).zfill(scale + 1)
            return f"{sign}{digits[:-scale]}.{digits[-scale:]}"
    return None


def _parse_octet_display_hint(hint: str) -> list[_OctetHintSpec] | None:
    """Parse an RFC 2579 §3.1 octet-string DISPLAY-HINT into spec segments."""
    if not hint:
        return None
    specs: list[_OctetHintSpec] = []
    idx = 0
    total = len(hint)

    while idx < total:
        repeat = False
        if hint[idx] == "*":
            repeat = True
            idx += 1
            if idx >= total:
                return None

        length_start = idx
        while idx < total and hint[idx].isascii() and hint[idx].isdigit():
            idx += 1
        if idx == length_start or idx >= total:
            return None
        length = int(hint[length_start:idx])
        if length <= 0:
            return None

        fmt = hint[idx]
        if fmt not in _OCTET_HINT_FORMATS:
            return None
        idx += 1

        sep: str | None = None
        term: str | None = None
        if idx < total and hint[idx] != "*" and not (hint[idx].isascii() and hint[idx].isdigit()):
            sep = hint[idx]
            idx += 1
            if (
                repeat
                and idx < total
                and hint[idx] != "*"
                and not (hint[idx].isascii() and hint[idx].isdigit())
            ):
                term = hint[idx]
                idx += 1

        specs.append(_OctetHintSpec(repeat=repeat, length=length, fmt=fmt, sep=sep, term=term))

    return specs or None


def _format_octet_chunk(chunk: bytes, fmt: str) -> str | None:
    if fmt == "d":
        return str(int.from_bytes(chunk, "big"))
    if fmt == "x":
        return chunk.hex()
    if fmt == "o":
        return format(int.from_bytes(chunk, "big"), "o")
    if fmt == "a":
        try:
            text = chunk.decode("ascii")
        except UnicodeDecodeError:
            return None
        if not all(ch.isprintable() or ch in "\r\n\t" for ch in text):
            return None
        return text
    if fmt == "t":
        try:
            text = chunk.decode("utf-8")
        except UnicodeDecodeError:
            return None
        if not all(ch.isprintable() or ch in "\r\n\t" for ch in text):
            return None
        return text
    return None


def format_octet_display_hint(hint: str, data: bytes) -> str | None:
    """Apply an RFC 2579 §3.1 octet-string DISPLAY-HINT to *data*."""
    specs = _parse_octet_display_hint(hint)
    if specs is None:
        return None
    if not data:
        return ""

    out: list[str] = []
    pos = 0
    total = len(data)
    spec_idx = 0
    last_spec_idx = len(specs) - 1
    pending_sep: str | None = None

    while pos < total:
        spec = specs[spec_idx]
        if spec_idx < last_spec_idx:
            spec_idx += 1

        if spec.repeat:
            repeat_count = data[pos]
            pos += 1
            emitted_any = False
            for rep in range(repeat_count):
                if pos >= total:
                    break
                chunk = data[pos : pos + spec.length]
                pos += len(chunk)
                formatted = _format_octet_chunk(chunk, spec.fmt)
                if formatted is None:
                    return None
                if pending_sep is not None:
                    out.append(pending_sep)
                    pending_sep = None
                out.append(formatted)
                emitted_any = True
                if rep < repeat_count - 1:
                    pending_sep = spec.sep
            if emitted_any:
                pending_sep = spec.term if spec.term is not None else spec.sep
        else:
            chunk = data[pos : pos + spec.length]
            pos += len(chunk)
            formatted = _format_octet_chunk(chunk, spec.fmt)
            if formatted is None:
                return None
            if pending_sep is not None:
                out.append(pending_sep)
                pending_sep = None
            out.append(formatted)
            pending_sep = spec.sep

    return "".join(out)


def _resolve_enum_label(bundle: MibBundle, match: OidMatch, *, value: int) -> str | None:
    node = _resolve_node(bundle, match)
    if node is None:
        return None

    if node.enums is not None:
        label = _enum_label_from_map(node.enums, value=value)
        if label is not None:
            return label

    label = _enum_label_from_constraints(node.constraints, value=value)
    if label is not None:
        return label

    if node.syntax is None:
        return None
    type_record = bundle.resolve_type(match.module, node.syntax)
    if type_record is None:
        return None
    return _enum_label_from_constraints(type_record.constraints, value=value)


def _enum_label_from_map(
    enum_map: Mapping[str, int] | None,
    *,
    value: int,
) -> str | None:
    """Resolve the label for *value* from a label→number map (the enums field)."""
    if enum_map is None:
        return None
    for label, number in enum_map.items():
        if number == value:
            return label
    return None


def _resolve_bits_labels(
    bundle: MibBundle,
    match: OidMatch,
    *,
    value: bytes,
) -> list[tuple[str, int]] | None:
    """Return (label, bit) pairs for set bits when *match* owns a BITS object.

    BITS octet strings encode bit 0 as the most significant bit of the first
    byte. Returns None when the object is not a BITS object, so non-BITS
    octet strings keep their existing raw rendering. Returns ``[]`` when the
    object is a BITS object with zero bits set, and uses ``("bit", N)`` for
    any set bit lacking a named label.
    """
    node = _resolve_node(bundle, match)
    if node is None:
        return None
    enum_map = _bits_enum_map(bundle, match, node)
    if enum_map is None and not _is_bits_node(bundle, match, node):
        return None

    labels: list[tuple[str, int]] = []
    for byte_index, byte in enumerate(value):
        for bit in range(8):
            if byte & (1 << (7 - bit)):
                bit_number = byte_index * 8 + bit
                label = _enum_label_from_map(enum_map, value=bit_number)
                labels.append((label if label is not None else "bit", bit_number))
    return labels


def _bits_enum_map(
    bundle: MibBundle,
    match: OidMatch,
    node: MibNode,
) -> Mapping[str, int] | None:
    """Resolve the label→bit map for a BITS object, from the enums field or constraints."""
    if node.enums is not None and _is_bits_node(bundle, match, node):
        return node.enums
    if _constraint_kind(node.constraints) == "bits":
        return _constraint_enum_map(node.constraints)
    if node.syntax is None:
        return None
    type_record = bundle.resolve_type(match.module, node.syntax)
    if type_record is not None and _constraint_kind(type_record.constraints) == "bits":
        return _constraint_enum_map(type_record.constraints)
    return None


def _is_bits_node(bundle: MibBundle, match: OidMatch, node: MibNode) -> bool:
    if node.syntax == "BITS" or _constraint_kind(node.constraints) == "bits":
        return True
    if node.syntax is None:
        return False
    type_record = bundle.resolve_type(match.module, node.syntax)
    return type_record is not None and (
        type_record.base_type == "BITS" or _constraint_kind(type_record.constraints) == "bits"
    )


def _constraint_kind(constraints: Mapping[str, object] | None) -> str | None:
    if constraints is None:
        return None
    kind = constraints.get("kind")
    return kind if isinstance(kind, str) else None


def _constraint_enum_map(constraints: Mapping[str, object] | None) -> Mapping[str, int] | None:
    """Build a label→number map from enum/bits constraint data (older bundles)."""
    if _constraint_kind(constraints) not in ("enum", "bits"):
        return None
    data = constraints.get("data") if constraints is not None else None
    if not isinstance(data, list):
        return None

    result: dict[str, int] = {}
    for item in data:
        if (
            isinstance(item, list)
            and len(item) == 2
            and isinstance(item[0], str)
            and isinstance(item[1], int)
            and not isinstance(item[1], bool)
        ):
            result[item[0]] = item[1]
    return result or None


def _resolve_node(bundle: MibBundle, match: OidMatch) -> MibNode | None:
    module_record = bundle.modules.get(match.module)
    if module_record is None:
        return None
    return module_record.objects.get(match.symbol) or module_record.notifications.get(match.symbol)


def _enum_label_from_constraints(
    constraints: Mapping[str, object] | None,
    *,
    value: int,
) -> str | None:
    if constraints is None:
        return None

    kind = constraints.get("kind")
    data = constraints.get("data")
    if kind != "enum" or not isinstance(data, list):
        return None

    for item in data:
        if (
            isinstance(item, list)
            and len(item) == 2
            and isinstance(item[0], str)
            and isinstance(item[1], int)
            and not isinstance(item[1], bool)
            and item[1] == value
        ):
            return item[0]
    return None
