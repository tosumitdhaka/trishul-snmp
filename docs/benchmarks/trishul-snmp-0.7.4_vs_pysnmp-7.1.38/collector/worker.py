"""One long-lived public manager and one listener (same process and event loop)."""

import asyncio
import socket
import sys

from common import (
    IDENT,
    PER,
    ROOT,
    SCH,
    SEC,
    UPTIME,
    b,
    cpu,
    get,
    now,
    origins,
    packages,
    poll_row,
    reader,
    rss,
    strict_guard,
    trap_rows,
    wait,
)


async def main(arm, core):  # noqa: C901 - both arms share the same clocked loop
    guard = strict_guard(core)
    ident = packages(arm)
    state = {"active": False, "errors": []}
    r = await reader()
    b.emit({"ready": True, "guard": guard, "packages": ident, "usage": b.usage()})
    port = (await get(r))["peer"]
    b.need(1024 <= port <= 65535, "bad peer port")
    task = None

    def record(rows, stamp):
        b.need(state["active"], "late/unexpected notification")
        q = rows[-1][-1]
        b.need(type(q) is int and rows == trap_rows(q), "notification type/order/value")
        state["got"].append([q, stamp - state["epoch"]])
        state["proof"].append(rows)

    if arm == "T":
        from trishul_snmp import SnmpNotificationListener, V2cManager

        mgr = V2cManager(host=b.HOST, port=port, community=b.COMMUNITY, timeout=2, retries=0)
        listener = SnmpNotificationListener(host=b.HOST, port=0, communities=[b.COMMUNITY])
        await listener.open()
        await mgr.open()
        sockport = listener.local_address[1]

        def make_args(n):
            return [(*ROOT, j) for j in range(1, n + 1)]

        def rows(bindings):
            return tuple((v.oid, v.value.type_name, v.value.value) for v in bindings)

        async def consume():
            while True:
                ev = await listener.receive()
                stamp = now()
                try:
                    b.need(
                        ev.source_address[:2] == (b.HOST, port)
                        and ev.community == b.COMMUNITY
                        and ev.uptime == UPTIME
                        and ev.notification_oid == IDENT
                        and not ev.is_inform,
                        "bad trap header/source",
                    )
                    record(rows(ev.varbinds), stamp)
                except Exception as e:
                    state["errors"].append(type(e).__name__ + ": " + str(e)[:90])

        task = asyncio.create_task(consume())

        async def poll(j):
            return await mgr.get(args[j])

        def checked(resp):
            b.need(int(resp.error_status) == resp.error_index == 0, "manager error")
            return rows(resp.varbinds)

    else:
        from pysnmp.carrier.asyncio.dgram import udp
        from pysnmp.entity import config
        from pysnmp.entity.rfc3413.ntfrcv import NotificationReceiver
        from pysnmp.hlapi.v3arch import asyncio as m
        from pysnmp.proto.api import v2c

        engine = m.SnmpEngine()
        auth = m.CommunityData("collector", b.COMMUNITY, mpModel=1)  # noqa: S508 - loopback v2c
        context = m.ContextData()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind((b.HOST, 0))
        sock.setblocking(False)
        sockport = sock.getsockname()[1]
        transport = udp.UdpAsyncioTransport().open_server_mode(sock=sock)
        config.add_transport(engine, udp.DOMAIN_NAME, transport)
        # The first (warm-up) get_cmd installs this engine's community configuration.
        target = await m.UdpTransportTarget.create((b.HOST, port), timeout=2, retries=0)

        def make_args(n):
            return [m.ObjectType(m.ObjectIdentity((*ROOT, j))) for j in range(1, n + 1)]

        tags = {
            v2c.Integer32.tagSet: "integer",
            v2c.TimeTicks.tagSet: "timeticks",
            v2c.ObjectIdentifier.tagSet: "object-identifier",
        }

        def rows(bindings):
            data = []
            for oid, v in bindings:
                k = tags[v.tagSet]
                data.append((tuple(oid), k, tuple(v) if k == "object-identifier" else int(v)))
            return tuple(data)

        def accept(_engine, _state_ref, _context_engine, _context_name, bindings, _cb_ctx):
            stamp = now()
            try:
                record(rows(bindings), stamp)
            except Exception as e:
                state["errors"].append(type(e).__name__ + ": " + str(e)[:90])

        receiver = NotificationReceiver(engine, accept)

        async def poll(j):
            return await m.get_cmd(engine, auth, target, context, args[j], lookupMib=False)

        def checked(resp):
            err, st, idx, bindings = resp
            b.need(err is None and int(st) == int(idx) == 0, "get_cmd error")
            return rows(bindings)

    await asyncio.sleep(0.03)
    b.emit(
        {
            "setup": True,
            "port": sockport,
            "guard": b.proof(core),
            "usage": b.usage(),
            "origins": origins(arm),
        }
    )
    try:
        while True:
            cmd = await get(r)
            if cmd["op"] == "stop":
                b.emit({"end": strict_guard(core), "errors": state["errors"], "usage": b.usage()})
                break
            sec = cmd["seconds"]
            b.need(
                cmd["op"] == "prepare"
                and 1 <= sec <= SCH["full"]["seconds"]
                and not state["errors"],
                "bad phase",
            )
            n = sec * (SEC // PER)
            args = make_args(n)  # Fresh per-phase inputs; no warmed ObjectIdentity carryover.
            # Per-phase buffers retain observation records; report RSS as instrumented
            # footprint, NOT application-only heap or evidence of a leak.
            state.update(got=[], proof=[])
            pollproof, polls, mem = [], [], []
            b.emit({"armed": True})
            go = await get(r)
            epoch = go["epoch"]
            b.need(go["op"] == "go" and now() < epoch, "late worker GO")
            state.update(active=True, epoch=epoch)

            async def sample(sec=sec, epoch=epoch, mem=mem):
                for i in range(sec + 1):
                    await wait(epoch + i * SEC)
                    mem.append([now() - epoch, rss()])

            mon = asyncio.create_task(sample())
            await wait(epoch)
            start = now()
            c0 = cpu()
            for j in range(n):
                due = epoch + j * PER
                await wait(due)
                t0, p0 = now(), cpu()
                reply = await poll(j)
                p1, t1 = cpu(), now()
                vals = checked(reply)
                b.need(vals == (poll_row(j + 1),), "poll INTEGER/OID/value/order")
                polls.append([j + 1, t0 - epoch, t1 - epoch, p1 - p0])
                pollproof.append(vals[0])
            await mon
            finish, c1 = now(), cpu()
            await wait(epoch + sec * SEC + 50_000_000)
            state["active"] = False
            endpoint_usage = b.usage()
            b.emit(
                {
                    "polls": polls,
                    "received": state["got"],
                    "poll_digest": b.digest(pollproof),
                    "trap_digest": b.digest(state["proof"]),
                    "errors": state["errors"],
                    "rss": mem,
                    "window": [start - epoch, finish - epoch, c1 - c0],
                    "peak_rss_kib": endpoint_usage[1],
                    "usage": endpoint_usage,
                    "guard": b.proof(core),
                    "public_drops": [listener.dropped, listener.udp_queue_drops]
                    if arm == "T"
                    else None,
                }
            )
    finally:
        if arm == "T":
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await mgr.close()
            await listener.close()
        else:
            receiver.close(engine)
            engine.close_dispatcher()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], int(sys.argv[2])))
