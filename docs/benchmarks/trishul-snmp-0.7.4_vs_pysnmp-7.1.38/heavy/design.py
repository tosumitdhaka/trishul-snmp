"""Heavy benchmark protocol, plans, and independent arithmetic transcript oracle."""

import hashlib
import math
import struct
import sys
from collections import Counter
from pathlib import Path

# Baseline utilities are immutable. Explicitly resolve sibling benchmark module.
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from protocol import ARMS as ARMS  # noqa: E402 — explicit immutable sibling module
from protocol import BASE as BASE  # noqa: E402
from protocol import CAP as CAP  # noqa: E402
from protocol import COMMUNITY as COMMUNITY  # noqa: E402
from protocol import HOST as HOST  # noqa: E402
from protocol import TREE as TREE  # noqa: E402
from protocol import emit as emit  # noqa: E402
from protocol import installed as installed  # noqa: E402
from protocol import limit as limit  # noqa: E402
from protocol import line as line  # noqa: E402
from protocol import need  # noqa: E402
from protocol import negative_cap as negative_cap  # noqa: E402
from protocol import pack as pack  # noqa: E402
from protocol import proof as proof  # noqa: E402
from protocol import ticks as ticks  # noqa: E402
from protocol import usage as usage  # noqa: E402

PREFIX = (1, 3, 6, 1, 4, 1, 32473, 2)
TABLES = 200
SLICES = 5
ROWS = 1000
PER_TABLE = SLICES * ROWS
TOTAL = TABLES * PER_TABLE
REP = 50
SENTINELS = REP
SENTROOT = PREFIX[:-1] + (3,)
SCHEMA = 1
CASES = ("warm", "get1", "get10", "walk_slices", "walk_table", "bulkwalk")
# The full sweep is descriptive; repeat suite interleaves same-build controls.
# Both placements have each arm in every order position once.
REPEAT = {
    "0": ("TT", "TDE", "DD", "DET", "EE", "ETD"),
    "1": ("EE", "TED", "TT", "EDT", "DD", "DTE"),
}
FULL_ORDER = "EDT"
PROFILES = {
    "smoke": (4, 2, 2, 1, 2),
    "repeat": (500, 100, 2, 1, 4),
    "full": (10000, 1000, 10, 1, 200),
}
REQ_TAG = {"get": 160, "next": 161, "bulk": 165}


def file_hashes():
    return {
        name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
        for name in (
            "design.py",
            "fixture.py",
            "worker.py",
            "run.py",
            "../protocol.py",
            "../wheels.lock",
        )
    }


def row(rank):
    """Oracle rank -> numeric oid + deterministic typed INTEGER, 0-based rank."""
    if rank >= TOTAL:
        return SENTROOT + (rank - TOTAL + 1,), -(rank - TOTAL + 1)
    t, r = divmod(rank, PER_TABLE)
    s, i = divmod(r, ROWS)
    return PREFIX + (t + 1, s + 1, i + 1), rank + 1


