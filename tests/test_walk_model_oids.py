"""Public walks accept strict-ordered OIDs returned by a custom security model."""

from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest

from tests.test_walk_quirks import QuirkAgent, _start_agent, _vb
from trishul_snmp import CommunityModel, RequestTimeoutError, SnmpManager
from trishul_snmp.types import IntegerValue
from trishul_snmp.wire.pdu import Pdu, PduType

ROOT = (1, 3, 6, 1, 4, 1, 424242, 3)
ROW = (*ROOT, 1)
SIBLING = (*ROOT[:-1], ROOT[-1] + 1)
VALUE = IntegerValue(42)


class StrictOid(tuple[int, ...]):
    """An extension's numeric OID with ordinary strict ordering and equality."""

    def __le__(self, other: object) -> bool:
        raise TypeError("OID does not implement <=")

    def __ge__(self, other: object) -> bool:
        raise TypeError("OID does not implement >=")


class TypedCommunity(CommunityModel):
    def unwrap_message(self, data: bytes) -> Pdu | None:
        # Keep the real decoder and community checks. Only annotate the OID
        # *after* decoding an ordinary SNMPv2c response from the UDP peer.
        pdu = super().unwrap_message(data)
        if pdu is None:
            return None
        return replace(
            pdu, varbinds=tuple(replace(vb, oid=StrictOid(vb.oid)) for vb in pdu.varbinds)
        )


@pytest.mark.parametrize("bulk", [False, True], ids=["getnext", "getbulk"])
def test_public_walk_accepts_strict_ordered_response_oids(bulk: bool) -> None:
    async def scenario() -> None:
        agent = QuirkAgent({ROOT: [_vb(ROW, VALUE)], ROW: [_vb(SIBLING, IntegerValue(43))]})
        server, port = await _start_agent(agent)
        try:
            async with SnmpManager(
                host="127.0.0.1", port=port, security=TypedCommunity("public"), timeout=1, retries=0
            ) as manager:
                rows = await asyncio.wait_for(manager.walk(ROOT, bulk=bulk, max_repetitions=1), 3)
            assert len(rows) == 1
            assert type(rows[0].oid) is StrictOid
            assert (rows[0].oid, rows[0].value) == (ROW, VALUE)
            assert agent.requested_oids == [ROOT, ROW]
            assert agent.requested_pdu_types == [PduType.GET_BULK if bulk else PduType.GET_NEXT] * 2
            assert agent.requested_max_repetitions == [1 if bulk else 0] * 2
            assert agent.last_error is None
        finally:
            server.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("cancel", [False, True], ids=["timeout", "cancel"])
def test_custom_model_walk_propagates_interruption_after_first_row(cancel: bool) -> None:
    async def scenario() -> None:
        waiting = asyncio.Event()

        class OneReplyAgent(QuirkAgent):
            def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
                if self.requested_oids:
                    waiting.set()
                    return
                super().datagram_received(data, addr)

        agent = OneReplyAgent({ROOT: [_vb(ROW, VALUE)]})
        server, port = await _start_agent(agent)
        try:
            async with SnmpManager(
                host="127.0.0.1",
                port=port,
                security=TypedCommunity("public"),
                timeout=10 if cancel else 0.25,
                retries=0,
            ) as manager:
                stream = manager.iter_walk(ROOT, bulk=False)
                row = await asyncio.wait_for(anext(stream), 3)
                assert (row.oid, row.value) == (ROW, VALUE)
                task = asyncio.ensure_future(anext(stream))
                try:
                    await asyncio.wait_for(waiting.wait(), 3)
                    if cancel:
                        task.cancel()
                        with pytest.raises(asyncio.CancelledError):
                            await task
                    else:
                        with pytest.raises(RequestTimeoutError):
                            await asyncio.wait_for(task, 3)
                finally:
                    if not task.done():
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
                with pytest.raises(StopAsyncIteration):
                    await anext(stream)
            assert agent.last_error is None
        finally:
            server.close()

    asyncio.run(scenario())
