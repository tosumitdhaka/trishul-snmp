"""Constrained serial public trap/INFORM benchmark; no standalone codec timings."""

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from spec import CASES, HERE, base, batches, expected_hash, files, schedule


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def send(p, o):
    p.stdin.write(base.pack(o) + "\n")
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


def collect(a, cpus, ledger):
    c0, f0, ctrl = cpus
    base.limit(ctrl)
    initial = base.proof(ctrl)
    neg = base.negative_cap()
    lock = json.loads((HERE.parent / "wheels.lock").read_text())
    want = {
        arm: {
            r["package"]: [r["version"], *r["payload"]]
            for r in lock
            if r["role"] == ("local" if arm == "T" else "runtime")
        }
        for arm in "TDE"
    }

    def rec(o):
        ledger.write(base.pack(o) + "\n")
        ledger.flush()

    output = {
        "schema": 1,
        "mode": a.mode,
        "smoke": a.smoke,
        "begin": utc(),
        "base": base.BASE,
        "tree": base.TREE,
        "files": files(),
        "wheels": {r["file"]: r["sha256"] for r in lock},
        "controller": {"guard": initial, "negative_cap": neg},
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
        "placements": [],
    }
    rec(output)
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)

        def child(script, arm, cpu, args, name):
            home = root / name
            home.mkdir()
            exe = str(Path(a.trishul if arm == "T" else a.pysnmp).absolute())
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
                [exe, "-s", str(HERE / script), *map(str, args)],
                text=True,
                cwd=home,
                env=env,
                preexec_fn=lambda: base.limit(cpu),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
            )

        for p in range(1 if a.smoke else 2):
            c, f = (c0, f0) if p == 0 else (f0, c0)
            peer = child("peer.py", "T", f, [f], f"peer{p}")
            try:
                intro = base.line(peer.stdout)
                peerport = intro.pop("port")
                base.need(intro["packages"] == want["T"], "peer package provenance")
                place = {"cpus": [c, f], "peer": intro, "blocks": []}
                output["placements"].append(place)
                for k, seq in enumerate(schedule(a.mode, p, a.smoke)):
                    block = {"order": seq, "workers": []}
                    place["blocks"].append(block)
                    for j, arm in enumerate(seq):
                        s0 = base.ticks(c), base.ticks(f)
                        w = child("worker.py", arm, c, [a.mode, arm, c], f"worker{p}-{k}-{j}")
                        try:
                            hello = base.line(w.stdout)
                            base.need(hello["ready"], "worker readiness")
                            send(w, peerport)
                            setup = base.line(w.stdout)
                            base.need(setup["setup"], "worker setup")
                            listenport = setup.pop("port", None)
                            worker = {"arm": arm, "initial": hello, "setup": setup, "phases": []}
                            block["workers"].append(worker)
                            nextseq = 1
                            # Rotate case placement by block, same order for every arm.
                            ordered = CASES[k % len(CASES) :] + CASES[: k % len(CASES)]
                            for case in ordered:
                                phase = {"case": case, "batches": []}
                                worker["phases"].append(phase)
                                for i, n in enumerate(batches(case, a.smoke)):
                                    seqs = list(range(nextseq, nextseq + n))
                                    nextseq += n
                                    req = {"case": case, "seqs": seqs}
                                    exp = expected_hash(case, seqs)
                                    inform = case.startswith("inform")
                                    if a.mode == "sender":
                                        send(peer, dict(req, op="start", mode="receive"))
                                        base.need(
                                            base.line(peer.stdout) == {"ready": True},
                                            "peer readiness",
                                        )
                                        send(w, dict(req, op="send"))
                                        x = base.line(w.stdout)
                                        send(peer, {"op": "receive_end"})
                                        y = base.line(peer.stdout)
                                        rec(
                                            {
                                                "phase": case,
                                                "arm": arm,
                                                "sent": len(x["sent"]),
                                                "received": len(y["receipts"]),
                                                "errors": y["errors"],
                                            }
                                        )
                                        base.need(
                                            not y["errors"]
                                            and [r[0] for r in y["receipts"]] == seqs
                                            and y["typed_hash"] == exp
                                            and y["source_count"] == 1,
                                            "wire receipt mismatch",
                                        )
                                        base.need(
                                            [r[0] for r in x["sent"]] == seqs
                                            and x["ack_count"] == (n if inform else 0)
                                            and x["ack_hash"]
                                            == (exp if inform else base.digest([]))
                                            and y["acks"] == (seqs if inform else []),
                                            "sender/ACK mismatch",
                                        )
                                        if arm == "T":
                                            base.need(
                                                x["request_ids"] == [r[2] for r in y["receipts"]],
                                                "wire ID mismatch",
                                            )
                                        sent = [r[1] for r in x["sent"]]
                                        got = [r[1] for r in y["receipts"]]
                                        row = {
                                            "seqs": seqs,
                                            "warm": i == 0,
                                            "receipt_seqs": [r[0] for r in y["receipts"]],
                                            "wire_bytes": [r[3] for r in y["receipts"]],
                                            "wire_hash": y["typed_hash"],
                                            "ack_seqs": y["acks"],
                                            "ack_bytes": y["ack_sizes"],
                                            "ack_hash": x["ack_hash"],
                                            "errors": y["errors"],
                                            "sources": y["source_count"],
                                            "api_ns": [r[2:] for r in x["sent"]],
                                            "batch_api_ns": x["batch"],
                                            "receipt_ns": [
                                                b - a for a, b in zip(sent, got, strict=True)
                                            ],
                                            "batch_receipt_ns": max(got) - sent[0],
                                            "usage": x["usage"],
                                        }
                                    else:
                                        send(w, dict(req, op="listen"))
                                        base.need(
                                            base.line(w.stdout) == {"ready": True},
                                            "listener readiness",
                                        )
                                        send(
                                            peer, dict(req, op="send", mode="send", port=listenport)
                                        )
                                        y = base.line(peer.stdout)
                                        x = base.line(w.stdout)
                                        rec(
                                            {
                                                "phase": case,
                                                "arm": arm,
                                                "sent": len(y["sent"]),
                                                "received": len(x["received"]),
                                                "errors": y["errors"] + x["errors"],
                                            }
                                        )
                                        base.need(
                                            not y["errors"]
                                            and not x["errors"]
                                            and [r[0] for r in x["received"]] == seqs
                                            and x["typed_hash"] == y["typed_hash"] == exp
                                            and [r[0] for r in y["sent"]] == seqs,
                                            "listener exact receipt",
                                        )
                                        base.need(
                                            [r[0] for r in y["acks"]] == (seqs if inform else [])
                                            and y["source_count"] == int(inform)
                                            and x["drops"] in ([0, 0], None),
                                            "listener ACK/drop mismatch",
                                        )
                                        sent = [r[1] for r in y["sent"]]
                                        got = [r[1] for r in x["received"]]
                                        row = {
                                            "seqs": seqs,
                                            "warm": i == 0,
                                            "receipt_seqs": [r[0] for r in x["received"]],
                                            "wire_bytes": [r[2] for r in y["sent"]],
                                            "wire_hash": y["typed_hash"],
                                            "ack_seqs": [r[0] for r in y["acks"]],
                                            "ack_bytes": [r[2] for r in y["acks"]],
                                            "ack_ns": [q[1] - t for q, t in zip(y["acks"], sent)]
                                            if inform
                                            else [],
                                            "errors": y["errors"] + x["errors"],
                                            "sources": y["source_count"],
                                            "receipt_ns": [
                                                b - a for a, b in zip(sent, got, strict=True)
                                            ],
                                            "batch_receipt_ns": max(got) - sent[0],
                                            "usage": x["usage"],
                                            "drops": x["drops"],
                                        }
                                    base.need(
                                        all(v > 0 for v in row["receipt_ns"])
                                        and row["batch_receipt_ns"] > 0,
                                        "cross-process clock",
                                    )
                                    phase["batches"].append(row)
                                print(
                                    f"{a.mode} placement{p + 1} block{k + 1} {arm} {case} OK",
                                    file=sys.stderr,
                                    flush=True,
                                )
                            send(w, {"op": "stop"})
                            final = base.line(w.stdout)
                            base.need(
                                final["done"]
                                and final["packages"] == want[arm]
                                and w.wait(timeout=10) == 0,
                                "worker package/exit",
                            )
                        finally:
                            finish(w)
                        send(peer, {"op": "worker"})
                        bound = base.line(peer.stdout)
                        base.need(
                            bound["worker_sources"] == 1 and not bound["late"],
                            "late event/source socket",
                        )
                        s1 = base.ticks(c), base.ticks(f)
                        worker.update(
                            final=final,
                            peer_boundary=bound,
                            ticks=[[y - x for x, y in zip(t, u)] for t, u in zip(s0, s1)],
                        )
                    print(
                        f"{a.mode} placement {p + 1}, block {k + 1}, {seq} complete",
                        file=sys.stderr,
                        flush=True,
                    )
                send(peer, {"op": "stop"})
                end = base.line(peer.stdout)
                base.need(
                    end["worker_sources"] == 0 and not end["late"] and peer.wait(timeout=10) == 0,
                    "late peer event",
                )
                place["peer_end"] = end
            finally:
                finish(peer)
    output["controller"].update(guard_end=base.proof(ctrl), usage=base.usage())
    output["end"] = utc()
    return output


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--trishul", required=True)
    p.add_argument("--pysnmp", required=True)
    p.add_argument("--mode", required=True, choices=("sender", "listener"))
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--cpus")
    a = p.parse_args()
    available = sorted(os.sched_getaffinity(0))
    a.available = len(available)
    cpus = list(map(int, a.cpus.split(","))) if a.cpus else available[:3]
    base.need(
        len(cpus) == len(set(cpus)) == 3 and set(cpus) <= set(available), "three allowed CPUs"
    )
    lp = a.output.with_suffix(".attempt.jsonl")
    base.need(not a.output.exists() and not lp.exists(), "will not overwrite")
    with lp.open("x") as ledger:
        try:
            d = collect(a, cpus, ledger)
            with a.output.open("x") as f:
                f.write(base.pack(d).replace('{"arm":', '\n{"arm":') + "\n")
        except BaseException as e:
            ledger.write(base.pack({"aborted": type(e).__name__, "utc": utc()}) + "\n")
            ledger.flush()
            raise
