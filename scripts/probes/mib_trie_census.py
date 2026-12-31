"""Untimed public MIB result, physical JSON-read and Python heap census."""

from __future__ import annotations

import gc
import hashlib
import json
import platform
import sys
import tempfile
import tracemalloc
from pathlib import Path
from typing import Any
from unittest.mock import patch

sys.path.append(str(Path(__file__).resolve().parent))
import mib_trie as p
from wire_encode_allocations import verify_install

from trishul_snmp import __version__, load_bundle
from trishul_snmp.mib import loader


def write(path: Path, data: object) -> None:
    path.write_text(json.dumps(data), encoding="utf-8")


def observe(root: Path, case: str) -> dict[str, Any]:
    operation, expected = p.operations()[case]
    target = p.proof(p.norm(expected))
    with patch.object(loader, "_read_json", wraps=loader._read_json) as read:
        b = load_bundle(root, lazy=True)
        upfront = [call.args[0].name for call in read.call_args_list]
        if p.proof(p.norm(operation(b))) != target:
            raise ValueError("wrong public MIB result")
        first = read.call_count
        if p.proof(p.norm(operation(b))) != target:
            raise ValueError("wrong public MIB result")
        reads = [call.args[0].name for call in read.call_args_list]
        if len(reads) != first:
            raise ValueError("repeat lookup read additional files")
        del b
    samples = []
    for _ in range(3):
        gc.collect()
        tracemalloc.start()
        b = load_bundle(root, lazy=True)
        after_open, peak_open = tracemalloc.get_traced_memory()
        answer = operation(b)
        del answer
        gc.collect()
        steady, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        samples.append(dict(open_live=after_open, open_peak=peak_open, live=steady, peak=peak))
        del b
    return dict(
        proof=hashlib.sha256(target).hexdigest(),
        open_reads=upfront,
        after_open_reads=reads[len(upfront) :],
        repeat_extra=0,
        memory_bytes=samples,
    )


def witness(root: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    # Same sidecars; different actual type-only module name. Never timed.
    anchor = p.module("ANCHOR")
    oid = "1.3.6.1.4.1.13001.1"
    anchor["objects"] = {
        "metric": {"oid": oid, "object_type": "OBJECT-TYPE", "class": "objecttype"}
    }
    write(root / "ANCHOR.json", anchor)
    entries = [
        {"module": "ANCHOR", "file": "ANCHOR.json"},
        {"module": "WEST", "file": "TYPES.json"},
    ]
    write(root / "manifest.json", {"modules": entries})
    write(root / "oid_index.json", {"oids": {oid: {"module": "ANCHOR", "object": "metric"}}})
    sides = [(root / n).read_bytes() for n in ("manifest.json", "oid_index.json")]
    names = []
    for actual in ("WEST", "EAST"):
        data = p.module(actual)
        data["types"] = {"State": {"class": "type"}}
        write(root / "TYPES.json", data)
        truth = load_bundle(root).resolve_type("EAST", "State") is not None
        if truth != (actual == "EAST"):
            raise ValueError("wrong eager name witness")
        with patch.object(loader, "_read_json", wraps=loader._read_json) as read:
            b = load_bundle(root, lazy=True)
            opened = [c.args[0].name for c in read.call_args_list]
            got = b.resolve_type("EAST", "State") is not None
            files = [c.args[0].name for c in read.call_args_list]
            names.append(
                dict(
                    actual=actual,
                    eager=truth,
                    lazy=got,
                    open_reads=opened,
                    after_open_reads=files[len(opened) :],
                )
            )
        if sides != [(root / n).read_bytes() for n in ("manifest.json", "oid_index.json")]:
            raise ValueError("changed sidecars")
    # Truthful inventory, identical unique-only index, different duplicate group winners.
    entries = [{"module": name, "file": f"{name}.json"} for name in ("ANCHOR", "A", "B", "C")]
    write(root / "manifest.json", {"modules": entries})
    sides = [(root / n).read_bytes() for n in ("manifest.json", "oid_index.json")]
    duplicate = oid + ".0"
    aliases = []
    for owner in ("A", "B"):
        for name in ("A", "B", "C"):
            data = p.module(name)
            if name in (owner, "C"):
                data["objects"] = {
                    "metric": {
                        "oid": duplicate,
                        "object_type": "OBJECT-TYPE",
                        "class": "objecttype",
                    }
                }
            write(root / f"{name}.json", data)
        expected = load_bundle(root).lookup(duplicate)
        if expected.module != owner:
            raise ValueError("wrong eager duplicate witness")
        with patch.object(loader, "_read_json", wraps=loader._read_json) as read:
            b = load_bundle(root, lazy=True)
            upfront = [c.args[0].name for c in read.call_args_list]
            got_match = b.lookup(duplicate)
            first = [c.args[0].name for c in read.call_args_list]
            b.resolve_node("C", "metric")
            after = b.lookup(duplicate)
            files = [c.args[0].name for c in read.call_args_list]
            aliases.append(
                dict(
                    owner=owner,
                    eager=p.norm(expected),
                    cold=p.norm(got_match),
                    after_c=p.norm(after),
                    open_reads=upfront,
                    first_lookup_reads=first[len(upfront) :],
                    after_c_reads=files[len(first) :],
                )
            )
        if sides != [(root / n).read_bytes() for n in ("manifest.json", "oid_index.json")]:
            raise ValueError("changed sidecars")
    return names, aliases


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: mib_trie_census.py EXACT_WHEEL")
    wheel = Path(sys.argv[1])
    members = verify_install(wheel)
    fixtures = {}
    with tempfile.TemporaryDirectory(prefix="mib-i13-census-") as tmp:
        for points in (p.POINTS, 512):
            fixture = f"m8x{points}_types1"
            root = Path(tmp) / fixture
            root.mkdir()
            p.write(root, points)
            digest = hashlib.sha256()
            for path in sorted(root.iterdir()):
                digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
            fixtures[fixture] = dict(
                digest=digest.hexdigest(),
                operations={name: observe(root, name) for name in p.operations()},
            )
        root = Path(tmp) / "witness"
        root.mkdir()
        names, aliases = witness(root)
    print(
        json.dumps(
            dict(
                version=__version__,
                python=platform.python_version(),
                wheel_sha256=hashlib.sha256(wheel.read_bytes()).hexdigest(),
                probe_sha256=hashlib.sha256(Path(p.__file__).read_bytes()).hexdigest(),
                installed_payload_members_verified=members,
                fixtures=fixtures,
                identical_sidecar_witness=names,
                identical_duplicate_witness=aliases,
            ),
            sort_keys=True,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
