"""One fresh participant interpreter; timings never cross processes."""

import asyncio
import importlib.util
import json
import platform
import re
import resource
import sys
import time
from pathlib import Path

from contract import (
    BATCH,
    COMMUNITY,
    HOST,
    RETRIES,
    TIMEOUT,
    digest,
    emit,
    need,
    resources,
    sha,
    workload,
)
from install import installed


def clock():
    return time.perf_counter_ns(), time.process_time_ns()


def elapsed(start):
    return [a - b for a, b in zip(clock(), start, strict=True)]


def read():
    return json.loads(sys.stdin.readline())


def err_code(exc):
    if isinstance(exc, TimeoutError):
        return "timeout"
    return "runtime-error"


async def batch(obj, spec, want):
    """Keep each real public call outstanding until its reply; validate outside the batch clocks."""
    width, depth = BATCH[spec["batch"]]
    prepared = [(dict(spec, oids=[row[0]]), row) for row in want]
    calls = [obj.operation(s) for s, _ in prepared]
    observed = [None] * len(calls)
    active = peak = 0
    origin = clock()

    async def chain(task):
        nonlocal active, peak
        for step in range(depth):
            i = task * depth + step
            start = clock()
            active += 1
            peak = max(peak, active)
            try:
                result = await calls[i]()
            finally:
                stop = clock()
                active -= 1
            observed[i] = (
                result,
                [stop[k] - start[k] for k in (0, 1)],
                [start[0] - origin[0], stop[0] - origin[0]],
            )

    if width == 1:
        await chain(0)
    else:
        tasks = [asyncio.create_task(chain(i)) for i in range(width)]
        try:
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    batch_ns = elapsed(origin)
    meta = {"ns": batch_ns, "tasks": width, "per_task": depth, "peak_outstanding": peak}
    # Wire/worker evidence independently checks each task's request sequence, not intertask order.
    samples = []
    for i, ((s, row), (raw, dt, window)) in enumerate(zip(prepared, observed, strict=True)):
        try:
            observed_rows = list(obj.rows(s, raw))
            good = (
                observed_rows == [row]
                and type(observed_rows[0][2]) is int
                and all(type(x) is int for x in observed_rows[0][0])
            )
        except TimeoutError:
            raise
        except Exception:
            return "mismatch", "public-result", samples, meta
        if not good:
            return "mismatch", "typed-result", samples, meta
        samples.append(
            {
                "phase": "timed",
                "ns": dt,
                "window_ns": window,
                "slot": i,
                "rows": 1,
                "result_sha256": digest(observed_rows),
            }
        )
    return (
        ("ok", None, samples, meta) if peak == width else ("mismatch", "concurrency", samples, meta)
    )


async def main():
    cfg = read()
    a, cpu = cfg["participant"], cfg["cpu"]
    proof = resources(cpu)
    identity = installed(a, cfg["payload"])
    emit(
        {
            "guard": proof,
            "installed": identity,
            "python": list(sys.version_info[:3]),
            "implementation": platform.python_implementation(),
            "interpreter_sha256": sha(Path(sys.executable).read_bytes()),  # noqa: ASYNC240 - untimed
        }
    )
    need(read() == "go", "controller start")
    start = clock()
    spec = importlib.util.spec_from_file_location("neutral_adapter", cfg["plugin"])
    plugin = importlib.util.module_from_spec(spec)
    obj = None
    unavailable = None
    try:
        spec.loader.exec_module(plugin)
        need(plugin.API == 1, "adapter contract")
        obj = plugin.Adapter(a["variant"])
        await obj.open(HOST, cfg["port"], COMMUNITY, TIMEOUT, RETRIES)
    except (ImportError, AttributeError):
        unavailable = "public-api-absent"
    except Exception as e:
        unavailable = err_code(e)
    setup = elapsed(start)
    for case in cfg["cases"]:
        design, want = workload(case)
        samples = []
        batch_meta = None
        reason = unavailable
        status = "ok"
        if reason:
            status = "unsupported" if reason == "public-api-absent" else "error"
        else:
            try:
                reason = obj.supports(design)
                if reason:
                    if isinstance(reason, str) and re.fullmatch("[a-z0-9-]{1,60}", reason):
                        status = "unsupported"
                    else:
                        status, reason = "error", "runtime-error"
                elif case in BATCH:
                    status, reason, samples, batch_meta = await batch(obj, design, want)
                else:
                    call = obj.operation(design)
                    n = 1 if case == "first-get1" else cfg["samples"] + 1
                    for i in range(n):
                        t = clock()
                        raw = await call()
                        dt = elapsed(t)
                        # First cold lifecycle excludes only the neutral worker handshake and
                        # oracle generation. Setup includes actual package import + session open.
                        if case == "first-get1":
                            dt = [x + y for x, y in zip(dt, setup, strict=True)]
                        try:
                            rows = list(obj.rows(design, raw))
                        except TimeoutError:
                            raise
                        except Exception:
                            status, reason = "mismatch", "public-result"
                            break
                        good = rows == want and all(
                            type(v) is int and all(type(i) is int for i in oid)
                            for oid, _, v in rows
                        )
                        if not good:
                            status, reason = "mismatch", "typed-result"
                            break
                        samples.append(
                            {
                                "phase": "warmup" if case != "first-get1" and i == 0 else "timed",
                                "ns": dt,
                                "rows": len(rows),
                                "result_sha256": digest(rows),
                            }
                        )
            except Exception as e:
                status, reason = "error", err_code(e)
        emit(
            {
                "case": case,
                "status": status,
                "reason": reason,
                "samples": samples,
                "batch": batch_meta,
                "maxrss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            }
        )
        need(read() == "next", "controller barrier")
    if obj and not unavailable:
        await obj.close()
    emit({"done": True, "guard": resources(cpu)})


if __name__ == "__main__":
    asyncio.run(main())
