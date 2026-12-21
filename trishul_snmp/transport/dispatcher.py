"""Request dispatcher over the UDP client."""

from __future__ import annotations

import asyncio
import logging
import math
import os
from dataclasses import dataclass

from trishul_snmp.errors import (
    AuthenticationError,
    EngineRecoveryReportError,
    ProtocolError,
    RequestTimeoutError,
    TransportError,
)
from trishul_snmp.security.model import SecurityModel
from trishul_snmp.transport.udp import UdpClient
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind

logger = logging.getLogger(__name__)

_REQUEST_ID_MASK = (1 << 31) - 1  # RFC 3412: request-id ranges over 0..2**31 - 1


@dataclass(frozen=True, slots=True)
class PreparedRequest:
    """Prepared outbound request for send-only or send-and-wait flows."""

    request_id: int
    encoded_message: bytes


class RequestDispatcher:
    """Multiplex request/response flows over a UDP client."""

    def __init__(
        self, client: UdpClient, *, security: SecurityModel, timeout: float, retries: int
    ) -> None:
        if isinstance(timeout, bool) or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be > 0 and finite")
        if isinstance(retries, bool) or retries < 0:
            raise ValueError("retries cannot be negative")
        self._client = client
        self._security = security
        self._timeout = timeout
        self._retries = retries
        self._issued_request_ids: set[int] = set()
        self._pending: dict[int, asyncio.Future[Pdu]] = {}
        if isinstance(client, UdpClient):
            client.set_datagram_handler(
                self._handle_inbound_datagram,
                self._handle_transport_closed,
                self._handle_transport_error,
            )

    def _new_request_id(self) -> int:
        """Return an unpredictable nonzero 31-bit ID not in use by a live request."""
        while True:
            request_id = int.from_bytes(os.urandom(4), "big") & _REQUEST_ID_MASK
            if request_id != 0 and request_id not in self._issued_request_ids:
                self._issued_request_ids.add(request_id)
                return request_id

    @property
    def issued_request_ids(self) -> frozenset[int]:
        """Snapshot of request ids reserved for in-flight requests.

        A reserved id is held while a request is prepared and until it
        completes (a matching response arrives, the retry budget is
        exhausted, the send fails, or the operation is cancelled). Traps
        sent fire-and-forget release their id immediately after the
        datagram is handed to the transport.
        """
        return frozenset(self._issued_request_ids)

    def release_request(self, request_id: int) -> None:
        """Release a reserved request id so a later prepare may reuse it.

        ``receive_response`` releases its id automatically; fire-and-forget
        senders (traps) call this once the datagram has been handed to the
        transport, and failure paths release via ``send_prepared_request``'s
        completion handling.
        """
        self._issued_request_ids.discard(request_id)

    def prepare_request(
        self,
        pdu_type: PduType,
        varbinds: tuple[RawVarBind, ...],
        *,
        error_status: int = 0,
        error_index: int = 0,
    ) -> PreparedRequest:
        """Prepare an outbound request without deciding how it will be sent."""
        request_id = self._new_request_id()
        pdu = Pdu(
            pdu_type=pdu_type,
            request_id=request_id,
            error_status=error_status,
            error_index=error_index,
            varbinds=varbinds,
        )
        try:
            encoded_message = self._security.wrap_pdu(pdu)
        except BaseException:
            # A wrap failure must not strand the reserved id for the lifetime
            # of the dispatcher.
            self._issued_request_ids.discard(request_id)
            raise
        return PreparedRequest(
            request_id=request_id,
            encoded_message=encoded_message,
        )

    async def send_only(self, request: PreparedRequest) -> None:
        """Send a prepared request without waiting for a response."""
        await self._client.send(request.encoded_message)

    async def receive_response(self, request_id: int) -> Pdu:
        """Wait for a matching response to an earlier prepared request."""
        try:
            return await self._receive_matching_response(request_id)
        finally:
            self._issued_request_ids.discard(request_id)

    async def send_prepared_request(self, request: PreparedRequest) -> Pdu:
        """Send a prepared request and wait for a matching response."""
        attempts = self._retries + 1
        last_timeout: RequestTimeoutError | None = None
        try:
            for _ in range(attempts):
                try:
                    return await self._send_and_await_attempt(
                        request.request_id,
                        request.encoded_message,
                    )
                except RequestTimeoutError as exc:  # noqa: PERF203
                    last_timeout = exc
            if last_timeout is None:
                raise RuntimeError("SNMP retry loop exited without timeout")
            raise last_timeout
        finally:
            # Keep the reserved id held across all retry attempts and release
            # it once the operation completes, fails, or is cancelled.
            self._issued_request_ids.discard(request.request_id)

    async def send_pdu(
        self,
        pdu_type: PduType,
        varbinds: tuple[RawVarBind, ...],
        *,
        error_status: int = 0,
        error_index: int = 0,
    ) -> Pdu:
        """Encode, send, and wait for a matching response PDU.

        Re-wraps the PDU on each retry attempt so SNMPv3 USM retries receive a
        fresh ``msgID``, current ``engineTime``, and fresh privacy salt while
        preserving the same reserved ``request_id``.
        """
        request_id = self._new_request_id()
        pdu = Pdu(
            pdu_type=pdu_type,
            request_id=request_id,
            error_status=error_status,
            error_index=error_index,
            varbinds=varbinds,
        )
        attempts = self._retries + 1
        last_timeout: RequestTimeoutError | None = None
        try:
            for _ in range(attempts):
                encoded_message = self._security.wrap_pdu(pdu)
                try:
                    return await self._send_and_await_attempt(request_id, encoded_message)
                except RequestTimeoutError as exc:
                    last_timeout = exc
            if last_timeout is None:
                raise RuntimeError("SNMP retry loop exited without timeout")
            raise last_timeout
        finally:
            self._issued_request_ids.discard(request_id)

    async def send_raw_and_receive(self, data: bytes) -> bytes:
        """Send raw bytes and return the first raw response, with retries.

        Used exclusively by UsmModel.prepare() for engine-discovery probes.
        The caller owns parsing; the REPORT PDU never enters the normal flow.
        """
        drain = getattr(self._client, "drain", None)
        if callable(drain):
            drain()
        attempts = self._retries + 1
        last_timeout: RequestTimeoutError | None = None
        for _ in range(attempts):
            await self._client.send(data)
            try:
                return await self._client.receive(self._timeout)
            except RequestTimeoutError as exc:
                last_timeout = exc
        if last_timeout is None:
            raise RuntimeError("SNMP discovery retry loop exited without timeout")
        raise last_timeout

    def _use_multiplexed_receive(self) -> bool:
        return isinstance(self._client, UdpClient) and self._client.is_open

    async def _send_and_await_attempt(self, request_id: int, encoded_message: bytes) -> Pdu:
        if not self._use_multiplexed_receive():
            await self._client.send(encoded_message)
            return await self._receive_matching_response(request_id)

        loop = asyncio.get_running_loop()
        future: asyncio.Future[Pdu] = loop.create_future()
        self._pending[request_id] = future

        def _on_timeout() -> None:
            if not future.done():
                future.set_exception(
                    RequestTimeoutError("SNMP request timed out waiting for a response")
                )

        timer = loop.call_later(self._timeout, _on_timeout)
        try:
            await self._client.send(encoded_message)
            return await future
        finally:
            timer.cancel()
            if self._pending.get(request_id) is future:
                del self._pending[request_id]

    def _fail_all_pending(self, exc: Exception) -> None:
        pending = list(self._pending.values())
        self._pending.clear()
        for future in pending:
            if not future.done():
                future.set_exception(exc)

    def _engine_recovery_triggered(self, epoch_before: int | None) -> bool:
        if isinstance(epoch_before, int):
            return int(getattr(self._security, "engine_recovery_epoch", 0)) > epoch_before
        return bool(getattr(self._security, "engine_recovery_needed", False))

    def _handle_inbound_datagram(self, data: bytes) -> bool:
        if not self._pending:
            return False
        epoch_before = getattr(self._security, "engine_recovery_epoch", None)
        try:
            pdu = self._security.unwrap_message(data)
        except AuthenticationError as exc:
            logger.debug("Dropping unauthenticated inbound datagram: %s", exc)
            return True
        except ProtocolError:
            return True
        if pdu is None:
            if self._engine_recovery_triggered(epoch_before):
                self._fail_all_pending(
                    EngineRecoveryReportError(
                        "SNMPv3 engine-recovery REPORT received; retry the request "
                        "after adopting the peer's engine state",
                        report=data,
                    )
                )
            return True
        future = self._pending.get(pdu.request_id)
        if future is None:
            return True
        if pdu.pdu_type != PduType.RESPONSE:
            if not future.done():
                future.set_exception(
                    ProtocolError(f"Expected RESPONSE PDU, received {pdu.pdu_type.name}")
                )
            return True
        if not future.done():
            future.set_result(pdu)
        return True

    def _handle_transport_closed(self, exc: Exception | None) -> None:
        if not self._pending:
            return
        err = TransportError("UDP client is closed")
        if exc is not None:
            err.__cause__ = exc
        self._fail_all_pending(err)

    def _handle_transport_error(self, exc: Exception) -> bool:
        if not self._pending:
            return False
        err = TransportError("UDP transport error")
        err.__cause__ = exc
        self._fail_all_pending(err)
        return True

    async def _receive_matching_response(self, request_id: int) -> Pdu:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._timeout
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise RequestTimeoutError("SNMP request timed out waiting for a response")
            data = await self._client.receive(remaining)
            epoch_before = getattr(self._security, "engine_recovery_epoch", None)
            try:
                pdu = self._security.unwrap_message(data)
            except AuthenticationError:
                raise
            except ProtocolError:
                continue
            if pdu is None:
                # A usmStatsNotInTimeWindows REPORT is consumed by the USM model,
                # which adopts the peer's authoritative engine state and returns
                # None. Surface it so the caller can retry immediately instead of
                # waiting out the full timeout.
                if self._engine_recovery_triggered(epoch_before):
                    raise EngineRecoveryReportError(
                        "SNMPv3 engine-recovery REPORT received; retry the request "
                        "after adopting the peer's engine state",
                        report=data,
                    )
                continue
            if pdu.request_id != request_id:
                continue
            if pdu.pdu_type != PduType.RESPONSE:
                raise ProtocolError(f"Expected RESPONSE PDU, received {pdu.pdu_type.name}")
            return pdu
