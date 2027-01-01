"""Run an exact wheel/adapter config. No participant defaults or package-specific code here."""

import argparse
import contextlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from configuration import load_config, public, sources
from contract import (
    FAMILIES,
    HERE,
    VERSION,
    digest,
    expected_wire,
    host,
    limit,
    need,
    pack,
    resources,
    schedule,
    ticks,
)
from install import prepare
from supervisor import Pipes

IO = Pipes()
send, read = IO.send, IO.read


@contextlib.contextmanager
def child(py, script, cpu, home, diagnostics, args=()):
    home.mkdir()
    env = {
        "HOME": str(home),
        "TMPDIR": str(home),
        "PATH": os.defpath,
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
    }
    # Place the limits before interpreter startup, including any native runtime threads.
    entry = (
        "import sys,runpy;from pathlib import Path;p=sys.argv.pop(1);sys.argv[0]=p;"
        "sys.path.insert(0,str(Path(p).parent));runpy.run_path(p,run_name='__main__')"
    )
    p = subprocess.Popen(  # noqa: S603 - fixed entry point, explicit interpreter, no shell
        [py, "-I", "-B", "-u", "-c", entry, HERE / script, *args],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
        cwd=home,
        env=env,
        preexec_fn=lambda: limit(cpu),
    )
    IO.register(p)
    try:
        yield p
    finally:
        diagnostics[script] = IO.finish(p)


def checked_status(cell, wire):
    status = cell["status"]
    if wire["fixture_errors"] or wire.get("lifetime_sources", 0) > 1:
        return "mismatch"
    if status == "ok" and (
        wire["sources"] != 1 or wire["wire"] != expected_wire(cell["case"], len(cell["samples"]))
    ):
        return "mismatch"
    if status == "unsupported" and (
        wire["sources"] != 0 or wire["wire"] != expected_wire(cell["case"], 0)
    ):
        return "mismatch"
    return status


def measure(c, envs, work, cpus, artifact):
    arms = {a["id"]: a for a in c["participants"]}
    order = schedule(list(arms), c["placements"])
    need(
        len(cpus) == 3 and len(set(cpus)) == 3 and set(cpus) <= os.sched_getaffinity(0),
        "3 distinct allowed CPUs required",
    )
    limit(cpus[2])
    controller = resources(cpus[2])
    raw = {
        "schema": VERSION,
        "host": host(),
        "config": public(c),
        "sources": sources(),
        "cpus": cpus,
        "families": FAMILIES,
        "installed_payloads": artifact,
        "controller_start": controller,
        "jobs": [],
    }
    epoch = time.monotonic_ns()
    for j, (p, kind, b, arm) in enumerate(order):
        a = arms[arm]
        cc, fc = (cpus[0], cpus[1]) if p == 0 else (cpus[1], cpus[0])
        py, payload = envs[arm]
        job = {
            "diagnostics": {},
            "ticks": [[ticks(cc), ticks(fc)]],
            "slot": [p, kind, b, arm],
            "cells": [],
            "window_ns": [time.monotonic_ns() - epoch],
        }
        try:
            with child(
                sys.executable,
                "fixture.py",
                fc,
                work / ("fixture-" + str(j)),
                job["diagnostics"],
                [str(fc)],
            ) as f:
                h = read(f)
                job["fixture_start"] = h["guard"]
                with child(
                    py, "worker.py", cc, work / ("worker-" + str(j)), job["diagnostics"]
                ) as w:
                    send(
                        w,
                        {
                            "participant": {"variant": a["variant"], "wheels": a["wheels"]},
                            "plugin": a["adapter"],
                            "payload": payload,
                            "cpu": cc,
                            "port": h["port"],
                            "cases": c["cases"],
                            "samples": c["samples"],
                        },
                    )
                    job["worker_start"] = read(w)
                    send(w, "go")
                    for case in c["cases"]:
                        cell = read(w)
                        need(cell["case"] == case, "worker case order")
                        send(f, "snapshot")
                        snap = read(f)
                        cell["fixture"] = snap
                        cell["outcome"] = checked_status(cell, snap)
                        job["cells"].append(cell)
                        send(w, "next")
                    job["worker_end"] = read(w)
                    need(IO.wait(w, 10) == 0, "worker exit")
                send(f, "stop")
                job["fixture_end"] = read(f)
                need(IO.wait(f, 10) == 0, "fixture exit")
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as e:
            # Keep the slot and any prior successful cells; never silently replace/retry it.
            job["failure"] = (
                "process-timeout"
                if isinstance(e, (TimeoutError, subprocess.TimeoutExpired))
                else "process-or-protocol-error"
            )
        if any(x["bytes"] for x in job["diagnostics"].values()):
            job.setdefault("failure", "stderr-output")
        job["ticks"].append([ticks(cc), ticks(fc)])
        job["window_ns"].append(time.monotonic_ns() - epoch)
        raw["jobs"].append(job)
    raw["controller_end"] = resources(cpus[2])
    return raw


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("config", type=Path)
    ap.add_argument(
        "--wheelhouse",
        required=True,
        type=Path,
        help="directory of exact locked local/published wheels",
    )
    ap.add_argument(
        "--fetch",
        action="store_true",
        help="retrieve missing pinned published wheels from official PyPI before timing",
    )
    ap.add_argument("--out", type=Path, required=True, help="new raw JSON (never overwrite)")
    ap.add_argument("--cpus", help="client,fixture,controller; default first three allowed CPUs")
    a = ap.parse_args()
    c = load_config(a.config)
    cache = a.wheelhouse.resolve()
    cpus = list(map(int, a.cpus.split(","))) if a.cpus else sorted(os.sched_getaffinity(0))[:3]
    need(not a.out.exists(), "output exists")
    with tempfile.TemporaryDirectory(prefix="snmp-neutral-") as d:
        root = Path(d)
        envs = prepare(c, root, cache, a.fetch)
        versions = {
            a["id"]: {r["package"]: r["version"] for r in a["wheels"]} for a in c["participants"]
        }
        artifact = {
            aid: {n: [versions[aid][n], len(files), digest(files)] for n, files in m.items()}
            for aid, (_, m) in envs.items()
        }
        raw = measure(c, envs, root, cpus, artifact)
    with a.out.open("x") as f:
        f.write(pack(raw) + "\n")
    from replay import verify

    result = verify(c, raw)
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(2 if result["unexpected"] else 0)


if __name__ == "__main__":
    main()
