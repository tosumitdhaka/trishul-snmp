#!/usr/bin/env python3
"""Reproducible hot-path micro-benchmarks for trishul-snmp.

Measures wire codecs (v2c & v3 authPriv cold/warm), MIB registry lookups,
responder GET/GETBULK throughput, and loopback UDP sequential vs. concurrent GETs.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import math
import statistics
import sys
import time
import tracemalloc
from dataclasses import replace
from typing import Any

from trishul_snmp.manager import V2cManager
from trishul_snmp.mib.models import MibModuleRecord, MibNode
from trishul_snmp.mib.registry import MibRegistry
from trishul_snmp.responder.server import V2cResponder
from trishul_snmp.responder.sources import InMemoryObjectSource
from trishul_snmp.security.usm import AuthProtocol, PrivProtocol, UsmModel, UsmUser
from trishul_snmp.types import NULL_VALUE, IntegerValue, OctetStringValue
from trishul_snmp.wire.message import (
    SNMP_V2C_VERSION,
    SnmpMessage,
    decode_message,
    encode_message,
)
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind


def _bench(fn: Any, iterations: int) -> dict[str, float]:
    fn()  # warmup
    start = time.perf_counter()
    for _ in range(iterations):
        fn()
    elapsed = time.perf_counter() - start
    return {
        "us_per_op": round((elapsed / iterations) * 1_000_000, 2),
        "ops_per_sec": round(iterations / elapsed, 1),
    }


def _bench_wire_v2c() -> dict[str, dict[str, float]]:
    pdu_1 = Pdu(
        pdu_type=PduType.RESPONSE,
        request_id=42,
        error_status=0,
        error_index=0,
        varbinds=(RawVarBind((1, 3, 6, 1, 2, 1, 1, 1, 0), OctetStringValue(b"Trishul SNMP")),),
    )
    msg_1 = SnmpMessage(version=SNMP_V2C_VERSION, community="public", pdu=pdu_1)
    raw_1 = encode_message(msg_1)

    pdu_20 = Pdu(
        pdu_type=PduType.RESPONSE,
        request_id=43,
        error_status=0,
        error_index=0,
        varbinds=tuple(
            RawVarBind((1, 3, 6, 1, 2, 1, 2, 2, 1, 2, i), OctetStringValue(f"eth{i}".encode()))
            for i in range(1, 21)
        ),
    )
    msg_20 = SnmpMessage(version=SNMP_V2C_VERSION, community="public", pdu=pdu_20)
    raw_20 = encode_message(msg_20)

    return {
        "v2c_encode_1vb": _bench(lambda: encode_message(msg_1), 10_000),
        "v2c_decode_1vb": _bench(lambda: decode_message(raw_1), 10_000),
        "v2c_encode_20vb": _bench(lambda: encode_message(msg_20), 2_000),
        "v2c_decode_20vb": _bench(lambda: decode_message(raw_20), 2_000),
    }


def _bench_wire_v3() -> dict[str, dict[str, float]]:
    user = UsmUser(
        username="benchuser",
        auth_protocol=AuthProtocol.SHA256,
        auth_key=b"auth-passphrase-1234",
        priv_protocol=PrivProtocol.AES128,
        priv_key=b"priv-passphrase-5678",
    )
    pdu = Pdu(
        pdu_type=PduType.GET,
        request_id=100,
        error_status=0,
        error_index=0,
        varbinds=(RawVarBind((1, 3, 6, 1, 2, 1, 1, 1, 0), IntegerValue(1)),),
    )

    # Cold KDF (fresh UsmModel + unique engine_id)
    cold_model = UsmModel(user=user)
    cold_model._adopt_engine_state(b"\x80\x00\x1f\x88\x80\x01\x02\x03\x04", 1, 100)
    t0 = time.perf_counter()
    wrapped = cold_model.wrap_pdu(pdu)
    cold_elapsed = time.perf_counter() - t0

    return {
        "v3_wrap_cold_authpriv": {
            "us_per_op": round(cold_elapsed * 1_000_000, 2),
            "ops_per_sec": round(1.0 / cold_elapsed, 1),
        },
        "v3_wrap_warm_authpriv": _bench(lambda: cold_model.wrap_pdu(pdu), 3_000),
        "v3_unwrap_warm_authpriv": _bench(lambda: cold_model.unwrap_message(wrapped), 3_000),
    }


def _bench_mib_registry() -> dict[str, dict[str, float]]:
    objects: dict[str, MibNode] = {}
    for i in range(5_000):
        name = f"benchObj{i}"
        oid = (1, 3, 6, 1, 4, 1, 99999, i // 100 + 1, i % 100 + 1)
        objects[name] = MibNode(
            module="BENCH-MIB",
            name=name,
            oid=oid,
            class_name="objecttype",
            object_type="OBJECT-TYPE",
            nodetype="column",
            syntax="Integer32",
            max_access="read-only",
            status="current",
            index=(),
            augments=None,
            description="",
            members=(),
            constraints={},
        )
    mod = MibModuleRecord(
        module="BENCH-MIB",
        language="SMIv2",
        generated_by="bench",
        generated_at="",
        schema_version="1.1",
        producer_version="0.6.2",
        imports={},
        objects=objects,
        notifications={},
        types={},
        module_metadata={},
    )
    registry = MibRegistry(modules={"BENCH-MIB": mod})
    exact_oid = (1, 3, 6, 1, 4, 1, 99999, 25, 50)
    inst_oid = (1, 3, 6, 1, 4, 1, 99999, 25, 50, 7, 11)

    return {
        "mib_lookup_exact_5k": _bench(lambda: registry.lookup_oid(exact_oid), 20_000),
        "mib_lookup_prefix_5k": _bench(lambda: registry.lookup_oid(inst_oid), 20_000),
    }


def _bench_reply(
    responder: V2cResponder,
    request: SnmpMessage,
    full_reply: SnmpMessage,
    byte_limit: int,
    *,
    capped: bool = False,
) -> dict[str, Any]:
    # Check the known OIDs, values, order and envelope before starting the clock.
    # For a capped reply the next varbind must actually take it over the limit.
    build = responder._build_response_bytes
    raw = build(request)
    if raw is None or len(raw) > byte_limit:
        raise ValueError("responder dropped the request or exceeded the byte limit")
    reply = decode_message(raw)
    count = len(reply.pdu.varbinds)
    rows = full_reply.pdu.varbinds
    if capped:
        if not 0 < count < len(rows):
            raise ValueError("expected a nonempty truncated reply")
        longer = replace(full_reply, pdu=replace(full_reply.pdu, varbinds=rows[: count + 1]))
        if len(encode_message(longer)) <= byte_limit:
            raise ValueError("another varbind fits in the capped reply")
    elif count != len(rows):
        raise ValueError("expected the complete reply")
    expected = replace(full_reply, pdu=replace(full_reply.pdu, varbinds=rows[:count]))
    if reply != expected or raw != encode_message(expected):
        raise ValueError("responder reply does not match the expected wire bytes")

    runs = []
    samples_per_run = 200
    for _ in range(5):
        build(request)  # warmup
        samples = []
        for _ in range(samples_per_run):
            start = time.perf_counter_ns()
            build(request)
            samples.append(time.perf_counter_ns() - start)
        samples.sort()

        # Trace a separate warmed call, excluding setup and timing samples.
        tracemalloc.start()
        try:
            build(request)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        runs.append(
            {
                "median_us": round(statistics.median(samples) / 1_000, 2),
                "p95_us": round(samples[math.ceil(0.95 * len(samples)) - 1] / 1_000, 2),
                "peak_bytes": peak,
            }
        )
    return {
        "byte_limit": byte_limit,
        "reply_bytes": len(raw),
        "reply_varbinds": count,
        "samples_per_run": samples_per_run,
        "runs": runs,
    }


def _bench_responder() -> dict[str, Any]:
    source = InMemoryObjectSource()
    prefix = (1, 3, 6, 1, 4, 1, 99999, 1)
    entries = {(*prefix, i): IntegerValue(i) for i in range(1, 1_501)}
    t0 = time.perf_counter()
    source.set_objects(entries.items())
    load_elapsed = time.perf_counter() - t0

    fitting_limit, capped_limit = 4096, 484
    fitting = V2cResponder(source=source, communities=("public",), max_response_bytes=fitting_limit)
    capped = V2cResponder(source=source, communities=("public",), max_response_bytes=capped_limit)
    oid = (*prefix, 750)
    get_pdu = Pdu(PduType.GET, 1, 0, 0, (RawVarBind(oid, NULL_VALUE),))
    get_msg = SnmpMessage(SNMP_V2C_VERSION, "public", get_pdu)
    bulk_msg = replace(get_msg, pdu=replace(get_pdu, pdu_type=PduType.GET_BULK, error_index=25))
    get_reply = replace(
        get_msg,
        pdu=replace(get_pdu, pdu_type=PduType.RESPONSE, varbinds=(RawVarBind(oid, entries[oid]),)),
    )
    bulk_rows = tuple(RawVarBind((*prefix, i), IntegerValue(i)) for i in range(751, 776))
    bulk_reply = replace(get_reply, pdu=replace(get_reply.pdu, varbinds=bulk_rows))

    return {
        "responder_bulk_load_1500": {
            "us_per_op": round(load_elapsed * 1_000_000, 2),
            "ops_per_sec": round(1.0 / load_elapsed, 1),
        },
        "responder_lookup_exact": _bench(lambda: source.lookup_exact(oid), 20_000),
        "responder_get_1vb_fit": _bench_reply(fitting, get_msg, get_reply, fitting_limit),
        "responder_getbulk_r25_fit": _bench_reply(fitting, bulk_msg, bulk_reply, fitting_limit),
        "responder_getbulk_r25_capped": _bench_reply(
            capped, bulk_msg, bulk_reply, capped_limit, capped=True
        ),
    }


async def _bench_async_loopback() -> dict[str, dict[str, float]]:
    source = InMemoryObjectSource()
    source.set_object((1, 3, 6, 1, 2, 1, 1, 1, 0), OctetStringValue(b"bench"))
    responder = V2cResponder(host="127.0.0.1", port=0, source=source, communities=("public",))
    await responder.open()
    task = asyncio.create_task(responder.serve_forever())
    try:
        async with V2cManager(
            host="127.0.0.1",
            port=(responder.local_address or ("127.0.0.1", 0))[1],
            community="public",
        ) as mgr:
            await mgr.get("1.3.6.1.2.1.1.1.0")  # warmup

            n_seq = 200
            t0 = time.perf_counter()
            for _ in range(n_seq):
                await mgr.get("1.3.6.1.2.1.1.1.0")
            seq_elapsed = time.perf_counter() - t0

            n_batches = 20
            batch_size = 16
            t0 = time.perf_counter()
            for _ in range(n_batches):
                await asyncio.gather(*(mgr.get("1.3.6.1.2.1.1.1.0") for _ in range(batch_size)))
            conc_elapsed = time.perf_counter() - t0
            total_conc = n_batches * batch_size
    finally:
        await responder.close()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    return {
        "loopback_seq_get": {
            "us_per_op": round((seq_elapsed / n_seq) * 1_000_000, 2),
            "ops_per_sec": round(n_seq / seq_elapsed, 1),
        },
        "loopback_conc16_get": {
            "us_per_op": round((conc_elapsed / total_conc) * 1_000_000, 2),
            "ops_per_sec": round(total_conc / conc_elapsed, 1),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--responder-only", action="store_true", help="run without UDP or SNMPv3")
    args = parser.parse_args()
    results: dict[str, Any] = {"python": sys.version.split()[0]}
    if args.responder_only:
        results["responder"] = _bench_responder()
    else:
        results.update(
            wire_v2c=_bench_wire_v2c(),
            wire_v3=_bench_wire_v3(),
            mib=_bench_mib_registry(),
            responder=_bench_responder(),
            async_loopback=asyncio.run(_bench_async_loopback()),
        )
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
