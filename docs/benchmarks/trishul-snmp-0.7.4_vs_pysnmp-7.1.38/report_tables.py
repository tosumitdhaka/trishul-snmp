"""Generate the exact result tables in the report or verify the committed numbers."""

import argparse
import csv
import io
import json
from statistics import median

from protocol import ARMS, COLD, HOT, need
from replay import HERE, render, validate

LABEL = {
    "get1": "GET1",
    "get10": "GET10",
    "same16": "Same16",
    "fleet16": "Fleet16",
    "fleet64": "Fleet64",
    "bulk25": "GETBULK25",
    "walk200": "WALK200",
    "bulkwalk200": "BULKWALK200",
    "launch": "Launch + harness",
    "import": "Usable API import",
    "construct": "Local construction",
    "ready": "First target ready/open",
    "first": "First GET",
    "cold_total": "Import through first GET",
}


def generate(d):
    counts = validate(d)
    rr = {
        (int(r["placement"]), r["case"], r["metric"], r["stat"], r["arm"]): r
        for r in csv.DictReader(io.StringIO(render(d)))
    }

    def row(p, n, a, metric="wall", stat="p50"):
        return rr[p, n, metric, stat, a]

    def ns(r):
        return float(r["median_ns"]) / 1e6

    def ratio(r):
        return float(r["paired_over_T"])

    def per(a, n, metric="wall", stat="p50"):
        return " / ".join(f"{ns(row(p, n, a, metric, stat)):.3f}" for p in (1, 2))

    def pair(a, n, metric="wall", stat="p50"):
        return " / ".join(f"{ratio(row(p, n, a, metric, stat)):.2f}" for p in (1, 2))

    def table(headers, body):
        return "\n".join(
            [
                "| " + " | ".join(headers) + " |",
                "|" + "|".join(["---"] * len(headers)) + "|",
                *["| " + " | ".join(map(str, r)) + " |" for r in body],
            ]
        )

    blocks = [
        f"Collection: **{d['begin']} to {d['end']}** (UTC), {counts['workers']} fresh workers, "
        f"{counts['timed_calls_or_batches']:,} timed network calls/batches, "
        f"{counts['timed_requests']:,} timed request/reply exchanges, "
        f"{counts['timed_rows']:,} timed delivered bindings, plus {counts['warmup_requests']:,} warmup exchanges. "
        "All workers completed. Zero timeouts, mismatched results, missing/extra exchanges or rejected samples in the completed schedule.",
        "### Warm results: whole-operation wall latency",
        "Each cell gives **placement 1 / placement 2**. Times are ms, median of six within-worker p50s. "
        "D/T and E/T are median within-block wall ratios: above 1 means T used less time. "
        "Fan-out is latency for the whole batch, not for one packet.",
        table(
            ["Operation", "T ms", "D ms", "E ms", "D/T", "E/T"],
            [
                [LABEL[n], per("T", n), per("D", n), per("E", n), pair("D", n), pair("E", n)]
                for n in HOT
            ],
        ),
        "### Tail latency and client CPU",
        "Left: wall p95, median of six worker p95s. Right: median client process CPU p50 for the same completed observation. All columns are ms, placement 1 / 2.",
        table(
            [
                "Operation",
                "T wall p95",
                "D wall p95",
                "E wall p95",
                "T CPU p50",
                "D CPU p50",
                "E CPU p50",
            ],
            [
                [
                    LABEL[n],
                    *(per(a, n, "wall", "p95") for a in ARMS),
                    *(per(a, n, "cpu") for a in ARMS),
                ]
                for n in HOT
            ],
        ),
        "### Fresh-process costs",
        "Wall ms, placement 1 / 2. Interpret the combined boundary before comparing individual setup phases.",
        table(
            ["Boundary", "T", "D", "E", "D/T", "E/T"],
            [
                [LABEL[n], per("T", n), per("D", n), per("E", n), pair("D", n), pair("E", n)]
                for n in ["launch", *COLD, "cold_total"]
            ],
        ),
    ]
    procs = []
    for a in ARMS:
        fields = []
        for phase in ["baseline", "import", "first", "active", "cpu"]:
            cell = []
            for p in d["placements"]:
                ww = [w for b in p["blocks"] if len(b) == 3 for w in b if w["arm"] == a]
                if phase == "active":
                    v = [w["usage"][1] / 1024 for w in ww]
                elif phase == "cpu":
                    v = [w["usage"][0] / 1e6 for w in ww]
                else:
                    v = [w["phase_usage"][phase][1] / 1024 for w in ww]
                cell.append(f"{median(v):.2f}")
            fields.append(" / ".join(cell))
        procs.append([a, *fields])
    blocks.extend(
        [
            "### Memory, contention and controls",
            "Median of the six comparison workers per placement. RSS is absolute high-water MiB (1 MiB = 1,048,576 B); baseline includes the interpreter and harness. “Active” is after all checked workloads, before final provenance hashing. "
            "The final column is client lifetime process CPU seconds up to that point, **including** validation, warmups and harness overhead.",
            table(
                [
                    "Arm",
                    "Baseline RSS",
                    "After import",
                    "After first GET",
                    "Active RSS",
                    "Process CPU s",
                ],
                procs,
            ),
        ]
    )
    for i, p in enumerate(d["placements"], 1):
        ww = [w for b in p["blocks"] for w in b]
        st = [[100 * w["ticks"][j][1] / w["ticks"][j][0] for w in ww] for j in (0, 1)]
        cr = [float(row(i, n, a)["max_same_build_symmetric"]) for n in HOT for a in ARMS]
        blocks.append(
            f"Placement {i}: client CPU {p['cpus'][0]}, fixture CPU {p['cpus'][1]}; "
            f"per-worker steal {min(st[0]):.1f}–{max(st[0]):.1f}% (client CPU), "
            f"{min(st[1]):.1f}–{max(st[1]):.1f}% (fixture CPU). "
            f"Worst observed hot same-build symmetric wall-p50 ratio across cases and arms: {max(cr):.2f}×. "
            f"Fixture peak RSS {p['fixture_end']['usage'][1] / 1024:.1f} MiB, "
            f"cumulative process CPU {p['fixture_end']['usage'][0] / 1e6:.1f} s."
        )
    return "\n\n".join(blocks)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    body = generate(json.loads((HERE / "results.json").read_bytes()))
    if a.check:
        doc = (HERE / "README.md").read_text()
        need(
            doc.count("<!-- numbers:start -->") == doc.count("<!-- numbers:end -->") == 1
            and doc.split("<!-- numbers:start -->\n")[1].split("\n<!-- numbers:end -->")[0] == body,
            "report table mismatch",
        )
        print("Report numbers match offline replay.")
    else:
        print(body)


if __name__ == "__main__":
    main()
