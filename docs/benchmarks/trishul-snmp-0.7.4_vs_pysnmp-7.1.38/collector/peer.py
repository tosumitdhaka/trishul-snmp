"""Fixed peer: receives ordinary GETs and independently emits a bounded trap schedule."""

import asyncio
import hashlib
import sys

from common import (
    BURST,
    IDENT,
    OFFSET,
    PER,
    ROOT,
    SCH,
    SEC,
    SEQ,
    TRAP,
    UP,
    UPTIME,
    b,
    get,
    now,
    origins,
    packages,
    reader,
    strict_guard,
    wait,
)


async def main(c):
    guard = strict_guard(c)
    import trishul_snmp as s
    from trishul_snmp.wire.message import SnmpMessage, decode_message, encode_message
    from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind

    pkgs = packages("T")
    state = {"active": False, "errors": []}
    raw = {}
    for seq in range(1, SCH["full"]["seconds"] * BURST + 1):
        vbs = (
            RawVarBind(UP, s.TimeTicksValue(UPTIME)),
            RawVarBind(TRAP, s.ObjectIdentifierValue(IDENT)),
            RawVarBind(SEQ, s.IntegerValue(seq)),
        )
        msg = SnmpMessage(1, b.COMMUNITY, Pdu(PduType.SNMPV2_TRAP, seq, 0, 0, vbs))
        data = encode_message(msg)
        b.need(decode_message(data) == msg, "fixture trap self-check")
        raw[seq] = data

    class Peer(asyncio.DatagramProtocol):
        def connection_made(self, transport):
            self.transport = transport

        def error_received(self, exc):
            state["errors"].append(type(exc).__name__)

        def datagram_received(self, data, source):
            stamp = now()
            try:
                b.need(state["active"] and source[0] == b.HOST, "unexpected address/phase")
                m = decode_message(data)
                p = m.pdu
                (vb,) = p.varbinds
                q = vb.oid[-1]
                b.need(
                    m.version == 1
                    and m.community == b.COMMUNITY
                    and p.pdu_type == PduType.GET
                    and p.error_status == p.error_index == 0
                    and type(vb.value) is s.NullValue
                    and vb.oid == (*ROOT, q)
                    and 1 <= q <= state["count"],
                    "poll GET shape",
                )
                rsp = SnmpMessage(
                    1,
                    b.COMMUNITY,
                    Pdu(
                        PduType.RESPONSE,
                        p.request_id,
                        0,
                        0,
                        (RawVarBind(vb.oid, s.IntegerValue(OFFSET + q)),),
                    ),
                )
                wire = encode_message(rsp)
                self.transport.sendto(wire, source)
                state["polls"].append(
                    [q, stamp - state["epoch"], now() - state["epoch"], len(data), len(wire)]
                )
                state["sources"].add(source[1])
            except Exception as e:
                state["errors"].append(type(e).__name__ + ": " + str(e)[:90])

    hashes = {q: hashlib.sha256(data).hexdigest() for q, data in raw.items()}
    loop = asyncio.get_running_loop()
    peer = Peer()
    t, _ = await loop.create_datagram_endpoint(lambda: peer, local_addr=(b.HOST, 0))
    port = t.get_extra_info("sockname")[1]
    b.emit(
        {
            "ready": True,
            "port": port,
            "guard": guard,
            "packages": pkgs,
            "origins": origins("T"),
            "usage": b.usage(),
        }
    )
    r = await reader()
    try:
        while True:
            cmd = await get(r)
            if cmd["op"] == "stop":
                b.emit({"end": strict_guard(c), "errors": state["errors"], "usage": b.usage()})
                break
            b.need(cmd["op"] == "prepare" and not state["errors"], "unexpected peer phase")
            sec = cmd["seconds"]
            mode = cmd["mode"]
            dest = cmd["listener"]
            b.need(
                1 <= sec <= SCH["full"]["seconds"]
                and mode in ("mixed", "isolated")
                and 1024 <= dest <= 65535,
                "bounded peer parameters",
            )
            state.update(polls=[], sent=[], sources=set(), count=sec * (SEC // PER))
            b.emit({"armed": True})
            go = await get(r)
            epoch = go["epoch"]
            b.need(go["op"] == "go" and now() < epoch, "late peer GO")
            state.update(active=True, epoch=epoch)
            if mode == "mixed":
                for burst in range(sec):
                    await wait(epoch + burst * SEC + SCH["burst_offset_slots"] * PER)
                    for j in range(BURST):
                        q = burst * BURST + j + 1
                        stamp = now()
                        t.sendto(raw[q], (b.HOST, dest))
                        state["sent"].append([q, stamp - epoch, now() - epoch, len(raw[q])])
            await wait(epoch + sec * SEC + 60_000_000)
            state["active"] = False
            b.emit(
                {
                    "polls": state["polls"],
                    "sent": state["sent"],
                    "errors": state["errors"],
                    "sources": len(state["sources"]),
                    "shared_port": state["sources"] == {dest},
                    "trap_wire_hash": b.digest([hashes[z[0]] for z in state["sent"]]),
                    "guard": b.proof(c),
                    "usage": b.usage(),
                }
            )
    finally:
        t.close()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1])))
