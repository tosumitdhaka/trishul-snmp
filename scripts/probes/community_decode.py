"""Known-wire public decodes and matched normal community GET controls.

No datagrams leave the local in-process fixture. Full independently constructed
BER and typed decoded values are verified outside the timer. Real generated
request IDs are normalized in proof only after correlation is verified.
"""

from __future__ import annotations

import asyncio
import atexit
import socket
from collections.abc import Callable
from typing import Any

from trishul_snmp import SnmpClientPool, V1Manager, V2cManager
from trishul_snmp import types as values
from trishul_snmp.errors import RequestTimeoutError
from trishul_snmp.types import IntegerValue
from trishul_snmp.wire import PduType, decode_message, encode_message

OID = (1, 3, 6, 1, 2, 1, 1, 7, 0)
HOST = "127.0.0.1"
PORT = 40000
Case = tuple[str, Callable[[], Any], Callable[[Any], bytes]]
Answer = tuple[str, list[Any]]
Packet = tuple[tuple[str, int], bytes, bytes, bytes]
FIXED = b"\x02\x04\x01\x02\x03\x04"


def must(v: object) -> None:
    if not v:
        raise AssertionError("fixture/wire mismatch")


def tlv(tag: int, body: bytes) -> bytes:
    must(len(body) < 128)
    return bytes((tag, len(body))) + body


def message(v: int, pdu: int, ident: bytes, value: bytes) -> bytes:
    binding = tlv(0x30, bytes.fromhex("06082b06010201010700") + value)
    body = ident + bytes.fromhex("020100020100") + tlv(0x30, binding)
    return tlv(0x30, bytes((2, 1, v)) + b"\x04\x06public" + tlv(pdu, body))


class Fixture:
    def __init__(self, standalone: int = 0) -> None:
        self.standalone = standalone
        self.loop = asyncio.new_event_loop()
        self.loop.create_datagram_endpoint = self.endpoint  # type: ignore[method-assign,assignment]
        # When true, a real timer expires on the following event-loop tick.
        self.immediate = False
        orig = self.loop.call_at

        def at(when: float, cb: Callable[..., Any], *args: Any, **kw: Any) -> asyncio.TimerHandle:
            return orig(self.loop.time() if self.immediate else when, cb, *args, **kw)

        self.loop.call_at = at  # type: ignore[method-assign,assignment]
        if standalone:
            # No DNS or outbound traffic; public standalone uses its normal multiplexed path.
            async def resolve(host: str, port: int, **kw: Any) -> list[tuple[Any, ...]]:
                must((host, port) == (HOST, PORT))
                return [(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP, "", (HOST, PORT))]

            self.loop.getaddrinfo = resolve  # type: ignore[method-assign,assignment]
            self.pool: Any = (V1Manager if standalone == 1 else V2cManager)(
                host=HOST, port=PORT, community="public", timeout=10, retries=1
            )
        else:
            self.pool = SnmpClientPool(timeout=10, retries=0)
        self.loop.run_until_complete(self.pool.open())
        self.history: list[Packet] = []
        self.pending: list[tuple[bytes, tuple[str, int]]] = []
        self.mode = "sync"
        self.sends = 0

    async def endpoint(
        self, factory: Callable[[], Any], *, sock: socket.socket
    ) -> tuple[Fixture, Any]:
        sock.close()
        self.protocol = factory()
        self.protocol.connection_made(self)
        self.closed = False
        return self, self.protocol

    def is_closing(self) -> bool:
        return self.closed

    def close(self) -> None:
        self.closed = True
        self.protocol.connection_lost(None)

    def finish(self) -> None:
        self.loop.run_until_complete(self.pool.close())
        self.loop.close()

    def sendto(self, data: bytes, addr: tuple[str, int]) -> None:
        self.sends += 1
        rid = data[15 : 17 + data[16]]
        idx = addr[1] - PORT
        val = bytes((2, 1, idx + 1))
        reply = message(data[4], 0xA2, rid, val)
        self.history.append((addr, data, rid, reply))
        if self.mode == "hold":
            self.pending.append((reply, addr))
        elif self.mode == "deferred":
            self.loop.call_soon(self.protocol.datagram_received, reply, addr)
        elif self.mode == "sync" or (self.mode == "retry" and self.sends == 2):
            self.protocol.datagram_received(reply, addr)
        elif self.mode == "cancel":
            task = asyncio.current_task()
            if task is None:
                raise RuntimeError("request has no current task")
            self.loop.call_soon(task.cancel)

    async def one(self, v: int, i: int) -> Any:
        if self.standalone:
            must(v == self.standalone)
            return await self.pool.get(OID)
        return await self.pool.get(
            HOST,
            OID,
            port=PORT + i,
            version=v,
            community="public",
            retries=int(self.mode in {"retry", "timeout"}),
        )

    def before(self, v: int, n: int, mode: str) -> None:
        self.mode = mode
        self.history.clear()
        self.pending.clear()
        self.sends = 0
        self.immediate = mode in {"retry", "timeout"}

    async def act(self, v: int, n: int) -> Answer:
        try:
            if n == 1:
                result = [await self.one(v, 0)]
            else:
                result = await asyncio.gather(*(self.one(v, i) for i in range(n)))
            return "ok", result
        except RequestTimeoutError as e:
            must(
                self.mode == "timeout" and str(e) == "SNMP request timed out waiting for a response"
            )
            return "timeout", []
        except asyncio.CancelledError:
            if self.mode != "cancel":
                raise
            return "cancel", []

    def verify(self, v: int, n: int, mode: str, answer: Answer) -> bytes:
        status, results = answer
        want = mode if mode in {"timeout", "cancel"} else "ok"
        must(status == want)
        must(len(results) == (n if want == "ok" else 0))
        if self.standalone:
            disp = self.pool._session.dispatcher
            must(
                not disp._issued_request_ids
                and not disp._pending
                and self.pool._session._client.is_open
            )
        else:
            must(
                self.pool.socket_count == 1
                and not self.pool._transport._issued_request_ids
                and not self.pool._transport._pending_v12
            )
        attempts = 2 if mode in {"retry", "timeout"} else n
        must(self.sends == len(self.history) == attempts)
        proof = bytearray(status.encode())
        ids: dict[int, int] = {}
        for k, (addr, request, field, reply) in enumerate(self.history):
            i = k if n > 1 else 0
            route = 0 if self.standalone else i
            must(addr == (HOST, PORT + route))
            number = int.from_bytes(field[2:], "big", signed=True)
            must(field[:2] == bytes([2, len(field) - 2]) and 0 < number < 2**31)
            must(number == ids.setdefault(i, number))
            val = bytes((2, 1, route + 1))
            must(
                request == message(v - 1, 0xA0, field, b"\x05\x00")
                and reply == message(v - 1, 0xA2, field, val)
            )
            if want == "ok":
                r = results[i]
                must(
                    r.request_id == number
                    and r.error_status == r.error_index == 0
                    and len(r.varbinds) == 1
                )
                (b,) = r.varbinds
                must(b.oid == OID and type(b.value) is IntegerValue and b.value.value == route + 1)
            proof.extend(message(v - 1, 0xA0, FIXED, b"\x05\x00"))
            if want == "ok" and (mode != "retry" or k == 1):
                proof.extend(message(v - 1, 0xA2, FIXED, val))
        must(len(set(ids.values())) == n)
        return bytes(proof)

    def case(self, v: int, n: int, mode: str) -> Case:
        def action() -> Answer:
            self.before(v, n, mode)
            return self.loop.run_until_complete(self.act(v, n))

        return f"ipv4_v{v}_{mode}_{n}", action, lambda answer: self.verify(v, n, mode, answer)


