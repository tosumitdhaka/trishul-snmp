"""Tests for PR 2: transport rewrite, pipelining/multiplexing, hot-path perf, and packaging."""

from __future__ import annotations

import asyncio
import logging
import math
import socket
from pathlib import Path
from typing import cast

import pytest

from trishul_snmp import (
    AuthProtocol,
    ErrorStatus,
    InMemoryObjectSource,
    IntegerValue,
    OctetStringValue,
    PrivProtocol,
    ProtocolError,
    RequestTimeoutError,
    TransportError,
    UsmModel,
    UsmUser,
    V2cManager,
    V2cResponder,
    V3Manager,
    __version__,
)
from trishul_snmp.responder.rules import CounterRule
from trishul_snmp.security.community import CommunityModel
from trishul_snmp.session import SnmpSession
from trishul_snmp.transport.dispatcher import RequestDispatcher
from trishul_snmp.transport.udp import UdpClient, UdpServer
from trishul_snmp.types import (
    END_OF_MIB_VIEW_VALUE,
    NO_SUCH_INSTANCE_VALUE,
    NO_SUCH_OBJECT_VALUE,
    NULL_VALUE,
    Counter32Value,
    Counter64Value,
    EndOfMibViewValue,
    Gauge32Value,
    IpAddressValue,
    NoSuchInstanceValue,
    NoSuchObjectValue,
    NullValue,
    ObjectIdentifierValue,
    OpaqueValue,
    TimeTicksValue,
)
from trishul_snmp.wire.asn1 import decode_value_from, encode_value
from trishul_snmp.wire.ber import decode_tlv
from trishul_snmp.wire.message import SNMP_V2C_VERSION, SnmpMessage, encode_message
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind
from trishul_snmp.wire.v3message import (
    MSG_FLAG_AUTH,
    MSG_FLAG_PRIV,
    UsmParams,
    decode_scoped_pdu,
    decode_v3_message,
    encode_scoped_pdu,
    encode_v3_message,
)

# ── Concurrency / pipelining tests (V2cManager & V3Manager) ──────────────────


class _V3LoopbackAgent(asyncio.DatagramProtocol):
    """Minimal SNMPv3 authPriv loopback agent supporting discovery + concurrent GETs."""

    def __init__(self, user: UsmUser, engine_id: bytes) -> None:
        self.user = user
        self.engine_id = engine_id
        self.engine_boots = 1
        self.engine_time = 100
        self.transport: asyncio.DatagramTransport | None = None
        self.codec = UsmModel(user=user)
        self.codec._adopt_engine_state(engine_id, self.engine_boots, self.engine_time)
        self.requests_seen = 0
        self.last_error: Exception | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = cast(asyncio.DatagramTransport, transport)

    def datagram_received(self, data: bytes, addr: tuple[object, ...]) -> None:
        try:
            view = decode_v3_message(data)
            if not view.usm_params.engine_id:
                # Discovery probe -> reply with unauthenticated REPORT carrying engine state.
                report_pdu = Pdu(
                    pdu_type=PduType.REPORT,
                    request_id=view.msg_id,
                    error_status=0,
                    error_index=0,
                    varbinds=(
                        RawVarBind(
                            oid=(1, 3, 6, 1, 6, 3, 15, 1, 1, 4, 0),
                            value=Counter32Value(1),
                        ),
                    ),
                )
                scoped = encode_scoped_pdu(self.engine_id, b"", report_pdu)
                usm = UsmParams(
                    engine_id=self.engine_id,
                    engine_boots=self.engine_boots,
                    engine_time=self.engine_time,
                    username=b"",
                    auth_params=b"",
                    priv_params=b"",
                )
                reply = encode_v3_message(
                    msg_id=view.msg_id,
                    msg_max_size=65507,
                    flags=0,
                    usm_params=usm,
                    msg_data_bytes=scoped,
                )
                assert self.transport is not None
                self.transport.sendto(reply, addr)
                return

            pdu = self.codec.unwrap_message(data)
            if pdu is None:
                return
            self.requests_seen += 1
            oid = pdu.varbinds[0].oid
            index = oid[-1]
            response_pdu = Pdu(
                pdu_type=PduType.RESPONSE,
                request_id=pdu.request_id,
                error_status=0,
                error_index=0,
                varbinds=(RawVarBind(oid=oid, value=IntegerValue(index * 10)),),
            )
            # Echo back with matching request_id via codec
            reply = self.codec.wrap_pdu(response_pdu)
            assert self.transport is not None
            self.transport.sendto(reply, addr)
        except Exception as exc:  # pragma: no cover - surfaced explicitly in test
            self.last_error = exc


