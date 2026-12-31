"""Matched normal public GETs and lifecycle fixtures for dispatch overhead.

No datagrams leave the local in-process respondent. Fixture IDs and decoded
responses are verified outside the timer; actual generated request IDs
are normalized only after identity/correlation checks. The synthetic retry
and timeout cases force expiry on the next loop iteration rather than timing
an intentional idle wait. Normal GETs use the native unmodified timer API.
"""

from __future__ import annotations

import asyncio
import atexit
import socket
from collections.abc import Callable
from typing import Any

from trishul_snmp import SnmpClientPool, V1Manager, V2cManager
from trishul_snmp.errors import RequestTimeoutError
from trishul_snmp.types import IntegerValue

OID = (1, 3, 6, 1, 2, 1, 1, 7, 0)
HOST = "127.0.0.1"
PORT = 40000
FIXED = b"\x02\x04\x01\x02\x03\x04"
TARGET = "both"  # use pool or stand for an isolated variant plus opposite-path control
Answer = tuple[str, list[Any]]
Case = tuple[str, Callable[[], Answer], Callable[[Answer], bytes]]
Packet = tuple[tuple[str, int], bytes, bytes, bytes]


def need(condition: object) -> None:
    if not condition:
        raise ValueError("unexpected local fixture result")


def tlv(tag: int, body: bytes) -> bytes:
    need(len(body) < 128)
    return bytes((tag, len(body))) + body


def message(version: int, pdu: int, ident: bytes, value: bytes) -> bytes:
    binding = tlv(0x30, bytes.fromhex("06082b06010201010700") + value)
    body = ident + bytes.fromhex("020100020100") + tlv(0x30, binding)
    return tlv(0x30, bytes((2, 1, version)) + b"\x04\x06public" + tlv(pdu, body))


class Fixture:
    def __init__(self, standalone: int = 0) -> None:
        self.standalone = standalone
        self.loop = asyncio.new_event_loop()
        self.loop.create_datagram_endpoint = self.endpoint  # type: ignore[method-assign,assignment]
        self.immediate = False
        self._native_call_at = self.loop.call_at

        def forced(
            when: float, cb: Callable[..., Any], *args: Any, **kw: Any
        ) -> asyncio.TimerHandle:
            return self._native_call_at(
                self.loop.time() if self.immediate else when, cb, *args, **kw
            )

        self._forced_call_at = forced
        self.protocol: Any
        manager: Any
        if standalone:

            async def resolve(host: str, port: int, **kw: Any) -> list[tuple[Any, ...]]:
                need((host, port) == (HOST, PORT))
                return [(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP, "", (HOST, PORT))]

            self.loop.getaddrinfo = resolve  # type: ignore[method-assign,assignment]
            manager = (V1Manager if standalone == 1 else V2cManager)(
                host=HOST, port=PORT, community="public", timeout=10, retries=1
            )
        else:
            manager = SnmpClientPool(timeout=10, retries=0)
        self.pool = manager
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
        val = bytes((2, 1, addr[1] - PORT + 1))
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

    async def one(self, version: int, index: int) -> Any:
        if self.standalone:
            need(version == self.standalone)
            return await self.pool.get(OID)
        return await self.pool.get(
            HOST,
            OID,
            port=PORT + index,
            version=version,
            community="public",
            retries=int(self.mode in {"retry", "timeout"}),
        )

    def before(self, version: int, n: int, mode: str) -> None:
        self.mode = mode
        self.history.clear()
        self.pending.clear()
        self.sends = 0
        self.immediate = mode in {"retry", "timeout"}
        self.loop.call_at = (  # type: ignore[method-assign]
            self._forced_call_at if self.immediate else self._native_call_at  # type: ignore[assignment]
        )

    async def act(self, version: int, n: int) -> Answer:
        try:
            result = (
                [await self.one(version, 0)]
                if n == 1
                else await asyncio.gather(*(self.one(version, i) for i in range(n)))
            )
            return "ok", result
        except RequestTimeoutError as exc:
            need(
                self.mode == "timeout"
                and str(exc) == "SNMP request timed out waiting for a response"
            )
            return "timeout", []
        except asyncio.CancelledError:
            if self.mode != "cancel":
                raise
            return "cancel", []

    def verify(self, version: int, n: int, mode: str, answer: Answer) -> bytes:
        status, results = answer
        want = mode if mode in {"timeout", "cancel"} else "ok"
        need(status == want)
        need(len(results) == (n if want == "ok" else 0))
        if self.standalone:
            disp = self.pool._session.dispatcher
            need(
                not disp._issued_request_ids
                and not disp._pending
                and self.pool._session._client.is_open
            )
        else:
            need(
                self.pool.socket_count == 1
                and not self.pool._transport._issued_request_ids
                and not self.pool._transport._pending_v12
            )
        attempts = 2 if mode in {"retry", "timeout"} else n
        need(self.sends == len(self.history) == attempts)
        proof = bytearray(status.encode())
        ids: dict[int, int] = {}
        for k, (addr, request, field, reply) in enumerate(self.history):
            index = k if n > 1 else 0
            route = 0 if self.standalone else index
            need(addr == (HOST, PORT + route))
            number = int.from_bytes(field[2:], "big", signed=True)
            need(field[:2] == bytes([2, len(field) - 2]) and 0 < number < 2**31)
            need(number == ids.setdefault(index, number))
            val = bytes((2, 1, route + 1))
            need(request == message(version - 1, 0xA0, field, b"\x05\x00"))
            need(reply == message(version - 1, 0xA2, field, val))
            if want == "ok":
                response = results[index]
                need(
                    response.request_id == number
                    and response.error_status == response.error_index == 0
                    and len(response.varbinds) == 1
                )
                (vb,) = response.varbinds
                need(
                    vb.oid == OID and type(vb.value) is IntegerValue and vb.value.value == route + 1
                )
            proof.extend(message(version - 1, 0xA0, FIXED, b"\x05\x00"))
            if want == "ok" and (mode != "retry" or k == 1):
                proof.extend(message(version - 1, 0xA2, FIXED, val))
        need(len(set(ids.values())) == n)
        return bytes(proof)

    def case(self, version: int, n: int, mode: str) -> Case:
        def action() -> Answer:
            self.before(version, n, mode)
            return self.loop.run_until_complete(self.act(version, n))

        def verify(answer: Answer) -> bytes:
            return self.verify(version, n, mode, answer)

        return f"ipv4_v{version}_{mode}_{n}", action, verify


def prepare() -> dict[str, Case]:
    pool, st1, st2 = Fixture(), Fixture(1), Fixture(2)
    for fixture in [pool, st1, st2]:
        atexit.register(fixture.finish)
    modes = [
        (1, 1, "sync"),
        (1, 1, "deferred"),
        (2, 1, "sync"),
        (2, 1, "deferred"),
        (2, 64, "deferred"),
        (2, 1, "retry"),
        (2, 1, "timeout"),
        (2, 1, "cancel"),
    ]
    all_cases = {
        f"{kind}_{mode}{n}_v{version}": (
            pool if kind == "pool" else (st1 if version == 1 else st2)
        ).case(version, n, mode)
        for kind in ["pool", "stand"]
        for version, n, mode in modes
    }
    if TARGET == "both":
        return all_cases
    need(TARGET in ("pool", "stand"))
    opposite = "stand" if TARGET == "pool" else "pool"
    return {
        name: case
        for name, case in all_cases.items()
        if name.startswith(TARGET + "_") or name == f"{opposite}_sync1_v2"
    }
