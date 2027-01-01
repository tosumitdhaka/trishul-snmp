#!/usr/bin/env python3
"""Validate a completed three-wheel benchmark archive and print its paired statistics."""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

from benchmark_release_pair import (
    PUBLISHED_WHEELS,
    THREE_ORDERS,
    THREE_VERSIONS,
    Report,
    equivalent,
    sample_plan,
    summarize,
    validate_worker,
)


def read(directory: Path, name: str) -> Any:
    return json.loads((directory / name).read_text(encoding="utf-8"))


def rank95(ns: list[int]) -> float:
    return sorted(ns)[math.ceil(len(ns) * 0.95) - 1] / 1000


def schedule(
    directory: Path, orders: Sequence[str], cpu: int, after: int
) -> tuple[list[dict[str, Report]], int]:
    proof = cast("dict[str, Report]", read(directory, "preflight.json"))
    if set(proof) != set(orders[0]):
        raise ValueError(f"incomplete preflight for {directory.name}")
    if "X" in proof:
        equivalent(proof["X"], proof["Y"], cross_version=False)
    else:
        equivalent(proof["A"], proof["B"])
        equivalent(proof["A"], proof["C"])
        equivalent(proof["B"], proof["C"], cross_version=False)
    for label, report in proof.items():
        check_worker_diagnostics(report, cpu, f"preflight/{label}")
    expected_files = {
        f"{n:02d}-{label}.json" for n, order in enumerate(orders, 1) for label in order
    }
    if {p.name for p in directory.glob("*-*.json")} != expected_files:
        raise ValueError(f"incomplete or extra workers in {directory.name}")
    blocks: list[dict[str, Report]] = []
    regenerated: list[dict[str, object]] = []
    for n, order in enumerate(orders, 1):
        block: dict[str, Report] = {}
        block_summary: dict[str, object] = {"block": n, "order": order}
        for position, label in enumerate(order, 1):
            run = cast("Report", read(directory, f"{n:02d}-{label}.json"))
            validate_worker(run, proof[label], label, cpu)
            check_worker_diagnostics(run, cpu, f"{n:02d}-{label}")
            d = run["diagnostics"]
            start, end = d.get("launch_ns"), d.get("finish_ns")
            rotation = (n * 5 + (0 if "X" in proof else 3)) % 16
            if (d.get("block"), d.get("position"), d.get("rotation")) != (n, position, rotation):
                raise ValueError(f"wrong launch position or rotation: {n}-{label}")
            if not isinstance(start, int) or not isinstance(end, int) or not after <= start < end:
                raise ValueError(f"missing or overlapping launch interval: {n}-{label}")
            after = end
            block[label] = run
            block_summary[label] = summarize(run)
        blocks.append(block)
        regenerated.append(block_summary)
    if read(directory, "summary.json") != regenerated:
        raise ValueError(f"{directory.name} summary differs from raw samples")
    return blocks, after


def study_metric(
    controls: list[dict[str, float]], releases: list[dict[str, float]]
) -> dict[str, object]:
    def ratio(top: str, bottom: str) -> dict[str, object]:
        values = [r[top] / r[bottom] for r in releases]
        return {
            "median_ratio": statistics.median(values),
            "faster_blocks": sum(r < 1 for r in values),
            "paired_ratios": values,
        }

    return {
        "median_by_release_us": {s: statistics.median([r[s] for r in releases]) for s in "ABC"},
        "B/A": ratio("B", "A"),
        "C/A": ratio("C", "A"),
        "C/B": ratio("C", "B"),
        "max_aa_ratio": max(max(x.values()) / min(x.values()) for x in controls),
    }


def case_stats(
    name: str, aa: list[dict[str, Report]], abc: list[dict[str, Report]]
) -> dict[str, object]:
    metrics: dict[str, object] = {}
    for clock in ("wall", "client_cpu"):
        for quantile in ("p50", "p95"):

            def block_metric(
                block: dict[str, Report], *, clock: str = clock, quantile: str = quantile
            ) -> dict[str, float]:
                values = {}
                for side, report in block.items():
                    case = report["cases"][name]
                    ns = case["ns"] if clock == "wall" else case["cpu_ns"]
                    values[side] = statistics.median(ns) / 1000 if quantile == "p50" else rank95(ns)
                return values

            metrics[f"{clock}_{quantile}"] = study_metric(
                [block_metric(b) for b in aa], [block_metric(b) for b in abc]
            )
    return metrics


def scheduler_summary(report: Report) -> dict[str, float | None]:
    """Linux counters can be absent; unknown must not be reported as zero."""
    d = report["diagnostics"]
    before = d.get("before")
    after = d.get("after")
    result: dict[str, float | None] = {"client_cpu_steal_pct": None, "runnable_wait_ms": None}
    if not isinstance(before, dict) or not isinstance(after, dict):
        return result
    cpu = f"cpu{report['affinity'][0]}"

    def ticks(snapshot: dict[str, Any]) -> list[int]:
        for line in snapshot.get("cpu_counters") or []:
            fields = line.split()
            if fields[:1] == [cpu] and len(fields) >= 9:
                # Linux guest and guest_nice after steal are included in user/nice already.
                return [int(s) for s in fields[1:9]]
        return []

    first, last = ticks(before), ticks(after)
    if first and last:
        delta = [b - a for a, b in zip(first, last, strict=True)]
        total = sum(delta)
        if min(delta) >= 0 and total > 0:
            result["client_cpu_steal_pct"] = 100 * delta[7] / total
    b, a = before.get("schedstat"), after.get("schedstat")
    if isinstance(b, str) and isinstance(a, str) and len(b.split()) >= 2 and len(a.split()) >= 2:
        diff = int(a.split()[1]) - int(b.split()[1])
        if diff >= 0:
            result["runnable_wait_ms"] = diff / 1e6
    return result


