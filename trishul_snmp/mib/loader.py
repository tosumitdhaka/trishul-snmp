"""Bundle loading entry points."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from trishul_snmp.errors import BundleValidationError, InvalidOidError
from trishul_snmp.mib.bundle import MibBundle
from trishul_snmp.mib.models import MibModuleRecord
from trishul_snmp.mib.registry import (
    MibRegistry,
    _OidIndexEntry,
    normalize_module_payload,
    parse_oid,
    validate_schema_version,
)
from trishul_snmp.types import OID

_SIDECAR_FILENAMES = {"manifest.json", "oid_index.json"}


@dataclass(frozen=True, slots=True)
class _LoadedDirectory:
    module_paths: tuple[Path, ...]
    oid_index: dict[OID, _OidIndexEntry]
    manifest_module_map: dict[str, Path] | None = None


def load_bundle(path: str | Path, *, lazy: bool = False) -> MibBundle:
    """Load a bundle from a module JSON file or a directory of module JSON files.

    When *lazy* is ``True`` on a directory bundle containing both
    ``manifest.json`` and ``oid_index.json``, only the sidecar indexes are
    parsed up front and individual module JSON files are demand-loaded on
    first lookup hit.
    """
    source = Path(path).expanduser()
    if source.is_file():
        module_record = _load_module_json(source)
        registry = MibRegistry({module_record.module: module_record})
        return MibBundle(registry, source=source)

    if source.is_dir():
        loaded = _discover_directory(source)
        if lazy and loaded.manifest_module_map and loaded.oid_index:
            registry = MibRegistry(
                {},
                oid_index=loaded.oid_index,
                lazy_modules=loaded.manifest_module_map,
                module_loader=_load_module_json,
            )
            return MibBundle(registry, source=source)
        registry = _build_registry(loaded.module_paths, oid_index=loaded.oid_index)
        return MibBundle(registry, source=source)

    raise BundleValidationError("Bundle path does not exist", path=source)


def _build_registry(
    module_paths: tuple[Path, ...],
    *,
    oid_index: dict[OID, _OidIndexEntry],
) -> MibRegistry:
    """Load module files into a registry, rejecting duplicate module names.

    Two distinct module files that declare the same module name would silently
    overwrite each other in a keyed registry, making resolution and enrichment
    depend on file order. Reject that deterministically and name both
    conflicting files so the error is actionable. A manifest that references
    the same file twice is deduplicated earlier and never reaches this check.
    """
    modules: dict[str, MibModuleRecord] = {}
    module_sources: dict[str, Path] = {}
    for module_path in module_paths:
        module = _load_module_json(module_path)
        earlier_path = module_sources.get(module.module)
        if earlier_path is not None:
            raise BundleValidationError(
                f"Duplicate module {module.module!r} declared by {earlier_path} and {module_path}",
                path=module_path,
            )
        module_sources[module.module] = module_path
        modules[module.module] = module
    return MibRegistry(modules, oid_index=oid_index)


def _load_module_json(path: Path) -> MibModuleRecord:
    payload = _read_json(path)
    return normalize_module_payload(payload, path=path)


def _discover_directory(path: Path) -> _LoadedDirectory:
    manifest_path = path / "manifest.json"
    module_paths: tuple[Path, ...]
    manifest_module_map: dict[str, Path] | None = None
    if manifest_path.exists():
        module_paths, manifest_module_map = _module_entries_from_manifest(path, manifest_path)
    else:
        module_paths = tuple(
            sorted(
                candidate
                for candidate in path.glob("*.json")
                if candidate.name not in _SIDECAR_FILENAMES
            )
        )

    if not module_paths:
        raise BundleValidationError(
            "No module JSON files were found in bundle directory",
            path=path,
        )

    oid_index_path = path / "oid_index.json"
    oid_index = _load_oid_index(oid_index_path) if oid_index_path.exists() else {}
    return _LoadedDirectory(
        module_paths=module_paths,
        oid_index=oid_index,
        manifest_module_map=manifest_module_map,
    )


def _module_entries_from_manifest(
    bundle_dir: Path, manifest_path: Path
) -> tuple[tuple[Path, ...], dict[str, Path]]:
    manifest = _read_json(manifest_path)
    if not isinstance(manifest, dict):
        raise BundleValidationError("Manifest must be a JSON object", path=manifest_path)

    producer = manifest.get("producer_version")
    validate_schema_version(
        manifest.get("schema_version"),
        path=manifest_path,
        producer_version=producer if isinstance(producer, str) else None,
    )

    raw_modules = manifest.get("modules")
    if not isinstance(raw_modules, list) or not raw_modules:
        raise BundleValidationError(
            "Manifest is missing a valid 'modules' list",
            path=manifest_path,
        )

    module_paths: list[Path] = []
    module_map: dict[str, Path] = {}
    seen_files: set[Path] = set()
    resolved_dir = bundle_dir.resolve()
    for entry in raw_modules:
        file_name = _manifest_module_filename(entry, manifest_path=manifest_path)
        module_path = (bundle_dir / file_name).resolve()
        if resolved_dir not in module_path.parents:
            raise BundleValidationError(
                "Manifest module file must stay within the bundle directory",
                path=manifest_path,
            )
        if module_path in seen_files:
            continue
        if not module_path.exists():
            raise BundleValidationError(
                f"Manifest references a missing module file {file_name!r}",
                path=manifest_path,
            )
        seen_files.add(module_path)
        module_paths.append(module_path)
        declared_name = (
            entry.get("module")
            if isinstance(entry, dict) and isinstance(entry.get("module"), str)
            else None
        )
        mod_key = sys.intern(declared_name if declared_name else module_path.stem)
        module_map[mod_key] = module_path
    return tuple(module_paths), module_map


def _module_paths_from_manifest(bundle_dir: Path, manifest_path: Path) -> tuple[Path, ...]:
    module_paths, _ = _module_entries_from_manifest(bundle_dir, manifest_path)
    return module_paths


def _manifest_module_filename(entry: object, *, manifest_path: Path) -> str:
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict):
        file_name = entry.get("file")
        if isinstance(file_name, str) and file_name:
            return file_name
    raise BundleValidationError(
        "Manifest modules must be strings or objects containing a 'file' field",
        path=manifest_path,
    )


def _load_oid_index(path: Path) -> dict[OID, _OidIndexEntry]:
    payload = _read_json(path)
    if not isinstance(payload, dict):
        raise BundleValidationError("OID index must be a JSON object", path=path)

    raw_index = payload.get("oids", payload)

    if not isinstance(raw_index, dict):
        raise BundleValidationError("OID index entries must be a JSON object", path=path)

    normalized: dict[OID, _OidIndexEntry] = {}
    for raw_oid, entry in raw_index.items():
        if not isinstance(raw_oid, str):
            raise BundleValidationError("OID index keys must be dotted-string OIDs", path=path)
        if not isinstance(entry, dict):
            raise BundleValidationError("OID index entries must be JSON objects", path=path)
        module = entry.get("module")
        symbol = entry.get("object") or entry.get("symbol")
        if not isinstance(module, str) or not isinstance(symbol, str):
            raise BundleValidationError(
                "OID index entries must contain string 'module' and 'object' fields",
                path=path,
            )
        try:
            oid = parse_oid(raw_oid)
        except InvalidOidError as exc:
            raise BundleValidationError(
                f"Invalid OID index key {raw_oid!r}: {exc}", path=path
            ) from exc
        normalized[oid] = _OidIndexEntry(module=sys.intern(module), symbol=symbol)
    return normalized


def _read_json(path: Path) -> object:
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError as exc:
        raise BundleValidationError("Missing bundle artifact", path=path) from exc
    except UnicodeDecodeError as exc:
        raise BundleValidationError(f"Invalid UTF-8 encoding: {exc}", path=path) from exc
    except OSError as exc:
        raise BundleValidationError(f"Failed to read bundle artifact: {exc}", path=path) from exc
    except json.JSONDecodeError as exc:
        raise BundleValidationError(f"Invalid JSON: {exc.msg}", path=path) from exc


def _iter_bundle_files(path: Path) -> Iterable[Path]:
    return sorted(candidate for candidate in path.glob("*.json"))