@pytest.mark.asyncio
async def test_v2c_manager_concurrent_gather_pipelining() -> None:
    """24 concurrent GETs over one V2cManager must all resolve to their exact OID values."""
    count = 24
    source = InMemoryObjectSource(
        objects=[
            ((1, 3, 6, 1, 4, 1, 99999, 1, i), IntegerValue(i * 100)) for i in range(1, count + 1)
        ]
    )
    responder = V2cResponder(host="127.0.0.1", port=0, source=source, communities=("public",))
    await responder.open()
    server_task = asyncio.create_task(responder.serve_forever())
    try:
        port = (responder.local_address or ("127.0.0.1", 0))[1]
        async with V2cManager(
            host="127.0.0.1",
            port=port,
            community="public",
            timeout=2.0,
            retries=0,
        ) as mgr:
            responses = await asyncio.gather(
                *(mgr.get(f"1.3.6.1.4.1.99999.1.{i}") for i in range(1, count + 1))
            )
        assert len(responses) == count
        for i, resp in enumerate(responses, start=1):
            assert resp.error_status is ErrorStatus.NO_ERROR
            assert resp.varbinds[0].oid == (1, 3, 6, 1, 4, 1, 99999, 1, i)
            assert resp.varbinds[0].value == IntegerValue(i * 100)
        assert mgr._session.dispatcher.issued_request_ids == frozenset()
    finally:
        await responder.close()
        server_task.cancel()
        try:
            await server_task
        except asyncio.CancelledError:
            pass


@pytest.mark.asyncio
async def test_v3_manager_concurrent_gather_pipelining() -> None:
    """16 concurrent authPriv GETs over one V3Manager must pipeline cleanly without drops."""
    count = 16
    user = UsmUser(
        username="pipeuser",
        auth_protocol=AuthProtocol.SHA256,
        auth_key=b"auth-secret-passphrase",
        priv_protocol=PrivProtocol.AES128,
        priv_key=b"priv-secret-passphrase",
    )
    engine_id = b"\x80\x00\x1f\x88\x80\xaa\xbb\xcc\xdd"
    loop = asyncio.get_running_loop()
    agent = _V3LoopbackAgent(user, engine_id)
    transport, _ = await loop.create_datagram_endpoint(
        lambda: agent,
        local_addr=("127.0.0.1", 0),
    )
    try:
        port = transport.get_extra_info("sockname")[1]
        async with V3Manager(
            host="127.0.0.1",
            port=port,
            user=user,
            timeout=2.0,
            retries=0,
        ) as mgr:
            responses = await asyncio.gather(
                *(mgr.get(f"1.3.6.1.4.1.99999.2.{i}") for i in range(1, count + 1))
            )
        assert agent.last_error is None
        assert agent.requests_seen == count
        for i, resp in enumerate(responses, start=1):
            assert resp.error_status is ErrorStatus.NO_ERROR
            assert resp.varbinds[0].oid == (1, 3, 6, 1, 4, 1, 99999, 2, i)
            assert resp.varbinds[0].value == IntegerValue(i * 10)
        assert mgr._session.dispatcher.issued_request_ids == frozenset()
    finally:
        transport.close()


# ── UdpClient IPv6→IPv4 fallback, CancelledError FD-leak, concurrency, validation ─


class _TrackingSocket:
    def __init__(self, family: int, *, fail_bind: bool = False) -> None:
        self.family = family
        self.fail_bind = fail_bind
        self.closed = False
        self.blocking: bool | None = None
        self.bound_addr: tuple[str, int] | None = None
        self.sockopts: list[tuple[int, int, int]] = []

    def setblocking(self, blocking: bool) -> None:
        self.blocking = blocking

    def setsockopt(self, level: int, optname: int, value: int) -> None:
        self.sockopts.append((level, optname, value))

    def bind(self, addr: tuple[str, int]) -> None:
        if self.fail_bind:
            raise OSError("IPv6 unavailable")
        self.bound_addr = addr

    def close(self) -> None:
        self.closed = True


class _FakeTransport:
    def __init__(self) -> None:
        self.closed = False
        self.protocol: asyncio.DatagramProtocol | None = None
        self.sent: list[tuple[bytes, object]] = []

    def sendto(self, data: bytes, addr: object) -> None:
        self.sent.append((data, addr))

    def close(self) -> None:
        self.closed = True
        if self.protocol is not None:
            self.protocol.connection_lost(None)


@pytest.mark.asyncio
async def test_udp_client_ipv6_to_ipv4_fallback_closes_failed_socket(monkeypatch) -> None:
    """When the first getaddrinfo candidate (IPv6) fails, UdpClient closes it and tries IPv4."""
    created: list[_TrackingSocket] = []
    fake_transport = _FakeTransport()

    class _FallbackLoop:
        def create_future(self) -> asyncio.Future[None]:
            return asyncio.get_running_loop().create_future()

        async def getaddrinfo(self, host: str, port: int, *, type: int, proto: int):
            del host, type, proto
            return [
                (socket.AF_INET6, socket.SOCK_DGRAM, socket.IPPROTO_UDP, "", ("::1", port, 0, 0)),
                (socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP, "", ("127.0.0.1", port)),
            ]

        async def create_datagram_endpoint(self, factory, *, sock=None):
            del sock
            proto = factory()
            fake_transport.protocol = proto
            proto.connection_made(fake_transport)
            return fake_transport, proto

    real_loop = asyncio.get_running_loop()
    fallback_loop = _FallbackLoop()

    def _fake_socket(family: int, socktype: int, proto: int, fileno=None) -> _TrackingSocket:
        del socktype, proto, fileno
        sock = _TrackingSocket(family, fail_bind=(family == socket.AF_INET6))
        created.append(sock)
        return sock

    client = UdpClient("localhost", 161)
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: fallback_loop)
    monkeypatch.setattr(socket, "socket", _fake_socket)
    fallback_loop.create_future = real_loop.create_future  # type: ignore[method-assign]

    await client.open()
    assert len(created) == 2
    assert created[0].family == socket.AF_INET6 and created[0].closed is True
    assert created[1].family == socket.AF_INET and created[1].closed is False
    assert created[1].bound_addr == ("0.0.0.0", 0)
    await client.close()


