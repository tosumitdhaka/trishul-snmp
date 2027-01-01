"""Public-boundary checks for malformed and untrusted sidecars."""

from __future__ import annotations

import os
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


def test_display_external_match_before_numeric_lookup(tmp_path: Path) -> None:
    write_scalar_instance_alias_bundle(tmp_path)
    eager = load_bundle(tmp_path)
    instance = eager.lookup("1.3.6.1.2.1.1.3.0")
    lazy = load_bundle(tmp_path, lazy=True)
    assert lazy.display_match(instance) == eager.display_match(instance)
    assert lazy.lookup(instance.oid) == instance


@pytest.mark.parametrize(
    "invalid",
    [{"1.x": {"module": "M", "object": "o"}}, {"1.2": []}, {"1.2": {"module": "M"}}],
)
def test_malformed_hint_still_fails_at_open(tmp_path: Path, invalid: dict[str, object]) -> None:
    write_scalar_instance_alias_bundle(tmp_path)
    index = tmp_path / "oid_index.json"
    _write_json(index, {"oids": invalid})
    with pytest.raises(BundleValidationError) as exc:
        load_bundle(tmp_path, lazy=True)
    assert exc.value.path == index


def test_same_sidecars_cannot_prove_type_only_module_absent(tmp_path: Path) -> None:
    # A directory can be updated in place with exactly the same sidecars,
    # paths, module length and mtime. One generation contains EAST, one does not.
    oid = "1.3.6.1.4.1.99999.1"
    anchor = _base_module(module="ANCHOR")
    anchor["objects"] = {
        "metric": {"oid": oid, "object_type": "OBJECT-TYPE", "class": "objecttype"}
    }
    _write_json(tmp_path / "anchor.json", anchor)
    entries = [
        {"module": "ANCHOR", "file": "anchor.json"},
        {"module": "WEST", "file": "types.json"},
    ]
    _write_json(tmp_path / "manifest.json", {"modules": entries})
    _write_json(
        tmp_path / "oid_index.json", {"oids": {oid: {"module": "ANCHOR", "object": "metric"}}}
    )
    module = tmp_path / "types.json"
    payload = _base_module(module="WEST")
    payload["types"] = {"State": {"class": "type"}}
    _write_json(module, payload)
    before = module.stat()
    sides = [(tmp_path / f).read_bytes() for f in ("manifest.json", "oid_index.json")]

    for actual in ("WEST", "EAST"):
        payload["module"] = actual
        _write_json(module, payload)
        os.utime(module, ns=(before.st_atime_ns, before.st_mtime_ns))
        assert module.stat().st_size == before.st_size
        assert module.stat().st_mtime_ns == before.st_mtime_ns
        assert sides == [(tmp_path / f).read_bytes() for f in ("manifest.json", "oid_index.json")]
        expected = load_bundle(tmp_path).resolve_type("EAST", "State")
        assert (expected is not None) == (actual == "EAST")
        with patch.object(loader, "_load_module_json", wraps=loader._load_module_json) as read:
            lazy = load_bundle(tmp_path, lazy=True)
            assert read.call_count == 0
            assert lazy.resolve_type("EAST", "State") == expected
            assert lazy.resolve_type("EAST", "State") == expected
            assert read.call_count == 2


def test_same_unique_only_sidecars_cannot_prove_canonical_oid_owner(tmp_path: Path) -> None:
    # Even with truthful module names and identical *correct* unique-only indexes,
    # the canonical owner of an omitted duplicate can change between generations.
    oid = "1.3.6.1.4.1.99999.4"
    files = [f"{name}.json" for name in "ABC"]
    _write_json(tmp_path / "manifest.json", {"modules": files})
    _write_json(tmp_path / "oid_index.json", {"oids": {}})
    for first_owner in "AB":
        for name in "ABC":
            payload = _base_module(module=name)
            if name in (first_owner, "C"):
                payload["objects"] = {
                    "metric": {"oid": oid, "object_type": "OBJECT-TYPE", "class": "objecttype"}
                }
            _write_json(tmp_path / f"{name}.json", payload)
        expected = load_bundle(tmp_path).lookup(oid)
        assert expected.module == first_owner
        with patch.object(loader, "_load_module_json", wraps=loader._load_module_json) as read:
            lazy = load_bundle(tmp_path, lazy=True)
            assert read.call_count == 0
            assert lazy.resolve_node("C", "metric") is not None
            assert lazy.lookup(oid) == expected
            assert lazy.lookup(oid + ".0").suffix == (0,)
            assert read.call_count == 3
