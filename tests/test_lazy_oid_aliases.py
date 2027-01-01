"""Canonical numeric metadata must not depend on which qualified alias was used."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests._bundle_fixtures import _base_module, _write_json
from trishul_snmp import BundleValidationError, load_bundle
from trishul_snmp.mib import loader

OID = "1.3.6.1.4.1.99999.7"


def write_aliases(
    path: Path,
    *,
    first_type: str = "OBJECT IDENTIFIER",
    indexed: str = "Z-MIB",
) -> None:
    for module, kind, oid in [
        ("A-MIB", first_type, OID),
        ("Z-MIB", "OBJECT-TYPE", OID),
        ("UNRELATED-MIB", "OBJECT-TYPE", "1.3.6.1.4.1.99999.8"),
    ]:
        payload = _base_module(module=module)
        payload["objects"] = {
            "alias": {
                "oid": oid,
                "object_type": kind,
                "class": "object",
                "nodetype": "scalar" if kind == "OBJECT-TYPE" else None,
                "units": module,
            },
        }
        _write_json(path / f"{module}.json", payload)
    _write_json(
        path / "manifest.json", {"modules": ["Z-MIB.json", "A-MIB.json", "UNRELATED-MIB.json"]}
    )
    _write_json(path / "oid_index.json", {"oids": {OID: {"module": indexed, "object": "alias"}}})


def test_empty_index_keeps_duplicate_only_catalog_lazy_and_retryable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_aliases(tmp_path)
    _write_json(tmp_path / "manifest.json", {"modules": ["A-MIB.json", "Z-MIB.json"]})
    _write_json(tmp_path / "oid_index.json", {"oids": {}})
    expected = load_bundle(tmp_path).lookup(OID)
    owner = tmp_path / "Z-MIB.json"
    original = owner.read_bytes()
    owner.write_bytes(b"{")
    reads = []
    load = loader._load_module_json

    def record(path):
        reads.append(path.name)
        return load(path)

    monkeypatch.setattr(loader, "_load_module_json", record)
    lazy = load_bundle(tmp_path, lazy=True)
    assert not reads
    assert [n.name for n in lazy.search("", module="A-MIB")] == ["alias"]
    assert reads == ["A-MIB.json"]
    with pytest.raises(BundleValidationError, match="Invalid JSON"):
        lazy.lookup(OID)
    owner.write_bytes(original)
    assert lazy.lookup(OID) == expected
    assert reads == ["A-MIB.json", "Z-MIB.json", "Z-MIB.json"]

    # The absence of an index still selects the eager fallback.
    reads.clear()
    (tmp_path / "oid_index.json").unlink()
    load_bundle(tmp_path, lazy=True)
    assert reads == ["A-MIB.json", "Z-MIB.json"]


@pytest.mark.parametrize(
    ("kind", "winner"),
    [("OBJECT IDENTIFIER", "Z-MIB"), ("OBJECT-TYPE", "A-MIB"), ("NOTIFICATION-TYPE", "A-MIB")],
)
@pytest.mark.parametrize("order", [("A-MIB", "Z-MIB"), ("Z-MIB", "A-MIB")])
def test_qualified_alias_order_keeps_eager_numeric_winner(
    tmp_path: Path, kind: str, winner: str, order: tuple[str, str]
) -> None:
    write_aliases(tmp_path, first_type=kind, indexed=winner)
    eager = load_bundle(tmp_path)
    lazy = load_bundle(tmp_path, lazy=True)

    for module in order:
        alias = lazy.resolve_node(module, "alias")
        assert alias is not None and alias.module == module and alias.units == module
        assert lazy.translate(f"{module}::alias.3.0") == f"{OID}.3.0"
        # Prefix lookup must find the winner even before a prior exact hit.
        for suffix in (".3.0", ""):
            target = OID + suffix
            assert lazy.lookup(target) == eager.lookup(target)
            assert lazy.translate(target) == f"{winner}::alias{suffix}"
            metadata = lazy.lookup_metadata(target)
            assert metadata == eager.lookup_metadata(target)
            assert metadata is not None and metadata.units == winner


@pytest.mark.parametrize("order", [("A-MIB", "Z-MIB"), ("Z-MIB", "A-MIB")])
@pytest.mark.parametrize("suffix", ["", ".8"])
def test_structural_hint_finds_higher_ranked_owner(
    tmp_path: Path, order: tuple[str, str], suffix: str
) -> None:
    write_aliases(tmp_path, indexed="A-MIB")
    eager = load_bundle(tmp_path)
    lazy = load_bundle(tmp_path, lazy=True)
    for module in order:
        assert lazy.translate(f"{module}::alias") == OID
        assert lazy.lookup(OID + suffix) == eager.lookup(OID + suffix)
        assert lazy.translate(OID + suffix) == f"Z-MIB::alias{suffix}"
        assert lazy.lookup_metadata(OID + suffix) == eager.lookup_metadata(OID + suffix)


@pytest.mark.parametrize("preload", ["B-MIB", "Z-MIB"])
@pytest.mark.parametrize("suffix", ["", ".7"])
def test_structural_hint_does_not_trust_a_preloaded_owner(
    tmp_path: Path, preload: str, suffix: str
) -> None:
    for name in ("STRUCT-MIB", "B-MIB", "Z-MIB"):
        structural = name == "STRUCT-MIB"
        payload = _base_module(module=name)
        payload["objects"] = {
            "x": {
                "oid": OID,
                "object_type": "OBJECT IDENTIFIER" if structural else "OBJECT-TYPE",
                "class": "objectidentifier" if structural else "objecttype",
                "nodetype": None if structural else "scalar",
                "units": name,
            }
        }
        _write_json(tmp_path / f"{name}.json", payload)
    _write_json(
        tmp_path / "manifest.json", {"modules": ["Z-MIB.json", "STRUCT-MIB.json", "B-MIB.json"]}
    )
    _write_json(
        tmp_path / "oid_index.json", {"oids": {OID: {"module": "STRUCT-MIB", "object": "x"}}}
    )
    eager = load_bundle(tmp_path)
    lazy = load_bundle(tmp_path, lazy=True)

    assert lazy.translate(f"{preload}::x") == OID
    assert lazy.lookup(OID + suffix) == eager.lookup(OID + suffix)
    assert lazy.translate(OID + suffix) == f"B-MIB::x{suffix}"
    assert lazy.lookup_metadata(OID + suffix) == eager.lookup_metadata(OID + suffix)


@pytest.mark.parametrize(
    ("kind", "winner"), [("OBJECT IDENTIFIER", "Z-MIB"), ("OBJECT-TYPE", "A-MIB")]
)
@pytest.mark.parametrize("order", [("A-MIB", "Z-MIB"), ("Z-MIB", "A-MIB")])
@pytest.mark.parametrize("suffix", ["", ".8"])
def test_loaded_alias_omitted_from_index_uses_eager_owner(
    tmp_path: Path, kind: str, winner: str, order: tuple[str, str], suffix: str
) -> None:
    write_aliases(tmp_path, first_type=kind)
    # Producer-style sidecar: skip the duplicate OID; retain an unrelated unique OID.
    _write_json(
        tmp_path / "oid_index.json",
        {"oids": {"1.3.6.1.4.1.99999.8": {"module": "UNRELATED-MIB", "object": "alias"}}},
    )
    eager = load_bundle(tmp_path)
    lazy = load_bundle(tmp_path, lazy=True)
    for module in order:
        assert lazy.resolve_node(module, "alias") == eager.resolve_node(module, "alias")
        assert lazy.lookup(OID + suffix) == eager.lookup(OID + suffix)
        assert lazy.translate(OID + suffix) == f"{winner}::alias{suffix}"
        assert lazy.lookup_metadata(OID + suffix) == eager.lookup_metadata(OID + suffix)


@pytest.mark.parametrize("nodetype", ["table", "row", None])
@pytest.mark.parametrize("preload", [None, "A-MIB", "Z-MIB"])
@pytest.mark.parametrize("suffix", ["", ".8"])
def test_indexed_nonterminal_ancestor_does_not_hide_omitted_child(
    tmp_path: Path, nodetype: str | None, preload: str | None, suffix: str
) -> None:
    write_aliases(tmp_path)
    parent_oid = OID.rpartition(".")[0]
    parent = _base_module(module="PARENT-MIB")
    parent["objects"] = {
        "parent": {
            "oid": parent_oid,
            "object_type": "OBJECT-TYPE",
            "class": "object",
            "nodetype": nodetype,
        }
    }
    _write_json(tmp_path / "PARENT-MIB.json", parent)
    _write_json(
        tmp_path / "manifest.json", {"modules": ["PARENT-MIB.json", "A-MIB.json", "Z-MIB.json"]}
    )
    _write_json(
        tmp_path / "oid_index.json",
        {"oids": {parent_oid: {"module": "PARENT-MIB", "object": "parent"}}},
    )
    eager = load_bundle(tmp_path)
    lazy = load_bundle(tmp_path, lazy=True)
    if preload is not None:
        assert lazy.resolve_node(preload, "alias") == eager.resolve_node(preload, "alias")
    assert lazy.lookup(OID + suffix) == eager.lookup(OID + suffix)
    assert lazy.translate(OID + suffix) == f"Z-MIB::alias{suffix}"


@pytest.mark.parametrize(
    ("module", "symbol"),
    [("UNRELATED-MIB", "alias"), ("A-MIB", "missing"), ("MISSING-MIB", "alias")],
)
def test_stale_longer_hint_uses_real_ancestor(tmp_path: Path, module: str, symbol: str) -> None:
    write_aliases(tmp_path)
    _write_json(
        tmp_path / "oid_index.json",
        {"oids": {OID + ".12": {"module": module, "object": symbol}}},
    )
    eager = load_bundle(tmp_path)
    lazy = load_bundle(tmp_path, lazy=True)
    for target in (OID + ".12.9", OID + ".12"):
        assert lazy.lookup(target) == eager.lookup(target)
        assert lazy.lookup(target).module == "Z-MIB"
        assert lazy.translate(target) == eager.translate(target)


def test_prefix_lookup_retries_failed_candidate_with_alias_already_loaded(tmp_path: Path) -> None:
    write_aliases(tmp_path)
    lazy = load_bundle(tmp_path, lazy=True)
    assert lazy.translate("A-MIB::alias") == OID
    path = tmp_path / "Z-MIB.json"
    saved = path.read_bytes()
    path.write_bytes(b"{")
    with pytest.raises(BundleValidationError, match="Invalid JSON"):
        lazy.lookup(OID + ".0")
    path.write_bytes(saved)
    assert lazy.translate(OID + ".0") == "Z-MIB::alias.0"
