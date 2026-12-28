"""Regressions for module names and descendant OIDs absent from optional sidecars."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from tests._bundle_fixtures import (
    _base_module,
    _write_json,
    write_scalar_instance_alias_bundle,
)
from trishul_snmp import load_bundle
from trishul_snmp.mib import loader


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
            event, "sysUpTimeInstance", suffix,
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

    for scan in ("iter_objects", "iter_notifications", "search"):
        args = ("",) if scan == "search" else ()
        expected = list(getattr(eager, scan)(*args, module="B"))
        assert expected
        with patch.object(loader, "_load_module_json", wraps=loader._load_module_json) as read:
            lazy = load_bundle(tmp_path, lazy=True)
            query = getattr(lazy, scan)
            assert list(query(*args, module="B")) == expected
            assert [call.args[0].name for call in read.call_args_list] == [
                "part-1.json", "part-2.json",
            ]
            assert list(query(*args, module="B")) == expected
            assert list(query(*args, module="C")) == []
            assert read.call_count == 2
            assert list(lazy.modules) == list(eager.modules)
