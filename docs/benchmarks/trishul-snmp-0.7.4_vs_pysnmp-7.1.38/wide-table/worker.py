"""Fixed loopback fixture and public streaming-client worker."""

import asyncio
import hashlib
import importlib
import sys
from pathlib import Path

from design import BASEOID, CASES, COLS, INFO, REP, SCHEMA_TAGS, expected, outside, root, update
from support import clocks, delta, header, mem, p


async def command():
    loop = asyncio.get_running_loop()
    future = loop.create_future()

    def cb():
        loop.remove_reader(sys.stdin)
        try:
            future.set_result(p.line(sys.stdin))
        except Exception as exc:
            future.set_exception(exc)

    loop.add_reader(sys.stdin, cb)
    return await future


def product_rows(types):
    # Independent fixture construction (not taken from the consumer's expected iterator).
    for table, height in INFO.items():
        for col in range(1, 33):
            kind = (col - 1) % 6
            for row in range(1, height + 1):
                if (6 * row + 7 * col) % 11 in {0, 1, 4} or (col in {11, 22} and row % 7 == 0):
                    continue
                if kind == 0:
                    val = row - col - 500
                elif kind == 1:
                    val = bytes([0, col, 255]) + row.to_bytes(2, "big") + b":if"
                elif kind == 2:
                    val = 2147483648 + row * 17 + col
                elif kind == 3:
                    val = col * 1000 + row
                elif kind == 4:
                    val = (*BASEOID, 42, col, row)
                else:
                    val = row * 1000 + col * 10
                yield (*BASEOID, table, 1, col, row), types[kind](val)
        yield (*BASEOID, table, 2, 0), types[0](-99)


