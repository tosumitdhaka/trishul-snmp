"""Regression tests for issues #56-#65."""

from __future__ import annotations

import asyncio
import socket
from unittest.mock import patch

import pytest

from trishul_snmp.errors import (
    AuthenticationError,
    ProtocolError,
    RequestTimeoutError,
    TransportError,
)
from trishul_snmp.manager.pool import SnmpClientPool
from trishul_snmp.mib.render import _parse_octet_display_hint, format_octet_display_hint
from trishul_snmp.responder.server import V2cResponder
from trishul_snmp.security.usm import AuthProtocol, UsmModel, UsmUser
from trishul_snmp.security.usm_crypto import (
    compute_auth_tag,
    decrypt_aes_cfb,
    encrypt_aes_cfb,
    verify_auth_tag,
)
from trishul_snmp.security.usm_keys import _LocalizedKeyCache
from trishul_snmp.transport.dispatcher import RequestDispatcher
from trishul_snmp.transport.pool import (
    SharedUdpTransport,
    _PendingCommunityRequest,
    _PendingDiscovery,
    _PendingV3Request,
)
from trishul_snmp.transport.udp import UdpClient, UdpServer
from trishul_snmp.types import IntegerValue, OctetStringValue
from trishul_snmp.wire.asn1 import _encode_ip_address
from trishul_snmp.wire.ber import decode_tlv, decode_tlv_view, encode_tlv
from trishul_snmp.wire.message import SnmpMessage, encode_message
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind, decode_pdu, encode_pdu
from trishul_snmp.wire.v3message import UsmParams, encode_scoped_pdu, encode_v3_message

# ── #56: SharedUdpTransport source IP validation ─────────────────────────────


def test_shared_udp_transport_rejects_cross_host_community_response() -> None:
    async def scenario() -> None:
        transport = SharedUdpTransport()
        loop = asyncio.get_running_loop()
        future: asyncio.Future[Pdu] = loop.create_future()
        transport._pending_v12[101] = _PendingCommunityRequest(
            request_id=101,
            peer_ip="192.0.2.10",
            peer_port=161,
            expected_version=1,
            expected_community_bytes=b"public",
            family=socket.AF_INET,
            future=future,
        )
        reply = encode_message(
            SnmpMessage(
                version=1,
                community="public",
                pdu=Pdu(
                    PduType.RESPONSE,
                    101,
                    0,
                    0,
                    (RawVarBind((1, 3, 6, 1, 2, 1, 1, 3, 0), IntegerValue(42)),),
                ),
            )
        )
        # Spoofed host on same port 161 must be ignored.
        transport._handle_inbound_datagram(reply, "192.0.2.99", 161)
        assert not future.done()

        # IPv4-mapped IPv6 address from the real peer must be normalized and accepted.
        transport._handle_inbound_datagram(reply, "::ffff:192.0.2.10", 161)
        assert future.done()
        pdu = await future
        assert pdu.request_id == 101

    asyncio.run(scenario())


def test_shared_udp_transport_rejects_cross_host_v3_and_discovery() -> None:
    async def scenario() -> None:
        transport = SharedUdpTransport()
        loop = asyncio.get_running_loop()
        user = UsmUser(username="ops", auth_protocol=AuthProtocol.NONE)
        model = UsmModel(user=user)
        model._engine_id = b"\x80\x00\x00\x01"
        model._engine_boots = 1
        model._engine_time = 10

        disc_fut: asyncio.Future[bytes] = loop.create_future()
        transport._pending_discovery[("198.51.100.1", 161, 77)] = _PendingDiscovery(
            family=socket.AF_INET, future=disc_fut
        )

        v3_fut: asyncio.Future[Pdu] = loop.create_future()
        transport._pending_v3[("198.51.100.1", 161, 88)] = _PendingV3Request(
            request_id=1,
            msg_id=88,
            peer_ip="198.51.100.1",
            peer_port=161,
            model=model,
            family=socket.AF_INET,
            future=v3_fut,
        )

        disc_msg = encode_v3_message(
            msg_id=77,
            msg_max_size=65507,
            flags=0,
            usm_params=UsmParams(b"\x80\x00\x00\x01", 1, 10, b"", b"", b""),
            msg_data_bytes=encode_scoped_pdu(
                b"\x80\x00\x00\x01", b"", Pdu(PduType.REPORT, 77, 0, 0, ())
            ),
        )
        v3_msg = encode_v3_message(
            msg_id=88,
            msg_max_size=65507,
            flags=0,
            usm_params=UsmParams(b"\x80\x00\x00\x01", 1, 10, b"ops", b"", b""),
            msg_data_bytes=encode_scoped_pdu(
                b"\x80\x00\x00\x01", b"", Pdu(PduType.RESPONSE, 1, 0, 0, ())
            ),
        )

        # Cross-host datagrams must be rejected.
        transport._handle_inbound_datagram(disc_msg, "198.51.100.2", 161)
        transport._handle_inbound_datagram(v3_msg, "198.51.100.2", 161)
        assert not disc_fut.done()
        assert not v3_fut.done()

        # Matching host resolves both.
        transport._handle_inbound_datagram(disc_msg, "198.51.100.1", 161)
        transport._handle_inbound_datagram(v3_msg, "198.51.100.1", 161)
        assert disc_fut.done()
        assert (await v3_fut).request_id == 1

    asyncio.run(scenario())


