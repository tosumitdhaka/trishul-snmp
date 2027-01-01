"""Public sender or real notification listener worker, restricted before exec."""

import asyncio
import importlib
import socket
import sys
import time

from spec import (
    NOTIF,
    UPTIME,
    base,
    clocks,
    elapsed,
    expected_hash,
    read,
    seq_of,
    stdin,
    verify_rows,
)
from typed import p_args, p_rows, t_args, t_rows


async def sender(arm, cpu, reader, port):
    if arm == "T":
        from trishul_snmp import V2cNotifier

        inst = V2cNotifier(
            host=base.HOST, port=port, community=base.COMMUNITY, retries=0, timeout=2
        )
        await inst.open()
    else:
        m = importlib.import_module(f"pysnmp.hlapi.{'v1arch' if arm == 'D' else 'v3arch'}.asyncio")
        eng = m.SnmpDispatcher() if arm == "D" else m.SnmpEngine()
        auth = m.CommunityData(base.COMMUNITY, mpModel=1)
        ctx = () if arm == "D" else (m.ContextData(),)
        target = await m.UdpTransportTarget.create((base.HOST, port), timeout=2, retries=0)
    base.emit({"setup": True, "usage": base.usage(), "guard": base.proof(cpu)})
    try:
        while True:
            cmd = await read(reader)
            if cmd["op"] == "stop":
                break
            case, seqs = cmd["case"], cmd["seqs"]
            inform = case.startswith("inform")
            args = [t_args(s, case) if arm == "T" else p_args(m, s, case) for s in seqs]
            calls = []
            rids = []
            proof_rows = []
            begin = clocks()
            for seq, arg in zip(seqs, args, strict=True):
                t = clocks()
                if arm == "T":
                    fn = inst.send_inform if inform else inst.send_trap
                    r = await fn(NOTIF, varbinds=arg, uptime=UPTIME)
                else:
                    # D requires numeric ObjectType / lookupMib=True on this released API.
                    r = await m.send_notification(
                        eng,
                        auth,
                        target,
                        *ctx,
                        "inform" if inform else "trap",
                        *arg,
                        lookupMib=True,
                    )
                dt = elapsed(t)
                if arm == "T":
                    if inform:
                        base.need(int(r.error_status) == r.error_index == 0, "inform error")
                        rows = t_rows(r.varbinds)
                        verify_rows(rows, case, seq)
                        proof_rows.append(rows)
                        rids.append(r.request_id)
                    else:
                        rids.append(r)
                else:
                    err, st, idx, rows = r
                    base.need(err is None and int(st) == int(idx) == 0, "notification error")
                    if inform:
                        rows = p_rows(rows)
                        verify_rows(rows, case, seq)
                        proof_rows.append(rows)
                    else:
                        base.need(not rows, "trap unexpectedly returned bindings")
                calls.append([seq, t[0], *dt])
            batch = elapsed(begin)
            base.emit(
                {
                    "sent": calls,
                    "batch": batch,
                    "request_ids": rids,
                    "ack_count": len(proof_rows),
                    "ack_hash": base.digest(proof_rows),
                    "usage": base.usage(),
                }
            )
        measured = base.usage()
    finally:
        if arm == "T":
            await inst.close()
        elif arm == "D":
            eng.close()
        else:
            eng.close_dispatcher()
    return measured


async def listener(arm, cpu, reader, peer_port):
    received = []
    errors = []
    state = {"case": None, "seqs": []}
    event = asyncio.Event()

    def accept(rows, ts, source=None):
        try:
            case = state["case"]
            base.need(case is not None, "late listener event")
            seq = seq_of(rows)
            verify_rows(rows, case, seq)
            if source is not None:
                base.need(tuple(source[:2]) == (base.HOST, peer_port), "wrong source")
            received.append([seq, ts])
            base.need(seq == state["seqs"][len(received) - 1], "listener missing/duplicate/reorder")
            if len(received) >= len(state["seqs"]):
                event.set()
        except Exception as e:
            errors.append(type(e).__name__)
            event.set()

    task = None
    if arm == "T":
        from trishul_snmp import SnmpNotificationListener

        inst = SnmpNotificationListener(host=base.HOST, port=0, communities=[base.COMMUNITY])
        await inst.open()
        port = inst.local_address[1]

        async def consume():
            while True:
                ev = await inst.receive()
                ts = time.perf_counter_ns()
                try:
                    base.need(
                        ev.community == base.COMMUNITY
                        and ev.notification_oid == NOTIF
                        and ev.uptime == UPTIME
                        and ev.is_inform == state["case"].startswith("inform"),
                        "event header",
                    )
                    accept(t_rows(ev.varbinds), ts, ev.source_address)
                except Exception as e:
                    errors.append(type(e).__name__)
                    event.set()

        task = asyncio.create_task(consume())
    else:
        from pysnmp.carrier.asyncio.dgram import udp
        from pysnmp.entity import config, engine
        from pysnmp.entity.rfc3413 import ntfrcv

        eng = engine.SnmpEngine()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind((base.HOST, 0))
        sock.setblocking(False)
        port = sock.getsockname()[1]
        trans = udp.UdpAsyncioTransport().open_server_mode(sock=sock)
        config.add_transport(eng, udp.DOMAIN_NAME, trans)
        config.add_v1_system(eng, "bench", base.COMMUNITY)

        def callback(e, stateRef, ctxEngine, ctxName, varBinds, cbCtx):
            ts = time.perf_counter_ns()
            try:
                accept(p_rows(varBinds), ts)
            except Exception as exc:
                errors.append(type(exc).__name__)
                event.set()

        rcvr = ntfrcv.NotificationReceiver(eng, callback)
        # Allow asyncio transport binding to settle; all setup outside timing.
        await asyncio.sleep(0.05)
    base.emit({"setup": True, "port": port, "usage": base.usage(), "guard": base.proof(cpu)})
    try:
        while True:
            cmd = await read(reader)
            if cmd["op"] == "stop":
                break
            base.need(not errors and state["case"] is None, "late listener data")
            case, seqs = cmd["case"], cmd["seqs"]
            received.clear()
            event.clear()
            state.update(case=case, seqs=seqs)
            base.emit({"ready": True})
            try:
                await asyncio.wait_for(event.wait(), 3)
            except TimeoutError:
                errors.append("receipt_timeout")
            await asyncio.sleep(0.008)
            drops = [inst.dropped, inst.udp_queue_drops] if arm == "T" else None
            base.emit(
                {
                    "received": received[:],
                    "errors": errors[:],
                    "typed_hash": expected_hash(case, [x[0] for x in received]),
                    "drops": drops,
                    "usage": base.usage(),
                }
            )
            state.update(case=None, seqs=[])
        base.need(not errors, "late listener data")
        measured = base.usage()
    finally:
        if arm == "T":
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await inst.close()
        else:
            rcvr.close(eng)
            eng.close_dispatcher()
    return measured


async def main(mode, arm, cpu):
    initial = base.proof(cpu)
    negative = base.negative_cap()
    start = base.usage()
    reader = await stdin()
    base.emit({"ready": True, "guard": initial, "negative_cap": negative, "usage": start})
    port = await read(reader)
    measured = await (
        sender(arm, cpu, reader, port) if mode == "sender" else listener(arm, cpu, reader, port)
    )
    base.emit(
        {
            "done": True,
            "usage": measured,
            "guard": base.proof(cpu),
            "packages": base.installed("T" if arm == "T" else "D"),
            "python": list(sys.version_info[:3]),
        }
    )


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], int(sys.argv[3])))
