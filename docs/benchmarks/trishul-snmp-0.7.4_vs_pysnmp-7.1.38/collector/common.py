"""Shared, workload-only definitions (no candidate imports)."""

import asyncio
import hashlib
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(1, str(HERE.parent))
import protocol as b  # noqa: E402

M = json.loads((HERE / "workload.json").read_text())
SCH = M["schedule"]
PER = SCH["period_ns"]
SEC = 1_000_000_000
BURST = SCH["burst_size"]
ORACLE = M["oracle"]
ROOT = tuple(ORACLE["poll"]["prefix"])
OFFSET = ORACLE["poll"]["reply_value"]["offset"]
UP, TRAP, SEQ = (tuple(v["oid"]) for v in ORACLE["trap"]["bindings"])
UPTIME, IDENT = (
    ORACLE["trap"]["bindings"][0]["value"],
    tuple(ORACLE["trap"]["bindings"][1]["value"]),
)
now = time.monotonic_ns
cpu = time.process_time_ns


def trap_rows(i):
    return ((UP, "timeticks", UPTIME), (TRAP, "object-identifier", IDENT), (SEQ, "integer", i))


def poll_row(i):
    return ((*ROOT, i), "integer", OFFSET + i)


def stamp():
    return {
        n: hashlib.sha256((HERE / n).read_bytes()).hexdigest()
        for n in (
            "workload.json",
            "common.py",
            "peer.py",
            "worker.py",
            "run.py",
            "replay.py",
            "../wheels.lock",
            "../protocol.py",
        )
    }


def rss():
    return int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGESIZE") // 1024


async def wait(t):
    while (left := t - now()) > 0:  # noqa: ASYNC110 - recheck absolute deadline
        await asyncio.sleep(left / SEC)


async def reader():
    r = asyncio.StreamReader()
    await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(r), sys.stdin
    )
    return r


async def get(r):
    line = await r.readline()
    b.need(line, "controller disconnected")
    return json.loads(line)


def strict_guard(c):
    return {"limits": b.proof(c), "negative_cap": b.negative_cap()}


def packages(arm):
    rows = json.loads((HERE.parent / "wheels.lock").read_text())
    want = {
        r["package"]: [r["version"], *r["payload"]]
        for r in rows
        if r["role"] == ("local" if arm == "T" else "runtime")
    }
    got = b.installed(arm)
    b.need(got == want, "installed distribution differs from lock")
    return got


def inputs():
    return {
        r["file"]: r["sha256"]
        for r in json.loads((HERE.parent / "wheels.lock").read_text())
        if r["role"] in ("runtime", "local")
    }


def origins(arm):
    """Assert loaded modules came from the distributions just verified; redact absolute paths."""
    from importlib import metadata

    names = ["trishul_snmp"] if arm == "T" else ["pysnmp", "pyasn1"]
    for n in names:
        path = Path(sys.modules[n].__file__).resolve()
        dist = metadata.distribution(n.replace("_", "-"))
        b.need(
            path.is_relative_to(Path(sys.prefix).resolve())
            and path == Path(dist.locate_file(n + "/__init__.py")).resolve(),
            "loaded module origin",
        )
    return names
