"""One loopback-only, fixed installed-wheel responder process for every arm."""

import asyncio
import sys
from collections import Counter

from protocol import (
    COMMUNITY,
    HOST,
    ROOT,
    emit,
    installed,
    line,
    need,
    negative_cap,
    proof,
    usage,
    value,
    wire_summary,
)


async def serve(cpu):
    guard = proof(cpu)
    neg = negative_cap()
    from trishul_snmp import IntegerValue, NullValue, V2cResponder
    from trishul_snmp.wire.message import decode_message

    state = {"rx": 0, "tx": 0, "errors": 0, "audit": False}
    hist = Counter()
    sources = set()

    def reset():
        hist.clear()
        sources.clear()
        state.update(rx=0, tx=0, errors=0)

    class Observed(V2cResponder):
        def _build_response_bytes(self, msg):
            p = msg.pdu
            suffix = []
            for b in p.varbinds:
                need(b.oid == ROOT or (b.oid[:-1] == ROOT and 1 <= b.oid[-1] <= 200), "request OID")
                need(type(b.value) is NullValue, "request type")
                suffix.append(-1 if b.oid == ROOT else b.oid[-1])
            key = (self.endpoint, p.pdu_type.name, p.error_status, p.error_index, tuple(suffix))
            hist[key] += 1
            raw = super()._build_response_bytes(msg)
            if state["audit"]:
                r = decode_message(raw).pdu
                need(
                    r.pdu_type.name == "RESPONSE"
                    and r.request_id == p.request_id
                    and r.error_status == 0
                    and r.error_index == 0,
                    "reply header",
                )
                # Check wire values, including the out-of-prefix sentinel and end markers.
                for b in r.varbinds:
                    if isinstance(b.value, IntegerValue):
                        need(
                            (
                                b.oid[:-1] == ROOT
                                and b.value.value == value(self.endpoint, b.oid[-1])
                            )
                            or (b.oid == ROOT[:-1] + (2, 0) and b.value.value == -1),
                            "reply wire payload",
                        )
                    else:
                        need(b.value.type_name == "end-of-mib-view", "wire type")
            return raw

    servers = []
    tasks = []
    for ep in range(64):
        rows = [(ROOT + (n,), IntegerValue(value(ep, n))) for n in range(1, 201)]
        rows.append((ROOT[:-1] + (2, 0), IntegerValue(-1)))
        s = Observed(host=HOST, port=0, communities=[COMMUNITY], objects=rows)
        s.endpoint = ep
        # Count all datagrams received (even a discarded message) and successful sends.
        recv = s._server.receive
        send = s._server.sendto

        async def receive(recv=recv):
            d = await recv()
            state["rx"] += 1
            need(d.source_address[0] == HOST, "non-loopback source")
            sources.add(d.source_address[1])
            return d

        async def sendto(data, addr, send=send):
            await send(data, addr)
            state["tx"] += 1

        s._server.receive = receive
        s._server.sendto = sendto
        await s.open()
        tasks.append(asyncio.create_task(s.serve_forever()))
        servers.append(s)
    emit(
        {
            "ports": [s.local_address[1] for s in servers],
            "guard": guard,
            "negative_cap": neg,
            "packages": installed("T"),
        }
    )
    loop = asyncio.get_running_loop()
    done = loop.create_future()

    def control():
        try:
            cmd = line(sys.stdin)
            snap = wire_summary(hist, state["rx"], state["tx"], len(sources))
            need(not any(t.done() for t in tasks), "fixture died")
            emit({"wire": snap, "usage": usage(), "guard": proof(cpu)})
            reset()
            if cmd == "stop":
                done.set_result(None)
            else:
                need(cmd in ("audit", "normal", "snapshot"), "unknown fixture command")
                if cmd != "snapshot":
                    state["audit"] = cmd == "audit"
        except BaseException as e:
            if not done.done():
                done.set_exception(e)

    loop.add_reader(sys.stdin, control)
    try:
        await done
    finally:
        loop.remove_reader(sys.stdin)
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for s in servers:
            await s.close()


if __name__ == "__main__":
    asyncio.run(serve(int(sys.argv[1])))