@pytest.mark.asyncio
async def test_udp_client_open_cancelled_closes_socket_without_fd_leak(monkeypatch) -> None:
    """Cancellation during create_datagram_endpoint must close the socket FD."""
    created: list[_TrackingSocket] = []
    real_loop = asyncio.get_running_loop()

    class _CancellingLoop:
        def create_future(self) -> asyncio.Future[None]:
            return real_loop.create_future()

        async def getaddrinfo(self, host: str, port: int, *, type: int, proto: int):
            del host, type, proto
            return [
                (socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP, "", ("127.0.0.1", port)),
            ]

        async def create_datagram_endpoint(self, factory, *, sock=None):
            del factory, sock
            raise asyncio.CancelledError

    def _fake_socket(family: int, socktype: int, proto: int, fileno=None) -> _TrackingSocket:
        del socktype, proto, fileno
        sock = _TrackingSocket(family)
        created.append(sock)
        return sock

    client = UdpClient("127.0.0.1", 161)
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: _CancellingLoop())
    monkeypatch.setattr(socket, "socket", _fake_socket)

    with pytest.raises(asyncio.CancelledError):
        await client.open()

    assert len(created) == 1
    assert created[0].closed is True
    assert not client.is_open


def test_udp_client_and_server_parameter_validation() -> None:
    with pytest.raises(ValueError, match="port must be between 0 and 65535"):
        UdpClient("127.0.0.1", -1)
    with pytest.raises(ValueError, match="port must be between 0 and 65535"):
        UdpClient("127.0.0.1", 65536)
    with pytest.raises(ValueError, match="max_datagram_size must be > 0"):
        UdpClient("127.0.0.1", 161, max_datagram_size=0)
    with pytest.raises(ValueError, match="rcvbuf must be > 0"):
        UdpClient("127.0.0.1", 161, rcvbuf=0)
    with pytest.raises(ValueError, match="sndbuf must be > 0"):
        UdpClient("127.0.0.1", 161, sndbuf=-10)
    with pytest.raises(ValueError, match="port must be between 0 and 65535"):
        UdpServer("127.0.0.1", 70000)
    with pytest.raises(ValueError, match="rcvbuf must be > 0"):
        UdpServer("127.0.0.1", 0, rcvbuf=0)
    with pytest.raises(ValueError, match="sndbuf must be > 0"):
        UdpServer("127.0.0.1", 0, sndbuf=-1)


@pytest.mark.asyncio
async def test_udp_server_close_wakes_all_concurrent_waiters(caplog) -> None:
    """Closing UdpServer must wake ALL concurrent receive() waiters, not just one."""
    server = UdpServer("127.0.0.1", 0, rcvbuf=65536, sndbuf=65536)
    await server.open()
    waiters = [asyncio.create_task(server.receive()) for _ in range(4)]
    await asyncio.sleep(0)

    # Also exercise error_received logging on the protocol.
    assert server._transport is not None
    proto = server._transport.get_protocol()
    with caplog.at_level(logging.DEBUG, logger="trishul_snmp.transport.udp"):
        proto.error_received(OSError("simulated ICMP error"))  # type: ignore[attr-defined]
    assert any("simulated ICMP error" in r.getMessage() for r in caplog.records)

    await server.close()
    results = await asyncio.wait_for(asyncio.gather(*waiters, return_exceptions=True), timeout=1.0)
    assert len(results) == 4
    assert all(isinstance(r, TransportError) for r in results)


@pytest.mark.asyncio
async def test_snmp_session_concurrent_open_runs_prepare_once() -> None:
    """Concurrent SnmpSession.open() calls must be serialized and run prepare() only once."""
    prepare_calls = 0

    class _SlowSecurity:
        def wrap_pdu(self, pdu: Pdu) -> bytes:
            del pdu
            return b""

        def unwrap_message(self, data: bytes) -> Pdu | None:
            del data
            return None

        async def prepare(self, dispatcher: RequestDispatcher) -> None:
            nonlocal prepare_calls
            del dispatcher
            prepare_calls += 1
            await asyncio.sleep(0.02)

    session = SnmpSession(
        host="127.0.0.1",
        port=161,
        security=_SlowSecurity(),  # type: ignore[arg-type]
        timeout=1.0,
        retries=0,
        bundle=None,
        max_datagram_size=65535,
    )
    await asyncio.gather(session.open(), session.open(), session.open())
    assert prepare_calls == 1
    await session.close()


# ── RequestDispatcher fixes ──────────────────────────────────────────────────


def test_dispatcher_rejects_nan_and_inf_timeouts() -> None:
    client = UdpClient("127.0.0.1", 161)
    for bad_timeout in (math.nan, math.inf, -math.inf, 0.0, -1.0):
        with pytest.raises(ValueError, match="timeout must be > 0"):
            RequestDispatcher(
                client,
                security=CommunityModel("public"),
                timeout=bad_timeout,
                retries=0,
            )


