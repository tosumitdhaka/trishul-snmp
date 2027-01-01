"""Both SNMPv1 bulk entry points must make the same GETNEXT requests."""

from __future__ import annotations

from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from trishul_snmp.manager import SnmpClientPool, V1Manager
from trishul_snmp.types import END_OF_MIB_VIEW_VALUE, OID, ErrorStatus, IntegerValue, SnmpValueType
from trishul_snmp.wire.message import SNMP_V1_VERSION
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind

_NR, _A, _B, _C = ((1, 3, 6, 1, n) for n in range(1, 5))
_OK = ErrorStatus.NO_ERROR
_VALUE = IntegerValue(7)
# Expected GETNEXT cursors, followed by its simulated reply status, index and OIDs.
_Step = tuple[tuple[OID, ...], ErrorStatus, int, tuple[OID, ...]]


class TestV1BulkParity(IsolatedAsyncioTestCase):
    async def check_bulk(
        self,
        targets: tuple[OID, ...],
        steps: list[_Step],
        expected: list[tuple[OID, SnmpValueType]],
        *,
        status: ErrorStatus = _OK,
        error_index: int = 0,
        non_repeaters: int = 1,
        max_repetitions: int = 3,
    ) -> None:
        for pooled in (False, True):
            with self.subTest(pooled=pooled):
                replies = [
                    Pdu(
                        PduType.RESPONSE,
                        request_id,
                        step_status,
                        index,
                        tuple(RawVarBind(oid, _VALUE) for oid in oids),
                    )
                    for request_id, (_, step_status, index, oids) in enumerate(steps, 1)
                ]
                send = AsyncMock(side_effect=replies)
                if pooled:
                    pool = SnmpClientPool()
                    with patch.object(pool._transport, "send_community_pdu", send):
                        result = await pool.get_bulk(
                            "127.0.0.1",
                            *targets,
                            version=1,
                            community="test",
                            port=1161,
                            timeout=0.25,
                            retries=0,
                            non_repeaters=non_repeaters,
                            max_repetitions=max_repetitions,
                        )
                    for call in send.await_args_list:
                        kw = call.kwargs
                        assert (kw["host"], kw["port"], kw["community"], kw["version"]) == (
                            "127.0.0.1",
                            1161,
                            "test",
                            SNMP_V1_VERSION,
                        )
                        assert (kw["timeout"], kw["retries"]) == (0.25, 0)
                    wire = [
                        (c.kwargs["pdu_type"], c.kwargs["varbinds"]) for c in send.await_args_list
                    ]
                else:
                    manager = V1Manager(host="127.0.0.1", community="test")
                    with patch.object(manager._session, "send_with_engine_recovery", send):
                        result = await manager.get_bulk(
                            *targets, non_repeaters=non_repeaters, max_repetitions=max_repetitions
                        )
                    wire = [c.args for c in send.await_args_list]

                assert [(pdu, tuple(v.oid for v in bindings)) for pdu, bindings in wire] == [
                    (PduType.GET_NEXT, cursors) for cursors, _, _, _ in steps
                ]
                assert (result.request_id, result.error_status, result.error_index) == (
                    len(steps),
                    status,
                    error_index,
                )
                assert [(v.oid, v.value) for v in result.varbinds] == expected

    async def test_recover_row_and_continue_only_the_surviving_column(self) -> None:
        nr1, b1, b2 = _NR + (1,), _B + (1,), _B + (2,)
        for row_status, index, row in (
            (ErrorStatus.NO_SUCH_NAME, 1, ()),
            (ErrorStatus.TOO_BIG, 0, ()),
            (_OK, 0, (_A + (99,),)),  # short row: discard it rather than duplicating a value
        ):
            with self.subTest(row_status=row_status):
                await self.check_bulk(
                    (_NR, _A, _B),
                    [
                        ((_NR,), _OK, 0, (nr1,)),
                        ((_A, _B), row_status, index, row),
                        ((_A,), ErrorStatus.NO_SUCH_NAME, 1, ()),
                        ((_B,), _OK, 0, (b1,)),
                        ((b1,), _OK, 0, (b2,)),
                        ((b2,), ErrorStatus.NO_SUCH_NAME, 1, ()),
                    ],
                    [
                        (nr1, _VALUE),
                        (_A, END_OF_MIB_VIEW_VALUE),
                        (b1, _VALUE),
                        (b2, _VALUE),
                        (b2, END_OF_MIB_VIEW_VALUE),
                    ],
                )

    async def test_batch_error_maps_past_non_repeater_and_exhausted_column(self) -> None:
        nr1, b1, c1 = _NR + (1,), _B + (1,), _C + (1,)
        await self.check_bulk(
            (_NR, _A, _B, _C),
            [
                ((_NR,), _OK, 0, (nr1,)),
                ((_A, _B, _C), _OK, 0, (_A, b1, c1)),  # no progress in column A
                ((b1, c1), ErrorStatus.GEN_ERR, 2, ()),
            ],
            [(nr1, _VALUE), (_A, END_OF_MIB_VIEW_VALUE), (b1, _VALUE), (c1, _VALUE)],
            status=ErrorStatus.GEN_ERR,
            error_index=4,
        )

    async def test_single_fallback_error_preserves_partial_row(self) -> None:
        nr1, a1 = _NR + (1,), _A + (1,)
        await self.check_bulk(
            (_NR, _A, _B),
            [
                ((_NR,), _OK, 0, (nr1,)),
                ((_A, _B), ErrorStatus.TOO_BIG, 0, ()),
                ((_A,), _OK, 0, (a1,)),
                ((_B,), ErrorStatus.GEN_ERR, 1, ()),
            ],
            [(nr1, _VALUE), (a1, _VALUE)],
            status=ErrorStatus.GEN_ERR,
            error_index=3,
        )

    async def test_singleton_error_only_maps_a_valid_varbind_index(self) -> None:
        a1 = _A + (1,)
        for non_repeaters in (0, 2):
            for status, pdu_index, caller_index in (
                (ErrorStatus.TOO_BIG, 0, 0),
                (ErrorStatus.GEN_ERR, 2, 0),  # a singleton has no second varbind
                (ErrorStatus.GEN_ERR, 1, 2),
            ):
                with self.subTest(non_repeaters=non_repeaters, status=status, pdu_index=pdu_index):
                    steps: list[_Step] = []
                    if non_repeaters == 0:
                        steps.append(((_A, _B), ErrorStatus.TOO_BIG, 0, ()))
                    steps.extend([((_A,), _OK, 0, (a1,)), ((_B,), status, pdu_index, ())])
                    await self.check_bulk(
                        (_A, _B),
                        steps,
                        [(a1, _VALUE)],
                        non_repeaters=non_repeaters,
                        status=status,
                        error_index=caller_index,
                    )

    async def test_unsplittable_too_big_preserves_zero_index(self) -> None:
        await self.check_bulk(
            (_NR, _A),
            [((_NR,), _OK, 0, ()), ((_A,), ErrorStatus.TOO_BIG, 0, ())],
            [],
            status=ErrorStatus.TOO_BIG,
        )
