"""Generate exact report tables from evidence; no benchmark packages imported."""

import argparse
from statistics import median

from replay import check, load_raw, summary
from spec import CASES, HERE, base

LABEL = {
    "trap_small_serial": "TRAP 3 bindings / serial",
    "trap_large_serial": "TRAP 26 bindings / serial",
    "trap_small_burst": "TRAP 3 bindings / burst16",
    "trap_large_burst": "TRAP 26 bindings / burst16",
    "inform_small": "INFORM 3 bindings / serial",
    "inform_large": "INFORM 26 bindings / serial",
}


def table(h, rows):
    return "\n".join(
        [
            "| " + " | ".join(h) + " |",
            "|" + "|".join(["---"] * len(h)) + "|",
            *["| " + " | ".join(map(str, r)) + " |" for r in rows],
        ]
    )


def generate(ds):
    result = []
    for d in ds:
        c = check(d)
        mode = d["mode"]
        arms = "TDE" if mode == "sender" else "TE"
        result.extend(
            [
                f"### {mode.capitalize()} profile",
                f"{c['workers']} independent workers, {c['sent']:,} offered / {c['received']:,} exact receipts, {c['acks']:,} verified INFORM ACKs, "
                f"{c['batches']:,} measured batches; {c['warm_sent']} warmup events and {c['warm_acks']} warmup ACKs excluded. "
                f"No explicit receipt/ACK gate failures, gaps, duplicates or reordered events. Collection {d['begin']} to {d['end']} UTC.",
            ]
        )
        if mode == "sender":
            result.append(
                "**D is operationally failed despite verified delivery**: installed public v1arch sender emitted unhandled background errors. D timing columns and D/T ratios are descriptive retained observations, not a clean comparative arm. The independent T/E pairs retain their full reported schedule; no D observations were deleted."
            )
        index = {
            (r["placement"], r["case"], r["metric"], r["stat"], r["arm"]): r for r in summary(d)
        }

        def cell(case, metric, stat, a, key="median_ns", fmt=None):
            vals = [index[i, case, metric, stat, a][key] for i in (1, 2)]
            if key == "median_ns":
                return " / ".join(f"{v / 1e6:.3f}" for v in vals)
            return " / ".join(f"{v:.2f}" for v in vals)

        result.append(
            "Each cell is placement 1 / 2. Times are milliseconds, medians of independent worker p50 (or p95); "
            "serial batch = one actual receipt; burst batch = time from first offer to the last of 16 verified receipts."
        )
        rows = []
        for case in CASES:
            row = [LABEL[case]]
            for a in arms:
                row.append(cell(case, "receipt_batch", "p50", a))
            for a in arms:
                row.append(cell(case, "receipt_batch", "p95", a))
            rows.append(row)
        result.append(
            table(
                [
                    "Case",
                    *[a + " receipt p50 ms" for a in arms],
                    *[a + " receipt p95 ms" for a in arms],
                ],
                rows,
            )
        )
        if mode == "sender":
            result.append(
                "Sender public await cost per call (including notification generation and, for INFORM, its response wait). Trap API return is not a receiver confirmation."
            )
            rows = []
            for case in CASES:
                rows.append(
                    [
                        LABEL[case],
                        *[cell(case, "api_wall", "p50", a) for a in arms],
                        *[cell(case, "api_wall", "p95", a) for a in arms],
                        *[cell(case, "api_cpu", "p50", a) for a in arms],
                    ]
                )
            result.append(
                table(
                    [
                        "Case",
                        *[a + " API wall p50" for a in arms],
                        *[a + " API wall p95" for a in arms],
                        *[a + " API CPU p50" for a in arms],
                    ],
                    rows,
                )
            )
        else:
            result.append(
                "INFORM ACK round trip at the fixed raw source, with request ID and typed echoed payload verified. This is distinct from event/callback receipt."
            )
            result.append(
                table(
                    [
                        "Case",
                        *[a + " ACK p50 ms" for a in arms],
                        *[a + " ACK p95 ms" for a in arms],
                    ],
                    [
                        [
                            LABEL[c],
                            *[cell(c, "ack", "p50", a) for a in arms],
                            *[cell(c, "ack", "p95", a) for a in arms],
                        ]
                        for c in CASES
                        if c.startswith("inform")
                    ],
                )
            )
        rows = []
        for case in CASES:
            row = [LABEL[case]]
            for a in arms[1:]:
                row.append(cell(case, "receipt_batch", "p50", a, "ratio_over_T"))
                row.append(
                    " / ".join(
                        f"{index[i, case, 'receipt_batch', 'p50', a]['slower']}/{index[i, case, 'receipt_batch', 'p50', a]['pairs']}"
                        for i in (1, 2)
                    )
                )
            for a in arms:
                row.append(cell(case, "receipt_batch", "p50", a, "same_build_max"))
            rows.append(row)
        result.extend(
            [
                "Receipt-batch p50 paired competitor/T ratios; above 1 means T lower. Direction counts and same-build max symmetric variation accompany ratios (not confidence intervals).",
                table(
                    [
                        "Case",
                        *[n for a in arms[1:] for n in (a + "/T", a + " slower")],
                        *[a + "/" + a + " control" for a in arms],
                    ],
                    rows,
                ),
            ]
        )
        mem = []
        for a in arms:
            vals = []
            for p in d["placements"]:
                w = [w for b in p["blocks"] for w in b["workers"] if w["arm"] == a]
                vals.append(
                    [
                        median(z["initial"]["usage"][1] / 1024 for z in w),
                        median(z["final"]["usage"][1] / 1024 for z in w),
                        median(z["final"]["usage"][0] / 1e6 for z in w),
                    ]
                )
            mem.append([a, *[" / ".join(f"{v:.2f}" for v in pair) for pair in zip(*vals)]])
        result.extend(
            [
                "Peak RSS (MiB) before and after active workloads; process CPU seconds up to final measured usage (includes harness/validation and warmups).",
                table(["Arm", "Initial RSS", "Active RSS", "Process CPU s"], mem),
            ]
        )
        for i, p in enumerate(d["placements"], 1):
            w = [w for b in p["blocks"] for w in b["workers"]]
            st = [[100 * z["ticks"][j][1] / z["ticks"][j][0] for z in w] for j in (0, 1)]
            result.append(
                f"{mode}, placement {i} client/peer CPUs {p['cpus']}; client steal {min(st[0]):.1f}–{max(st[0]):.1f}%, "
                f"peer steal {min(st[1]):.1f}–{max(st[1]):.1f}%; peer peak RSS {p['peer_end']['usage'][1] / 1024:.2f} MiB."
            )
    return "\n\n".join(result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    text = generate([load_raw(m) for m in ("sender", "listener")])
    if a.check:
        doc = (HERE / "README.md").read_text()
        base.need(
            doc.split("<!-- tables:start -->\n")[1].split("\n<!-- tables:end -->")[0] == text,
            "report table mismatch",
        )
        print("Notification report matches offline evidence.")
    else:
        print(text)
