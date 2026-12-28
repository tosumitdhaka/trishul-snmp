"""Canonical numeric metadata must not depend on which qualified alias was used."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests._bundle_fixtures import _base_module, _write_json
from trishul_snmp import BundleValidationError, load_bundle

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
            "alias": {"oid": oid, "object_type": kind, "class": "object", "units": module},
        }
        _write_json(path / f"{module}.json", payload)
    _write_json(
        path / "manifest.json", {"modules": ["Z-MIB.json", "A-MIB.json", "UNRELATED-MIB.json"]}
    )
    _write_json(path / "oid_index.json", {"oids": {OID: {"module": indexed, "object": "alias"}}})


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
    # Neither resolving an alias nor choosing its canonical numeric owner needs this file.
    (tmp_path / "UNRELATED-MIB.json").write_bytes(b"{")

    for module in order:
        alias = lazy.resolve_node(module, "alias")
        assert alias is not None and alias.module == module and alias.units == module
        assert lazy.translate(f"{module}::alias.3.0") == f"{OID}.3.0"
        # A prefix lookup must work before an exact lookup has pulled in the winner.
        for suffix in (".3.0", ""):
            target = OID + suffix
            assert lazy.lookup(target) == eager.lookup(target)
            assert lazy.translate(target) == f"{winner}::alias{suffix}"
            metadata = lazy.lookup_metadata(target)
            assert metadata == eager.lookup_metadata(target)
            assert metadata is not None and metadata.units == winner


def test_sidecar_does_not_override_higher_ranked_loaded_alias(tmp_path: Path) -> None:
    write_aliases(tmp_path, indexed="A-MIB")
    eager = load_bundle(tmp_path)
    lazy = load_bundle(tmp_path, lazy=True)
    assert lazy.translate("Z-MIB::alias") == OID
    assert lazy.lookup(OID + ".8") == eager.lookup(OID + ".8")
    assert lazy.translate(OID) == "Z-MIB::alias"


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