def query_ranks(i, n=1):
    # Interleave every table, varying slice/row independently, never repeat at this scale.
    for j in range(i * n, (i + 1) * n):
        t = j % TABLES
        k = (j // TABLES * 127 + t * 17) % PER_TABLE
        yield t * PER_TABLE + k


def operations(profile, block, case):
    getn, multin, slices, _fullwalk, bulk = PROFILES[profile]
    off = (block * 41) % TABLES
    if case == "warm":
        yield ("get", (row(0)[0],), [0])
        yield ("get", tuple(row(x)[0] for x in query_ranks(0, 10)), list(query_ranks(0, 10)))
        yield ("bulk", (PREFIX + (1, 1),), range(0, 50))
        return
    if case in ("get1", "get10"):
        width, n = (1, getn) if case == "get1" else (10, multin)
        for i in range(n):
            ranks = list(query_ranks(i, width))
            if profile == "smoke" and i == n - 1:
                ranks[-1] = TOTAL - 1
            yield ("get", tuple(row(x)[0] for x in ranks), ranks)
        return
    if case == "walk_slices":
        for j in range(slices):
            t = (
                TOTAL // PER_TABLE - 1
                if profile == "smoke" and j == slices - 1
                else (off + j * 19) % TABLES
            )
            s = 4 if profile == "smoke" else (block + j) % SLICES
            a = t * PER_TABLE + s * ROWS
            yield ("next", (PREFIX + (t + 1, s + 1),), range(a, a + ROWS))
        return
    if case == "walk_table":
        t = TABLES - 1 if profile == "smoke" else off
        yield ("next", (PREFIX + (t + 1,),), range(t * PER_TABLE, (t + 1) * PER_TABLE))
        return
    if case == "bulkwalk":
        for j in range(bulk):
            t = TABLES - 1 if profile == "smoke" and j == bulk - 1 else (off + j * 17) % TABLES
            yield ("bulk", (PREFIX + (t + 1,),), range(t * PER_TABLE, (t + 1) * PER_TABLE))
        return
    raise ValueError(case)


def delivered(profile, block, case):
    return sum(len(r) for _, _, r in operations(profile, block, case))


def request_oracle(profile, block, case):
    """Yield expected request kind/OIDs and reply ranks, including discarded boundary rows."""
    for kind, oids, ranks in operations(profile, block, case):
        if kind == "get" or case == "warm":
            yield kind, oids, ranks
            continue
        step = 1 if kind == "next" else REP
        start, stop = ranks.start, ranks.stop
        for a in range(start, stop + step, step):
            cursor = oids if a == start else (row(a - 1)[0],)
            yield kind, cursor, range(a, a + step)


class Transcript:
    """Canonical streamed evidence, bounded memory regardless of operation size."""

    def __init__(self):
        self.hash = hashlib.sha256()
        self.count = Counter()

    def append(self, kind, oids, reply):
        # Exact request shapes plus response content; ignore wire-specific request IDs.
        self.count["requests"] += 1
        self.count[kind] += 1
        self.count["request_varbinds"] += len(oids)
        self.count["reply_varbinds"] += len(reply)
        self.hash.update(struct.pack(">BHH", REQ_TAG[kind], len(oids), len(reply)))
        for oid in oids:
            self.add_oid(oid)
        for oid, v in reply:
            self.add_oid(oid)
            self.hash.update(struct.pack(">i", v))

    def add_oid(self, oid):
        self.hash.update(struct.pack(">B", len(oid)))
        self.hash.update(struct.pack(">" + "I" * len(oid), *oid))

    def result(self):
        return {"counts": dict(self.count), "sha256": self.hash.hexdigest()}


def expected(profile, block, case):
    h = Transcript()
    for kind, oids, ranks in request_oracle(profile, block, case):
        h.append(kind, oids, [row(i) for i in ranks])
    out = h.result()
    out["delivered"] = delivered(profile, block, case)
    return out


class Returned:
    """Digest checked ordered integer results, including operation boundaries."""

    def __init__(self):
        self.h = hashlib.sha256()
        self.count = 0

    def add(self, rank, oid, v):
        need((oid, v) == row(rank), "wrong OID/value/order")
        # Rank uniquely maps all valid instances.
        self.h.update(struct.pack(">I", rank))
        self.count += 1

    def result(self):
        return {"rows": self.count, "sha256": self.h.hexdigest()}


def expected_returned(profile, block, case):
    ret = Returned()
    for _, _, r in operations(profile, block, case):
        for i in r:
            ret.h.update(struct.pack(">I", i))
            ret.count += 1
    return ret.result()


class Hist:
    """Integer latency histogram: 32 logarithmic subdivisions per octave."""

    def __init__(self):
        self.bins = Counter()
        self.total = 0
        self.min = None
        self.max = 0

    @staticmethod
    def bucket(n):
        need(type(n) is int and n > 0, "non-positive latency")
        e = max(0, n.bit_length() - 6)
        return (n >> e) << e

    @staticmethod
    def upper(lo):
        return lo + (1 << max(0, lo.bit_length() - 6)) - 1

    def add(self, n):
        self.bins[self.bucket(n)] += 1
        self.total += n
        self.min = n if self.min is None else min(self.min, n)
        self.max = max(self.max, n)

    def result(self):
        return {
            "ns_sum": self.total,
            "min_ns": self.min,
            "max_ns": self.max,
            "bins": sorted([k, v] for k, v in self.bins.items()),
        }


def quantile(hist, q):
    target = math.ceil(q * sum(c for _, c in hist["bins"]))
    for lo, n in hist["bins"]:
        target -= n
        if target <= 0:
            return [max(lo, hist["min_ns"]), min(Hist.upper(lo), hist["max_ns"])]
    raise ValueError("no observations")
