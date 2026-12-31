"""Release CLI reports and retained work directories with synthetic sensitive inputs."""

import json
import os
import subprocess
from unittest.mock import Mock

import pytest

from scripts import run_release_gate as gate
from scripts import validate_ecosystem as ecosystem

COMMUNITY = "fixture community\nwith quotes '\""
REMOTE = "https://dummy:unused@127.0.0.1/not-a-real-package?key=dummy-query"


@pytest.mark.parametrize("json_mode", [False, True])
@pytest.mark.parametrize("exit_code", [0, 23])
def test_release_gate_live_get_does_not_report_private_arguments(
    tmp_path, monkeypatch, capsys, json_mode, exit_code
):
    def build(_settings, report):
        report.wheel_path = str(tmp_path / "dummy.whl")
        return "build ok"

    def run(command, *, installed=False):
        if "--community" in command:
            assert installed
            assert command[command.index("--community") + 1] == COMMUNITY
            if exit_code:
                raise subprocess.CalledProcessError(exit_code, command, repr(COMMUNITY), COMMUNITY)
            return subprocess.CompletedProcess(command, 0, COMMUNITY)
        return subprocess.CompletedProcess(command, 0, "ordinary diagnostic")

    monkeypatch.setattr(gate, "_build_distributions", build)
    monkeypatch.setattr(gate, "_check_wheel_duplicates", lambda _report: "no duplicates")
    monkeypatch.setattr(gate, "_sdist_smoke_test", lambda *_: "sdist ok")
    monkeypatch.setattr(gate, "_create_venv", lambda path: path)
    monkeypatch.setattr(gate, "_install_and_check", lambda *_: "install ok")
    monkeypatch.setattr(gate, "_run_checked", run)
    args = ["--wheel-test-venv", str(tmp_path), "--smoke-host", "127.0.0.1"]
    assert gate.main(
        [*args, "--smoke-community", COMMUNITY, *(["--json"] if json_mode else [])]
    ) == (1 if exit_code else 0)
    output = capsys.readouterr().out
    assert "fixture community" not in output
    assert "ordinary diagnostic" in output
    detail = json.loads(output)["steps"][-1]["detail"] if json_mode else output
    assert ("exit code 23: tsnmp get" if exit_code else "live GET ok") in detail


@pytest.mark.parametrize("json_mode", [False, True])
def test_ecosystem_worker_protects_text_json_and_file_reports(
    tmp_path, monkeypatch, capsys, json_mode
):
    parser = ecosystem.build_parser()
    args = parser.parse_args(["--community", COMMUNITY, "--tsmi-spec", REMOTE])
    report_path = tmp_path / "report.json"
    args.report_json = report_path
    config = tmp_path / "caller-supplied.json"
    config.write_text(
        json.dumps(ecosystem._build_worker_config(args, work_dir=tmp_path, venv_dir=tmp_path))
    )
    monkeypatch.setattr("importlib.metadata.version", lambda _: "0.0")

    def compile_bundle(*_args, **_kwargs):
        raise subprocess.CalledProcessError(
            17, ["tsmi", "compile", "--source", REMOTE], "dummy-query"
        )

    def get(_ctx):
        raise subprocess.CalledProcessError(
            23, ["tsnmp", "get", "--community", COMMUNITY], COMMUNITY
        )

    monkeypatch.setattr(ecosystem, "_compile_bundle", compile_bundle)
    monkeypatch.setattr(ecosystem, "_validate_live_agent", get)
    monkeypatch.setattr(
        ecosystem, "_validate_notifications", Mock(side_effect=ValueError(f"dummy {COMMUNITY!r}"))
    )
    monkeypatch.setattr(ecosystem, "_validate_responder", lambda _: "responder fixture OK")
    assert ecosystem.main(["--worker-config", str(config), *(["--json"] if json_mode else [])]) == 1
    output = capsys.readouterr().out
    for content in (output, report_path.read_text()):
        assert "fixture community" not in content
        assert "dummy-query" not in content
        assert "<remote spec>" in content
        assert "exit code 17: tsmi compile" in content
        assert "exit code 23: tsnmp get" in content
        assert "responder fixture OK" in content
        assert "<redacted>" in content
    if json_mode:
        assert json.loads(output) == json.loads(report_path.read_text())
    assert config.is_file()  # A directly invoked worker does not own its caller's config.


