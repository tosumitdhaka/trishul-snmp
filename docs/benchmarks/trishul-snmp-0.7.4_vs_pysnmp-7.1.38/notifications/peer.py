"""One common constrained UDP loopback peer, reused across candidates within placement."""

import asyncio
import sys
import time

from spec import base, expected_hash, read, stdin
from typed import ack, decode, packet


class Peer(asyncio.DatagramProtocol):
    def __init__(self):
        self.case = None
        self.expect = []
        self.receipts = []
        self.acks = []
        self.ack_sizes = []
        self.errors = []
        self.sources = set()
        self.sender_port = None
        self.done = asyncio.Event()
        self.mode = None
        self.transport = None
        self.worker_ports = set()
        self.last = 0

    def connection_made(self, t):
        self.transport = t

    def error_received(self, e):
        self.errors.append(type(e).__name__)
        self.done.set()

    def datagram_received(self, data, addr):
        ts = time.perf_counter_ns()
        try:
            base.need(self.case is not None and addr[0] == base.HOST, "late or non-loopback")
            self.sources.add(addr[1])
            self.worker_ports.add(addr[1])
            if self.mode == "receive":
                m, seq, _ = decode(data, self.case, None)
                self.receipts.append([seq, ts, m.pdu.request_id, len(data)])
                base.need(
                    self.receipts[-1][0] == self.expect[len(self.receipts) - 1],
                    "missing/duplicate/out-of-order",
                )
                if self.case.startswith("inform"):
                    b = ack(m)
                    decode(b, self.case, seq, ack=True, request_id=m.pdu.request_id)
                    self.transport.sendto(b, addr)
                    self.acks.append(seq)
                    self.ack_sizes.append(len(b))
                if len(self.receipts) >= len(self.expect):
                    self.done.set()
            else:
                base.need(
                    self.case.startswith("inform") and addr[1] == self.sender_port,
                    "unexpected trap ACK/source",
                )
                seq = self.expect[len(self.acks)]
                decode(data, self.case, seq, ack=True, request_id=seq)
                self.acks.append([seq, ts, len(data)])
                if len(self.acks) >= len(self.expect):
                    self.done.set()
        except Exception as e:
            self.errors.append(type(e).__name__)
            self.done.set()

    def start(self, cmd):
        base.need(self.case is None and not self.errors, "pending/late peer events")
        self.case = cmd["case"]
        self.expect = cmd["seqs"]
        self.mode = cmd["mode"]
        self.receipts = []
        self.acks = []
        self.ack_sizes = []
        self.errors = []
        self.sources = set()
        self.done.clear()

    async def drain(self, expect):
        if expect:
            try:
                await asyncio.wait_for(self.done.wait(), 3)
            except TimeoutError:
                self.errors.append("receipt_timeout")
        # Explicit quiet drain, outside measurement windows.
        await asyncio.sleep(0.008)

    def outcome(self):
        got = [x[0] for x in self.receipts] if self.mode == "receive" else self.expect
        return {
            "receipts": self.receipts,
            "acks": self.acks,
            "ack_sizes": self.ack_sizes,
            "errors": self.errors[:],
            "source_count": len(self.sources),
            "typed_hash": expected_hash(self.case, got),
        }

    def clear(self):
        self.case = None

    async def send_all(self, cmd):
        self.sender_port = cmd["port"]
        raw = [packet(s, self.case) for s in self.expect]
        # Untimed self-check on the canonical source input; no codec timing.
        for data, s in zip(raw, self.expect, strict=True):
            decode(data, self.case, s, request_id=s)
        sent = []
        for seq, b in zip(self.expect, raw, strict=True):
            t = time.perf_counter_ns()
            self.transport.sendto(b, (base.HOST, cmd["port"]))
            sent.append([seq, t, len(b)])
        await self.drain(self.case.startswith("inform"))
        out = self.outcome()
        out["sent"] = sent
        self.clear()
        return out


async def main(cpu):
    guard = base.proof(cpu)
    neg = base.negative_cap()
    reader = await stdin()
    loop = asyncio.get_running_loop()
    peer = Peer()
    t, _ = await loop.create_datagram_endpoint(lambda: peer, local_addr=(base.HOST, 0))
    base.emit(
        {
            "port": t.get_extra_info("sockname")[1],
            "guard": guard,
            "negative_cap": neg,
            "packages": base.installed("T"),
            "usage": base.usage(),
        }
    )
    try:
        while True:
            c = await read(reader)
            if c["op"] == "start":
                peer.start(c)
                base.emit({"ready": True})
            elif c["op"] == "receive_end":
                await peer.drain(True)
                o = peer.outcome()
                peer.clear()
                base.emit(o)
            elif c["op"] == "send":
                peer.start(c)
                base.emit(await peer.send_all(c))
            elif c["op"] in ("worker", "stop"):
                base.emit(
                    {
                        "late": peer.errors,
                        "worker_sources": len(peer.worker_ports),
                        "usage": base.usage(),
                        "guard": base.proof(cpu),
                    }
                )
                peer.worker_ports.clear()
                if c["op"] == "stop":
                    break
            else:
                raise ValueError("unknown peer command")
    finally:
        t.close()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1])))
