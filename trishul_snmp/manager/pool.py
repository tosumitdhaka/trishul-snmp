"""Async shared-socket SNMP client pool for fleet-scale multi-host polling."""

from __future__ import annotations

import asyncio
import math
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from types import TracebackType

from trishul_snmp.errors import EngineRecoveryReportError, RequestTimeoutError
from trishul_snmp.manager.operations import (
    build_request_varbinds,
    normalize_targets,
    response_from_pdu,
)
from trishul_snmp.manager.walk import iter_walk_subtree
from trishul_snmp.mib.bundle import MibBundle
from trishul_snmp.mib.render import enrich_varbinds
from trishul_snmp.security.usm import UsmModel, UsmUser
from trishul_snmp.security.usm_keys import _LocalizedKeyCache
from trishul_snmp.transport.pool import SharedUdpTransport
from trishul_snmp.types import (
    END_OF_MIB_VIEW_VALUE,
    OID,
    EndOfMibViewValue,
    ErrorStatus,
    Response,
    SnmpValueType,
    VarBind,
)
from trishul_snmp.wire.message import SNMP_V1_VERSION, SNMP_V2C_VERSION
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind


@dataclass(slots=True)
class _V3PeerState:
    model: UsmModel
    lock: asyncio.Lock
    discovered: bool = False


