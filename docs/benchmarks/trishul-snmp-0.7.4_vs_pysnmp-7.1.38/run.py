"""Collect fresh loopback measurements. Run --help. Never overwrites evidence."""

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from protocol import (
    ARMS,
    BASE,
    HOT,
    TREE,
    limit,
    line,
    need,
    negative_cap,
    order,
    pack,
    proof,
    schedule,
    stamps,
    ticks,
    usage,
    wire,
    wire_summary,
)

HERE = Path(__file__).resolve().parent


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def send(p, obj):
    p.stdin.write(pack(obj) + "\n")
    p.stdin.flush()


def finish(p):
    if p.poll() is None:
        p.terminate()
    try:
        p.wait(timeout=5)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
    for f in (p.stdin, p.stdout):
        f.close()


def collect(args, cpus):
    client0, fixture0, controller = cpus
    limit(controller)
    initial = proof(controller)
    neg = negative_cap()
    exe = {k: str(Path(args.trishul if k == "T" else args.pysnmp).absolute()) for k in ARMS}
    lock = json.loads((HERE / "wheels.lock").read_text())

    def check_packages(arm, got):
        expected = {
            r["package"]: [r["version"], *r["payload"]]
            for r in lock
            if r["role"] == ("local" if arm == "T" else "runtime")
        }
        need(expected == got, "installed runtime differs from wheel")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        def child(which, arm, cpu, argv, home):
            home.mkdir()
            env = {
                "HOME": str(home),
                "TMPDIR": str(home),
                "PATH": os.defpath,
                "LANG": "C.UTF-8",
                "PYTHONHASHSEED": "0",
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONNOUSERSITE": "1",
            }
            # Single-threaded Linux controller. Children set kernel limits before exec.
            return subprocess.Popen(
                [exe[arm], "-s", str(HERE / which), *map(str, argv)],
                text=True,
                cwd=home,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                preexec_fn=lambda: limit(cpu),
            )

        empty = wire_summary({}, 0, 0)
        data = {
            "schema": 1,
            "mode": "smoke" if args.smoke else "full",
            "base": BASE,
            "tree": TREE,
            "files": stamps(),
            "wheels": {r["file"]: r["sha256"] for r in lock},
            "host": {
                "system": platform.system(),
                "machine": platform.machine(),
                "python": platform.python_version(),
                "cpu_count_available": args.available,
                "tick_hz": os.sysconf("SC_CLK_TCK"),
                "kernel": platform.release(),
                "cpu_model": next(
                    (
                        s.partition(":")[2].strip()
                        for s in Path("/proc/cpuinfo").read_text().splitlines()
                        if s.startswith("model name")
                    ),
                    "unknown",
                ),
                "cgroup_mounted": any(
                    " - cgroup" in s for s in Path("/proc/self/mountinfo").read_text().splitlines()
                ),
            },
            "controller": {"guard": initial, "negative_cap": neg},
            "begin": utc(),
            "placements": [],
        }
        for place in range(1 if args.smoke else 2):
            c, f = (client0, fixture0) if place == 0 else (fixture0, client0)
            fixture = child("fixture.py", "T", f, [f], root / f"f{place}")
            try:
                start = line(fixture.stdout)
                ports = start.pop("ports")
                check_packages("T", start["packages"])
                need(len(set(ports)) == 64, "fixture endpoint count")
                placement = {"cpus": [c, f], "fixture": start, "blocks": []}
                data["placements"].append(placement)

                def snapshot(cmd):
                    send(fixture, cmd)
                    return line(fixture.stdout)

                need(
                    snapshot("audit" if args.smoke else "normal")["wire"] == empty,
                    "unexpected initial requests",
                )
                for k, seq in enumerate([ARMS] if args.smoke else schedule(place)):
                    block = []
                    placement["blocks"].append(block)
                    for j, arm in enumerate(seq):
                        s0 = ticks(c), ticks(f)
                        start_time = time.perf_counter_ns()
                        p = child(
                            "worker.py",
                            arm,
                            c,
                            [arm, c, k, int(args.smoke)],
                            root / f"w{place}-{k}-{j}",
                        )
                        try:
                            hello = line(p.stdout)
                            launch = time.perf_counter_ns() - start_time
                            need(hello["ready"], "not ready")
                            send(p, ports)
                            audited = {}
                            for name in ["first", *order(k)]:
                                need(line(p.stdout) == {"case": name}, "worker drift")
                                snap = snapshot("snapshot")["wire"]
                                count = 1 if args.smoke or name == "first" else sum(HOT[name])
                                need(
                                    snap == wire(name, count),
                                    f"wire: {arm}/{name}: {snap} vs {wire(name, count)}",
                                )
                                audited[name] = snap
                                send(p, "ok")
                            final = line(p.stdout)
                            need(final.pop("done") and p.wait(timeout=15) == 0, "worker failed")
                            check_packages(arm, final["packages"])
                        finally:
                            finish(p)
                        snap = snapshot("normal" if not args.smoke else "snapshot")
                        need(snap["wire"] == empty, "post-worker traffic")
                        s1 = ticks(c), ticks(f)
                        block.append(
                            dict(
                                arm=arm,
                                wire=audited,
                                guard=hello["guard"],
                                launch_wall_ns=launch,
                                fixture_usage=snap["usage"],
                                fixture_guard=snap["guard"],
                                ticks=[[b - a for a, b in zip(x, y)] for x, y in zip(s0, s1)],
                                **final,
                            )
                        )
                    print(
                        f"placement {place + 1}, block {k + 1}: {seq}", file=sys.stderr, flush=True
                    )
                end = snapshot("stop")
                need(end["wire"] == empty and fixture.wait(timeout=10) == 0, "late traffic")
                placement["fixture_end"] = end
            finally:
                finish(fixture)
        data["end"] = utc()
        data["controller"].update(guard_end=proof(controller), usage=usage())
        with open(args.output, "x") as out:
            out.write(pack(data).replace('{"arm":', '\n{"arm":') + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--trishul", required=True, help="absolute path to Trishul venv python")
    p.add_argument("--pysnmp", required=True, help="absolute path to PySNMP venv python")
    p.add_argument("--output", required=True, help="new local JSON file")
    p.add_argument(
        "--cpus", help="three distinct allowed CPU numbers (client, fixture, controller)"
    )
    p.add_argument(
        "--smoke",
        action="store_true",
        help="one throwaway audited call per row/arm, not benchmark data",
    )
    a = p.parse_args()
    available = sorted(os.sched_getaffinity(0))
    a.available = len(available)
    chosen = [int(x) for x in a.cpus.split(",")] if a.cpus else available[:3]
    need(
        len(chosen) == len(set(chosen)) == 3 and set(chosen) <= set(available),
        "three allowed CPUs required",
    )
    need(not Path(a.output).exists(), "output already exists")
    collect(a, chosen)
