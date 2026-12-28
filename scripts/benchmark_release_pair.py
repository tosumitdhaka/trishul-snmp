#!/usr/bin/env python3
"""Sequential, same-fixture A/B benchmarks for tagged 0.7.2 vs candidate 0.7.4."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import math
import os
import platform
import select
import statistics
import subprocess
import sys
import time
import tracemalloc
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict, cast

if TYPE_CHECKING:
    from trishul_snmp.types import OID, Response, VarBind

HOST = "127.0.0.1"
COMMUNITY = "benchmark"
# Keep the responder fixture on "public" to match the earlier byte-path example.
WIRE_COMMUNITY = "public"
PREFIX = (1, 3, 6, 1, 4, 1, 99999, 1)
START = 750
REPS = 25
PORTS = 16
PAIR_VERSIONS = {"A": "0.7.2", "B": "0.7.4"}
LAUNCH_TIMEOUT = 120


class Case(TypedDict):
    proof: object
    ns: list[int]
    peak_bytes: int | None


class Report(TypedDict):
    version: str
    module: str
    affinity: list[int]
    cases: dict[str, Case]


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
    return origin / "__init__.py"


async def serve(source: Path) -> None:
    from trishul_snmp.responder.server import V2cResponder
    from trishul_snmp.responder.sources import InMemoryObjectSource
    from trishul_snmp.types import IntegerValue

    fixture = InMemoryObjectSource()
    fixture.set_objects(((*PREFIX, i), IntegerValue(i)) for i in range(1, 1501))
    ports = []
    tasks = []
    async with contextlib.AsyncExitStack() as stack:
        for _ in range(PORTS):
            responder = V2cResponder(
                host=HOST,
                port=0,
                source=fixture,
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
        if len(set(ports)) != PORTS:
            raise RuntimeError("the fixture must use 16 distinct loopback endpoints")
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
    async def verify() -> object:
        replies = await action()
        if len(replies) != replies_per_call:
            raise ValueError("unexpected number of SNMP responses")
        return [verify_response(response, expected) for response in replies]

    proof = await verify()
    durations = []
    if samples:
        for _ in range(30):
            await action()
        for _ in range(samples):
            start = time.perf_counter_ns()
            await action()
            durations.append(time.perf_counter_ns() - start)
        if await verify() != proof:
            raise ValueError("network replies changed after timing")
    return {"ns": durations, "proof": proof, "peak_bytes": None}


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


def time_builder(
    build: Callable[[], bytes | None], expected: bytes, samples: int
) -> tuple[list[int], int | None]:
    if build() != expected:
        raise ValueError("wire proof changed before timing")
    times: list[int] = []
    if not samples:
        return times, None
    for _ in range(100):
        build()
    for _ in range(samples):
        start = time.perf_counter_ns()
        build()
        times.append(time.perf_counter_ns() - start)
    if build() != expected:
        raise ValueError("wire proof changed after timing")
    tracemalloc.start()
    try:
        build()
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
        ns, peak = time_builder(build, expected, samples)
        return {
            "proof": {
                "wire_hex": raw.hex(),
                "rows": count,
                "bytes": len(raw),
                "next_bytes": next_size,
            },
            "ns": ns,
            "peak_bytes": peak,
        }

    return {
        "builder_fit": one_case(4096, REPS, 800 * measure, maximal=True),
        "builder_cap": one_case(484, 12, 800 * measure, maximal=True, value=fixed_string),
        "builder_changed": one_case(
            484, 12 if version == "0.7.2" else 23, 0, maximal=version != "0.7.2"
        ),
    }


def worker(source: Path, side: str, ports: list[int], measure: bool) -> Report:
    version = PAIR_VERSIONS[side]
    identity = source_identity(source, version)
    cases = asyncio.run(network_cases(ports, measure))
    cases.update(builder_cases(version, measure))
    source_identity(source, version)
    return {
        "version": version,
        "module": str(identity),
        "affinity": sorted(os.sched_getaffinity(0)),
        "cases": cases,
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


def equivalent(left: Report, right: Report) -> None:
    if left["cases"].keys() != right["cases"].keys():
        raise ValueError("case lists differ")
    for case, info in left["cases"].items():
        same = info["proof"] == right["cases"][case]["proof"]
        if same == (case == "builder_changed"):
            raise ValueError(f"unexpected equivalence result for {case}: {same}")


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def save_run(
    args: argparse.Namespace,
    sources: dict[str, Path],
    ports: list[int],
    out: Path,
) -> None:
    preflight: dict[str, Report] = {}
    for side, source in sources.items():
        preflight[side] = read_worker(source, side, args.client_cpu, ports, "check")
    equivalent(preflight["A"], preflight["B"])
    write_json(out / "preflight.json", preflight)
    summaries: list[dict[str, object]] = []
    for pair in range(1, args.pairs + 1):
        order = "AB" if pair % 2 else "BA"
        pair_rows: dict[str, object] = {"pair": pair, "order": order}
        for side in order:
            report = read_worker(sources[side], side, args.client_cpu, ports, "time")
            for name, result in report["cases"].items():
                if result["proof"] != preflight[side]["cases"][name]["proof"]:
                    raise ValueError(f"{side} case {name} differs from its preflight")
            write_json(out / f"{pair:02d}-{side}.json", report)
            pair_rows[side] = {
                name: {
                    "n": len(ns),
                    "median_us": statistics.median(ns) / 1000,
                    "p95_us": ns[math.ceil(0.95 * len(ns)) - 1] / 1000,
                    "peak_bytes": data["peak_bytes"],
                }
                for name, data in report["cases"].items()
                if (ns := sorted(data["ns"]))
            }
        summaries.append(pair_rows)
    write_json(out / "summary.json", summaries)


def run(args: argparse.Namespace) -> None:
    sources = {
        side: Path(path).resolve() for side, path in (("A", args.baseline), ("B", args.candidate))
    }
    cpus = {args.client_cpu, args.fixture_cpu}
    if not cpus.issubset(os.sched_getaffinity(0)) or len(cpus) != 2:
        raise ValueError("provide two distinct allowed logical CPU numbers")
    if args.pairs < 6 or args.pairs % 2:
        raise ValueError("use an even number of pairs, at least six")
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
    cmd, env = command(sources["B"], args.fixture_cpu, "--fixture")
    with subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, text=True) as fixture:
        try:
            if (
                fixture.stdout is None
                or not select.select([fixture.stdout], [], [], LAUNCH_TIMEOUT)[0]
            ):
                raise RuntimeError("the loopback fixture did not start before timeout")
            ports = cast("list[int]", json.loads(fixture.stdout.readline()))
            save_run(args, sources, ports, out)
        finally:
            fixture.terminate()
            try:
                fixture.wait(timeout=5)
            except subprocess.TimeoutExpired:
                fixture.kill()
                fixture.wait()
    print(out / "summary.json")


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "--fixture":
        asyncio.run(serve(Path(sys.argv[2])))
        return
    if len(sys.argv) == 6 and sys.argv[1] == "--worker":
        _, _, side, ports, mode, source = sys.argv
        print(json.dumps(worker(Path(source), side, json.loads(ports), mode == "time")))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, help="clean v0.7.2 source worktree")
    parser.add_argument("--candidate", required=True, help="clean v0.7.4 source worktree")
    parser.add_argument(
        "--out", required=True, help="new directory for JSON proofs and raw timings"
    )
    parser.add_argument("--pairs", type=int, default=6)
    parser.add_argument("--client-cpu", type=int, required=True)
    parser.add_argument("--fixture-cpu", type=int, required=True)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
