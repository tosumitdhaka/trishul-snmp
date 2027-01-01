"""Strictly verify every serial process, cold/warm row and resource guard, then regenerate CSV."""

import argparse
import csv
import io
import json
import math
import statistics as st
from pathlib import Path

from design import (
    BASE,
    CAP,
    MARKERS,
    MEASURED,
    MODES,
    OID,
    PRIMERS,
    TREE,
    VALUE,
    count_shape,
    expected_install,
    identities,
    need,
    order,
    schedule,
)


def ni(x):
    return type(x) is int and x >= 0


def vec(x, n):
    return type(x) is list and len(x) == n and all(ni(t) for t in x)


def positive_pair(x):
    return vec(x, 2) and min(x) > 0


def p95(xs):
    return sorted(xs)[math.ceil(0.95 * len(xs)) - 1]


def guard(g, cpu, fixture=False):
    need(
        g["cpu"] == cpu and g["as_bytes"] == [CAP, CAP] and ni(g["threads"]) and g["threads"] >= 1,
        "affinity/thread/cap",
    )
    if fixture:
        need(ni(g["rss_hwm_kib"]) and 0 < g["rss_hwm_kib"] <= (CAP // 1024), "fixture RSS")


def validate(obj, kind):
    need(
        obj["kind"] == kind
        and obj["schema"] == 1
        and obj["source"] == BASE
        and obj["tree"] == TREE,
        "kind/source",
    )
    need(obj["ids"] == identities(), "methodology provenance")
    cpus = obj["cpus"]
    avail = obj["available_cpus"]
    need(
        vec(cpus, 2)
        and len(set(cpus)) == 2
        and type(avail) is list
        and sorted(set(avail)) == avail
        and set(cpus) <= set(avail),
        "CPU placement",
    )
    need(
        obj["python"].startswith("3.12.") and obj["machine"] == "x86_64" and bool(obj["kernel"]),
        "host runtime",
    )
    smoke = kind == "smoke"
    primers, count = (1, 2) if smoke else (PRIMERS, MEASURED)
    design = [
        (p, b, m, s, a)
        for p in range(1 if smoke else 2)
        for b, g in enumerate(schedule(p, smoke))
        for m in order(p, b)
        for s, a in enumerate(g)
    ]
    need(len(design) == len(obj["rows"]), "missing or extra processes")
    for (p, b, m, s, a), row in zip(design, obj["rows"], strict=True):
        need(
            (row["placement"], row["block"], row["mode"], row["slot"], row["arm"])
            == (p, b, m, s, a),
            "unbalanced or reordered processes",
        )
        cc, fc = cpus if p == 0 else cpus[::-1]
        w = row["worker"]
        need(w["runtime"] == obj["runtime"], "interpreter identity")
        guard(w["guard"], cc)
        guard(w["post"], cc)
        guard(row["relay_guard"], fc)
        for key in ("fixture_start", "fixture_end"):
            guard(row[key], fc, True)
        need(
            row["fixture_end"]["rss_hwm_kib"] >= row["fixture_start"]["rss_hwm_kib"],
            "decreasing fixture peak",
        )
        need(
            w["negative"] == "ENOMEM" and w["install"] == expected_install(a), "install/lower limit"
        )
        need(
            w["answer"] == {"oid": list(OID), "type": "OCTET STRING", "ascii": VALUE.decode()}
            and w["verified"] == [1, primers, count]
            and ni(w["errors"])
            and ni(w["timeouts"])
            and w["errors"] == w["timeouts"] == 0,
            "typed result/error",
        )
        times = w["samples"]
        d = w["diagnostics_ns"]
        need(
            set(times) == {"cold", "warm"}
            and len(times["cold"]) == 1
            and len(times["warm"]) == count
            and all(positive_pair(x) for xs in times.values() for x in xs),
            "sample count/times",
        )
        need(
            set(d) == {"import", "construct_and_ready", "first_public_get"}
            and all(positive_pair(x) for x in d.values())
            and all(
                d["construct_and_ready"][j] + d["first_public_get"][j] <= times["cold"][0][j]
                for j in (0, 1)
            ),
            "cold scope",
        )
        u = w["usage_us_kib"]
        need(
            set(u) == {"baseline", "cold", "warm"}
            and all(positive_pair(x) for x in u.values())
            and all(u["baseline"][i] <= u["cold"][i] <= u["warm"][i] for i in (0, 1))
            and u["warm"][1] <= CAP // 1024,
            "worker resource usage",
        )
        wire = row["wire_levels"]
        need(set(wire) == set(MARKERS), "missing packet stage")
        for marker in MARKERS:
            expected = count_shape(m, marker, count, primers)
            if marker == "cold":
                levels = wire[marker]
                normal = [[0, 0], expected[-1]]
                need(
                    2 <= len(levels) <= 5
                    and [0, 0] in levels
                    and levels[-1] == expected[-1]
                    and all(v in normal for v in levels),
                    "invalid cold packet classes",
                )
            else:
                need(wire[marker] == expected, "steady-state discovery/packet mismatch")
        ticks = row["ticks"]
        need(len(ticks) == 2 and all(len(x) == 2 for x in ticks), "CPU ticks")
        for i in (0, 1):
            a1, a2 = (t[i] for t in ticks)
            need(
                vec(a1, 2) and vec(a2, 2) and 0 <= a2[1] - a1[1] <= a2[0] - a1[0], "CPU tick deltas"
            )
    return obj["rows"]


def flat(rows, case, j):
    return [x[j] for r in rows for x in r["worker"]["samples"][case]]


def summary(obj, kind="full"):
    rows = validate(obj, kind)
    out = io.StringIO(newline="")
    fields = (
        "placement",
        "mode",
        "case",
        "arm",
        "workers",
        "observations",
        "wall_p50_us",
        "wall_p95_us",
        "cpu_p50_us",
        "cpu_p95_us",
        "client_hwm_p50_kib",
        "client_hwm_max_kib",
        "fixture_hwm_max_kib",
        "requests",
        "replies",
        "compared_mixed_pairs",
        "paired_T_E_wall_p50",
        "paired_T_E_cpu_p50",
        "paired_T_E_wall_p95",
        "paired_T_E_cpu_p95",
        "T_T_wall_p50_min_max",
        "E_E_wall_p50_min_max",
        "client_steal_pct_min_max",
        "fixture_cpu_steal_pct_min_max",
        "errors",
        "timeouts",
    )
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(fields)
    for p in sorted({r["placement"] for r in rows}):
        for m in MODES:
            rr = [r for r in rows if r["placement"] == p and r["mode"] == m]
            for case in ("cold", "warm"):
                pairs = {"TE": [], "TT": [], "EE": []}
                for left, right in zip(rr[::2], rr[1::2], strict=True):
                    if left["wire_levels"][case] != right["wire_levels"][case]:
                        continue
                    a, b = left, right
                    if a["arm"] == "E" and b["arm"] == "T":
                        a, b = b, a
                    key = a["arm"] + b["arm"]
                    pairs[key].append(
                        [
                            q(flat([a], case, j)) / q(flat([b], case, j))
                            for q in (st.median, p95)
                            for j in (0, 1)
                        ]
                    )
                if case == "cold" and len({str(r["wire_levels"]["cold"]) for r in rr}) != 1:
                    pairs["TE"] = []  # never compare mixed cold discovery policies

                def wrange(key):
                    xs = [x[0] for x in pairs[key]]
                    return "/".join(f"{f(xs):.3f}" for f in (min, max)) if xs else "NA"

                def value(k):
                    return f"{st.median(x[k] for x in pairs['TE']):.3f}" if pairs["TE"] else "NA"

                for arm in ("T", "E"):
                    aa = [r for r in rr if r["arm"] == arm]
                    vals = [flat(aa, case, j) for j in (0, 1)]
                    rss = [r["worker"]["usage_us_kib"][case][1] for r in aa]
                    exchanges = sum(len(r["wire_levels"][case]) for r in aa)

                    def noise(i):
                        pct = []
                        for r in aa:
                            a, b = (t[i] for t in r["ticks"])
                            if b[0] > a[0]:
                                pct.append(100 * (b[1] - a[1]) / (b[0] - a[0]))
                        return "/".join(f"{f(pct):.1f}" for f in (min, max)) if pct else "NA"

                    writer.writerow(
                        [
                            p,
                            m,
                            case,
                            arm,
                            len(aa),
                            len(vals[0]),
                            *[f"{q(v) / 1000:.3f}" for v in vals for q in (st.median, p95)],
                            st.median(rss),
                            max(rss),
                            max(r["fixture_end"]["rss_hwm_kib"] for r in aa),
                            exchanges,
                            exchanges,
                            len(pairs["TE"]),
                            *[value(k) for k in range(4)],
                            wrange("TT"),
                            wrange("EE"),
                            noise(0),
                            noise(1),
                            0,
                            0,
                        ]
                    )
    return out.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--check", type=Path, help="require exact canonical CSV equality")
    args = parser.parse_args()
    table = summary(json.loads(args.raw.read_text()), "smoke" if args.smoke else "full")
    if args.check:
        need(args.check.read_bytes() == table.encode(), "CSV differs")
        print("Strict replay and canonical CSV match.")
    else:
        print(table, end="")


if __name__ == "__main__":
    main()
