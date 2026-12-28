"""Failure recovery through the public lazy bundle API."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests._bundle_fixtures import _base_module, _write_json
from trishul_snmp import BundleValidationError, UnknownOidError, load_bundle
from trishul_snmp.mib import loader
from trishul_snmp.mib.models import MibModuleRecord
from trishul_snmp.mib.registry import MibRegistry, _OidIndexEntry


@pytest.fixture
def bundle_dir(tmp_path: Path) -> Path:
    files = []
    index = {}
    for arc, name in enumerate(("FIRST-MIB", "SECOND-MIB", "THIRD-MIB"), start=1):
        oid = f"1.3.6.1.4.1.99999.{arc}"
        filename = f"{name}.json"
        files.append(filename)
        payload = _base_module(module=name)
        payload["objects"] = {
            "root": {"oid": oid, "object_type": "OBJECT IDENTIFIER", "class": "objectidentifier"}
        }
        _write_json(tmp_path / filename, payload)
        index[oid] = {"module": name, "object": "root"}

    _write_json(tmp_path / "manifest.json", {"modules": files})
    _write_json(tmp_path / "oid_index.json", {"oids": index})
    return tmp_path


def test_catalog_retry_loads_failed_and_unvisited_modules(
    bundle_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    load_module = loader._load_module_json
    attempts: list[str] = []

    def fail_once(path: Path) -> MibModuleRecord:
        first_attempt = path.stem not in attempts
        attempts.append(path.stem)
        if path.stem == "SECOND-MIB" and first_attempt:
            raise OSError("temporary read failure")
        return load_module(path)

    monkeypatch.setattr(loader, "_load_module_json", fail_once)
    bundle = load_bundle(bundle_dir, lazy=True)

    with pytest.raises(OSError, match="temporary read failure"):
        _ = bundle.modules
    assert attempts == ["FIRST-MIB", "SECOND-MIB"]

    assert set(bundle.modules) == {"FIRST-MIB", "SECOND-MIB", "THIRD-MIB"}
    assert attempts == ["FIRST-MIB", "SECOND-MIB", "SECOND-MIB", "THIRD-MIB"]


def test_direct_lazy_lookup_retries_repaired_module(bundle_dir: Path) -> None:
    bundle = load_bundle(bundle_dir, lazy=True)
    path = bundle_dir / "SECOND-MIB.json"
    original = path.read_bytes()
    path.write_bytes(b"{")

    with pytest.raises(BundleValidationError, match="Invalid JSON"):
        bundle.resolve("SECOND-MIB::root")
    path.write_bytes(original)
    assert bundle.resolve("SECOND-MIB::root") == (1, 3, 6, 1, 4, 1, 99999, 2)


def test_persistent_registration_error_never_returns_partial_catalog(bundle_dir: Path) -> None:
    path = bundle_dir / "SECOND-MIB.json"
    payload = json.loads(path.read_bytes())
    payload["module"] = "FIRST-MIB"
    _write_json(path, payload)
    bundle = load_bundle(bundle_dir, lazy=True)

    for _ in range(2):
        with pytest.raises(BundleValidationError, match="Duplicate module 'FIRST-MIB'") as exc:
            _ = bundle.modules
        assert exc.value.path == path


def test_indexed_lookup_without_loader_reports_unknown_oid() -> None:
    oid = (1, 3, 6, 1)
    registry = MibRegistry(
        {},
        lazy_modules={"FIRST-MIB": Path("FIRST-MIB.json")},
        oid_index={oid: _OidIndexEntry("FIRST-MIB", "root")},
    )

    with pytest.raises(UnknownOidError, match="Unknown numeric OID"):
        registry.lookup_oid(oid)