async def fixture(cpu):  # noqa: C901 - one shared audited responder state machine
    h = header(cpu, "T")
    from trishul_snmp import (
        Counter32Value,
        Gauge32Value,
        IntegerValue,
        NullValue,
        ObjectIdentifierValue,
        OctetStringValue,
        TimeTicksValue,
        V2cResponder,
    )
    from trishul_snmp.wire.message import decode_message

    types = [
        IntegerValue,
        OctetStringValue,
        Counter32Value,
        Gauge32Value,
        ObjectIdentifierValue,
        TimeTicksValue,
    ]
    gates = {
        c["id"]: c["expected_result"]["wire"]["count"]
        for c in __import__("json").loads((Path(__file__).parent / "manifest.json").read_bytes())[
            "cases"
        ]
    }
    phase = None

    class Observed(V2cResponder):
        def _build_response_bytes(self, msg):
            nonlocal phase
            try:
                p.need(phase is not None, "unsolicited datagram")
                case = phase["case"]
                table, kind = (1, "get") if case == "warm" else CASES[case]
                r = msg.pdu
                p.need(
                    len(r.varbinds) == 1
                    and type(r.varbinds[0].value) is NullValue
                    and r.pdu_type.name
                    == {"get": "GET", "next": "GET_NEXT", "bulk": "GET_BULK"}[kind]
                    and r.error_status == 0
                    and r.error_index == (REP if kind == "bulk" else 0),
                    "wrong public PDU contract",
                )
                oid = r.varbinds[0].oid
                phase["count"] += 1
                phase["hash"].update((p.pack(list(oid)) + "\n").encode("ascii"))
                raw = super()._build_response_bytes(msg)
                if case != "warm" and phase["count"] == gates[case]:
                    reply = decode_message(raw).pdu
                    p.need(
                        reply.pdu_type.name == "RESPONSE"
                        and reply.request_id == r.request_id
                        and reply.error_status == reply.error_index == 0,
                        "invalid terminal response",
                    )
                    sentinel = next(
                        vb for vb in reply.varbinds if vb.oid[: len(root(table))] != root(table)
                    )
                    p.need(
                        sentinel.oid == outside(table)
                        and type(sentinel.value) is IntegerValue
                        and sentinel.value.value == -99,
                        "wrong terminal sentinel",
                    )
                    phase["terminal_sentinel"] = list(sentinel.oid)
                return raw
            except Exception:
                if phase is not None:
                    phase["errors"] += 1
                raise

    srv = Observed(
        host=p.HOST,
        port=0,
        communities=[p.COMMUNITY],
        objects=product_rows(types),
        max_response_bytes=8192,
        max_bulk_repetitions=REP,
        max_bulk_varbinds=REP,
    )
    await srv.open()
    # Observe every UDP callback before queue/decoder/community/PDU filtering.
    # Do not log ephemeral source ports. Only source-socket cardinalities leave the fixture.
    transport = srv._server._transport
    protocol = transport.get_protocol()
    receive = protocol.datagram_received
    transmit = transport.sendto
    worker_sources = set()
    idle = {"rx": 0, "tx": 0, "nonloopback": 0}

    def note(kind, addr):
        bins = idle if phase is None else phase
        bins[kind] += 1
        if addr is None or addr[0] != p.HOST:
            bins["nonloopback"] += 1
        elif kind == "rx":
            worker_sources.add(addr[1])
            if phase is not None:
                phase["sources"].add(addr[1])

    def observed_rx(data, addr):
        note("rx", addr)
        return receive(data, addr)

    def observed_tx(data, addr=None):
        answer = transmit(data, addr)
        note("tx", addr)
        return answer

    protocol.datagram_received = observed_rx
    transport.sendto = observed_tx

    def idle_guard():
        p.need(
            not any(idle.values()) and srv._server.dropped == 0, "late datagrams or receive drops"
        )
        return dict(idle, queue_drops=srv._server.dropped)

    task = asyncio.create_task(srv.serve_forever())
    p.emit(
        {
            "header": h,
            "port": srv.local_address[1],
            "kib": mem(),
            "usage": p.usage(),
            "guard": p.proof(cpu),
        }
    )
    try:
        while True:
            cmd = await command()
            p.need(not task.done(), "fixed fixture exited")
            if cmd in ("stop", "drain-worker"):
                p.need(phase is None, "phase left open")
                await asyncio.sleep(0.05)  # after the caller socket closes; outside timing
                expected_sources = 0 if cmd == "stop" else 1
                p.need(len(worker_sources) == expected_sources, "worker socket cardinality")
                p.emit(
                    {
                        "kib": mem(),
                        "usage": p.usage(),
                        "guard": p.proof(cpu),
                        "idle": idle_guard(),
                        "worker_sources": len(worker_sources),
                        "drain_ms": 50,
                    }
                )
                worker_sources.clear()
                if cmd == "stop":
                    break
                continue
            if cmd == "end":
                p.need(phase is not None, "no phase")
                completed = phase
                phase = None
                await asyncio.sleep(0.025)  # controlled post-phase quiet window, unmeasured
                count = completed["count"]
                p.need(
                    completed["rx"] == completed["tx"] == count
                    and len(completed["sources"]) == 1
                    and completed["nonloopback"] == 0,
                    "extra/missing datagram or source",
                )
                p.emit(
                    {
                        "wire": {
                            "count": count,
                            "request_cursor_sha256": completed["hash"].hexdigest(),
                            "terminal_sentinel": completed["terminal_sentinel"],
                        },
                        "datagrams": {
                            "rx": completed["rx"],
                            "tx": completed["tx"],
                            "sources": len(completed["sources"]),
                            "nonloopback": completed["nonloopback"],
                        },
                        "idle": idle_guard(),
                        "drain_ms": 25,
                        "errors": completed["errors"],
                        "kib": mem(),
                        "usage": p.usage(),
                        "guard": p.proof(cpu),
                    }
                )
                continue
            p.need(cmd in [*CASES, "warm"] and phase is None, "unexpected phase")
            quiet = idle_guard()
            phase = {
                "case": cmd,
                "count": 0,
                "errors": 0,
                "hash": hashlib.sha256(),
                "terminal_sentinel": None,
                "rx": 0,
                "tx": 0,
                "sources": set(),
                "nonloopback": 0,
            }
            p.emit({"guard": p.proof(cpu), "kib": mem(), "usage": p.usage(), "idle": quiet})
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await srv.close()


