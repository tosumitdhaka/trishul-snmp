"""Derive placement medians and descriptive paired ratios (no inferential statistics)."""

import argparse
import csv
import itertools
import json
import statistics
import sys
from pathlib import Path

from replay import table

METRICS = (
    "poll_wall_p50_us",
    "poll_wall_p95_us",
    "poll_process_cpu_p50_us",
    "poll_process_cpu_p95_us",
    "dispatch_late_p95_us",
    "process_cpu_ms",
    "trap_delivery_p50_us",
    "trap_delivery_p95_us",
    "rss_sampled_max_kib",
)


def summary(data):
    rows = table(data)
    out = []
    for p in (1, 2):
        for mode in ("isolated", "mixed"):
            trial = [r for r in rows if r["placement"] == p and r["mode"] == mode]
            if not trial:
                continue
            for metric in METRICS:
                if trial[0][metric] is None:
                    continue
                t = [r[metric] for r in trial if r["arm"] == "T"]
                e = [r[metric] for r in trial if r["arm"] == "E"]
                cross = []
                controls = {a: [] for a in ("T", "E")}
                for j in range(0, len(trial), 2):
                    aa, bb = trial[j : j + 2]
                    vals = {r["arm"]: r[metric] for r in (aa, bb)}
                    cross.append(vals["T"] / vals["E"])
                for aa, bb in itertools.pairwise(trial):
                    if aa["arm"] == bb["arm"]:
                        controls[aa["arm"]].append(bb[metric] / aa[metric])
                out.append(
                    {
                        "placement": p,
                        "mode": mode,
                        "metric": metric,
                        "T_trial_median": statistics.median(t),
                        "E_trial_median": statistics.median(e),
                        "T_div_E_paired_median": statistics.median(cross),
                        "T_div_E_paired_min": min(cross),
                        "T_div_E_paired_max": max(cross),
                        "T_div_E_pairs_below_one": sum(z < 1 for z in cross),
                        "pairs": len(cross),
                        "T_same_later_div_earlier": controls["T"][0] if controls["T"] else None,
                        "E_same_later_div_earlier": controls["E"][0] if controls["E"] else None,
                    }
                )
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("evidence", type=Path)
    a = p.parse_args()
    rows = summary(json.loads(a.evidence.read_text()))
    w = csv.DictWriter(sys.stdout, fieldnames=rows[0], lineterminator="\n")
    w.writeheader()
    w.writerows(rows)


if __name__ == "__main__":
    main()
