"""Async SNMP manager client."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from types import TracebackType
from typing import TypeVar

from trishul_snmp.manager._v1_bulk import emulate_v1_bulk
from trishul_snmp.manager.operations import (
    build_request_varbinds,
    normalize_targets,
    response_from_pdu,
)
from trishul_snmp.manager.walk import iter_walk_subtree
from trishul_snmp.mib.bundle import MibBundle
from trishul_snmp.security.community import CommunityModel
from trishul_snmp.security.model import SecurityModel
from trishul_snmp.security.usm import UsmUser
from trishul_snmp.session import SnmpSession
from trishul_snmp.types import OID, Response, SnmpValueType, VarBind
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
        return await emulate_v1_bulk(
            self.get_next,
            oids,
            non_repeaters=non_repeaters,
            max_repetitions=max_repetitions,
            bundle=self._session.bundle,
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