# ── #57: Isolated AuthenticationError in RequestDispatcher ───────────────────


def test_dispatcher_authentication_error_does_not_abort_unrelated_requests() -> None:
    class _AuthToggleSecurity:
        def __init__(self) -> None:
            self.fail_next = False
            self.engine_recovery_epoch = 0

        def wrap_pdu(self, pdu: Pdu) -> bytes:
            return encode_pdu(pdu)

        def unwrap_message(self, data: bytes) -> Pdu | None:
            if self.fail_next:
                self.fail_next = False
                raise AuthenticationError("spoofed bad HMAC")
            return decode_pdu(data)

    async def scenario() -> None:
        client = UdpClient("127.0.0.1", 161)
        sec = _AuthToggleSecurity()
        dispatcher = RequestDispatcher(client, security=sec, timeout=1.0, retries=0)
        loop = asyncio.get_running_loop()

        fut_a: asyncio.Future[Pdu] = loop.create_future()
        fut_b: asyncio.Future[Pdu] = loop.create_future()
        dispatcher._pending[10] = fut_a
        dispatcher._pending[20] = fut_b

        sec.fail_next = True
        assert dispatcher._handle_inbound_datagram(b"bad") is True
        assert not fut_a.done()
        assert not fut_b.done()

        # Legitimate responses still complete cleanly.
        resp_a = encode_pdu(Pdu(PduType.RESPONSE, 10, 0, 0, ()))
        resp_b = encode_pdu(Pdu(PduType.RESPONSE, 20, 0, 0, ()))
        assert dispatcher._handle_inbound_datagram(resp_a) is True
        assert dispatcher._handle_inbound_datagram(resp_b) is True
        assert (await fut_a).request_id == 10
        assert (await fut_b).request_id == 20

    asyncio.run(scenario())


# ── #58: _handle_family_closed fails _pending_discovery futures ──────────────


def test_shared_udp_transport_family_close_fails_discovery_futures() -> None:
    async def scenario() -> None:
        transport = SharedUdpTransport()
        loop = asyncio.get_running_loop()
        v4_disc: asyncio.Future[bytes] = loop.create_future()
        v6_disc: asyncio.Future[bytes] = loop.create_future()
        v4_c: asyncio.Future[Pdu] = loop.create_future()
        v4_v3: asyncio.Future[Pdu] = loop.create_future()
        transport._pending_discovery[("192.0.2.1", 161, 1)] = _PendingDiscovery(
            socket.AF_INET, v4_disc
        )
        transport._pending_discovery[("::1", 161, 2)] = _PendingDiscovery(socket.AF_INET6, v6_disc)
        transport._pending_v12[1] = _PendingCommunityRequest(
            request_id=1,
            peer_ip="192.0.2.1",
            peer_port=161,
            expected_version=1,
            expected_community_bytes=b"public",
            family=socket.AF_INET,
            future=v4_c,
        )
        transport._pending_v3[("192.0.2.1", 161, 3)] = _PendingV3Request(
            request_id=2,
            msg_id=3,
            peer_ip="192.0.2.1",
            peer_port=161,
            model=UsmModel(user=UsmUser(username="ops")),
            family=socket.AF_INET,
            future=v4_v3,
        )

        transport._handle_family_closed(socket.AF_INET, OSError("boom"))
        for fut in (v4_disc, v4_c, v4_v3):
            assert fut.done()
            with pytest.raises(TransportError, match="closed"):
                await fut
        # Unrelated family discovery remains pending.
        assert not v6_disc.done()
        assert ("192.0.2.1", 161, 1) not in transport._pending_discovery
        assert 1 not in transport._pending_v12
        assert ("192.0.2.1", 161, 3) not in transport._pending_v3

    asyncio.run(scenario())


