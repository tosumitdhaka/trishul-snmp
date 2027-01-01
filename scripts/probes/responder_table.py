"""Consolidated public source/responder table workload reproducer.

Select STUDY in a local copy before passing it to benchmark_quartet.py.
Every case verifies public values/order or exact request and response bytes.
No datagrams leave the in-process fixture. No production trace is represented.
This is the formatted, consolidated fixture code; the measured studies used
the separate frozen selections of these same cases documented in the report.
"""

from __future__ import annotations

import asyncio
import atexit
import hashlib
import random
from collections.abc import Callable, Iterable
from types import SimpleNamespace
from typing import Any, TypeAlias

from trishul_snmp import InMemoryObjectSource, IntegerValue, OctetStringValue, V2cResponder
from trishul_snmp.types import NO_SUCH_OBJECT_VALUE, NULL_VALUE, OID, SnmpValueType, SocketAddress
from trishul_snmp.wire.message import SnmpMessage, encode_message
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind

ROOT = (1, 3, 6, 1, 2, 1, 2, 2, 1)
PEER = ("127.0.0.1", 12345)
STUDY = "warm"  # warm, cold, duplicate, delete, cursor
Case: TypeAlias = tuple[str, Callable[[], Any], Callable[[Any], bytes]]
Entry: TypeAlias = tuple[OID, IntegerValue]


def check(c: object) -> None:
    if not c:
        raise ValueError("unexpected public object or wire result")


class Packet:
    def __init__(self, data: bytes) -> None:
        self.item = SimpleNamespace(data=data, source_address=PEER)
        self.reply: bytes | None = None

    async def receive(self) -> SimpleNamespace:
        return self.item

    async def sendto(self, data: bytes, address: SocketAddress) -> None:
        check(address == PEER)
        self.reply = data


def pdu(typ: PduType, items: Iterable[tuple[OID, SnmpValueType]], repetitions: int = 0) -> bytes:
    return encode_message(
        SnmpMessage(
            version=1,
            community="public",
            pdu=Pdu(
                pdu_type=typ,
                request_id=282,
                error_status=0,
                error_index=repetitions,
                varbinds=tuple(RawVarBind(oid=k, value=v) for k, v in items),
            ),
        )
    )


def packet_case(
    loop: asyncio.AbstractEventLoop,
    responder: V2cResponder,
    name: str,
    question: bytes,
    reply: bytes,
) -> Case:
    packet = Packet(question)

    def action() -> bytes | None:
        responder._server = packet  # type: ignore[assignment]
        packet.reply = None
        loop.run_until_complete(responder.handle_request())
        return packet.reply

    def verify(r: bytes) -> bytes:
        check(r == reply)
        return question + r

    return name, action, verify


