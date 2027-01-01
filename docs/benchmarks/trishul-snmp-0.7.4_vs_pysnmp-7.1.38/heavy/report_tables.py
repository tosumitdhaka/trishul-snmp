"""Generate or verify the heavy-study report tables from its compact evidence."""

import argparse
import json
import sys
from statistics import median

from design import ARMS, CASES, HERE, need, quantile

sys.path.insert(0, str(HERE))  # select heavy replay, not the immutable baseline module
from replay import phase, validate  # noqa: E402

LABEL = {
    "get1": "GET1",
    "get10": "GET10",
    "walk_slices": "GETNEXT slices (1k each)",
    "walk_table": "GETNEXT whole table (5k)",
    "bulkwalk": "GETBULK whole tables (5k each)",
}


def markdown(h, rows):
    return "\n".join(
        [
            "| " + " | ".join(h) + " |",
            "|" + "|".join(["---"] * len(h)) + "|",
            *["| " + " | ".join(map(str, r)) + " |" for r in rows],
        ]
    )


def band(vals):
    return f"{vals[0] / 1e6:.3f}–{vals[1] / 1e6:.3f}"


def generate(full, repeat):
    f = validate(full)
    r = validate(repeat)
    out = [
        "### Completed work",
        f"Full: {f['workers']} fresh workers; {f['exchanges']:,} verified non-warmup request/reply exchanges, "
        f"{f['delivered']:,} delivered integer bindings, {f['wire_rows']:,} returned wire bindings. "
        f"Repeat: {r['workers']} workers; {r['exchanges']:,} exchanges, {r['delivered']:,} delivered "
        f"bindings, {r['wire_rows']:,} wire bindings. Warmup exchanges excluded: {f['warm_exchanges']}/{r['warm_exchanges']}. "
        "No incomplete, failed, extra or missing request/response in the accepted runs.",
        f"Full collection {full['begin']} to {full['end']} UTC; repeat collection {repeat['begin']} to {repeat['end']} UTC.",
        "### Full stress: one sweep per arm",
        "Wall seconds for each complete phase, including checked-result processing; client process CPU seconds in its own columns. These are one-pass descriptive ratios, not replicated median speedups.",
    ]
    ww = {w["arm"]: w for w in full["blocks"][0]["workers"]}
    rows = []
    for case in CASES[1:]:
        p = {a: phase(w, case) for a, w in ww.items()}
        tw = p["T"]["sweep_ns"][0]
        rows.append(
            [
                LABEL[case],
                *(f"{p[a]['sweep_ns'][0] / 1e9:.3f}" for a in ARMS),
                *(f"{p[a]['sweep_ns'][1] / 1e9:.3f}" for a in ARMS),
                f"{p['D']['sweep_ns'][0] / tw:.2f}",
                f"{p['E']['sweep_ns'][0] / tw:.2f}",
            ]
        )
    out.append(
        markdown(
            [
                "Case",
                "T wall s",
                "D wall s",
                "E wall s",
                "T CPU s",
                "D CPU s",
                "E CPU s",
                "D/T wall",
                "E/T wall",
            ],
            rows,
        )
    )
    rows = []
    for case in CASES[1:]:
        each = []
        for a in ARMS:
            v = phase(ww[a], case)
            each.append(f"{v['returned']['rows'] / (v['sweep_ns'][0] / 1e9):,.0f}")
        rows.append([LABEL[case], *each])
    out.extend(
        [
            "**Delivered bindings/s** over the whole checked phase (not packet/s or saturated wire capacity):",
            markdown(["Case", "T", "D", "E"], rows),
        ]
    )
    rows = []
    for case in CASES[1:]:
        for a in ARMS:
            v = phase(ww[a], case)
            h = v["wall_hist"]
            rows.append(
                [
                    LABEL[case],
                    a,
                    v["operations"],
                    band(quantile(h, 0.5)),
                    band(quantile(h, 0.95)) if v["operations"] >= 20 else "—",
                    f"{v['before']['usage'][1] / 1024:.2f} → {v['after']['usage'][1] / 1024:.2f}",
                    f"{v['after']['VmRSS'] / 1024:.2f}",
                    f"{v['after']['VmSize'] / 1024:.2f}",
                ]
            )
    out.extend(
        [
            "Per-operation wall latency bounds (ms), not per-row or per-PDU walk latency. "
            "P95 suppressed where fewer than 20 observations. Memory is MiB: process peak RSS before→after, "
            "current /proc RSS and virtual size at end.",
            markdown(
                [
                    "Case",
                    "Arm",
                    "Operations",
                    "P50 bound",
                    "P95 bound",
                    "Peak RSS",
                    "End VmRSS",
                    "End VmSize",
                ],
                rows,
            ),
        ]
    )
    out.append("### Replicated smaller profile")
    out.append(
        "Each cell is placement 1 / 2; three independent three-arm blocks in each placement. "
        "Wall seconds are medians of full phase durations. Ratios are medians of within-block ratios. "
        "Direction count is number of paired blocks with competitor taking longer (out of three each placement)."
    )
    rows = []
    for n in CASES[1:]:
        by = []
        for i in (0, 1):
            blocks = [b for b in repeat["blocks"] if b["placement"] == i and len(b["workers"]) == 3]
            vals = [{w["arm"]: phase(w, n)["sweep_ns"][0] for w in b["workers"]} for b in blocks]
            cells = [f"{median(v[a] for v in vals) / 1e9:.3f}" for a in ARMS]
            for a in "DE":
                ratios = [v[a] / v["T"] for v in vals]
                cells.extend([f"{median(ratios):.2f}", f"{sum(x > 1 for x in ratios)}/3"])
            by.append(cells)
        rows.append([LABEL[n], *[" / ".join(v) for v in zip(*by, strict=True)]])
    out.append(
        markdown(
            ["Case", "T wall s", "D wall s", "E wall s", "D/T", "D slower", "E/T", "E slower"], rows
        )
    )
    rows = []
    for n in CASES[1:]:
        cells = []
        for a in ARMS:
            rr = []
            for i in (0, 1):
                b = next(b for b in repeat["blocks"] if b["placement"] == i and b["order"] == a * 2)
                v = [phase(w, n)["sweep_ns"][0] for w in b["workers"]]
                rr.append(f"{max(v) / min(v):.2f}")
            cells.append(" / ".join(rr))
        rows.append([LABEL[n], *cells])
    out.extend(
        [
            "Same-build controls: larger/smaller phase wall duration for the one duplicate pair per arm/placement, not confidence intervals.",
            markdown(["Case", "T/T", "D/D", "E/E"], rows),
        ]
    )
    out.append("### Environment observations")
    for d in (full, repeat):
        for i in sorted({b["placement"] for b in d["blocks"]}):
            bs = [b for b in d["blocks"] if b["placement"] == i]
            ws = [w for b in bs for w in b["workers"]]
            st = [[100 * w["ticks"][j][1] / w["ticks"][j][0] for w in ws] for j in (0, 1)]
            end = bs[-1]["fixture_end"]
            out.append(
                f"{d['profile']}, placement {i + 1}, client/fixture CPUs {bs[0]['cpus']}: "
                f"client steal {min(st[0]):.1f}–{max(st[0]):.1f}%, fixture steal "
                f"{min(st[1]):.1f}–{max(st[1]):.1f}%. Fixture high-water RSS "
                f"{bs[0]['fixture']['usage'][1] / 1024:.2f} → {end['usage'][1] / 1024:.2f} MiB. "
                f"Fixture process CPU through shutdown snapshot {end['usage'][0] / 1e6:.1f}s."
            )
    return "\n\n".join(out)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    body = generate(*(json.loads((HERE / f"{n}.json").read_bytes()) for n in ("full", "repeat")))
    if a.check:
        s = (HERE / "README.md").read_text()
        need(
            s.split("<!-- tables:start -->\n")[1].split("\n<!-- tables:end -->")[0] == body,
            "report figures mismatch",
        )
        print("Heavy report figures match replay.")
    else:
        print(body)


if __name__ == "__main__":
    main()
