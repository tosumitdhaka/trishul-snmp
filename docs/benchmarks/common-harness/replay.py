"""Strict offline replay against an independently supplied config and current harness sources."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from configuration import load_config, public, sources
from contract import (
    BATCH,
    FAMILIES,
    VERSION,
    digest,
    expected_wire,
    need,
    pack,
    schedule,
    valid_resources,
    workload,
)
from run import checked_status
from supervisor import valid_diag


def verify_batch(case, samples, meta):
    width, depth = BATCH[case]
    need(
        set(meta) == {"ns", "tasks", "per_task", "peak_outstanding"}
        and (meta["tasks"], meta["per_task"]) == (width, depth),
        "batch shape",
    )
    need(len(meta["ns"]) == 2 and all(type(x) is int and x > 0 for x in meta["ns"]), "batch clocks")
    edge = []
    last = [-1] * width
    for i, s in enumerate(samples):
        start, end = s["window_ns"]
        need(
            s["slot"] == i
            and type(start) is int
            and type(end) is int
            and 0 <= start < end <= meta["ns"][0]
            and end - start == s["ns"][0]
            and start >= last[i // depth],
            "per-task order/nonoverlap",
        )
        last[i // depth] = end
        edge.extend(((start, 1), (end, -1)))
    active = peak = 0
    for _, v in sorted(edge):
        active += v
        peak = max(peak, active)
    need(active == 0 and peak == meta["peak_outstanding"] == width, "observed call overlap")


def verify(c, raw):
    need(
        set(raw)
        == {
            "schema",
            "config",
            "sources",
            "cpus",
            "families",
            "installed_payloads",
            "controller_start",
            "host",
            "jobs",
            "controller_end",
        },
        "top-level schema",
    )
    need(
        raw["config"] == public(c) and raw["schema"] == VERSION,
        "different lock, public adapter or profile",
    )
    need(
        raw["sources"] == sources() and pack(raw["families"]) == pack(FAMILIES),
        "source/profile identity",
    )
    h = raw["host"]
    need(
        set(h)
        == {"machine", "system", "kernel", "cpu_model", "controller_python", "interpreter_sha256"}
        and h["system"] == "Linux"
        and all(isinstance(x, str) and 0 < len(x) < 256 for x in h.values())
        and re.fullmatch("[0-9a-f]{64}", h["interpreter_sha256"]),
        "host provenance",
    )
    cpus = raw["cpus"]
    need(
        len(cpus) == len(set(cpus)) == 3 and all(type(i) is int and i >= 0 for i in cpus),
        "CPU placement",
    )
    need(
        all(valid_resources(raw[k], cpus[2]) for k in ("controller_start", "controller_end")),
        "controller guard",
    )
    ids = [a["id"] for a in c["participants"]]
    arms = {a["id"]: a for a in c["participants"]}
    need(set(raw["installed_payloads"]) == set(ids), "participant inventory")
    for a in c["participants"]:
        art = raw["installed_payloads"][a["id"]]
        need(set(art) == {r["package"] for r in a["wheels"]}, "wheel inventory")
        for r in a["wheels"]:
            ver, n, h = art[r["package"]]
            need(r.get("payload", [n, h]) == [n, h], "payload differs from wheel lock")
            need(
                ver == r["version"]
                and type(n) is int
                and n > 0
                and re.fullmatch("[0-9a-f]{64}", h),
                "installed wheel",
            )
    order = schedule(ids, c["placements"])
    need(len(order) == len(raw["jobs"]), "partial or extra schedule")
    counts = Counter()
    unexpected = 0
    timed = 0
    wire_count = 0
    bindings = 0
    identities = {}
    prev = 0
    for slot, job in zip(order, raw["jobs"], strict=True):
        lo, hi = job["window_ns"]
        need(
            type(lo) is int and type(hi) is int and 0 <= prev <= lo < hi,
            "overlapping/invalid job windows",
        )
        prev = hi
        diag = job["diagnostics"]
        need(
            set(diag) <= {"worker.py", "fixture.py"} and all(valid_diag(d) for d in diag.values()),
            "diagnostic receipts",
        )
        start_ticks, end_ticks = job["ticks"]
        need(
            len(start_ticks) == len(end_ticks) == 2
            and all(
                len(q) == 2 and all(type(v) is int and v >= 0 for v in q) and q[0] >= q[1]
                for q in [*start_ticks, *end_ticks]
            ),
            "CPU tick evidence",
        )
        need(
            all(
                0 <= b[1] - a[1] <= b[0] - a[0] for a, b in zip(start_ticks, end_ticks, strict=True)
            ),
            "CPU steal deltas",
        )
        if "failure" in job:
            need(
                list(slot) == list(job["slot"])
                and job["failure"]
                in ("process-timeout", "process-or-protocol-error", "stderr-output"),
                "invalid failed slot",
            )
            need(
                [x["case"] for x in job["cells"]] == c["cases"][: len(job["cells"])],
                "failed slot prefix",
            )
            unexpected += 1
            counts["failed-job"] += 1
            continue
        need(
            set(job)
            == {
                "slot",
                "cells",
                "fixture_start",
                "diagnostics",
                "ticks",
                "worker_start",
                "worker_end",
                "fixture_end",
                "window_ns",
            }
            and list(slot) == list(job["slot"]),
            "serial job/control schedule",
        )
        p, _kind, _b, aid = slot
        a = arms[aid]
        cc, fc = cpus[:2] if p == 0 else cpus[1::-1]
        need(
            set(diag) == {"fixture.py", "worker.py"} and all(not d["bytes"] for d in diag.values()),
            "child was not clean",
        )
        start = job["worker_start"]
        end = job["worker_end"]
        need(
            valid_resources(job["fixture_start"], fc)
            and valid_resources(start["guard"], cc)
            and end["done"] is True
            and valid_resources(end["guard"], cc),
            "worker/fixture guard",
        )
        need(start["installed"] == raw["installed_payloads"][aid], "installed payload identity")
        py = [start["python"], start["implementation"], start["interpreter_sha256"]]
        need(
            len(py[0]) == 3
            and all(type(i) is int and i >= 0 for i in py[0])
            and isinstance(py[1], str)
            and bool(py[1])
            and re.fullmatch("[0-9a-f]{64}", py[2]),
            "interpreter provenance",
        )
        need(
            identities.setdefault(aid, py) == py
            and (not a.get("python_sha256") or py[2] == a["python_sha256"]),
            "unstable or wrong interpreter",
        )
        need([x["case"] for x in job["cells"]] == c["cases"], "missing or reordered cells")
        previous_rss = 0
        for cell in job["cells"]:
            case = cell["case"]
            _, rows = workload(case)
            st = cell["status"]
            reason = cell["reason"]
            snap = cell["fixture"]
            samples = cell["samples"]
            need(
                st in ("ok", "unsupported", "error", "mismatch")
                and valid_resources(snap["guard"], fc),
                "cell/fixture",
            )
            rss = cell["maxrss_kib"]
            need(
                type(rss) is int and 0 < rss <= 1 << 20 and rss >= previous_rss,
                "monotone RSS under cap",
            )
            previous_rss = rss
            need(cell["outcome"] == checked_status(cell, snap), "invented cell outcome")
            need(
                type(snap["sources"]) is int
                and snap["sources"] >= 0
                and type(snap["fixture_errors"]) is int
                and snap["fixture_errors"] >= 0,
                "fixture counters",
            )
            need(
                type(snap["wire"]["exchanges"]) is int
                and snap["wire"]["exchanges"] >= 0
                and type(snap["wire"]["wire_rows"]) is int
                and snap["wire"]["wire_rows"] >= 0
                and re.fullmatch("[0-9a-f]{64}", snap["wire"]["sha256"]),
                "wire evidence",
            )
            n = len(rows) if case in BATCH else (1 if case == "first-get1" else c["samples"] + 1)
            if case in BATCH and st == "ok":
                verify_batch(case, samples, cell["batch"])
            elif case not in BATCH or st == "unsupported":
                need(cell["batch"] is None, "unexpected batch metrics")
            need(len(samples) <= n, "extra observations")
            if st == "ok":
                need(len(samples) == n and reason is None, "incomplete success")
            elif st == "unsupported":
                need(
                    not samples
                    and isinstance(reason, str)
                    and re.fullmatch("[a-z0-9-]{1,60}", reason),
                    "unsupported evidence",
                )
            else:
                need(
                    reason
                    in ("timeout", "runtime-error", "public-result", "typed-result", "concurrency"),
                    "error class",
                )
            for i, s in enumerate(samples):
                phase = "timed" if case in BATCH or case == "first-get1" or i > 0 else "warmup"
                expected_rows = [rows[i]] if case in BATCH else rows
                need(
                    s["phase"] == phase
                    and s["rows"] == len(expected_rows)
                    and s["result_sha256"] == digest(expected_rows),
                    "typed output/phase",
                )
                need(
                    len(s["ns"]) == 2 and all(type(x) is int and x > 0 for x in s["ns"]),
                    "raw timing",
                )
                need(s["ns"][0] <= hi - lo, "impossible call/worker duration")
                if cell["outcome"] == "ok" and phase == "timed":
                    timed += 1
                    bindings += len(expected_rows)
            expected = a.get("unsupported", {}).get(case)
            accepted = (cell["outcome"] == "ok" and expected is None) or (
                cell["outcome"] == "unsupported" and reason == expected
            )
            unexpected += int(not accepted)
            counts[cell["outcome"]] += 1
            wire_count += snap["wire"]["exchanges"]
        last = job["fixture_end"]
        need(
            valid_resources(last["guard"], fc)
            and last["wire"] == expected_wire("first-get1", 0)
            and last["sources"] == last["fixture_errors"] == 0
            and last["lifetime_sources"] == int(any(x["fixture"]["sources"] for x in job["cells"])),
            "late traffic or fixture shutdown",
        )
    return {
        "jobs": len(order),
        "cells": dict(counts),
        "unexpected": unexpected,
        "verified_timed_operations": timed,
        "verified_timed_bindings": bindings,
        "all_exchanges_including_warmups": wire_count,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("config", type=Path)
    ap.add_argument("raw", type=Path)
    a = ap.parse_args()
    result = verify(load_config(a.config), json.loads(a.raw.read_text()))
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(2 if result["unexpected"] else 0)


if __name__ == "__main__":
    main()
