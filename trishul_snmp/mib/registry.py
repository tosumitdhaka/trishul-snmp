"""Registry and translation helpers for loaded MIB artifacts."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from itertools import chain
from pathlib import Path

from trishul_snmp.errors import (
    BundleValidationError,
    TranslationError,
    UnknownOidError,
    UnknownSymbolError,
)
from trishul_snmp.mib.models import MibModuleRecord, MibNode, MibTypeRecord
from trishul_snmp.mib.schema import (
    _SUPPORTED_PRODUCER,
    _SUPPORTED_SCHEMA_VERSION,
    _is_enum_map,
    _normalize_member_refs,
    _normalize_node_oid,
    _optional_string,
    _require_string,
    _schema_version_key,
    _schema_version_lte,
    is_numeric_oid_text,
    normalize_imports,
    normalize_module_metadata,
    normalize_module_payload,
    normalize_node_map,
    normalize_type_map,
    oid_to_string,
    parse_oid,
    parse_symbolic_target,
    validate_module_record,
    validate_schema_version,
)
from trishul_snmp.types import OID, OidMatch

__all__ = [
    "_SUPPORTED_PRODUCER",
    "_SUPPORTED_SCHEMA_VERSION",
    "MibRegistry",
    "NodeValueMetadata",
    "_OidIndexEntry",
    "_TrieNode",
    "_is_enum_map",
    "_normalize_member_refs",
    "_normalize_node_oid",
    "_optional_string",
    "_require_string",
    "_schema_version_key",
    "_schema_version_lte",
    "is_numeric_oid_text",
    "normalize_imports",
    "normalize_module_metadata",
    "normalize_module_payload",
    "normalize_node_map",
    "normalize_type_map",
    "oid_to_string",
    "parse_oid",
    "parse_symbolic_target",
    "validate_module_record",
    "validate_schema_version",
]


@dataclass(frozen=True, slots=True)
class _OidIndexEntry:
    module: str
    symbol: str


class _TrieNode:
    """Arc-trie node mapping integer OID arcs to child nodes and optional MIB node."""

    __slots__ = ("children", "lazy_entry", "node")

    def __init__(self) -> None:
        self.children: dict[int, _TrieNode] = {}
        self.node: MibNode | None = None
        self.lazy_entry: _OidIndexEntry | None = None


@dataclass(frozen=True, slots=True)
class NodeValueMetadata:
    """Value-rendering metadata for an object owning a binding OID.

    ``enums`` is the ordered label→number mapping emitted by trishul-smi for
    INTEGER/BITS inline constraints; ``units`` is the SMIv2 UNITS clause.
    Both are None when the source module did not provide them (older bundles
    or objects without the metadata).
    """

    enums: Mapping[str, int] | None
    units: str | None
    syntax: str | None


def _node_precedence_key(node: MibNode) -> tuple[int, str, str]:
    """Deterministic precedence for duplicate OIDs.

    Prefer OBJECT-TYPE and NOTIFICATION-TYPE over OBJECT IDENTIFIER (and other
    structural nodes), breaking ties lexicographically by (module, name).
    """
    rank = 0 if node.object_type in ("OBJECT-TYPE", "NOTIFICATION-TYPE") else 1
    return (rank, node.module, node.name)


def _extract_constraint_reverse_map(
    constraints: Mapping[str, object] | None,
    *,
    allowed_kinds: tuple[str, ...],
) -> dict[int, str]:
    if constraints is None:
        return {}
    kind = constraints.get("kind")
    data = constraints.get("data")
    if kind not in allowed_kinds or not isinstance(data, list):
        return {}
    result: dict[int, str] = {}
    for item in data:
        if (
            isinstance(item, list)
            and len(item) == 2
            and isinstance(item[0], str)
            and isinstance(item[1], int)
            and not isinstance(item[1], bool)
        ):
            result.setdefault(item[1], item[0])
    return result


class MibRegistry:
    """In-memory indexes over loaded MIB modules with optional lazy demand-loading."""

    def __init__(
        self,
        modules: Mapping[str, MibModuleRecord],
        *,
        oid_index: Mapping[OID, _OidIndexEntry] | None = None,
        lazy_modules: Mapping[str, Path] | None = None,
        manifest_modules: Mapping[Path, str | None] | None = None,
        module_loader: Callable[[Path], MibModuleRecord] | None = None,
    ) -> None:
        self._modules: dict[str, MibModuleRecord] = {}
        self._module_sources: dict[str, Path] = {}
        self._module_paths: dict[str, Path] = dict(lazy_modules) if lazy_modules else {}
        manifest = manifest_modules or {}
        self._unloaded_modules = dict.fromkeys(chain(self._module_paths.values(), manifest))
        self._filename_only_paths = dict.fromkeys(
            path for path, name in manifest.items() if name is None
        )
        for path, name in manifest.items():
            if name is not None:
                self._module_paths[name] = path
        for path in self._filename_only_paths:
            self._module_paths.setdefault(path.stem, path)
        self._manifest_order = tuple(self._unloaded_modules)
        self._scan_tail: dict[Path, str] | None = None
        self._module_loader = module_loader
        self._symbol_index: dict[tuple[str, str], MibNode] = {}
        self._exact_oid_index: dict[OID, MibNode] = {}
        self._type_index: dict[tuple[str, str], MibTypeRecord] = {}
        self._oid_index: dict[OID, _OidIndexEntry] = {}
        self._lazy_oid_index: dict[OID, _TrieNode] = {}
        self._trie_root = _TrieNode()
        self._reverse_enum_cache: dict[tuple[str, str], dict[int, str]] = {}

        for module in modules.values():
            self._register_module(module)

        if self._unloaded_modules and oid_index:
            for oid, entry in oid_index.items():
                self._insert_trie_lazy(oid, entry)
        elif oid_index:
            for oid, entry in oid_index.items():
                accel_node = self._symbol_index.get((entry.module, entry.symbol))
                if accel_node is None or accel_node.oid != oid:
                    continue
                canonical = self._exact_oid_index.get(oid)
                if canonical is not None and _node_precedence_key(canonical) < _node_precedence_key(
                    accel_node
                ):
                    continue
                self._oid_index[oid] = entry
                self._exact_oid_index[oid] = accel_node
                self._insert_trie(oid, accel_node)

    def _register_module(self, module: MibModuleRecord, *, path: Path | None = None) -> None:
        if path is not None:
            earlier = self._module_sources.get(module.module)
            if earlier is not None and earlier != path:
                raise BundleValidationError(
                    f"Duplicate module {module.module!r} declared by {earlier} and {path}",
                    path=path,
                )
            self._module_sources[module.module] = path
        self._modules[module.module] = module
        for node in chain(module.objects.values(), module.notifications.values()):
            self._symbol_index[(module.module, node.name)] = node
            existing = self._exact_oid_index.get(node.oid)
            if existing is None or _node_precedence_key(node) < _node_precedence_key(existing):
                self._exact_oid_index[node.oid] = node
                self._insert_trie(node.oid, node)
        for type_record in module.types.values():
            self._type_index[(module.module, type_record.name)] = type_record

    def _load_module_hint(self, module_name: str) -> bool:
        path = self._module_paths.get(module_name)
        return path is not None and self._load_pending_module(path)

    def _find_module(self, module: str) -> MibModuleRecord | None:
        """Verify the actual name before accepting a hit or caching a miss."""
        record = self._modules.get(module)
        if record is not None or not self._unloaded_modules or self._module_loader is None:
            return record
        self._load_module_hint(module)
        # Prefer legacy files before scanning other named entries. A stale label
        # can hide even a type-only module with no entries in the OID index.
        for pending in (self._filename_only_paths, self._unloaded_modules):
            if module in self._modules:
                break
            for path in tuple(pending):
                self._load_pending_module(path)
                if module in self._modules:
                    break
        return self._modules.get(module)

    def _load_pending_module(self, path: Path) -> bool:
        if path not in self._unloaded_modules or self._module_loader is None:
            return False
        record = self._module_loader(path)
        self._register_module(record, path=path)
        if self._scan_tail is not None:
            self._scan_tail[path] = record.module
        del self._unloaded_modules[path]
        self._filename_only_paths.pop(path, None)
        return True

    def _materialize_all(self) -> None:
        if not self._unloaded_modules or self._module_loader is None:
            return
        for path in tuple(self._unloaded_modules):
            self._load_pending_module(path)

    def _insert_trie(self, oid: OID, node: MibNode) -> None:
        cur = self._trie_root
        for arc in oid:
            nxt = cur.children.get(arc)
            if nxt is None:
                nxt = _TrieNode()
                cur.children[arc] = nxt
            cur = nxt
        # A loaded alias and a still-pending sidecar candidate can coexist.
        cur.node = node

    def _insert_trie_lazy(self, oid: OID, entry: _OidIndexEntry) -> None:
        cur = self._trie_root
        for arc in oid:
            nxt = cur.children.get(arc)
            if nxt is None:
                nxt = _TrieNode()
                cur.children[arc] = nxt
            cur = nxt
        cur.lazy_entry = entry
        self._lazy_oid_index[oid] = cur

    @property
    def modules(self) -> Mapping[str, MibModuleRecord]:
        self._materialize_all()
        if self._scan_tail is not None:
            for path in self._manifest_order:
                name = self._scan_tail.get(path)
                if name is not None:
                    self._modules[name] = self._modules.pop(name)
            self._scan_tail = None
        self._manifest_order = ()
        return self._modules

    def iter_module_records(self, module: str | None) -> Iterator[MibModuleRecord]:
        """Scan one module, discovering its actual name if the hint misses."""
        if module is None:
            yield from self.modules.values()
            return
        if self._scan_tail is None and self._unloaded_modules:
            # Previously this scan loaded every pending module in manifest order.
            # Keep that order after the prefix established by earlier qualified lookups.
            self._scan_tail = {}
        record = self._find_module(module)
        if record is not None:
            yield record

    def resolve_symbolic(self, target: str) -> OID:
        """Resolve MODULE::symbol[.suffix] to a numeric OID."""
        module, symbol, suffix = parse_symbolic_target(target)
        node = self.resolve_node(module, symbol)
        if node is None:
            raise UnknownSymbolError(f"Unknown symbolic target: {target}")
        return node.oid + suffix

    def _load_indexed_candidate(self, oid: OID, trie_node: _TrieNode) -> bool:
        """Load a hint, never substituting the named symbol for its actual OID."""
        entry = trie_node.lazy_entry
        if entry is None:
            return False
        loaded = self._load_module_hint(entry.module)
        candidate = self._symbol_index.get((entry.module, entry.symbol))
        if candidate is None or candidate.oid != oid or _node_precedence_key(candidate)[0] != 0:
            # A stale or structural hint can hide the canonical owner, even when
            # another OBJECT-TYPE or NOTIFICATION-TYPE is already loaded.
            self._materialize_all()
            loaded = True
        # Retire the hint only after successful loading (including fallback).
        trie_node.lazy_entry = None
        # Keep OID membership: an unindexed loaded match may be an omitted duplicate.
        return loaded

    def _longest_prefix_node(self, oid: OID) -> MibNode | None:
        can_load = bool(self._unloaded_modules) and self._module_loader is not None
        cur = self._trie_root
        best: _TrieNode | None = None
        best_len = 0
        for idx, arc in enumerate(oid, 1):
            nxt = cur.children.get(arc)
            if nxt is None:
                break
            cur = nxt
            if cur.node is not None or (can_load and cur.lazy_entry is not None):
                best = cur
                best_len = idx

        if best is None:
            return None
        if (
            can_load
            and best.lazy_entry is not None
            and self._load_indexed_candidate(oid[:best_len], best)
        ):
            # The load may have revealed a deeper, unindexed prefix.
            return self._longest_prefix_node(oid)
        return best.node

    def _lookup_validated_oid(self, oid: OID) -> OidMatch:
        """Fast path for already-parsed OID tuples using exact dict + arc trie."""
        if self._unloaded_modules and self._module_loader is not None:
            lazy_exact = self._lazy_oid_index.get(oid)
            if lazy_exact is not None and lazy_exact.lazy_entry is not None:
                self._load_indexed_candidate(oid, lazy_exact)

        node = self._exact_oid_index.get(oid) or self._longest_prefix_node(oid)
        if (
            self._unloaded_modules
            and self._module_loader is not None
            and (node is None or node.oid != oid or oid not in self._lazy_oid_index)
        ):
            # Even a scalar instance can have a deeper, unindexed duplicate (RFCs 2981/2982).
            self._materialize_all()
            return self._lookup_validated_oid(oid)
        if node is not None:
            return OidMatch(
                oid=oid,
                module=node.module,
                symbol=node.name,
                matched_oid=node.oid,
                suffix=oid[len(node.oid) :],
                class_name=node.class_name,
                object_type=node.object_type,
                nodetype=node.nodetype,
            )

        raise UnknownOidError(f"Unknown numeric OID: {oid_to_string(oid)}")

    def lookup_oid(self, value: str | Sequence[int]) -> OidMatch:
        """Find the closest known object for *value*."""
        return self._lookup_validated_oid(parse_oid(value))

    def translate(self, target: str | Sequence[int]) -> str:
        """Translate symbolic targets to numeric OIDs and vice versa."""
        if isinstance(target, str) and not target.strip():
            raise TranslationError("Translation target cannot be empty")

        if isinstance(target, str) and not is_numeric_oid_text(target) and "::" in target:
            return oid_to_string(self.resolve_symbolic(target))

        return self.display_symbolic(target)

    def display_symbolic(self, value: str | Sequence[int]) -> str:
        """Render a numeric OID using user-facing symbolic display policy."""
        match = self.lookup_oid(value)
        return self.display_symbolic_from_match(match)

    def display_symbolic_from_match(self, match: OidMatch) -> str:
        """Render *match* using user-facing symbolic display policy."""
        return self._display_match(match).symbolic

    def display_match(self, match: OidMatch) -> OidMatch:
        """Normalize *match* using scalar .0 display resolution policy."""
        return self._display_match(match)

    def resolve_type(self, module: str, type_name: str) -> MibTypeRecord | None:
        """Return a type record from the local module or imported modules."""
        module_record = self._find_module(module)
        direct = self._type_index.get((module, type_name))
        if direct is not None:
            return direct

        if module_record is None:
            return None

        for imported_module, names in module_record.imports.items():
            if type_name in names:
                if self._unloaded_modules:
                    self._find_module(imported_module)
                return self._type_index.get((imported_module, type_name))
        return None

    def resolve_node(self, module: str, symbol: str) -> MibNode | None:
        """Return an object or notification node by exact module/symbol."""
        node = self._symbol_index.get((module, symbol))
        if node is None and self._unloaded_modules:
            self._find_module(module)
            node = self._symbol_index.get((module, symbol))
        return node

    def reverse_enum_map(self, module: str, symbol: str) -> Mapping[int, str]:
        """Return a cached reverse integer→label enum map for *(module, symbol)*."""
        key = (module, symbol)
        cached = self._reverse_enum_cache.get(key)
        if cached is not None:
            return cached

        reverse: dict[int, str] = {}
        node = self.resolve_node(module, symbol)
        if node is not None:
            if node.enums is not None:
                for label, number in node.enums.items():
                    reverse.setdefault(number, label)
            for number, label in _extract_constraint_reverse_map(
                node.constraints, allowed_kinds=("enum",)
            ).items():
                reverse.setdefault(number, label)
            if node.syntax is not None:
                type_record = self.resolve_type(module, node.syntax)
                if type_record is not None:
                    for number, label in _extract_constraint_reverse_map(
                        type_record.constraints, allowed_kinds=("enum",)
                    ).items():
                        reverse.setdefault(number, label)

        self._reverse_enum_cache[key] = reverse
        return reverse

    def lookup_metadata(self, value: str | Sequence[int]) -> NodeValueMetadata | None:
        """Resolve value-rendering metadata for the object owning *value*.

        Returns None when no object in the registry matches *value*. The
        metadata carries the object's ``enums`` (label→number) and ``units``
        (UNITS clause) when the bundle provided them, so consumers can render
        ``up(1)``-style values without re-reading raw MIB files.
        """
        try:
            match = self._display_match(self.lookup_oid(value))
        except UnknownOidError:
            return None
        node = self.resolve_node(match.module, match.symbol)
        if node is None:
            return None
        return NodeValueMetadata(enums=node.enums, units=node.units, syntax=node.syntax)

    def _lookup_exact_from_accelerator(self, oid: OID) -> MibNode | None:
        entry = self._oid_index.get(oid)
        if entry is None:
            return None
        node = self._symbol_index.get((entry.module, entry.symbol))
        if node is None or node.oid != oid:
            return None
        return node

    def _display_match(self, match: OidMatch) -> OidMatch:
        if (
            match.suffix
            or match.object_type != "OBJECT IDENTIFIER"
            or len(match.oid) < 2
            or match.oid[-1] != 0
        ):
            return match

        parent_oid = match.oid[:-1]
        if self._unloaded_modules and self._module_loader is not None:
            lazy_parent = self._lazy_oid_index.get(parent_oid)
            if lazy_parent is None:
                # The match may come from another registry. An unindexed parent
                # may have a better duplicate even if one scalar is already loaded.
                self._materialize_all()
            elif lazy_parent.lazy_entry is not None:
                self._load_indexed_candidate(parent_oid, lazy_parent)

        parent = self._exact_oid_index.get(parent_oid)
        if parent is None or parent.object_type != "OBJECT-TYPE" or parent.nodetype != "scalar":
            return match

        return OidMatch(
            oid=match.oid,
            module=parent.module,
            symbol=parent.name,
            matched_oid=parent.oid,
            suffix=(0,),
            class_name=parent.class_name,
            object_type=parent.object_type,
            nodetype=parent.nodetype,
        )
