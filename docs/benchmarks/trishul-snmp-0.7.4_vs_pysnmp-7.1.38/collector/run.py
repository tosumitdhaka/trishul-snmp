"""Run one fixed, bounded loopback collector matrix (Linux; 3 distinct logical CPUs)."""

import argparse
import hashlib
import os
import platform
import selectors
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from common import HERE, SCH, M, b, inputs, now, stamp, strict_guard


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def external(pid, core):
    root = Path(f"/proc/{pid}")
    cpus = {tuple(sorted(os.sched_getaffinity(int(p.name)))) for p in (root / "task").iterdir()}
    row = next(
        x for x in (root / "limits").read_text().splitlines() if x.startswith("Max address space")
    )
    vals = list(map(int, row.split()[3:5]))
    b.need(cpus == {(core,)} and vals == [b.CAP, b.CAP], "external OS limit or affinity")
    return {"thread_cpu_sets": [list(k) for k in sorted(cpus)], "as_bytes": vals}


def phys(c):
    root = Path(f"/sys/devices/system/cpu/cpu{c}/topology")
    try:
        ids = [int((root / k).read_text()) for k in ("physical_package_id", "core_id")]
        return ids if min(ids) >= 0 else None
    except FileNotFoundError:
        for section in Path("/proc/cpuinfo").read_text().split("\n\n"):
            fields = dict(
                (a.strip(), b.strip())
                for line in section.splitlines()
                for a, _, b in [line.partition(":")]
                if _
            )
            if fields.get("processor") == str(c) and {"physical id", "core id"} <= fields.keys():
                ids = [int(fields[key]) for key in ("physical id", "core id")]
                return ids if min(ids) >= 0 else None
        return None  # Some Linux guests do not expose sibling topology.


def send(p, x):
    p.stdin.write(b.pack(x) + "\n")
    p.stdin.flush()


def read(p, timeout):
    with selectors.DefaultSelector() as s:
        s.register(p.stdout, selectors.EVENT_READ)
        b.need(s.select(timeout), "process exceeded bounded wait")
    return b.line(p.stdout)


@contextmanager
def child(exe, script, args, c, home):
    home.mkdir()
    env = {
        "LANG": "C.UTF-8",
        "PATH": os.defpath,
        "HOME": str(home),
        "TMPDIR": str(home),
        "PYTHONHASHSEED": "0",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
    }
    p = subprocess.Popen(  # noqa: S603 - explicitly selected interpreter, fixed script
        [exe, "-s", str(HERE / script), *map(str, args)],
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        env=env,
        cwd=home,
        preexec_fn=lambda: b.limit(c),
    )
    try:
        yield p
    finally:
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=4)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        p.stdin.close()
        p.stdout.close()


