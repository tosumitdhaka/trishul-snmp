"""Generate mixed-type sparse table results from audited public traversal-level receipts."""
# ruff: noqa: E501, RUF001 -- generated Markdown prose and wide table rows

import argparse
import statistics
from collections import defaultdict
from pathlib import Path

from design import CASES
from replay import replay
from support import load_raw, p


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input")
    parser.add_argument("--output", required=True)
    a = parser.parse_args()
    data = load_raw(a.input)
    p.need(data["mode"] == "full", "not benchmark data")
    rows = replay(data)
    grouped = defaultdict(list)
    for r in rows:
        grouped[r["case"], r["arm"]].append(r)
    lines = [
        "# Wide sparse table results",
        "",
        f"{len(rows)} complete subtree traversals returned {sum(r['valid_bindings'] for r in rows):,} validated mixed-type bindings in {sum(r['wire_requests'] for r in rows):,} requests. Every traversal matched its fixed typed digest, column totals, request cursors and outside-root stop sentinel. Warm GETs are excluded.",
        "",
        "Times are per complete streamed subtree, including the identical type/value/digest consumer. Each arm/case has six observations (three per CPU-swapped placement). T = Trishul, D = PySNMP dispatcher, E = PySNMP engine; all use SNMPv2c with the same fixed responder.",
        "",
        "| Operation | Arm | Bindings / requests | Median wall s | Wall min–max s | Median client CPU s | Median valid bindings/s | Max client RSS MiB |",
        "|---|:---:|---:|---:|---:|---:|---:|---:|",
    ]
    control = []
    for case in CASES:
        for arm in "TDE":
            obs = grouped[case, arm]
            sec = [x["wall_ns"] / 1e9 for x in obs]
            cpu = [x["client_cpu_ns"] / 1e9 for x in obs]
            rate = [x["validated_bindings_per_s"] for x in obs]
            hwm = max(x["client_hwm_kib"] for x in obs) / 1024
            lines.append(
                f"| {case} | {arm} | {obs[0]['valid_bindings']:,} / {obs[0]['wire_requests']:,} | {statistics.median(sec):.3f} | {min(sec):.3f}–{max(sec):.3f} | {statistics.median(cpu):.3f} | {statistics.median(rate):,.0f} | {hwm:.1f} |"
            )
            for place in (0, 1):
                v = [x["wall_ns"] for x in obs if x["place"] == place]
                control.append(max(v) / min(v))
    steals = [
        100 * r[f"{role}_steal_ticks"] / r[f"{role}_ticks"]
        for r in rows
        for role in ("client", "fixture")
        if r[f"{role}_ticks"]
    ]
    lines += [
        "",
        "## Controls and limits",
        "",
        f"Within-placement same-build wall-time ranges had a median max/min of {statistics.median(control):.3f}× (maximum {max(control):.3f}×). Sample-window guest CPU steal ranged {min(steals):.1f}–{max(steals):.1f}%. These are local comparisons against one fixed instrumented responder, not WAN, parallel-column, or uninstrumented client performance. There is no large-table GETNEXT observation; six samples do not establish a tail-latency distribution.",
        "",
        "See [manifest.json](manifest.json) for the independent row/type/count/termination contract, [summary.csv](summary.csv) for each observation, and [README.md](README.md) for the setup.",
    ]
    with Path(a.output).open("x") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
