"""Tests for PEP 562 lazy top-level imports and fast CLI startup."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

import trishul_snmp

_FORBIDDEN_ON_TOP_LEVEL_IMPORT = (
    "asyncio",
    "trishul_snmp.manager",
    "trishul_snmp.notify",
    "trishul_snmp.responder",
    "trishul_snmp.mib",
    "trishul_snmp.security",
)

_FORBIDDEN_ON_CLI_IMPORT = (
    "asyncio",
    "pathlib",
    "trishul_snmp.manager",
    "trishul_snmp.notify",
    "trishul_snmp.responder",
    "trishul_snmp.mib",
    "trishul_snmp.security",
    "trishul_snmp.cli.output",
    "trishul_snmp.cli.security",
    "trishul_snmp.cli.values",
)


def _loaded_modules_after(code: str) -> list[str]:
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            f"{code}\nimport json, sys\nprint(json.dumps(sorted(sys.modules)))",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(proc.stdout)


def test_import_trishul_snmp_stays_lazy() -> None:
    loaded = set(_loaded_modules_after("import trishul_snmp"))
    for forbidden in _FORBIDDEN_ON_TOP_LEVEL_IMPORT:
        assert forbidden not in loaded, (
            f"{forbidden!r} was eagerly imported by `import trishul_snmp`"
        )


def test_cli_main_import_and_version_stay_lazy() -> None:
    loaded = set(_loaded_modules_after("from trishul_snmp.cli.main import main"))
    for forbidden in _FORBIDDEN_ON_CLI_IMPORT:
        assert forbidden not in loaded, (
            f"{forbidden!r} was eagerly imported by `from trishul_snmp.cli.main import main`"
        )


def test_cli_version_fast_path_and_help_both_work() -> None:
    version_proc = subprocess.run(
        [sys.executable, "-m", "trishul_snmp", "version"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert version_proc.stdout.strip() == trishul_snmp.__version__

    help_proc = subprocess.run(
        [sys.executable, "-m", "trishul_snmp", "version", "--help"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "usage:" in help_proc.stdout
    assert "version" in help_proc.stdout


def test_all_exports_resolve_and_appear_in_dir() -> None:
    exported_dir = set(dir(trishul_snmp))
    for name in trishul_snmp.__all__:
        assert name in exported_dir, f"{name!r} missing from dir(trishul_snmp)"
        value = getattr(trishul_snmp, name)
        assert value is not None
        # Subsequent lookup should be cached in module globals (O(1) dict hit).
        assert trishul_snmp.__dict__[name] is value


def test_unknown_top_level_attribute_raises_attribute_error() -> None:
    with pytest.raises(
        AttributeError, match="module 'trishul_snmp' has no attribute 'does_not_exist'"
    ):
        _ = trishul_snmp.does_not_exist


def test_unknown_cli_main_attribute_raises_attribute_error() -> None:
    from trishul_snmp.cli import main as cli_main

    with pytest.raises(
        AttributeError,
        match="module 'trishul_snmp.cli.main' has no attribute 'does_not_exist'",
    ):
        _ = cli_main.does_not_exist
