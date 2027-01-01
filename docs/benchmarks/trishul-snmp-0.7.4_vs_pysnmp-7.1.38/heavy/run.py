"""Collect constrained heavy profile, preserving an append-only attempt ledger on failure."""

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from design import (
    ARMS,
    BASE,
    CASES,
    FULL_ORDER,
    HERE,
    REP,
    REPEAT,
    SCHEMA,
    TABLES,
    TOTAL,
    TREE,
    expected,
    expected_returned,
    file_hashes,
    limit,
    line,
    need,
    negative_cap,
    pack,
    proof,
    ticks,
    usage,
)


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


def schedule(mode):
    if mode == "smoke":
        return [("smoke", 0, 0, ARMS)]
    if mode == "repeat":
        return [
            (mode, int(p), int(p) * 6 + i, seq)
            for p, seqs in REPEAT.items()
            for i, seq in enumerate(seqs)
        ]
    if mode == "full":
        return [(mode, 0, 0, FULL_ORDER)]
    raise ValueError(mode)


def run(a, cpus, ledger):
    ca, fa, cntl = cpus
    limit(cntl)
    init = proof(cntl)
    negative = negative_cap()
    plan = schedule(a.profile)
    start = utc()
    exe = {a_: str(Path(a.trishul if a_ == "T" else a.pysnmp).absolute()) for a_ in ARMS}
    locks = json.loads((HERE.parent / "wheels.lock").read_bytes())
    want = {
        arm: {
            r["package"]: [r["version"], *r["payload"]]
            for r in locks
            if r["role"] == ("local" if arm == "T" else "runtime")
        }
        for arm in ARMS
    }
    # Compute independent expected wire and returned hashes before collection;
    # no other CPU-intensive process during client timing.
    oracle = {}
    for profile, p, b, seq in plan:
        for c in CASES:
            oracle[profile, b, c] = (expected(profile, b, c), expected_returned(profile, b, c))
    doc = {
        "schema": SCHEMA,
        "profile": a.profile,
        "base": BASE,
        "tree": TREE,
        "files": file_hashes(),
        "baseline_wheels": {r["file"]: r["sha256"] for r in locks},
        "host": {
            "system": platform.system(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "kernel": platform.release(),
            "cpu_model": next(
                (
                    s.partition(":")[2].strip()
                    for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")
                ),
                "unknown",
            ),
            "allowed_cpus": a.available,
            "tick_hz": os.sysconf("SC_CLK_TCK"),
            "cgroup_mounted": any(
                " - cgroup" in s for s in Path("/proc/self/mountinfo").read_text().splitlines()
            ),
        },
        "controller": {"guard": init, "negative_cap": negative},
        "design": {
            "table_rows": TOTAL,
            "tables": TABLES,
            "sentinels": REP,
            "bulk_repetitions": REP,
        },
        "begin": start,
        "blocks": [],
    }

    def record(o):
        ledger.write(pack(o) + "\n")
        ledger.flush()
        os.fsync(ledger.fileno())

    record(doc)
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)

        def child(script, arm, cpu, args, home):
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
            return subprocess.Popen(
                [exe[arm], "-s", str(HERE / script), *map(str, args)],
                text=True,
                cwd=home,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                preexec_fn=lambda: limit(cpu),
            )

        fixture = None
        last_p = None
        try:
            for profile, p, b, seq in plan:
                c, f = (ca, fa) if p == 0 else (fa, ca)
                if p != last_p:
                    if fixture is not None:
                        send(fixture, {"op": "stop"})
                        empty = line(fixture.stdout)
                        need(
                            empty["rx"] == empty["tx"] == empty["errors"] == 0
                            and fixture.wait(timeout=10) == 0,
                            "late packet",
                        )
                        doc["blocks"][-1]["fixture_end"] = empty
                        record({"fixture_end": empty})
                        finish(fixture)
                    fixture = child("fixture.py", "T", f, [f], root / f"fixture{p}")
                    fh = line(fixture.stdout)
                    port = fh.pop("port")
                    need(
                        fh["packages"] == want["T"] and fh["accessible_rows"] == TOTAL,
                        "fixture identity",
                    )
                    last_p = p
                block = {
                    "profile": profile,
                    "placement": p,
                    "index": b,
                    "order": seq,
                    "cpus": [c, f],
                    "fixture": fh,
                    "workers": [],
                }
                doc["blocks"].append(block)
                for j, arm in enumerate(seq):
                    s0 = ticks(c), ticks(f)
                    w = child("worker.py", arm, c, [arm, c, profile, b], root / f"worker{b}-{j}")
                    try:
                        hello = line(w.stdout)
                        need(hello["ready"], "worker readiness")
                        send(w, port)
                        setup = line(w.stdout)
                        worker = {"arm": arm, "initial": hello, "setup": setup, "phases": []}
                        block["workers"].append(worker)
                        for case in CASES:
                            send(
                                fixture,
                                {"op": "start", "profile": profile, "block": b, "case": case},
                            )
                            need(line(fixture.stdout) == {"ok": True}, "fixture start")
                            send(w, "start")
                            result = line(w.stdout)
                            send(fixture, {"op": "end"})
                            wire = line(fixture.stdout)
                            phase = {"client": result, "fixture": wire}
                            worker["phases"].append(phase)
                            record({"profile": profile, "block": b, "arm": arm, "phase": phase})
                            exp, ret = oracle[profile, b, case]
                            n = exp["counts"]["requests"]
                            need(
                                result["case"] == case and result["complete"],
                                f"{arm}/{case} failed at {result.get('operations')} operations; see ledger",
                            )
                            need(
                                result["returned"] == ret
                                and wire["counts"] == exp["counts"]
                                and wire["sha256"] == exp["sha256"]
                                and wire["rx"] == wire["tx"] == n
                                and wire["errors"] == 0
                                and wire["complete"]
                                and wire["sources"] == 1,
                                f"{arm}/{case} transcript mismatch",
                            )
                            send(w, "ok")
                            print(
                                f"{a.profile} block{b} {arm} {case}: {result['returned']['rows']:,} delivered",
                                file=sys.stderr,
                                flush=True,
                            )
                        final = line(w.stdout)
                        need(
                            final["done"]
                            and final["packages"] == want[arm]
                            and w.wait(timeout=15) == 0,
                            "worker identity/exit",
                        )
                    finally:
                        finish(w)
                    send(fixture, {"op": "worker"})
                    bound = line(fixture.stdout)
                    need(bound["worker_sources"] == 1, "source socket changed between operations")
                    s1 = ticks(c), ticks(f)
                    worker.update(
                        final=final,
                        worker_boundary=bound,
                        ticks=[[y - x for x, y in zip(t, u)] for t, u in zip(s0, s1)],
                    )
                print(f"{a.profile} block {b} complete: {seq}", file=sys.stderr, flush=True)
            send(fixture, {"op": "stop"})
            empty = line(fixture.stdout)
            need(
                empty["rx"] == empty["tx"] == empty["errors"] == 0
                and fixture.wait(timeout=10) == 0,
                "late traffic",
            )
            doc["blocks"][-1]["fixture_end"] = empty
            record({"fixture_end": empty})
        finally:
            if fixture is not None:
                finish(fixture)
    doc["end"] = utc()
    doc["controller"].update(end_guard=proof(cntl), usage=usage())
    return doc


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--trishul", required=True)
    p.add_argument("--pysnmp", required=True)
    p.add_argument("--profile", choices=["smoke", "repeat", "full"], required=True)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--cpus", help="client,fixture,controller logical CPU indices")
    a = p.parse_args()
    allowed = sorted(os.sched_getaffinity(0))
    a.available = len(allowed)
    cpus = list(map(int, a.cpus.split(","))) if a.cpus else allowed[:3]
    need(len(cpus) == len(set(cpus)) == 3 and set(cpus) <= set(allowed), "need three allowed CPUs")
    lp = a.output.with_suffix(".attempt.jsonl")
    need(not a.output.exists() and not lp.exists(), "will not overwrite")
    with lp.open("x") as ledger:
        try:
            doc = run(a, cpus, ledger)
            with a.output.open("x") as f:
                f.write(pack(doc).replace('{"arm":', '\n{"arm":') + "\n")
        except BaseException as e:
            ledger.write(pack({"aborted": type(e).__name__, "utc": utc()}) + "\n")
            ledger.flush()
            raise
