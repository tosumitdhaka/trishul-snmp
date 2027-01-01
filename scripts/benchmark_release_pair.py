#!/usr/bin/env python3
"""Sequential fixed-fixture benchmarks for releases 0.7.2, 0.7.3 and candidate 0.7.4."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import contextvars
import hashlib
import json
import math
import os
import platform
import select
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
import zipfile
from collections.abc import Awaitable, Callable, Iterator, Sequence
from dataclasses import replace
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict, TypeVar, cast

if TYPE_CHECKING:
    from trishul_snmp.manager import V2cManager
    from trishul_snmp.manager.pool import SnmpClientPool
    from trishul_snmp.mib.bundle import MibBundle
    from trishul_snmp.types import OID, Response, VarBind

HOST = "127.0.0.1"
COMMUNITY = "benchmark"
# Keep the responder fixture on "public" to match the earlier byte-path example.
WIRE_COMMUNITY = "public"
PREFIX = (1, 3, 6, 1, 4, 1, 99999, 1)
START = 750
REPS = 25
PORTS = 16
STUDY_PORTS = 64
WALK_PREFIX = (*PREFIX[:-1], 2)
WALK_ROWS = 200
PAIR_VERSIONS = {"A": "0.7.2", "B": "0.7.4"}
THREE_VERSIONS = {"A": "0.7.2", "B": "0.7.3", "C": "0.7.4"}
PUBLISHED_WHEELS = {
    "A": "333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d",
    "B": "ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59",
}
THREE_ORDERS = ("ABC", "CBA", "BCA", "ACB", "CAB", "BAC")
SAMPLE_CPU = contextvars.ContextVar("sample_cpu", default=False)
LAUNCH_TIMEOUT = 120
_Result = TypeVar("_Result")


class OptionalMetrics(TypedDict, total=False):
    cpu_ns: list[int]
    module_reads: int
    repeat_reads: int


class Case(OptionalMetrics):
    proof: object
    ns: list[int]
    peak_bytes: int | None


class Report(TypedDict):
    version: str
    module: str
    affinity: list[int]
    cases: dict[str, Case]
    diagnostics: dict[str, object]


def source_identity(source: Path, version: str) -> Path:
    from trishul_snmp import __version__

    origin = source / "trishul_snmp"
    for name, module in tuple(sys.modules.items()):
        if name == "trishul_snmp" or name.startswith("trishul_snmp."):
            path = getattr(module, "__file__", None)
            if path is None or not Path(path).resolve().is_relative_to(origin):
                raise ValueError(f"{name} did not load from {origin}: {path}")
    if __version__ != version:
        raise ValueError(f"expected version {version}, got {__version__}")
    if any(source.glob("trishul_snmp-*.dist-info")) and metadata.version("trishul-snmp") != version:
        raise ValueError(f"installed distribution metadata does not match {version}")
    return origin / "__init__.py"


async def serve(source: Path, study: bool) -> None:
    from trishul_snmp.responder.server import V2cResponder
    from trishul_snmp.responder.sources import InMemoryObjectSource
    from trishul_snmp.types import IntegerValue

    fixture = InMemoryObjectSource()
    fixture.set_objects(((*PREFIX, i), IntegerValue(i)) for i in range(1, 1501))
    if study:
        fixture.set_objects(((*WALK_PREFIX, i), IntegerValue(i)) for i in range(1, WALK_ROWS + 1))
        fixture.set_object((*PREFIX[:-1], 3, 1), IntegerValue(0))
    ports = []
    tasks = []
    async with contextlib.AsyncExitStack() as stack:
        count = STUDY_PORTS if study else PORTS
        for i in range(count):
            peer_source = fixture
            if study and i:
                peer_source = InMemoryObjectSource()
                peer_source.set_object((*PREFIX, START), IntegerValue(START + i * 100000))
            responder = V2cResponder(
                host=HOST,
                port=0,
                source=peer_source,
                communities=(COMMUNITY,),
                max_response_bytes=4096,
            )
            await responder.open()
            stack.push_async_callback(responder.close)
            address = responder.local_address
            if address is None or address[0] != HOST:
                raise RuntimeError(f"unexpected fixture address: {address}")
            ports.append(address[1])
            tasks.append(asyncio.create_task(responder.serve_forever()))
        if len(set(ports)) != count:
            raise RuntimeError("the fixture must use distinct loopback endpoints")
        source_identity(source, "0.7.4")
        print(json.dumps(ports), flush=True)
        await asyncio.gather(*tasks)


def expected_rows(ids: Sequence[int]) -> list[tuple[OID, str, int]]:
    return [((*PREFIX, i), "integer", i) for i in ids]


def verify_response(
    response: Response, expected: Sequence[tuple[OID, str, int]]
) -> list[tuple[OID, str, int]]:
    from trishul_snmp.types import IntegerValue

    def normalize(vb: VarBind) -> tuple[OID, str, int]:
        if not isinstance(vb.value, IntegerValue):
            raise ValueError(f"unexpected type for {vb.oid}: {type(vb.value).__name__}")
        return (vb.oid, vb.value_type, vb.value.value)

    rows = [normalize(vb) for vb in response.varbinds]
    if response.error_status or response.error_index or rows != expected:
        raise ValueError(f"unexpected v2c response: {response}")
    return rows


async def time_network(
    action: Callable[[], Awaitable[Sequence[Response]]],
    expected: Sequence[tuple[OID, str, int]],
    replies_per_call: int,
    samples: int,
) -> Case:
    def verify(replies: Sequence[Response]) -> object:
        if len(replies) != replies_per_call:
            raise ValueError("unexpected number of SNMP responses")
        return [verify_response(response, expected) for response in replies]

    return await time_action(action, verify, samples, 30)


async def time_action(
    action: Callable[[], Awaitable[_Result]],
    verify: Callable[[_Result], object],
    samples: int,
    warmups: int,
) -> Case:
    proof = verify(await action())
    durations: list[int] = []
    cpu_samples: list[int] = []
    sample_cpu = SAMPLE_CPU.get()
    if samples:
        for _ in range(warmups):
            await action()
        for _ in range(samples):
            cpu_start = time.process_time_ns() if sample_cpu else 0
            start = time.perf_counter_ns()
            try:
                reply = await action()
            except Exception as exc:
                raise RuntimeError(
                    f"sample {len(durations) + 1}/{samples} aborted: {type(exc).__name__}"
                ) from exc
            durations.append(time.perf_counter_ns() - start)
            if sample_cpu:
                cpu_samples.append(time.process_time_ns() - cpu_start)
            if verify(reply) != proof:
                raise ValueError(f"network reply changed at sample {len(durations)}")
            del reply
    result: Case = {"ns": durations, "proof": proof, "peak_bytes": None}
    if sample_cpu:
        result["cpu_ns"] = cpu_samples
    return result


async def network_cases(ports: list[int], measure: bool) -> dict[str, Case]:
    from trishul_snmp.manager import V2cManager
    from trishul_snmp.manager.pool import SnmpClientPool

    async with (
        V2cManager(host=HOST, port=ports[0], community=COMMUNITY, retries=0) as manager,
        SnmpClientPool(retries=0) as pool,
    ):
        first_oid = (*PREFIX, START)
        ten = tuple((*PREFIX, i) for i in range(START, START + 10))

        async def get_one() -> Sequence[Response]:
            return (await manager.get(first_oid),)

        async def get_ten() -> Sequence[Response]:
            return (await manager.get(*ten),)

        async def get_bulk() -> Sequence[Response]:
            return (await manager.get_bulk(first_oid, max_repetitions=REPS),)

        async def fleet() -> Sequence[Response]:
            return await asyncio.gather(
                *(pool.get(HOST, first_oid, port=p, community=COMMUNITY) for p in ports)
            )

        results = {
            "get_1": await time_network(get_one, expected_rows([START]), 1, 300 * measure),
            "get_10": await time_network(
                get_ten, expected_rows(range(START, START + 10)), 1, 300 * measure
            ),
            "getbulk": await time_network(
                get_bulk, expected_rows(range(START + 1, START + REPS + 1)), 1, 300 * measure
            ),
            "fleet_16": await time_network(fleet, expected_rows([START]), PORTS, 120 * measure),
        }
        if pool.socket_count != 1:
            raise ValueError(f"expected one pooled IPv4 socket, got {pool.socket_count}")
        return results


def time_sync(
    action: Callable[[], object],
    expected: object,
    samples: int,
    cpu_samples: list[int] | None = None,
    *,
    warmups: int = 100,
) -> tuple[list[int], int | None]:
    if action() != expected:
        raise ValueError("result changed before timing")
    times: list[int] = []
    if not samples:
        return times, None
    for _ in range(warmups):
        action()
    for _ in range(samples):
        cpu_start = time.process_time_ns() if cpu_samples is not None else 0
        start = time.perf_counter_ns()
        actual = action()
        times.append(time.perf_counter_ns() - start)
        if cpu_samples is not None:
            cpu_samples.append(time.process_time_ns() - cpu_start)
        if actual != expected:
            raise ValueError(f"result changed at sample {len(times)}")
        del actual
    tracemalloc.start()
    try:
        action()
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return times, peak


def builder_cases(version: str, measure: bool) -> dict[str, Case]:
    from trishul_snmp.responder.server import V2cResponder
    from trishul_snmp.responder.sources import InMemoryObjectSource
    from trishul_snmp.types import NULL_VALUE, IntegerValue, OctetStringValue, SnmpValueType
    from trishul_snmp.wire.message import (
        SNMP_V2C_VERSION,
        SnmpMessage,
        decode_message,
        encode_message,
    )
    from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind

    request = SnmpMessage(
        SNMP_V2C_VERSION,
        WIRE_COMMUNITY,
        Pdu(PduType.GET_BULK, 1, 0, REPS, (RawVarBind((*PREFIX, START), NULL_VALUE),)),
    )

    def fixed_string(i: int) -> OctetStringValue:
        return OctetStringValue(f"row-{i:04d}".encode().ljust(20, b"x"))

    def one_case(
        cap: int,
        count: int,
        samples: int,
        maximal: bool,
        value: Callable[[int], SnmpValueType] = IntegerValue,
    ) -> Case:
        source = InMemoryObjectSource()
        source.set_objects(((*PREFIX, i), value(i)) for i in range(1, 1501))
        rows = tuple(RawVarBind((*PREFIX, i), value(i)) for i in range(START + 1, START + REPS + 1))

        def prefix(size: int) -> SnmpMessage:
            return replace(request, pdu=Pdu(PduType.RESPONSE, 1, 0, 0, rows[:size]))

        responder = V2cResponder(
            source=source, communities=(WIRE_COMMUNITY,), max_response_bytes=cap
        )

        def build() -> bytes | None:
            return responder._build_response_bytes(request)

        raw = build()
        expected = encode_message(prefix(count))
        next_size = len(encode_message(prefix(count + 1))) if count < REPS else None
        if raw is None or raw != expected or len(raw) > cap or decode_message(raw) != prefix(count):
            raise ValueError(f"bad reply for {version} at cap {cap}")
        if maximal and next_size is not None and next_size <= cap:
            raise ValueError(f"another varbind fits under cap {cap}")
        cpu_samples: list[int] | None = [] if SAMPLE_CPU.get() else None
        ns, peak = time_sync(build, expected, samples, cpu_samples)
        result: Case = {
            "proof": {
                "wire_hex": raw.hex(),
                "rows": count,
                "bytes": len(raw),
                "next_bytes": next_size,
            },
            "ns": ns,
            "peak_bytes": peak,
        }
        if cpu_samples is not None:
            result["cpu_ns"] = cpu_samples
        return result

    return {
        "builder_fit": one_case(4096, REPS, 800 * measure, maximal=True),
        "builder_cap": one_case(484, 12, 800 * measure, maximal=True, value=fixed_string),
        "builder_changed": one_case(
            484, 12 if version == "0.7.2" else 23, 0, maximal=version != "0.7.2"
        ),
    }


def mib_cases(measure: bool) -> dict[str, Case]:
    """Time a fresh lazy load and first query on the same ten-file catalog."""
    from unittest.mock import patch

    from trishul_snmp import load_bundle
    from trishul_snmp.mib import loader

    target = "BENCH-8-MIB"
    oid = "1.3.6.1.4.1.99999.8"

    def filtered(bundle: MibBundle) -> list[str]:
        return [n.symbolic for n in bundle.search("mode", module=target)]

    def imported(bundle: MibBundle) -> tuple[list[str], str | None]:
        return filtered(bundle), bundle.reverse_enum_map(target, "mode").get(1)

    def run(query: Callable[[MibBundle], object], expected: object) -> Case:
        # Keep the loader spy and the repeated lookup outside all timed calls.
        with patch.object(loader, "_load_module_json", wraps=loader._load_module_json) as read:
            bundle = load_bundle(root, lazy=True)
            first = query(bundle)
            reads = read.call_count
            if first != expected or query(bundle) != expected:
                raise ValueError(f"unexpected lazy MIB result for {query.__name__}")
            repeat = read.call_count - reads
        cpu: list[int] = []
        ns, peak = time_sync(
            lambda: query(load_bundle(root, lazy=True)), expected, 100 * measure, cpu, warmups=10
        )
        return {
            "ns": ns,
            "cpu_ns": cpu,
            "proof": expected,
            "peak_bytes": peak,
            "module_reads": reads,
            "repeat_reads": repeat,
        }

    with tempfile.TemporaryDirectory(prefix="tsnmp-bench-") as directory:
        root = Path(directory)
        entries = []
        index = {}
        for i in range(1, 11):
            name = f"BENCH-{i}-MIB"
            filename = f"part-{i}.json"
            address = f"1.3.6.1.4.1.99999.{i}"
            payload: dict[str, object] = {"module": name, "generated_by": "trishul-smi"}
            if i == 5:
                # Only the manifest label is stale. The type has no OID of its own.
                payload["types"] = {
                    "State": {
                        "class": "type",
                        "constraints": {"kind": "enum", "data": [["ready", 1]]},
                    }
                }
            else:
                payload["imports"] = {"BENCH-5-MIB": ["State"]}
                payload["objects"] = {
                    "mode": {
                        "class": "objecttype",
                        "object_type": "OBJECT-TYPE",
                        "nodetype": "scalar",
                        "syntax": "State",
                        "oid": address,
                    }
                }
                index[address] = {"module": name, "object": "mode"}
            entries.append({"file": filename, "module": "OLD-MIB" if i == 5 else name})
            write_json(root / filename, payload)
        write_json(root / "manifest.json", {"modules": entries})
        write_json(root / "oid_index.json", {"oids": index})
        hit = [f"{target}::mode"]
        return {
            "mib_filtered": run(filtered, hit),
            "mib_import": run(imported, (hit, "ready")),
            "mib_filter_miss": run(lambda b: b.search("", module="MISSING-MIB"), []),
            "mib_qualified_miss": run(lambda b: b.resolve_node("MISSING-MIB", "mode"), None),
            "mib_scalar": run(lambda b: b.lookup(oid + ".0").symbolic, f"{target}::mode.0"),
        }


def study_fanout(
    ports: list[int],
    managers: Sequence[V2cManager],
    pool: SnmpClientPool,
    measure: bool,
    name: str,
    size: int,
) -> Callable[[], Awaitable[Case]]:
    from trishul_snmp.manager.pool import SnmpClientPool

    first = (*PREFIX, START)

    async def pool_get(p: SnmpClientPool) -> Sequence[Response]:
        return await asyncio.gather(
            *(p.get(HOST, first, port=n, community=COMMUNITY) for n in ports[:size])
        )

    async def action() -> Sequence[Response]:
        if name == "pool_cold":
            async with SnmpClientPool(retries=0, timeout=2) as cold:
                return await pool_get(cold)
        if name == "pool_reused":
            return await pool_get(pool)
        return await asyncio.gather(*(m.get(first) for m in managers[:size]))

    def verify(replies: Sequence[Response]) -> object:
        if len(replies) != size:
            raise ValueError(f"unexpected fan-out count: {len(replies)}")
        return [
            verify_response(resp, [(first, "integer", START + i * 100000)])
            for i, resp in enumerate(replies)
        ]

    async def measure_case() -> Case:
        return await time_action(action, verify, (128 if size < 16 else 64) * measure, 16)

    return measure_case


async def study_network(ports: list[int], measure: bool, rotation: int) -> dict[str, Case]:
    from trishul_snmp.manager import V2cManager
    from trishul_snmp.manager.pool import SnmpClientPool

    def client(port: int) -> V2cManager:
        return V2cManager(host=HOST, port=port, community=COMMUNITY, retries=0, timeout=2)

    async with contextlib.AsyncExitStack() as stack:
        managers = [await stack.enter_async_context(client(p)) for p in ports]
        manager = managers[0]
        pool = await stack.enter_async_context(SnmpClientPool(retries=0, timeout=2))
        first = (*PREFIX, START)
        ten = tuple((*PREFIX, i) for i in range(START, START + 10))

        async def get_one() -> Sequence[Response]:
            return (await manager.get(first),)

        async def get_ten() -> Sequence[Response]:
            return (await manager.get(*ten),)

        async def bulk() -> Sequence[Response]:
            return (await manager.get_bulk(first, max_repetitions=REPS),)

        def walk_proof(walk: tuple[VarBind, ...]) -> object:
            rows = [((vb.oid), vb.value.type_name, vb.value.to_display_string()) for vb in walk]
            if rows != [((*WALK_PREFIX, i), "integer", str(i)) for i in range(1, WALK_ROWS + 1)]:
                raise ValueError("unexpected BULKWALK rows")
            return rows

        async def walk_case() -> Case:
            async def action() -> tuple[VarBind, ...]:
                return await manager.bulkwalk(WALK_PREFIX, max_repetitions=REPS)

            return await time_action(action, walk_proof, 72 * measure, 12)

        jobs: list[tuple[str, Callable[[], Awaitable[Case]]]] = [
            ("get_1", lambda: time_network(get_one, expected_rows([START]), 1, 200 * measure)),
            (
                "get_10",
                lambda: time_network(
                    get_ten, expected_rows(range(START, START + 10)), 1, 200 * measure
                ),
            ),
            (
                "getbulk",
                lambda: time_network(
                    bulk, expected_rows(range(START + 1, START + REPS + 1)), 1, 200 * measure
                ),
            ),
            ("bulkwalk", walk_case),
        ]
        jobs.extend(
            (f"{mode}_{size}", study_fanout(ports, managers, pool, measure, mode, size))
            for size in (1, 4, 16, 64)
            for mode in ("pool_reused", "pool_cold", "managers_reused")
        )
        start = rotation % len(jobs)
        result = {name: await action() for name, action in jobs[start:] + jobs[:start]}
        if pool.socket_count != 1:
            raise ValueError(f"expected one pooled IPv4 socket, got {pool.socket_count}")
        return result


def host_snapshot(cpus: Sequence[int]) -> dict[str, object]:
    def read(path: str) -> str | None:
        try:
            return Path(path).read_text().strip()
        except OSError:
            return None

    raw = read("/proc/stat") or ""
    selected = {f"cpu{i}" for i in cpus}
    return {
        "loadavg": read("/proc/loadavg"),
        "cpu_counters": [
            line for line in raw.splitlines() if line.split()[:1] and line.split()[0] in selected
        ],
        "schedstat": read("/proc/self/schedstat"),
        "cgroup_path": read("/proc/self/cgroup"),
        "cgroup_cpu_max": read("/sys/fs/cgroup/cpu.max"),
        "cgroup_cpu_stat": read("/sys/fs/cgroup/cpu.stat"),
        "thread_siblings": {
            str(cpu): read(f"/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list")
            for cpu in cpus
        },
    }


def worker(source: Path, side: str, ports: list[int], mode: str) -> Report:
    version = PAIR_VERSIONS.get(side, side)
    identity = source_identity(source, version)
    affinity = sorted(os.sched_getaffinity(0))
    three = mode.startswith("tri-")
    SAMPLE_CPU.set(three)
    study = three or mode.startswith("study-")
    measure = "time" in mode
    before = host_snapshot(affinity) if study else {}
    start_wall, start_cpu = time.perf_counter_ns(), time.process_time_ns()
    if study:
        cases = asyncio.run(study_network(ports, measure, int(mode.rsplit(":", 1)[1])))
    else:
        cases = asyncio.run(network_cases(ports, measure))
    cases.update(builder_cases(version, measure))
    if three:
        cases.update(mib_cases(measure))
    source_identity(source, version)
    return {
        "version": version,
        "module": str(identity),
        "affinity": affinity,
        "cases": cases,
        "diagnostics": {
            "before": before,
            "after": host_snapshot(affinity),
            "wall_ns": time.perf_counter_ns() - start_wall,
            "cpu_ns": time.process_time_ns() - start_cpu,
            "timed_errors": 0,
            "timed_timeouts": 0,
        }
        if study
        else {},
    }


def revision(source: Path) -> str:
    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", "-C", str(source), *args],
            text=True,
            timeout=LAUNCH_TIMEOUT,
        ).strip()

    if git("status", "--porcelain", "--untracked-files=all", "--", "trishul_snmp"):
        raise ValueError(f"uncommitted package files in {source}")
    return git("rev-parse", "HEAD")


def command(source: Path, cpu: int, *args: str) -> tuple[list[str], dict[str, str]]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env.update(PYTHONPATH=str(source), PYTHONHASHSEED="0")
    return (
        [
            "taskset",
            "-c",
            str(cpu),
            sys.executable,
            "-B",
            "-P",
            "-S",
            str(Path(__file__).resolve()),
            *args,
            str(source),
        ],
        env,
    )


def read_worker(source: Path, side: str, cpu: int, ports: list[int], mode: str) -> Report:
    cmd, env = command(source, cpu, "--worker", side, json.dumps(ports), mode)
    response = subprocess.check_output(cmd, env=env, text=True, timeout=LAUNCH_TIMEOUT)
    result = cast("Report", json.loads(response))
    if result["affinity"] != [cpu]:
        raise ValueError(f"incorrect client affinity: {result['affinity']}")
    return result


def equivalent(left: Report, right: Report, *, cross_version: bool = True) -> None:
    if left["cases"].keys() != right["cases"].keys():
        raise ValueError("case lists differ")
    for case, info in left["cases"].items():
        same = info["proof"] == right["cases"][case]["proof"]
        if same == (cross_version and case == "builder_changed"):
            raise ValueError(f"unexpected equivalence result for {case}: {same}")


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def save_run(
    args: argparse.Namespace,
    sources: dict[str, Path],
    ports: list[int],
    out: Path,
    *,
    control: bool = False,
    blocks: int | None = None,
    initial_reverse: bool = False,
) -> None:
    if blocks is None:
        blocks = int(args.pairs)
    preflight: dict[str, Report] = {}
    for side, source in sources.items():
        preflight[side] = read_worker(
            sources["A"] if control else source,
            "A" if control else side,
            args.client_cpu,
            ports,
            "study-check:0" if args.study else "check",
        )
    equivalent(preflight["A"], preflight["B"], cross_version=not control)
    write_json(out / "preflight.json", preflight)
    summaries: list[dict[str, object]] = []
    for pair in range(1, blocks + 1):
        order = "AB" if bool(pair % 2) != initial_reverse else "BA"
        labels = {"A": "X", "B": "Y"} if control else {"A": "A", "B": "B"}
        pair_rows: dict[str, object] = {"pair": pair, "order": "".join(labels[x] for x in order)}
        for side in order:
            report = read_worker(
                sources["A"] if control else sources[side],
                "A" if control else side,
                args.client_cpu,
                ports,
                f"study-time:{(pair * 5 + int(initial_reverse)) % 16}" if args.study else "time",
            )
            for name, result in report["cases"].items():
                if result["proof"] != preflight[side]["cases"][name]["proof"]:
                    raise ValueError(f"{side} case {name} differs from its preflight")
            label = labels[side]
            write_json(out / f"{pair:02d}-{label}.json", report)
            pair_rows[label] = summarize(report)
        summaries.append(pair_rows)
    write_json(out / "summary.json", summaries)


def summarize(report: Report) -> dict[str, object]:
    summary: dict[str, object] = {}
    for name, data in report["cases"].items():
        ns = sorted(data["ns"])
        if not ns:
            continue
        q = math.ceil(0.95 * len(ns)) - 1
        row = {
            "n": len(ns),
            "median_us": statistics.median(ns) / 1000,
            "p95_us": ns[q] / 1000,
            "peak_bytes": data["peak_bytes"],
        }
        cpu = sorted(data.get("cpu_ns", []))
        if cpu:
            if len(cpu) != len(ns):
                raise ValueError("CPU and wall sample counts must match")
            row.update(median_cpu_us=statistics.median(cpu) / 1000, p95_cpu_us=cpu[q] / 1000)
        if "module_reads" in data:
            row.update(module_reads=data["module_reads"], repeat_reads=data["repeat_reads"])
        summary[name] = row
    return summary


def verify_wheel_payload(wheel: Path, source: Path, target: Path | None = None) -> None:
    """Check every tracked package file, including data, not just Python modules."""
    tracked = set(
        subprocess.check_output(
            ["git", "-C", str(source), "ls-files", "-z", "--", "trishul_snmp"],
            timeout=LAUNCH_TIMEOUT,
        )
        .decode()
        .split("\0")[:-1]
    )
    with zipfile.ZipFile(wheel) as archive:
        shipped = [
            name
            for name in archive.namelist()
            if name.startswith("trishul_snmp/") and not name.endswith("/")
        ]
        if not tracked or len(shipped) != len(tracked) or set(shipped) != tracked:
            raise ValueError(f"wheel package file list differs from checkout: {wheel.name}")
        for name in shipped:
            expected = (source / name).read_bytes()
            if archive.read(name) != expected:
                raise ValueError(f"wheel payload differs from checkout: {name}")
            if target is not None and (target / name).read_bytes() != expected:
                raise ValueError(f"installed payload differs from checkout: {name}")


def install_wheels(
    sources: dict[str, Path], wheelhouse: Path, out: Path, *, verify_published: bool = False
) -> tuple[dict[str, Path], dict[str, str]]:
    installed: dict[str, Path] = {}
    hashes: dict[str, str] = {}
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "PIP_"))}
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    for side, version in THREE_VERSIONS.items():
        wheels = sorted(wheelhouse.glob(f"trishul_snmp-{version}-*.whl"))
        if len(wheels) != 1:
            raise ValueError(f"expected one wheel for {version} in {wheelhouse}")
        wheel = wheels[0]
        source = sources[side]
        hashes[side] = hashlib.sha256(wheel.read_bytes()).hexdigest()
        if verify_published and side in PUBLISHED_WHEELS and hashes[side] != PUBLISHED_WHEELS[side]:
            raise ValueError(f"wheel SHA-256 does not match published {version}")
        verify_wheel_payload(wheel, source)
        target = out / "installed" / side
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--no-index",
                "--no-deps",
                "--no-compile",
                "--target",
                str(target),
                str(wheel),
            ],
            env=env,
            check=True,
            timeout=LAUNCH_TIMEOUT,
            stdout=subprocess.DEVNULL,
        )
        verify_wheel_payload(wheel, source, target)
        installed[side] = target
    return installed, hashes


def three_worker(
    args: argparse.Namespace, sources: dict[str, Path], ports: list[int], label: str, mode: str
) -> Report:
    side = "A" if label in {"X", "Y"} else label
    return read_worker(sources[side], THREE_VERSIONS[side], args.client_cpu, ports, mode)


def three_preflight(
    args: argparse.Namespace, sources: dict[str, Path], ports: list[int]
) -> dict[str, Report]:
    proof = {label: three_worker(args, sources, ports, label, "tri-check:0") for label in "ABCXY"}
    equivalent(proof["X"], proof["Y"], cross_version=False)
    equivalent(proof["A"], proof["B"])
    equivalent(proof["A"], proof["C"])
    equivalent(proof["B"], proof["C"], cross_version=False)
    return proof


def sample_plan() -> dict[str, int]:
    counts = {
        "get_1": 200,
        "get_10": 200,
        "getbulk": 200,
        "bulkwalk": 72,
        "builder_fit": 800,
        "builder_cap": 800,
        "builder_changed": 0,
    }
    counts.update(
        {
            f"{mode}_{size}": 128 if size < 16 else 64
            for size in (1, 4, 16, 64)
            for mode in ("pool_reused", "pool_cold", "managers_reused")
        }
    )
    counts.update(
        dict.fromkeys(
            ("mib_filtered", "mib_import", "mib_filter_miss", "mib_qualified_miss", "mib_scalar"),
            100,
        )
    )
    return counts


def validate_worker(report: Report, reference: Report, label: str, cpu: int) -> None:
    """Require all cases and both raw clocks before accepting any worker."""
    side = "A" if label in {"X", "Y"} else label
    if (
        report["version"] != THREE_VERSIONS[side]
        or reference["version"] != report["version"]
        or report["affinity"] != [cpu]
        or reference["affinity"] != [cpu]
        or reference["module"] != report["module"]
    ):
        raise ValueError(f"worker identity/affinity mismatch for {label}")
    expected = sample_plan()
    if set(report["cases"]) != set(expected):
        raise ValueError(f"incomplete case set for {label}")
    equivalent(report, reference, cross_version=False)
    for name, count in expected.items():
        row = report["cases"][name]
        for raw in (row["ns"], row.get("cpu_ns", [])):
            if len(raw) != count or any(type(n) is not int or n <= 0 for n in raw):
                raise ValueError(f"invalid wall/CPU samples for {label}/{name}")
        if name.startswith("mib_") and (
            "module_reads" not in row
            or "repeat_reads" not in row
            or row["module_reads"] != reference["cases"][name].get("module_reads")
            or row["repeat_reads"] != reference["cases"][name].get("repeat_reads")
        ):
            raise ValueError(f"MIB reads changed for {label}/{name}")
    if any(report["diagnostics"].get(key) != 0 for key in ("timed_errors", "timed_timeouts")):
        raise ValueError(f"unsuccessful worker: {label}")


def save_permutations(
    args: argparse.Namespace,
    sources: dict[str, Path],
    ports: list[int],
    out: Path,
    proof: dict[str, Report],
    *,
    control: bool,
) -> None:
    orders = ("XY", "YX") * (args.controls // 2) if control else THREE_ORDERS
    preflight = {k: proof[k] for k in ("XY" if control else "ABC")}
    write_json(out / "preflight.json", preflight)
    summaries: list[dict[str, object]] = []
    for block, order in enumerate(orders, 1):
        block_rows: dict[str, object] = {"block": block, "order": order}
        for position, label in enumerate(order, 1):
            rotation = block * 5 + (0 if control else 3)
            start = time.monotonic_ns()
            report = three_worker(args, sources, ports, label, f"tri-time:{rotation % 16}")
            report["diagnostics"].update(
                block=block,
                position=position,
                rotation=rotation % 16,
                launch_ns=start,
                finish_ns=time.monotonic_ns(),
            )
            validate_worker(report, preflight[label], label, args.client_cpu)
            write_json(out / f"{block:02d}-{label}.json", report)
            block_rows[label] = summarize(report)
        summaries.append(block_rows)
        print(f"{out.name} block {block} ({order}) complete", flush=True)
    write_json(out / "summary.json", summaries)


@contextlib.contextmanager
def open_fixture(source: Path, cpu: int, study: bool) -> Iterator[list[int]]:
    cmd, env = command(source, cpu, "--fixture-study" if study else "--fixture")
    with subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, text=True) as fixture:
        try:
            if (
                fixture.stdout is None
                or not select.select([fixture.stdout], [], [], LAUNCH_TIMEOUT)[0]
            ):
                raise RuntimeError("the loopback fixture did not start before timeout")
            yield cast("list[int]", json.loads(fixture.stdout.readline()))
        finally:
            fixture.terminate()
            try:
                fixture.wait(timeout=5)
            except subprocess.TimeoutExpired:
                fixture.kill()
                fixture.wait()


def run_three(args: argparse.Namespace) -> None:
    sources = {
        side: Path(path).resolve()
        for side, path in {
            "A": args.baseline,
            "B": args.midpoint,
            "C": args.candidate,
        }.items()
    }
    cpus = [args.client_cpu, args.fixture_cpu]
    out = Path(args.out).resolve()
    out.mkdir(parents=True)
    revisions = {side: revision(source) for side, source in sources.items()}
    wheels: dict[str, str] = {}
    if args.wheelhouse:
        sources, wheels = install_wheels(
            sources, Path(args.wheelhouse).resolve(), out, verify_published=args.verify_published
        )
    write_json(
        out / "environment.json",
        {
            "versions": THREE_VERSIONS,
            "revisions": revisions,
            "wheel_sha256": wheels,
            "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "python": sys.version,
            "system": platform.platform(),
            "client_cpu": args.client_cpu,
            "fixture_cpu": args.fixture_cpu,
            "controls": args.controls,
            "orders": THREE_ORDERS,
        },
    )
    with open_fixture(sources["C"], args.fixture_cpu, study=True) as ports:
        write_json(out / "host-start.json", host_snapshot(cpus))
        proof = three_preflight(args, sources, ports)
        print("All three release and control preflights matched", flush=True)
        for name, control in (("AA", True), ("ABC", False)):
            group = out / name
            group.mkdir()
            save_permutations(args, sources, ports, group, proof, control=control)
        write_json(out / "host-end.json", host_snapshot(cpus))
    print(out)


def run(args: argparse.Namespace) -> None:
    sources = {
        side: Path(path).resolve() for side, path in (("A", args.baseline), ("B", args.candidate))
    }
    cpus = {args.client_cpu, args.fixture_cpu}
    if not cpus.issubset(os.sched_getaffinity(0)) or len(cpus) != 2:
        raise ValueError("provide two distinct allowed logical CPU numbers")
    if args.pairs < 6 or args.pairs % 2:
        raise ValueError("use an even number of pairs, at least six")
    if args.study and (args.controls < 2 or args.controls % 2):
        raise ValueError("use at least two A/A control pairs and an even count")
    if args.verify_published and not args.wheelhouse:
        raise ValueError("--verify-published requires --wheelhouse")
    if args.midpoint:
        if not args.study or args.pairs != 6:
            raise ValueError("the midpoint requires --study and exactly six balanced blocks")
        run_three(args)
        return
    if args.wheelhouse:
        raise ValueError("--wheelhouse requires --study and --midpoint")
    out = Path(args.out)
    out.mkdir(parents=True)
    write_json(
        out / "environment.json",
        {
            "revisions": {side: revision(source) for side, source in sources.items()},
            "runner": str(Path(__file__).resolve()),
            "python": sys.version,
            "system": platform.platform(),
            "client_cpu": args.client_cpu,
            "fixture_cpu": args.fixture_cpu,
            "pairs": args.pairs,
        },
    )
    with open_fixture(sources["B"], args.fixture_cpu, args.study) as ports:
        if args.study:
            write_json(out / "host-start.json", host_snapshot(sorted(cpus)))
            for name, blocks, control, reverse in (
                ("AA", args.controls, True, False),
                ("AB1", args.pairs // 2, False, False),
                ("AB2", args.pairs // 2, False, True),
            ):
                group = out / name
                group.mkdir()
                save_run(
                    args,
                    sources,
                    ports,
                    group,
                    blocks=blocks,
                    control=control,
                    initial_reverse=reverse,
                )
                print(f"{name} complete", flush=True)
            write_json(out / "host-end.json", host_snapshot(sorted(cpus)))
        else:
            save_run(args, sources, ports, out)
    print(out if args.study else out / "summary.json")


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] in {"--fixture", "--fixture-study"}:
        asyncio.run(serve(Path(sys.argv[2]), sys.argv[1] == "--fixture-study"))
        return
    if len(sys.argv) == 6 and sys.argv[1] == "--worker":
        _, _, side, ports, mode, source = sys.argv
        print(json.dumps(worker(Path(source), side, json.loads(ports), mode)))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, help="clean v0.7.2 source worktree")
    parser.add_argument("--candidate", required=True, help="clean v0.7.4 source worktree")
    parser.add_argument("--midpoint", help="clean v0.7.3 source worktree for the three-way study")
    parser.add_argument(
        "--wheelhouse", help="use one offline wheel per release in the three-way study"
    )
    parser.add_argument(
        "--out", required=True, help="new directory for JSON proofs and raw timings"
    )
    parser.add_argument(
        "--verify-published",
        action="store_true",
        help="require the recorded published SHA-256 for both older wheels",
    )
    parser.add_argument("--pairs", type=int, default=6)
    parser.add_argument(
        "--study", action="store_true", help="run the 64-port pool study and A/A controls"
    )
    parser.add_argument("--controls", type=int, default=4, help="A/A pairs before the study")
    parser.add_argument("--client-cpu", type=int, required=True)
    parser.add_argument("--fixture-cpu", type=int, required=True)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