class SnmpClientPool:
    """Async SNMP client pool backed by O(1) shared unconnected UDP sockets.

    Reuses a single IPv4 UDP socket (plus a lazily opened IPv6 socket if any
    IPv6 target is polled) across arbitrary numbers of target hosts, ports,
    SNMP versions (v1, v2c, v3), and concurrent requests.
    """

    def __init__(
        self,
        *,
        timeout: float = 2.0,
        retries: int = 1,
        bundle: MibBundle | None = None,
        max_datagram_size: int = 65535,
        rcvbuf: int | None = None,
        sndbuf: int | None = None,
    ) -> None:
        if isinstance(timeout, bool) or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be > 0 and finite")
        if isinstance(retries, bool) or retries < 0:
            raise ValueError("retries cannot be negative")

        self._timeout = timeout
        self._retries = retries
        self._bundle = bundle
        self._transport = SharedUdpTransport(
            max_datagram_size=max_datagram_size,
            rcvbuf=rcvbuf,
            sndbuf=sndbuf,
        )
        self._ku_cache = _LocalizedKeyCache()
        self._v3_peers: dict[tuple[str, int, str, bytes], _V3PeerState] = {}

    @property
    def bundle(self) -> MibBundle | None:
        """Optional MIB bundle used for symbolic resolution and response enrichment."""
        return self._bundle

    @property
    def is_open(self) -> bool:
        """Whether the shared UDP pool transport is currently open."""
        return self._transport.is_open

    @property
    def socket_count(self) -> int:
        """Number of open UDP sockets backing this pool (1 IPv4, +1 IPv6 if used)."""
        return self._transport.socket_count

    async def __aenter__(self) -> SnmpClientPool:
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
        """Open the shared UDP transport."""
        await self._transport.open()

    async def close(self) -> None:
        """Close the shared UDP transport and clear cached peer state."""
        self._v3_peers.clear()
        self._ku_cache.clear()
        await self._transport.close()

    async def get(
        self,
        host: str,
        *targets: str | Sequence[int],
        port: int = 161,
        community: str | None = None,
        user: UsmUser | None = None,
        version: int | None = None,
        timeout: float | None = None,
        retries: int | None = None,
        context_name: bytes = b"",
    ) -> Response:
        """Perform an SNMP GET request against *host*."""
        oids = normalize_targets(targets, bundle=self._bundle)
        return await self._request_oids(
            host=host,
            port=port,
            pdu_type=PduType.GET,
            oids=oids,
            community=community,
            user=user,
            version=version,
            timeout=timeout,
            retries=retries,
            context_name=context_name,
        )

    async def get_next(
        self,
        host: str,
        *targets: str | Sequence[int],
        port: int = 161,
        community: str | None = None,
        user: UsmUser | None = None,
        version: int | None = None,
        timeout: float | None = None,
        retries: int | None = None,
        context_name: bytes = b"",
    ) -> Response:
        """Perform an SNMP GETNEXT request against *host*."""
        oids = normalize_targets(targets, bundle=self._bundle)
        return await self._request_oids(
            host=host,
            port=port,
            pdu_type=PduType.GET_NEXT,
            oids=oids,
            community=community,
            user=user,
            version=version,
            timeout=timeout,
            retries=retries,
            context_name=context_name,
        )

    async def get_bulk(
        self,
        host: str,
        *targets: str | Sequence[int],
        non_repeaters: int = 0,
        max_repetitions: int = 10,
        port: int = 161,
        community: str | None = None,
        user: UsmUser | None = None,
        version: int | None = None,
        timeout: float | None = None,
        retries: int | None = None,
        context_name: bytes = b"",
    ) -> Response:
        """Perform an SNMP GETBULK request against *host* (downgrades to GETNEXT for v1)."""
        if non_repeaters < 0:
            raise ValueError("non_repeaters cannot be negative")
        if max_repetitions < 0:
            raise ValueError("max_repetitions cannot be negative")
        effective_version = self._resolve_version(community=community, user=user, version=version)
        oids = normalize_targets(targets, bundle=self._bundle)
        if effective_version == 1:
            return await self._v1_get_bulk_oids(
                host=host,
                port=port,
                oids=oids,
                non_repeaters=non_repeaters,
                max_repetitions=max_repetitions,
                community=community or "",
                timeout=timeout,
                retries=retries,
            )
        return await self._request_oids(
            host=host,
            port=port,
            pdu_type=PduType.GET_BULK,
            oids=oids,
            error_status=non_repeaters,
            error_index=max_repetitions,
            community=community,
            user=user,
            version=effective_version,
            timeout=timeout,
            retries=retries,
            context_name=context_name,
        )

    async def set(
        self,
        host: str,
        *varbinds: tuple[str | Sequence[int], SnmpValueType],
        port: int = 161,
        community: str | None = None,
        user: UsmUser | None = None,
        version: int | None = None,
        timeout: float | None = None,
        retries: int | None = None,
        context_name: bytes = b"",
    ) -> Response:
        """Perform an SNMP SET request against *host*."""
        if not varbinds:
            raise ValueError("At least one (target, value) varbind is required")
        oids = normalize_targets(tuple(target for target, _ in varbinds), bundle=self._bundle)
        raw_varbinds = tuple(
            RawVarBind(oid=oid, value=value) for oid, (_, value) in zip(oids, varbinds, strict=True)
        )
        pdu = await self._send_raw(
            host=host,
            port=port,
            pdu_type=PduType.SET,
            raw_varbinds=raw_varbinds,
            community=community,
            user=user,
            version=version,
            timeout=timeout,
            retries=retries,
            context_name=context_name,
        )
        return response_from_pdu(pdu, bundle=self._bundle)

    async def iter_walk(
        self,
        host: str,
        root: str | Sequence[int],
        *,
        bulk: bool = True,
        max_repetitions: int = 10,
        port: int = 161,
        community: str | None = None,
        user: UsmUser | None = None,
        version: int | None = None,
        timeout: float | None = None,
        retries: int | None = None,
        context_name: bytes = b"",
    ) -> AsyncIterator[VarBind]:
        """Stream varbinds in a subtree rooted at *root* from *host*."""
        effective_version = self._resolve_version(community=community, user=user, version=version)
        root_oid = normalize_targets((root,), bundle=self._bundle)[0]
        use_bulk = bulk and effective_version != 1

        if use_bulk:

            async def _walk_bulk(current: OID, *, max_repetitions: int) -> Response:
                return await self._request_oids(
                    host=host,
                    port=port,
                    pdu_type=PduType.GET_BULK,
                    oids=(current,),
                    error_status=0,
                    error_index=max_repetitions,
                    community=community,
                    user=user,
                    version=effective_version,
                    timeout=timeout,
                    retries=retries,
                    context_name=context_name,
                )

            async for varbind in iter_walk_subtree(
                _walk_bulk,
                root_oid,
                bulk=True,
                max_repetitions=max_repetitions,
            ):
                yield varbind
        else:

            async def _walk_next(current: OID) -> Response:
                return await self._request_oids(
                    host=host,
                    port=port,
                    pdu_type=PduType.GET_NEXT,
                    oids=(current,),
                    community=community,
                    user=user,
                    version=effective_version,
                    timeout=timeout,
                    retries=retries,
                    context_name=context_name,
                )

            async for varbind in iter_walk_subtree(
                _walk_next,
                root_oid,
                bulk=False,
                max_repetitions=max_repetitions,
                v1=(effective_version == 1),
            ):
                yield varbind

    def iter_bulkwalk(
        self,
        host: str,
        root: str | Sequence[int],
        *,
        max_repetitions: int = 10,
        port: int = 161,
        community: str | None = None,
        user: UsmUser | None = None,
        version: int | None = None,
        timeout: float | None = None,
        retries: int | None = None,
        context_name: bytes = b"",
    ) -> AsyncIterator[VarBind]:
        """Stream varbinds in a subtree rooted at *root* using GETBULK (GETNEXT on v1)."""
        return self.iter_walk(
            host,
            root,
            bulk=True,
            max_repetitions=max_repetitions,
            port=port,
            community=community,
            user=user,
            version=version,
            timeout=timeout,
            retries=retries,
            context_name=context_name,
        )

    async def walk(
        self,
        host: str,
        root: str | Sequence[int],
        *,
        bulk: bool = True,
        max_repetitions: int = 10,
        port: int = 161,
        community: str | None = None,
        user: UsmUser | None = None,
        version: int | None = None,
        timeout: float | None = None,
        retries: int | None = None,
        context_name: bytes = b"",
    ) -> tuple[VarBind, ...]:
        """Walk a subtree rooted at *root* from *host*."""
        return tuple(
            [
                varbind
                async for varbind in self.iter_walk(
                    host,
                    root,
                    bulk=bulk,
                    max_repetitions=max_repetitions,
                    port=port,
                    community=community,
                    user=user,
                    version=version,
                    timeout=timeout,
                    retries=retries,
                    context_name=context_name,
                )
            ]
        )

    async def bulkwalk(
        self,
        host: str,
        root: str | Sequence[int],
        *,
        max_repetitions: int = 10,
        port: int = 161,
        community: str | None = None,
        user: UsmUser | None = None,
        version: int | None = None,
        timeout: float | None = None,
        retries: int | None = None,
        context_name: bytes = b"",
    ) -> tuple[VarBind, ...]:
        """Walk a subtree rooted at *root* using GETBULK (GETNEXT on v1)."""
        return await self.walk(
            host,
            root,
            bulk=True,
            max_repetitions=max_repetitions,
            port=port,
            community=community,
            user=user,
            version=version,
            timeout=timeout,
            retries=retries,
            context_name=context_name,
        )

    @staticmethod
    def _resolve_version(
        *,
        community: str | None,
        user: UsmUser | None,
        version: int | None,
    ) -> int:
        if user is not None:
            if community is not None:
                raise ValueError("Specify either community or user, not both")
            if version is not None and version != 3:
                raise ValueError("SNMPv3 user requires version=3")
            return 3
        if community is None:
            raise ValueError("Either community or user must be provided")
        effective = 2 if version is None else version
        if effective not in (1, 2):
            raise ValueError("version must be 1 or 2 when using community authentication")
        return effective

    def _get_v3_peer_state(
        self,
        *,
        host: str,
        port: int,
        user: UsmUser,
        context_name: bytes,
    ) -> _V3PeerState:
        key = (host, port, user.username, context_name)
        state = self._v3_peers.get(key)
        if state is None or state.model.user != user or state.model.context_name != context_name:
            state = _V3PeerState(
                model=UsmModel(user=user, context_name=context_name, ku_cache=self._ku_cache),
                lock=asyncio.Lock(),
            )
            self._v3_peers[key] = state
        return state

    async def _send_v3_with_recovery(
        self,
        *,
        host: str,
        port: int,
        user: UsmUser,
        context_name: bytes,
        pdu_type: PduType,
        raw_varbinds: tuple[RawVarBind, ...],
        error_status: int,
        error_index: int,
        timeout: float,
        retries: int,
    ) -> Pdu:
        state = self._get_v3_peer_state(
            host=host,
            port=port,
            user=user,
            context_name=context_name,
        )
        if not state.discovered:
            async with state.lock:
                if not state.discovered:
                    await self._transport.discover_v3_engine(
                        host=host,
                        port=port,
                        model=state.model,
                        timeout=timeout,
                        retries=retries,
                    )
                    state.discovered = True

        epoch = state.model.engine_recovery_epoch
        try:
            return await self._transport.send_v3_pdu(
                host=host,
                port=port,
                model=state.model,
                pdu_type=pdu_type,
                varbinds=raw_varbinds,
                error_status=error_status,
                error_index=error_index,
                timeout=timeout,
                retries=retries,
            )
        except (RequestTimeoutError, EngineRecoveryReportError):
            async with state.lock:
                recovered_epoch = state.model.engine_recovery_epoch
                consumed = False
                if state.model.engine_recovery_needed:
                    state.model.clear_engine_recovery()
                    consumed = True
                if not (recovered_epoch > epoch or consumed):
                    raise
                try:
                    return await self._transport.send_v3_pdu(
                        host=host,
                        port=port,
                        model=state.model,
                        pdu_type=pdu_type,
                        varbinds=raw_varbinds,
                        error_status=error_status,
                        error_index=error_index,
                        timeout=timeout,
                        retries=retries,
                    )
                except EngineRecoveryReportError:
                    state.model.clear_engine_recovery()
                    raise

    async def _send_raw(
        self,
        *,
        host: str,
        port: int,
        pdu_type: PduType,
        raw_varbinds: tuple[RawVarBind, ...],
        error_status: int = 0,
        error_index: int = 0,
        community: str | None = None,
        user: UsmUser | None = None,
        version: int | None = None,
        timeout: float | None = None,
        retries: int | None = None,
        context_name: bytes = b"",
    ) -> Pdu:
        effective_version = self._resolve_version(community=community, user=user, version=version)
        eff_timeout = self._timeout if timeout is None else timeout
        eff_retries = self._retries if retries is None else retries

        if effective_version == 3:
            assert user is not None  # noqa: S101 - guaranteed by _resolve_version
            return await self._send_v3_with_recovery(
                host=host,
                port=port,
                user=user,
                context_name=context_name,
                pdu_type=pdu_type,
                raw_varbinds=raw_varbinds,
                error_status=error_status,
                error_index=error_index,
                timeout=eff_timeout,
                retries=eff_retries,
            )

        assert community is not None  # noqa: S101 - guaranteed by _resolve_version
        wire_version = SNMP_V1_VERSION if effective_version == 1 else SNMP_V2C_VERSION
        return await self._transport.send_community_pdu(
            host=host,
            port=port,
            version=wire_version,
            community=community,
            pdu_type=pdu_type,
            varbinds=raw_varbinds,
            error_status=error_status,
            error_index=error_index,
            timeout=eff_timeout,
            retries=eff_retries,
        )

    async def _request_oids(
        self,
        *,
        host: str,
        port: int,
        pdu_type: PduType,
        oids: tuple[OID, ...],
        error_status: int = 0,
        error_index: int = 0,
        community: str | None = None,
        user: UsmUser | None = None,
        version: int | None = None,
        timeout: float | None = None,
        retries: int | None = None,
        context_name: bytes = b"",
    ) -> Response:
        raw_varbinds = build_request_varbinds(oids)
        pdu = await self._send_raw(
            host=host,
            port=port,
            pdu_type=pdu_type,
            raw_varbinds=raw_varbinds,
            error_status=error_status,
            error_index=error_index,
            community=community,
            user=user,
            version=version,
            timeout=timeout,
            retries=retries,
            context_name=context_name,
        )
        return response_from_pdu(pdu, bundle=self._bundle)

    def _synthetic_eomv(self, oid: OID) -> VarBind:
        return enrich_varbinds(
            self._bundle,
            (VarBind(oid=oid, value=END_OF_MIB_VIEW_VALUE),),
        )[0]

    async def _v1_get_bulk_oids(
        self,
        *,
        host: str,
        port: int,
        oids: tuple[OID, ...],
        non_repeaters: int,
        max_repetitions: int,
        community: str,
        timeout: float | None,
        retries: int | None,
    ) -> Response:
        split = min(non_repeaters, len(oids))
        collected: list[VarBind] = []
        last_request_id = 0

        for target_idx, oid in enumerate(oids[:split]):
            resp = await self._request_oids(
                host=host,
                port=port,
                pdu_type=PduType.GET_NEXT,
                oids=(oid,),
                community=community,
                version=1,
                timeout=timeout,
                retries=retries,
            )
            last_request_id = resp.request_id
            if resp.error_status is not ErrorStatus.NO_ERROR:
                if resp.error_status is ErrorStatus.NO_SUCH_NAME:
                    collected.append(self._synthetic_eomv(oid))
                    continue
                return Response(
                    request_id=last_request_id,
                    error_status=resp.error_status,
                    error_index=target_idx + 1,
                    varbinds=tuple(collected),
                )
            if resp.varbinds:
                vb = resp.varbinds[0]
                if not isinstance(vb.value, EndOfMibViewValue) and vb.oid <= oid:
                    collected.append(self._synthetic_eomv(oid))
                else:
                    collected.append(vb)

        current: list[OID | None] = list(oids[split:])
        for _ in range(max_repetitions):
            active = [(idx, col_oid) for idx, col_oid in enumerate(current) if col_oid is not None]
            if not active:
                break
            resp = await self._request_oids(
                host=host,
                port=port,
                pdu_type=PduType.GET_NEXT,
                oids=tuple(col_oid for _, col_oid in active),
                community=community,
                version=1,
                timeout=timeout,
                retries=retries,
            )
            last_request_id = resp.request_id
            if resp.error_status is ErrorStatus.NO_ERROR and len(resp.varbinds) == len(active):
                for (col_idx, col_oid), vb in zip(active, resp.varbinds, strict=True):
                    if isinstance(vb.value, EndOfMibViewValue):
                        collected.append(vb)
                        current[col_idx] = None
                    elif vb.oid <= col_oid:
                        collected.append(self._synthetic_eomv(col_oid))
                        current[col_idx] = None
                    else:
                        collected.append(vb)
                        current[col_idx] = vb.oid
                continue

            if resp.error_status is ErrorStatus.NO_SUCH_NAME and len(active) == 1:
                col_idx, col_oid = active[0]
                collected.append(self._synthetic_eomv(col_oid))
                current[col_idx] = None
                continue

            return Response(
                request_id=last_request_id,
                error_status=resp.error_status,
                error_index=resp.error_index,
                varbinds=tuple(collected),
            )

        return Response(
            request_id=last_request_id,
            error_status=ErrorStatus.NO_ERROR,
            error_index=0,
            varbinds=tuple(collected),
        )
