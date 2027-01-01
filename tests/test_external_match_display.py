"""An OidMatch can come from a different bundle, without warming the display registry."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from tests._bundle_fixtures import _base_module, _write_json
from trishul_snmp import BundleValidationError, load_bundle
from trishul_snmp.mib import loader

PARENT = "1.3.6.1.4.1.99999.7"
INSTANCE = PARENT + ".0"
OTHER = "1.3.6.1.4.1.99999.8"


def _catalog(path: Path, *, indexed_parent: bool = False, other: bool = False) -> list[str]:
    names = ["Z-MIB", "A-MIB"]
    if other:
        names.append("OTHER-MIB")
    entries = []
    hints = {}
    for name in names:
        module = _base_module(module=name)
        scalar = {"object_type": "OBJECT-TYPE", "class": "objecttype", "nodetype": "scalar"}
        if name == "OTHER-MIB":
            objects = {"other": {"oid": OTHER, **scalar}}
            hints[OTHER] = {"module": name, "object": "other"}
        else:
            objects = {
                "stateInstance": {
                    "oid": INSTANCE,
                    "object_type": "OBJECT IDENTIFIER",
                    "class": "objectidentifier",
                },
            }
            if not indexed_parent or name == "A-MIB":
                objects["state"] = {"oid": PARENT, **scalar}
                if indexed_parent:
                    hints[PARENT] = {"module": name, "object": "state"}
        module["objects"] = objects
        _write_json(path / f"{name}.json", module)
        entries.append({"module": name, "file": f"{name}.json"})
    _write_json(path / "manifest.json", {"modules": entries})
    # Like the producer, include every unique OID, omitting every duplicate.
    _write_json(path / "oid_index.json", {"oids": hints})
    return names


@pytest.mark.parametrize("display", ["display_match", "display_symbolic_from_match"])
@pytest.mark.parametrize("other", [False, True], ids=["duplicate-only", "unrelated-index-entry"])
@pytest.mark.parametrize("preload", [None, "Z-MIB"])
def test_display_external_omitted_parent(
    tmp_path: Path, display: str, other: bool, preload: str | None
) -> None:
    names = _catalog(tmp_path, other=other)
    eager = load_bundle(tmp_path)
    match = eager.lookup(INSTANCE)
    assert match.symbolic == "A-MIB::stateInstance"
    assert eager.display_match(match).symbolic == "A-MIB::state.0"
    expected = getattr(eager, display)(match)
    with patch.object(loader, "_load_module_json", wraps=loader._load_module_json) as read:
        lazy = load_bundle(tmp_path, lazy=True)
        assert not read.called
        if preload is not None:
            assert lazy.resolve_node(preload, "state") is not None
            assert [call.args[0].stem for call in read.call_args_list] == [preload]
        render = getattr(lazy, display)
        assert render(match) == expected
        assert [call.args[0].stem for call in read.call_args_list] == names
        assert lazy.lookup(INSTANCE) == match
        assert render(match) == expected
        assert list(lazy.modules) == names
        assert read.call_count == len(names)


@pytest.mark.parametrize("display", ["display_match", "display_symbolic_from_match"])
def test_display_external_omitted_parent_read_failure_is_retryable(
    tmp_path: Path, display: str
) -> None:
    _catalog(tmp_path)
    eager = load_bundle(tmp_path)
    match = eager.lookup(INSTANCE)
    owner = tmp_path / "A-MIB.json"
    original = owner.read_bytes()
    owner.write_bytes(b"{")
    with patch.object(loader, "_load_module_json", wraps=loader._load_module_json) as read:
        lazy = load_bundle(tmp_path, lazy=True)
        render = getattr(lazy, display)
        with pytest.raises(BundleValidationError, match="Invalid JSON") as exc:
            render(match)
        assert exc.value.path == owner
        owner.write_bytes(original)
        expected = getattr(eager, display)(match)
        assert render(match) == expected
        assert render(match) == expected
        assert [call.args[0].stem for call in read.call_args_list] == ["Z-MIB", "A-MIB", "A-MIB"]


@pytest.mark.parametrize("display", ["display_match", "display_symbolic_from_match"])
@pytest.mark.parametrize("preload_competitor", [False, True])
def test_display_external_indexed_scalar_parent_reads_only_its_owner(
    tmp_path: Path, display: str, preload_competitor: bool
) -> None:
    _catalog(tmp_path, indexed_parent=not preload_competitor, other=True)
    if preload_competitor:
        # Also accept an explicit canonical hint for a duplicated scalar.
        _write_json(
            tmp_path / "oid_index.json",
            {
                "oids": {
                    PARENT: {"module": "A-MIB", "object": "state"},
                    OTHER: {"module": "OTHER-MIB", "object": "other"},
                }
            },
        )
    eager = load_bundle(tmp_path)
    match = eager.lookup(INSTANCE)
    expected = getattr(eager, display)(match)
    with patch.object(loader, "_load_module_json", wraps=loader._load_module_json) as read:
        lazy = load_bundle(tmp_path, lazy=True)
        expected_reads = ["A-MIB"]
        if preload_competitor:
            assert lazy.resolve_node("Z-MIB", "state") is not None
            expected_reads.insert(0, "Z-MIB")
        render = getattr(lazy, display)
        assert render(match) == expected
        assert render(match) == expected
        assert [call.args[0].stem for call in read.call_args_list] == expected_reads


@pytest.mark.parametrize("display", ["display_match", "display_symbolic_from_match"])
def test_external_zero_root_has_no_possible_scalar_parent(tmp_path: Path, display: str) -> None:
    root = _base_module(module="ROOT-MIB")
    root["objects"] = {
        "itu-t": {"oid": "0", "class": "objectidentifier", "object_type": "OBJECT IDENTIFIER"}
    }
    source = tmp_path / "root.json"
    _write_json(source, root)
    match = load_bundle(source).lookup("0")
    _catalog(tmp_path)
    # The single arc is valid, but the schema rejects empty node OIDs.
    # Do not touch an unrelated file to look for an impossible scalar parent.
    (tmp_path / "Z-MIB.json").write_bytes(b"{")
    with patch.object(loader, "_load_module_json", wraps=loader._load_module_json) as read:
        lazy = load_bundle(tmp_path, lazy=True)
        assert getattr(lazy, display)(match) == (
            match if display == "display_match" else match.symbolic
        )
        assert not read.called