def add_table(cases: dict[str, Case], n: int, loop: asyncio.AbstractEventLoop) -> None:
    k = n // 10
    entries: tuple[Entry, ...] = tuple(
        ((*ROOT, c, 2 * r), IntegerValue((c - 1) * k + r))
        for c in range(1, 11)
        for r in range(1, k + 1)
    )
    base = tuple(key for key, _ in entries)
    orig = dict(entries)
    src = InMemoryObjectSource(objects=entries)
    resp = V2cResponder(source=src)
    check(src.oids == base)

    def puts(label: str, keys: tuple[OID, ...]) -> None:
        # Every call is a real V2cResponder.set_objects; verify normal return,
        # sorted table and replacement values, then restore only touched keys.
        submitted = tuple((key, IntegerValue(99900 + i)) for i, key in enumerate(keys))
        after = dict(submitted)
        expected = tuple(sorted(set(base).union(after)))
        new = [key for key in after if key not in orig]
        touched = [(key, orig[key]) for key in after if key in orig]
        proof = repr((label, n, keys, submitted)).encode()

        def verify(result: object) -> bytes:
            check(result == keys and src.oids == expected)
            check(all(src.lookup_exact(key) == value for key, value in after.items()))
            for key in new:
                check(src.delete_object(key))
            if touched:
                src.set_objects(touched)
            check(src.oids == base)
            return proof

        cases[f"{label}_{n}"] = (
            f"if_table_{n}_{label}",
            lambda: resp.set_objects(submitted),
            verify,
        )

    tail = tuple((*ROOT, 10, 2 * (k + i)) for i in range(1, 9))
    puts("append8", tail)
    rng = random.Random(770)  # noqa: S311 - fixed local fixture seed
    mixed = list((*ROOT, 1 + i, 2 * rng.randrange(1, k) + 1) for i in range(8))
    rng.shuffle(mixed)
    puts("random8", tuple(mixed))
    puts("dups8", (base[-1], base[1], base[1], base[0], base[4], base[1], base[-2], base[-1]))

    def deletes(label: str, positions: Iterable[int]) -> None:
        keys = tuple(base[index] for index in positions)
        qs = frozenset(keys)
        expected = tuple(key for key in base if key not in qs)
        proof = repr((label, n, keys)).encode()

        def action() -> tuple[bool, ...]:
            return tuple(src.delete_object(key) for key in keys)

        def verify(result: object) -> bytes:
            check(result == (True,) * len(keys) and src.oids == expected)
            check(all(src.lookup_exact(key) is None for key in keys))
            for key in keys:
                src.set_object(key, orig[key])
            check(src.oids == base)
            return proof

        cases[f"{label}_{n}"] = (f"if_table_{n}_{label}", action, verify)

    deletes("delete_midtail", (n // 2, 3 * n // 4, n - 2, n - 1))
    deletes("delete_front", range(4))
    hits = tuple((base[(i * 2999) % n], orig[base[(i * 2999) % n]]) for i in range(63))
    mix: tuple[tuple[OID, SnmpValueType], ...] = (*hits, (ROOT, NO_SUCH_OBJECT_VALUE))
    cases[f"get_rootmix_{n}"] = packet_case(
        loop,
        resp,
        f"if_table_{n}_rootmix",
        pdu(PduType.GET, ((key, NULL_VALUE) for key, _ in mix)),
        pdu(PduType.RESPONSE, mix),
    )
    # Standard increasing row-major GETBULK for two actual columns.
    starts = ((*ROOT, 2), (*ROOT, 8))
    bulk_oids = tuple((*key, 2 * r) for r in range(1, 33) for key in starts)
    expected = tuple((key, orig[key]) for key in bulk_oids)
    cases[f"bulk64_{n}"] = packet_case(
        loop,
        resp,
        f"if_table_{n}_bulk64",
        pdu(PduType.GET_BULK, ((key, NULL_VALUE) for key in starts), 32),
        pdu(PduType.RESPONSE, expected),
    )
    if STUDY != "cursor":
        return
    cases[f"get1_{n}"] = packet_case(
        loop,
        resp,
        f"if_table_{n}_get1",
        pdu(PduType.GET, ((base[n // 2], NULL_VALUE),)),
        pdu(PduType.RESPONSE, ((base[n // 2], orig[base[n // 2]]),)),
    )
    cases[f"next1_{n}"] = packet_case(
        loop,
        resp,
        f"if_table_{n}_next1",
        pdu(PduType.GET_NEXT, ((base[n // 2], NULL_VALUE),)),
        pdu(PduType.RESPONSE, ((base[n // 2 + 1], orig[base[n // 2 + 1]]),)),
    )
    cases[f"one_rep_{n}"] = packet_case(
        loop,
        resp,
        f"if_table_{n}_one_rep",
        pdu(PduType.GET_BULK, ((key, NULL_VALUE) for key in starts), 1),
        pdu(PduType.RESPONSE, expected[:2]),
    )
    limited = V2cResponder(source=src, max_bulk_varbinds=3)
    cases[f"work_cap_{n}"] = packet_case(
        loop,
        limited,
        f"if_table_{n}_work_cap",
        pdu(PduType.GET_BULK, ((key, NULL_VALUE) for key in starts), 32),
        pdu(PduType.RESPONSE, expected[:3]),
    )
    # 64 ordinary wide values. Exactly one 300-byte row fits a 484-byte PDU; no
    # assumption of equivalent packing if an old release emits different bytes.
    wide = tuple((key, OctetStringValue(b"x" * 300)) for key, _ in expected)
    wide_src = InMemoryObjectSource(objects=wide)
    cap_resp = V2cResponder(source=wide_src, max_response_bytes=484)
    cases[f"byte_cap_{n}"] = packet_case(
        loop,
        cap_resp,
        f"if_table_{n}_byte_cap",
        pdu(PduType.GET_BULK, ((key, NULL_VALUE) for key in starts), 32),
        pdu(PduType.RESPONSE, wide[:1]),
    )


FIRST_ROOT = (1, 3, 6, 1, 2, 1, 2, 2, 1, 1)


def first_fixture(n: int) -> tuple[Entry, ...]:
    return tuple(((*FIRST_ROOT, i), IntegerValue(i)) for i in range(1, n + 1))


def first_delete(n: int) -> Case:
    entries = first_fixture(n)
    keys = tuple(k for k, _ in entries)
    first, v = entries[0]
    source = InMemoryObjectSource(objects=entries)
    proof = repr((n, first, v)).encode()

    def action() -> bool:
        return source.delete_object(first)

    def verify(removed: object) -> bytes:
        check(removed is True and source.lookup_exact(first) is None and source.oids == keys[1:])
        check(source.lookup_next(FIRST_ROOT) == entries[1])
        check(source.set_object(first, v) == first and source.oids == keys)
        return proof

    return f"first_delete_{n}", action, verify


def build_case(
    label: str,
    entries: Iterable[Entry],
    expected_oids: tuple[OID, ...],
    expected_values: tuple[IntegerValue, ...],
) -> Case:
    proof = hashlib.sha256(repr((label, expected_oids, expected_values)).encode()).digest()

    def action() -> InMemoryObjectSource:
        return InMemoryObjectSource(objects=entries)

    def verify(source: InMemoryObjectSource) -> bytes:
        check(source.oids == expected_oids)
        check(
            all(
                source.lookup_exact(key) == value
                for key, value in zip(expected_oids, expected_values, strict=True)
            )
        )
        return proof

    return label, action, verify


def add_builds(cases: dict[str, Case], n: int) -> None:
    entries = first_fixture(n)
    keys = tuple(k for k, _ in entries)
    values = tuple(v for _, v in entries)
    shuffled = list(entries)
    random.Random(733).shuffle(shuffled)  # noqa: S311 - fixed local fixture seed
    # Every 5th original row overwritten twice. The second write wins.
    mixed = list(shuffled)
    replaced: dict[OID, IntegerValue] = {}
    for k, v in entries[::5]:
        mixed.extend(((k, IntegerValue(-1)), (k, IntegerValue(-v.value))))
        replaced[k] = IntegerValue(-v.value)
    expected_mixed = tuple(replaced.get(k, v) for k, v in entries)
    for label, items, expected in (
        ("sorted", entries, values),
        ("reverse", tuple(reversed(entries)), values),
        ("shuffled", tuple(shuffled), values),
        ("mixed_replace", tuple(mixed), expected_mixed),
    ):
        name = f"cold_{label}_{n}"
        cases[name] = build_case(name, items, keys, expected)


def prepare() -> dict[str, Case]:
    cases: dict[str, Case] = {}
    if STUDY == "cold":
        for n in (1500, 10000, 100000):
            add_builds(cases, n)
        for n in (16, 1500, 100000):
            cases[f"first_delete_{n}"] = first_delete(n)
        return cases
    loop = asyncio.new_event_loop()
    atexit.register(loop.close)
    for n in (1500, 10000, 100000):
        add_table(cases, n, loop)
    if STUDY == "warm":
        return cases
    if STUDY == "duplicate":
        return {name: case for name, case in cases.items() if name.startswith("dups8_")}
    if STUDY == "delete":
        selected = {
            name: case for name, case in cases.items() if name.startswith("delete_midtail_")
        }
        for n in (16, 1500, 100000):
            selected[f"first_delete_{n}"] = first_delete(n)
        return selected
    if STUDY != "cursor":
        raise ValueError("unknown STUDY")
    cases["first_delete_16"] = first_delete(16)
    keep = {
        "bulk64_1500",
        "bulk64_10000",
        "bulk64_100000",
        "get1_1500",
        "next1_1500",
        "one_rep_1500",
        "work_cap_1500",
        "byte_cap_1500",
        "append8_10000",
        "random8_10000",
        "dups8_10000",
        "delete_midtail_10000",
        "first_delete_16",
    }
    check(keep <= cases.keys())
    return {name: case for name, case in cases.items() if name in keep}


if __name__ == "__main__":
    for key, (_, action, verify) in prepare().items():
        print(key, hashlib.sha256(verify(action())).hexdigest())
