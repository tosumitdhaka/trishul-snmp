"""Offline regression tests for fresh build selection and installed-package provenance."""

import io
import json
import subprocess
import sys
import tarfile
import venv
import zipfile
from pathlib import Path

import pytest

from scripts import run_release_gate as gate

VERSION = "1.2.3"
WHEEL = f"trishul_snmp-{VERSION}-py3-none-any.whl"
SDIST = f"trishul_snmp-{VERSION}.tar.gz"
INFO = f"trishul_snmp-{VERSION}.dist-info"
PACKAGE = "trishul_snmp/__init__.py"
MODULE = (
    f'__version__ = "{VERSION}"\n'
    "UsmLocalEngine = V2cManager = V3Manager = V3Notifier = load_bundle = object()\n"
)


def test_gate_uses_only_this_builds_artifacts(tmp_path, monkeypatch, capsys):
    dist = tmp_path / "custom output"
    dist.mkdir()
    for name in (WHEEL, SDIST):
        (dist / name).write_bytes(b"caller-owned stale file")
    stages = []

    def run(command):
        if command[1:4] == ["-m", "hatch", "build"]:
            stage = Path(command[4])
            assert stage.parent == dist
            assert stage.is_dir() and not list(stage.iterdir())
            stages.append(stage)
            with zipfile.ZipFile(stage / WHEEL, "w") as archive:
                archive.writestr("fresh", str(len(stages)))
            if len(stages) < 3:
                (stage / SDIST).write_text(str(len(stages)), encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, stdout="")

    def wheel_smoke(settings, report):
        with zipfile.ZipFile(report.wheel_path) as archive:
            assert archive.read("fresh") == str(len(stages)).encode()

    def sdist_smoke(settings, report):
        assert Path(report.sdist_path).read_text(encoding="utf-8") == str(len(stages))

    monkeypatch.setattr(gate, "_read_project_version", lambda _path: VERSION)
    monkeypatch.setattr(gate, "_run_checked", run)
    monkeypatch.setattr(gate, "_wheel_smoke_test", wheel_smoke)
    monkeypatch.setattr(gate, "_sdist_smoke_test", sdist_smoke)
    for exit_code in (0, 0, 1):
        assert gate.main(["--dist-dir", str(dist), "--json"]) == exit_code
        report = json.loads(capsys.readouterr().out)
        if exit_code:
            assert report["wheel_path"] is report["sdist_path"] is None
            assert any("Fresh artifact was not found" in step["detail"] for step in report["steps"])
        else:
            assert Path(report["wheel_path"]).parent == Path(report["sdist_path"]).parent
            assert Path(report["wheel_path"]).parent == stages[-1]
    assert len(set(stages)) == 3
    assert all((dist / name).read_bytes() == b"caller-owned stale file" for name in (WHEEL, SDIST))


def _incomplete_wheel(*, include_package):
    wheel = io.BytesIO()
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(
            f"{INFO}/METADATA", f"Metadata-Version: 2.1\nName: trishul-snmp\nVersion: {VERSION}\n"
        )
        archive.writestr(
            f"{INFO}/WHEEL", "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
        )
        if include_package:
            archive.writestr(PACKAGE, MODULE)
            archive.writestr(
                f"{INFO}/entry_points.txt",
                "[console_scripts]\ntsnmp = trishul_snmp.cli.main:run\n"
                "trishul-snmp = trishul_snmp.cli.main:run\n",
            )
        records = [*archive.namelist(), f"{INFO}/RECORD"]
        archive.writestr(f"{INFO}/RECORD", "".join(f"{name},,\n" for name in records))
    return wheel.getvalue()


def make_broken_sdist(path):
    # A valid, installable sdist whose self-contained PEP 517 backend returns
    # a metadata-only wheel. It needs no index, build dependencies or compiler.
    backend = (
        "import shutil\nfrom pathlib import Path\n"
        "def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):\n"
        f"    shutil.copyfile({WHEEL!r}, Path(wheel_directory) / {WHEEL!r})\n"
        f"    return {WHEEL!r}\n"
    )
    pyproject = '[build-system]\nrequires = []\nbuild-backend = "backend"\nbackend-path = ["."]\n'
    with tarfile.open(path, "w:gz") as archive:
        for name, data in (
            ("pyproject.toml", pyproject.encode()),
            ("backend.py", backend.encode()),
            (WHEEL, _incomplete_wheel(include_package=False)),
        ):
            info = tarfile.TarInfo(f"trishul_snmp-{VERSION}/{name}")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))


