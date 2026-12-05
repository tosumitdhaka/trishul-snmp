"""Async SNMP manager client."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from types import TracebackType
from typing import TypeVar

from trishul_snmp.manager.operations import (
    build_request_varbinds,
    normalize_targets,
    response_from_pdu,
)
from trishul_snmp.manager.walk import iter_walk_subtree
from trishul_snmp.mib.bundle import MibBundle
from trishul_snmp.mib.render import enrich_varbinds
from trishul_snmp.security.community import CommunityModel
from trishul_snmp.security.model import SecurityModel
from trishul_snmp.security.usm import UsmUser
from trishul_snmp.session import SnmpSession
from trishul_snmp.types import (
    END_OF_MIB_VIEW_VALUE,
    OID,
    EndOfMibViewValue,
    ErrorStatus,
    Response,
    SnmpValueType,
    VarBind,
)
from trishul_snmp.wire.pdu import PduType, RawVarBind

_TManager = TypeVar("_TManager", bound="SnmpManager")


class SnmpManager:
    """Async SNMP manager. Subclass for version-specific constructors."""

    def __init__(
        self,
        *,
        host: str,
        security: SecurityModel,
        port: int = 161,
        timeout: float = 2.0,
        retries: int = 1,
        bundle: MibBundle | None = None,
        max_datagram_size: int = 65535,
    ) -> None:
        self._session = SnmpSession(
            host=host,
            port=port,
            security=security,
            timeout=timeout,
            retries=retries,
            bundle=bundle,
            max_datagram_size=max_datagram_size,
        )

    async def __aenter__(self: _TManager) -> _TManager:
        await self.open()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        del exc_type, exc, tb
        await self.close()

    async def open(self) -> None:
        """Open the UDP transport."""
        await self._session.open()

    async def close(self) -> None:
        """Close the UDP transport."""
        await self._session.close()

    async def get(self, *targets: str | Sequence[int]) -> Response:
        """Perform an SNMP GET request."""
        return await self._request(PduType.GET, targets)

    async def get_next(self, *targets: str | Sequence[int]) -> Response:
        """Perform an SNMP GETNEXT request."""
        return await self._request(PduType.GET_NEXT, targets)

    async def set(
        self,
        *varbinds: tuple[str | Sequence[int], SnmpValueType],
    ) -> Response:
        """Perform an SNMP SET request with one or more ``(target, value)`` pairs."""
        if not varbinds:
            raise ValueError("At least one (target, value) varbind is required")
        oids = normalize_targets(
            tuple(target for target, _ in varbinds),
            bundle=self._session.bundle,
        )
        raw_varbinds = tuple(
            RawVarBind(oid=oid, value=value) for oid, (_, value) in zip(oids, varbinds, strict=True)
        )
        pdu = await self._session.send_with_engine_recovery(
            PduType.SET,
            raw_varbinds,
        )
        return response_from_pdu(pdu, bundle=self._session.bundle)

    async def get_bulk(
        self,
        *targets: str | Sequence[int],
        non_repeaters: int = 0,
        max_repetitions: int = 10,
    ) -> Response:
        """Perform an SNMP GETBULK request."""
        if non_repeaters < 0:
            raise ValueError("non_repeaters cannot be negative")
        if max_repetitions < 0:
            raise ValueError("max_repetitions cannot be negative")
        return await self._request(
            PduType.GET_BULK,
            targets,
            error_status=non_repeaters,
            error_index=max_repetitions,
        )

    async def iter_walk(
        self,
        root: str | Sequence[int],
        *,
        bulk: bool = True,
        max_repetitions: int = 10,
    ) -> AsyncIterator[VarBind]:
        """Stream varbinds in a subtree rooted at *root*."""
        root_oid = normalize_targets((root,), bundle=self._session.bundle)[0]
        request_fn = self._walk_bulk_request if bulk else self._walk_next_request
        async for varbind in iter_walk_subtree(
            request_fn,
            root_oid,
            bulk=bulk,
            max_repetitions=max_repetitions,
        ):
            yield varbind

    async def iter_bulkwalk(
        self,
        root: str | Sequence[int],
        *,
        max_repetitions: int = 10,
    ) -> AsyncIterator[VarBind]:
        """Stream varbinds in a subtree using GETBULK requests."""
        async for varbind in self.iter_walk(
            root,
            bulk=True,
            max_repetitions=max_repetitions,
        ):
            yield varbind

    async def walk(
        self,
        root: str | Sequence[int],
        *,
        bulk: bool = True,
        max_repetitions: int = 10,
    ) -> tuple[VarBind, ...]:
        """Walk a subtree rooted at *root*."""
        return tuple(
            [
                varbind
                async for varbind in self.iter_walk(
                    root,
                    bulk=bulk,
                    max_repetitions=max_repetitions,
                )
            ]
        )

    async def bulkwalk(
        self,
        root: str | Sequence[int],
        *,
        max_repetitions: int = 10,
    ) -> tuple[VarBind, ...]:
        """Walk a subtree using GETBULK requests."""
        return await self.walk(root, bulk=True, max_repetitions=max_repetitions)

    async def _walk_next_request(self, current: OID) -> Response:
        return await self._request_oids(PduType.GET_NEXT, (current,))

    async def _walk_bulk_request(self, current: OID, *, max_repetitions: int) -> Response:
        return await self._request_oids(
            PduType.GET_BULK,
            (current,),
            error_status=0,
            error_index=max_repetitions,
        )

    async def _request_oids(
        self,
        pdu_type: PduType,
        oids: tuple[OID, ...],
        *,
        error_status: int = 0,
        error_index: int = 0,
    ) -> Response:
        raw_varbinds = build_request_varbinds(oids)
        pdu = await self._session.send_with_engine_recovery(
            pdu_type,
            raw_varbinds,
            error_status=error_status,
            error_index=error_index,
        )
        return response_from_pdu(pdu, bundle=self._session.bundle)

    async def _request(
        self,
        pdu_type: PduType,
        targets: tuple[str | Sequence[int], ...],
        *,
        error_status: int = 0,
        error_index: int = 0,
    ) -> Response:
        oids = normalize_targets(targets, bundle=self._session.bundle)
        return await self._request_oids(
            pdu_type,
            oids,
            error_status=error_status,
            error_index=error_index,
        )


class V2cManager(SnmpManager):
    """Async SNMPv2c manager client."""

    def __init__(
        self,
        *,
        host: str,
        community: str,
        port: int = 161,
        timeout: float = 2.0,
        retries: int = 1,
        bundle: MibBundle | None = None,
        max_datagram_size: int = 65535,
    ) -> None:
        super().__init__(
            host=host,
            security=CommunityModel(community),
            port=port,
            timeout=timeout,
            retries=retries,
            bundle=bundle,
            max_datagram_size=max_datagram_size,
        )


class V1Manager(SnmpManager):
    """Async SNMPv1 manager client.

    Community-based like :class:`V2cManager`, but wraps requests as SNMPv1
    (version 0) messages. SNMPv1 has no GETBULK PDU (RFC 1157), so
    :meth:`get_bulk`, :meth:`bulkwalk`, and :meth:`iter_bulkwalk` transparently
    downgrade to GETNEXT loops with equivalent results, and :meth:`walk` /
    :meth:`iter_walk` always use the GETNEXT walk machinery.
    """

    def __init__(
        self,
        *,
        host: str,
        community: str,
        port: int = 161,
        timeout: float = 2.0,
        retries: int = 1,
        bundle: MibBundle | None = None,
        max_datagram_size: int = 65535,
    ) -> None:
        super().__init__(
            host=host,
            security=CommunityModel(community, version=0),
            port=port,
            timeout=timeout,
            retries=retries,
            bundle=bundle,
            max_datagram_size=max_datagram_size,
        )

    def _synthetic_eomv(self, oid: OID) -> VarBind:
        return enrich_varbinds(
            self._session.bundle,
            (VarBind(oid=oid, value=END_OF_MIB_VIEW_VALUE),),
        )[0]

    async def _v1_bulk_non_repeaters(
        self,
        oids: tuple[OID, ...],
        collected: list[VarBind],
    ) -> tuple[int, Response | None]:
        last_request_id = 0
        for target_idx, oid in enumerate(oids):
            response = await self.get_next(oid)
            last_request_id = response.request_id
            if response.error_status is not ErrorStatus.NO_ERROR:
                if response.error_status is ErrorStatus.NO_SUCH_NAME:
                    collected.append(self._synthetic_eomv(oid))
                    continue
                return last_request_id, Response(
                    request_id=last_request_id,
                    error_status=response.error_status,
                    error_index=target_idx + 1,
                    varbinds=tuple(collected),
                )
            if not response.varbinds:
                continue
            varbind = response.varbinds[0]
            if not isinstance(varbind.value, EndOfMibViewValue) and varbind.oid <= oid:
                collected.append(self._synthetic_eomv(oid))
                continue
            collected.append(varbind)
        return last_request_id, None

    async def _v1_bulk_fallback_columns(
        self,
        active: list[tuple[int, OID]],
        current: list[OID | None],
        collected: list[VarBind],
        *,
        split: int,
        last_request_id: int,
    ) -> tuple[int, Response | None]:
        for col_idx, col_oid in active:
            single = await self.get_next(col_oid)
            last_request_id = single.request_id
            if single.error_status is not ErrorStatus.NO_ERROR:
                if single.error_status is ErrorStatus.NO_SUCH_NAME:
                    collected.append(self._synthetic_eomv(col_oid))
                    current[col_idx] = None
                    continue
                return last_request_id, Response(
                    request_id=last_request_id,
                    error_status=single.error_status,
                    error_index=split + col_idx + 1,
                    varbinds=tuple(collected),
                )
            if not single.varbinds:
                current[col_idx] = None
                continue
            varbind = single.varbinds[0]
            if isinstance(varbind.value, EndOfMibViewValue):
                collected.append(varbind)
                current[col_idx] = None
            elif varbind.oid <= col_oid:
                collected.append(self._synthetic_eomv(col_oid))
                current[col_idx] = None
            else:
                collected.append(varbind)
                current[col_idx] = varbind.oid
        return last_request_id, None

    async def get_bulk(
        self,
        *targets: str | Sequence[int],
        non_repeaters: int = 0,
        max_repetitions: int = 10,
    ) -> Response:
        """Perform a GETBULK-equivalent request using GETNEXT loops."""
        if non_repeaters < 0:
            raise ValueError("non_repeaters cannot be negative")
        if max_repetitions < 0:
            raise ValueError("max_repetitions cannot be negative")

        oids = normalize_targets(targets, bundle=self._session.bundle)
        split = min(non_repeaters, len(oids))
        collected: list[VarBind] = []

        last_request_id, err = await self._v1_bulk_non_repeaters(oids[:split], collected)
        if err is not None:
            return err

        current: list[OID | None] = list(oids[split:])
        for _ in range(max_repetitions):
            active = [
                (col_idx, col_oid) for col_idx, col_oid in enumerate(current) if col_oid is not None
            ]
            if not active:
                break

            response = await self.get_next(*(col_oid for _, col_oid in active))
            last_request_id = response.request_id

            if response.error_status is ErrorStatus.NO_ERROR and len(response.varbinds) == len(
                active
            ):
                for (col_idx, col_oid), varbind in zip(active, response.varbinds, strict=True):
                    if isinstance(varbind.value, EndOfMibViewValue):
                        collected.append(varbind)
                        current[col_idx] = None
                    elif varbind.oid <= col_oid:
                        collected.append(self._synthetic_eomv(col_oid))
                        current[col_idx] = None
                    else:
                        collected.append(varbind)
                        current[col_idx] = varbind.oid
                continue

            if response.error_status not in (ErrorStatus.NO_ERROR, ErrorStatus.NO_SUCH_NAME) and (
                not (response.error_status is ErrorStatus.TOO_BIG and len(active) > 1)
            ):
                if 1 <= response.error_index <= len(active):
                    caller_index = split + active[response.error_index - 1][0] + 1
                else:
                    caller_index = 0
                return Response(
                    request_id=last_request_id,
                    error_status=response.error_status,
                    error_index=caller_index,
                    varbinds=tuple(collected),
                )

            if len(active) == 1:
                col_idx, col_oid = active[0]
                if response.error_status is ErrorStatus.NO_SUCH_NAME:
                    collected.append(self._synthetic_eomv(col_oid))
                current[col_idx] = None
                continue

            last_request_id, err = await self._v1_bulk_fallback_columns(
                active,
                current,
                collected,
                split=split,
                last_request_id=last_request_id,
            )
            if err is not None:
                return err

        return Response(
            request_id=last_request_id,
            error_status=ErrorStatus.NO_ERROR,
            error_index=0,
            varbinds=tuple(collected),
        )

    async def iter_walk(
        self,
        root: str | Sequence[int],
        *,
        bulk: bool = True,
        max_repetitions: int = 10,
    ) -> AsyncIterator[VarBind]:
        """Stream varbinds in a subtree rooted at *root* using GETNEXT requests."""
        del bulk
        root_oid = normalize_targets((root,), bundle=self._session.bundle)[0]
        async for varbind in iter_walk_subtree(
            self._walk_next_request,
            root_oid,
            bulk=False,
            max_repetitions=max_repetitions,
            v1=True,
        ):
            yield varbind

    async def iter_bulkwalk(
        self,
        root: str | Sequence[int],
        *,
        max_repetitions: int = 10,
    ) -> AsyncIterator[VarBind]:
        """Stream varbinds in a subtree using GETNEXT requests."""
        async for varbind in self.iter_walk(root, max_repetitions=max_repetitions):
            yield varbind

    async def walk(
        self,
        root: str | Sequence[int],
        *,
        bulk: bool = True,
        max_repetitions: int = 10,
    ) -> tuple[VarBind, ...]:
        """Walk a subtree rooted at *root* using GETNEXT requests."""
        return tuple(
            [
                varbind
                async for varbind in self.iter_walk(
                    root,
                    bulk=bulk,
                    max_repetitions=max_repetitions,
                )
            ]
        )

    async def bulkwalk(
        self,
        root: str | Sequence[int],
        *,
        max_repetitions: int = 10,
    ) -> tuple[VarBind, ...]:
        """Walk a subtree using GETNEXT requests."""
        return await self.walk(root, max_repetitions=max_repetitions)


class V3Manager(SnmpManager):
    """Async SNMPv3 USM manager client."""

    def __init__(
        self,
        *,
        host: str,
        user: UsmUser,
        port: int = 161,
        timeout: float = 2.0,
        retries: int = 1,
        bundle: MibBundle | None = None,
        max_datagram_size: int = 65535,
        context_name: bytes = b"",
    ) -> None:
        from trishul_snmp.security.usm import UsmModel

        super().__init__(
            host=host,
            security=UsmModel(user=user, context_name=context_name),
            port=port,
            timeout=timeout,
            retries=retries,
            bundle=bundle,
            max_datagram_size=max_datagram_size,
        )
