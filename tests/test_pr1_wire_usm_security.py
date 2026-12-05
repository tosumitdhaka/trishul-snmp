"""Comprehensive tests for PR 1: wire/BER/ASN.1 hardening, USM security, V3 listener & responder."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

import pytest

from trishul_snmp.errors import AuthenticationError, ProtocolError
from trishul_snmp.notify.listener import V3NotificationListener
from trishul_snmp.notify.v3 import (
    DropReason,
    V3ReceiveVerdict,
    V3ReplayGuard,
    decode_v3_notification_message,
    encode_discovery_report,
    is_discovery_probe,
)
from trishul_snmp.responder.server import V2cResponder
from trishul_snmp.security.community import CommunityModel
from trishul_snmp.security.usm import (
    AuthProtocol,
    PrivProtocol,
    UsmLocalEngine,
    UsmModel,
    UsmUser,
)
from trishul_snmp.types import (
    Counter32Value,
    ErrorStatus,
    IntegerValue,
    NullValue,
    OctetStringValue,
    SocketAddress,
)
from trishul_snmp.wire.asn1 import (
    _decode_oid,
    _decode_signed_integer,
    _decode_unsigned_integer,
    _encode_oid,
    _encode_signed_integer,
    decode_value,
    encode_value,
)
from trishul_snmp.wire.ber import decode_length, encode_tlv
from trishul_snmp.wire.message import (
    SNMP_V1_VERSION,
    SNMP_V2C_VERSION,
    SnmpMessage,
    decode_message,
    encode_message,
)
from trishul_snmp.wire.pdu import (
    Pdu,
    PduType,
    RawVarBind,
    build_trap_pdu,
    decode_pdu,
    encode_pdu,
)
from trishul_snmp.wire.v3message import (
    MSG_FLAG_AUTH,
    MSG_FLAG_PRIV,
    UsmParams,
    decode_scoped_pdu,
    decode_v3_message,
    encode_scoped_pdu,
    encode_v3_message,
)

_ENGINE_ID = b"\x80\x00\x1f\x88\x80" + b"\x01" * 11
_OTHER_ENGINE_ID = b"\x80\x00\x1f\x88\x80" + b"\x02" * 11
_NOT_IN_TIME_WINDOWS_OID = (1, 3, 6, 1, 6, 3, 15, 1, 1, 2, 0)
_UNKNOWN_ENGINE_IDS_OID = (1, 3, 6, 1, 6, 3, 15, 1, 1, 4, 0)


class _FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@dataclass(frozen=True, slots=True)
class _FakeDatagram:
    data: bytes
    source_address: SocketAddress


class _FakeServer:
    def __init__(self, items: list[_FakeDatagram]) -> None:
        self._items = list(items)
        self.sent: list[tuple[bytes, SocketAddress]] = []

    async def receive(self) -> _FakeDatagram:
        return self._items.pop(0)

    async def sendto(self, data: bytes, addr: SocketAddress) -> None:
        self.sent.append((data, addr))


def _make_authpriv_user() -> UsmUser:
    return UsmUser(
        username="secuser",
        auth_protocol=AuthProtocol.SHA1,
        auth_key=b"authpass1234",
        priv_protocol=PrivProtocol.AES128,
        priv_key=b"privpass1234",
    )


def _make_authnopriv_user() -> UsmUser:
    return UsmUser(
        username="authuser",
        auth_protocol=AuthProtocol.SHA1,
        auth_key=b"authpass1234",
    )


def _make_model(
    user: UsmUser,
    *,
    engine_id: bytes = _ENGINE_ID,
    boots: int = 5,
    engine_time: int = 1000,
) -> UsmModel:
    model = UsmModel(user=user)
    model._engine_id = engine_id
    model._engine_boots = boots
    model._engine_time = engine_time
    return model


def _build_signed_v3_message(
    model: UsmModel,
    pdu: Pdu,
    *,
    flags: int,
    engine_id: bytes = _ENGINE_ID,
    engine_boots: int = 5,
    engine_time: int = 1000,
    msg_id: int = 1,
    encrypt: bool = False,
) -> bytes:
    scoped = encode_scoped_pdu(engine_id, b"", pdu)
    priv_params = b""
    msg_data = scoped
    if encrypt:
        priv_params, msg_data = model._encrypt_scoped_pdu(
            scoped, UsmLocalEngine(engine_id, engine_boots, engine_time)
        )
    auth_params = b"\x00" * model._auth_tag_len() if (flags & MSG_FLAG_AUTH) else b""
    raw = encode_v3_message(
        msg_id=msg_id,
        msg_max_size=65507,
        flags=flags,
        usm_params=UsmParams(
            engine_id=engine_id,
            engine_boots=engine_boots,
            engine_time=engine_time,
            username=model.user.username.encode(),
            auth_params=auth_params,
            priv_params=priv_params,
        ),
        msg_data_bytes=msg_data,
    )
    if flags & MSG_FLAG_AUTH:
        raw = model._stamp_auth(raw, engine_id)
    return raw


# ── PduType.REPORT = 0xA8 ────────────────────────────────────────────────────


def test_report_pdu_encode_decode_roundtrip() -> None:
    report = Pdu(
        pdu_type=PduType.REPORT,
        request_id=42,
        error_status=0,
        error_index=0,
        varbinds=(RawVarBind(oid=_NOT_IN_TIME_WINDOWS_OID, value=Counter32Value(7)),),
    )
    assert int(PduType.REPORT) == 0xA8
    encoded = encode_pdu(report)
    assert encoded[0] == 0xA8
    assert decode_pdu(encoded) == report

    scoped = encode_scoped_pdu(_ENGINE_ID, b"ctx", report)
    eid, ctx, decoded = decode_scoped_pdu(scoped)
    assert (eid, ctx, decoded) == (_ENGINE_ID, b"ctx", report)


# ── authPriv cleartext usmStatsNotInTimeWindows REPORT handling ──────────────


def test_authpriv_accepts_authenticated_cleartext_not_in_time_windows_report() -> None:
    model = _make_model(_make_authpriv_user(), boots=5, engine_time=1000)
    report_pdu = Pdu(
        pdu_type=PduType.REPORT,
        request_id=10,
        error_status=0,
        error_index=0,
        varbinds=(RawVarBind(oid=_NOT_IN_TIME_WINDOWS_OID, value=Counter32Value(3)),),
    )
    # authNoPriv (MSG_FLAG_AUTH set, MSG_FLAG_PRIV clear)
    raw = _build_signed_v3_message(
        model, report_pdu, flags=MSG_FLAG_AUTH, engine_boots=6, engine_time=200, encrypt=False
    )
    assert model.unwrap_message(raw) is None
    assert model.engine_recovery_needed is True
    assert model._engine_boots == 6
    assert model._engine_time == 200


def test_authpriv_rejects_authenticated_cleartext_non_report_pdu() -> None:
    model = _make_model(_make_authpriv_user(), boots=5, engine_time=1000)
    response_pdu = Pdu(
        pdu_type=PduType.RESPONSE,
        request_id=11,
        error_status=0,
        error_index=0,
        varbinds=(RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1, 1, 0), value=NullValue()),),
    )
    raw = _build_signed_v3_message(
        model, response_pdu, flags=MSG_FLAG_AUTH, engine_boots=5, engine_time=1000, encrypt=False
    )
    with pytest.raises(ProtocolError, match="Unencrypted non-REPORT"):
        model.unwrap_message(raw)


def test_authnopriv_rejects_encrypted_pdu() -> None:
    priv_model = _make_model(_make_authpriv_user(), boots=5, engine_time=1000)
    auth_only_user = UsmUser(
        username="secuser",
        auth_protocol=AuthProtocol.SHA1,
        auth_key=b"authpass1234",
    )
    auth_only_model = _make_model(auth_only_user, boots=5, engine_time=1000)
    pdu = Pdu(pdu_type=PduType.RESPONSE, request_id=12, error_status=0, error_index=0, varbinds=())
    raw = priv_model.wrap_pdu(pdu)
    with pytest.raises(ProtocolError, match="Encrypted PDU"):
        auth_only_model.unwrap_message(raw)


# ── RFC 3414 §3.2.7 timeliness, boot-latch, monotonic advance ────────────────


def test_unwrap_enforces_timeliness_boot_latch_and_monotonic_advance() -> None:
    model = _make_model(_make_authnopriv_user(), boots=5, engine_time=1000)
    resp = Pdu(pdu_type=PduType.RESPONSE, request_id=1, error_status=0, error_index=0, varbinds=())

    # Stale (>150s behind)
    stale = _build_signed_v3_message(
        model, resp, flags=MSG_FLAG_AUTH, engine_boots=5, engine_time=849
    )
    with pytest.raises(ProtocolError, match="window"):
        model.unwrap_message(stale)

    # Lower boots
    lower_boots = _build_signed_v3_message(
        model, resp, flags=MSG_FLAG_AUTH, engine_boots=4, engine_time=1000
    )
    with pytest.raises(ProtocolError, match="engineBoots"):
        model.unwrap_message(lower_boots)

    # Latched boots (2147483647)
    latched = _build_signed_v3_message(
        model, resp, flags=MSG_FLAG_AUTH, engine_boots=2147483647, engine_time=1000
    )
    with pytest.raises(ProtocolError, match="latched"):
        model.unwrap_message(latched)

    # RFC 3414 §3.2.7(b): authenticated forward jump >150s is accepted & latched
    forward_jump = _build_signed_v3_message(
        model, resp, flags=MSG_FLAG_AUTH, engine_boots=5, engine_time=1250
    )
    assert model.unwrap_message(forward_jump) == resp
    assert model._engine_time == 1250

    # After latching to 1250, a message >150s behind (1099) is rejected as stale
    stale_after_jump = _build_signed_v3_message(
        model, resp, flags=MSG_FLAG_AUTH, engine_boots=5, engine_time=1099
    )
    with pytest.raises(ProtocolError, match="window"):
        model.unwrap_message(stale_after_jump)

    # Within 150s behind the latched time (1100) is still accepted without rollback
    in_window_behind = _build_signed_v3_message(
        model, resp, flags=MSG_FLAG_AUTH, engine_boots=5, engine_time=1100
    )
    assert model.unwrap_message(in_window_behind) == resp
    assert model._engine_time == 1250

    # Higher boots (reboot) advances monotonically
    reboot = _build_signed_v3_message(
        model, resp, flags=MSG_FLAG_AUTH, engine_boots=6, engine_time=10
    )
    assert model.unwrap_message(reboot) == resp
    assert model._engine_boots == 6
    assert model._engine_time == 10


def test_inbound_report_requires_auth_and_monotonic_advance() -> None:
    model = _make_model(_make_authnopriv_user(), boots=5, engine_time=1000)
    report_pdu = Pdu(
        pdu_type=PduType.REPORT,
        request_id=1,
        error_status=0,
        error_index=0,
        varbinds=(RawVarBind(oid=_NOT_IN_TIME_WINDOWS_OID, value=Counter32Value(1)),),
    )

    # Older (boots, time) authenticated REPORT is ignored (no rollback)
    older = _build_signed_v3_message(
        model, report_pdu, flags=MSG_FLAG_AUTH, engine_boots=5, engine_time=999
    )
    assert model.unwrap_message(older) is None
    assert model.engine_recovery_needed is False
    assert model._engine_time == 1000

    # Latched boots REPORT is ignored
    latched = _build_signed_v3_message(
        model, report_pdu, flags=MSG_FLAG_AUTH, engine_boots=2147483647, engine_time=100
    )
    assert model.unwrap_message(latched) is None
    assert model.engine_recovery_needed is False

    # Unauthenticated REPORT on noAuthNoPriv user is ignored
    noauth_model = _make_model(UsmUser(username="noauth"), boots=5, engine_time=1000)
    unauth = _build_signed_v3_message(
        noauth_model, report_pdu, flags=0, engine_boots=9, engine_time=2000
    )
    assert noauth_model.unwrap_message(unauth) is None
    assert noauth_model.engine_recovery_needed is False


# ── noAuthPriv, auth tag length, auth flag parity ────────────────────────────


def test_noauthpriv_rejected_in_v3message_and_usmuser() -> None:
    with pytest.raises(ProtocolError, match="noAuthPriv"):
        UsmUser(
            username="bad",
            auth_protocol=AuthProtocol.NONE,
            priv_protocol=PrivProtocol.AES128,
            priv_key=b"secret123",
        )

    usm = UsmParams(_ENGINE_ID, 1, 1, b"u", b"", b"\x00" * 8)
    with pytest.raises(ProtocolError, match="noAuthPriv"):
        encode_v3_message(1, 65507, MSG_FLAG_PRIV, usm, encode_tlv(0x04, b"cipher"))

    # Raw BER with flags=MSG_FLAG_PRIV (0x02) must be rejected on decode
    header = encode_tlv(
        0x30,
        encode_value(IntegerValue(1))
        + encode_value(IntegerValue(65507))
        + encode_tlv(0x04, bytes([MSG_FLAG_PRIV]))
        + encode_value(IntegerValue(3)),
    )
    sp = encode_tlv(
        0x04,
        encode_tlv(
            0x30,
            encode_tlv(0x04, _ENGINE_ID)
            + encode_value(IntegerValue(1))
            + encode_value(IntegerValue(1))
            + encode_tlv(0x04, b"u")
            + encode_tlv(0x04, b"")
            + encode_tlv(0x04, b"\x00" * 8),
        ),
    )
    raw = encode_tlv(0x30, encode_value(IntegerValue(3)) + header + sp + encode_tlv(0x04, b"x"))
    with pytest.raises(ProtocolError, match="noAuthPriv"):
        decode_v3_message(raw)


def test_verify_auth_requires_exact_tag_length_and_auth_flag_parity() -> None:
    model = _make_model(_make_authnopriv_user(), boots=5, engine_time=1000)
    resp = Pdu(pdu_type=PduType.RESPONSE, request_id=1, error_status=0, error_index=0, varbinds=())

    # Auth flag clear for authNoPriv user -> ProtocolError
    unauth = _build_signed_v3_message(model, resp, flags=0, engine_boots=5, engine_time=1000)
    with pytest.raises(ProtocolError, match="authentication flag mismatch"):
        model.unwrap_message(unauth)

    # Truncated auth tag (6 bytes instead of 12) -> AuthenticationError
    scoped = encode_scoped_pdu(_ENGINE_ID, b"", resp)
    short_tag_raw = encode_v3_message(
        1,
        65507,
        MSG_FLAG_AUTH,
        UsmParams(_ENGINE_ID, 5, 1000, b"authuser", b"\x00" * 6, b""),
        scoped,
    )
    with pytest.raises(AuthenticationError, match="tag length mismatch"):
        model.unwrap_message(short_tag_raw)

    # Overlong auth tag (16 bytes instead of 12) -> AuthenticationError
    long_tag_raw = encode_v3_message(
        1,
        65507,
        MSG_FLAG_AUTH,
        UsmParams(_ENGINE_ID, 5, 1000, b"authuser", b"\x00" * 16, b""),
        scoped,
    )
    with pytest.raises(AuthenticationError, match="tag length mismatch"):
        model.unwrap_message(long_tag_raw)


# ── V3NotificationListener INFORM_REQUEST authoritative-engine rules ─────────


def test_v3_listener_inform_wrong_engine_id_sends_unknown_engine_report() -> None:
    user = _make_authnopriv_user()
    local_engine = UsmLocalEngine(_ENGINE_ID, engine_boots=10, engine_time=500)
    wrong_model = _make_model(user, engine_id=_OTHER_ENGINE_ID, boots=10, engine_time=500)
    right_model = _make_model(user, engine_id=_ENGINE_ID, boots=10, engine_time=500)

    inform = Pdu(
        pdu_type=PduType.INFORM_REQUEST,
        request_id=77,
        error_status=0,
        error_index=0,
        varbinds=(RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1, 3, 0), value=NullValue()),),
    )
    bad_inform = wrong_model.wrap_pdu(inform)
    good_inform = right_model.wrap_pdu(
        Pdu(
            pdu_type=PduType.INFORM_REQUEST,
            request_id=78,
            error_status=0,
            error_index=0,
            varbinds=inform.varbinds,
        )
    )

    server = _FakeServer(
        [
            _FakeDatagram(bad_inform, ("127.0.0.1", 50001)),
            _FakeDatagram(good_inform, ("127.0.0.1", 50002)),
        ]
    )

    async def scenario() -> None:
        listener = V3NotificationListener(user=user, local_engine=local_engine)
        listener._server = server  # type: ignore[attr-defined]
        event = await listener.receive()
        assert event.request_id == 78
        assert listener.drop_counts == {DropReason.UNKNOWN_ENGINE_ID: 1}

    asyncio.run(scenario())

    # First outbound datagram is usmStatsUnknownEngineIDs REPORT; second is INFORM RESPONSE
    assert len(server.sent) == 2
    report_view = decode_v3_message(server.sent[0][0])
    ctx_eid, _ctx, report_pdu = decode_scoped_pdu(report_view.msg_data_bytes)
    assert report_pdu.pdu_type is PduType.REPORT
    assert ctx_eid == local_engine.engine_id
    assert report_pdu.varbinds[0].oid == _UNKNOWN_ENGINE_IDS_OID
    assert report_pdu.varbinds[0].value == Counter32Value(1)


def test_v3_listener_inform_out_of_time_window_sends_not_in_time_windows_report() -> None:
    user = _make_authnopriv_user()
    local_engine = UsmLocalEngine(_ENGINE_ID, engine_boots=10, engine_time=500)
    stale_model = _make_model(user, engine_id=_ENGINE_ID, boots=10, engine_time=100)
    fresh_model = _make_model(user, engine_id=_ENGINE_ID, boots=10, engine_time=500)

    varbinds = (RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1, 3, 0), value=NullValue()),)
    stale_inform = stale_model.wrap_pdu(
        Pdu(
            pdu_type=PduType.INFORM_REQUEST,
            request_id=81,
            error_status=0,
            error_index=0,
            varbinds=varbinds,
        )
    )
    fresh_inform = fresh_model.wrap_pdu(
        Pdu(
            pdu_type=PduType.INFORM_REQUEST,
            request_id=82,
            error_status=0,
            error_index=0,
            varbinds=varbinds,
        )
    )

    server = _FakeServer(
        [
            _FakeDatagram(stale_inform, ("127.0.0.1", 50011)),
            _FakeDatagram(fresh_inform, ("127.0.0.1", 50012)),
        ]
    )

    async def scenario() -> None:
        listener = V3NotificationListener(user=user, local_engine=local_engine)
        listener._server = server  # type: ignore[attr-defined]
        event = await listener.receive()
        assert event.request_id == 82
        assert listener.drop_counts == {DropReason.OUTSIDE_TIME_WINDOW: 1}

    asyncio.run(scenario())

    assert len(server.sent) == 2
    report_view = decode_v3_message(server.sent[0][0])
    assert report_view.msg_flags[0] == MSG_FLAG_AUTH
    ctx_eid, _ctx, report_pdu = decode_scoped_pdu(report_view.msg_data_bytes)
    assert report_pdu.pdu_type is PduType.REPORT
    assert ctx_eid == local_engine.engine_id
    assert report_pdu.varbinds[0].oid == _NOT_IN_TIME_WINDOWS_OID
    assert report_pdu.varbinds[0].value == Counter32Value(1)


# ── V3ReplayGuard hardening ──────────────────────────────────────────────────


def test_replay_guard_noauthnopriv_exempt_and_authnopriv_dedup_and_lru() -> None:
    clock = _FakeClock(1000.0)
    guard = V3ReplayGuard(clock=clock, max_engines=2)

    # noAuthNoPriv exempt from timeliness even after 500s
    assert (
        guard.check(
            engine_id=_ENGINE_ID,
            engine_boots=0,
            engine_time=0,
            username="u",
            salt=b"",
            flags=0,
        )
        is V3ReceiveVerdict.ACCEPT
    )
    clock.advance(500.0)
    assert (
        guard.check(
            engine_id=_ENGINE_ID,
            engine_boots=0,
            engine_time=0,
            username="u",
            salt=b"",
            flags=0,
        )
        is V3ReceiveVerdict.ACCEPT
    )

    # Reject non-empty priv_params without MSG_FLAG_PRIV
    with pytest.raises(ProtocolError, match="priv_params"):
        guard.check(
            engine_id=_ENGINE_ID,
            engine_boots=1,
            engine_time=10,
            username="u",
            salt=b"\x01" * 8,
            flags=MSG_FLAG_AUTH,
        )

    # Reject non-empty auth_params without MSG_FLAG_AUTH
    with pytest.raises(ProtocolError, match="auth_params"):
        guard.check(
            engine_id=_ENGINE_ID,
            engine_boots=1,
            engine_time=10,
            username="u",
            salt=b"",
            flags=0,
            auth_params=b"\x01" * 12,
        )

    # Reject negative / latched boots & negative time
    assert (
        guard.check(
            engine_id=_ENGINE_ID,
            engine_boots=-1,
            engine_time=10,
            username="u",
            salt=b"",
            flags=MSG_FLAG_AUTH,
        )
        is V3ReceiveVerdict.ENGINE_BOOTS_REPLAY
    )
    assert (
        guard.check(
            engine_id=_ENGINE_ID,
            engine_boots=2147483647,
            engine_time=10,
            username="u",
            salt=b"",
            flags=MSG_FLAG_AUTH,
        )
        is V3ReceiveVerdict.ENGINE_BOOTS_REPLAY
    )
    assert (
        guard.check(
            engine_id=_ENGINE_ID,
            engine_boots=1,
            engine_time=-1,
            username="u",
            salt=b"",
            flags=MSG_FLAG_AUTH,
        )
        is V3ReceiveVerdict.OUTSIDE_TIME_WINDOW
    )

    # authNoPriv replay deduplication by (boots, time, msg_id, auth_params)
    assert (
        guard.check(
            engine_id=_ENGINE_ID,
            engine_boots=1,
            engine_time=100,
            username="u",
            salt=b"",
            flags=MSG_FLAG_AUTH,
            msg_id=42,
            auth_params=b"\xaa" * 12,
        )
        is V3ReceiveVerdict.ACCEPT
    )
    assert (
        guard.check(
            engine_id=_ENGINE_ID,
            engine_boots=1,
            engine_time=100,
            username="u",
            salt=b"",
            flags=MSG_FLAG_AUTH,
            msg_id=42,
            auth_params=b"\xaa" * 12,
        )
        is V3ReceiveVerdict.DUPLICATE_SALT
    )
    # Different msg_id / auth_params in the same second is accepted
    assert (
        guard.check(
            engine_id=_ENGINE_ID,
            engine_boots=1,
            engine_time=100,
            username="u",
            salt=b"",
            flags=MSG_FLAG_AUTH,
            msg_id=43,
            auth_params=b"\xbb" * 12,
        )
        is V3ReceiveVerdict.ACCEPT
    )

    # Monotonic baseline advance on in-window drift: +100s twice (>150s cumulative) stays valid
    assert (
        guard.check(
            engine_id=_ENGINE_ID,
            engine_boots=1,
            engine_time=200,
            username="u",
            salt=b"",
            flags=MSG_FLAG_AUTH,
            msg_id=44,
            auth_params=b"\xcc" * 12,
        )
        is V3ReceiveVerdict.ACCEPT
    )
    assert (
        guard.check(
            engine_id=_ENGINE_ID,
            engine_boots=1,
            engine_time=300,
            username="u",
            salt=b"",
            flags=MSG_FLAG_AUTH,
            msg_id=45,
            auth_params=b"\xdd" * 12,
        )
        is V3ReceiveVerdict.ACCEPT
    )

    # Bounded LRU eviction at max_engines=2
    for idx in range(5):
        eid = b"\x80\x00\x00\x00" + bytes([idx]) * 8
        assert (
            guard.check(
                engine_id=eid,
                engine_boots=1,
                engine_time=10,
                username="u",
                salt=b"\x01" * 8,
                flags=MSG_FLAG_AUTH | MSG_FLAG_PRIV,
            )
            is V3ReceiveVerdict.ACCEPT
        )
    assert len(guard._baselines) == 2
    assert len(guard._salt_caches) == 2


# ── Discovery probe & report ─────────────────────────────────────────────────


def test_discovery_probe_empty_varbinds_and_report_counter() -> None:
    model = UsmModel(user=UsmUser(username="probe"))
    probe = model._build_discovery_probe()
    view = decode_v3_message(probe)
    _eid, _ctx, pdu = decode_scoped_pdu(view.msg_data_bytes)
    assert pdu.varbinds == ()
    assert is_discovery_probe(probe) is True

    local_engine = UsmLocalEngine(_ENGINE_ID, engine_boots=3, engine_time=45)
    report1 = encode_discovery_report(probe, local_engine=local_engine, unknown_engine_ids_count=5)
    rep_view = decode_v3_message(report1)
    ctx_eid, _ctx, rep_pdu = decode_scoped_pdu(rep_view.msg_data_bytes)
    assert ctx_eid == _ENGINE_ID
    assert rep_pdu.varbinds[0].value == Counter32Value(5)

    # _parse_discovery_response validates expected_msg_id
    with pytest.raises(ProtocolError, match="msgID mismatch"):
        model._parse_discovery_response(report1, expected_msg_id=view.msg_id + 1)
    model._parse_discovery_response(report1, expected_msg_id=view.msg_id)
    assert model._engine_id == _ENGINE_ID


# ── Integer bounds, msg_id wrap, 3DES alignment ───────────────────────────────


def test_rfc_integer_bounds_msg_id_wrap_and_3des_alignment() -> None:
    with pytest.raises(ProtocolError, match="engine_boots"):
        UsmLocalEngine(_ENGINE_ID, engine_boots=-1, engine_time=0)
    with pytest.raises(ProtocolError, match="engine_time"):
        UsmLocalEngine(_ENGINE_ID, engine_boots=0, engine_time=(1 << 31))

    usm = UsmParams(_ENGINE_ID, 0, 0, b"u", b"", b"")
    scoped = encode_scoped_pdu(_ENGINE_ID, b"", Pdu(PduType.GET, 1, 0, 0, ()))
    with pytest.raises(ProtocolError, match="msgMaxSize"):
        encode_v3_message(1, 483, 0, usm, scoped)
    with pytest.raises(ProtocolError, match="msgID"):
        encode_v3_message(-1, 65507, 0, usm, scoped)

    with pytest.raises(ProtocolError, match="error-index"):
        encode_pdu(Pdu(PduType.GET, 1, 0, -1, ()))
    with pytest.raises(ProtocolError, match="non-repeaters"):
        encode_pdu(Pdu(PduType.GET_BULK, 1, -1, 5, ()))
    with pytest.raises(ProtocolError, match="max-repetitions"):
        encode_pdu(Pdu(PduType.GET_BULK, 1, 0, -2, ()))
    with pytest.raises(ProtocolError, match="specific-trap"):
        encode_pdu(
            build_trap_pdu(
                enterprise=(1, 3, 6, 1),
                agent_addr="127.0.0.1",
                generic_trap=6,
                specific_trap=(1 << 31),
                timestamp=0,
            )
        )

    # _msg_id_counter wraps modulo 2147483647
    m = _make_model(UsmUser(username="u"))
    m._msg_id_counter = (1 << 31) - 1
    assert m._next_msg_id() == 1

    # 3DES-EDE ciphertext alignment
    des3_user = UsmUser(
        username="t",
        auth_protocol=AuthProtocol.SHA1,
        auth_key=b"authpass123",
        priv_protocol=PrivProtocol.THREEDES_EDE,
        priv_key=b"privpass123",
    )
    des3_model = _make_model(des3_user)
    with pytest.raises(ProtocolError, match="multiple of 8"):
        des3_model._decrypt_3des_ede(encode_tlv(0x04, b""), b"\x00" * 8, _ENGINE_ID)
    with pytest.raises(ProtocolError, match="multiple of 8"):
        des3_model._decrypt_3des_ede(encode_tlv(0x04, b"12345"), b"\x00" * 8, _ENGINE_ID)


# ── BER / ASN.1 hardening ────────────────────────────────────────────────────


def test_ber_and_asn1_hardening() -> None:
    with pytest.raises(ProtocolError, match="0xFF"):
        decode_length(b"\xff\x01", 0)
    with pytest.raises(ProtocolError, match="too many octets"):
        decode_length(b"\x89" + b"\x01" * 9, 0)

    # Non-minimal signed integers and Integer32 bounds
    with pytest.raises(ProtocolError, match="not minimally encoded"):
        _decode_signed_integer(b"\x00\x01")
    with pytest.raises(ProtocolError, match="not minimally encoded"):
        _decode_signed_integer(b"\xff\x80")
    with pytest.raises(ProtocolError, match="Integer32"):
        _decode_signed_integer(b"\x01\x00\x00\x00\x00")
    with pytest.raises(ProtocolError, match="Integer32"):
        _encode_signed_integer(1 << 31)

    # Unsigned integer byte ceiling before int.from_bytes
    with pytest.raises(ProtocolError, match="exceeds maximum length"):
        _decode_unsigned_integer(b"\x01" + b"\x00" * 10, max_value=(1 << 64) - 1)

    # OID hardening: leading 0x80, >5-octet base-128, >128 arcs
    with pytest.raises(ProtocolError, match="leading 0x80"):
        _decode_oid(b"\x2b\x80\x01")
    with pytest.raises(ProtocolError, match="maximum length"):
        _decode_oid(b"\x2b\x81\x80\x80\x80\x80\x01")
    with pytest.raises(ProtocolError, match="128 arcs"):
        _decode_oid(b"\x2b" + b"\x01" * 127)
    with pytest.raises(ProtocolError, match="128 arcs"):
        _encode_oid((1, 3) + (1,) * 127)

    # Valid 128-arc OID succeeds
    oid_128 = (1, 3) + (1,) * 126
    assert _decode_oid(_encode_oid(oid_128)) == oid_128
    assert decode_value(encode_value(IntegerValue(-(1 << 31)))) == IntegerValue(-(1 << 31))


# ── wire/message.py version-first & version-vs-PDU compatibility ─────────────


def test_message_version_first_and_version_pdu_compatibility() -> None:
    # Version checked BEFORE community/PDU: bad community tag still reports version 3
    bad_v3 = encode_tlv(0x30, encode_tlv(0x02, b"\x03") + encode_tlv(0x02, b"\x00"))
    with pytest.raises(ProtocolError, match="Unsupported SNMP version 3"):
        decode_message(bad_v3)

    # v1 cannot carry GET_BULK, INFORM_REQUEST, SNMPV2_TRAP, REPORT
    for pdu_type in (
        PduType.GET_BULK,
        PduType.INFORM_REQUEST,
        PduType.SNMPV2_TRAP,
        PduType.REPORT,
    ):
        pdu = Pdu(pdu_type=pdu_type, request_id=1, error_status=0, error_index=0, varbinds=())
        with pytest.raises(ProtocolError, match="SNMPv1 cannot carry"):
            encode_message(SnmpMessage(SNMP_V1_VERSION, "public", pdu))
        raw = encode_tlv(
            0x30, encode_tlv(0x02, b"\x00") + encode_tlv(0x04, b"public") + encode_pdu(pdu)
        )
        with pytest.raises(ProtocolError, match="SNMPv1 cannot carry"):
            decode_message(raw)

    # v2c cannot carry v1 TRAP
    trap = build_trap_pdu(
        enterprise=(1, 3, 6, 1),
        agent_addr="127.0.0.1",
        generic_trap=0,
        specific_trap=0,
        timestamp=0,
    )
    with pytest.raises(ProtocolError, match="SNMPv2c cannot carry"):
        encode_message(SnmpMessage(SNMP_V2C_VERSION, "public", trap))
    raw_trap = encode_tlv(
        0x30, encode_tlv(0x02, b"\x01") + encode_tlv(0x04, b"public") + encode_pdu(trap)
    )
    with pytest.raises(ProtocolError, match="SNMPv2c cannot carry"):
        decode_message(raw_trap)


# ── V2cResponder hardening ───────────────────────────────────────────────────


def test_responder_bounds_and_too_big_on_get_getnext_set() -> None:
    with pytest.raises(ValueError, match="max_response_bytes"):
        V2cResponder(max_response_bytes=483)
    with pytest.raises(ValueError, match="max_response_bytes"):
        V2cResponder(max_response_bytes=65508)
    with pytest.raises(ValueError, match="max_bulk_varbinds"):
        V2cResponder(max_bulk_varbinds=-1)

    default_resp = V2cResponder()
    assert default_resp._max_response_bytes == 4096
    assert default_resp._max_bulk_varbinds == 256

    big_value = OctetStringValue(b"X" * 600)
    responder = V2cResponder(
        objects=[((1, 3, 6, 1, 2, 1, 1, 1, 0), big_value)],
        max_response_bytes=484,
        max_bulk_varbinds=3,
    )

    for pdu_type in (PduType.GET, PduType.GET_NEXT, PduType.SET):
        req_oid = (1, 3, 6, 1, 2, 1, 1, 1, 0) if pdu_type is not PduType.GET_NEXT else (1, 3, 6, 1)
        val = big_value if pdu_type is PduType.SET else NullValue()
        req = SnmpMessage(
            SNMP_V2C_VERSION,
            "public",
            Pdu(pdu_type, 99, 0, 0, (RawVarBind(req_oid, val),)),
        )
        out = responder._build_response_message(req)
        assert out is not None
        assert out.pdu.error_status == int(ErrorStatus.TOO_BIG)
        assert out.pdu.error_index == 0
        assert out.pdu.varbinds == ()

    # max_bulk_varbinds cap
    many_objects = [((1, 3, 6, 1, 4, 1, 99, i), IntegerValue(i)) for i in range(20)]
    bulk_responder = V2cResponder(objects=many_objects, max_bulk_varbinds=3)
    bulk_req = SnmpMessage(
        SNMP_V2C_VERSION,
        "public",
        Pdu(PduType.GET_BULK, 100, 0, 20, (RawVarBind((1, 3, 6, 1, 4, 1, 99), NullValue()),)),
    )
    bulk_out = bulk_responder._build_response_message(bulk_req)
    assert bulk_out is not None
    assert len(bulk_out.pdu.varbinds) == 3


# ── Secret hygiene & CommunityModel compare_digest ───────────────────────────


def test_usm_user_repr_hides_keys_and_community_model_compare_digest() -> None:
    user = _make_authpriv_user()
    text = repr(user)
    assert "authpass1234" not in text
    assert "privpass1234" not in text

    cm = CommunityModel("s3cr€t")
    pdu = Pdu(PduType.GET, 1, 0, 0, ())
    raw = cm.wrap_pdu(pdu)
    assert cm.unwrap_message(raw) == pdu
    assert CommunityModel("wrong").unwrap_message(raw) is None


def test_decode_v3_notification_rejects_stray_auth_or_priv_params() -> None:
    user = UsmUser(username="plain")
    trap = Pdu(
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=1,
        error_status=0,
        error_index=0,
        varbinds=(),
    )
    scoped = encode_scoped_pdu(_ENGINE_ID, b"", trap)
    with_auth_params = encode_v3_message(
        1, 65507, 0, UsmParams(_ENGINE_ID, 0, 0, b"plain", b"\x01", b""), scoped
    )
    with pytest.raises(ProtocolError, match="auth_params"):
        decode_v3_notification_message(with_auth_params, user=user)

    with_priv_params = encode_v3_message(
        1, 65507, 0, UsmParams(_ENGINE_ID, 0, 0, b"plain", b"", b"\x01"), scoped
    )
    with pytest.raises(ProtocolError, match="priv_params"):
        decode_v3_notification_message(with_priv_params, user=user)


def test_v3_listener_unknown_engine_id_reportable_wrong_username_no_enumeration() -> None:
    """Blocker #1: unknown engine_id reportable packet with wrong username still returns REPORT."""
    configured_user = _make_authnopriv_user()
    wrong_user = UsmUser(
        username="nonexistent",
        auth_protocol=AuthProtocol.SHA1,
        auth_key=b"wrongpass1234",
    )
    local_engine = UsmLocalEngine(_ENGINE_ID, engine_boots=10, engine_time=500)
    wrong_user_model = _make_model(
        wrong_user, engine_id=_OTHER_ENGINE_ID, boots=10, engine_time=500
    )
    right_model = _make_model(configured_user, engine_id=_ENGINE_ID, boots=10, engine_time=500)

    varbinds = (RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1, 3, 0), value=NullValue()),)
    wrong_user_inform = wrong_user_model.wrap_pdu(
        Pdu(
            pdu_type=PduType.INFORM_REQUEST,
            request_id=91,
            error_status=0,
            error_index=0,
            varbinds=varbinds,
        )
    )
    good_inform = right_model.wrap_pdu(
        Pdu(
            pdu_type=PduType.INFORM_REQUEST,
            request_id=92,
            error_status=0,
            error_index=0,
            varbinds=varbinds,
        )
    )

    server = _FakeServer(
        [
            _FakeDatagram(wrong_user_inform, ("127.0.0.1", 50021)),
            _FakeDatagram(good_inform, ("127.0.0.1", 50022)),
        ]
    )

    async def scenario() -> None:
        listener = V3NotificationListener(user=configured_user, local_engine=local_engine)
        listener._server = server  # type: ignore[attr-defined]
        event = await listener.receive()
        assert event.request_id == 92
        assert listener.drop_counts == {DropReason.UNKNOWN_ENGINE_ID: 1}

    asyncio.run(scenario())

    assert len(server.sent) == 2
    report_view = decode_v3_message(server.sent[0][0])
    ctx_eid, _ctx, report_pdu = decode_scoped_pdu(report_view.msg_data_bytes)
    assert report_pdu.pdu_type is PduType.REPORT
    assert report_pdu.request_id == 0
    assert ctx_eid == local_engine.engine_id
    assert report_pdu.varbinds[0].oid == _UNKNOWN_ENGINE_IDS_OID
    assert report_pdu.varbinds[0].value == Counter32Value(1)