def test_sdist_missing_package_fails_despite_healthy_checkout(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    (checkout / PACKAGE).parent.mkdir(parents=True)
    (checkout / PACKAGE).write_text(MODULE, encoding="utf-8")
    monkeypatch.setattr(gate, "REPO_ROOT", checkout)
    monkeypatch.setenv("PYTHONPATH", str(checkout))
    monkeypatch.setenv("PIP_NO_INDEX", "1")
    monkeypatch.setenv("PIP_DISABLE_PIP_VERSION_CHECK", "1")
    # The old non-isolated check succeeds from this checkout.
    probe = gate._run_checked(
        [sys.executable, "-c", "import trishul_snmp; print(trishul_snmp.__version__)"]
    )
    assert probe.stdout.strip() == VERSION
    sdist = tmp_path / SDIST
    make_broken_sdist(sdist)
    report = gate.ReleaseGateReport(sys.executable, VERSION, sdist_path=str(sdist))
    settings = gate.Settings(
        Path(sys.executable), VERSION, tmp_path, None, False, None, 161, "", False
    )
    with pytest.raises(subprocess.CalledProcessError) as failed:
        gate._sdist_smoke_test(settings, report)
    assert "--verify-installed-version" in failed.value.cmd
    assert "No module named 'trishul_snmp'" in failed.value.stderr


def test_missing_cli_fails_despite_checkout_on_pythonpath(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    cli = checkout / "trishul_snmp" / "cli"
    cli.mkdir(parents=True)
    (checkout / PACKAGE).write_text(MODULE, encoding="utf-8")
    (cli / "main.py").write_text(f"def run(): print('{VERSION}')\n", encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(checkout))
    monkeypatch.setenv("PIP_NO_INDEX", "1")
    monkeypatch.setenv("PIP_DISABLE_PIP_VERSION_CHECK", "1")
    wheel = tmp_path / WHEEL
    wheel.write_bytes(_incomplete_wheel(include_package=True))
    report = gate.ReleaseGateReport(sys.executable, VERSION, wheel_path=str(wheel))
    settings = gate.Settings(
        Path(sys.executable), VERSION, tmp_path, None, False, None, 161, "", False
    )
    with pytest.raises(subprocess.CalledProcessError) as failed:
        gate._wheel_smoke_test(settings, report)
    assert failed.value.cmd[-1] == "version"
    assert "trishul_snmp.cli" in failed.value.stderr


def test_installed_commands_use_clean_environment_and_upgrade_pip(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", str(gate.REPO_ROOT))
    monkeypatch.setenv("PYTHONHOME", str(gate.REPO_ROOT))
    commands = []

    def run(command, *, cwd, env, **kwargs):
        assert not cwd.is_relative_to(gate.REPO_ROOT)
        assert "PYTHONPATH" not in env and "PYTHONHOME" not in env
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, stdout=VERSION)

    monkeypatch.setattr(subprocess, "run", run)
    gate._install_and_check(tmp_path, tmp_path / SDIST, VERSION)
    pip = ["-I", "-m", "pip", "install", "--no-cache-dir"]
    assert commands[0][1:] == [*pip, "--upgrade", "pip"]
    assert commands[1][1:] == [*pip, str(tmp_path / SDIST)]
    assert "--verify-installed-version" in commands[2]
    assert [Path(cmd[0]).stem for cmd in commands[3:]] == ["tsnmp", "trishul-snmp"]


def test_install_probe_checks_module_metadata_and_origin(tmp_path):
    # Use a real isolated interpreter with a minimal installed-distribution layout.
    env = tmp_path / "env"
    venv.EnvBuilder(with_pip=False).create(env)
    python = env / gate._bin_dir_name() / gate._python_name()
    site_dir = Path(
        gate._run_checked(
            [str(python), "-I", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"]
        ).stdout.strip()
    )
    module = site_dir / PACKAGE
    module.parent.mkdir()
    module.write_text(MODULE, encoding="utf-8")
    info = site_dir / INFO
    info.mkdir()
    record = info / "RECORD"
    record.write_text(f"{PACKAGE},,\n", encoding="utf-8")
    metadata = info / "METADATA"
    metadata.write_text(f"Name: trishul-snmp\nVersion: {VERSION}\n", encoding="utf-8")
    assert str(module.resolve()) in gate._check_install(python, VERSION)

    metadata.write_text("Name: trishul-snmp\nVersion: 9\n", encoding="utf-8")
    with pytest.raises(subprocess.CalledProcessError) as wrong_version:
        gate._check_install(python, VERSION)
    assert f"module={VERSION}, distribution=9" in wrong_version.value.stderr

    record.write_text(f"{INFO}/METADATA,,\n", encoding="utf-8")
    with pytest.raises(subprocess.CalledProcessError) as wrong_origin:
        gate._check_install(python, VERSION)
    assert "does not belong to the installed distribution" in wrong_origin.value.stderr
