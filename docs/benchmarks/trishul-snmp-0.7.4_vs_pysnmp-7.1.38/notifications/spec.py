"""Valid numeric community notification data, schedule, and shared benchmark helpers."""

import asyncio
import hashlib
import json
import sys
from pathlib import Path
from time import perf_counter_ns, process_time_ns

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent))
import protocol as base  # noqa: E402

CAP = base.CAP
HOST = base.HOST
COMMUNITY = base.COMMUNITY
PREFIX = (1, 3, 6, 1, 4, 1, 32473, 4)
UP = (1, 3, 6, 1, 2, 1, 1, 3, 0)
NO = (1, 3, 6, 1, 6, 3, 1, 1, 4, 1, 0)
NOTIF = PREFIX + (99, 0, 1)
UPTIME = 123456
CASES = (
    "trap_small_serial",
    "trap_large_serial",
    "trap_small_burst",
    "trap_large_burst",
    "inform_small",
    "inform_large",
)
TWO = (("TT", "TE", "ET", "EE", "TE", "ET"), ("EE", "ET", "TE", "TT", "ET", "TE"))
THREE = (("TT", "TDE", "DD", "DET", "EE", "ETD"), ("EE", "TED", "TT", "EDT", "DD", "DTE"))


def schedule(mode, place, smoke=False):
    if smoke:
        return ["TE" if mode == "listener" else "TDE"]
    return list(THREE[place] if mode == "sender" else TWO[place])


def batches(case, smoke):
    n = 4 if smoke else 16
    reps = 2 if smoke else 20
    return [1] + ([n] * reps if "burst" in case else [1] * (3 if smoke else 32))


def clocks():
    return perf_counter_ns(), process_time_ns()


def elapsed(start):
    e = clocks()
    return [e[i] - start[i] for i in (0, 1)]


def digest(x):
    return base.digest(x)


def files():
    return {
        n: hashlib.sha256((HERE / n).read_bytes()).hexdigest()
        for n in (
            "spec.py",
            "typed.py",
            "peer.py",
            "worker.py",
            "run.py",
            "../protocol.py",
            "../wheels.lock",
        )
    }


def payload(seq, large):
    p = [(PREFIX + (1, 0), "integer", seq)]
    if large:
        types = [
            ("octet-string", b"synthetic sample 0123456789".hex()),
            ("object-identifier", PREFIX + (7, 0)),
            ("counter32", 12345678),
            ("gauge32", 7654321),
            ("timeticks", 4567),
            ("ip-address", "192.0.2.1"),
            ("integer", -17),
        ]
        p += [(PREFIX + (i + 2, 0), *types[i % len(types)]) for i in range(23)]
    return tuple(p)


def notice(seq, case):
    return ((UP, "timeticks", UPTIME), (NO, "object-identifier", NOTIF)) + payload(
        seq, "large" in case
    )


def seq_of(rows):
    base.need(
        len(rows) >= 3 and rows[2][0] == PREFIX + (1, 0) and rows[2][1] == "integer",
        "sequence binding",
    )
    return rows[2][2]


def verify_rows(rows, case, seq):
    base.need(tuple(rows) == notice(seq, case), "wrong typed notification/order")


def expected_hash(case, seqs):
    return digest([notice(s, case) for s in seqs])


async def stdin():
    reader = asyncio.StreamReader()
    await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(reader), sys.stdin
    )
    return reader


async def read(reader):
    x = await reader.readline()
    base.need(x, "controller EOF")
    return json.loads(x)
