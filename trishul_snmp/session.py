"""SnmpSession — shared transport, dispatcher, lock, and optional MIB bundle."""

from __future__ import annotations

import asyncio
from types import TracebackType

from trishul_snmp.errors import EngineRecoveryReportError, RequestTimeoutError
from trishul_snmp.mib.bundle import MibBundle
from trishul_snmp.security.model import SecurityModel
from trishul_snmp.transport.dispatcher import RequestDispatcher
from trishul_snmp.transport.udp import UdpClient
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind


class SnmpSession:
    """Owns the UdpClient, RequestDispatcher, asyncio.Lock, and optional MibBundle."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        security: SecurityModel,
        timeout: float,
        retries: int,
        bundle: MibBundle | None,
        max_datagram_size: int,
    ) -> None:
        self.bundle = bundle
        self._security = security
        self._client = UdpClient(host, port, max_datagram_size=max_datagram_size)
        self._dispatcher = RequestDispatcher(
            self._client,
            security=security,
            timeout=timeout,
            retries=retries,
        )
        self._lock = asyncio.Lock()
        self._opened = False

    async def __aenter__(self) -> SnmpSession:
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

    async def open(self, *, skip_prepare: bool = False) -> None:
        async with self._lock:
            if self._opened and self._client.is_open:
                return
            self._opened = False
            await self._client.open()
            try:
                if not skip_prepare and hasattr(self._security, "prepare"):
                    await self._security.prepare(self._dispatcher)
            except BaseException:
                await self._client.close()
                raise
            self._opened = True

    async def close(self) -> None:
        async with self._lock:
            self._opened = False
            await self._client.close()

    @property
    def dispatcher(self) -> RequestDispatcher:
        return self._dispatcher

    @property
    def lock(self) -> asyncio.Lock:
        return self._lock

    @property
    def engine_recovery_epoch(self) -> int:
        """Monotonic USM engine-recovery epoch (0 for non-USM security models)."""
        from trishul_snmp.security.usm import UsmModel

        security = self._security
        if isinstance(security, UsmModel):
            return security.engine_recovery_epoch
        return 0

    def consume_engine_recovery(self) -> bool:
        """Return True once when the USM model requests a post-REPORT retry.

        A ``usmStatsNotInTimeWindows`` REPORT makes the model adopt the peer's
        authoritative engine state carried in the report and raises
        :class:`EngineRecoveryReportError` from the dispatcher (previously the
        report was swallowed and the pending request ended in a timeout).  The
        manager and notifier consult this flag and re-issue the request once.
        """
        from trishul_snmp.security.usm import UsmModel

        security = self._security
        if isinstance(security, UsmModel) and security.engine_recovery_needed:
            security.clear_engine_recovery()
            return True
        return False

    async def send_with_engine_recovery(
        self,
        pdu_type: PduType,
        raw_varbinds: tuple[RawVarBind, ...],
        *,
        error_status: int = 0,
        error_index: int = 0,
    ) -> Pdu:
        """Send a PDU and retry once if USM engine time recovery occurred.

        Shared by :class:`SnmpManager` and :class:`V3Notifier` so concurrent
        in-flight requests and informs use one consistent post-REPORT recovery
        path.
        """
        epoch = self.engine_recovery_epoch
        try:
            return await self._dispatcher.send_pdu(
                pdu_type,
                raw_varbinds,
                error_status=error_status,
                error_index=error_index,
            )
        except (RequestTimeoutError, EngineRecoveryReportError):
            async with self._lock:
                recovered_epoch = self.engine_recovery_epoch
                consumed_flag = self.consume_engine_recovery()
                if not (recovered_epoch > epoch or consumed_flag):
                    raise
                try:
                    return await self._dispatcher.send_pdu(
                        pdu_type,
                        raw_varbinds,
                        error_status=error_status,
                        error_index=error_index,
                    )
                except EngineRecoveryReportError:
                    # The retry also drew a REPORT; clear the flag so a later
                    # stray datagram cannot trigger a spurious recovery.
                    self.consume_engine_recovery()
                    raise
