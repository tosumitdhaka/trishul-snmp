#!/usr/bin/env python3
"""Reproducible hot-path micro-benchmarks for trishul-snmp.

Measures wire codecs (v2c & v3 authPriv cold/warm), MIB registry lookups,
responder GET/GETBULK throughput, and loopback UDP sequential vs. concurrent GETs.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import sys
import time
from typing import Any

from trishul_snmp.manager import V2cManager
from trishul_snmp.mib.models import MibModuleRecord, MibNode
from trishul_snmp.mib.registry import MibRegistry
from trishul_snmp.responder.server import V2cResponder
from trishul_snmp.responder.sources import InMemoryObjectSource
from trishul_snmp.security.usm import AuthProtocol, PrivProtocol, UsmModel, UsmUser
from trishul_snmp.types import IntegerValue, OctetStringValue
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


def _bench_responder() -> dict[str, dict[str, float]]:
    source = InMemoryObjectSource()
    entries = {(1, 3, 6, 1, 4, 1, 99999, 1, i): IntegerValue(i) for i in range(1, 1_501)}
    t0 = time.perf_counter()
    source.set_objects(entries.items())
    load_elapsed = time.perf_counter() - t0

    responder = V2cResponder(source=source, communities=("public",))
    get_pdu = Pdu(
        pdu_type=PduType.GET,
        request_id=1,
        error_status=0,
        error_index=0,
        varbinds=(RawVarBind((1, 3, 6, 1, 4, 1, 99999, 1, 750), IntegerValue(0)),),
    )
    get_msg = SnmpMessage(version=SNMP_V2C_VERSION, community="public", pdu=get_pdu)
    bulk_pdu = Pdu(
        pdu_type=PduType.GET_BULK,
        request_id=2,
        error_status=0,
        error_index=25,
        varbinds=(RawVarBind((1, 3, 6, 1, 4, 1, 99999, 1, 1), IntegerValue(0)),),
    )
    bulk_msg = SnmpMessage(version=SNMP_V2C_VERSION, community="public", pdu=bulk_pdu)

    return {
        "responder_bulk_load_1500": {
            "us_per_op": round(load_elapsed * 1_000_000, 2),
            "ops_per_sec": round(1.0 / load_elapsed, 1),
        },
        "responder_lookup_exact": _bench(
            lambda: source.lookup_exact((1, 3, 6, 1, 4, 1, 99999, 1, 750)), 20_000
        ),
        "responder_get_1vb": _bench(
            lambda: (
                encode_message(resp)
                if (resp := responder._build_response_message(get_msg)) is not None
                else b""
            ),
            5_000,
        ),
        "responder_getbulk_r25": _bench(
            lambda: (
                encode_message(resp)
                if (resp := responder._build_response_message(bulk_msg)) is not None
                else b""
            ),
            1_000,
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
    results: dict[str, Any] = {
        "python": sys.version.split()[0],
        "wire_v2c": _bench_wire_v2c(),
        "wire_v3": _bench_wire_v3(),
        "mib": _bench_mib_registry(),
        "responder": _bench_responder(),
        "async_loopback": asyncio.run(_bench_async_loopback()),
    }
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
