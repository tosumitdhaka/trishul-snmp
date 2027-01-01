"""Neutral version-one public-operation contract; no implementation imports."""

import hashlib
import json
import os
import re
import resource
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERSION = "neutral-loopback/1"
ROOT = (1, 3, 6, 1, 4, 1, 32473, 11)
HOST, COMMUNITY, TIMEOUT, RETRIES, REP = "127.0.0.1", "fixture", 2, 0, 8
CAP = 1 << 30
# Separate classes prevent comparing a materialized walk with the historical streamed sweep.
FAMILIES = {
    "baseline": ("runnable", "matched numeric single-device manager operations"),
    "heavy": ("runnable-scaled", "256 materialized rows, not a million-row streamed sweep"),
    "sparse-wide": ("runnable-scaled", "3 sparse columns x 8 rows, not the full profile"),
    "notifications": ("not-implemented", "requires a matched sender/listener and ACK oracle"),
    "responder-capacity": ("not-implemented", "requires participant as responder, not client"),
    "v3-integration": ("not-implemented", "requires separate ordinary v3 integration fixture"),
    "collector": ("not-implemented", "requires a polling-loop and completion semantics"),
}
BATCH = {"sustained-get500": (1, 500), "async32x20": (32, 20)}
CASES = {
    **{k: ("baseline", "get", "batch", 1) for k in BATCH},
    "first-get1": ("baseline", "get", "dense", 1),
    "warm-get1": ("baseline", "get", "dense", 1),
    "warm-get10": ("baseline", "get", "dense", 10),
    "walk": ("baseline", "next", "dense", 1),
    "bulkwalk": ("baseline", "bulk", "dense", 1),
    "sparse-walk": ("sparse-wide", "next", "sparse", 1),
    "sparse-bulkwalk": ("sparse-wide", "bulk", "sparse", 1),
    "scaled-bulkwalk": ("heavy", "bulk", "scaled", 1),
}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def pack(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def digest(x):
    return sha(pack(x).encode())


def emit(x):
    print(pack(x), flush=True)


def table(name):
    k = ("dense", "sparse", "scaled").index(name) + 1
    root = (*ROOT, k)
    if name == "sparse":
        ids = [(c, i * (c + 2) * 127) for c in (1, 4, 17) for i in range(1, 9)]
    else:
        ids = [(i,) for i in range(1, (16 if name == "dense" else 256) + 1)]
    return root, [(root + x, "INTEGER", j - 9) for j, x in enumerate(ids, 1)]


def batch_rows(case):
    width, depth = BATCH[case]
    branch = 8 if width == 1 else 9
    return [
        ((*ROOT, branch, t + 1, i + 1), "INTEGER", t * depth + i - 340)
        for t in range(width)
        for i in range(depth)
    ]


ALL_ROWS = sorted(
    [r for t in ("dense", "sparse", "scaled") for r in table(t)[1]]
    + [r for case in BATCH for r in batch_rows(case)]
    + [((*ROOT, 4, i), "INTEGER", -99) for i in range(1, REP + 1)]
)


def workload(case):
    if case in BATCH:
        rows = batch_rows(case)
        return {
            "op": "get",
            "oids": [rows[0][0]],
            "batch": case,
            "repetitions": REP,
            "timeout": TIMEOUT,
            "retries": RETRIES,
        }, rows
    _, op, name, n = CASES[case]
    root, rows = table(name)
    oids = [r[0] for r in rows[:n]] if op == "get" else [root]
    return {"op": op, "oids": oids, "repetitions": REP, "timeout": TIMEOUT, "retries": RETRIES}, (
        rows[:n] if op == "get" else rows
    )


def oracle(case):
    """Generate expected requests by rank, independently of the fixture's BER/bisect handling."""
    spec, rows = workload(case)
    if case in BATCH:
        return [["get", 0, 0, [r[0]], [r]] for r in rows]
    op = spec["op"]
    if op == "get":
        return [[op, 0, 0, spec["oids"], rows]]
    step = REP if op == "bulk" else 1
    first = ALL_ROWS.index(rows[0])
    return [
        [
            op,
            0,
            REP if op == "bulk" else 0,
            spec["oids"] if j == 0 else [rows[j - 1][0]],
            ALL_ROWS[first + j : first + j + step],
        ]
        for j in range(0, len(rows) + 1, step)
    ]


class Wire:
    def __init__(self):
        self.h = hashlib.sha256()
        self.n = self.rows = 0
        self.chains = {}

    def add(self, event):
        oid = event[3][0]
        h = self.h
        if event[0] == "get" and len(oid) == len(ROOT) + 3 and tuple(oid[:-2]) == (*ROOT, 9):
            chain = oid[-2]
            if chain not in self.chains:
                self.chains[chain] = hashlib.sha256()
            h = self.chains[chain]
        h.update((pack(event) + "\n").encode())
        self.n += 1
        self.rows += len(event[-1])

    def result(self):
        d = self.h.hexdigest()
        if self.chains:
            d = digest([d, sorted((k, v.hexdigest()) for k, v in self.chains.items())])
        return {"exchanges": self.n, "wire_rows": self.rows, "sha256": d}


@lru_cache(maxsize=256)
def expected_wire(case, count):
    out = Wire()
    if case in BATCH:
        for e in oracle(case)[:count]:
            out.add(e)
        return out.result()
    for _ in range(count):
        for event in oracle(case):
            out.add(event)
    return out.result()


def schedule(ids, placements):
    """Latin rotations give every arm every slot, and adjacent pairs are independent controls."""
    out = []
    for p in range(placements):
        order = ids if p == 0 else ids[::-1]
        for k in range(len(ids)):
            out.extend((p, "block", k, a) for a in order[k:] + order[:k])
            out.extend((p, "control", k, order[k]) for _ in range(2))
    return out


def limit(cpu):
    os.sched_setaffinity(0, {cpu})
    resource.setrlimit(resource.RLIMIT_AS, (CAP, CAP))


def ticks(cpu):
    for line in Path("/proc/stat").read_text().splitlines():
        fields = line.split()
        if fields and fields[0] == f"cpu{cpu}":
            vals = list(map(int, fields[1:9]))
            return [sum(vals), vals[7]]
    raise ValueError("CPU ticks missing")


def host():
    import platform
    import sys

    cpu = next(
        (
            row.partition(":")[2].strip()
            for row in Path("/proc/cpuinfo").read_text().splitlines()
            if row.split(":")[0].strip() in ("model name", "Hardware")
        ),
        "not-reported",
    )
    return {
        "machine": platform.machine(),
        "system": platform.system(),
        "kernel": platform.release(),
        "cpu_model": cpu,
        "controller_python": platform.python_version(),
        "interpreter_sha256": sha(Path(sys.executable).read_bytes()),
    }


def resources(cpu):
    import errno
    import mmap

    ts = list(Path("/proc/self/task").iterdir())
    from collections import Counter

    masks = Counter(tuple(sorted(os.sched_getaffinity(int(t.name)))) for t in ts)
    need(set(masks) == {(cpu,)}, "thread affinity")
    need(resource.getrlimit(resource.RLIMIT_AS) == (CAP, CAP), "address-space limit")
    try:
        with mmap.mmap(-1, CAP, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS, prot=0):
            raise ValueError("cap not enforced")
    except OSError as e:
        need(e.errno == errno.ENOMEM, "unexpected mmap result")
    return {
        "cpu": cpu,
        "threads": len(ts),
        "thread_masks": [[list(m), n] for m, n in masks.items()],
        "limits": [CAP, CAP],
        "extra_mapping": "ENOMEM",
    }


def valid_resources(r, cpu):
    return (
        set(r) == {"cpu", "threads", "thread_masks", "limits", "extra_mapping"}
        and r["thread_masks"] == [[[cpu], r["threads"]]]
        and r["cpu"] == cpu
        and type(r["threads"]) is int
        and r["threads"] > 0
        and r["limits"] == [CAP, CAP]
        and r["extra_mapping"] == "ENOMEM"
    )


def ident(s):
    return isinstance(s, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", s) is not None
