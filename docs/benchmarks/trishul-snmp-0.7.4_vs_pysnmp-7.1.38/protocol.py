"""Fixed study design. No benchmark package imports in this module."""

import errno
import hashlib
import json
import math
import mmap
import os
import resource
import sys
from collections import Counter
from itertools import permutations
from pathlib import Path

CAP = 1 << 30
ROOT = (1, 3, 6, 1, 4, 1, 32473, 1)  # documentation enterprise number
HOST = "127.0.0.1"
COMMUNITY = "benchmark"  # synthetic fixture, not a credential
ARMS = "TDE"
HOT = {
    "get1": (4, 32),
    "get10": (4, 32),
    "same16": (3, 24),
    "fleet16": (3, 24),
    "fleet64": (3, 24),
    "bulk25": (4, 32),
    "walk200": (2, 20),
    "bulkwalk200": (2, 20),
}
COLD = ("import", "construct", "ready", "first")
BASE = "fedcf83afed976cf80379afeb160986eb4b8f92f"
TREE = "80de7d9cfd0201d1d54023d5801355dc28b02d8e"
FILES = ("protocol.py", "worker.py", "fixture.py", "run.py", "wheels.lock")


def need(condition, message):
    if not condition:
        raise ValueError(message)


def pack(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"))


def digest(o):
    return hashlib.sha256(pack(o).encode()).hexdigest()


def stamps():
    here = Path(__file__).parent
    return {name: hashlib.sha256((here / name).read_bytes()).hexdigest() for name in FILES}


def limit(cpu):
    os.sched_setaffinity(0, {cpu})
    resource.setrlimit(resource.RLIMIT_AS, (CAP, CAP))


def proof(cpu):
    threads = list(Path("/proc/self/task").iterdir())
    need(all(os.sched_getaffinity(int(t.name)) == {cpu} for t in threads), "thread affinity")
    need(resource.getrlimit(resource.RLIMIT_AS) == (CAP, CAP), "address-space limit")
    return {"cpu": cpu, "threads": len(threads), "as_bytes": [CAP, CAP]}


def negative_cap():
    try:
        with mmap.mmap(-1, CAP, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS, prot=0):
            raise ValueError("extra 1 GiB mapping unexpectedly admitted")
    except OSError as e:
        need(e.errno == errno.ENOMEM, "unexpected mmap failure")
    return "ENOMEM"


def ticks(cpu):
    for line in Path("/proc/stat").read_text().splitlines():
        x = line.split()
        if x[0] == f"cpu{cpu}":
            v = list(map(int, x[1:9]))
            return [sum(v), v[7]]
    raise ValueError("missing CPU")


def usage():
    u = resource.getrusage(resource.RUSAGE_SELF)
    return [round((u.ru_utime + u.ru_stime) * 1e6), u.ru_maxrss]


def emit(o):
    print(pack(o), flush=True)


def line(pipe):
    s = pipe.readline()
    need(s, "unexpected EOF")
    return json.loads(s)


def schedule(place):
    triples = list(map("".join, permutations(ARMS)))
    pairs = ["TT", "DD", "EE", "DD", "EE", "TT"]
    seq = [x for p in zip(pairs, triples) for x in p]
    return seq if place == 0 else [x[::-1] for x in reversed(seq)]


def order(k):
    names = list(HOT)
    return names[k % len(names) :] + names[: k % len(names)]


def expected_rows(case):
    if case == "get10":
        return [(0, i) for i in range(1, 11)]
    if case == "bulk25":
        return [(0, i) for i in range(1, 26)]
    if case in ("walk200", "bulkwalk200"):
        return [(0, i) for i in range(1, 201)]
    if case == "same16":
        return [(0, i) for i in range(1, 17)]
    if case in ("fleet16", "fleet64"):
        return [(i, i + 1) for i in range(int(case[5:]))]
    return [(0, 1)]


def value(ep, n):
    return 1000 * ep + n


def request_shapes(case):
    # (endpoint, PDU, nonrepeaters, maxrep, ordered root-relative request OIDs);
    # -1 means subtree root. Every request varbind is NULL.
    if case in ("first", "get1"):
        return [(0, "GET", 0, 0, (1,))]
    if case == "get10":
        return [(0, "GET", 0, 0, tuple(range(1, 11)))]
    if case == "same16":
        return [(0, "GET", 0, 0, (i,)) for i in range(1, 17)]
    if case.startswith("fleet"):
        return [(ep, "GET", 0, 0, (i,)) for ep, i in expected_rows(case)]
    if case == "bulk25":
        return [(0, "GET_BULK", 0, 25, (-1,))]
    if case == "walk200":
        return [(0, "GET_NEXT", 0, 0, (i,)) for i in [-1, *range(1, 201)]]
    if case == "bulkwalk200":
        return [(0, "GET_BULK", 0, 25, (i,)) for i in [-1, *range(25, 201, 25)]]
    raise ValueError(case)


def wire(case, n):
    counts = Counter({k: v * n for k, v in Counter(request_shapes(case)).items()})
    return wire_summary(counts, sum(counts.values()), sum(counts.values()), int(n > 0))


def wire_summary(counter, rx, tx, sources=0):
    return {
        "rx": rx,
        "tx": tx,
        "distinct_sources": sources,
        "shapes_sha256": digest(sorted((k, v) for k, v in counter.items())),
    }


def q95(xs):
    return sorted(xs)[math.ceil(0.95 * len(xs)) - 1]


def wheel_id(arm):
    return {"T": "trishul-snmp", "D": "pysnmp", "E": "pysnmp"}[arm]


def installed(arm):
    import base64
    import importlib.metadata as md

    names = {x.metadata["Name"].lower().replace("_", "-") for x in md.distributions()}
    want = {"trishul-snmp": "0.7.4"} if arm == "T" else {"pysnmp": "7.1.38", "pyasn1": "0.6.5"}
    need(names == set(want), f"unexpected distributions {names}")
    out = {}
    for n, v in want.items():
        dist = md.distribution(n)
        need(dist.version == v, "version")
        checked = []
        for f in dist.files:
            if not f.hash or str(f).startswith("..") or ".dist-info/" in str(f):
                continue
            path = Path(dist.locate_file(f)).resolve()
            need(path.is_relative_to(Path(sys.prefix).resolve()), "install origin")
            sha = hashlib.sha256(path.read_bytes()).digest()
            need(
                f.hash.mode == "sha256"
                and base64.urlsafe_b64encode(sha).decode().rstrip("=") == f.hash.value,
                "RECORD",
            )
            checked.append([str(f), sha.hex()])
        need(checked, "no installed package")
        out[n] = [v, len(checked), digest(sorted(checked))]
    return out
