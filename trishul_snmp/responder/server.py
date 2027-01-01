"""Async SNMPv2c read-only responder and simulator."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from dataclasses import replace
from types import TracebackType

from trishul_snmp.errors import ProtocolError, TransportError
from trishul_snmp.mib.bundle import MibBundle
from trishul_snmp.responder.sources import (
    InMemoryObjectSource,
    ObjectInput,
    ResponderSource,
)
from trishul_snmp.transport.udp import UdpServer
from trishul_snmp.types import (
    END_OF_MIB_VIEW_VALUE,
    NO_SUCH_INSTANCE_VALUE,
    NO_SUCH_OBJECT_VALUE,
    OID,
    EndOfMibViewValue,
    ErrorStatus,
    SnmpValueType,
    SocketAddress,
)
from trishul_snmp.wire.message import (
    SNMP_V2C_VERSION,
    SnmpMessage,
    _fit_encoded_bulk_response,
    decode_message,
    encode_message,
)
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind

_DEFAULT_MAX_BULK_REPETITIONS = 1000
_DEFAULT_MAX_BULK_VARBINDS = 256
_DEFAULT_MAX_RESPONSE_BYTES = 4096
_MIN_RESPONSE_BYTES = 484
_MAX_RESPONSE_BYTES = 65507

_logger = logging.getLogger(__name__)


class V2cResponder:
    """Async SNMPv2c read-only responder for simulator-style use cases.

    The responder speaks SNMPv2c only: SNMPv1 requests are dropped at the
    receive boundary rather than answered with v2-only exception values.
    GETBULK work is bounded by *max_bulk_repetitions* and *max_bulk_varbinds*,
    and response varbinds are truncated (RFC 3416 section 4.2.3) so the encoded
    response stays within *max_response_bytes*. Oversized GET/GETNEXT/SET
    responses return ``ErrorStatus.TOO_BIG``.
    """

    def __init__(
        self,
        *,
        host: str = "0.0.0.0",  # noqa: S104 - intentional wildcard bind default
        port: int = 161,
        communities: Sequence[str] | None = None,
        source: ResponderSource | None = None,
        objects: Iterable[ObjectInput] = (),
        bundle: MibBundle | None = None,
        max_bulk_repetitions: int = _DEFAULT_MAX_BULK_REPETITIONS,
        max_bulk_varbinds: int = _DEFAULT_MAX_BULK_VARBINDS,
        max_response_bytes: int = _DEFAULT_MAX_RESPONSE_BYTES,
    ) -> None:
        if source is not None and tuple(objects):
            raise ValueError("objects cannot be used when source is provided")
        if max_bulk_repetitions < 0:
            raise ValueError("max_bulk_repetitions cannot be negative")
        if max_bulk_varbinds < 0:
            raise ValueError("max_bulk_varbinds cannot be negative")
        if max_response_bytes < _MIN_RESPONSE_BYTES or max_response_bytes > _MAX_RESPONSE_BYTES:
            raise ValueError(
                f"max_response_bytes must be between {_MIN_RESPONSE_BYTES} "
                f"and {_MAX_RESPONSE_BYTES}"
            )

        self._server = UdpServer(host, port)
        self._communities = _normalize_communities(communities)
        self._max_bulk_repetitions = max_bulk_repetitions
        self._max_bulk_varbinds = max_bulk_varbinds
        self._max_response_bytes = max_response_bytes
        self._closed = False
        self._source: ResponderSource
        if source is None:
            self._source = InMemoryObjectSource(bundle=bundle, objects=objects)
        else:
            self._source = source

    async def __aenter__(self) -> V2cResponder:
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

    @property
    def local_address(self) -> SocketAddress | None:
        return self._server.local_address

    @property
    def source(self) -> ResponderSource:
        return self._source

    async def open(self) -> None:
        """Bind the responder socket."""
        self._closed = False
        await self._server.open()

    async def close(self) -> None:
        """Close the responder socket."""
        self._closed = True
        await self._server.close()

    async def serve(self, *, count: int = 0) -> int:
        """Serve up to *count* requests, or run until closed when count is ``0``."""
        if count < 0:
            raise ValueError("count cannot be negative")

        handled = 0
        while count == 0 or handled < count:
            try:
                await self.handle_request()
            except TransportError:
                if self._closed:
                    return handled
                raise
            handled += 1
        return handled

    async def serve_forever(self) -> None:
        """Serve requests until the responder is closed."""
        await self.serve(count=0)

    async def handle_request(self) -> None:
        """Wait for and handle the next supported request."""
        while True:
            datagram = await self._server.receive()
            try:
                message = decode_message(datagram.data)
            except ProtocolError:
                continue
            if message.version != SNMP_V2C_VERSION:
                # The responder is v2c-only: answering an SNMPv1 request with
                # v2-only exception values would produce an invalid v1
                # response, so v1 traffic is dropped at the boundary.
                continue
            if not _community_allowed(communities=self._communities, community=message.community):
                continue

            try:
                encoded = self._build_response_bytes(message)
                if encoded is None:
                    continue
            except ProtocolError:
                # A simulated value that cannot be encoded must not
                # terminate the service loop: drop the response.
                continue
            except Exception:
                _logger.exception("Responder source/rule failed while handling request")
                encoded = self._build_gen_err_bytes(message)
                if encoded is None:
                    continue

            try:
                await self._server.sendto(encoded, datagram.source_address)
            except TransportError:
                if self._closed:
                    raise
                _logger.warning(
                    "Transient transport error sending response to %s",
                    datagram.source_address,
                    exc_info=True,
                )
                continue
            return None

    def _build_gen_err_bytes(self, message: SnmpMessage) -> bytes | None:
        """Build an encoded GEN_ERR response when a source or rule raises."""
        gen_err = SnmpMessage(
            version=message.version,
            community=message.community,
            pdu=self._response_pdu(
                message.pdu,
                varbinds=message.pdu.varbinds,
                error_status=int(ErrorStatus.GEN_ERR),
                error_index=0,
            ),
        )
        try:
            encoded = encode_message(gen_err)
        except ProtocolError:
            encoded = b""
        if encoded and len(encoded) <= self._max_response_bytes:
            return encoded

        fallback = SnmpMessage(
            version=message.version,
            community=message.community,
            pdu=self._response_pdu(
                message.pdu,
                varbinds=(),
                error_status=int(ErrorStatus.GEN_ERR),
                error_index=0,
            ),
        )
        try:
            fallback_encoded = encode_message(fallback)
        except ProtocolError:
            return None
        if len(fallback_encoded) > self._max_response_bytes:
            return None
        return fallback_encoded

    def set_object(self, target: str | Sequence[int], value: SnmpValueType) -> OID:
        """Set an object value when using the default in-memory source."""
        return self._require_in_memory_source().set_object(target, value)

    def set_objects(self, objects: Iterable[ObjectInput]) -> tuple[OID, ...]:
        """Set multiple object values when using the default in-memory source."""
        return self._require_in_memory_source().set_objects(objects)

    def clear_objects(self) -> None:
        """Clear all objects when using the default in-memory source."""
        self._require_in_memory_source().clear()

    def _require_in_memory_source(self) -> InMemoryObjectSource:
        if isinstance(self._source, InMemoryObjectSource):
            return self._source
        raise TypeError("Responder is not using an InMemoryObjectSource")

    def _build_encoded_response(
        self, message: SnmpMessage
    ) -> tuple[SnmpMessage, int | None, bytes] | None:
        """Return the collected response, retained count and final bytes, without slicing rows."""
        response_pdu = self._build_response_pdu(message.pdu)
        if response_pdu is None:
            return None
        response = SnmpMessage(
            version=message.version,
            community=message.community,
            pdu=response_pdu,
        )
        if message.pdu.pdu_type is PduType.GET_BULK:
            fitted = self._encoded_bulk_prefix(response)
            if fitted is None:
                return None
            count, encoded = fitted
            return response, count, encoded
        encoded = encode_message(response)
        if len(encoded) > self._max_response_bytes:
            fallback = SnmpMessage(
                version=response.version,
                community=response.community,
                pdu=Pdu(
                    pdu_type=PduType.RESPONSE,
                    request_id=response.pdu.request_id,
                    error_status=int(ErrorStatus.TOO_BIG),
                    error_index=0,
                    varbinds=(),
                ),
            )
            fallback_encoded = encode_message(fallback)
            if len(fallback_encoded) > self._max_response_bytes:
                return None
            return fallback, None, fallback_encoded
        return response, None, encoded

    def _build_response_bytes(self, message: SnmpMessage) -> bytes | None:
        built = self._build_encoded_response(message)
        if built is None:
            return None
        return built[2]

    def _build_response_with_bytes(self, message: SnmpMessage) -> tuple[SnmpMessage, bytes] | None:
        built = self._build_encoded_response(message)
        if built is None:
            return None
        response, count, encoded = built
        return _materialize_prefix(response, count), encoded

    def _build_response_message(self, message: SnmpMessage) -> SnmpMessage | None:
        built = self._build_response_with_bytes(message)
        if built is None:
            return None
        return built[0]

    def _truncate_bulk_response_with_bytes(
        self, response: SnmpMessage
    ) -> tuple[SnmpMessage, bytes] | None:
        """Truncate a GETBULK response to *max_response_bytes* and return ``(message, bytes)``.

        RFC 3416 section 4.2.3: a GETBULK response that does not fit is
        truncated (dropping trailing varbinds), never answered with a
        tooBig error. Non-repeaters come first, so they survive truncation.
        Returns ``None`` if even an empty PDU exceeds *max_response_bytes*.
        """
        fitted = self._encoded_bulk_prefix(response)
        if fitted is None:
            return None
        count, encoded = fitted
        return _materialize_prefix(response, count), encoded

    def _encoded_bulk_prefix(self, response: SnmpMessage) -> tuple[int | None, bytes] | None:
        encoded = encode_message(response)
        if len(encoded) <= self._max_response_bytes:
            return None, encoded

        # Validate every row once, including those beyond the cap.
        return _fit_encoded_bulk_response(encoded, self._max_response_bytes)

    def _truncate_bulk_response(self, response: SnmpMessage) -> SnmpMessage | None:
        truncated = self._truncate_bulk_response_with_bytes(response)
        if truncated is None:
            return None
        return truncated[0]

    def _build_response_pdu(self, request_pdu: Pdu) -> Pdu | None:
        if request_pdu.pdu_type is PduType.GET:
            response_varbinds = tuple(
                self._lookup_exact_varbind(varbind.oid) for varbind in request_pdu.varbinds
            )
            return self._response_pdu(request_pdu, varbinds=response_varbinds)

        if request_pdu.pdu_type is PduType.GET_NEXT:
            response_varbinds = tuple(
                self._lookup_next_varbind(varbind.oid) for varbind in request_pdu.varbinds
            )
            return self._response_pdu(request_pdu, varbinds=response_varbinds)

        if request_pdu.pdu_type is PduType.GET_BULK:
            response_varbinds = self._build_bulk_varbinds(
                request_pdu.varbinds,
                non_repeaters=request_pdu.error_status,
                max_repetitions=request_pdu.error_index,
            )
            return self._response_pdu(request_pdu, varbinds=response_varbinds)

        if request_pdu.pdu_type is PduType.SET:
            return self._response_pdu(
                request_pdu,
                varbinds=request_pdu.varbinds,
                error_status=int(ErrorStatus.NOT_WRITABLE),
                error_index=1 if request_pdu.varbinds else 0,
            )

        return None

    def _response_pdu(
        self,
        request_pdu: Pdu,
        *,
        varbinds: tuple[RawVarBind, ...],
        error_status: int = 0,
        error_index: int = 0,
    ) -> Pdu:
        return Pdu(
            pdu_type=PduType.RESPONSE,
            request_id=request_pdu.request_id,
            error_status=error_status,
            error_index=error_index,
            varbinds=varbinds,
        )

    def _lookup_exact_varbind(self, oid: OID) -> RawVarBind:
        value = self._source.lookup_exact(oid)
        if value is None:
            has_prefix = getattr(self._source, "has_object_prefix", None)
            if callable(has_prefix) and has_prefix(oid):
                return RawVarBind(oid=oid, value=NO_SUCH_INSTANCE_VALUE)
            return RawVarBind(oid=oid, value=NO_SUCH_OBJECT_VALUE)
        return RawVarBind(oid=oid, value=value)

    def _lookup_next_varbind(self, oid: OID) -> RawVarBind:
        match = self._source.lookup_next(oid)
        if match is None:
            return RawVarBind(oid=oid, value=END_OF_MIB_VIEW_VALUE)
        next_oid, value = match
        return RawVarBind(oid=next_oid, value=value)

    def _build_bulk_varbinds(
        self,
        request_varbinds: tuple[RawVarBind, ...],
        *,
        non_repeaters: int,
        max_repetitions: int,
    ) -> tuple[RawVarBind, ...]:
        if max_repetitions <= 0:
            max_repetitions = 0
        if non_repeaters < 0:
            non_repeaters = 0
        if self._max_bulk_varbinds == 0:
            return ()
        # Bound the response work: the wire value never drives more than
        # the configured repetition or varbind caps regardless of what was requested.
        max_repetitions = min(max_repetitions, self._max_bulk_repetitions)

        split = min(non_repeaters, len(request_varbinds), self._max_bulk_varbinds)
        response_varbinds = [
            self._lookup_next_varbind(varbind.oid) for varbind in request_varbinds[:split]
        ]
        remaining = self._max_bulk_varbinds - split
        if remaining == 0 or max_repetitions == 0 or split == len(request_varbinds):
            return tuple(response_varbinds)

        # A column beyond the remaining budget cannot even be visited in row one.
        current_oids = [varbind.oid for varbind in request_varbinds[split : split + remaining]]
        exhausted = [False] * len(current_oids)
        for _ in range(max_repetitions):
            if all(exhausted) or len(response_varbinds) >= self._max_bulk_varbinds:
                # Every repeater column reached endOfMibView or varbind cap reached.
                break
            for index, current_oid in enumerate(current_oids):
                if len(response_varbinds) >= self._max_bulk_varbinds:
                    break
                if exhausted[index]:
                    # RFC 3416 §4.2.3 fixed-stride interleaving: keep emitting
                    # endOfMibView for exhausted columns while any sibling
                    # repeater column is still active.
                    response_varbinds.append(
                        RawVarBind(oid=current_oid, value=END_OF_MIB_VIEW_VALUE)
                    )
                    continue
                next_varbind = self._lookup_next_varbind(current_oid)
                response_varbinds.append(next_varbind)
                if isinstance(next_varbind.value, EndOfMibViewValue):
                    exhausted[index] = True
                else:
                    current_oids[index] = next_varbind.oid

        return tuple(response_varbinds)


def _materialize_prefix(response: SnmpMessage, count: int | None) -> SnmpMessage:
    if count is None:
        return response
    pdu = replace(response.pdu, varbinds=response.pdu.varbinds[:count])
    return replace(response, pdu=pdu)


def _normalize_communities(communities: Sequence[str] | None) -> frozenset[str] | None:
    if communities is None:
        return None
    return frozenset(communities)


def _community_allowed(*, communities: frozenset[str] | None, community: str) -> bool:
    if communities is None:
        return True
    return community in communities
