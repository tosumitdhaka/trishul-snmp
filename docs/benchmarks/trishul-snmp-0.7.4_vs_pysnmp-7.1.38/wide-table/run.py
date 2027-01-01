"""Matched sparse table study. Requires the two locked venvs and three Linux CPUs."""

import argparse
import json
import tempfile
from pathlib import Path

from design import CASES, SCHEDULE, manifest
from support import (
    Child,
    cpu_args,
    header_check,
    host,
    mem,
    p,
    provenance,
    tick_delta,
    ticks2,
    write_raw,
)

HERE = Path(__file__).resolve().parent


def files():
    return [HERE / x for x in ("design.py", "worker.py", "run.py", "manifest.json")]


def caseorder(block, smoke):
    cases = list(CASES)  # Smoke exercises every declared size/type/termination shape.
    i = block % len(cases)
    return cases[i:] + cases[:i]


def collect(a):
    cpus = cpu_args(a)
    spec = json.loads((HERE / "manifest.json").read_bytes())
    p.need(spec == manifest(), "stale manifest")
    h = {
        "profile": "wide-sparse-table",
        "mode": "smoke" if a.smoke else "full",
        "revision": 1,
        "files": provenance(files()),
        "cpus": cpus,
        "host": host(),
        "controller_start": {"kib": mem(), "usage": p.usage()},
        "guard": p.proof(cpus[2]),
        "negative_cap": p.negative_cap(),
        "placements": [],
    }
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for pl, blocks in enumerate([["TDE"]] if a.smoke else SCHEDULE):
            c, f = cpus[:2] if pl == 0 else cpus[1::-1]
            fixed = Child(a.trishul, HERE / "worker.py", f, ["fixture"], root / f"f{pl}")
            try:
                ready = fixed.read()
                header_check(ready["header"], f, "T")
                port = ready.pop("port")
                place = {"fixture": ready, "trials": []}
                h["placements"].append(place)
                for block, order in enumerate(blocks):
                    for pos, arm in enumerate(order):
                        worker = Child(
                            a.trishul if arm == "T" else a.pysnmp,
                            HERE / "worker.py",
                            c,
                            [arm, port],
                            root / f"c{pl}-{block}-{pos}",
                        )
                        try:
                            start = worker.read()
                            header_check(start["header"], c, arm)
                            row = {
                                "block": block,
                                "position": pos,
                                "arm": arm,
                                "start": start,
                                "cases": [],
                            }
                            for case in ["warm", *caseorder(block, a.smoke)]:
                                before = fixed.cmd(case)
                                t = ticks2([c, f])
                                result = worker.cmd(case, 200)
                                dt = tick_delta(t, ticks2([c, f]))
                                obs = fixed.cmd("end")
                                row["cases"].append(
                                    {
                                        "case": case,
                                        "before": before,
                                        "client": result,
                                        "fixture": obs,
                                        "ticks": dt,
                                    }
                                )
                            row["end"] = worker.stop()
                            row["drain"] = fixed.cmd("drain-worker")
                            place["trials"].append(row)
                            if a.journal:
                                write_raw(
                                    Path(a.journal) / f"trial-{pl}-{block}-{pos}.json.gz", row
                                )
                            print(f"place {pl} block {block} {arm}", flush=True)
                        finally:
                            worker.clean()
                place["fixture_end"] = fixed.stop()
            finally:
                fixed.clean()
    h["controller_end"] = {"kib": mem(), "usage": p.usage()}
    h["guard_end"] = p.proof(cpus[2])
    # Validate workload and captures, not merely successful process exits.
    from replay import replay

    replay(h)
    write_raw(a.output, h)


if __name__ == "__main__":
    pa = argparse.ArgumentParser(description=__doc__)
    pa.add_argument("--trishul", required=True)
    pa.add_argument("--pysnmp", required=True)
    pa.add_argument("--cpus")
    pa.add_argument("--output", required=True)
    pa.add_argument("--journal", help="optional empty checkpoint folder")
    pa.add_argument("--smoke", action="store_true")
    a = pa.parse_args()
    p.need(not Path(a.output).exists(), "will not overwrite")
    collect(a)
