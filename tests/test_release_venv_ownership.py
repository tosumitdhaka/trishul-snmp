"""Offline regression checks for virtualenv destination ownership in the release tools."""

import io
import json
import shutil
import subprocess
import tempfile
import unittest
import venv
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from scripts import run_release_gate as gate
from scripts import validate_ecosystem as ecosystem


def test_ecosystem_worker_and_launchers_ignore_caller_import_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", str(ecosystem.REPO_ROOT))
    monkeypatch.setenv("PYTHONHOME", str(tmp_path))
    monkeypatch.setenv("PIP_NO_INDEX", "1")
    with (
        patch.object(venv, "EnvBuilder"),
        patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run,
    ):
        assert ecosystem.main(["--mib-dir", str(tmp_path)]) == 0
        worker = run.call_args.args[0]
        assert worker[1:4] == ["-I", str(ecosystem.SCRIPT_PATH), "--worker-config"]
        ecosystem._run_checked(["tsnmp", "version"], cwd=tmp_path)
        for call in run.call_args_list:
            env = call.kwargs["env"]
            assert "PYTHONPATH" not in env
            assert "PYTHONHOME" not in env
            assert env["PIP_NO_INDEX"] == "1"


class TestReleaseVenvOwnership(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        # Keep every directory these tests create under the test's private root.
        temp_root = patch.object(tempfile, "tempdir", str(self.root))
        temp_root.start()
        self.addCleanup(temp_root.stop)

    def wheel(self, *args: str) -> str:
        def fake_build(settings: gate.Settings, report: gate.ReleaseGateReport) -> str:
            report.wheel_path = str(settings.dist_dir / "unused.whl")
            return "mock build"

        def fake_command(
            command: list[str], *, installed=False
        ) -> subprocess.CompletedProcess[str]:
            if installed and command[-1].endswith(".whl"):
                raise RuntimeError("mock install failure")
            return subprocess.CompletedProcess(command, 0, stdout="")

        output = io.StringIO()
        with (
            patch.object(gate, "_read_project_version", return_value="0.0"),
            patch.object(gate, "_build_distributions", fake_build),
            patch.object(gate, "_check_wheel_duplicates", return_value="mock check"),
            patch.object(gate, "_run_checked", fake_command),
            redirect_stdout(output),
        ):
            assert gate.main(["--json", *args]) == 1
        return str(json.loads(output.getvalue())["steps"][-1]["detail"])

    def ecosystem(self, *args: str) -> tuple[int, str]:
        output = io.StringIO()
        with (
            patch.object(ecosystem, "_install_packages"),
            patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)),
            redirect_stderr(output),
        ):
            code = ecosystem.main(["--mib-dir", str(self.root), *args])
        return code, output.getvalue()

    def test_populated_destinations_are_not_touched(self) -> None:
        destination = self.root / "workspace"
        destination.mkdir()
        sentinel = destination / "sentinel.txt"
        sentinel.write_text("keep", encoding="utf-8")
        with patch.object(shutil, "rmtree") as remove, patch.object(venv, "EnvBuilder") as build:
            detail = self.wheel("--wheel-test-venv", str(destination))
            code, error = self.ecosystem(
                "--work-dir", str(self.root), "--venv-dir", str(destination)
            )
            assert "new or empty directory" in detail
            assert code == 1
            assert "new or empty directory" in error
            remove.assert_not_called()
            build.assert_not_called()
        assert sentinel.read_text(encoding="utf-8") == "keep"

    def test_populated_default_venv_in_caller_work_dir_is_not_touched(self) -> None:
        destination = self.root / "venv"
        destination.mkdir()
        sentinel = destination / "sentinel"
        sentinel.touch()
        with patch.object(shutil, "rmtree") as remove, patch.object(venv, "EnvBuilder") as build:
            code, error = self.ecosystem("--work-dir", str(self.root))
            assert code == 1
            assert "new or empty directory" in error
            remove.assert_not_called()
            build.assert_not_called()
        assert sentinel.is_file()
        assert not (self.root / "worker-config.json").exists()

    def test_fresh_explicit_venvs_are_retained(self) -> None:
        wheel = self.root / "wheel"
        validator = self.root / "validator"
        validator.mkdir()  # A pre-existing empty directory is also usable.
        with patch.object(venv.EnvBuilder, "_setup_pip"):
            assert "mock install failure" in self.wheel("--wheel-test-venv", str(wheel))
            code, _ = self.ecosystem("--work-dir", str(self.root), "--venv-dir", str(validator))
            assert code == 0
        for destination in (wheel, validator):
            assert (destination / "pyvenv.cfg").is_file()

    def test_validator_preserves_existing_outputs_before_install(self) -> None:
        for name in ("worker-config.json", "compile-plain", "compile-manifest", "compile-full"):
            work = self.root / f"work-{name}"
            output = work / name
            sentinel = output if name.endswith(".json") else output / "keep"
            sentinel.parent.mkdir(parents=True)
            sentinel.write_text("original", encoding="utf-8")
            with self.subTest(name=name), patch.object(venv, "EnvBuilder") as build:
                code, error = self.ecosystem("--work-dir", str(work))
                assert code == 1
                assert "output already exists" in error
                build.assert_not_called()
                assert sentinel.read_text(encoding="utf-8") == "original"

    def test_validator_rejects_venv_nested_in_output(self) -> None:
        target = self.root / "compile-full" / "venv"
        with patch.object(venv, "EnvBuilder") as build:
            code, error = self.ecosystem("--work-dir", str(self.root), "--venv-dir", str(target))
            assert code == 1
            assert "overlaps validation output" in error
            build.assert_not_called()
        assert not list(self.root.iterdir())

    def test_worker_never_replaces_a_late_output_collision(self) -> None:
        target = self.root / "compile-full"
        target.mkdir()
        sentinel = target / "keep"
        sentinel.touch()
        with pytest.raises(FileExistsError):
            ecosystem._compile_bundle(Mock(), target)
        assert sentinel.exists()

    def test_owned_temporary_directories_are_cleaned(self) -> None:
        with patch.object(venv.EnvBuilder, "_setup_pip"):
            assert "mock install failure" in self.wheel()
            assert not list(self.root.iterdir())
            code, _ = self.ecosystem()
            assert code == 0
            assert not list(self.root.iterdir())

    def make_symlink(self, alias: Path, target: Path) -> None:
        try:
            alias.symlink_to(target, target_is_directory=True)
        except (NotImplementedError, OSError) as exc:
            self.skipTest(f"directory symlinks unavailable: {exc}")

    def assert_unsafe_paths_rejected(self, path: Path, detail: str) -> None:
        with patch.object(shutil, "rmtree") as remove, patch.object(venv, "EnvBuilder") as build:
            assert detail in self.wheel("--wheel-test-venv", str(path))
            code, error = self.ecosystem("--work-dir", str(self.root), "--venv-dir", str(path))
            assert code == 1
            assert detail in error
            code, error = self.ecosystem("--work-dir", str(path))
            assert code == 1
            assert detail in error
            remove.assert_not_called()
            build.assert_not_called()

    def test_rejects_symlinked_paths_before_any_writes(self) -> None:
        target = self.root / "caller-data"
        target.mkdir()
        alias = self.root / "alias"
        self.make_symlink(alias, target)
        for path in (alias, alias / "new-child"):
            with self.subTest(path=path):
                self.assert_unsafe_paths_rejected(path, "must not contain symlinks")
        assert alias.is_symlink()
        assert not list(target.iterdir())

    def test_rejects_parent_traversal_before_normalization(self) -> None:
        intermediate = self.root / "intermediate"
        intermediate.mkdir()
        destination = self.root / "would-create"
        self.assert_unsafe_paths_rejected(
            intermediate / ".." / destination.name, "must not contain '..'"
        )
        assert list(self.root.iterdir()) == [intermediate]
        assert not list(intermediate.iterdir())

    def test_owned_temporary_paths_accept_aliased_system_temp(self) -> None:
        target = self.root / "system-temp"
        target.mkdir()
        sentinel = target / "sentinel"
        sentinel.touch()
        alias = self.root / "alias"
        self.make_symlink(alias, target)
        with (
            patch.object(tempfile, "tempdir", str(alias)),
            patch.object(venv.EnvBuilder, "_setup_pip"),
        ):
            assert "mock install failure" in self.wheel()
            code, _ = self.ecosystem()
            assert code == 0
        assert alias.is_symlink()
        assert list(target.iterdir()) == [sentinel]
