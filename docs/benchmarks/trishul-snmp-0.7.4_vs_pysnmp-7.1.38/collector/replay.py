"""Validate every recorded process/window, then regenerate one row per measured window."""

import argparse
import csv
import itertools
import json
import math
import statistics
import sys
from itertools import pairwise
from pathlib import Path

from common import BURST, PER, SCH, SEC, M, b, inputs, poll_row, stamp, trap_rows


def guard(g, c):
    b.need(
        g["cpu"] == c
        and g["as_bytes"] == [b.CAP, b.CAP]
        and type(g["threads"]) is int
        and g["threads"] >= 1,
        "limit proof",
    )


def neg(g, c):
    guard(g["limits"], c)
    b.need(g["negative_cap"] == "ENOMEM", "mapping negative control")


def osguard(g, c):
    b.need(g == {"as_bytes": [b.CAP, b.CAP], "thread_cpu_sets": [[c]]}, "external limit proof")


def numbers(xs, n):
    return type(xs) is list and len(xs) == n and all(type(x) is int for x in xs)


def cumulative(stages):
    b.need(
        all(numbers(v, 2) and v[0] >= 0 and 0 < v[1] <= b.CAP // 1024 for v in stages),
        "invalid cumulative CPU or peak RSS above address-space limit",
    )
    b.need(
        all(q[0] >= p[0] and q[1] >= p[1] for p, q in pairwise(stages)),
        "cumulative CPU or peak RSS decreased",
    )


def quant(xs, pct):
    if not xs:
        return None
    if pct == 50:
        return statistics.median(xs)
    return sorted(xs)[math.ceil(len(xs) * pct / 100) - 1]


def phase_ok(ph, arm, c, f):
    s = ph["seconds"]
    x, y = ph["worker"], ph["peer"]
    a = x["polls"]
    h = y["polls"]
    offered = y["sent"]
    taken = x["received"]
    qs = list(range(1, s * (SEC // PER) + 1))
    notices = list(range(1, (s * BURST if ph["mode"] == "mixed" else 0) + 1))
    b.need(x["errors"] == y["errors"] == [], "unexpected errors")
    b.need(
        [z[0] for z in a] == [z[0] for z in h] == qs, "unexpected GET wire / completion sequence"
    )
    b.need(
        [z[0] for z in offered] == [z[0] for z in taken] == notices,
        "trap loss, reorder or duplicate",
    )
    b.need(
        x["poll_digest"] == b.digest([poll_row(i) for i in qs])
        and x["trap_digest"] == b.digest([trap_rows(i) for i in notices]),
        "typed result digest",
    )
    b.need(y["sources"] == 1 and y["shared_port"] is (arm == "E"), "supported socket topology")
    b.need(x["public_drops"] == ([0, 0] if arm == "T" else None), "public listener drops")
    guard(x["guard"], c)
    guard(y["guard"], f)
    b.need(
        all(numbers(z, 2) and z[0] > 0 and 0 <= z[1] <= z[0] for z in ph["ticks"])
        and len(ph["ticks"]) == 3,
        "per-core ticks",
    )
    for z, k in zip(a, h, strict=True):
        b.need(
            numbers(z, 4)
            and numbers(k, 5)
            and z[2] - z[1] > 0
            and z[3] > 0
            and z[1] >= (z[0] - 1) * PER
            and z[1] <= k[1] <= z[2]
            and k[1] <= k[2]
            and 0 < k[3] < 65508
            and 0 < k[4] < 65508,
            "window/fixture ordering",
        )
    b.need(
        all(a[j][1] >= a[j - 1][2] and h[j][1] >= h[j - 1][2] for j in range(1, len(a))),
        "non-serial polling",
    )
    for z, k in zip(offered, taken, strict=True):
        due = ((z[0] - 1) // BURST * SCH["burst_period_slots"] + SCH["burst_offset_slots"]) * PER
        b.need(
            numbers(z, 4)
            and numbers(k, 2)
            and z[1] >= due
            and z[1] <= z[2]
            and k[1] >= z[1]
            and 0 < z[3] < 65508,
            "fixture offering / public delivery timestamps",
        )
    b.need(
        all(
            offered[j][1] >= offered[j - 1][2] and taken[j][1] >= taken[j - 1][1]
            for j in range(1, len(taken))
        ),
        "nonmonotone bursts",
    )
    mem = x["rss"]
    b.need(
        len(mem) == s + 1
        and all(
            numbers(z, 2) and 0 < z[1] <= b.CAP // 1024 and z[0] >= idx * SEC
            for idx, z in enumerate(mem)
        )
        and all(mem[j][0] >= mem[j - 1][0] for j in range(1, len(mem))),
        "RSS schedule",
    )
    b.need(
        numbers(x["window"], 3)
        and 0 <= x["window"][0] <= a[0][1]
        and x["window"][1] >= max(s * SEC, a[-1][2], mem[-1][0])
        and x["window"][2] > 0
        and 0 < x["peak_rss_kib"] <= b.CAP // 1024
        and x["peak_rss_kib"] == x["usage"][1],
        "window clocks",
    )


def validate(o):
    design = SCH[o["profile"]]
    b.need(
        o["schema"] == 1
        and o["contract"] == M["contract"]
        and o["base"] == b.BASE
        and o["study_anchor"] == "4af6a1f7f79a3da8a1d9834e056253fd31913a2d"
        and o["runtime_tree"] == b.TREE
        and o["wheels"] == inputs()
        and o["files"] == stamp(),
        "provenance or changed scripts",
    )
    h = o["host"]
    cc, fc, ctrl = h["cpus"]
    b.need(
        len(set(h["cpus"])) == 3
        and len(h["package_core"]) == 3
        and (
            all(v is None for v in h["package_core"])
            or (
                all(numbers(v, 2) for v in h["package_core"])
                and len({tuple(v) for v in h["package_core"]}) == 3
            )
        )
        and h["loopback"] == "127.0.0.1"
        and h["clock"] == "CLOCK_MONOTONIC"
        and h["ticks_per_second"] > 0
        and h["logical_available"] >= 3,
        "host",
    )
    ctl = o["controller"]
    neg(ctl["before"], ctrl)
    neg(ctl["after"], ctrl)
    osguard(ctl["external"], ctrl)
    rr = o["runs"]
    b.need(len(rr) == sum(map(len, design["placements"])), "incomplete matrix")
    lock = json.loads((Path(__file__).resolve().parent.parent / "wheels.lock").read_text())
    packages = {
        a: {
            r["package"]: [r["version"], *r["payload"]]
            for r in lock
            if r["role"] == ("local" if a == "T" else "runtime")
        }
        for a in ("T", "E")
    }
    ix = 0
    wire_reference = {}
    for k, arms in enumerate(design["placements"]):
        c, f = (cc, fc) if k == 0 else (fc, cc)
        for j, a in enumerate(arms):
            w = rr[ix]
            ix += 1
            b.need(
                [w["placement"], w["index"], w["arm"], w["cores"]] == [k, j, a, [c, f, ctrl]],
                "schedule/order",
            )
            for role, id, core in (("worker", a, c), ("peer", "T", f)):
                r = w[role]
                e = w[role + "_end"]
                b.need(
                    r["ready"] is True and r["packages"] == packages[id] and e["errors"] == [],
                    "runtime origin or errors",
                )
                neg(r["guard"], core)
                neg(e["end"], core)
            b.need(
                w["setup"]["setup"] is True
                and w["peer"]["origins"] == ["trishul_snmp"]
                and w["setup"]["origins"]
                == (["trishul_snmp"] if a == "T" else ["pysnmp", "pyasn1"]),
                "setup origins",
            )
            guard(w["setup"]["guard"], c)
            for pairs in (w["os_before"], w["os_armed"], w["os_after"]):
                for g, core in zip(pairs, [c, f], strict=True):
                    osguard(g, core)
            for role in ("worker", "peer"):
                stages = [w[role]["usage"]]
                if role == "worker":
                    stages.append(w["setup"]["usage"])
                stages.extend(ph[role]["usage"] for ph in w["phases"])
                stages.append(w[role + "_end"]["usage"])
                cumulative(stages)
            plan = [("warm", "mixed", SCH["warm_seconds"])] + [
                ("timed", m, design["seconds"]) for m in SCH["phase_orders"][k]
            ]
            for ph, meta in zip(w["phases"], plan, strict=True):
                b.need((ph["type"], ph["mode"], ph["seconds"]) == meta, "phase plan mismatch")
                phase_ok(ph, a, c, f)
                key = (ph["mode"], ph["seconds"])
                wire = ph["peer"]["trap_wire_hash"]
                b.need(
                    isinstance(wire, str)
                    and len(wire) == 64
                    and all(v in "0123456789abcdef" for v in wire)
                    and (ph["mode"] != "isolated" or wire == b.digest([]))
                    and wire_reference.setdefault(key, wire) == wire,
                    "fixture trap wire bytes varied across matched trials",
                )
    return o


def metrics(w, ph):
    x, y = ph["worker"], ph["peer"]
    polls, notifs, offers = x["polls"], x["received"], y["sent"]
    dur = [z[2] - z[1] for z in polls]
    cp = [z[3] for z in polls]
    late = [z[1] - (z[0] - 1) * PER for z in polls]
    traplag = [k[1] - z[1] for k, z in zip(notifs, offers, strict=True)]
    offerlag = [
        z[1] - (((z[0] - 1) // BURST) * SCH["burst_period_slots"] + SCH["burst_offset_slots"]) * PER
        for z in offers
    ]
    seen = [z[0] for z in notifs]
    d = {
        "placement": w["placement"] + 1,
        "rep": w["index"] + 1,
        "arm": w["arm"],
        "mode": ph["mode"],
        "seconds": ph["seconds"],
        "poll_offered": ph["seconds"] * (SEC // PER),
        "poll_wire": len(y["polls"]),
        "poll_completed": len(polls),
        "missed_completion_deadline": sum(z[2] > z[0] * PER for z in polls),
        "missed_dispatch_slot": sum(t > PER for t in late),
        "trap_scheduled": (ph["seconds"] * BURST if ph["mode"] == "mixed" else 0),
        "trap_sent": len(offers),
        "trap_received": len(notifs),
        "trap_missing": len(set(range(1, len(offers) + 1)) - set(seen)),
        "trap_duplicates": len(seen) - len(set(seen)),
        "trap_out_of_order": sum(b < a for a, b in itertools.pairwise(seen)),
        "traps_whose_delivery_window_overlaps_a_poll": sum(
            any(a <= k[1] and z[1] <= e for _, a, e, _ in polls)
            for z, k in zip(offers, notifs, strict=True)
        ),
        "elapsed_ms": (x["window"][1] - x["window"][0]) / 1e6,
        "process_cpu_ms": x["window"][2] / 1e6,
        "rss_start_kib": x["rss"][0][1],
        "rss_end_kib": x["rss"][-1][1],
        "rss_sampled_max_kib": max(z[1] for z in x["rss"]),
        "rss_delta_kib": x["rss"][-1][1] - x["rss"][0][1],
        "lifetime_peak_kib": x["peak_rss_kib"],
        "worker_steal_pct": 100 * ph["ticks"][0][1] / ph["ticks"][0][0],
        "peer_steal_pct": 100 * ph["ticks"][1][1] / ph["ticks"][1][0],
    }
    for label, series in (
        ("poll_wall", dur),
        ("poll_process_cpu", cp),
        ("dispatch_late", late),
        ("trap_delivery", traplag),
        ("trap_offer_late", offerlag),
    ):
        for p in (50, 95):
            v = quant(series, p)
            d[f"{label}_p{p}_us"] = None if v is None else v / 1000
    return d


def table(o):
    validate(o)
    return [metrics(w, ph) for w in o["runs"] for ph in w["phases"] if ph["type"] == "timed"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("evidence", type=Path)
    p.add_argument("--csv", type=Path)
    a = p.parse_args()
    rows = table(json.loads(a.evidence.read_text()))
    f = a.csv.open("x", newline="") if a.csv else sys.stdout
    try:
        out = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        out.writeheader()
        out.writerows(rows)
    finally:
        if a.csv:
            f.close()


if __name__ == "__main__":
    main()