# ── #59 & #62: context_name in peer cache key + shared Ku LRU cache ──────────


def test_pool_v3_peer_state_separates_contexts_and_shares_ku_cache() -> None:
    pool = SnmpClientPool()
    user = UsmUser(
        username="netops",
        auth_protocol=AuthProtocol.SHA256,
        auth_key=b"super-secret-passphrase",
    )
    state_a = pool._get_v3_peer_state(host="192.0.2.1", port=161, user=user, context_name=b"vrf-a")
    state_b = pool._get_v3_peer_state(host="192.0.2.1", port=161, user=user, context_name=b"vrf-b")
    state_a2 = pool._get_v3_peer_state(host="192.0.2.1", port=161, user=user, context_name=b"vrf-a")

    assert state_a is not state_b
    assert state_a is state_a2
    assert state_a.model.context_name == b"vrf-a"
    assert state_b.model.context_name == b"vrf-b"
    assert state_a.model._ku_cache is state_b.model._ku_cache
    assert isinstance(state_a.model._ku_cache, _LocalizedKeyCache)

    # Ku derived once across distinct contexts/hosts sharing credentials.
    with patch("trishul_snmp.security.usm._password_to_ku", return_value=b"\x11" * 32) as mock_kdf:
        ku1 = state_a.model._ku(user.auth_key)
        ku2 = state_b.model._ku(user.auth_key)
        assert ku1 == ku2 == b"\x11" * 32
        assert mock_kdf.call_count == 1


# ── #60: Binary search bulk response truncation ──────────────────────────────


def test_bulk_response_truncation_packs_maximum_varbinds() -> None:
    varbinds = tuple(
        RawVarBind(
            oid=(1, 3, 6, 1, 2, 1, 2, 2, 1, 2, i),
            value=OctetStringValue(f"GigabitEthernet0/{i}".encode()),
        )
        for i in range(1, 21)
    )
    msg = SnmpMessage(
        version=1,
        community="public",
        pdu=Pdu(PduType.RESPONSE, 1, 0, 0, varbinds),
    )
    # Pick a budget that fits 15 varbinds, not 16.
    fit_15 = len(
        encode_message(SnmpMessage(1, "public", Pdu(PduType.RESPONSE, 1, 0, 0, varbinds[:15])))
    )
    fit_16 = len(
        encode_message(SnmpMessage(1, "public", Pdu(PduType.RESPONSE, 1, 0, 0, varbinds[:16])))
    )
    assert fit_15 < fit_16

    responder = V2cResponder(communities=("public",), max_response_bytes=fit_15)
    result = responder._truncate_bulk_response_with_bytes(msg)
    assert result is not None
    truncated, encoded = result
    assert len(truncated.pdu.varbinds) == 15
    assert len(encoded) == fit_15


# ── #61: Strict IPv4 parsing + UdpServer.open() lock ─────────────────────────


@pytest.mark.parametrize(
    "bad_ip",
    [
        "01.2.3.4",
        "1.02.3.4",
        "1.2.3",
        "1.2.3.4.5",
        " 1.2.3.4",
        "1.2.3.4 ",
        "-1.2.3.4",
        "1.2.3.²",
        "--1.2.3.4",
        "+1.2.3.4",
        "-0.0.0.0",
    ],
)
def test_encode_ip_address_rejects_non_canonical_inputs(bad_ip: str) -> None:
    with pytest.raises(
        ProtocolError,
        match="Invalid IPv4 address|four octets|non-numeric octet|between 0 and 255",
    ):
        _encode_ip_address(bad_ip)


def test_encode_ip_address_accepts_canonical_ipv4() -> None:
    assert _encode_ip_address("192.0.2.1") == b"\xc0\x00\x02\x01"


def test_udp_server_concurrent_open_binds_once() -> None:
    async def scenario() -> None:
        server = UdpServer("127.0.0.1", 0)
        try:
            await asyncio.gather(server.open(), server.open(), server.open())
            assert server.local_address is not None
        finally:
            await server.close()

    asyncio.run(scenario())


# ── #63: Zero-copy decode_tlv_view & backwards-compatible decode_tlv ─────────


def test_decode_tlv_view_zero_copy_and_compat() -> None:
    payload = encode_tlv(0x04, b"hello-snmp")
    tag_v, view, end_v = decode_tlv_view(payload, 0)
    tag_b, raw, end_b = decode_tlv(payload, 0)
    assert tag_v == tag_b == 0x04
    assert isinstance(view, memoryview)
    assert isinstance(raw, bytes)
    assert bytes(view) == raw == b"hello-snmp"
    assert end_v == end_b == len(payload)