@pytest.mark.asyncio
async def test_dispatcher_keeps_request_id_reserved_across_retries() -> None:
    """request_id must remain in issued_request_ids between retry attempts."""
    seen_during_second_send: list[frozenset[int]] = []

    class _InspectingClient:
        def __init__(self) -> None:
            self.attempt = 0
            self.dispatcher: RequestDispatcher | None = None

        async def send(self, data: bytes) -> None:
            del data
            self.attempt += 1
            if self.attempt == 2 and self.dispatcher is not None:
                seen_during_second_send.append(self.dispatcher.issued_request_ids)

        async def receive(self, timeout: float) -> bytes:
            del timeout
            if self.attempt == 1:
                raise RequestTimeoutError("attempt 1 timeout")
            return encode_message(
                SnmpMessage(
                    version=SNMP_V2C_VERSION,
                    community="public",
                    pdu=Pdu(
                        pdu_type=PduType.RESPONSE,
                        request_id=req_id_holder[0],
                        error_status=0,
                        error_index=0,
                        varbinds=(),
                    ),
                )
            )

    client = _InspectingClient()
    dispatcher = RequestDispatcher(
        client,  # type: ignore[arg-type]
        security=CommunityModel("public"),
        timeout=0.5,
        retries=1,
    )
    client.dispatcher = dispatcher
    prepared = dispatcher.prepare_request(PduType.GET, ())
    req_id_holder = [prepared.request_id]

    pdu = await dispatcher.send_prepared_request(prepared)
    assert pdu.request_id == prepared.request_id
    assert seen_during_second_send == [frozenset({prepared.request_id})]
    assert dispatcher.issued_request_ids == frozenset()


@pytest.mark.asyncio
async def test_dispatcher_ignores_stray_non_response_with_different_request_id() -> None:
    """A non-RESPONSE PDU with an unrelated request_id must be ignored, not raise ProtocolError."""

    class _StrayClient:
        def __init__(self) -> None:
            self.replies: list[bytes] = []

        async def send(self, data: bytes) -> None:
            del data

        async def receive(self, timeout: float) -> bytes:
            del timeout
            return self.replies.pop(0)

    client = _StrayClient()
    dispatcher = RequestDispatcher(
        client,  # type: ignore[arg-type]
        security=CommunityModel("public"),
        timeout=0.5,
        retries=0,
    )
    req = dispatcher.prepare_request(PduType.GET, ())
    stray_get = encode_message(
        SnmpMessage(
            version=SNMP_V2C_VERSION,
            community="public",
            pdu=Pdu(
                pdu_type=PduType.GET,
                request_id=req.request_id ^ 0x1234,
                error_status=0,
                error_index=0,
                varbinds=(),
            ),
        )
    )
    matching_resp = encode_message(
        SnmpMessage(
            version=SNMP_V2C_VERSION,
            community="public",
            pdu=Pdu(
                pdu_type=PduType.RESPONSE,
                request_id=req.request_id,
                error_status=0,
                error_index=0,
                varbinds=(),
            ),
        )
    )
    client.replies = [stray_get, matching_resp]
    resp = await dispatcher.send_prepared_request(req)
    assert resp.request_id == req.request_id


@pytest.mark.asyncio
async def test_v3_send_pdu_retry_rewraps_with_fresh_msg_id_and_salt() -> None:
    """Each SNMPv3 retry in send_pdu() must get a fresh msgID and fresh privacy salt."""
    user = UsmUser(
        username="retryuser",
        auth_protocol=AuthProtocol.SHA256,
        auth_key=b"auth-pass-retry",
        priv_protocol=PrivProtocol.AES128,
        priv_key=b"priv-pass-retry",
    )
    model = UsmModel(user=user)
    model._adopt_engine_state(b"\x80\x00\x1f\x88\x80\x01\x02\x03\x04", 1, 50)

    sent_packets: list[bytes] = []

    class _RetryCaptureClient:
        async def send(self, data: bytes) -> None:
            sent_packets.append(data)

        async def receive(self, timeout: float) -> bytes:
            del timeout
            if len(sent_packets) == 1:
                raise RequestTimeoutError("first attempt lost")
            view = decode_v3_message(sent_packets[-1])
            msg_data = model._decrypt_scoped_pdu(
                view.msg_data_bytes,
                view.usm_params.priv_params,
                view.usm_params.engine_id,
                view.usm_params.engine_boots,
                view.usm_params.engine_time,
            )
            _, _, req_pdu = decode_scoped_pdu(msg_data)
            return model.wrap_pdu(
                Pdu(
                    pdu_type=PduType.RESPONSE,
                    request_id=req_pdu.request_id,
                    error_status=0,
                    error_index=0,
                    varbinds=(),
                )
            )

    dispatcher = RequestDispatcher(
        _RetryCaptureClient(),  # type: ignore[arg-type]
        security=model,
        timeout=0.5,
        retries=1,
    )
    resp = await dispatcher.send_pdu(
        PduType.GET,
        (RawVarBind((1, 3, 6, 1, 2, 1, 1, 1, 0), NULL_VALUE),),
    )
    assert len(sent_packets) == 2
    v1 = decode_v3_message(sent_packets[0])
    v2 = decode_v3_message(sent_packets[1])
    assert v1.msg_id != v2.msg_id
    assert v1.usm_params.priv_params != v2.usm_params.priv_params
    assert v1.msg_flags[0] & (MSG_FLAG_AUTH | MSG_FLAG_PRIV)
    assert resp.pdu_type is PduType.RESPONSE


