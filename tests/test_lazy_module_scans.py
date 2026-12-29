"""I/O, ordering, and early termination through the public MIB bundle scans."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Iterator
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pytest

from tests._bundle_fixtures import _base_module, _write_json
from trishul_snmp import BundleValidationError, MibBundle, load_bundle
from trishul_snmp.mib import loader
from trishul_snmp.mib.models import MibModuleRecord, MibNode
from trishul_snmp.mib.registry import MibRegistry

MODULES = [f"MOD-{i}-MIB" for i in range(10)]


@pytest.fixture
def lazy_bundle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[MibBundle, list[str]]:
    index = {}
    for arc, module in enumerate(MODULES, start=1):
        root = f"1.3.6.1.4.1.99999.{arc}"
        payload = _base_module(module=module)
        payload["objects"] = {
            "root": {"oid": root, "object_type": "OBJECT IDENTIFIER", "class": "objectidentifier"},
            "metric": {"oid": f"{root}.1", "object_type": "OBJECT-TYPE", "class": "objecttype"},
        }
        payload["notifications"] = {
            "alert": {
                "oid": f"{root}.2",
                "object_type": "NOTIFICATION-TYPE",
                "class": "notificationtype",
                "description": "Limit exceeded",
            }
        }
        _write_json(tmp_path / f"{module}.json", payload)
        index[root] = {"module": module, "object": "root"}
    _write_json(
        tmp_path / "manifest.json",
        {"modules": [{"module": m, "file": f"{m}.json"} for m in MODULES]},
    )
    _write_json(tmp_path / "oid_index.json", {"oids": index})

    reads: list[str] = []
    load = loader._load_module_json

    def spy(path: Path) -> MibModuleRecord:
        reads.append(path.stem)
        return load(path)

    monkeypatch.setattr(loader, "_load_module_json", spy)
    return load_bundle(tmp_path, lazy=True), reads


@pytest.mark.parametrize(
    ("scan", "names"),
    [
        (lambda b, m: b.iter_objects(module=m), ["root", "metric"]),
        (lambda b, m: b.iter_objects(module=m, type_filter="OBJECT IDENTIFIER"), ["root"]),
        (lambda b, m: b.iter_notifications(module=m), ["alert"]),
        (lambda b, m: b.search("", module=m), ["root", "metric", "alert"]),
        (lambda b, m: b.search("", module=m, type_filter="OBJECT-TYPE"), ["metric"]),
        (lambda b, m: b.search("EXCEEDED", module=m, type_filter="NOTIFICATION-TYPE"), ["alert"]),
        (lambda b, m: b.search("", module=m, type_filter="OBJECT IDENTIFIER"), ["root"]),
    ],
)
def test_filtered_scan_io_and_unfiltered_order(
    lazy_bundle: tuple[MibBundle, list[str]],
    scan: Callable[[MibBundle, str | None], Iterable[MibNode]],
    names: list[str],
) -> None:
    bundle, reads = lazy_bundle
    target = MODULES[7]
    assert reads == []
    assert [node.name for node in scan(bundle, target)] == names
    assert reads == [target]
    assert [node.name for node in scan(bundle, target)] == names
    assert list(scan(bundle, "UNKNOWN-MIB")) == []
    # Manifest declarations cannot prove absence; verify the remaining files once.
    assert reads == [target, *(m for m in MODULES if m != target)]
    assert list(scan(bundle, "ANOTHER-UNKNOWN-MIB")) == []
    assert [(node.module, node.name) for node in scan(bundle, None)] == [
        (module, name) for module in MODULES for name in names
    ]
    assert reads == [target, *(m for m in MODULES if m != target)]


def test_limited_search_keeps_preexisting_lookup_order(
    lazy_bundle: tuple[MibBundle, list[str]],
) -> None:
    bundle, reads = lazy_bundle
    assert bundle.resolve_node(MODULES[8], "root") is not None
    assert bundle.search("", module=MODULES[5], limit=0) == []
    assert reads == [MODULES[8]]
    assert [n.name for n in bundle.search("", module=MODULES[5], limit=1)] == ["root"]
    assert reads == [MODULES[8], MODULES[5]]
    # A subsequent qualified lookup must not promote another module ahead of MOD-0.
    assert bundle.resolve_node(MODULES[4], "metric") is not None
    assert [n.module for n in bundle.search("", type_filter="OBJECT-TYPE", limit=2)] == [
        MODULES[8],
        MODULES[0],
    ]
    assert sorted(reads) == MODULES


def test_filtered_scan_retries_without_loading_others(
    lazy_bundle: tuple[MibBundle, list[str]],
) -> None:
    bundle, reads = lazy_bundle
    target = MODULES[5]
    path = bundle.source / f"{target}.json"
    saved = path.read_bytes()
    path.unlink()

    with pytest.raises(BundleValidationError, match="Missing bundle artifact"):
        bundle.search("", module=target)
    path.write_bytes(saved)
    assert [n.name for n in bundle.search("", module=target)] == ["root", "metric", "alert"]
    assert reads == [target, target]


def test_filtered_discovery_retries_the_failed_module(
    lazy_bundle: tuple[MibBundle, list[str]],
) -> None:
    bundle, reads = lazy_bundle
    path = bundle.source / f"{MODULES[2]}.json"
    renamed = json.loads(path.read_bytes())
    renamed["module"] = "RENAMED"
    path.write_bytes(b"{")

    with pytest.raises(BundleValidationError, match="Invalid JSON"):
        bundle.search("", module="RENAMED")
    assert reads == MODULES[:3]
    _write_json(path, renamed)
    assert [n.name for n in bundle.search("", module="RENAMED")] == ["root", "metric", "alert"]
    assert [n.name for n in bundle.iter_notifications(module="RENAMED")] == ["alert"]
    assert reads == [*MODULES[:3], MODULES[2]]


def test_limited_search_stops_reading_candidates(lazy_bundle: tuple[MibBundle, list[str]]) -> None:
    original, _ = lazy_bundle
    record = original.modules[MODULES[0]]
    objects = Mock(wraps=record.objects)
    notifications = Mock(wraps=record.notifications)
    guarded = replace(record, objects=objects, notifications=notifications)
    bundle = MibBundle(MibRegistry({guarded.module: guarded}), source=original.source)

    def first_only() -> Iterator[MibNode]:
        yield record.objects["root"]
        pytest.fail("consumed a second object after reaching the limit")

    objects.values.return_value = first_only()
    notifications.values.side_effect = AssertionError("visited notifications after the limit")
    assert [n.name for n in bundle.search("", module=guarded.module, limit=1)] == ["root"]


def _watch_module_reads(root: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    reads: list[str] = []
    load = loader._load_module_json

    def spy(path: Path) -> MibModuleRecord:
        reads.append(path.relative_to(root).as_posix())
        return load(path)

    monkeypatch.setattr(loader, "_load_module_json", spy)
    return reads


@pytest.mark.parametrize("named_entry", [True, False])
@pytest.mark.parametrize(
    ("scan", "names"),
    [
        (lambda b, m: b.iter_objects(module=m), ["metric"]),
        (lambda b, m: b.iter_notifications(module=m), ["alert"]),
        (lambda b, m: b.search("", module=m), ["metric", "alert"]),
    ],
)
def test_legacy_filename_manifest_discovers_actual_module(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scan: Callable[[MibBundle, str], Iterable[MibNode]],
    names: list[str],
    named_entry: bool,
) -> None:
    (tmp_path / "subdirectory").mkdir()
    first_entry = {"module": "NAMED", "file": "named.json"} if named_entry else "named.json"
    files = [
        ("named.json", "NAMED", first_entry),
        ("REAL.json", "DECOY", "REAL.json"),
        ("file-01.json", "EARLIER", {"file": "file-01.json"}),
        ("subdirectory/file-01.json", "REAL", "subdirectory/file-01.json"),
        ("later.json", "LATER", {"file": "later.json"}),
    ]
    index = {}
    for i, (relpath, module, _) in enumerate(files, start=1):
        oid = f"1.3.6.1.4.1.99999.{i}"
        payload = _base_module(module=module)
        payload["objects"] = {
            "metric": {"oid": oid, "object_type": "OBJECT-TYPE", "class": "objecttype"}
        }
        payload["notifications"] = {
            "alert": {
                "oid": oid + ".1",
                "object_type": "NOTIFICATION-TYPE",
                "class": "notificationtype",
            }
        }
        _write_json(tmp_path / relpath, payload)
        index[oid] = {"module": module, "object": "metric"}
    _write_json(tmp_path / "manifest.json", {"modules": [entry for _, _, entry in files]})
    _write_json(tmp_path / "oid_index.json", {"oids": index})
    eager = load_bundle(tmp_path)

    reads = _watch_module_reads(tmp_path, monkeypatch)
    lazy = load_bundle(tmp_path, lazy=True)
    assert reads == []

    if named_entry:
        # A declared hit must not open any anonymous files, even in a mixed manifest.
        named_only = load_bundle(tmp_path, lazy=True)
        assert list(scan(named_only, "NAMED")) == list(scan(eager, "NAMED"))
        assert reads == ["named.json"]
        reads.clear()

    assert [node.name for node in scan(lazy, "REAL")] == names
    expected = [
        "REAL.json",
        *([] if named_entry else ["named.json"]),
        "file-01.json",
        "subdirectory/file-01.json",
    ]
    assert reads == expected
    assert list(scan(lazy, "REAL")) == list(scan(eager, "REAL"))
    assert reads == expected

    assert list(scan(lazy, "UNKNOWN")) == []
    final_reads = [*expected, "later.json", *(["named.json"] if named_entry else [])]
    assert reads == final_reads
    assert list(scan(lazy, "NAMED")) == list(scan(eager, "NAMED"))
    assert reads == final_reads
    assert list(lazy.modules) == list(eager.modules)


@pytest.mark.parametrize("named", [False, True], ids=["legacy", "declared"])
@pytest.mark.parametrize("after_scan", [False, True], ids=["cold-collision", "after-filtered-scan"])
@pytest.mark.parametrize(
    ("lookup", "needs_import"),
    [
        pytest.param(lambda b: b.resolve("REAL::metric.0"), False, id="symbolic"),
        pytest.param(lambda b: b.resolve_node("REAL", "metric"), False, id="node"),
        pytest.param(lambda b: b.resolve_type("REAL", "Local"), False, id="local-type"),
        pytest.param(lambda b: b.resolve_type("REAL", "Imported"), True, id="imported-type"),
        pytest.param(lambda b: b.reverse_enum_map("REAL", "metric"), False, id="reverse-enum"),
    ],
)
def test_qualified_lookup_discovers_actual_module(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    named: bool,
    after_scan: bool,
    lookup: Callable[[MibBundle], object],
    needs_import: bool,
) -> None:
    first, target = ("01.json", "02.json") if after_scan else ("old/REAL.json", "active/REAL.json")
    files = [(first, "DECOY"), (target, "REAL"), ("03.json", "TYPES"), ("04.json", "LATER")]
    index = {}
    for arc, (filename, module) in enumerate(files, start=1):
        path = tmp_path / filename
        path.parent.mkdir(exist_ok=True)
        payload = _base_module(module=module)
        oid = f"1.3.6.1.4.1.99999.{arc}"
        payload["objects"] = {
            "metric": {
                "oid": oid,
                "object_type": "OBJECT-TYPE",
                "class": "objecttype",
                "enums": {"up": 1},
            }
        }
        if module == "REAL":
            payload["types"] = {"Local": {"class": "type"}}
            payload["imports"] = {"TYPES": ["Imported"]}
        elif module == "TYPES":
            payload["types"] = {"Imported": {"class": "type"}}
        _write_json(path, payload)
        index[oid] = {"module": module, "object": "metric"}
    entries = [{"module": m, "file": f} if named else f for f, m in files]
    _write_json(tmp_path / "manifest.json", {"modules": entries})
    _write_json(tmp_path / "oid_index.json", {"oids": index})
    eager = load_bundle(tmp_path)
    expected = lookup(eager)
    assert expected

    reads = _watch_module_reads(tmp_path, monkeypatch)
    bundle = load_bundle(tmp_path, lazy=True)
    if after_scan:
        assert [n.name for n in bundle.search("", module="DECOY")] == ["metric"]
    assert reads == ([first] if after_scan else [])
    assert lookup(bundle) == expected
    assert lookup(bundle) == expected
    # A missing symbol in a known module never needs an unrelated file.
    assert bundle.resolve_node("REAL", "missing") is None
    assert reads == [
        *([first] if after_scan or not named else []),
        target,
        *(["03.json"] if needs_import else []),
    ]
    if after_scan:
        assert list(bundle.modules) == list(eager.modules)


def test_unknown_qualified_module_verifies_unread_files_once(
    lazy_bundle: tuple[MibBundle, list[str]],
) -> None:
    bundle, reads = lazy_bundle
    assert bundle.resolve_node("UNKNOWN", "metric") is None
    assert reads == MODULES
    assert bundle.resolve_node("UNKNOWN", "metric") is None
    assert bundle.reverse_enum_map("UNKNOWN", "metric") == {}
    assert reads == MODULES
