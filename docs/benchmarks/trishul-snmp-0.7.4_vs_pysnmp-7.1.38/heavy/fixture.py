"""Fixed loopback responder: constant-memory 1M record source, full transcript verification."""

import asyncio
import sys

from design import (
    COMMUNITY,
    HOST,
    PER_TABLE,
    PREFIX,
    REP,
    ROWS,
    SENTROOT,
    TABLES,
    TOTAL,
    Transcript,
    emit,
    installed,
    line,
    need,
    negative_cap,
    proof,
    request_oracle,
    row,
    usage,
)


async def serve(cpu):
    guard = proof(cpu)
    negative = negative_cap()
    from trishul_snmp import IntegerValue, NullValue, V2cResponder
    from trishul_snmp.wire.message import decode_message

    class Lazy:
        # No collection of row objects. A value is formed from requested indices.
        def lookup_exact(self, oid):
            if oid[: len(PREFIX)] == PREFIX and len(oid) == len(PREFIX) + 3:
                t, s, i = oid[-3:]
                if 1 <= t <= TABLES and 1 <= s <= 5 and 1 <= i <= ROWS:
                    return IntegerValue((t - 1) * PER_TABLE + (s - 1) * ROWS + i)
            if (
                oid[: len(SENTROOT)] == SENTROOT
                and len(oid) == len(SENTROOT) + 1
                and 1 <= oid[-1] <= REP
            ):
                return IntegerValue(-oid[-1])
            return None

        def lookup_next(self, oid):
            # Direct successor in the benchmark's ordered integer instance space.
            # Generic unusual suffixes fall back to binary search over virtual rows.
            suffix = oid[len(PREFIX) :]
            if oid[: len(PREFIX)] == PREFIX:
                if len(suffix) == 1 and 1 <= suffix[0] <= TABLES:
                    start = (suffix[0] - 1) * PER_TABLE
                elif len(suffix) == 2 and 1 <= suffix[0] <= TABLES and 1 <= suffix[1] <= 5:
                    start = (suffix[0] - 1) * PER_TABLE + (suffix[1] - 1) * ROWS
                elif len(suffix) == 3 and self.lookup_exact(oid) is not None:
                    t, s, i = suffix
                    start = (t - 1) * PER_TABLE + (s - 1) * ROWS + i
                else:
                    start = None
            elif (
                oid[: len(SENTROOT)] == SENTROOT
                and len(oid) == len(SENTROOT) + 1
                and 1 <= oid[-1] <= REP
            ):
                start = TOTAL + oid[-1]
            else:
                start = None
            if start is None:
                lo, hi = 0, TOTAL + REP
                while lo < hi:
                    mid = (lo + hi) // 2
                    if self.instance(mid) <= oid:
                        lo = mid + 1
                    else:
                        hi = mid
                start = lo
            if start >= TOTAL + REP:
                return None
            oid = self.instance(start)
            return oid, self.lookup_exact(oid)

        @staticmethod
        def instance(index):
            # Independent source mapping; runtime comparison with design.row validates it.
            if index >= TOTAL:
                return SENTROOT + (index - TOTAL + 1,)
            t = index // 5000 + 1
            s = (index % 5000) // 1000 + 1
            i = index % 1000 + 1
            return PREFIX + (t, s, i)

    source = Lazy()
    # Structural vocabulary and both extrema/transition semantics.
    need(
        source.lookup_exact(PREFIX) is None
        and source.lookup_exact(source.instance(0)).value == 1
        and source.lookup_exact(source.instance(TOTAL - 1)).value == TOTAL
        and source.lookup_next(source.instance(TOTAL - 1))[0] == SENTROOT + (1,),
        "lazy fixture endpoints",
    )
    state = {}
    worker_sources = set()

    def reset():
        state.clear()
        state.update(rx=0, tx=0, errors=0, sources=set(), expected=None, transcript=Transcript())

    reset()

    class Observed(V2cResponder):
        def _build_response_bytes(self, msg):
            try:
                need(state["expected"] is not None, "unexpected datagram")
                kind, oids, ranks = next(state["expected"])
                p = msg.pdu
                need(
                    p.pdu_type.name == {"get": "GET", "next": "GET_NEXT", "bulk": "GET_BULK"}[kind]
                    and p.error_status == 0
                    and p.error_index == (REP if kind == "bulk" else 0)
                    and tuple(b.oid for b in p.varbinds) == oids
                    and all(type(b.value) is NullValue for b in p.varbinds),
                    "wrong request",
                )
                encoded = super()._build_response_bytes(msg)
                m = decode_message(encoded)
                r = m.pdu
                need(
                    m.version == msg.version
                    and m.community == msg.community
                    and r.pdu_type.name == "RESPONSE"
                    and r.request_id == p.request_id
                    and r.error_status == r.error_index == 0
                    and len(r.varbinds) == len(ranks),
                    "wrong reply header/count",
                )
                response = []
                for vb, rank in zip(r.varbinds, ranks, strict=True):
                    need(
                        type(vb.value) is IntegerValue and (vb.oid, vb.value.value) == row(rank),
                        "wrong wire row",
                    )
                    response.append((vb.oid, vb.value.value))
                state["transcript"].append(kind, oids, response)
                return encoded
            except Exception:
                state["errors"] += 1
                raise

    s = Observed(
        host=HOST,
        port=0,
        communities=[COMMUNITY],
        source=source,
        max_bulk_repetitions=REP,
        max_bulk_varbinds=REP,
        max_response_bytes=4096,
    )
    recv = s._server.receive
    send = s._server.sendto

    async def receive():
        d = await recv()
        state["rx"] += 1
        need(d.source_address[0] == HOST, "non-loopback sender")
        state["sources"].add(d.source_address[1])
        worker_sources.add(d.source_address[1])
        return d

    async def sendto(data, addr):
        await send(data, addr)
        state["tx"] += 1

    s._server.receive = receive
    s._server.sendto = sendto
    await s.open()
    task = asyncio.create_task(s.serve_forever())
    emit(
        {
            "port": s.local_address[1],
            "guard": guard,
            "negative_cap": negative,
            "packages": installed("T"),
            "usage": usage(),
            "accessible_rows": TOTAL,
            "table_count": TABLES,
            "sentinel_rows": REP,
        }
    )
    loop = asyncio.get_running_loop()
    done = loop.create_future()

    def control():
        try:
            cmd = line(sys.stdin)
            need(not task.done(), "fixture died")
            if cmd["op"] == "start":
                need(
                    state["rx"] == state["tx"] == state["errors"] == 0
                    and state["expected"] is None,
                    "late packet",
                )
                state["expected"] = request_oracle(cmd["profile"], cmd["block"], cmd["case"])
                emit({"ok": True})
            elif cmd["op"] == "worker":
                need(
                    state["expected"] is None
                    and state["rx"] == state["tx"] == state["errors"] == 0,
                    "late packet",
                )
                emit({"worker_sources": len(worker_sources), "usage": usage(), "guard": proof(cpu)})
                worker_sources.clear()
            else:
                complete = state["expected"] is not None and next(state["expected"], None) is None
                out = dict(
                    state["transcript"].result(),
                    rx=state["rx"],
                    tx=state["tx"],
                    errors=state["errors"],
                    complete=complete,
                    sources=len(state["sources"]),
                    usage=usage(),
                    guard=proof(cpu),
                )
                emit(out)
                reset()
                if cmd["op"] == "stop":
                    done.set_result(None)
                else:
                    need(cmd["op"] == "end", "unknown control op")
        except Exception as e:
            if not done.done():
                done.set_exception(e)

    loop.add_reader(sys.stdin, control)
    try:
        await done
    finally:
        loop.remove_reader(sys.stdin)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await s.close()


if __name__ == "__main__":
    asyncio.run(serve(int(sys.argv[1])))