# ── #64: Incremental 3-slice HMAC verify & cached _username_bytes ────────────


def test_verify_auth_tag_incremental_matches_compute_and_rejects_tamper() -> None:
    key = b"\xaa" * 20
    prefix = b"\x30\x20hello"
    tag_len = 12
    for suffix in (b"world\x00\x01", b"world" * 900):
        zeroed = prefix + b"\x00" * tag_len + suffix
        tag = compute_auth_tag(AuthProtocol.SHA1, key, zeroed)
        raw = prefix + tag + suffix

        verify_auth_tag(AuthProtocol.SHA1, key, raw, len(prefix), tag)
        with pytest.raises(AuthenticationError):
            verify_auth_tag(
                AuthProtocol.SHA1, key, prefix + tag + b"X" + suffix[1:], len(prefix), tag
            )


def test_aes_cfb_round_trip_with_cached_crypto_imports() -> None:
    key = b"\x33" * 16
    pt = b"snmpv3-scoped-pdu-payload"
    salt, enc = encrypt_aes_cfb(key, 16, pt, 1, 100)
    assert decrypt_aes_cfb(key, 16, enc, salt, 1, 100) == pt


def test_usm_model_caches_username_bytes() -> None:
    model = UsmModel(user=UsmUser(username="monitor"))
    assert model._username_bytes == b"monitor"


# ── #65: _parse_octet_display_hint LRU cache, single decode_v3_message, call_later, iter_bulkwalk


def test_parse_octet_display_hint_is_cached_and_immutable() -> None:
    _parse_octet_display_hint.cache_clear()
    first = _parse_octet_display_hint("1x:")
    second = _parse_octet_display_hint("1x:")
    assert isinstance(first, tuple)
    assert first is second
    assert _parse_octet_display_hint.cache_info().hits >= 1
    assert format_octet_display_hint("1x:", b"\xaa\xbb\xcc") == "aa:bb:cc"


def test_unwrap_message_skips_decode_when_view_supplied() -> None:
    from trishul_snmp.wire.v3message import decode_v3_message

    model = UsmModel(user=UsmUser(username="ops"))
    model._engine_id = b"\x80\x00\x00\x02"
    msg = encode_v3_message(
        msg_id=5,
        msg_max_size=65507,
        flags=0,
        usm_params=UsmParams(b"\x80\x00\x00\x02", 1, 10, b"ops", b"", b""),
        msg_data_bytes=encode_scoped_pdu(
            b"\x80\x00\x00\x02", b"", Pdu(PduType.RESPONSE, 9, 0, 0, ())
        ),
    )
    view = decode_v3_message(msg)
    with patch(
        "trishul_snmp.security.usm.decode_v3_message",
        side_effect=AssertionError("should not re-decode"),
    ):
        pdu = model.unwrap_message(msg, _view=view)
    assert pdu is not None
    assert pdu.request_id == 9


def test_iter_bulkwalk_returns_iter_walk_directly() -> None:
    pool = SnmpClientPool()
    gen = pool.iter_bulkwalk("127.0.0.1", "1.3.6.1.2.1.1", community="public")
    assert getattr(gen, "__qualname__", None) == "SnmpClientPool.iter_walk"


def test_dispatcher_call_later_timeout() -> None:
    class _SilentClient(UdpClient):
        @property
        def is_open(self) -> bool:
            return True

        async def send(self, data: bytes) -> None:
            return None

    async def scenario() -> None:
        client = _SilentClient("127.0.0.1", 161)
        dispatcher = RequestDispatcher(
            client, security=UsmModel(user=UsmUser("u")), timeout=0.05, retries=0
        )
        with pytest.raises(RequestTimeoutError):
            await dispatcher._send_and_await_attempt(123, b"\x30\x00")

    asyncio.run(scenario())


