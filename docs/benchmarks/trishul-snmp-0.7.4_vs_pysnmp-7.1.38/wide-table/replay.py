"""Strict offline replay of sparse rows, resources, wire transcript and termination."""

import argparse
import csv
import hashlib
import json
from functools import lru_cache
from pathlib import Path

from design import SCHEDULE, expected, manifest
from run import HERE, caseorder, files
from support import (
    ResourceSeries,
    check_common_resources,
    guard,
    header_check,
    load_raw,
    p,
    provenance,
)


@lru_cache(maxsize=1)
def spec():
    fixed = json.loads((HERE / "manifest.json").read_bytes())
    p.need(fixed == manifest(), "stale normalized manifest")
    return {c["id"]: c["expected_result"] for c in fixed["cases"]}


def replay(data):
    p.need(
        data["revision"] == 1
        and data["profile"] == "wide-sparse-table"
        and data["mode"] in ("smoke", "full"),
        "identity",
    )
    p.need(data["files"] == provenance(files()), "code differs")
    check_common_resources(data)
    cpus = data["cpus"]
    p.need(len(set(cpus)) == len(cpus) == 3 and data["negative_cap"] == "ENOMEM", "resources")
    for k in ("guard", "guard_end"):
        guard(data[k], cpus[2])
    smoke = data["mode"] == "smoke"
    schedule = [["TDE"]] if smoke else SCHEDULE
    out = []
    want = spec()
    for pl, (place, blocks) in enumerate(zip(data["placements"], schedule, strict=True)):
        c, f = cpus[:2] if pl == 0 else cpus[1::-1]
        header_check(place["fixture"]["header"], f, "T")
        for v in (place["fixture"], place["fixture_end"]):
            guard(v["guard"], f)
        fixed_mem = ResourceSeries()
        fixed_mem.observe(place["fixture"]["header"], "memory_kib")
        fixed_mem.observe(place["fixture"])
        quiet = {"rx": 0, "tx": 0, "nonloopback": 0, "queue_drops": 0}
        it = iter(place["trials"])
        for block, order in enumerate(blocks):
            for pos, arm in enumerate(order):
                trial = next(it)
                p.need(
                    [trial[k] for k in ("block", "position", "arm")] == [block, pos, arm],
                    "schedule",
                )
                header_check(trial["start"]["header"], c, arm)
                for v in (trial["start"], trial["end"]):
                    guard(v["guard"], c)
                cli_mem = ResourceSeries()
                cli_mem.observe(trial["start"]["header"], "memory_kib")
                cli_mem.observe(trial["start"])
                for case, cell in zip(
                    ["warm", *caseorder(block, smoke)], trial["cases"], strict=True
                ):
                    before, client, fx = cell["before"], cell["client"], cell["fixture"]
                    p.need(cell["case"] == case and fx["errors"] == 0, "phase")
                    guard(before["guard"], f)
                    guard(fx["guard"], f)
                    guard(client["guard"], c)
                    p.need(
                        len(cell["ticks"]) == 2
                        and all(0 <= s <= total for total, s in cell["ticks"]),
                        "host counters",
                    )
                    fixed_mem.observe(before)
                    fixed_mem.observe(fx)
                    count = fx["wire"]["count"]
                    p.need(
                        fx["datagrams"]
                        == {"rx": count, "tx": count, "sources": 1, "nonloopback": 0}
                        and before["idle"] == fx["idle"] == quiet
                        and fx["drain_ms"] == 25,
                        "datagram cardinality/source/late proof",
                    )
                    if case == "warm":
                        cli_mem.observe(client)
                        digest = hashlib.sha256(
                            (p.pack(list(next(expected(1))[0])) + "\n").encode("ascii")
                        ).hexdigest()
                        p.need(
                            client["warm"]
                            and fx["wire"]
                            == {
                                "count": 1,
                                "request_cursor_sha256": digest,
                                "terminal_sentinel": None,
                            },
                            "warm probe",
                        )
                        continue
                    cli_mem.observe(client, "start_kib", "start_usage")
                    cli_mem.observe(client, "end_kib", "end_usage")
                    expected_data = want[case]
                    p.need(
                        client["case"] == case
                        and client["result"]
                        == {k: v for k, v in expected_data.items() if k != "wire"},
                        "typed sparse rows",
                    )
                    p.need(fx["wire"] == expected_data["wire"], "wire cursor/terminal sentinel")
                    wall, cpu = client["span_ns"]
                    p.need(wall > 0 and cpu > 0, "clock")
                    out.append(
                        dict(
                            place=pl,
                            block=block,
                            position=pos,
                            arm=arm,
                            case=case,
                            valid_bindings=expected_data["count"],
                            wire_requests=fx["wire"]["count"],
                            wall_ns=wall,
                            client_cpu_ns=cpu,
                            validated_bindings_per_s=expected_data["count"] * 1e9 / wall,
                            typed_sha256=expected_data["sha256"],
                            client_start_rss_kib=client["start_kib"]["VmRSS"],
                            client_end_rss_kib=client["end_kib"]["VmRSS"],
                            client_hwm_kib=client["end_kib"]["VmHWM"],
                            fixture_cpu_us=fx["usage"][0] - before["usage"][0],
                            fixture_hwm_kib=fx["kib"]["VmHWM"],
                            client_ticks=cell["ticks"][0][0],
                            client_steal_ticks=cell["ticks"][0][1],
                            fixture_ticks=cell["ticks"][1][0],
                            fixture_steal_ticks=cell["ticks"][1][1],
                        )
                    )
                cli_mem.observe(trial["end"])
                drain = trial["drain"]
                guard(drain["guard"], f)
                fixed_mem.observe(drain)
                p.need(
                    drain["idle"] == quiet
                    and drain["worker_sources"] == 1
                    and drain["drain_ms"] == 50,
                    "worker drain or source count",
                )
        finish = place["fixture_end"]
        fixed_mem.observe(finish)
        p.need(
            finish["idle"] == quiet and finish["worker_sources"] == 0 and finish["drain_ms"] == 50,
            "late post-worker traffic",
        )
        p.need(next(it, None) is None, "extra trial")
    return out


if __name__ == "__main__":
    pa = argparse.ArgumentParser(description=__doc__)
    pa.add_argument("input")
    pa.add_argument("--csv")
    a = pa.parse_args()
    rows = replay(load_raw(a.input))
    if a.csv:
        with Path(a.csv).open("x", newline="") as f:
            w = csv.DictWriter(f, fieldnames=rows[0])
            w.writeheader()
            w.writerows(rows)
    total = sum(x["valid_bindings"] for x in rows)
    print(f"{len(rows)} validated complete subtrees; {total} checked streamed bindings")