def test_responder_oversized_community_drops_cleanly() -> None:
    """Minor #4: unsendable fallback (oversized community) returns None and is dropped."""
    oversized_community = "c" * 500
    responder = V2cResponder(
        objects=[((1, 3, 6, 1, 2, 1, 1, 1, 0), IntegerValue(1))],
        max_response_bytes=484,
    )

    get_req = SnmpMessage(
        SNMP_V2C_VERSION,
        oversized_community,
        Pdu(PduType.GET, 1, 0, 0, (RawVarBind((1, 3, 6, 1, 2, 1, 1, 1, 0), NullValue()),)),
    )
    assert responder._build_response_message(get_req) is None

    bulk_req = SnmpMessage(
        SNMP_V2C_VERSION,
        oversized_community,
        Pdu(PduType.GET_BULK, 2, 0, 5, (RawVarBind((1, 3, 6, 1), NullValue()),)),
    )
    assert responder._build_response_message(bulk_req) is None

    # End-to-end handle_request drops oversized community and serves the next valid request
    valid_req = SnmpMessage(
        SNMP_V2C_VERSION,
        "public",
        Pdu(PduType.GET, 3, 0, 0, (RawVarBind((1, 3, 6, 1, 2, 1, 1, 1, 0), NullValue()),)),
    )
    server = _FakeServer(
        [
            _FakeDatagram(encode_message(get_req), ("127.0.0.1", 51001)),
            _FakeDatagram(encode_message(bulk_req), ("127.0.0.1", 51002)),
            _FakeDatagram(encode_message(valid_req), ("127.0.0.1", 51003)),
        ]
    )

    async def scenario() -> None:
        responder._server = server  # type: ignore[attr-defined]
        await responder.handle_request()

    asyncio.run(scenario())
    assert len(server.sent) == 1
    sent_msg = decode_message(server.sent[0][0])
    assert sent_msg.pdu.request_id == 3