@pytest.mark.parametrize("outcome", [0, 7, "launch error", "write error"])
@pytest.mark.parametrize("keep", [False, True])
def test_ecosystem_parent_never_writes_private_config(tmp_path, monkeypatch, capsys, outcome, keep):
    # An explicit work directory is always retained.
    sentinel = tmp_path / "diagnostic"
    sentinel.write_text("keep this")
    monkeypatch.setattr(ecosystem, "_create_venv", lambda path: path)
    monkeypatch.setattr(ecosystem, "_install_packages", lambda **_: None)

    def launch(command, **kwargs):
        assert command[command.index("--worker-config") + 1] == "-"
        assert COMMUNITY not in command
        assert json.loads(kwargs["input"])["community"] == COMMUNITY
        assert set(tmp_path.iterdir()) == {sentinel}
        if outcome == "launch error":
            raise OSError(f"dummy worker did not start: {COMMUNITY!r}")
        return subprocess.CompletedProcess(command, outcome)

    monkeypatch.setattr(subprocess, "run", launch)
    if outcome == "write error":
        monkeypatch.setattr(json, "dumps", Mock(side_effect=OSError("dummy serialization failure")))
    args = ["--mib-dir", str(tmp_path), "--work-dir", str(tmp_path), "--community", COMMUNITY]
    assert ecosystem.main([*args, *(["--keep-work-dir"] if keep else [])]) == (
        outcome if isinstance(outcome, int) else 1
    )
    assert set(tmp_path.iterdir()) == {sentinel}
    report = capsys.readouterr()
    assert "fixture community" not in report.err + report.out


def test_ecosystem_pip_bootstrap_hides_remote_spec_but_keeps_exit_code(
    tmp_path, monkeypatch, capsys
):
    def install(*, tsmi_spec, **_kwargs):
        assert tsmi_spec == REMOTE
        raise subprocess.CalledProcessError(
            8, ["python", "-m", "pip", "install", tsmi_spec], "dummy-query"
        )

    monkeypatch.setattr(ecosystem, "_create_venv", lambda path: path)
    monkeypatch.setattr(ecosystem, "_install_packages", install)
    assert (
        ecosystem.main(
            ["--mib-dir", str(tmp_path), "--work-dir", str(tmp_path), "--tsmi-spec", REMOTE]
        )
        == 1
    )
    diagnostic = capsys.readouterr().err
    assert "exit code 8: pip install" in diagnostic
    assert "dummy-query" not in diagnostic
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("community", ["1", "get", "pip", "install"])
def test_short_communities_never_corrupt_trusted_or_unrelated_details(
    tmp_path, monkeypatch, capsys, community
):
    args = ecosystem.build_parser().parse_args(["--community", community])
    config = tmp_path / "worker.json"
    config.write_text(
        json.dumps(ecosystem._build_worker_config(args, work_dir=tmp_path, venv_dir=tmp_path))
    )
    monkeypatch.setattr("importlib.metadata.version", lambda _: "1")
    monkeypatch.setattr(ecosystem, "_validate_cli_version", lambda *_: "1 ordinary get/pip/install")

    def compile_bundle(*_args, **_kwargs):
        raise subprocess.CalledProcessError(
            17, ["tsmi", "compile", "--source", REMOTE], community, community
        )

    def get(_ctx):
        raise subprocess.CalledProcessError(
            17, ["tsnmp", "get", "--community", community], community, community
        )

    monkeypatch.setattr(ecosystem, "_compile_bundle", compile_bundle)
    monkeypatch.setattr(ecosystem, "_validate_live_agent", get)
    monkeypatch.setattr(
        ecosystem, "_validate_notifications", Mock(side_effect=ValueError(f"dummy {community!r}"))
    )
    assert ecosystem.main(["--worker-config", str(config), "--json"]) == 1
    steps = {step["name"]: step for step in json.loads(capsys.readouterr().out)["steps"]}
    assert steps["live agent validation"]["detail"] == (
        "command failed with exit code 17: tsnmp get (details withheld)"
    )
    assert steps["tsmi compile plain JSON"]["detail"] == (
        "command failed with exit code 17: tsmi compile (details withheld)"
    )
    assert steps["tsmi CLI version"]["detail"] == "1 ordinary get/pip/install"
    assert steps["notification validation"]["detail"] == "ValueError: dummy '<redacted>'"


@pytest.mark.parametrize("alias", ["same", "symlink", "hardlink", "late-hardlink"])
def test_report_cannot_overwrite_explicit_worker_config(tmp_path, monkeypatch, capsys, alias):
    config = tmp_path / "caller-config.json"
    report_path = config if alias == "same" else tmp_path / "report.json"
    args = ecosystem.build_parser().parse_args(
        ["--community", COMMUNITY, "--report-json", str(report_path)]
    )
    contents = json.dumps(
        ecosystem._build_worker_config(args, work_dir=tmp_path, venv_dir=tmp_path)
    )
    config.write_text(contents, encoding="utf-8")

    def make_alias():
        try:
            if alias == "symlink":
                report_path.symlink_to(config)
            else:
                os.link(config, report_path)
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f"file aliases unsupported on this filesystem: {exc}")

    if alias in ("symlink", "hardlink"):
        make_alias()

    def validate(_settings):
        assert alias == "late-hardlink", "reject aliases before validation starts"
        make_alias()
        return ecosystem.ValidationReport(str(tmp_path), "1", "1", "fixture-tsnmp", "fixture-tsmi")

    monkeypatch.setattr(ecosystem, "_validate_worker", validate)
    assert ecosystem.main(["--worker-config", str(config)]) == 1
    assert "cannot overwrite its worker config" in capsys.readouterr().err
    assert config.read_text(encoding="utf-8") == contents
    assert report_path.read_text(encoding="utf-8") == contents
