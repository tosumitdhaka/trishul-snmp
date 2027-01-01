"""Static sparse mixed-type table, portable canonical oracle and schedule."""

import hashlib
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent / "responder-capacity"))
from support import p

BASEOID = (1, 3, 6, 1, 4, 1, 32473, 71)
COLS = 32
INFO = {1: 32, 2: 1000}
REP = 25
CASES = {"small-walk": (1, "next"), "small-bulkwalk": (1, "bulk"), "wide-bulkwalk": (2, "bulk")}
SCHEMA_TAGS = ["INTEGER", "OCTETS", "COUNTER32", "GAUGE32", "OID", "TICKS"]
SCHEDULE = [["TDE", "DET", "ETD"], ["DTE", "TED", "EDT"]]


def root(table):
    return (*BASEOID, table, 1)


def outside(table):
    return (*BASEOID, table, 2, 0)


def has(col, row):
    return (17 * row + 7 * col) % 11 not in (0, 1, 4) and not (col % 11 == 0 and row % 7 == 0)


def fields(col, row):
    tag = SCHEMA_TAGS[(col - 1) % len(SCHEMA_TAGS)]
    if tag == "INTEGER":
        v = row - 500 - col
    elif tag == "OCTETS":
        v = bytes((0, col, 255, row >> 8, row % 256)) + b":if"
    elif tag == "COUNTER32":
        v = 2**31 + 17 * row + col
    elif tag == "GAUGE32":
        v = 1000 * col + row
    elif tag == "OID":
        v = (*BASEOID, 42, col, row)
    else:
        v = (row * 100 + col) * 10
    return tag, v


def expected(table):
    for c in range(1, COLS + 1):
        for r in range(1, INFO[table] + 1):
            if has(c, r):
                yield (*root(table), c, r), *fields(c, r)


def update(sha, oid, tag, val):
    # Stable printable JSONL independent of platform, package classes or repr.
    normalized = val.hex() if tag == "OCTETS" else list(val) if tag == "OID" else val
    sha.update((p.pack([list(oid), tag, normalized]) + "\n").encode("ascii"))


def canonical(table):
    sha = hashlib.sha256()
    counts = [0] * COLS
    types = {tag: 0 for tag in SCHEMA_TAGS}
    first = last = None
    for oid, tag, v in expected(table):
        if first is None:
            first = list(oid)
        last = list(oid)
        update(sha, oid, tag, v)
        counts[oid[-2] - 1] += 1
        types[tag] += 1
    return {
        "count": sum(counts),
        "column_counts": counts,
        "type_counts": types,
        "sha256": sha.hexdigest(),
        "first_oid": first,
        "last_oid": last,
    }


def requests(table, kind):
    stride = 1 if kind == "next" else REP
    yield root(table)
    for index, (oid, _, _) in enumerate(expected(table), 1):
        if index % stride == 0:
            yield oid


def wire_expected(table, kind):
    sha = hashlib.sha256()
    n = 0
    for oid in requests(table, kind):
        n += 1
        sha.update((p.pack(list(oid)) + "\n").encode("ascii"))
    return {
        "count": n,
        "request_cursor_sha256": sha.hexdigest(),
        "terminal_sentinel": list(outside(table)),
    }


def manifest():
    oracle = {t: canonical(t) for t in INFO}
    return {
        "contract": "trishul-benchmark-v1",
        "profile": "wide-sparse-table",
        "cases": [
            {
                "id": case,
                "protocol": "SNMPv2c",
                "operation": "WALK" if kind == "next" else "BULKWALK",
                "fixture_parameters": {
                    "columns": COLS,
                    "possible_row_indexes": INFO[t],
                    "type_cycle": SCHEMA_TAGS,
                    "holes": "(17*r+7*c) mod 11 in {0,1,4} or (c%11==0 and r%7==0)",
                },
                "offered_work": {
                    "iteration": "complete subtree, one column-major numeric cursor",
                    "repetitions": 1 if kind == "next" else REP,
                    "timeout_s": 2,
                    "retries": 0,
                },
                "expected_result": dict(**oracle[t], wire=wire_expected(t, kind)),
                "measurement_units": [
                    "complete subtree wall ns",
                    "client CPU ns",
                    "validated bindings/s",
                    "KiB",
                ],
            }
            for case, (t, kind) in CASES.items()
        ],
        "arms": {
            "T": "Trishul iter_walk",
            "D": "PySNMP v1arch async dispatcher walk/bulk_walk",
            "E": "PySNMP v3arch async engine walk/bulk_walk (v2c on wire)",
        },
        "fixture": "fixed Trishul V2cResponder with preloaded typed rows and external sentinel",
        "schedule": SCHEDULE,
        "resources": {
            "cpu_per_process": 1,
            "address_space_hard_soft_bytes": p.CAP,
            "fixture_on_separate_cpu": True,
        },
        "validations": [
            "all ordered binding OIDs/types/values against independent caller-side iterator",
            "streamed typed SHA and per-column totals",
            "actual request PDU/parameters and cursor transcript",
            "decode only final fixture response to prove out-of-prefix terminator",
            "installed wheel RECORDs and kernel caps",
        ],
    }
