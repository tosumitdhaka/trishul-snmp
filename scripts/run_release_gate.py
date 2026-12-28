#!/usr/bin/env python3
"""Run the local release gate for trishul-snmp."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import venv
import zipfile
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]


class ReleaseGateError(RuntimeError):
    """Raised when a release-gate step fails."""


@dataclass(slots=True)
class StepResult:
    name: str
    status: str
    detail: str
    duration_ms: float


@dataclass(slots=True)
class ReleaseGateReport:
    tool_python: str
    project_version: str
    wheel_path: str | None = None
    wheel_test_venv: str | None = None
    steps: list[StepResult] = field(default_factory=list)

    @property
    def failed(self) -> bool:
        return any(step.status == "failed" for step in self.steps)


@dataclass(frozen=True, slots=True)
class Settings:
    tool_python: Path
    project_version: str
    dist_dir: Path
    wheel_test_venv: Path | None
    keep_wheel_test_venv: bool
    smoke_host: str | None
    smoke_port: int
    smoke_community: str
    json_output: bool


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run the local release gate: ruff, mypy, pytest, coverage, "
            "wheel build, base-wheel smoke test, and temporary venv cleanup."
        )
    )
    parser.add_argument(
        "--python",
        type=Path,
        help=(
            "Python interpreter used for ruff/mypy/pytest/hatch. "
            "Defaults to .venv/bin/python when present, otherwise the current interpreter."
        ),
    )
    parser.add_argument(
        "--dist-dir",
        type=Path,
        default=REPO_ROOT / "dist",
        help="Directory containing built distributions (default: ./dist)",
    )
    parser.add_argument(
        "--wheel-test-venv",
        type=Path,
        help=(
            "New or empty directory for the wheel smoke-test venv; "
            "no symlinks, junctions, or '..' in the path. "
            "If omitted, a temporary venv is created and cleaned up automatically."
        ),
    )
    parser.add_argument(
        "--keep-wheel-test-venv",
        action="store_true",
        help="Keep the temporary wheel-test venv instead of cleaning it up",
    )
    parser.add_argument(
        "--smoke-host",
        help=(
            "Optional live SNMP host for a post-install tsnmp smoke test using 1.3.6.1.2.1.1.3.0."
        ),
    )
    parser.add_argument(
        "--smoke-port",
        type=int,
        default=161,
        help="UDP port for the optional live smoke test (default: 161)",
    )
    parser.add_argument(
        "--smoke-community",
        default="public",
        help="Community for the optional live smoke test (default: public)",
    )
    parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Emit the final release-gate report as JSON",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.smoke_port <= 0:
        parser.error("--smoke-port must be > 0")

    settings = Settings(
        tool_python=_resolve_tool_python(args.python),
        project_version=_read_project_version(REPO_ROOT / "pyproject.toml"),
        dist_dir=args.dist_dir.expanduser().resolve(),
        wheel_test_venv=args.wheel_test_venv,
        keep_wheel_test_venv=args.keep_wheel_test_venv,
        smoke_host=args.smoke_host,
        smoke_port=args.smoke_port,
        smoke_community=args.smoke_community,
        json_output=args.json_output,
    )
    report = _run_release_gate(settings)
    if settings.json_output:
        print(json.dumps(asdict(report), indent=2))
    else:
        print(_render_report(report))
    return 1 if report.failed else 0


def _run_release_gate(settings: Settings) -> ReleaseGateReport:
    report = ReleaseGateReport(
        tool_python=str(settings.tool_python),
        project_version=settings.project_version,
    )

    _record_step(
        report,
        "ruff check",
        lambda: _run_checked(
            [
                str(settings.tool_python),
                "-m",
                "ruff",
                "check",
                "trishul_snmp",
                "tests",
                "scripts",
            ]
        ),
    )
    _record_step(
        report,
        "ruff format --check",
        lambda: _run_checked(
            [
                str(settings.tool_python),
                "-m",
                "ruff",
                "format",
                "trishul_snmp",
                "tests",
                "scripts",
                "--check",
            ]
        ),
    )
    _record_step(
        report,
        "mypy",
        lambda: _run_checked([str(settings.tool_python), "-m", "mypy", "trishul_snmp", "scripts"]),
    )
    _record_step(
        report,
        "pytest",
        lambda: _run_checked([str(settings.tool_python), "-m", "pytest", "-q"]),
    )
    _record_step(
        report,
        "pytest coverage",
        lambda: _run_checked(
            [
                str(settings.tool_python),
                "-m",
                "pytest",
                "--cov=trishul_snmp",
                "--cov-report=term-missing:skip-covered",
                "--cov-fail-under=95",
                "-q",
            ]
        ),
    )
    _record_step(
        report,
        "build distributions",
        lambda: _build_distributions(settings, report),
    )
    _record_step(
        report,
        "wheel duplicate check",
        lambda: _check_wheel_duplicates(report),
    )
    _record_step(
        report,
        "wheel smoke test",
        lambda: _wheel_smoke_test(settings, report),
    )
    return report


def _record_step(report: ReleaseGateReport, name: str, action: Any) -> None:
    started = time.perf_counter_ns()
    try:
        detail = str(action())
    except Exception as exc:
        status = "failed"
        detail = _format_exception(exc)
    else:
        status = "passed"
    duration_ms = (time.perf_counter_ns() - started) / 1_000_000
    report.steps.append(
        StepResult(name=name, status=status, detail=detail, duration_ms=duration_ms)
    )


def _resolve_tool_python(requested: Path | None) -> Path:
    if requested is not None:
        return _abspath_no_resolve(requested.expanduser())
    venv_python = REPO_ROOT / ".venv" / _bin_dir_name() / _python_name()
    if venv_python.exists():
        return _abspath_no_resolve(venv_python)
    return _abspath_no_resolve(Path(sys.executable))


def _read_project_version(pyproject_path: Path) -> str:
    text = pyproject_path.read_text(encoding="utf-8")
    match = re.search(r'^version = "([^"]+)"$', text, flags=re.MULTILINE)
    if match is not None:
        return match.group(1)
    init_path = pyproject_path.parent / "trishul_snmp" / "__init__.py"
    init_text = init_path.read_text(encoding="utf-8")
    init_match = re.search(r'^__version__ = "([^"]+)"$', init_text, flags=re.MULTILINE)
    if init_match is None:
        raise ReleaseGateError(f"Could not find version in {pyproject_path} or {init_path}")
    return init_match.group(1)


def _build_distributions(settings: Settings, report: ReleaseGateReport) -> str:
    _run_checked([str(settings.tool_python), "-m", "hatch", "build"])
    wheel_path = settings.dist_dir / f"trishul_snmp-{settings.project_version}-py3-none-any.whl"
    if not wheel_path.exists():
        raise ReleaseGateError(f"Built wheel was not found at {wheel_path}")
    report.wheel_path = str(wheel_path)
    return f"wheel={wheel_path.name}"


def _check_wheel_duplicates(report: ReleaseGateReport) -> str:
    wheel_path = _require_wheel_path(report)
    with zipfile.ZipFile(wheel_path) as archive:
        duplicates = [name for name, count in Counter(archive.namelist()).items() if count > 1]
    if duplicates:
        raise ReleaseGateError(f"Wheel contains duplicate entries: {duplicates}")
    return "no duplicate entries"


def _wheel_smoke_test(settings: Settings, report: ReleaseGateReport) -> str:
    wheel_path = _require_wheel_path(report)
    wheel_test_venv, created_temp = _prepare_wheel_test_venv(settings.wheel_test_venv)
    keep_venv = settings.keep_wheel_test_venv or not created_temp
    detail = ""
    try:
        wheel_test_venv = _create_venv(wheel_test_venv)
        wheel_python = wheel_test_venv / _bin_dir_name() / _python_name()
        wheel_tsnmp = wheel_test_venv / _bin_dir_name() / _executable_name("tsnmp")
        _run_checked([str(wheel_python), "-m", "pip", "install", str(wheel_path)])

        version_result = _run_checked([str(wheel_tsnmp), "version"])
        installed_version = version_result.stdout.strip()
        if installed_version != settings.project_version:
            raise ReleaseGateError(
                f"Wheel smoke test version mismatch: expected {settings.project_version}, "
                f"got {installed_version}"
            )

        import_result = _run_checked(
            [
                str(wheel_python),
                "-c",
                (
                    "from trishul_snmp import "
                    "UsmLocalEngine, V2cManager, V3Manager, V3Notifier, load_bundle; "
                    "print('import ok')"
                ),
            ]
        )
        import_output = import_result.stdout.strip()
        if import_output != "import ok":
            raise ReleaseGateError(f"Unexpected import smoke output: {import_output!r}")

        _run_checked([str(wheel_tsnmp), "get", "--help"])
        _run_checked([str(wheel_tsnmp), "get", "--snmp-version", "3", "--help"])
        _run_checked([str(wheel_tsnmp), "trap", "--snmp-version", "3", "--help"])

        detail_parts = [f"tsnmp version={installed_version}", import_output, "cli help ok"]
        if settings.smoke_host is not None:
            live_result = _run_checked(
                [
                    str(wheel_tsnmp),
                    "get",
                    "--host",
                    settings.smoke_host,
                    "--port",
                    str(settings.smoke_port),
                    "--community",
                    settings.smoke_community,
                    "1.3.6.1.2.1.1.3.0",
                ]
            )
            detail_parts.append(f"live={live_result.stdout.strip()}")

        report.wheel_test_venv = str(wheel_test_venv)
        detail = "; ".join(detail_parts)
        return detail
    finally:
        if created_temp and not keep_venv:
            shutil.rmtree(wheel_test_venv, ignore_errors=True)
            report.wheel_test_venv = None


def _prepare_wheel_test_venv(requested: Path | None) -> tuple[Path, bool]:
    if requested is not None:
        return requested, False
    # The system temp directory can legitimately have symlinked components.
    return Path(tempfile.mkdtemp(prefix="tsnmp-release-gate-")).resolve(), True


def _create_venv(venv_dir: Path) -> Path:
    venv_dir = _checked_directory_path(venv_dir)
    if venv_dir.exists() and (not venv_dir.is_dir() or any(venv_dir.iterdir())):
        raise ReleaseGateError(f"Venv destination must be a new or empty directory: {venv_dir}")
    venv.EnvBuilder(with_pip=True).create(venv_dir)
    return venv_dir


def _checked_directory_path(path: Path) -> Path:
    path = path.expanduser()
    if ".." in path.parts:
        raise ReleaseGateError(f"Directory path must not contain '..': {path}")
    # Use the same absolute path for validation and for EnvBuilder.
    path = Path(os.path.abspath(path))
    for component in (*reversed(path.parents), path):
        try:
            info = component.lstat()
        except FileNotFoundError:
            break
        # Windows junctions can redirect directory writes just like symlinks.
        if (
            stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ReleaseGateError(
                f"Directory path must not contain symlinks or junctions: {component}"
            )
    return path


def _require_wheel_path(report: ReleaseGateReport) -> Path:
    if report.wheel_path is None:
        raise ReleaseGateError("Wheel path is not available; build step must succeed first")
    return Path(report.wheel_path)


def _run_checked(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=True,
        env=_subprocess_env(),
    )


def _subprocess_env() -> dict[str, str]:
    env = os.environ.copy()
    env.setdefault("PYTHONUNBUFFERED", "1")
    return env


def _render_report(report: ReleaseGateReport) -> str:
    lines = [
        "Release gate",
        f"tool_python: {report.tool_python}",
        f"project_version: {report.project_version}",
    ]
    if report.wheel_path is not None:
        lines.append(f"wheel_path: {report.wheel_path}")
    if report.wheel_test_venv is not None:
        lines.append(f"wheel_test_venv: {report.wheel_test_venv}")
    lines.append("")
    for step in report.steps:
        marker = "PASS" if step.status == "passed" else "FAIL"
        lines.append(f"[{marker}] {step.name} ({step.duration_ms:.1f} ms)")
        lines.append(f"      {step.detail}")
    return "\n".join(lines)


def _format_exception(exc: Exception) -> str:
    if isinstance(exc, subprocess.CalledProcessError):
        return _format_command_failure(exc)
    return f"{type(exc).__name__}: {exc}"


def _format_command_failure(exc: subprocess.CalledProcessError) -> str:
    stdout = exc.stdout.strip() if isinstance(exc.stdout, str) else ""
    stderr = exc.stderr.strip() if isinstance(exc.stderr, str) else ""
    detail = f"command failed with exit code {exc.returncode}: {' '.join(exc.cmd)}"
    if stdout:
        detail += f"; stdout={stdout!r}"
    if stderr:
        detail += f"; stderr={stderr!r}"
    return detail


def _bin_dir_name() -> str:
    return "Scripts" if os.name == "nt" else "bin"


def _python_name() -> str:
    return "python.exe" if os.name == "nt" else "python"


def _executable_name(name: str) -> str:
    return f"{name}.exe" if os.name == "nt" else name


def _abspath_no_resolve(path: Path) -> Path:
    return Path(os.path.abspath(path))


if __name__ == "__main__":
    raise SystemExit(main())
