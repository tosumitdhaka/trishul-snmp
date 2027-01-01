"""Untimed per-request operation counts and live heap snapshots for dispatch_expiry.py.

Run in a clean interpreter matching the package under study. Counts instrument
one request inside its existing task (not event-loop startup or the harness).
Heap mode traces allocation through a barrier with 64 live normal requests,
then validates every response and pending-ID cleanup. No clock measurements.
"""

from __future__ import annotations

import argparse
import asyncio
import gc
import json
import runpy
import sys
import tracemalloc
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from types import FrameType
from typing import Any
from unittest.mock import patch

COUNTS = (
    "timers",
    "timer_exec",
    "future",
    "task",
    "task_wakeup",
    "normalize_peer",
    "wait_for",
    "arm_timeout",
    "closure",
    "cancelled_handles",
)


def count(fixture: Any, version: int, mode: str) -> dict[str, Any]:
    fixture.before(version, 1, mode)
    counts: Counter[str] = Counter(dict.fromkeys(COUNTS, 0))
    owners: Counter[str] = Counter()
    handles: list[asyncio.TimerHandle] = []

    async def action() -> Any:
        loop = fixture.loop
        at, fut, task, soon = loop.call_at, loop.create_future, loop.create_task, loop.call_soon

        def new_timer(
            when: float, cb: Callable[..., Any], *args: Any, **kw: Any
        ) -> asyncio.TimerHandle:
            counts["timers"] += 1
            owners[getattr(cb, "__qualname__", str(type(cb)))] += 1
            if getattr(cb, "__closure__", None):
                counts["closure"] += 1

            def callback(*vals: Any) -> None:
                counts["timer_exec"] += 1
                cb(*vals)

            handle: asyncio.TimerHandle = at(when, callback, *args, **kw)
            handles.append(handle)
            return handle

        def new_future(*args: Any, **kw: Any) -> Any:
            counts["future"] += 1
            return fut(*args, **kw)

        def new_task(*args: Any, **kw: Any) -> Any:
            counts["task"] += 1
            return task(*args, **kw)

        def new_soon(cb: Callable[..., Any], *args: Any, **kw: Any) -> Any:
            if getattr(cb, "__name__", "") == "task_wakeup":
                counts["task_wakeup"] += 1
            return soon(cb, *args, **kw)

        def prof(frame: FrameType, event: str, arg: object) -> None:
            if event != "call":
                return
            name = frame.f_code.co_name
            # 3.12 emits profile call events on coroutine resume; count initial entry only.
            if (
                name == "wait_for"
                and frame.f_globals.get("__name__") == "asyncio.tasks"
                and frame.f_lasti < 10
            ):
                counts["wait_for"] += 1
            if frame.f_globals.get("__name__") == "trishul_snmp.transport.pool":
                if name == "_normalize_peer_ip":
                    counts["normalize_peer"] += 1
                elif name == "_arm_timeout":
                    counts["arm_timeout"] += 1

        with (
            patch.object(loop, "call_at", new_timer),
            patch.object(loop, "create_future", new_future),
            patch.object(loop, "create_task", new_task),
            patch.object(loop, "call_soon", new_soon),
        ):
            sys.setprofile(prof)
            try:
                return await fixture.act(version, 1)
            finally:
                sys.setprofile(None)

    answer = fixture.loop.run_until_complete(action())
    fixture.verify(version, 1, mode, answer)
    counts["cancelled_handles"] = sum(h.cancelled() for h in handles)
    return {**dict(counts), "callbacks": dict(owners)}


async def heap(fixture: Any, version: int) -> dict[str, Any]:
    n = 64
    fixture.before(version, n, "deferred")
    fixture.verify(version, n, "deferred", await fixture.act(version, n))
    fixture.before(version, n, "hold")
    gc.collect()
    tracemalloc.start()
    tasks = [fixture.loop.create_task(fixture.one(version, i)) for i in range(n)]
    await asyncio.sleep(0)
    held, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    from trishul_snmp.transport.pool import _PendingCommunityRequest, _PendingV3Request

    records: int | None
    if fixture.standalone:
        dispatcher = fixture.pool._session.dispatcher
        if len(dispatcher._pending) != n or len(dispatcher._issued_request_ids) != n:
            raise ValueError("expected 64 live standalone requests")
        records = None  # standalone holds bare Futures, not pooled records
    else:
        transport = fixture.pool._transport
        if len(transport._pending_v12) != n or len(transport._issued_request_ids) != n:
            raise ValueError("expected 64 live pooled requests")
        records = sum(sys.getsizeof(entry) for entry in transport._pending_v12.values())
    if len(fixture.pending) != n:
        raise ValueError("expected 64 held normal replies")
    for reply, addr in fixture.pending:
        fixture.protocol.datagram_received(reply, addr)
    fixture.verify(version, n, "hold", ("ok", await asyncio.gather(*tasks)))
    return {
        "held": held,
        "peak_until_held": peak,
        "records": records,
        "community_slots": list(_PendingCommunityRequest.__slots__),
        "v3_slots": list(_PendingV3Request.__slots__),
        "v3_record_shallow": sys.getsizeof(object.__new__(_PendingV3Request)),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("--standalone", type=int, choices=[0, 1, 2], default=0)
    parser.add_argument("--heap", action="store_true")
    args = parser.parse_args()
    fixture = runpy.run_path(str(args.probe))["Fixture"](args.standalone)
    try:
        if args.heap:
            result = fixture.loop.run_until_complete(heap(fixture, args.standalone or 2))
        else:
            versions = [args.standalone] if args.standalone else [1, 2]
            result = {
                f"v{version}_{mode}": count(fixture, version, mode)
                for version in versions
                for mode in ["sync", "deferred", "retry", "timeout", "cancel"]
            }
        print(json.dumps(result, sort_keys=True))
    finally:
        fixture.finish()


if __name__ == "__main__":
    main()
