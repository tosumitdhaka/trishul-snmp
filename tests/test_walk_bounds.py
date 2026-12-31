"""Walk subtree bounds at the request and public API boundaries."""

from __future__ import annotations

import asyncio

import pytest

from tests.test_walk_quirks import QuirkAgent, _start_agent, _vb
from trishul_snmp import SnmpClientPool, V2cManager
from trishul_snmp.manager.walk import iter_walk_subtree
from trishul_snmp.types import OID, ErrorStatus, IntegerValue, Response, VarBind
from trishul_snmp.wire.pdu import PduType

ROOT = (1, 3, 6, 1, 4, 1, 424242, 3)
MAX_ARC = (1 << 32) - 1


class BoundedQuirkAgent(QuirkAgent):
    """Do not answer indefinitely if the walk requests past its expected ceiling."""

    def __init__(self, script, max_requests: int) -> None:
        super().__init__(script)
        self.max_requests = max_requests

    def datagram_received(self, data: bytes, addr) -> None:
        if len(self.requested_oids) >= self.max_requests:
            self.last_error = AssertionError("walk exceeded its request ceiling")
            return
        super().datagram_received(data, addr)


class WrappingArc(int):
    """An otherwise ordinary arc with fixed-width addition."""

    def __add__(self, other):
        return super().__add__(other) & MAX_ARC


@pytest.mark.parametrize("bulk", [True, False])
@pytest.mark.parametrize("pooled", [True, False])
def test_public_walk_stops_at_first_sibling_after_200_rows(bulk: bool, pooled: bool) -> None:
    async def scenario() -> None:
        step = 25 if bulk else 1
        expected = [(*ROOT, n) for n in range(1, 201)]
        rows = [*expected, (*ROOT[:-1], ROOT[-1] + 1)]
        cursors = [ROOT, *expected[step - 1 :: step]]
        script = {
            oid: [_vb(row, IntegerValue(n)) for n, row in enumerate(rows[i : i + step], start=i)]
            for oid, i in zip(cursors, range(0, 201, step), strict=True)
        }
        agent = BoundedQuirkAgent(script, len(cursors))
        server, port = await _start_agent(agent)
        try:
            if pooled:
                async with SnmpClientPool(timeout=1, retries=0) as pool:
                    answer = await asyncio.wait_for(
                        pool.walk(
                            "127.0.0.1",
                            ROOT,
                            port=port,
                            community="public",
                            bulk=bulk,
                            max_repetitions=25,
                        ),
                        timeout=5,
                    )
            else:
                async with V2cManager(
                    host="127.0.0.1",
                    port=port,
                    community="public",
                    timeout=1,
                    retries=0,
                ) as manager:
                    answer = await asyncio.wait_for(
                        manager.walk(ROOT, bulk=bulk, max_repetitions=25), timeout=5
                    )
            assert [(vb.oid, vb.value) for vb in answer] == [
                (oid, IntegerValue(i)) for i, oid in enumerate(expected)
            ]
            assert agent.requested_oids == cursors
            assert len(cursors) == (9 if bulk else 201)
            assert agent.requested_pdu_types == [
                PduType.GET_BULK if bulk else PduType.GET_NEXT
            ] * len(cursors)
            assert agent.requested_max_repetitions == [25 if bulk else 0] * len(cursors)
            assert agent.last_error is None
        finally:
            server.close()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("root", "valid", "boundary"),
    [
        ((), [(0,), (0, 0), (2, MAX_ARC)], None),
        ((2, MAX_ARC), [(2, MAX_ARC, 0), (2, MAX_ARC, MAX_ARC)], None),
        ((1, 3, MAX_ARC), [(1, 3, MAX_ARC, 0), (1, 3, MAX_ARC, MAX_ARC)], (1, 4)),
        ((1, 3, 0), [(1, 3, 0, 0), (1, 3, 0, MAX_ARC)], (1, 3, 1)),
    ],
)
def test_helper_empty_and_max_arc_subtree_boundaries(
    root: OID, valid: list[OID], boundary: OID | None
) -> None:
    async def scenario() -> None:
        requests = []

        async def fetch(oid: OID, *, max_repetitions: int) -> Response:
            requests.append(oid)
            assert len(requests) <= 2
            oids = [root, *valid] if oid == root else []
            if oid == root and boundary is not None:
                oids.extend([boundary, *valid])
            return Response(
                1, ErrorStatus.NO_ERROR, 0, tuple(VarBind(o, IntegerValue(1)) for o in oids)
            )

        walked = [
            vb.oid async for vb in iter_walk_subtree(fetch, root, bulk=True, max_repetitions=25)
        ]
        assert walked == valid
        assert requests == ([root] if boundary is not None else [root, valid[-1]])

    asyncio.run(scenario())


@pytest.mark.parametrize("pooled", [True, False])
@pytest.mark.parametrize("arc_type", [int, WrappingArc])
def test_public_walk_accepts_int_subclass_max_arc(pooled: bool, arc_type: type[int]) -> None:
    async def scenario() -> None:
        exact_root = (*ROOT, MAX_ARC)
        root = (*ROOT, arc_type(MAX_ARC))
        expected = [(*exact_root, 0), (*exact_root, MAX_ARC)]
        boundary = (*ROOT[:-1], ROOT[-1] + 1)
        agent = BoundedQuirkAgent({exact_root: [_vb(row) for row in [*expected, boundary]]}, 1)
        server, port = await _start_agent(agent)
        try:
            if pooled:
                async with SnmpClientPool(timeout=1, retries=0) as pool:
                    answer = await asyncio.wait_for(
                        pool.bulkwalk("127.0.0.1", root, port=port, community="public"),
                        timeout=5,
                    )
            else:
                async with V2cManager(
                    host="127.0.0.1",
                    port=port,
                    community="public",
                    timeout=1,
                    retries=0,
                ) as manager:
                    answer = await asyncio.wait_for(manager.bulkwalk(root), timeout=5)
            assert [vb.oid for vb in answer] == expected
            assert agent.requested_oids == [exact_root]
            assert agent.last_error is None
        finally:
            server.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("pooled", [True, False])
@pytest.mark.parametrize("cancel", [True, False])
def test_public_stream_stops_requesting_on_close_or_cancel(
    pooled: bool, cancel: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def scenario() -> None:
        calls = []
        blocked = asyncio.Event()
        cancelled = asyncio.Event()

        async def request(pdu_type, oids, **kwargs):
            calls.append(oids[0])
            if oids == (ROOT,):
                return Response(
                    1, ErrorStatus.NO_ERROR, 0, (VarBind((*ROOT, 1), IntegerValue(42)),)
                )
            blocked.set()
            try:
                await asyncio.Future()
            finally:
                cancelled.set()

        if pooled:
            pool = SnmpClientPool()
            monkeypatch.setattr(pool, "_request_oids", request)
            stream = pool.iter_walk("127.0.0.1", ROOT, community="public")
        else:
            manager = V2cManager(host="127.0.0.1", community="public")
            monkeypatch.setattr(manager, "_request_oids", request)
            stream = manager.iter_walk(ROOT)

        assert (await anext(stream)).oid == (*ROOT, 1)
        if cancel:
            task = asyncio.ensure_future(anext(stream))
            await asyncio.wait_for(blocked.wait(), 1)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert cancelled.is_set()
        await stream.aclose()
        with pytest.raises(StopAsyncIteration):
            await anext(stream)
        assert calls == ([ROOT, (*ROOT, 1)] if cancel else [ROOT])

    asyncio.run(scenario())
