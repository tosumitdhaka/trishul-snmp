"""Deterministic public MIB-bundle quartet probe. Disk fixtures live off the clock."""

from __future__ import annotations

import atexit
import json
import tempfile
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from trishul_snmp import __version__, load_bundle

MODULES = 8
POINTS = 64
M = "MOD-5"
SYMBOL = "point37"
ROOT = (1, 3, 6, 1, 4, 1, 13001)
OID = (*ROOT, 5, 37)
HISTORICAL = __version__ in ("0.7.2", "0.7.3")


def module(name: str) -> dict[str, Any]:
    return {
        "module": name,
        "language": "SMIv2",
        "schema_version": "1.1",
        "generated_by": "trishul-smi",
        "objects": {},
        "notifications": {},
        "types": {},
        "imports": {},
    }


def write(root: Path, points: int = POINTS) -> None:
    entries, index = [], {}
    for i in range(1, MODULES + 1):
        name = f"MOD-{i}"
        payload = module(name)
        payload["imports"] = {"TYPES": ["State"]}
        for j in range(1, points + 1):
            symbol = f"point{j}"
            oid = ".".join(map(str, (*ROOT, i, j)))
            payload["objects"][symbol] = {
                "oid": oid,
                "object_type": "OBJECT-TYPE",
                "class": "objecttype",
                "nodetype": "scalar",
                "syntax": "State",
            }
            index[oid] = {"module": name, "object": symbol}
        entries.append({"module": name, "file": f"{name}.json"})
        (root / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")
    types = module("TYPES")
    types["types"] = {
        "State": {
            "class": "type",
            "constraints": {
                "kind": "enum",
                "data": [["idle", 1], ["active", 2]],
            },
        }
    }
    entries.append({"module": "TYPES", "file": "TYPES.json"})
    for name, data in [
        ("TYPES", types),
        ("manifest", {"modules": entries}),
        ("oid_index", {"oids": index}),
    ]:
        (root / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")


def proof(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")


def expected_match(suffix: tuple[int, ...] = ()) -> dict[str, Any]:
    return {
        "oid": OID + suffix,
        "matched_oid": OID,
        "suffix": suffix,
        "module": M,
        "symbol": SYMBOL,
        "class_name": "objecttype",
        "object_type": "OBJECT-TYPE",
        "nodetype": "scalar",
    }


def operations() -> dict[str, tuple[Callable[..., Any], Any]]:
    def mixed(b: Any) -> tuple[Any, ...]:
        return (
            b.resolve(M + "::" + SYMBOL),
            b.reverse_enum_map(M, SYMBOL),
            b.lookup(OID),
            b.resolve("MOD-3::point5"),
            b.lookup(OID),
        )

    return {
        "open": (lambda _b: True, True),
        "open_symbol": (lambda b: b.resolve(M + "::" + SYMBOL), OID),
        "open_import_enum": (
            lambda b: b.reverse_enum_map(M, SYMBOL),
            {1: "idle", 2: "active"},
        ),
        "open_known_symbol_miss": (lambda b: b.resolve_node(M, "missing"), None),
        "open_unknown_module": (lambda b: b.resolve_node("MISSING", SYMBOL), None),
        "open_numeric": (lambda b: b.lookup(OID), expected_match()),
        "first_numeric": (lambda b: b.lookup(OID), expected_match()),
        "first_prefix": (lambda b: b.lookup((*OID, 9)), expected_match((9,))),
        "open_prefix": (lambda b: b.lookup((*OID, 9)), expected_match((9,))),
        "open_mixed": (
            mixed,
            (
                OID,
                {1: "idle", 2: "active"},
                expected_match(),
                (*ROOT, 3, 5),
                expected_match(),
            ),
        ),
    }


def norm(value: Any) -> Any:
    if hasattr(value, "matched_oid"):
        return asdict(value)
    if isinstance(value, tuple):
        return [norm(x) for x in value]
    return value


def build_case(
    root: Path, name: str, op: Callable[..., Any], expected: Any, fixture: str
) -> tuple[Any, ...]:
    # No old bundle is released inside the timed action. For first-lookup cases
    # create a fresh lazy bundle in verify(), i.e. outside the next timing window.
    standalone = name.startswith("first_")
    held = [load_bundle(root, lazy=True)] if standalone else []
    target = proof(norm(expected))

    def action() -> Any:
        if not standalone:
            held.append(load_bundle(root, lazy=True))
        return op(held[0])

    def verify(answer: Any) -> bytes:
        got = proof(norm(answer))
        if got != target:
            raise ValueError("wrong public MIB result")
        if name == "open" and held[0].resolve(M + "::" + SYMBOL) != OID:
            raise ValueError("bundle not usable after opening")
        held.clear()
        if standalone:
            held.append(load_bundle(root, lazy=True))
        return got

    return fixture, action, verify


def prepare() -> dict[str, Any]:
    temp = tempfile.TemporaryDirectory(prefix="mib-i13-")
    atexit.register(temp.cleanup)
    cases: dict[str, Any] = {}
    for points in (POINTS, 512):
        fixture = f"m8x{points}_types1"
        root = Path(temp.name) / fixture
        root.mkdir()
        write(root, points)
        for name, (op, expected) in operations().items():
            # Large catalogs independently test the startup/first-use tradeoff.
            if points != POINTS and name not in (
                "open",
                "open_symbol",
                "open_import_enum",
                "first_numeric",
                "first_prefix",
                "open_prefix",
                "open_mixed",
            ):
                continue
            case = name if points == POINTS else f"{name}_large"
            # Older releases do not verify an unknown module or unindexed
            # descendant. Do not time them as if they provided the same guarantee.
            if HISTORICAL and name in ("open_unknown_module", "first_prefix", "open_prefix"):
                cases[case] = "unsupported"
            else:
                cases[case] = build_case(root, name, op, expected, fixture)
    return cases
