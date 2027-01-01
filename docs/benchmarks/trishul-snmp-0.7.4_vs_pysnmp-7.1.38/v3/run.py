"""Linux isolated one-CPU/1GiB client v3 integration; full output only after every barrier passes."""

import argparse
import json
import os
import platform
import selectors
import subprocess
import tempfile
from pathlib import Path

from design import (
    BASE,
    HERE,
    HOST,
    MARKERS,
    MEASURED,
    PRIMERS,
    TREE,
    count_shape,
    identities,
    inherited_guard,
    need,
    order,
    proof,
    runtime,
    schedule,
    ticks,
)
from fixture import authority, check_files, outer_level, proc_status, udp


def one(py, arm, mode, cc, fc, root, nprime, nwarm):
    before = [ticks(cc), ticks(fc)]
    with tempfile.TemporaryDirectory(prefix="v3-bench-") as d:
        home = Path(d)
        with authority(root, home, mode, fc) as (snmpd, port, startguard), udp() as proxy:
            fp = proxy.getsockname()[1]
            need(fp != port and fp >= 1024, "fixture port")
            peer = None
            pending = None
            pairs = []
            wire = {}
            marker_i = 0
            done = None
            env = {"HOME": d, "LC_ALL": "C", "PATH": "/usr/bin:/bin"}
            with subprocess.Popen(
                [
                    py,
                    "-I",
                    "-B",
                    HERE / "worker.py",
                    arm,
                    mode,
                    str(fp),
                    str(cc),
                    str(nprime),
                    str(nwarm),
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                env=env,
                cwd=d,
                preexec_fn=lambda: inherited_guard(cc),
            ) as worker:
                try:
                    with selectors.DefaultSelector() as sel:
                        sel.register(proxy, selectors.EVENT_READ, "udp")
                        sel.register(worker.stdout, selectors.EVENT_READ, "worker")
                        while done is None:
                            events = sel.select(timeout=15)
                            need(events, "worker stalled")
                            for key, _ in events:
                                if key.data == "udp":
                                    packet, source = proxy.recvfrom(65535)
                                    level = outer_level(packet)
                                    need(source[0] == HOST, "nonloopback UDP")
                                    if source == (HOST, port):
                                        need(peer and pending is not None, "unexpected reply")
                                        pairs.append([pending, level])
                                        pending = None
                                        proxy.sendto(packet, peer)
                                    else:
                                        need(
                                            peer in (None, source) and pending is None,
                                            "not one session",
                                        )
                                        peer = source
                                        pending = level
                                        proxy.sendto(packet, (HOST, port))
                                else:
                                    line = worker.stdout.readline()
                                    need(line, "worker exited before complete")
                                    obj = json.loads(line)
                                    if "marker" not in obj:
                                        need(marker_i == 3, "missing marker")
                                        done = obj
                                        break
                                    marker = MARKERS[marker_i]
                                    need(
                                        obj == {"marker": marker} and pending is None,
                                        "unexpected barrier",
                                    )
                                    # A different ordinary cold discovery sequence is valid but NOT paired.
                                    if marker == "cold":
                                        need(
                                            2 <= len(pairs) <= 5
                                            and [0, 0] in pairs
                                            and pairs[-1]
                                            == count_shape(mode, "cold", nwarm, nprime)[-1],
                                            "no authenticated GET",
                                        )
                                    else:
                                        need(
                                            pairs == count_shape(mode, marker, nwarm, nprime),
                                            "steady-state wire",
                                        )
                                    wire[marker] = pairs
                                    pairs = []
                                    marker_i += 1
                                    worker.stdin.write("ok\n")
                                    worker.stdin.flush()
                    need(worker.wait(timeout=3) == 0, "worker failed")
                finally:
                    if worker.poll() is None:
                        worker.kill()
            endguard = proc_status(snmpd.pid, fc)
            ctrl = proof(fc)
    return {
        "arm": arm,
        "mode": mode,
        "worker": done,
        "wire_levels": wire,
        "fixture_start": startguard,
        "fixture_end": endguard,
        "relay_guard": ctrl,
        "ticks": [before, [ticks(cc), ticks(fc)]],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("env", type=Path, help="v3/prepare.py's separate env with T and E")
    p.add_argument("fixture_root", type=Path, help="extracted locked Debian root")
    p.add_argument("output", type=Path, help="new evidence JSON")
    p.add_argument("--cpus", nargs=2, type=int, required=True)
    p.add_argument("--smoke", action="store_true")
    a = p.parse_args()
    root = a.fixture_root.resolve()
    env = a.env.resolve()
    need(
        not a.output.exists() and len(set(a.cpus)) == 2 and set(a.cpus) <= os.sched_getaffinity(0),
        "fresh output / allowed distinct CPUs",
    )
    allowed = list(sorted(os.sched_getaffinity(0)))
    inherited_guard(a.cpus[1])
    check_files(root)
    raw = {
        "schema": 1,
        "kind": "smoke" if a.smoke else "full",
        "source": BASE,
        "tree": TREE,
        "ids": identities(),
        "runtime": runtime(),
        "python": platform.python_version(),
        "machine": platform.machine(),
        "kernel": platform.release(),
        "available_cpus": allowed,
        "cpus": a.cpus,
        "rows": [],
    }
    for place in range(1 if a.smoke else 2):
        cc, fc = a.cpus if place == 0 else a.cpus[::-1]
        inherited_guard(fc)
        for block, group in enumerate(schedule(place, a.smoke)):
            for mode in order(place, block):
                for slot, arm in enumerate(group):
                    row = one(
                        env / arm / "bin/python",
                        arm,
                        mode,
                        cc,
                        fc,
                        root,
                        1 if a.smoke else PRIMERS,
                        2 if a.smoke else MEASURED,
                    )
                    raw["rows"].append({"placement": place, "block": block, "slot": slot, **row})
            print(f"placement {place} block {block} completed", flush=True)
    # 'x' prevents accidentally replacing an immutable record.
    with a.output.open("x") as f:
        json.dump(raw, f, separators=(",", ":"), allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    main()
