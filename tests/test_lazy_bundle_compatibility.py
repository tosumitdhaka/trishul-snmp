"""Regressions for module names and descendant OIDs absent from optional sidecars."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from tests._bundle_fixtures import (
    _base_module,
    _write_json,
    write_scalar_instance_alias_bundle,
)
from trishul_snmp import BundleValidationError, load_bundle
from trishul_snmp.mib import loader
from trishul_snmp.mib.render import enrich_varbinds
from trishul_snmp.types import IntegerValue, VarBind


def test_duplicate_disman_instance_raw_lookup(tmp_path: Path) -> None:
    # RFC 2981 and RFC 2982 both assign sysUpTimeInstance to { sysUpTime 0 }.
    # A producer indexes unique OIDs, so the scalar base is indexed, the .0 is not.
    write_scalar_instance_alias_bundle(tmp_path)
    event = "DISMAN-EVENT-MIB"
    expression = "DISMAN-EXPRESSION-MIB"
    parent = "SNMPv2-MIB"
    base = "1.3.6.1.2.1.1.3"
    instance = base + ".0"
    manifest_path = tmp_path / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["modules"].append({"module": event, "file": f"{event}.json"})
    _write_json(manifest_path, manifest)
    payload = json.loads((tmp_path / f"{expression}.json").read_bytes())
    payload["module"] = event
    _write_json(tmp_path / f"{event}.json", payload)
    index_path = tmp_path / "oid_index.json"
    index = json.loads(index_path.read_bytes())
    del index["oids"][instance]
    index["oids"]["1.3.6.1.2.1.1"] = {"module": parent, "object": "system"}
    _write_json(index_path, index)
    eager = load_bundle(tmp_path)

    for target, suffix in [(instance, ()), (instance + ".7", (7,))]:
        expected = eager.lookup(target)
        assert (expected.module, expected.symbol, expected.suffix) == (
            event,
            "sysUpTimeInstance",
            suffix,
        )
        for preload in (None, expression, event, parent):
            with patch.object(loader, "_load_module_json", wraps=loader._load_module_json) as read:
                lazy = load_bundle(tmp_path, lazy=True)
                if preload:
                    symbol = "sysUpTime" if preload == parent else "sysUpTimeInstance"
                    assert lazy.resolve_node(preload, symbol) is not None
                assert lazy.lookup(target) == expected
                assert read.call_count == 3
                assert lazy.lookup(target) == expected
                assert lazy.translate(target) == eager.translate(target)
                assert read.call_count == 3
    assert eager.translate(instance) == "SNMPv2-MIB::sysUpTime.0"


def test_stale_named_manifest_and_apparently_complete_oid_index(tmp_path: Path) -> None:
    # Even matching manifest/index name sets with one label per file do not
    # prove absence: the metadata says A/C, but the actual module files say A/B.
    entries = []
    index = {}
    for arc, actual, label in [(1, "A", "A"), (2, "B", "C")]:
        filename = f"part-{arc}.json"
        oid = f"1.3.6.1.4.1.99999.{arc}"
        payload = _base_module(module=actual)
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
        _write_json(tmp_path / filename, payload)
        entries.append({"module": label, "file": filename})
        index[oid] = {"module": label, "object": "metric"}
    _write_json(tmp_path / "manifest.json", {"modules": entries})
    _write_json(tmp_path / "oid_index.json", {"oids": index})
    eager = load_bundle(tmp_path)

    for filtered_first in (False, True):
        lazy = load_bundle(tmp_path, lazy=True)
        if filtered_first:
            assert lazy.search("", module="A") == eager.search("", module="A")
        assert lazy.resolve("B::metric") == eager.resolve("B::metric")
        assert lazy.resolve_node("B", "alert") == eager.resolve_node("B", "alert")

    for scan in ("iter_objects", "iter_notifications", "search"):
        args = ("",) if scan == "search" else ()
        expected = list(getattr(eager, scan)(*args, module="B"))
        assert expected
        with patch.object(loader, "_load_module_json", wraps=loader._load_module_json) as read:
            lazy = load_bundle(tmp_path, lazy=True)
            query = getattr(lazy, scan)
            assert list(query(*args, module="B")) == expected
            assert [call.args[0].name for call in read.call_args_list] == [
                "part-1.json",
                "part-2.json",
            ]
            assert list(query(*args, module="B")) == expected
            assert list(query(*args, module="C")) == []
            assert read.call_count == 2
            assert list(lazy.modules) == list(eager.modules)


@pytest.mark.parametrize("fail_once", [False, True])
def test_stale_type_only_module_supplies_enums_before_and_after_scan(
    tmp_path: Path, fail_once: bool
) -> None:
    oid = "1.3.6.1.4.1.99999.1"
    source = _base_module(module="A-MIB", imports={"B-MIB": ["State"]})
    source["objects"] = {
        "mode": {"oid": oid, "object_type": "OBJECT-TYPE", "class": "objecttype", "syntax": "State"}
    }
    types = _base_module(module="B-MIB")
    types["types"] = {
        "State": {"class": "type", "constraints": {"kind": "enum", "data": [["ready", 1]]}}
    }
    _write_json(tmp_path / "a.json", source)
    _write_json(tmp_path / "b.json", types)
    _write_json(tmp_path / "c.json", _base_module(module="C-MIB"))
    entries = [
        {"file": "a.json", "module": "A-MIB"},
        {"file": "b.json", "module": "OLD-MIB"},
        {"file": "c.json", "module": "C-MIB"},
    ]
    _write_json(tmp_path / "manifest.json", {"modules": entries})
    _write_json(tmp_path / "oid_index.json", {"oids": {oid: {"module": "A-MIB", "object": "mode"}}})
    eager = load_bundle(tmp_path)
    vb = VarBind(oid=eager.resolve("A-MIB::mode"), value=IntegerValue(1))
    with patch.object(loader, "_load_module_json", wraps=loader._load_module_json) as read:
        lazy = load_bundle(tmp_path, lazy=True)
        assert lazy.search("", module="A-MIB") == eager.search("", module="A-MIB")
        if fail_once:
            (tmp_path / "b.json").write_bytes(b"{")
            with pytest.raises(BundleValidationError, match="Invalid JSON"):
                lazy.reverse_enum_map("A-MIB", "mode")
            _write_json(tmp_path / "b.json", types)
        assert enrich_varbinds(lazy, (vb,))[0].display_value == "ready(1)"
        assert lazy.resolve_type("A-MIB", "State") == eager.resolve_type("A-MIB", "State")
        assert read.call_count == 2 + int(fail_once)
        assert list(lazy.modules) == list(eager.modules)
        assert enrich_varbinds(lazy, (vb,)) == enrich_varbinds(eager, (vb,))
        assert read.call_count == 3 + int(fail_once)


def _write_mixed_manifest(path: Path) -> None:
    index = {}
    for arc, (module, filename) in enumerate(
        [("A", "a.json"), ("B", "other-name.json"), ("C", "c.json")], start=1
    ):
        oid = f"1.3.6.1.4.1.99999.{arc}"
        payload = _base_module(module=module)
        payload["objects"] = {
            "metric": {"oid": oid, "object_type": "OBJECT-TYPE", "class": "objecttype"}
        }
        _write_json(path / filename, payload)
        index[oid] = {"module": module, "object": "metric"}
    _write_json(
        path / "manifest.json",
        {
            "modules": [
                {"module": "A", "file": "a.json"},
                "other-name.json",
                {"module": "C", "file": "c.json"},
            ]
        },
    )
    _write_json(path / "oid_index.json", {"oids": index})


def test_qualified_legacy_discovery_preserves_first_search_result(tmp_path: Path) -> None:
    _write_mixed_manifest(tmp_path)
    with patch.object(loader, "_load_module_json", wraps=loader._load_module_json) as read:
        lazy = load_bundle(tmp_path, lazy=True)
        assert lazy.resolve("B::metric") == (1, 3, 6, 1, 4, 1, 99999, 2)
        assert [call.args[0].name for call in read.call_args_list] == ["other-name.json"]
        assert [node.module for node in lazy.search("", limit=1)] == ["B"]
        assert [node.module for node in lazy.search("")] == ["B", "A", "C"]
        assert [call.args[0].name for call in read.call_args_list] == [
            "other-name.json",
            "a.json",
            "c.json",
        ]


def test_qualified_legacy_discovery_does_not_read_broken_named_file(tmp_path: Path) -> None:
    _write_mixed_manifest(tmp_path)
    (tmp_path / "a.json").write_bytes(b"{")
    with patch.object(loader, "_load_module_json", wraps=loader._load_module_json) as read:
        lazy = load_bundle(tmp_path, lazy=True)
        assert lazy.resolve("B::metric") == (1, 3, 6, 1, 4, 1, 99999, 2)
        assert [node.name for node in lazy.search("", module="B")] == ["metric"]
        assert [call.args[0].name for call in read.call_args_list] == ["other-name.json"]
        with pytest.raises(BundleValidationError, match="Invalid JSON"):
            lazy.search("", limit=1)
        assert [call.args[0].name for call in read.call_args_list] == ["other-name.json", "a.json"]
