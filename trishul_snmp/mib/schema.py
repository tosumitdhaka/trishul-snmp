"""JSON schema normalization and OID parsing helpers for compiled MIB artifacts."""

from __future__ import annotations

import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from trishul_snmp.errors import (
    BundleValidationError,
    InvalidOidError,
    UnknownSymbolError,
)
from trishul_snmp.mib.models import MibMemberRef, MibModuleRecord, MibNode, MibTypeRecord
from trishul_snmp.types import OID

_SUPPORTED_PRODUCER = "trishul-smi"
_SUPPORTED_SCHEMA_VERSION = "1.1"


def _intern_opt(value: str | None) -> str | None:
    return sys.intern(value) if value is not None else None


def _schema_version_key(value: str) -> tuple[int, ...]:
    """Parse a dotted numeric schema version into a comparable tuple."""
    parts = value.split(".")
    if not parts or any(not (part.isascii() and part.isdigit()) for part in parts):
        raise ValueError(f"invalid schema version: {value!r}")
    return tuple(int(part) for part in parts)


def _schema_version_lte(left: tuple[int, ...], right: tuple[int, ...]) -> bool:
    """Compare dotted version tuples after zero-padding to equal length."""
    width = max(len(left), len(right))
    padded_left = left + (0,) * (width - len(left))
    padded_right = right + (0,) * (width - len(right))
    return padded_left <= padded_right


def validate_schema_version(
    schema_version: object,
    *,
    path: Path,
    producer_version: str | None = None,
) -> str | None:
    """Validate a bundle artifact's schema_version against the supported maximum.

    trishul-smi bumps schema_version only on breaking IR changes, so bundles
    at or below ``_SUPPORTED_SCHEMA_VERSION`` are accepted and anything newer
    is rejected as coming from a newer, incompatible producer. Returns the
    normalized version string, or None when the artifact has no schema_version.
    """
    if schema_version is None:
        return None
    if not isinstance(schema_version, str) or not schema_version.strip():
        raise BundleValidationError(
            "schema_version must be a dotted numeric string",
            path=path,
        )

    normalized = schema_version.strip()
    try:
        version_key = _schema_version_key(normalized)
    except ValueError as exc:
        raise BundleValidationError(
            f"schema_version {schema_version!r} is not a valid dotted numeric version",
            path=path,
        ) from exc

    if _schema_version_lte(version_key, _schema_version_key(_SUPPORTED_SCHEMA_VERSION)):
        return normalized

    producer_note = f" (producer_version {producer_version})" if producer_version else ""
    raise BundleValidationError(
        f"schema_version {schema_version!r} is newer than the supported maximum "
        f"{_SUPPORTED_SCHEMA_VERSION!r}; the bundle was produced by a newer "
        f"incompatible trishul-smi{producer_note}",
        path=path,
    )


def oid_to_string(oid: OID) -> str:
    """Format an OID tuple as a dotted numeric string."""
    return ".".join(str(arc) for arc in oid)


def parse_oid(value: str | Sequence[int]) -> OID:
    """Normalize dotted string or numeric sequence to an OID tuple."""
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise InvalidOidError("OID cannot be empty")
        text = text.removeprefix(".")
        if not text:
            raise InvalidOidError("OID cannot be empty")
        parts = text.split(".")
        if not all(part.isascii() and part.isdigit() for part in parts):
            raise InvalidOidError(f"OID contains a non-numeric arc: {value}")
        return tuple(int(part) for part in parts)

    oid = tuple(value)
    if not oid:
        raise InvalidOidError("OID cannot be empty")
    if any(not isinstance(arc, int) or isinstance(arc, bool) or arc < 0 for arc in oid):
        raise InvalidOidError(f"OID contains a non-integer or negative arc: {value}")
    return oid


def is_numeric_oid_text(value: str) -> bool:
    """Return True when *value* is a dotted numeric OID."""
    text = value.strip().removeprefix(".")
    return bool(text) and all(part.isascii() and part.isdigit() for part in text.split("."))