def field(tag: int, data: bytes) -> bytes:
    n = len(data)
    raw = n.to_bytes(max(1, (n.bit_length() + 7) // 8), "big")
    return bytes([tag]) + (bytes([n]) if n < 128 else bytes([128 + len(raw)]) + raw) + data


def fixture(n: int, kind: str) -> Case:
    rows: list[bytes] = []
    expected: list[tuple[tuple[int, ...], type[values.SnmpValue], object]] = []
    for i in range(n):
        leaf = i % 126 + 1
        if kind == "multi" or (kind == "mix" and i % 3 == 0):
            # 2.200 is subidentifier 280, enterprise 16384 uses three octets.
            arcs: tuple[int, ...] = (2, 200, 16384, leaf)
            name = b"\x82\x18\x81\x80\x00" + bytes([leaf])
        else:
            arcs = (1, 3, 6, 1, 2, 1, 2, 2, 1, leaf)
            name = b"\x2b\x06\x01\x02\x01\x02\x02\x01" + bytes([leaf])
        small = field(2, bytes([leaf]))
        if kind == "mix":
            a = bytes((i % 251,)) * 230
            corpus: list[tuple[bytes, type[values.SnmpValue], object]] = [
                (small, values.IntegerValue, leaf),
                (field(4, a), values.OctetStringValue, a),
                (field(0x44, a), values.OpaqueValue, a),
                (field(6, name), values.ObjectIdentifierValue, arcs),
                (field(0x46, b"\x01\x00\x00\x00\x00\x00"), values.Counter64Value, 1 << 40),
                (field(0x43, b"\x00\x81"), values.TimeTicksValue, 129),
            ]
            encoded, cls, val = corpus[i % len(corpus)]
        else:
            encoded, cls, val = small, values.IntegerValue, leaf
        expected.append((arcs, cls, val))
        rows.append(field(0x30, field(6, name) + encoded))
    wire = field(
        0x30,
        b"\x02\x01\x01\x04\x06public"
        + field(0xA2, b"\x02\x02\x12\x34\x02\x01\x00\x02\x01\x00" + field(0x30, b"".join(rows))),
    )

    def check(decoded: Any) -> bytes:
        pdu = decoded.pdu
        must(
            type(wire) is bytes
            and decoded.version == 1
            and decoded.community == "public"
            and pdu.pdu_type is PduType.RESPONSE
        )
        must(
            (pdu.request_id, pdu.error_status, pdu.error_index) == (0x1234, 0, 0)
            and len(pdu.varbinds) == n
        )
        must(type(pdu.varbinds) is tuple)
        for vb, (arcs, cls, val) in zip(pdu.varbinds, expected, strict=True):
            payload = getattr(vb.value, "value", None)
            must(
                type(vb.oid) is tuple
                and vb.oid == arcs
                and type(vb.value) is cls
                and type(payload) is type(val)
                and payload == val
            )
        must(encode_message(decoded) == wire)
        return wire

    return f"wire_{kind}_{n}", lambda: decode_message(wire), check


def prepare() -> dict[str, Case]:
    cases = {
        f"decode_{kind}_{n}": fixture(n, kind)
        for kind, n in [
            ("short", 1),
            ("short", 25),
            ("short", 256),
            ("multi", 25),
            ("mix", 25),
            ("mix", 256),
        ]
    }
    pool = Fixture()
    stand = Fixture(2)
    atexit.register(pool.finish)
    atexit.register(stand.finish)
    for key, fx, v in [("pool1", pool, 1), ("pool2", pool, 2), ("stand2", stand, 2)]:
        cases["warm_" + key] = fx.case(v, 1, "sync")
    return cases
