"""Fresh client process: one arm, all rows, no network other than loopback."""

import asyncio
import importlib
import sys
import time

from protocol import (
    COMMUNITY,
    HOST,
    HOT,
    ROOT,
    emit,
    expected_rows,
    installed,
    line,
    need,
    negative_cap,
    order,
    proof,
    usage,
    value,
)


def clock():
    return time.perf_counter_ns(), time.process_time_ns()


def diff(start):
    end = clock()
    return [end[i] - start[i] for i in (0, 1)]


def barrier(case):
    emit({"case": case})
    need(line(sys.stdin) == "ok", "controller barrier")


async def work(arm, cpu, k, smoke):
    guard = proof(cpu)
    neg = negative_cap()
    emit({"ready": True, "guard": guard})
    ports = line(sys.stdin)
    need(
        len(ports) == len(set(ports)) == 64 and all(1024 <= p <= 65535 for p in ports),
        "loopback ports",
    )
    samples = {}
    stages = {"baseline": usage()}
    t = clock()
    cold_start = t
    if arm == "T":
        from trishul_snmp import IntegerValue, V2cManager
    else:
        m = importlib.import_module(f"pysnmp.hlapi.{'v1arch' if arm == 'D' else 'v3arch'}.asyncio")
        from pysnmp.proto.rfc1902 import Integer32, Null
    samples["import"] = [diff(t)]
    stages["import"] = usage()
    t = clock()

    def inp(oid):
        if arm == "T":
            return oid
        if arm == "D":
            return (oid, Null(""))
        return m.ObjectType(m.ObjectIdentity(oid))

    one = inp(ROOT + (1,))
    if arm == "T":
        single = V2cManager(host=HOST, port=ports[0], community=COMMUNITY, timeout=2, retries=0)
    else:
        eng = m.SnmpDispatcher() if arm == "D" else m.SnmpEngine()
        auth = m.CommunityData(COMMUNITY, mpModel=1)
        ctx = () if arm == "D" else (m.ContextData(),)
    samples["construct"] = [diff(t)]
    stages["construct"] = usage()
    t = clock()
    if arm == "T":
        await single.open()
    else:
        target0 = await m.UdpTransportTarget.create((HOST, ports[0]), timeout=2, retries=0)
    samples["ready"] = [diff(t)]
    stages["ready"] = usage()

    async def get0(*args):
        if arm == "T":
            return await single.get(*args)
        return await m.get_cmd(eng, auth, target0, *ctx, *args, lookupMib=False)

    t = clock()
    first = await get0(one)
    samples["first"] = [diff(t)]
    cold_total = diff(cold_start)
    stages["first"] = usage()

    def verify(case, raw):
        # Every response including warmups is checked; conversion is outside the clocks.
        if arm == "T" and case in ("walk200", "bulkwalk200"):
            bindings = raw
        else:
            many = (
                raw
                if case.startswith("fleet") or case in ("same16", "walk200", "bulkwalk200")
                else (raw,)
            )
            bindings = []
            for resp in many:
                if arm == "T":
                    need(int(resp.error_status) == 0 and resp.error_index == 0, "response error")
                    bindings.extend(resp.varbinds)
                else:
                    err, st, idx, rows = resp
                    need(err is None and int(st) == int(idx) == 0, "response error or timeout")
                    bindings.extend(rows)
        want = expected_rows(case)
        need(len(bindings) == len(want), "row count")
        for b, (ep, n) in zip(bindings, want, strict=True):
            if arm == "T":
                oid, v = b.oid, b.value
                need(type(v) is IntegerValue, "integer type")
                val = v.value
            else:
                oid, v = b
                need(v.tagSet == Integer32.tagSet, "INTEGER tag")
                val = int(v)
            need(tuple(oid) == ROOT + (n,) and val == value(ep, n), "row order/OID/value/endpoint")

    verify("first", first)
    barrier("first")
    if arm == "T":
        from trishul_snmp import SnmpClientPool

        shared = SnmpClientPool(timeout=2, retries=0)
        await shared.open()
    else:
        targets = [target0] + [
            await m.UdpTransportTarget.create((HOST, p), timeout=2, retries=0) for p in ports[1:]
        ]
    args = [inp(ROOT + (i,)) for i in range(1, 65)]
    root = inp(ROOT)

    async def get_fleet(i):
        if arm == "T":
            return await shared.get(HOST, args[i], port=ports[i], community=COMMUNITY)
        return await m.get_cmd(eng, auth, targets[i], *ctx, args[i], lookupMib=False)

    async def call(case):
        if case == "get1":
            return await get0(args[0])
        if case == "get10":
            return await get0(*args[:10])
        if case == "same16":
            return await asyncio.gather(*(get0(v) for v in args[:16]))
        if case.startswith("fleet"):
            return await asyncio.gather(*(get_fleet(i) for i in range(int(case[5:]))))
        if case == "bulk25":
            if arm == "T":
                return await single.get_bulk(root, non_repeaters=0, max_repetitions=25)
            return await m.bulk_cmd(eng, auth, target0, *ctx, 0, 25, root, lookupMib=False)
        if arm == "T":
            return await single.walk(root, bulk=case == "bulkwalk200", max_repetitions=25)
        fn, extra = (m.walk_cmd, ()) if case == "walk200" else (m.bulk_walk_cmd, (0, 25))
        # Drain public iterator to materialize the entire result before stopping the clock.
        return [
            reply
            async for reply in fn(
                eng, auth, target0, *ctx, *extra, root, lookupMib=False, lexicographicMode=False
            )
        ]

    for name in order(k):
        warm, n = (0, 1) if smoke else HOT[name]
        samples[name] = []
        for j in range(warm + n):
            t = clock()
            result = await call(name)
            dt = diff(t)
            verify(name, result)
            if j >= warm:
                samples[name].append(dt)
        barrier(name)
    endpoint_usage = usage()  # after all checked calls, BEFORE shutdown or provenance scans
    if arm == "T":
        need(shared.socket_count == 1, "pool did not use a single IPv4 socket")
        await shared.close()
        await single.close()
    elif arm == "D":
        eng.close()
    else:
        eng.close_dispatcher()
    emit(
        {
            "done": True,
            "samples": samples,
            "guard_end": proof(cpu),
            "negative_cap": neg,
            "packages": installed(arm),
            "usage": endpoint_usage,
            "phase_usage": stages,
            "cold_total": cold_total,
            "python": list(sys.version_info[:3]),
        }
    )


if __name__ == "__main__":
    asyncio.run(work(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), bool(int(sys.argv[4]))))