def parse_symbolic_target(target: str) -> tuple[str, str, OID]:
    """Split MODULE::symbol[.suffix] into module, symbol, and numeric suffix."""
    module, sep, remainder = target.partition("::")
    if not sep or not module or not remainder:
        raise UnknownSymbolError(f"Symbolic target must use MODULE::symbol form: {target}")

    if "." not in remainder:
        return module, remainder, ()

    symbol, suffix = remainder.split(".", 1)
    if not symbol:
        raise UnknownSymbolError(f"Symbolic target is missing an object name: {target}")
    if not suffix or not is_numeric_oid_text(suffix):
        raise UnknownSymbolError(
            f"Only numeric instance suffixes are supported in symbolic targets: {target}"
        )
    return module, symbol, parse_oid(suffix)


def validate_module_record(module: MibModuleRecord, *, path: Path) -> None:
    """Validate a normalized module record."""
    if module.generated_by != _SUPPORTED_PRODUCER:
        raise BundleValidationError(
            f"Unsupported JSON producer {module.generated_by!r}",
            path=path,
        )


def normalize_imports(raw_imports: object, *, path: Path) -> Mapping[str, tuple[str, ...]]:
    """Validate and normalize a module's ``imports`` mapping."""
    if not isinstance(raw_imports, dict):
        raise BundleValidationError("Module imports must be an object", path=path)

    normalized: dict[str, tuple[str, ...]] = {}
    for module, names in raw_imports.items():
        if not isinstance(module, str):
            raise BundleValidationError("Import module names must be strings", path=path)
        if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
            raise BundleValidationError(
                f"Imported symbols for {module!r} must be a list of strings",
                path=path,
            )
        normalized[module] = tuple(names)
    return normalized


def normalize_node_map(
    raw_nodes: object,
    *,
    module_name: str,
    path: Path,
    default_nodetype: str | None = None,
) -> Mapping[str, MibNode]:
    """Validate and normalize an ``objects`` or ``notifications`` node mapping."""
    if not isinstance(raw_nodes, dict):
        raise BundleValidationError("Node collections must be objects", path=path)

    interned_module = sys.intern(module_name)
    normalized: dict[str, MibNode] = {}
    for name, raw_node in raw_nodes.items():
        if not isinstance(name, str):
            raise BundleValidationError("Node names must be strings", path=path)
        if not isinstance(raw_node, dict):
            raise BundleValidationError(f"Node {name!r} must be an object", path=path)

        oid = _normalize_node_oid(
            raw_node.get("oid_path"),
            raw_node.get("oid"),
            name=name,
            path=path,
        )
        object_type = sys.intern(_require_string(raw_node, "object_type", name=name, path=path))
        class_name = sys.intern(_require_string(raw_node, "class", name=name, path=path))
        nodetype_raw = raw_node.get("nodetype")
        nodetype = _intern_opt(nodetype_raw if isinstance(nodetype_raw, str) else default_nodetype)
        index_raw = raw_node.get("index")
        if index_raw is not None:
            if not isinstance(index_raw, list) or not all(
                isinstance(item, str) for item in index_raw
            ):
                raise BundleValidationError(f"Node {name!r} has invalid index metadata", path=path)
            index: tuple[str, ...] | None = tuple(index_raw)
        else:
            index = None

        constraints = raw_node.get("constraints")
        if constraints is not None and not isinstance(constraints, dict):
            raise BundleValidationError(f"Node {name!r} constraints must be an object", path=path)

        enums = raw_node.get("enums")
        if enums is not None and not _is_enum_map(enums):
            raise BundleValidationError(
                f"Node {name!r} enums must be an object mapping labels to integers",
                path=path,
            )

        normalized[name] = MibNode(
            module=interned_module,
            name=name,
            oid=oid,
            class_name=class_name,
            object_type=object_type,
            nodetype=nodetype,
            syntax=_intern_opt(
                _optional_string(raw_node.get("syntax"), field="syntax", name=name, path=path)
            ),
            max_access=_intern_opt(
                _optional_string(
                    raw_node.get("max_access"), field="max_access", name=name, path=path
                )
            ),
            status=_intern_opt(
                _optional_string(raw_node.get("status"), field="status", name=name, path=path)
            ),
            index=index,
            augments=_optional_string(
                raw_node.get("augments"),
                field="augments",
                name=name,
                path=path,
            ),
            description=_optional_string(
                raw_node.get("description"),
                field="description",
                name=name,
                path=path,
            ),
            members=_normalize_member_refs(raw_node.get("members"), name=name, path=path),
            constraints=constraints,
            enums=dict(enums) if isinstance(enums, dict) else None,
            units=_optional_string(raw_node.get("units"), field="units", name=name, path=path),
        )
    return normalized


