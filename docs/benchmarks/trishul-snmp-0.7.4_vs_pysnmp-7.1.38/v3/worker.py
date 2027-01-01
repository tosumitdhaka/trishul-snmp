"""Isolated installed-wheel client; emits only checked rows and process evidence."""

import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from design import (
    AUTH,
    HOST,
    OID,
    PRIV,
    USER,
    VALUE,
    actual_install,
    need,
    negative_cap,
    proof,
    runtime,
    usage,
)


def clock():
    return time.perf_counter_ns(), time.process_time_ns()


def delta(t):
    return [a - b for a, b in zip(clock(), t, strict=True)]


def checkpoint(name):
    print(json.dumps({"marker": name}), flush=True)
    need(sys.stdin.readline().strip() == "ok", "missing wire barrier")


async def work(arm, mode, port, cpu, primers, count):
    guard = proof(cpu)
    neg = negative_cap()
    pre = usage()
    t = clock()
    if arm == "T":
        from trishul_snmp import OctetStringValue, V3Manager
        from trishul_snmp.security.usm import AuthProtocol, PrivProtocol, UsmUser
    else:
        import pysnmp.hlapi.v3arch.asyncio as api
        from pysnmp.proto.rfc1902 import OctetString
    imports = delta(t)
    ispriv = mode == "authPriv"
    t = clock()
    if arm == "T":
        user = UsmUser(
            username=USER,
            auth_protocol=AuthProtocol.SHA256,
            auth_key=AUTH.encode(),
            priv_protocol=PrivProtocol.AES128 if ispriv else PrivProtocol.NONE,
            priv_key=PRIV.encode() if ispriv else b"",
        )
        manager = V3Manager(host=HOST, port=port, user=user, context_name=b"", timeout=2, retries=0)
        arg = OID
        await manager.open()

        async def get():
            return await manager.get(arg)

        def verify(raw):
            need(
                int(raw.error_status) == raw.error_index == 0 and len(raw.varbinds) == 1, "response"
            )
            row = raw.varbinds[0]
            need(
                tuple(row.oid) == OID
                and type(row.value) is OctetStringValue
                and row.value.value == VALUE,
                "typed OID or value",
            )
    else:
        engine = api.SnmpEngine()
        user = api.UsmUserData(
            USER,
            AUTH,
            PRIV if ispriv else None,
            authProtocol=api.USM_AUTH_HMAC192_SHA256,
            privProtocol=api.USM_PRIV_CFB128_AES if ispriv else api.USM_PRIV_NONE,
        )
        context = api.ContextData(contextName=b"")
        arg = api.ObjectType(api.ObjectIdentity(OID))
        target = await api.UdpTransportTarget.create((HOST, port), timeout=2, retries=0)

        async def get():
            return await api.get_cmd(engine, user, target, context, arg, lookupMib=False)

        def verify(raw):
            err, status, index, rows = raw
            need(
                err is None and int(status) == int(index) == 0 and len(rows) == 1,
                "response: " + str(err),
            )
            oid, val = rows[0]
            need(
                tuple(oid) == OID and val.tagSet == OctetString.tagSet and val.asOctets() == VALUE,
                "typed OID or value",
            )

    ready = delta(t)
    start = clock()
    first = await get()
    cold_end = clock()
    first_time = [j - i for j, i in zip(cold_end, start, strict=True)]
    cold = [j - i for j, i in zip(cold_end, t, strict=True)]
    verify(first)
    cold_usage = usage()
    checkpoint("cold")
    for _ in range(primers):
        verify(await get())
    checkpoint("primers")
    durations = []
    for _ in range(count):
        start = clock()
        reply = await get()
        durations.append(delta(start))
        verify(reply)
    end_usage = usage()
    checkpoint("warm")
    post = proof(cpu)
    if arm == "T":
        await manager.close()
    else:
        engine.close_dispatcher()
    return dict(
        runtime=runtime(),
        guard=guard,
        post=post,
        negative=neg,
        install=actual_install(arm),
        samples={"cold": [cold], "warm": durations},
        diagnostics_ns={
            "import": imports,
            "construct_and_ready": ready,
            "first_public_get": first_time,
        },
        usage_us_kib={"baseline": pre, "cold": cold_usage, "warm": end_usage},
        verified=[1, primers, count],
        errors=0,
        timeouts=0,
        answer={"oid": list(OID), "type": "OCTET STRING", "ascii": VALUE.decode()},
    )


if __name__ == "__main__":
    arm, mode = sys.argv[1:3]
    port, cpu, primers, count = map(int, sys.argv[3:])
    print(json.dumps(asyncio.run(work(arm, mode, port, cpu, primers, count))), flush=True)
