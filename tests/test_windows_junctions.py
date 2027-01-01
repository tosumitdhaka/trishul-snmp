"""Exercise release-tool argument handling on real Windows directory junctions."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import venv
from unittest.mock import Mock

import pytest

from scripts import run_release_gate as gate
from scripts import validate_ecosystem as ecosystem

pytestmark = pytest.mark.skipif(os.name != "nt", reason="NTFS directory junctions require Windows")


@pytest.fixture
def junction(tmp_path):
    root = tmp_path.resolve()
    target = root / "target"
    target.mkdir()
    sentinel = target / "keep.bin"
    sentinel.write_bytes(b"original\0contents")
    alias = root / "alias"
    # Fixed command/relative names; spaces or metacharacters in the temp root
    # are not interpolated into cmd.exe. Unlike symlinks, /J needs no elevation.
    subprocess.run(
        [os.environ["COMSPEC"], "/d", "/c", "mklink", "/J", "alias", "target"],
        cwd=root,
        check=True,
    )
    try:
        assert alias.lstat().st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT
        assert alias.samefile(target)
        yield alias
        assert alias.lstat().st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT
        assert alias.samefile(target)
        assert list(target.iterdir()) == [sentinel]
        assert sentinel.read_bytes() == b"original\0contents"
    finally:
        # Remove the link itself, never walk it during cleanup.
        alias.rmdir()


@pytest.mark.parametrize("descendant", [False, True], ids=["leaf", "ancestor"])
@pytest.mark.parametrize("option", ["--wheel-test-venv", "--venv-dir", "--work-dir"])
def test_release_tools_reject_junction(option, descendant, junction, monkeypatch, capsys):
    root = junction.parent
    requested = junction / "new-child" if descendant else junction
    # Even if rejection regresses, don't create a real venv or install anything.
    builder = Mock(side_effect=AssertionError("must reject before creating a venv"))
    monkeypatch.setattr(venv, "EnvBuilder", builder)
    expected = f"must not contain symlinks or junctions: {junction}"

    if option == "--wheel-test-venv":
        # Leave gate.main and its wheel smoke step intact. Bypass unrelated
        # quality/build/sdist work (including recursive pytest and network I/O).
        def set_artifact(settings, report):
            report.wheel_path = str(settings.dist_dir / "unused.whl")

        monkeypatch.setattr(gate, "_run_checked", Mock(return_value=""))
        monkeypatch.setattr(gate, "_build_distributions", set_artifact)
        monkeypatch.setattr(gate, "_check_wheel_duplicates", Mock(return_value="unused"))
        monkeypatch.setattr(gate, "_sdist_smoke_test", Mock(return_value="unused"))
        assert gate.main(["--json", "--dist-dir", str(root), option, str(requested)]) == 1
        steps = json.loads(capsys.readouterr().out)["steps"]
        assert [s["name"] for s in steps if s["status"] == "failed"] == ["wheel smoke test"]
        assert expected in next(s["detail"] for s in steps if s["name"] == "wheel smoke test")
    else:
        args = ["--mib-dir", str(root), option, str(requested)]
        if option == "--venv-dir":
            args.extend(["--work-dir", str(root / "work")])
        assert ecosystem.main(args) == 1
        assert expected in capsys.readouterr().err
    builder.assert_not_called()
