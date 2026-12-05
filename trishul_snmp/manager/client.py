"""Async SNMP manager client."""

from __future__ import annotations

from collections.abc import Sequence
from types import TracebackType
from typing import TypeVar

from trishul_snmp.manager.operations import (
    build_request_varbinds,
    normalize_targets,
    response_from_pdu,
)
from trishul_snmp.manager.walk import walk_subtree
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
    VarBind,
)
from trishul_snmp.wire.pdu import PduType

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

    async def walk(
        self,
        root: str | Sequence[int],
        *,
        bulk: bool = True,
        max_repetitions: int = 10,
    ) -> tuple[VarBind, ...]:
        """Walk a subtree rooted at *root*."""
        root_oid = normalize_targets((root,), bundle=self._session.bundle)[0]
        if bulk:
            return await walk_subtree(
                self._walk_bulk_request,
                root_oid,
                bulk=True,
                max_repetitions=max_repetitions,
            )
        return await walk_subtree(
            self._walk_next_request,
            root_oid,
            bulk=False,
            max_repetitions=max_repetitions,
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
        return await self.get_next(current)

    async def _walk_bulk_request(self, current: OID, *, max_repetitions: int) -> Response:
        return await self.get_bulk(current, non_repeaters=0, max_repetitions=max_repetitions)

    async def _request(
        self,
        pdu_type: PduType,
        targets: tuple[str | Sequence[int], ...],
        *,
        error_status: int = 0,
        error_index: int = 0,
    ) -> Response:
        oids = normalize_targets(targets, bundle=self._session.bundle)
        raw_varbinds = build_request_varbinds(oids)
        pdu = await self._session.send_with_engine_recovery(
            pdu_type,
            raw_varbinds,
            error_status=error_status,
            error_index=error_index,
        )
        return response_from_pdu(pdu, bundle=self._session.bundle)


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
    :meth:`get_bulk` and :meth:`bulkwalk` transparently downgrade to GETNEXT
    loops with equivalent results, and :meth:`walk` always uses the GETNEXT
    walk machinery.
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

    async def get_bulk(
        self,
        *targets: str | Sequence[int],
        non_repeaters: int = 0,
        max_repetitions: int = 10,
    ) -> Response:
        """Perform a GETBULK-equivalent request using GETNEXT loops.

        SNMPv1 has no GETBULK PDU, so this downgrades to batched multi-OID
        GETNEXT requests shaped to RFC 3416 GETBULK response semantics: each
        of the first *non_repeaters* targets yields a single successor ahead
        of the repeater rows, and the remaining active repeater columns are
        batched per row (falling back to per-column GETNEXT on ``noSuchName``
        or ``tooBig``) up to *max_repetitions* rows. A ``noSuchName`` response is reported as
        an enriched ``endOfMibView`` slot and stops that column's repetitions,
        while any other error-status aborts the request with ``error_index``
        mapped to the 1-based caller target index.
        """
        if non_repeaters < 0:
            raise ValueError("non_repeaters cannot be negative")
        if max_repetitions < 0:
            raise ValueError("max_repetitions cannot be negative")

        oids = normalize_targets(targets, bundle=self._session.bundle)
        split = min(non_repeaters, len(oids))
        collected: list[VarBind] = []
        last_request_id = 0

        def synthetic_eomv(oid: OID) -> VarBind:
            return enrich_varbinds(
                self._session.bundle,
                (VarBind(oid=oid, value=END_OF_MIB_VIEW_VALUE),),
            )[0]

        def error_response(response: Response, *, caller_index: int) -> Response:
            return Response(
                request_id=last_request_id,
                error_status=response.error_status,
                error_index=caller_index,
                varbinds=tuple(collected),
            )

        # Non-repeaters: a single successor each, ahead of the repeater rows.
        for target_idx, oid in enumerate(oids[:split]):
            response = await self.get_next(oid)
            last_request_id = response.request_id
            if response.error_status is not ErrorStatus.NO_ERROR:
                if response.error_status is ErrorStatus.NO_SUCH_NAME:
                    collected.append(synthetic_eomv(oid))
                    continue
                return error_response(response, caller_index=target_idx + 1)
            if not response.varbinds:
                continue
            varbind = response.varbinds[0]
            if not isinstance(varbind.value, EndOfMibViewValue) and varbind.oid <= oid:
                collected.append(synthetic_eomv(oid))
                continue
            collected.append(varbind)

        # Repeaters: batch active columns into multi-OID GETNEXT per row.
        current: list[OID | None] = [target for target in oids[split:]]
        for _ in range(max_repetitions):
            active = [
                (col_idx, col_oid) for col_idx, col_oid in enumerate(current) if col_oid is not None
            ]
            if not active:
                break

            batch_oids = tuple(col_oid for _, col_oid in active)
            response = await self.get_next(*batch_oids)
            last_request_id = response.request_id

            if response.error_status is ErrorStatus.NO_ERROR and len(response.varbinds) == len(
                active
            ):
                for (col_idx, col_oid), varbind in zip(active, response.varbinds, strict=True):
                    if isinstance(varbind.value, EndOfMibViewValue):
                        collected.append(varbind)
                        current[col_idx] = None
                    elif varbind.oid <= col_oid:
                        collected.append(synthetic_eomv(col_oid))
                        current[col_idx] = None
                    else:
                        collected.append(varbind)
                        current[col_idx] = varbind.oid
                continue

            if response.error_status not in (ErrorStatus.NO_ERROR, ErrorStatus.NO_SUCH_NAME) and (
                not (response.error_status is ErrorStatus.TOO_BIG and len(active) > 1)
            ):
                if 1 <= response.error_index <= len(active):
                    failed_col_idx = active[response.error_index - 1][0]
                    caller_index = split + failed_col_idx + 1
                else:
                    caller_index = 0
                return error_response(response, caller_index=caller_index)

            # Single active column hit noSuchName or returned no varbinds: no need to re-query.
            if len(active) == 1:
                col_idx, col_oid = active[0]
                if response.error_status is ErrorStatus.NO_SUCH_NAME:
                    collected.append(synthetic_eomv(col_oid))
                current[col_idx] = None
                continue

            # Multi-column noSuchName (or short varbind list): fall back per column.
            for col_idx, col_oid in active:
                single = await self.get_next(col_oid)
                last_request_id = single.request_id
                if single.error_status is not ErrorStatus.NO_ERROR:
                    if single.error_status is ErrorStatus.NO_SUCH_NAME:
                        collected.append(synthetic_eomv(col_oid))
                        current[col_idx] = None
                        continue
                    return error_response(single, caller_index=split + col_idx + 1)
                if not single.varbinds:
                    current[col_idx] = None
                    continue
                varbind = single.varbinds[0]
                if isinstance(varbind.value, EndOfMibViewValue):
                    collected.append(varbind)
                    current[col_idx] = None
                elif varbind.oid <= col_oid:
                    collected.append(synthetic_eomv(col_oid))
                    current[col_idx] = None
                else:
                    collected.append(varbind)
                    current[col_idx] = varbind.oid

        return Response(
            request_id=last_request_id,
            error_status=ErrorStatus.NO_ERROR,
            error_index=0,
            varbinds=tuple(collected),
        )

    async def walk(
        self,
        root: str | Sequence[int],
        *,
        bulk: bool = True,
        max_repetitions: int = 10,
    ) -> tuple[VarBind, ...]:
        """Walk a subtree rooted at *root* using GETNEXT requests.

        SNMPv1 has no GETBULK PDU, so the walk always uses the GETNEXT
        machinery; *bulk* and *max_repetitions* are accepted for interface
        compatibility with :class:`V2cManager` but ignored.
        """
        del bulk
        root_oid = normalize_targets((root,), bundle=self._session.bundle)[0]
        return await walk_subtree(
            self._walk_next_request,
            root_oid,
            bulk=False,
            max_repetitions=max_repetitions,
            v1=True,
        )

    async def bulkwalk(
        self,
        root: str | Sequence[int],
        *,
        max_repetitions: int = 10,
    ) -> tuple[VarBind, ...]:
        """Walk a subtree using GETNEXT requests.

        SNMPv1 has no GETBULK PDU, so this downgrades to the GETNEXT walk
        machinery with equivalent results.
        """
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