# ── Hot-path perf & types tests ──────────────────────────────────────────────


def test_snmp_value_slots_and_zero_field_singletons() -> None:
    samples = [
        IntegerValue(1),
        OctetStringValue(b"abc"),
        NullValue(),
        ObjectIdentifierValue((1, 3, 6, 1)),
        IpAddressValue("127.0.0.1"),
        Counter32Value(1),
        Gauge32Value(2),
        TimeTicksValue(3),
        OpaqueValue(b"\x01"),
        Counter64Value(4),
        NoSuchObjectValue(),
        NoSuchInstanceValue(),
        EndOfMibViewValue(),
    ]
    for sample in samples:
        assert not hasattr(sample, "__dict__"), f"{type(sample).__name__} leaked __dict__"

    assert NULL_VALUE == NullValue() and isinstance(NULL_VALUE, NullValue)
    assert NO_SUCH_OBJECT_VALUE == NoSuchObjectValue()
    assert NO_SUCH_INSTANCE_VALUE == NoSuchInstanceValue()
    assert END_OF_MIB_VIEW_VALUE == EndOfMibViewValue()


def test_decode_value_from_accepts_memoryview() -> None:
    values = [
        IntegerValue(-42),
        OctetStringValue(b"hello"),
        NULL_VALUE,
        ObjectIdentifierValue((1, 3, 6, 1, 2, 1, 1, 1, 0)),
        IpAddressValue("10.0.0.1"),
        Counter32Value(123),
        Gauge32Value(456),
        TimeTicksValue(789),
        OpaqueValue(b"\xde\xad"),
        Counter64Value(1 << 40),
        NO_SUCH_OBJECT_VALUE,
        NO_SUCH_INSTANCE_VALUE,
        END_OF_MIB_VIEW_VALUE,
    ]
    for expected in values:
        encoded = encode_value(expected)
        tag, content, _ = decode_tlv(encoded, 0)
        decoded = decode_value_from(tag, memoryview(content))
        assert decoded == expected


def test_usm_password_to_ku_rejects_empty_password() -> None:
    model = UsmModel(
        user=UsmUser(
            username="u",
            auth_protocol=AuthProtocol.SHA256,
            auth_key=b"valid-password",
        )
    )
    with pytest.raises(ProtocolError, match="password cannot be empty"):
        model._password_to_ku(b"")


def test_in_memory_object_source_bulk_load_and_rule_lookup() -> None:
    source = InMemoryObjectSource()
    entries = [((1, 3, 6, 1, 4, 1, 99999, 1, i), IntegerValue(i)) for i in range(50, 0, -1)]
    entries.append(((1, 3, 6, 1, 4, 1, 99999, 1, 100), CounterRule(start=5)))
    source.set_objects(entries)
    assert list(source.oids) == sorted(source.oids)
    assert source.lookup_exact((1, 3, 6, 1, 4, 1, 99999, 1, 1)) == IntegerValue(1)
    assert isinstance(source.lookup_exact((1, 3, 6, 1, 4, 1, 99999, 1, 100)), Counter32Value)
    nxt = source.lookup_next((1, 3, 6, 1, 4, 1, 99999, 1, 50))
    assert nxt is not None
    assert nxt[0] == (1, 3, 6, 1, 4, 1, 99999, 1, 100)


# ── Packaging metadata checks ────────────────────────────────────────────────


def test_packaging_pep561_and_dynamic_versioning() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    assert (repo_root / "trishul_snmp" / "py.typed").is_file()

    pyproject_text = (repo_root / "pyproject.toml").read_text(encoding="utf-8")
    assert 'dynamic = ["version"]' in pyproject_text
    assert '"Typing :: Typed"' in pyproject_text
    assert "[tool.hatch.version]" in pyproject_text
    assert 'path = "trishul_snmp/__init__.py"' in pyproject_text
    assert isinstance(__version__, str) and __version__


