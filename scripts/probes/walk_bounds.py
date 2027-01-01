"""Public V2cManager.walk over fixed, already-decoded responses.

Measures in-process traversal, not transport/agent latency or BER processing.
BULK25 and NEXT both traverse 200 integer rows and stop at the next subtree.
The request seam records exact (operation, cursor, non-repeaters, repetitions).
"""

from __future__ import annotations

import asyncio
import atexit
import json
from collections.abc import Callable

from trishul_snmp import V2cManager
from trishul_snmp.types import OID, ErrorStatus, IntegerValue, Response, VarBind
from trishul_snmp.wire.pdu import PduType

ROOT = (1, 3, 6, 1, 4, 1, 424242, 3, 1, 1, 4)
OUTSIDE = (*ROOT[:-1], ROOT[-1] + 1, 0)
HOST = "127.0.0.1"
Answer = tuple[VarBind, ...]
Case = tuple[str, Callable[[], Answer], Callable[[Answer], bytes]]


def prepare() -> dict[str, Case]:
    loop = asyncio.new_event_loop()
    atexit.register(loop.close)
    cases: dict[str, Case] = {}
    for bulk in (True, False):
        name = "bulk25" if bulk else "next"
        cases[name] = make_case(loop, bulk)
    return cases


def make_case(loop: asyncio.AbstractEventLoop, bulk: bool) -> Case:
    step = 25 if bulk else 1
    op = PduType.GET_BULK if bulk else PduType.GET_NEXT
    count = 25 if bulk else 0
    expected: list[tuple[OID, str, int]] = [((*ROOT, n), "integer", n) for n in range(1, 201)]
    rows = tuple(VarBind(oid, IntegerValue(n)) for oid, _, n in expected)
    boundary = VarBind(OUTSIDE, IntegerValue(-1))
    all_rows = (*rows, boundary)
    cursors = (ROOT, *((*ROOT, n) for n in range(step, 201, step)))
    script = {
        cursor: Response(i + 1, ErrorStatus.NO_ERROR, 0, all_rows[i * step : (i + 1) * step])
        for i, cursor in enumerate(cursors)
    }
    expected_trace = tuple((op, (oid,), 0, count) for oid in cursors)
    trace: list[tuple[PduType, tuple[OID, ...], int, int]] = []

    class FixtureManager(V2cManager):
        async def _request_oids(
            self,
            pdu_type: PduType,
            oids: tuple[OID, ...],
            *,
            error_status: int = 0,
            error_index: int = 0,
        ) -> Response:
            if len(trace) >= len(cursors):
                raise ValueError("walk requested beyond the boundary")
            trace.append((pdu_type, oids, error_status, error_index))
            return script[oids[0]]

    manager = FixtureManager(host=HOST, community="public")

    def action() -> Answer:
        trace.clear()
        return loop.run_until_complete(
            asyncio.wait_for(manager.walk(ROOT, bulk=bulk, max_repetitions=25), timeout=5)
        )

    def verify(answer: Answer) -> bytes:
        actual: list[tuple[OID, str, int]] = []
        for vb in answer:
            if not isinstance(vb.value, IntegerValue):
                raise ValueError("unexpected walk value type")
            actual.append((vb.oid, vb.value.type_name, vb.value.value))
        if actual != expected or tuple(trace) != expected_trace:
            raise ValueError("unexpected walk results or request transcript")
        return json.dumps([trace, actual], separators=(",", ":")).encode("ascii")

    return ("walk-bulk25-int200" if bulk else "walk-next-int200", action, verify)
