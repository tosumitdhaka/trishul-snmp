"""Generate the measured-results document from validated full evidence."""

# ruff: noqa: E501, RUF001 - exact generated Markdown paragraphs/tables
import argparse
import json
import statistics as st
from pathlib import Path

from replay import table
from summarize import summary


def write_report(data):  # noqa: C901 - one ordered output document
    rows = table(data)
    agg = summary(data)
    if data["profile"] != "full":
        raise ValueError("full evidence required")

    def val(p, m, k):
        return next(r for r in agg if (r["placement"], r["mode"], r["metric"]) == (p, m, k))

    def med(v):
        return st.median(v)

    lines = [
        "# Measured bounded-collector results",
        "",
        "Two CPU-swapped placements; six fresh application processes per placement. Thirty seconds per measured phase; both modes keep the listener open. Values below are medians of three trial statistics per arm and placement, not a percentile of a pool of all samples.",
        "",
        "| Placement / mode | Poll p50 T / E (µs) | Poll p95 T / E (µs) | Poll process CPU p95 T / E (µs) | Process CPU T / E (ms/30 s) | Trap delivery p95 T / E (µs) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for p in (1, 2):
        for m in ("isolated", "mixed"):

            def cell(key, p=p, m=m):
                r = val(p, m, key)
                return f"{r['T_trial_median']:.1f} / {r['E_trial_median']:.1f}"

            cols = [
                cell(k)
                for k in (
                    "poll_wall_p50_us",
                    "poll_wall_p95_us",
                    "poll_process_cpu_p95_us",
                    "process_cpu_ms",
                )
            ]
            cols.append(cell("trap_delivery_p95_us") if m == "mixed" else "N/A")
            lines.append(f"| {p} {m} | " + " | ".join(cols) + " |")
    lines += ["", "### Was the offered work delivered?", ""]

    def tt(k):
        return sum(r[k] for r in rows)

    lines += [
        f"Across measured windows, {tt('poll_offered'):,} GETs scheduled, {tt('poll_wire'):,} received and replied to on the peer, {tt('poll_completed'):,} typed results verified; {tt('trap_sent'):,} trap datagrams sent, {tt('trap_received'):,} typed public deliveries. Missing / duplicate / out-of-order: {tt('trap_missing')} / {tt('trap_duplicates')} / {tt('trap_out_of_order')}. Warm-ups are excluded. E exposes no T-equivalent application drop counter; this is actual end-to-end delivery at the offered rate, not proof of loss immunity.",
        "",
        "| Arm / mode | GETs completed after next deadline | Dispatch lag p95 range (µs) | RSS sample max range (KiB) | Start→end RSS delta range (KiB) |",
        "|---|---:|---:|---:|---:|",
    ]
    for arm in ("T", "E"):
        for m in ("isolated", "mixed"):
            ords = [r for r in rows if (r["arm"], r["mode"]) == (arm, m)]

            def ran(k, d=0, ords=ords):
                z = [r[k] for r in ords]
                return f"{min(z):.{d}f}–{max(z):.{d}f}"

            lines += [
                f"| {arm} {m} | {sum(r['missed_completion_deadline'] for r in ords)} / {sum(r['poll_completed'] for r in ords)} | {ran('dispatch_late_p95_us', 1)} | {ran('rss_sampled_max_kib')} | {ran('rss_delta_kib')} |"
            ]
    lines += [
        "",
        "### Cross-build and same-build spread",
        "",
        "Each interval below is the range of the three adjacent T/E trial ratios for poll p95; each control is the later/earlier ratio of adjacent same-build trials. Numbers below 1 mean a smaller measurement for the numerator. The controls reuse trials and are descriptive, not statistical bounds.",
        "",
        "| Placement / mode | T/E paired p95 range | T/T control | E/E control |",
        "|---|---:|---:|---:|",
    ]
    for p in (1, 2):
        for m in ("isolated", "mixed"):
            x = val(p, m, "poll_wall_p95_us")
            lines += [
                f"| {p} {m} | {x['T_div_E_paired_min']:.3f}–{x['T_div_E_paired_max']:.3f} | {x['T_same_later_div_earlier']:.3f} | {x['E_same_later_div_earlier']:.3f} |"
            ]
    lines += [
        "",
        "### Adding bursts to the same process",
        "",
        "Within-worker mixed/isolated ratios below are the median of three ratios per arm and placement. Phase order reverses across placements. These ratios are not interchangeable with the interleaved T/E ratios.",
        "",
        "| Placement / arm | Poll p95 mixed/isolated | Window CPU mixed/isolated | Delivery intervals overlapping a poll |",
        "|---|---:|---:|---:|",
    ]
    for p in (1, 2):
        for arm in ("T", "E"):
            rr = [r for r in rows if (r["placement"], r["arm"]) == (p, arm)]
            group = {
                m: sorted((r for r in rr if r["mode"] == m), key=lambda r: r["rep"])
                for m in ("mixed", "isolated")
            }

            def ratio(k, group=group):
                return med(
                    [x[k] / y[k] for x, y in zip(group["mixed"], group["isolated"], strict=True)]
                )

            overlap = sum(r["traps_whose_delivery_window_overlaps_a_poll"] for r in group["mixed"])
            total = sum(r["trap_received"] for r in group["mixed"])
            lines += [
                f"| {p} {arm} | {ratio('poll_wall_p95_us'):.3f} | {ratio('process_cpu_ms'):.3f} | {overlap} / {total} |"
            ]

    def rs(k):
        return [r[k] for r in rows]

    lines += [
        "",
        f"Worker-core steal ranged {min(rs('worker_steal_pct')):.2f}–{max(rs('worker_steal_pct')):.2f}%; peer-core steal {min(rs('peer_steal_pct')):.2f}–{max(rs('peer_steal_pct')):.2f}%. Elapsed observed windows: {min(rs('elapsed_ms')):.1f}–{max(rs('elapsed_ms')):.1f} ms. Time-window RSS includes measurement buffers; a short trace cannot establish a leak or long-run steady-state memory. The loopback peer shares neither CPU nor address-space limit with the client. A 10 GET/s fixed ceiling is not throughput capacity.",
        "",
        "See [method and reproduction](README.md), [raw evidence](full.json), [per-trial metrics](full.csv), and [paired summary](paired.csv).",
    ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("evidence", type=Path)
    a = p.parse_args()
    print(write_report(json.loads(a.evidence.read_text())), end="")
