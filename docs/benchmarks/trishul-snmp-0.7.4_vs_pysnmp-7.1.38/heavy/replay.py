"""Offline validation, bounded-histogram latency quantiles, descriptive paired sweep summary."""

import argparse
import csv
import functools
import hashlib
import io
import json
from collections import Counter

from design import (
    ARMS,
    BASE,
    CAP,
    CASES,
    HERE,
    REP,
    SCHEMA,
    TABLES,
    TOTAL,
    TREE,
    Hist,
    expected,
    expected_returned,
    file_hashes,
    need,
    operations,
    quantile,
)


def schedule(mode):
    if mode == "smoke":
        return [("smoke", 0, 0, "TDE")]
    if mode == "full":
        return [("full", 0, 0, "EDT")]
    need(mode == "repeat", "invalid profile")
    return [
        (mode, i // 6, i, x)
        for i, x in enumerate(
            ("TT", "TDE", "DD", "DET", "EE", "ETD", "EE", "TED", "TT", "EDT", "DD", "DTE")
        )
    ]


def pos(x):
    return type(x) is int and x > 0


def usage(x):
    need(len(x) == 2 and all(pos(v) for v in x) and x[1] <= CAP // 1024, "CPU/peak RSS")


def monotonic(old, new):
    usage(new)
    need(all(y >= x for x, y in zip(old, new, strict=True)), "cumulative usage decreased")


def memory(o, old):
    monotonic(old, o["usage"])
    need(
        all(pos(o[k]) and o[k] <= CAP // 1024 for k in ("VmRSS", "VmSize"))
        and o["VmRSS"] <= o["VmSize"],
        "memory cap",
    )
    return o["usage"]


def guard(o, c):
    need(o["cpu"] == c and o["as_bytes"] == [CAP, CAP] and pos(o["threads"]), "limit/affinity")


def hist(h, n):
    bins = h["bins"]
    need(
        pos(n)
        and bins
        and all(len(x) == 2 and all(pos(v) for v in x) and Hist.bucket(x[0]) == x[0] for x in bins),
        "bad histogram",
    )
    need(
        [x[0] for x in bins] == sorted({x[0] for x in bins}) and sum(x[1] for x in bins) == n,
        "histogram sample count/order",
    )
    a, b, s = h["min_ns"], h["max_ns"], h["ns_sum"]
    need(
        pos(a)
        and pos(b)
        and pos(s)
        and a <= b
        and Hist.bucket(a) == bins[0][0]
        and Hist.bucket(b) == bins[-1][0],
        "hist min/max",
    )
    low = sum(max(lo, a) * c for lo, c in bins)
    high = sum(min(Hist.upper(lo), b) * c for lo, c in bins)
    need(low <= s <= high, "hist sum inconsistent with bins")


@functools.lru_cache(maxsize=128)
def oracle(profile, block, case):
    return (
        expected(profile, block, case),
        expected_returned(profile, block, case),
        sum(1 for _ in operations(profile, block, case)),
    )


def validate(d):
    need(
        d["schema"] == SCHEMA
        and d["base"] == BASE
        and d["tree"] == TREE
        and d["files"] == file_hashes(),
        "source identity",
    )
    need(
        d["design"]
        == {"table_rows": TOTAL, "tables": TABLES, "sentinels": REP, "bulk_repetitions": REP},
        "fixture design",
    )
    plan = schedule(d["profile"])
    need(len(plan) == len(d["blocks"]), "missing block")
    lock = json.loads((HERE.parent / "wheels.lock").read_bytes())
    need(d["baseline_wheels"] == {r["file"]: r["sha256"] for r in lock}, "wheel hashes")
    want = {
        a: {
            r["package"]: [r["version"], *r["payload"]]
            for r in lock
            if r["role"] == ("local" if a == "T" else "runtime")
        }
        for a in ARMS
    }
    ctrl = d["controller"]
    cc = ctrl["guard"]["cpu"]
    guard(ctrl["guard"], cc)
    guard(ctrl["end_guard"], cc)
    usage(ctrl["usage"])
    need(ctrl["negative_cap"] == "ENOMEM", "controller cap")
    cpu0 = None
    prev_placement = None
    fx_old = None
    counts = Counter()
    need(d["host"]["system"] == "Linux" and d["host"]["allowed_cpus"] >= 3, "host")
    py = list(map(int, d["host"]["python"].split(".")))
    for (profile, p, b, seq), bk in zip(plan, d["blocks"], strict=True):
        need(
            [bk["profile"], bk["placement"], bk["index"], bk["order"]] == [profile, p, b, seq],
            "schedule mismatch",
        )
        c, f = bk["cpus"]
        need(len({c, f, cc}) == 3, "CPU placement")
        if cpu0 is None:
            cpu0 = (c, f)
        need((c, f) == (cpu0 if p == 0 else cpu0[::-1]), "CPU swap")
        fx = bk["fixture"]
        guard(fx["guard"], f)
        need(
            fx["packages"] == want["T"]
            and fx["negative_cap"] == "ENOMEM"
            and fx["table_count"] == TABLES
            and fx["accessible_rows"] == TOTAL
            and fx["sentinel_rows"] == REP,
            "fixture identity/cap",
        )
        if p != prev_placement:
            fx_old = fx["usage"]
            usage(fx_old)
            prev_placement = p
        need("".join(w["arm"] for w in bk["workers"]) == seq, "worker order")
        for w in bk["workers"]:
            a = w["arm"]
            i = w["initial"]
            s = w["setup"]
            final = w["final"]
            guard(i["guard"], c)
            need(i["ready"] and i["negative_cap"] == "ENOMEM", "worker cap")
            old = memory(i["base_memory"], [0, 0])
            guard(s["guard"], c)
            old = memory(s["setup_memory"], old)
            need([v["client"]["case"] for v in w["phases"]] == list(CASES), "incomplete phases")
            for phase in w["phases"]:
                v = phase["client"]
                wire = phase["fixture"]
                case = v["case"]
                exp, ret, n = oracle(profile, b, case)
                need(
                    v["complete"] and v["returned"] == ret and v["operations"] == n,
                    "incomplete/incorrect client",
                )
                guard(v["guard"], c)
                old = memory(v["before"], old)
                old = memory(v["after"], old)
                for j, key in enumerate(("wall_hist", "cpu_hist")):
                    hist(v[key], n)
                    need(
                        pos(v["sweep_ns"][j]) and v["sweep_ns"][j] >= v[key]["ns_sum"],
                        "sweep accounting",
                    )
                req = exp["counts"]["requests"]
                need(
                    wire["counts"] == exp["counts"]
                    and wire["sha256"] == exp["sha256"]
                    and wire["rx"] == wire["tx"] == req
                    and wire["errors"] == 0
                    and wire["complete"]
                    and wire["sources"] == 1,
                    "wire count/shape/typed rows",
                )
                guard(wire["guard"], f)
                monotonic(fx_old, wire["usage"])
                fx_old = wire["usage"]
                if case != "warm":
                    counts["sweeps"] += 1
                    counts["operations"] += n
                    counts["delivered"] += ret["rows"]
                    counts["exchanges"] += req
                    counts["wire_rows"] += wire["counts"]["reply_varbinds"]
                else:
                    counts["warm_exchanges"] += req
            guard(final["guard"], c)
            memory(final["final_memory"], old)
            need(
                final["done"] and final["packages"] == want[a] and final["python"] == py,
                "worker identity",
            )
            bound = w["worker_boundary"]
            guard(bound["guard"], f)
            need(bound["worker_sources"] == 1, "worker socket reuse")
            monotonic(fx_old, bound["usage"])
            fx_old = bound["usage"]
            need(
                len(w["ticks"]) == 2
                and all(
                    len(x) == 2 and pos(x[0]) and type(x[1]) is int and 0 <= x[1] <= x[0]
                    for x in w["ticks"]
                ),
                "steal ticks",
            )
            counts["workers"] += 1
        ending = bk["index"] == plan[-1][2] or profile == "repeat" and b == 5
        need(("fixture_end" in bk) == ending, "fixture shutdown")
        if ending:
            end = bk["fixture_end"]
            guard(end["guard"], f)
            monotonic(fx_old, end["usage"])
            need(end["rx"] == end["tx"] == end["errors"] == end["sources"] == 0, "late packets")
    return dict(counts)


def phase(w, n):
    return next(p["client"] for p in w["phases"] if p["client"]["case"] == n)


def summaries(d):
    rows = []
    for block in d["blocks"]:
        for w in block["workers"]:
            for item in w["phases"]:
                c, f = item["client"], item["fixture"]
                if c["case"] == "warm":
                    continue
                n = c["operations"]
                ms = c["sweep_ns"][0] / 1e6
                p50 = quantile(c["wall_hist"], 0.5)
                p95 = quantile(c["wall_hist"], 0.95) if n >= 20 else ("", "")
                rows.append(
                    dict(
                        profile=d["profile"],
                        placement=block["placement"],
                        block=block["index"],
                        order=block["order"],
                        arm=w["arm"],
                        case=c["case"],
                        operations=n,
                        delivered=c["returned"]["rows"],
                        requests=f["rx"],
                        wire_rows=f["counts"]["reply_varbinds"],
                        sweep_wall_ns=c["sweep_ns"][0],
                        sweep_cpu_ns=c["sweep_ns"][1],
                        latency_p50_low_ns=p50[0],
                        latency_p50_high_ns=p50[1],
                        latency_p95_low_ns=p95[0],
                        latency_p95_high_ns=p95[1],
                        operations_per_s=round(n * 1000 / ms, 3),
                        delivered_per_s=round(c["returned"]["rows"] * 1000 / ms, 3),
                        wire_requests_per_s=round(f["rx"] * 1000 / ms, 3),
                        before_rss_kib=c["before"]["usage"][1],
                        after_rss_kib=c["after"]["usage"][1],
                        after_vm_kib=c["after"]["VmSize"],
                        fixture_peak_rss_kib=f["usage"][1],
                    )
                )
    return rows


def csv_text(d):
    rows = summaries(d)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("profile", choices=["smoke", "repeat", "full", "all"], default="all", nargs="?")
    p.add_argument("--reference", action="store_true")
    p.add_argument("--write-csv", action="store_true")
    a = p.parse_args()
    profiles = ["smoke", "repeat", "full"] if a.profile == "all" else [a.profile]
    if a.reference:
        h = json.loads((HERE / "evidence.sha256.json").read_bytes())
        need(
            set(h) == {"smoke.json", "full.json", "repeat.json", "full.csv", "repeat.csv"},
            "missing frozen evidence keys",
        )
        for n, digest in h.items():
            need(
                hashlib.sha256((HERE / n).read_bytes()).hexdigest() == digest,
                "artifact checksum " + n,
            )
    for profile in profiles:
        f = HERE / f"{profile}.json"
        d = json.loads(f.read_bytes())
        need(d["profile"] == profile, "file identity")
        print(profile, json.dumps(validate(d), sort_keys=True))
        if profile != "smoke":
            csv = csv_text(d)
            f = HERE / f"{profile}.csv"
            if a.write_csv:
                with f.open("x", newline="") as out:
                    out.write(csv)
            if a.reference:
                need(f.read_bytes() == csv.encode(), "CSV replay")


if __name__ == "__main__":
    main()