def run(a, cores, avail, log):
    c0, f0, ctrl = cores
    b.limit(ctrl)
    ctl = {"before": strict_guard(ctrl), "external": external(os.getpid(), ctrl)}
    actual = {}
    for name, sha in inputs().items():
        actual[name] = hashlib.sha256((a.wheels / name).read_bytes()).hexdigest()
        b.need(actual[name] == sha, "wheel file hash")
    design = SCH[a.profile]
    host = {
        "machine": platform.machine(),
        "kernel": platform.release(),
        "python": platform.python_version(),
        "cpu_model": next(
            (
                s.partition(":")[2].strip()
                for s in Path("/proc/cpuinfo").read_text().splitlines()
                if s.startswith("model name")
            ),
            "unknown",
        ),
        "logical_available": avail,
        "ticks_per_second": os.sysconf("SC_CLK_TCK"),
        "cpus": cores,
        "package_core": [phys(k) for k in cores],
        "clock": "CLOCK_MONOTONIC",
        "loopback": "127.0.0.1",
    }
    out = {
        "schema": 1,
        "contract": M["contract"],
        "profile": a.profile,
        "begin": utc(),
        "files": stamp(),
        "base": b.BASE,
        "study_anchor": "4af6a1f7f79a3da8a1d9834e056253fd31913a2d",
        "runtime_tree": b.TREE,
        "wheels": actual,
        "controller": ctl,
        "host": host,
        "runs": [],
    }

    def logit(o):
        log.write(b.pack(o) + "\n")
        log.flush()

    logit({"start": out["begin"], "profile": a.profile, "files": out["files"]})
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        for k, arms in enumerate(design["placements"]):
            c, f = (c0, f0) if k == 0 else (f0, c0)
            for j, arm in enumerate(arms):
                row = {"placement": k, "index": j, "arm": arm, "cores": [c, f, ctrl], "phases": []}
                out["runs"].append(row)
                with (
                    child(a.trishul, "peer.py", [f], f, root / f"peer-{k}-{j}") as peer,
                    child(
                        a.trishul if arm == "T" else a.pysnmp,
                        "worker.py",
                        [arm, c],
                        c,
                        root / f"worker-{k}-{j}",
                    ) as w,
                ):
                    hello = read(peer, 20)
                    peerport = hello.pop("port")
                    row["peer"] = hello
                    row["worker"] = read(w, 20)
                    row["os_before"] = [external(w.pid, c), external(peer.pid, f)]
                    send(w, {"peer": peerport})
                    setup = read(w, 20)
                    listen = setup.pop("port")
                    row["setup"] = setup
                    row["os_armed"] = [external(w.pid, c), external(peer.pid, f)]
                    phases = [("warm", "mixed", SCH["warm_seconds"])] + [
                        ("timed", m, design["seconds"]) for m in SCH["phase_orders"][k]
                    ]
                    for typ, mode, sec in phases:
                        cmd = {"op": "prepare", "mode": mode, "seconds": sec, "listener": listen}
                        send(w, cmd)
                        send(peer, cmd)
                        b.need(read(w, 5) == read(peer, 5) == {"armed": True}, "arming")
                        tick0 = [b.ticks(x) for x in (c, f, ctrl)]
                        epoch = now() + 150_000_000
                        go = {"op": "go", "epoch": epoch}
                        send(w, go)
                        send(peer, go)
                        y = read(peer, sec + 8)
                        try:
                            x = read(w, 8)
                        except BaseException:
                            logit(
                                {
                                    "placement": k,
                                    "index": j,
                                    "arm": arm,
                                    "phase": mode,
                                    "partial_peer": y,
                                }
                            )
                            raise
                        tick1 = [b.ticks(v) for v in (c, f, ctrl)]
                        phase = {
                            "type": typ,
                            "mode": mode,
                            "seconds": sec,
                            "worker": x,
                            "peer": y,
                            "ticks": [
                                [i - g for i, g in zip(v, u, strict=True)]
                                for u, v in zip(tick0, tick1, strict=True)
                            ],
                        }
                        row["phases"].append(phase)
                        # Raw phase journal precedes fail-closed validation. No filtering.
                        logit({"placement": k, "index": j, "arm": arm, "phase": phase})
                        from replay import phase_ok

                        phase_ok(phase, arm, c, f)
                    row["os_after"] = [external(w.pid, c), external(peer.pid, f)]
                    for label, p in (("worker_end", w), ("peer_end", peer)):
                        send(p, {"op": "stop"})
                        row[label] = read(p, 10)
                        b.need(not row[label]["errors"] and p.wait(timeout=10) == 0, "unclean exit")
                print(
                    f"placement {k + 1} trial {j + 1} {arm} complete", file=sys.stderr, flush=True
                )
    ctl["after"] = strict_guard(ctrl)
    out["end"] = utc()
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--trishul", required=True, type=Path)
    p.add_argument("--pysnmp", required=True, type=Path)
    p.add_argument("--wheels", required=True, type=Path)
    p.add_argument("--profile", choices=["smoke", "full"], required=True)
    p.add_argument("--cpus", help="worker,peer,controller (three distinct allowed cores)")
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    # Keep the venv's executable path rather than resolving its symlink to base Python.
    a.trishul, a.pysnmp = a.trishul.absolute(), a.pysnmp.absolute()
    available = sorted(os.sched_getaffinity(0))
    if a.cpus:
        cores = list(map(int, a.cpus.split(",")))
    else:
        cores = []
        for c in available:
            if phys(c) is None or phys(c) not in [phys(other) for other in cores]:
                cores.append(c)
            if len(cores) == 3:
                break
    b.need(
        len(cores) == 3
        and set(cores) <= set(available)
        and len(set(cores)) == 3
        and (
            all(phys(c) is None for c in cores) or len({tuple(phys(c) or ()) for c in cores}) == 3
        ),
        "need three distinct logical CPUs; avoid siblings where topology is exposed",
    )
    ledger = a.output.with_suffix(".attempt.jsonl")
    b.need(not a.output.exists() and not ledger.exists(), "refuse overwrite")
    with ledger.open("x") as log:
        try:
            out = run(a, cores, len(available), log)
            from replay import validate

            validate(out)
            with a.output.open("x") as dest:
                dest.write(b.pack(out) + "\n")
        except BaseException as e:
            log.write(b.pack({"aborted": type(e).__name__, "utc": utc()}) + "\n")
            raise


if __name__ == "__main__":
    main()