def normalize_type_map(
    raw_types: object,
    *,
    module_name: str,
    path: Path,
) -> Mapping[str, MibTypeRecord]:
    """Validate and normalize a module's ``types`` mapping."""
    if not isinstance(raw_types, dict):
        raise BundleValidationError("Type collections must be objects", path=path)

    interned_module = sys.intern(module_name)
    normalized: dict[str, MibTypeRecord] = {}
    for name, raw_type in raw_types.items():
        if not isinstance(name, str):
            raise BundleValidationError("Type names must be strings", path=path)
        if not isinstance(raw_type, dict):
            raise BundleValidationError(f"Type {name!r} must be an object", path=path)

        constraints = raw_type.get("constraints")
        if constraints is not None and not isinstance(constraints, dict):
            raise BundleValidationError(f"Type {name!r} constraints must be an object", path=path)

        normalized[name] = MibTypeRecord(
            module=interned_module,
            name=name,
            class_name=sys.intern(_require_string(raw_type, "class", name=name, path=path)),
            base_type=_intern_opt(
                _optional_string(raw_type.get("base_type"), field="base_type", name=name, path=path)
            ),
            display_hint=_optional_string(
                raw_type.get("display_hint"), field="display_hint", name=name, path=path
            ),
            status=_intern_opt(
                _optional_string(raw_type.get("status"), field="status", name=name, path=path)
            ),
            constraints=constraints,
        )
    return normalized


def _normalize_node_oid(
    oid_path: object,
    oid_value: object,
    *,
    name: str,
    path: Path,
) -> OID:
    if oid_path is not None:
        if (
            not isinstance(oid_path, list)
            or not oid_path
            or not all(
                isinstance(arc, int) and not isinstance(arc, bool) and arc >= 0 for arc in oid_path
            )
        ):
            raise BundleValidationError(f"Node {name!r} has an invalid oid_path", path=path)
        oid = tuple(oid_path)
        if oid_value is not None and isinstance(oid_value, str):
            try:
                parsed_oid_value = parse_oid(oid_value)
            except InvalidOidError as exc:
                raise BundleValidationError(
                    f"Node {name!r} has invalid oid {oid_value!r}: {exc}",
                    path=path,
                ) from exc
            if parsed_oid_value != oid:
                raise BundleValidationError(
                    f"Node {name!r} has inconsistent oid and oid_path values",
                    path=path,
                )
        return oid

    if isinstance(oid_value, str):
        try:
            return parse_oid(oid_value)
        except InvalidOidError as exc:
            raise BundleValidationError(
                f"Node {name!r} has invalid oid {oid_value!r}: {exc}",
                path=path,
            ) from exc

    raise BundleValidationError(f"Node {name!r} is missing both oid_path and oid", path=path)


def _is_enum_map(value: object) -> bool:
    """Return True when *value* is a label→integer mapping (the enums field shape)."""
    return isinstance(value, dict) and all(
        isinstance(label, str) and isinstance(number, int) and not isinstance(number, bool)
        for label, number in value.items()
    )