def test_decode_pdu_and_helpers_from_bytearray_and_memoryview() -> None:
    """Exercise zero-copy bytearray/memoryview paths across pdu.py and ber.py."""
    from trishul_snmp.types import IpAddressValue, OctetStringValue, TimeTicksValue
    from trishul_snmp.wire.ber import decode_tlv_view, encode_tlv
    from trishul_snmp.wire.pdu import (
        Pdu,
        PduType,
        RawVarBind,
        _decode_integer_from,
        _decode_ip_address_from,
        _decode_oid_from,
        _decode_timeticks_from,
        _decode_varbind,
        _decode_varbind_list,
        _encode_varbind,
        decode_pdu,
        encode_pdu,
    )

    # 1. Response PDU with multiple varbinds (also triggers long-form BER length >= 0x80).
    long_val = OctetStringValue(b"x" * 160)
    resp_pdu = Pdu(
        pdu_type=PduType.RESPONSE,
        request_id=42,
        error_status=0,
        error_index=0,
        varbinds=(
            RawVarBind((1, 3, 6, 1, 2, 1, 1, 1, 0), long_val),
            RawVarBind((1, 3, 6, 1, 2, 1, 1, 3, 0), TimeTicksValue(12345)),
        ),
    )
    raw_resp = encode_pdu(resp_pdu)
    for buf in (bytearray(raw_resp), memoryview(raw_resp)):
        decoded = decode_pdu(buf)
        assert decoded == resp_pdu

    # 2. SNMPv1 Trap-PDU from bytearray and memoryview (covers _decode_oid_from,
    # _decode_ip_address_from, _decode_integer_from, _decode_timeticks_from, _decode_varbind_list).
    trap_pdu = Pdu(
        pdu_type=PduType.TRAP,
        request_id=0,
        error_status=0,
        error_index=0,
        varbinds=(RawVarBind((1, 3, 6, 1, 4, 1, 9999, 1, 0), IpAddressValue("10.0.0.1")),),
        enterprise=(1, 3, 6, 1, 4, 1, 9999),
        agent_addr="192.0.2.10",
        generic_trap=6,
        specific_trap=7,
        timestamp=98765,
    )
    raw_trap = encode_pdu(trap_pdu)
    for buf in (bytearray(raw_trap), memoryview(raw_trap)):
        decoded_trap = decode_pdu(buf)
        assert decoded_trap == trap_pdu

    # 3. Direct helper calls on bytearray/memoryview + error branches.
    vb = RawVarBind((1, 3, 6, 1, 2, 1, 1, 5, 0), OctetStringValue(b"host"))
    raw_vb = _encode_varbind(vb)
    decoded_vb, off = _decode_varbind(bytearray(raw_vb), 0)
    assert decoded_vb == vb and off == len(raw_vb)

    with pytest.raises(ProtocolError, match="Expected VarBind SEQUENCE"):
        _decode_varbind(bytearray(b"\x05\x00"), 0)
    with pytest.raises(ProtocolError, match="Expected INTEGER tag"):
        _decode_integer_from(bytearray(b"\x05\x00"), 0)
    with pytest.raises(ProtocolError, match="Expected OBJECT IDENTIFIER"):
        _decode_oid_from(bytearray(b"\x05\x00"), 0)
    with pytest.raises(ProtocolError, match="Expected IpAddress"):
        _decode_ip_address_from(bytearray(b"\x05\x00"), 0)
    with pytest.raises(ProtocolError, match="Expected TimeTicks"):
        _decode_timeticks_from(bytearray(b"\x05\x00"), 0)
    with pytest.raises(ProtocolError, match="Expected VarBindList SEQUENCE"):
        _decode_varbind_list(bytearray(b"\x05\x00"), 0)
    with pytest.raises(ProtocolError, match="Expected VarBind SEQUENCE"):
        _decode_varbind_list(bytearray(encode_tlv(0x30, b"\x05\x00")), 0)
    with pytest.raises(ProtocolError, match="Expected OBJECT IDENTIFIER"):
        _decode_varbind_list(bytearray(encode_tlv(0x30, encode_tlv(0x30, b"\x05\x00"))), 0)
    bad_vb_trailing = encode_tlv(0x30, encode_tlv(0x30, raw_vb[2:] + b"\x05\x00"))
    with pytest.raises(ProtocolError, match="Unexpected trailing BER content"):
        _decode_varbind_list(bytearray(bad_vb_trailing), 0)

    # 4. decode_tlv_view long-form and truncation error branches.
    long_tlv = encode_tlv(0x04, b"a" * 130)
    tag, view, end = decode_tlv_view(bytearray(long_tlv), 0)
    assert tag == 0x04 and bytes(view) == b"a" * 130 and end == len(long_tlv)

    with pytest.raises(ProtocolError, match="BER tag is truncated"):
        decode_tlv_view(bytearray(), 0)
    with pytest.raises(ProtocolError, match="BER length is truncated"):
        decode_tlv_view(bytearray(b"\x04"), 0)
    with pytest.raises(ProtocolError, match="BER content is truncated"):
        decode_tlv_view(bytearray(b"\x04\x05abc"), 0)