@pytest.mark.asyncio
async def test_dispatcher_multiplexed_error_and_close_paths() -> None:
    """Exercise multiplexed push handler error propagation and transport close."""
    from trishul_snmp.errors import AuthenticationError, EngineRecoveryReportError

    client = UdpClient("127.0.0.1", 161)

    class _ErrorSecurity:
        def __init__(self) -> None:
            self.mode = "ok"
            self.engine_recovery_needed = False

        def wrap_pdu(self, pdu: Pdu) -> bytes:
            del pdu
            return b"req"

        def unwrap_message(self, data: bytes) -> Pdu | None:
            del data
            if self.mode == "auth":
                raise AuthenticationError("bad hmac")
            if self.mode == "proto":
                raise ProtocolError("corrupt")
            if self.mode == "report":
                self.engine_recovery_needed = True
                return None
            if self.mode == "non_response":
                return Pdu(PduType.GET, 42, 0, 0, ())
            return None

    sec = _ErrorSecurity()
    dispatcher = RequestDispatcher(client, security=sec, timeout=0.5, retries=0)
    loop = asyncio.get_running_loop()

    # Empty pending -> returns False (leaves datagram for queue)
    assert dispatcher._handle_inbound_datagram(b"raw") is False

    # ProtocolError is ignored, pending future remains open
    fut1: asyncio.Future[Pdu] = loop.create_future()
    dispatcher._pending[42] = fut1
    sec.mode = "proto"
    assert dispatcher._handle_inbound_datagram(b"bad") is True
    assert not fut1.done()

    # Non-RESPONSE PDU matching pending request_id sets ProtocolError
    sec.mode = "non_response"
    assert dispatcher._handle_inbound_datagram(b"get") is True
    with pytest.raises(ProtocolError, match="Expected RESPONSE PDU"):
        await fut1
    dispatcher._pending.clear()

    # AuthenticationError drops the unauthenticated datagram without failing pending futures
    fut2: asyncio.Future[Pdu] = loop.create_future()
    dispatcher._pending[43] = fut2
    sec.mode = "auth"
    assert dispatcher._handle_inbound_datagram(b"bad-auth") is True
    assert not fut2.done()
    dispatcher._pending.clear()

    # EngineRecoveryReportError fails all pending futures
    fut3: asyncio.Future[Pdu] = loop.create_future()
    dispatcher._pending[44] = fut3
    sec.mode = "report"
    assert dispatcher._handle_inbound_datagram(b"report") is True
    with pytest.raises(EngineRecoveryReportError):
        await fut3

    # Transport close fails all pending futures
    fut4: asyncio.Future[Pdu] = loop.create_future()
    dispatcher._pending[45] = fut4
    dispatcher._handle_transport_closed(OSError("closed"))
    with pytest.raises(TransportError, match="UDP client is closed"):
        await fut4


# ── PR 2 review fixes (Blockers #1-#3, Minors #4-#7) ─────────────────────────


class _TimeWindowDriftV3Agent(_V3LoopbackAgent):
    """SNMPv3 authPriv agent that jumps its clock forward after discovery."""

    def __init__(self, user: UsmUser, engine_id: bytes) -> None:
        super().__init__(user, engine_id)
        self.drifted = False
        self.reports_sent = 0

    def advance_clock(self, new_time: int) -> None:
        self.engine_time = new_time
        self.codec._adopt_engine_state(self.engine_id, self.engine_boots, new_time)
        self.drifted = True

    def datagram_received(self, data: bytes, addr: tuple[object, ...]) -> None:
        try:
            view = decode_v3_message(data)
            if not view.usm_params.engine_id:
                super().datagram_received(data, addr)
                return

            if self.drifted and abs(self.engine_time - view.usm_params.engine_time) > 150:
                # Send an authenticated cleartext usmStatsNotInTimeWindows REPORT
                # (RFC 3414 §3.2.7) carrying the authoritative engine_time.
                report_pdu = Pdu(
                    pdu_type=PduType.REPORT,
                    request_id=view.msg_id,
                    error_status=0,
                    error_index=0,
                    varbinds=(
                        RawVarBind(
                            oid=(1, 3, 6, 1, 6, 3, 15, 1, 1, 2, 0),
                            value=Counter32Value(self.reports_sent + 1),
                        ),
                    ),
                )
                scoped = encode_scoped_pdu(self.engine_id, b"", report_pdu)
                usm = UsmParams(
                    engine_id=self.engine_id,
                    engine_boots=self.engine_boots,
                    engine_time=self.engine_time,
                    username=self.user.username.encode(),
                    auth_params=b"\x00" * self.codec._auth_tag_len(),
                    priv_params=b"",
                )
                raw = encode_v3_message(
                    msg_id=view.msg_id,
                    msg_max_size=65507,
                    flags=MSG_FLAG_AUTH,
                    usm_params=usm,
                    msg_data_bytes=scoped,
                )
                reply = self.codec._stamp_auth(raw, self.engine_id)
                self.reports_sent += 1
                assert self.transport is not None
                self.transport.sendto(reply, addr)
                return

            super().datagram_received(data, addr)
        except Exception as exc:  # pragma: no cover - surfaced explicitly in test
            self.last_error = exc


@pytest.mark.asyncio
async def test_v3_manager_concurrent_requests_recover_together_from_not_in_time_windows() -> None:
    """Blocker #1: all concurrent sibling requests must recover together on epoch advance."""
    count = 6
    user = UsmUser(
        username="recoveruser",
        auth_protocol=AuthProtocol.SHA256,
        auth_key=b"auth-recover-secret",
        priv_protocol=PrivProtocol.AES128,
        priv_key=b"priv-recover-secret",
    )
    engine_id = b"\x80\x00\x1f\x88\x80\x11\x22\x33\x44"
    loop = asyncio.get_running_loop()
    agent = _TimeWindowDriftV3Agent(user, engine_id)
    transport, _ = await loop.create_datagram_endpoint(
        lambda: agent,
        local_addr=("127.0.0.1", 0),
    )
    try:
        port = transport.get_extra_info("sockname")[1]
        async with V3Manager(
            host="127.0.0.1",
            port=port,
            user=user,
            timeout=2.0,
            retries=0,
        ) as mgr:
            model = mgr._session._security
            assert isinstance(model, UsmModel)
            assert model.engine_recovery_epoch == 0

            # Jump the agent clock past the 150s window so all concurrent GETs
            # trigger usmStatsNotInTimeWindows and must recover together.
            agent.advance_clock(600)
            responses = await asyncio.gather(
                *(mgr.get(f"1.3.6.1.4.1.99999.3.{i}") for i in range(1, count + 1))
            )

        assert agent.last_error is None
        assert agent.reports_sent >= 1
        assert agent.requests_seen == count
        assert model.engine_recovery_epoch >= 1
        assert model.engine_recovery_needed is False
        for i, resp in enumerate(responses, start=1):
            assert resp.error_status is ErrorStatus.NO_ERROR
            assert resp.varbinds[0].oid == (1, 3, 6, 1, 4, 1, 99999, 3, i)
            assert resp.varbinds[0].value == IntegerValue(i * 10)
        assert mgr._session.dispatcher.issued_request_ids == frozenset()
    finally:
        transport.close()