async def manager(cpu, arm, port):  # noqa: C901 - two public APIs; one validation path
    h = header(cpu, arm)
    if arm == "T":
        from trishul_snmp import (
            Counter32Value,
            Gauge32Value,
            IntegerValue,
            ObjectIdentifierValue,
            OctetStringValue,
            TimeTicksValue,
            V2cManager,
        )

        types = dict(
            zip(
                [
                    IntegerValue,
                    OctetStringValue,
                    Counter32Value,
                    Gauge32Value,
                    ObjectIdentifierValue,
                    TimeTicksValue,
                ],
                SCHEMA_TAGS,
                strict=True,
            )
        )
        mgr = V2cManager(host=p.HOST, port=port, community=p.COMMUNITY, timeout=2, retries=0)
        await mgr.open()

        def convert(binding):
            return tuple(binding.oid), types[type(binding.value)], binding.value.value
    else:
        m = importlib.import_module(f"pysnmp.hlapi.{'v1arch' if arm == 'D' else 'v3arch'}.asyncio")
        from pysnmp.proto.rfc1902 import (
            Counter32,
            Gauge32,
            Integer32,
            Null,
            ObjectIdentifier,
            OctetString,
            TimeTicks,
        )

        tags = {
            cls.tagSet: tag
            for cls, tag in zip(
                [Integer32, OctetString, Counter32, Gauge32, ObjectIdentifier, TimeTicks],
                SCHEMA_TAGS,
                strict=True,
            )
        }
        eng = m.SnmpDispatcher() if arm == "D" else m.SnmpEngine()
        auth = m.CommunityData(p.COMMUNITY, mpModel=1)
        ctx = () if arm == "D" else (m.ContextData(),)
        tgt = await m.UdpTransportTarget.create((p.HOST, port), timeout=2, retries=0)

        def arg(oid):
            return (oid, Null("")) if arm == "D" else m.ObjectType(m.ObjectIdentity(oid))

        def unwrap(resp):
            err, st, idx, bs = resp
            p.need(err is None and int(st) == int(idx) == 0, "public response error/timeout")
            return bs

        def convert(binding):
            oid, v = binding
            tag = tags[v.tagSet]
            val = v.asOctets() if tag == "OCTETS" else tuple(v) if tag == "OID" else int(v)
            return tuple(oid), tag, val

    p.emit({"header": h, "kib": mem(), "usage": p.usage(), "guard": p.proof(cpu)})
    try:
        while True:
            case = await command()
            if case == "stop":
                p.emit({"kib": mem(), "usage": p.usage(), "guard": p.proof(cpu)})
                break
            if case == "warm":
                oid0, tag0, v0 = next(expected(1))
                if arm == "T":
                    resp = await mgr.get(oid0)
                    p.need(int(resp.error_status) == resp.error_index == 0, "warm GET status")
                    bs = resp.varbinds
                else:
                    bs = unwrap(await m.get_cmd(eng, auth, tgt, *ctx, arg(oid0), lookupMib=False))
                p.need(len(bs) == 1 and convert(bs[0]) == (oid0, tag0, v0), "warm GET payload")
                p.emit({"warm": True, "kib": mem(), "usage": p.usage(), "guard": p.proof(cpu)})
                continue
            table, kind = CASES[case]
            it = iter(expected(table))
            sha = hashlib.sha256()
            counts = [0] * COLS
            types_seen = {tag: 0 for tag in SCHEMA_TAGS}
            first = last = None

            def accept(b, it=it, sha=sha, counts=counts, types_seen=types_seen):
                nonlocal first, last
                oid, tag, v = convert(b)
                p.need((oid, tag, v) == next(it, None), "hole, type, ordering or payload mismatch")
                update(sha, oid, tag, v)
                counts[oid[-2] - 1] += 1
                types_seen[tag] += 1
                if first is None:
                    first = list(oid)
                last = list(oid)

            baseline = mem()
            base_usage = p.usage()
            start = clocks()
            if arm == "T":
                async for b in mgr.iter_walk(root(table), bulk=kind == "bulk", max_repetitions=REP):
                    accept(b)
            else:
                fn, extra = (m.walk_cmd, ()) if kind == "next" else (m.bulk_walk_cmd, (0, REP))
                async for response in fn(
                    eng,
                    auth,
                    tgt,
                    *ctx,
                    *extra,
                    arg(root(table)),
                    lookupMib=False,
                    lexicographicMode=False,
                ):
                    for b in unwrap(response):
                        accept(b)
            elapsed = delta(start)
            p.need(next(it, None) is None, "iterator terminated early")
            p.emit(
                {
                    "case": case,
                    "span_ns": elapsed,
                    "result": {
                        "count": sum(counts),
                        "sha256": sha.hexdigest(),
                        "column_counts": counts,
                        "type_counts": types_seen,
                        "first_oid": first,
                        "last_oid": last,
                    },
                    "start_kib": baseline,
                    "start_usage": base_usage,
                    "end_usage": p.usage(),
                    "end_kib": mem(),
                    "guard": p.proof(cpu),
                }
            )
    finally:
        if arm == "T":
            await mgr.close()
        elif arm == "D":
            eng.close()
        else:
            eng.close_dispatcher()


if __name__ == "__main__":
    cpu = int(sys.argv[1])
    if sys.argv[2] == "fixture":
        asyncio.run(fixture(cpu))
    else:
        asyncio.run(manager(cpu, sys.argv[2], int(sys.argv[3])))
