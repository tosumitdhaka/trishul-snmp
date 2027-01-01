"""Check the common release comparison driver without running network workloads."""

import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from scripts import benchmark_release_pair as bench


def test_mib_proofs_and_module_reads() -> None:
    results = bench.mib_cases(measure=False)
    assert results["mib_import"]["proof"] == (["BENCH-8-MIB::mode"], "ready")
    assert results["mib_scalar"]["proof"] == "BENCH-8-MIB::mode.0"
    assert {name: row["module_reads"] for name, row in results.items()} == {
        "mib_filtered": 1,
        "mib_import": 6,
        "mib_filter_miss": 10,
        "mib_qualified_miss": 10,
        "mib_scalar": 10,
    }
    assert all(row["repeat_reads"] == 0 and not row["ns"] for row in results.values())


def test_sync_sample_mismatch_aborts_run() -> None:
    replies = iter([b"ok", b"wrong", b"ok"])
    with pytest.raises(ValueError, match="changed at sample 1"):
        bench.time_sync(lambda: next(replies), b"ok", 2, warmups=0)


@pytest.mark.asyncio
async def test_network_sample_mismatch_aborts_run() -> None:
    replies = iter([1, 1, 2, 1])

    async def action() -> int:
        return next(replies)

    with pytest.raises(ValueError, match="changed at sample 2"):
        await bench.time_action(action, lambda n: n, 3, warmups=0)


def test_study_sample_manifest_and_orders() -> None:
    from collections import Counter
    from itertools import permutations

    counts = bench.sample_plan()
    assert len(counts) == 24
    assert counts["builder_changed"] == 0
    assert sum(counts.values()) == 3924
    assert set(bench.THREE_ORDERS) == {"".join(p) for p in permutations("ABC")}
    for i in range(3):
        assert Counter(order[i] for order in bench.THREE_ORDERS) == {"A": 2, "B": 2, "C": 2}


def sample_worker() -> bench.Report:
    cases: dict[str, bench.Case] = {}
    for name, count in bench.sample_plan().items():
        row: bench.Case = {
            "ns": [23] * count,
            "cpu_ns": [19] * count,
            "proof": name,
            "peak_bytes": None,
        }
        if name.startswith("mib_"):
            row.update(module_reads=1, repeat_reads=0)
        cases[name] = row
    return {
        "version": "0.7.2",
        "module": "installed/A",
        "affinity": [2],
        "cases": cases,
        "diagnostics": {"timed_errors": 0, "timed_timeouts": 0},
    }


@pytest.mark.parametrize(
    "fault",
    [
        "missing_case",
        "missing_cpu",
        "missing_wall",
        "bad_time",
        "unexpected_time",
        "proof",
        "reads",
        "version",
        "affinity",
        "origin",
        "error",
        "timeout",
    ],
)
def test_incomplete_worker_fails_closed(fault: str) -> None:
    good = sample_worker()
    report = sample_worker()
    bench.validate_worker(report, good, "X", 2)
    case = report["cases"]["get_1"]
    if fault == "missing_case":
        del report["cases"]["get_10"]
    elif fault == "missing_cpu":
        del case["cpu_ns"]
    elif fault == "missing_wall":
        case["ns"].pop()
    elif fault == "bad_time":
        case["ns"][0] = 0
    elif fault == "unexpected_time":
        report["cases"]["builder_changed"]["ns"].append(1)
    elif fault == "proof":
        case["proof"] = 999
    elif fault == "reads":
        report["cases"]["mib_import"]["repeat_reads"] = 1
    elif fault == "version":
        report["version"] = "0.7.3"
    elif fault == "affinity":
        report["affinity"] = [1, 2]
    elif fault == "origin":
        report["module"] = "separate checkout"
    else:
        report["diagnostics"]["timed_" + fault + "s"] = 1
    with pytest.raises(ValueError):
        bench.validate_worker(report, good, "X", 2)


def test_published_baseline_is_checked_before_install(tmp_path: Path) -> None:
    wheel = tmp_path / "trishul_snmp-0.7.2-py3-none-any.whl"
    wheel.write_bytes(b"not the published artifact")
    with pytest.raises(ValueError, match="published 0.7.2"):
        bench.install_wheels({"A": tmp_path}, tmp_path, tmp_path / "out", verify_published=True)


def test_non_python_wheel_and_install_payload_checked(tmp_path: Path) -> None:
    source = tmp_path / "source"
    package = source / "trishul_snmp"
    package.mkdir(parents=True)
    marker = "trishul_snmp/py.typed"
    (source / marker).write_bytes(b"marker")
    (package / "__init__.py").write_bytes(b"")
    git = shutil.which("git")
    if not git:
        pytest.skip("Git required for checkout validation")
    subprocess.run([git, "init", "-q", str(source)], check=True)
    subprocess.run([git, "-C", str(source), "add", "trishul_snmp"], check=True)
    wheel = tmp_path / "fixture.whl"

    def archive(payload: bytes | None) -> None:
        with zipfile.ZipFile(wheel, "w") as z:
            z.writestr("trishul_snmp/__init__.py", b"")
            if payload is not None:
                z.writestr(marker, payload)

    archive(None)
    with pytest.raises(ValueError, match="file list"):
        bench.verify_wheel_payload(wheel, source)
    archive(b"wrong")
    with pytest.raises(ValueError, match="wheel payload"):
        bench.verify_wheel_payload(wheel, source)
    archive(b"marker")
    bench.verify_wheel_payload(wheel, source, source)
    target = tmp_path / "installed"
    (target / "trishul_snmp").mkdir(parents=True)
    (target / "trishul_snmp" / "__init__.py").write_bytes(b"")
    (target / marker).write_bytes(b"different")
    with pytest.raises(ValueError, match="installed payload"):
        bench.verify_wheel_payload(wheel, source, target)
