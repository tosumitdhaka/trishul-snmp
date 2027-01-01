"""One freshly constrained client: sustained GET and streaming walk operations."""

import asyncio
import importlib
import sys
import time

from design import (
    CASES,
    COMMUNITY,
    HOST,
    REP,
    Hist,
    Returned,
    emit,
    installed,
    line,
    need,
    negative_cap,
    operations,
    proof,
    usage,
)


def clock():
    return (time.perf_counter_ns(), time.process_time_ns())


def delta(t):
    end = clock()
    return [end[i] - t[i] for i in (0, 1)]


def mem():
    out = {}
    with open("/proc/self/status") as f:
        for entry in f:
            k, _, v = entry.partition(":")
            if k in ("VmRSS", "VmSize"):
                out[k] = int(v.split()[0])
    return {"usage": usage(), **out}


async def work(arm, cpu, profile, block):
    guard = proof(cpu)
    neg = negative_cap()
    base = mem()
    emit({"ready": True, "guard": guard, "negative_cap": neg, "base_memory": base})
    port = line(sys.stdin)
    need(type(port) is int and 1024 <= port <= 65535, "invalid loopback port")
    if arm == "T":
        from trishul_snmp import IntegerValue, V2cManager

        single = V2cManager(host=HOST, port=port, community=COMMUNITY, timeout=2, retries=0)
        await single.open()
    else:
        m = importlib.import_module(f"pysnmp.hlapi.{'v1arch' if arm == 'D' else 'v3arch'}.asyncio")
        from pysnmp.proto.rfc1902 import Integer32, Null

        eng = m.SnmpDispatcher() if arm == "D" else m.SnmpEngine()
        auth = m.CommunityData(COMMUNITY, mpModel=1)
        ctx = () if arm == "D" else (m.ContextData(),)
        target = await m.UdpTransportTarget.create((HOST, port), timeout=2, retries=0)

    def inp(oid):
        if arm == "T":
            return oid
        if arm == "D":
            return (oid, Null(""))
        return m.ObjectType(m.ObjectIdentity(oid))

    def bindings(resp):
        if arm == "T":
            need(int(resp.error_status) == resp.error_index == 0, "SNMP error")
            return resp.varbinds
        err, st, idx, rows = resp
        need(err is None and int(st) == int(idx) == 0, "SNMP error or timeout")
        return rows

    def check(ret, it, b):
        n = next(it)
        if arm == "T":
            need(type(b.value) is IntegerValue, "not INTEGER")
            ret.add(n, b.oid, b.value.value)
        else:
            oid, val = b
            need(val.tagSet == Integer32.tagSet, "not INTEGER tag")
            ret.add(n, tuple(oid), int(val))

    async def query(kind, args):
        if arm == "T":
            if kind == "get":
                return await single.get(*args)
            return await single.get_bulk(*args, max_repetitions=REP)
        if kind == "get":
            return await m.get_cmd(eng, auth, target, *ctx, *args, lookupMib=False)
        return await m.bulk_cmd(eng, auth, target, *ctx, 0, REP, *args, lookupMib=False)

    try:
        emit({"setup_memory": mem(), "guard": proof(cpu)})
        for case in CASES:
            need(line(sys.stdin) == "start", "controller start")
            ret = Returned()
            wh, ch = Hist(), Hist()
            done = 0
            start_memory = mem()
            sweep = clock()
            try:
                for kind, oids, ranks in operations(profile, block, case):
                    args = tuple(inp(oid) for oid in oids)
                    it = iter(ranks)
                    t = clock()
                    if kind == "get" or case == "warm":
                        resp = await query(kind, args)
                        elapsed = delta(t)
                        for b in bindings(resp):
                            check(ret, it, b)
                    else:
                        # Equal fully consumed *subtree* boundaries. Validation occurs
                        # in the iterator, not buffered until after timing.
                        if arm == "T":
                            async for b in single.iter_walk(
                                oids[0], bulk=kind == "bulk", max_repetitions=REP
                            ):
                                check(ret, it, b)
                        else:
                            fn, extra = (
                                (m.walk_cmd, ()) if kind == "next" else (m.bulk_walk_cmd, (0, REP))
                            )
                            async for resp in fn(
                                eng,
                                auth,
                                target,
                                *ctx,
                                *extra,
                                args[0],
                                lookupMib=False,
                                lexicographicMode=False,
                            ):
                                for b in bindings(resp):
                                    check(ret, it, b)
                        elapsed = delta(t)
                    need(next(it, None) is None, "partial operation")
                    wh.add(elapsed[0])
                    ch.add(elapsed[1])
                    done += 1
                sweep_ns = delta(sweep)
                emit(
                    {
                        "case": case,
                        "complete": True,
                        "operations": done,
                        "returned": ret.result(),
                        "wall_hist": wh.result(),
                        "cpu_hist": ch.result(),
                        "sweep_ns": sweep_ns,
                        "before": start_memory,
                        "after": mem(),
                        "guard": proof(cpu),
                    }
                )
            except Exception as e:
                emit(
                    {
                        "case": case,
                        "complete": False,
                        "operations": done,
                        "returned": ret.result(),
                        "error_type": type(e).__name__,
                        "sweep_ns": delta(sweep),
                        "before": start_memory,
                        "after": mem(),
                        "guard": proof(cpu),
                    }
                )
                return
            need(line(sys.stdin) == "ok", "controller failed phase")
        emit(
            {
                "done": True,
                "final_memory": mem(),
                "guard": proof(cpu),
                "packages": installed(arm),
                "python": list(sys.version_info[:3]),
            }
        )
    finally:
        if arm == "T":
            await single.close()
        elif arm == "D":
            eng.close()
        else:
            eng.close_dispatcher()


if __name__ == "__main__":
    asyncio.run(work(sys.argv[1], int(sys.argv[2]), sys.argv[3], int(sys.argv[4])))
