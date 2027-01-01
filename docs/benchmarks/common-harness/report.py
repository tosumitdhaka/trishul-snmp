"""Verified descriptive medians and same-arm controls; no privileged baseline or winner."""

import argparse
import csv
import json
import math
import statistics
import sys
from pathlib import Path

from configuration import load_config
from contract import BATCH, need
from replay import verify


def write(c, raw, stream, baseline=None):
    check = verify(c, raw)
    need(
        not check["unexpected"],
        "not comparable: unexpected, failed or mismatched work; inspect raw",
    )
    w = csv.writer(stream, lineterminator="\n")
    w.writerow(
        (
            "placement",
            "arm",
            "case",
            "status",
            "comparison_blocks",
            "timed_per_block",
            "median_of_block_wall_p50_ns",
            "median_of_block_cpu_p50_ns",
            "median_of_block_wall_p95_ns",
            "median_batch_requests_per_second",
            "median_whole_batch_wall_ns",
            "median_whole_batch_process_cpu_ns",
            "same_arm_wall_p50_high_over_low",
            "paired_wall_p50_ratio_to_requested_baseline",
        )
    )
    ids = [a["id"] for a in c["participants"]]
    need(baseline in [None, *ids], "unknown comparison baseline")
    for p in range(c["placements"]):
        for i, case in enumerate(c["cases"]):

            def vals(arm, kind, col, p=p, i=i):
                jobs = [
                    j
                    for j in raw["jobs"]
                    if j["slot"][0] == p and j["slot"][1] == kind and j["slot"][3] == arm
                ]
                return [
                    statistics.median(
                        s["ns"][col] for s in j["cells"][i]["samples"] if s["phase"] == "timed"
                    )
                    for j in jobs
                    if j["cells"][i]["outcome"] == "ok"
                ]

            for arm in ids:
                x = vals(arm, "block", 0)
                y = vals(arm, "block", 1)
                ctl = vals(arm, "control", 0)
                if not x:
                    w.writerow((p, arm, case, "unsupported", 0, 0, "", "", "", "", "", "", "", ""))
                    continue
                good = [
                    j["cells"][i]
                    for j in raw["jobs"]
                    if j["slot"][0] == p and j["slot"][1] == "block" and j["slot"][3] == arm
                ]
                nearest = []
                for cell in good:
                    times = sorted(s["ns"][0] for s in cell["samples"] if s["phase"] == "timed")
                    nearest.append(times[math.ceil(0.95 * len(times)) - 1])
                batch_wall = [cell["batch"]["ns"][0] for cell in good] if case in BATCH else []
                batch_cpu = [cell["batch"]["ns"][1] for cell in good] if case in BATCH else []
                calls = len([s for s in good[0]["samples"] if s["phase"] == "timed"])
                ref = vals(baseline, "block", 0) if baseline else []
                ratio = (
                    statistics.median(v / u for v, u in zip(x, ref, strict=True)) if ref else None
                )
                w.writerow(
                    (
                        p,
                        arm,
                        case,
                        "ok",
                        len(x),
                        calls,
                        statistics.median(x),
                        statistics.median(y),
                        statistics.median(nearest) if calls > 1 else "",
                        round(statistics.median(calls * 1e9 / v for v in batch_wall), 3)
                        if batch_wall
                        else "",
                        statistics.median(batch_wall) if batch_wall else "",
                        statistics.median(batch_cpu) if batch_cpu else "",
                        round(max(ctl) / min(ctl), 5),
                        "" if ratio is None else round(ratio, 5),
                    )
                )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("config", type=Path)
    ap.add_argument("raw", type=Path)
    ap.add_argument(
        "--relative-to", help="optional participant id; never substitute unsupported cells"
    )
    args = ap.parse_args()
    write(load_config(args.config), json.loads(args.raw.read_text()), sys.stdout, args.relative_to)