@pytest.mark.asyncio
async def test_udp_client_unexpected_connection_lost_resets_state_and_raises() -> None:
    """Blocker #2: unexpected connection_lost clears state, resolves _closed, and fails I/O."""
    client = UdpClient("127.0.0.1", 161)
    await client.open()
    assert client.is_open is True

    protocol = client._protocol
    closed_future = client._closed
    assert protocol is not None
    assert closed_future is not None

    # Simulate unexpected transport loss with an exception.
    protocol.connection_lost(OSError("network interface down"))

    assert client.is_open is False
    assert client._transport is None
    assert client._protocol is None
    assert client._queue is None
    assert client._remote_addr is None
    # _closed must be resolved cleanly (no unretrieved exception).
    assert closed_future.done()
    assert closed_future.exception() is None

    with pytest.raises(TransportError, match="UDP client is not open"):
        await client.send(b"hello")
    with pytest.raises(TransportError, match="UDP client is closed"):
        await client.receive(timeout=0.1)

    # Also verify closing transport reports is_open == False and rejects send().
    await client.open()
    assert client._transport is not None
    client._transport.close()
    assert client.is_open is False
    with pytest.raises(TransportError, match="UDP client is not open"):
        await client.send(b"hello")
    await client.close()


@pytest.mark.asyncio
async def test_udp_client_non_transient_send_error_raises_transport_error() -> None:
    """Blocker #3: EMSGSIZE/non-transient errors raise TransportError; ECONNREFUSED ignored."""
    import errno

    client = UdpClient("127.0.0.1", 161)
    await client.open()
    try:
        # Real oversized UDP datagram triggers EMSGSIZE via error_received synchronously.
        with pytest.raises(TransportError, match="Failed to send UDP datagram") as exc_info:
            await client.send(b"x" * 70000)
        assert isinstance(exc_info.value.__cause__, OSError)
        assert exc_info.value.__cause__.errno == errno.EMSGSIZE

        assert client._protocol is not None
        # Transient ECONNREFUSED must be ignored without poisoning receive().
        client._protocol.error_received(OSError(errno.ECONNREFUSED, "Connection refused"))
        with pytest.raises(RequestTimeoutError):
            await client.receive(timeout=0.02)

        # Async non-transient error wakes pending receive() waiter with TransportError.
        waiter = asyncio.create_task(client.receive(timeout=1.0))
        await asyncio.sleep(0)
        client._protocol.error_received(OSError(errno.ENETUNREACH, "Network is unreachable"))
        with pytest.raises(TransportError, match="UDP transport error") as async_exc:
            await waiter
        assert isinstance(async_exc.value.__cause__, OSError)
        assert async_exc.value.__cause__.errno == errno.ENETUNREACH

        # Async non-transient error also fails multiplexed dispatcher pending futures.
        dispatcher = RequestDispatcher(
            client, security=CommunityModel("public"), timeout=1.0, retries=0
        )
        loop = asyncio.get_running_loop()
        pending_fut: asyncio.Future[Pdu] = loop.create_future()
        dispatcher._pending[777] = pending_fut
        client._protocol.error_received(OSError(errno.EHOSTUNREACH, "No route to host"))
        with pytest.raises(TransportError, match="UDP transport error"):
            await pending_fut
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_udp_client_route_probe_falls_back_from_unreachable_ipv6_to_ipv4(monkeypatch) -> None:
    """Blocker #3: unreachable IPv6 route probe fails fast and falls back to IPv4."""
    import errno

    from trishul_snmp.transport import udp as udp_mod

    real_loop = asyncio.get_running_loop()
    probed_families: list[int] = []

    async def _dual_stack_getaddrinfo(host: str, port: int, *, type: int, proto: int):
        del host, type, proto
        return [
            (
                socket.AF_INET6,
                socket.SOCK_DGRAM,
                socket.IPPROTO_UDP,
                "",
                ("2001:db8::1", port, 0, 0),
            ),
            (socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP, "", ("127.0.0.1", port)),
        ]

    def _fake_probe(family: int, socktype: int, proto: int, sockaddr: object) -> None:
        del socktype, proto, sockaddr
        probed_families.append(family)
        if family == socket.AF_INET6:
            raise OSError(errno.ENETUNREACH, "Network is unreachable")

    monkeypatch.setattr(real_loop, "getaddrinfo", _dual_stack_getaddrinfo)
    monkeypatch.setattr(udp_mod, "_probe_udp_route", _fake_probe)

    client = UdpClient("dualstack.example", 161)
    await client.open()
    try:
        assert probed_families == [socket.AF_INET6, socket.AF_INET]
        assert client.is_open is True
        assert client._remote_addr == ("127.0.0.1", 161)
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_send_raw_and_receive_drains_stale_queued_datagrams() -> None:
    """Minor #4: stale queued datagrams are discarded before send_raw_and_receive()."""
    loop = asyncio.get_running_loop()

    class _EchoProtocol(asyncio.DatagramProtocol):
        def __init__(self) -> None:
            self.transport: asyncio.DatagramTransport | None = None

        def connection_made(self, transport: asyncio.BaseTransport) -> None:
            self.transport = cast(asyncio.DatagramTransport, transport)

        def datagram_received(self, data: bytes, addr: tuple[object, ...]) -> None:
            assert self.transport is not None
            self.transport.sendto(b"fresh:" + data, addr)

    echo_transport, _ = await loop.create_datagram_endpoint(
        _EchoProtocol,
        local_addr=("127.0.0.1", 0),
    )
    try:
        port = echo_transport.get_extra_info("sockname")[1]
        client = UdpClient("127.0.0.1", port)
        dispatcher = RequestDispatcher(
            client,
            security=CommunityModel("public"),
            timeout=1.0,
            retries=0,
        )
        await client.open()
        try:
            assert client._protocol is not None
            # Inject two stale datagrams from the peer port into the client queue.
            client._protocol.datagram_received(b"stale-1", ("127.0.0.1", port))
            client._protocol.datagram_received(b"stale-2", ("127.0.0.1", port))

            reply = await dispatcher.send_raw_and_receive(b"probe")
            assert reply == b"fresh:probe"
        finally:
            await client.close()
    finally:
        echo_transport.close()