def check_snapshot(snap: object, filename: str, cpus: set[int]) -> None:
    scalar = ("loadavg", "schedstat", "cgroup_path", "cgroup_cpu_max", "cgroup_cpu_stat")
    if (
        not isinstance(snap, dict)
        or not {*scalar, "cpu_counters", "thread_siblings"} <= snap.keys()
    ):
        raise ValueError(f"incomplete host snapshot: {filename}")
    if any(snap[k] is not None and not isinstance(snap[k], str) for k in scalar):
        raise ValueError(f"invalid host observation: {filename}")
    counters, siblings = snap["cpu_counters"], snap["thread_siblings"]
    if counters is not None and (
        not isinstance(counters, list) or not all(isinstance(v, str) for v in counters)
    ):
        raise ValueError(f"invalid CPU counters: {filename}")
    if siblings is not None and (
        not isinstance(siblings, dict)
        or set(siblings) != {str(i) for i in cpus}
        or not all(v is None or isinstance(v, str) for v in siblings.values())
    ):
        raise ValueError(f"invalid topology: {filename}")


def check_worker_diagnostics(report: Report, cpu: int, label: str) -> None:
    """Reject missing preflight/timed observations, even if all timings are present."""
    d = report["diagnostics"]
    if not isinstance(d, dict):
        raise ValueError(f"missing worker diagnostics: {label}")
    for key in ("wall_ns", "cpu_ns"):
        total = d.get(key)
        if type(total) is not int or total <= 0:
            raise ValueError(f"invalid aggregate {key}: {label}")
    for key in ("timed_errors", "timed_timeouts"):
        if type(d.get(key)) is not int or d[key] != 0:
            raise ValueError(f"invalid worker outcome {key}: {label}")
    for key in ("before", "after"):
        check_snapshot(d.get(key), f"{label}/{key}", {cpu})


def check_origins(aa: list[dict[str, Report]], abc: list[dict[str, Report]]) -> None:
    releases = [abc[0][side]["module"] for side in "ABC"]
    if any(not isinstance(path, str) or not path for path in releases):
        raise ValueError("missing release origins")
    if len(set(releases)) != 3:
        raise ValueError("release origins must be distinct")
    if any(report["module"] != releases[0] for row in aa for report in row.values()):
        raise ValueError("A/A controls did not use release A's origin")


def replay(directory: Path) -> dict[str, object]:
    env = read(directory, "environment.json")
    for field in ("python", "system"):
        if not isinstance(env.get(field), str) or not env[field].strip():
            raise ValueError(f"missing environment metadata: {field}")
    controls = env["controls"]
    if (
        type(controls) is not int
        or controls < 2
        or controls % 2
        or env["versions"] != THREE_VERSIONS
        or env["orders"] != list(THREE_ORDERS)
    ):
        raise ValueError("invalid versions or incomplete experiment design")
    for field, length in (("wheel_sha256", 64), ("revisions", 40)):
        values = env[field]
        if set(values) != set("ABC") or not all(
            re.fullmatch(f"[0-9a-f]{{{length}}}", s) for s in values.values()
        ):
            raise ValueError(f"invalid installed-wheel provenance: {field}")
    if not re.fullmatch("[0-9a-f]{64}", env["runner_sha256"]):
        raise ValueError("invalid runner SHA-256")
    if env["client_cpu"] == env["fixture_cpu"]:
        raise ValueError("fixture and client used the same CPU")
    for filename in ("host-start.json", "host-end.json"):
        check_snapshot(read(directory, filename), filename, {env["client_cpu"], env["fixture_cpu"]})
    aa, end = schedule(directory / "AA", ("XY", "YX") * (controls // 2), env["client_cpu"], 0)
    abc, _ = schedule(directory / "ABC", THREE_ORDERS, env["client_cpu"], end)
    check_origins(aa, abc)
    equivalent(aa[0]["X"], abc[0]["A"], cross_version=False)
    expected = sample_plan()
    return {
        "environment": env,
        "published_baselines_match": all(
            env["wheel_sha256"][s] == h for s, h in PUBLISHED_WHEELS.items()
        ),
        "control_samples": controls * 2 * sum(expected.values()),
        "release_samples": len(THREE_ORDERS) * 3 * sum(expected.values()),
        "release_worker_scheduler": [
            {side: scheduler_summary(report) for side, report in block.items()} for block in abc
        ],
        "cases": {name: case_stats(name, aa, abc) for name, n in expected.items() if n},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="root of a completed three-wheel run")
    print(json.dumps(replay(parser.parse_args().directory), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
