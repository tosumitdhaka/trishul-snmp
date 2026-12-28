"""SNMPv1 GETBULK emulation shared by the standalone and pooled managers."""

from __future__ import annotations

from typing import Protocol

from trishul_snmp.mib.bundle import MibBundle
from trishul_snmp.mib.render import enrich_varbinds
from trishul_snmp.types import (
    END_OF_MIB_VIEW_VALUE,
    OID,
    EndOfMibViewValue,
    ErrorStatus,
    Response,
    VarBind,
)


class _GetNext(Protocol):
    async def __call__(self, *oids: OID) -> Response: ...


# Keep the original one-based caller index even as exhausted columns disappear.
_Column = tuple[int, OID]


class _BulkRequest:
    def __init__(self, get_next: _GetNext, bundle: MibBundle | None) -> None:
        self.get_next = get_next
        self.bundle = bundle
        self.request_id = 0
        self.collected: list[VarBind] = []

    def finish(self, status: ErrorStatus = ErrorStatus.NO_ERROR, index: int = 0) -> Response:
        return Response(self.request_id, status, index, tuple(self.collected))

    def end_column(self, oid: OID) -> None:
        self.collected.extend(
            enrich_varbinds(self.bundle, (VarBind(oid=oid, value=END_OF_MIB_VIEW_VALUE),))
        )

    def accept(self, column: _Column, varbind: VarBind, next_row: list[_Column]) -> None:
        index, oid = column
        if isinstance(varbind.value, EndOfMibViewValue):
            self.collected.append(varbind)
        elif varbind.oid <= oid:
            self.end_column(oid)
        else:
            self.collected.append(varbind)
            next_row.append((index, varbind.oid))

    async def singles(self, columns: list[_Column], next_row: list[_Column]) -> Response | None:
        for index, oid in columns:
            response = await self.get_next(oid)
            self.request_id = response.request_id
            if response.error_status is ErrorStatus.NO_SUCH_NAME:
                self.end_column(oid)
            elif response.error_status is not ErrorStatus.NO_ERROR:
                caller_index = index if response.error_index == 1 else 0
                return self.finish(response.error_status, caller_index)
            elif response.varbinds:
                self.accept((index, oid), response.varbinds[0], next_row)
        return None

    async def row(self, columns: list[_Column], next_row: list[_Column]) -> Response | None:
        response = await self.get_next(*(oid for _, oid in columns))
        self.request_id = response.request_id
        status = response.error_status
        if status is ErrorStatus.NO_ERROR and len(response.varbinds) == len(columns):
            for column, vb in zip(columns, response.varbinds, strict=True):
                self.accept(column, vb, next_row)
            return None

        # A short batch cannot identify reliable successors; noSuchName and
        # tooBig can likewise mask valid successors in the other columns.
        if len(columns) > 1 and status in (
            ErrorStatus.NO_ERROR,
            ErrorStatus.NO_SUCH_NAME,
            ErrorStatus.TOO_BIG,
        ):
            return await self.singles(columns, next_row)
        if status is ErrorStatus.NO_SUCH_NAME:
            self.end_column(columns[0][1])
        elif status is not ErrorStatus.NO_ERROR:
            index = response.error_index
            caller_index = columns[index - 1][0] if 1 <= index <= len(columns) else 0
            return self.finish(status, caller_index)
        return None


async def emulate_v1_bulk(
    get_next: _GetNext,
    oids: tuple[OID, ...],
    *,
    non_repeaters: int,
    max_repetitions: int,
    bundle: MibBundle | None,
) -> Response:
    """Fetch non-repeaters once, then advance active columns in row order."""
    request = _BulkRequest(get_next, bundle)
    split = min(non_repeaters, len(oids))
    error = await request.singles(list(enumerate(oids[:split], 1)), [])
    if error is not None:
        return error

    columns = list(enumerate(oids[split:], split + 1))
    for _ in range(max_repetitions):
        if not columns:
            break
        next_row: list[_Column] = []
        error = await request.row(columns, next_row)
        if error is not None:
            return error
        columns = next_row
    return request.finish()
