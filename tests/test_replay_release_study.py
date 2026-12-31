"""Exercise the offline replay CLI against full synthetic schedules (no network or timing)."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import benchmark_release_pair as bench

REPLAY = Path(bench.__file__).with_name("replay_release_study.py")


def null_snapshot() -> dict[str, None]:
    return dict.fromkeys(
        (
            "loadavg",
            "schedstat",
            "cgroup_path",
            "cgroup_cpu_max",
            "cgroup_cpu_stat",
            "cpu_counters",
            "thread_siblings",
        )
    )


def synthetic_study(root: Path) -> None:
    plan = bench.sample_plan()
    bench.write_json(
        root / "environment.json",
        {
            "versions": bench.THREE_VERSIONS,
            "orders": bench.THREE_ORDERS,
            "controls": 2,
            "wheel_sha256": {**bench.PUBLISHED_WHEELS, "C": "a" * 64},
            "revisions": dict.fromkeys("ABC", "b" * 40),
            "runner_sha256": "c" * 64,
            "client_cpu": 2,
            "fixture_cpu": 3,
            "python": "test Python",
            "system": "test system",
        },
    )
    for filename in ("host-start.json", "host-end.json"):
        bench.write_json(root / filename, null_snapshot())
    stamp = 1
    for group, orders in (("AA", ("XY", "YX")), ("ABC", bench.THREE_ORDERS)):
        directory = root / group
        directory.mkdir()
        preflight = {}
        summary = []
        for n, order in enumerate(orders, 1):
            block: dict[str, object] = {"block": n, "order": order}
            for position, label in enumerate(order, 1):
                side = "A" if label in "XY" else label
                value = {"A": 100, "B": 200, "C": 50}[side] * (1 if n == 1 else 2)
                cases: dict[str, bench.Case] = {}
                for name, count in plan.items():
                    row: bench.Case = {
                        "ns": [value] * count,
                        "cpu_ns": [value] * count,
                        "peak_bytes": None,
                        "proof": name,
                    }
                    if name.startswith("mib_"):
                        row.update(module_reads=1, repeat_reads=0)
                    if name == "builder_changed":
                        row["proof"] = 12 if side == "A" else 23
                    cases[name] = row
                run: bench.Report = {
                    "version": bench.THREE_VERSIONS[side],
                    "module": f"installed/{side}",
                    "affinity": [2],
                    "cases": cases,
                    "diagnostics": {
                        "block": n,
                        "position": position,
                        "rotation": (n * 5 + (3 if group == "ABC" else 0)) % 16,
                        "launch_ns": stamp,
                        "finish_ns": stamp + 1,
                        "timed_errors": 0,
                        "timed_timeouts": 0,
                        "before": null_snapshot(),
                        "after": null_snapshot(),
                        "wall_ns": 1_000_000,
                        "cpu_ns": 1_000_000,
                    },
                }
                stamp += 2
                bench.write_json(directory / f"{n:02d}-{label}.json", run)
                block[label] = bench.summarize(run)
                for row in cases.values():
                    row["ns"], row["cpu_ns"] = [], []
                preflight[label] = run
            summary.append(block)
        bench.write_json(directory / "preflight.json", preflight)
        bench.write_json(directory / "summary.json", summary)


def invoke(directory: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(REPLAY), str(directory)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def test_replay_cli_recomputes_complete_study(tmp_path: Path) -> None:
    synthetic_study(tmp_path)
    proc = invoke(tmp_path)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    assert result["published_baselines_match"]
    assert result["release_samples"] == 70632
    scheduler = result["release_worker_scheduler"][0]["A"]
    assert scheduler == {"client_cpu_steal_pct": None, "runnable_wait_ms": None}
    assert result["control_samples"] == 15696
    metric = result["cases"]["builder_cap"]["wall_p95"]
    assert metric["C/B"]["median_ratio"] == 0.25
    assert metric["C/B"]["faster_blocks"] == 6
    assert metric["max_aa_ratio"] == 1
    assert result["cases"]["builder_cap"]["client_cpu_p50"]["C/A"]["median_ratio"] == 0.5


@pytest.mark.parametrize(
    "fault",
    [
        "missing_worker",
        "wrong_order",
        "overlap",
        "summary",
        "missing_start",
        "missing_end",
        "bad_snapshot",
    ],
)
def test_replay_rejects_incomplete_or_inconsistent_raw(tmp_path: Path, fault: str) -> None:
    synthetic_study(tmp_path)
    path = tmp_path / "ABC" / "01-A.json"
    if fault == "missing_worker":
        path.unlink()
    elif fault in ("missing_start", "missing_end"):
        (tmp_path / ("host-start.json" if fault == "missing_start" else "host-end.json")).unlink()
    elif fault == "bad_snapshot":
        bench.write_json(tmp_path / "host-end.json", {"loadavg": None})
    elif fault == "summary":
        bench.write_json(tmp_path / "ABC" / "summary.json", [])
    else:
        data = json.loads(path.read_text())
        data["diagnostics"]["position" if fault == "wrong_order" else "launch_ns"] = 0
        bench.write_json(path, data)
    assert invoke(tmp_path).returncode != 0


@pytest.mark.parametrize(
    ("group", "label", "origin", "match"),
    [
        ("AA", "XY", "different/installed/A", "controls did not use release A"),
        ("AA", "Y", "different/installed/A", "controls did not use release A"),
        ("ABC", "B", "installed/A", "release origins must be distinct"),
        ("ABC", "C", "installed/B", "release origins must be distinct"),
    ],
)
def test_replay_rejects_consistently_changed_origin(
    tmp_path: Path, group: str, label: str, origin: str, match: str
) -> None:
    synthetic_study(tmp_path)
    directory = tmp_path / group
    preflight_path = directory / "preflight.json"
    preflight = json.loads(preflight_path.read_text())
    for side in label:
        preflight[side]["module"] = origin
        for path in directory.glob(f"*-{side}.json"):
            run = json.loads(path.read_text())
            run["module"] = origin
            bench.write_json(path, run)
    bench.write_json(preflight_path, preflight)
    proc = invoke(tmp_path)
    assert proc.returncode != 0
    assert match in proc.stderr


@pytest.mark.parametrize("group", ["AA", "ABC"])
@pytest.mark.parametrize("preflight", [True, False])
@pytest.mark.parametrize(
    "fault", ["before", "after", "wall_ns", "cpu_ns", "bad_snapshot", "bad_total"]
)
def test_replay_requires_worker_diagnostic_fields(
    tmp_path: Path, group: str, preflight: bool, fault: str
) -> None:
    synthetic_study(tmp_path)
    label = "X" if group == "AA" else "A"
    path = tmp_path / group / ("preflight.json" if preflight else f"01-{label}.json")
    data = json.loads(path.read_text())
    d = (data[label] if preflight else data)["diagnostics"]
    if fault == "bad_snapshot":
        d["before"].pop("schedstat")
    elif fault == "bad_total":
        d["wall_ns"] = None
    else:
        del d[fault]
    bench.write_json(path, data)
    proc = invoke(tmp_path)
    assert proc.returncode != 0
    assert "snapshot" in proc.stderr or "aggregate" in proc.stderr


@pytest.mark.parametrize("field", ["python", "system"])
@pytest.mark.parametrize("value", [None, "", "   ", 123])
def test_replay_requires_environment_metadata(tmp_path: Path, field: str, value: object) -> None:
    bench.write_json(
        tmp_path / "environment.json",
        {field: value, ("system" if field == "python" else "python"): "present"},
    )
    proc = invoke(tmp_path)
    assert proc.returncode != 0
    assert f"missing environment metadata: {field}" in proc.stderr
