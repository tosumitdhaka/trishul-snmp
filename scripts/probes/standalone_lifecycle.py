"""I08 public lifecycle probe: isolated local fixture, no agent/device or DNS target.

Run only through benchmark_quartet.py. Verification and preparing the next
operation are outside the timer. The constant loopback fixture is independent
of every measured wheel. Replies echo only the real manager-generated id.
"""

from __future__ import annotations

import asyncio
import atexit
from collections.abc import Callable
from typing import Any, cast

OID = (1, 3, 6, 1, 2, 1, 1, 1, 0)
HEADER = bytes.fromhex("02010104036c6162")  # SNMPv2c, community "lab"
INSTANCE = bytes.fromhex("06082b06010201010100")
ERRORS = bytes.fromhex("020100020100")


def tlv(tag: int, payload: bytes) -> bytes:
    # The one short, fixed fixture never uses long-form lengths.
    return bytes((tag, len(payload))) + payload


def message(tag: int, request_id: bytes, value: bytes) -> bytes:
    varbinds = tlv(0x30, tlv(0x30, INSTANCE + value))
    return tlv(0x30, HEADER + tlv(tag, request_id + ERRORS + varbinds))


class Peer(asyncio.DatagramProtocol):
    """Only exact, normal fixed-OID GETs receive a reply."""

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = cast(asyncio.DatagramTransport, transport)
        self.last_id = 0

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        offset = 2 + len(HEADER) + 2
        rid = data[offset : offset + 2 + data[offset + 1]]
        if data != message(0xA0, rid, b"\x05\x00") or not rid.startswith(b"\x02"):
            return
        self.last_id = int.from_bytes(rid[2:], "big")
        self.transport.sendto(message(0xA2, rid, b"\x02\x01\x2a"), addr)


def prepare() -> dict[str, tuple[str, Callable[..., Any], Callable[[Any], bytes]]]:
    from trishul_snmp import IntegerValue, V2cManager

    loop = asyncio.new_event_loop()
    run = loop.run_until_complete
    transport, peer = run(loop.create_datagram_endpoint(Peer, local_addr=("127.0.0.1", 0)))
    port = transport.get_extra_info("sockname")[1]
    managers = [
        V2cManager(host="127.0.0.1", port=port, community="lab", retries=0, timeout=2.0)
        for _ in range(4)
    ]
    opening, first, warm, closing = managers

    def checked(response: Any) -> bytes:
        (row,) = response.varbinds
        if (
            response.error_index
            or response.error_status
            or response.request_id != peer.last_id
            or not 0 < response.request_id <= 2147483647
            or row.oid != OID
            or type(row.value) is not IntegerValue
            or row.value.value != 42
        ):
            raise RuntimeError("unexpected loopback response")
        return b"v2c/noerror/1.3.6.1.2.1.1.1.0/integer/42"

    def opened(answer: Any) -> bytes:
        if answer is not None or not opening._session._client.is_open:
            raise RuntimeError("manager did not open")
        proof = checked(run(opening.get(OID)))
        run(opening.close())
        return b"opened/" + proof

    def first_get(response: Any) -> bytes:
        proof = checked(response)
        run(first.close())
        run(first.open())
        return proof

    def closed(answer: Any) -> bytes:
        if answer is not None or closing._session._client.is_open:
            raise RuntimeError("manager did not close")
        run(closing.open())
        return b"closed-reopened/" + checked(run(closing.get(OID)))

    def cleanup() -> None:
        for manager in managers:
            run(manager.close())
        transport.close()
        run(asyncio.sleep(0))
        run(loop.shutdown_default_executor())
        loop.close()

    atexit.register(cleanup)
    for manager in (first, warm, closing):
        run(manager.open())
    for manager in (warm, closing):
        checked(run(manager.get(OID)))

    # The independent public-GET test is the ship gate; classification-only is
    # diagnostic, so a microbenchmark gain alone cannot decide acceptance.
    def classify() -> int:
        return sum(warm._session.engine_recovery_epoch for _ in range(512))

    def classified(value: int) -> bytes:
        if value != 0:
            raise RuntimeError("unexpected community recovery epoch")
        return b"512x-non-usm-zero"

    return {
        "standalone-open": ("loopback-open-v1", lambda: run(opening.open()), opened),
        "standalone-first-get": ("loopback-first-v1", lambda: run(first.get(OID)), first_get),
        "standalone-warm-get": ("loopback-warm-v1", lambda: run(warm.get(OID)), checked),
        "standalone-close": ("loopback-close-v1", lambda: run(closing.close()), closed),
        "session-classify": ("non-usm-classify-v1", classify, classified),
    }