@pytest.mark.asyncio
async def test_udp_server_open_closes_transport_on_socket_buffer_error(monkeypatch) -> None:
    """Minor #5: UdpServer.open() must close transport if _apply_socket_buffers raises."""
    from trishul_snmp.transport import udp as udp_mod

    closed_transports: list[asyncio.DatagramTransport] = []
    real_loop = asyncio.get_running_loop()
    real_create = real_loop.create_datagram_endpoint

    async def _tracking_create(*args, **kwargs):
        transport, proto = await real_create(*args, **kwargs)
        orig_close = transport.close

        def _record_close() -> None:
            closed_transports.append(transport)
            orig_close()

        monkeypatch.setattr(transport, "close", _record_close)
        return transport, proto

    def _boom_buffers(*args, **kwargs) -> None:
        del args, kwargs
        raise OSError("setsockopt failed")

    monkeypatch.setattr(real_loop, "create_datagram_endpoint", _tracking_create)
    monkeypatch.setattr(udp_mod, "_apply_socket_buffers", _boom_buffers)

    server = UdpServer("127.0.0.1", 0, rcvbuf=65536)
    with pytest.raises(TransportError, match="Unable to bind UDP server socket"):
        await server.open()
    assert len(closed_transports) == 1
    assert server._transport is None


def test_in_memory_object_source_set_objects_is_atomic_on_mid_batch_error() -> None:
    """Minor #6: mid-batch InvalidOidError/UnknownSymbolError preserves sorted state."""
    from trishul_snmp.errors import InvalidOidError, UnknownSymbolError

    source = InMemoryObjectSource(
        objects=[
            ((1, 3, 6, 1, 2, 1, 1, 1, 0), OctetStringValue(b"sysDescr")),
            ((1, 3, 6, 1, 2, 1, 1, 5, 0), OctetStringValue(b"sysName")),
        ]
    )
    with pytest.raises(UnknownSymbolError):
        source.set_objects(
            [
                ("1.3.6.1.2.1.1.3.0", IntegerValue(3)),
                ("1.3.6.1.2.1.1.2.0", IntegerValue(2)),
                ("not-an-oid!!", IntegerValue(99)),
            ]
        )
    with pytest.raises(InvalidOidError):
        source.set_objects(
            [
                ("1.3.6.1.2.1.1.3.0", IntegerValue(3)),
                ((1, -1), IntegerValue(99)),
            ]
        )

    assert source.oids == (
        (1, 3, 6, 1, 2, 1, 1, 1, 0),
        (1, 3, 6, 1, 2, 1, 1, 5, 0),
    )
    assert list(source.oids) == sorted(source.oids)
    assert source.lookup_exact((1, 3, 6, 1, 2, 1, 1, 3, 0)) is None
    assert source.lookup_exact((1, 3, 6, 1, 2, 1, 1, 2, 0)) is None


@pytest.mark.asyncio
async def test_udp_client_drops_stray_source_port_but_accepts_multihomed_ip() -> None:
    """Minor #7: datagrams from wrong source ports are dropped; multi-homed source IPs accepted."""
    client = UdpClient("127.0.0.1", 161)
    await client.open()
    try:
        assert client._protocol is not None
        # Stray source port and malformed addr must be dropped.
        client._protocol.datagram_received(b"wrong-port", ("127.0.0.1", 9999))
        client._protocol.datagram_received(b"malformed", ("127.0.0.1",))
        # Different source IP with matching remote port (multi-homed agent) must be accepted.
        client._protocol.datagram_received(b"multihomed-ok", ("10.0.0.2", 161))

        received = await client.receive(timeout=0.2)
        assert received == b"multihomed-ok"
    finally:
        await client.close()