def test_replay_guard_rejects_noauthpriv_and_invalid_msg_id() -> None:
    """Minor #5: direct V3ReplayGuard.check rejects noAuthPriv and out-of-range msg_id."""
    guard = V3ReplayGuard()
    with pytest.raises(ProtocolError, match="noAuthPriv"):
        guard.check(
            engine_id=_ENGINE_ID,
            engine_boots=1,
            engine_time=10,
            username="u",
            salt=b"\x01" * 8,
            flags=MSG_FLAG_PRIV,
        )

    for bad_msg_id in (-1, 1 << 31):
        with pytest.raises(ProtocolError, match="msgID"):
            guard.check(
                engine_id=_ENGINE_ID,
                engine_boots=1,
                engine_time=10,
                username="u",
                salt=b"",
                flags=MSG_FLAG_AUTH,
                msg_id=bad_msg_id,
                auth_params=b"\xaa" * 12,
            )


def test_scoped_pdu_rejects_v1_trap_and_unwrap_rejects_stray_params() -> None:
    """Nits: v3 ScopedPDU rejects SNMPv1 TRAP; unwrap_message rejects stray auth/priv params."""
    v1_trap = build_trap_pdu(
        enterprise=(1, 3, 6, 1),
        agent_addr="127.0.0.1",
        generic_trap=0,
        specific_trap=0,
        timestamp=0,
    )
    with pytest.raises(ProtocolError, match="Trap-PDU"):
        encode_scoped_pdu(_ENGINE_ID, b"", v1_trap)

    raw_scoped_trap = encode_tlv(
        0x30,
        encode_tlv(0x04, _ENGINE_ID) + encode_tlv(0x04, b"") + encode_pdu(v1_trap),
    )
    with pytest.raises(ProtocolError, match="Trap-PDU"):
        decode_scoped_pdu(raw_scoped_trap)

    # UsmModel.unwrap_message rejects non-empty auth_params with MSG_FLAG_AUTH clear
    noauth_model = _make_model(UsmUser(username="plain"), boots=5, engine_time=1000)
    resp = Pdu(pdu_type=PduType.RESPONSE, request_id=1, error_status=0, error_index=0, varbinds=())
    scoped = encode_scoped_pdu(_ENGINE_ID, b"", resp)
    stray_auth = encode_v3_message(
        1, 65507, 0, UsmParams(_ENGINE_ID, 5, 1000, b"plain", b"\x01", b""), scoped
    )
    with pytest.raises(ProtocolError, match="auth_params"):
        noauth_model.unwrap_message(stray_auth)

    # UsmModel.unwrap_message rejects non-empty priv_params with MSG_FLAG_PRIV clear
    auth_model = _make_model(_make_authnopriv_user(), boots=5, engine_time=1000)
    stray_priv = encode_v3_message(
        1,
        65507,
        MSG_FLAG_AUTH,
        UsmParams(_ENGINE_ID, 5, 1000, b"authuser", b"\x00" * 12, b"\x02"),
        scoped,
    )
    with pytest.raises(ProtocolError, match="priv_params"):
        auth_model.unwrap_message(stray_priv)