def _require_string(raw_data: Mapping[str, object], field: str, *, name: str, path: Path) -> str:
    value = raw_data.get(field)
    if not isinstance(value, str) or not value:
        raise BundleValidationError(
            f"Node {name!r} is missing required string field {field!r}",
            path=path,
        )
    return value


def _optional_string(value: object, *, field: str, name: str, path: Path) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise BundleValidationError(f"Node {name!r} field {field!r} must be a string", path=path)
    return value


def _normalize_member_refs(
    raw_members: object,
    *,
    name: str,
    path: Path,
) -> tuple[MibMemberRef, ...] | None:
    if raw_members is None:
        return None
    if not isinstance(raw_members, list):
        raise BundleValidationError(f"Node {name!r} field 'members' must be a list", path=path)

    normalized: list[MibMemberRef] = []
    for raw_member in raw_members:
        if not isinstance(raw_member, dict):
            raise BundleValidationError(
                f"Node {name!r} members must be objects containing 'module' and 'object'",
                path=path,
            )
        module = raw_member.get("module")
        object_name = raw_member.get("object")
        if (
            not isinstance(module, str)
            or not module
            or not isinstance(object_name, str)
            or not object_name
        ):
            raise BundleValidationError(
                f"Node {name!r} members must contain string 'module' and 'object' fields",
                path=path,
            )
        normalized.append(MibMemberRef(module=sys.intern(module), object=object_name))
    return tuple(normalized)


def normalize_module_metadata(raw_metadata: object, *, path: Path) -> Mapping[str, object]:
    """Validate and normalize a module's ``module_metadata`` mapping."""
    if raw_metadata is None:
        return {}
    if not isinstance(raw_metadata, dict):
        raise BundleValidationError("Module metadata must be an object", path=path)
    if not all(isinstance(key, str) for key in raw_metadata):
        raise BundleValidationError("Module metadata keys must be strings", path=path)
    return dict(raw_metadata)


def normalize_module_payload(payload: object, *, path: Path) -> MibModuleRecord:
    """Validate and normalize a raw module payload."""
    if not isinstance(payload, dict):
        raise BundleValidationError("Module JSON must be an object", path=path)

    module_name = payload.get("module")
    generated_by = payload.get("generated_by")
    if not isinstance(module_name, str) or not module_name:
        raise BundleValidationError("Module JSON is missing a valid 'module' field", path=path)
    if not isinstance(generated_by, str) or not generated_by:
        raise BundleValidationError(
            "Module JSON is missing a valid 'generated_by' field",
            path=path,
        )
    producer_version = (
        payload.get("producer_version")
        if isinstance(payload.get("producer_version"), str)
        else None
    )
    schema_version = validate_schema_version(
        payload.get("schema_version"),
        path=path,
        producer_version=producer_version,
    )

    module_name = sys.intern(module_name)
    generated_by = sys.intern(generated_by)
    module_record = MibModuleRecord(
        module=module_name,
        language=payload.get("language") if isinstance(payload.get("language"), str) else None,
        generated_by=generated_by,
        generated_at=(
            payload.get("generated_at") if isinstance(payload.get("generated_at"), str) else None
        ),
        schema_version=schema_version,
        producer_version=producer_version,
        imports=normalize_imports(payload.get("imports", {}), path=path),
        objects=normalize_node_map(payload.get("objects", {}), module_name=module_name, path=path),
        notifications=normalize_node_map(
            payload.get("notifications", {}),
            module_name=module_name,
            path=path,
            default_nodetype="notification",
        ),
        types=normalize_type_map(payload.get("types", {}), module_name=module_name, path=path),
        module_metadata=normalize_module_metadata(payload.get("module_metadata"), path=path),
    )
    validate_module_record(module_record, path=path)
    return module_record
