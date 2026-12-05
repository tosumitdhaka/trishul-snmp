from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass
from unittest.mock import patch

import pytest

from trishul_snmp import (
    ErrorStatus,
    IntegerValue,
    V3NotificationListener,
    V3Notifier,
)
from trishul_snmp.errors import TransportError
from trishul_snmp.notify.v3 import DropReason, classify_v3_unmatched, is_discovery_probe
from trishul_snmp.security.usm import (
    AuthProtocol,
    PrivProtocol,
    UsmLocalEngine,
    UsmModel,
    UsmUser,
)
from trishul_snmp.transport.dispatcher import RequestDispatcher
from trishul_snmp.types import NullValue, SocketAddress
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind
from trishul_snmp.wire.v3message import (
    MSG_FLAG_REPORTABLE,
    UsmParams,
    V3MessageView,
    decode_v3_message,
    encode_scoped_pdu,
    encode_v3_message,
)


def _make_user(*, level: str, username: str = "listener") -> UsmUser:
    md5_len = hashlib.md5(b"").digest_size
    if level == "noAuthNoPriv":
        return UsmUser(username=username, auth_protocol=AuthProtocol.NONE)
    if level == "authNoPriv":
        return UsmUser(
            username=username,
            auth_protocol=AuthProtocol.MD5,
            auth_key=b"\xaa" * md5_len,
            auth_key_localized=True,
        )
    if level == "authPriv":
        return UsmUser(
            username=username,
            auth_protocol=AuthProtocol.MD5,
            auth_key=b"\xaa" * md5_len,
            auth_key_localized=True,
            priv_protocol=PrivProtocol.AES128,
            priv_key=b"privpassword12345",
        )
    raise AssertionError(f"unexpected test security level: {level}")


def _make_local_engine(fill: int, *, boots: int = 7, time: int = 111) -> UsmLocalEngine:
    return UsmLocalEngine(
        engine_id=b"\x80\x00\x01\x02\x03" + bytes([fill]) * 12,
        engine_boots=boots,
        engine_time=time,
    )


def _make_passphrase_user() -> UsmUser:
    """authPriv user with passphrases so the RFC 3414 KDF actually runs."""
    return UsmUser(
        username="listener",
        auth_protocol=AuthProtocol.MD5,
        auth_key=b"authpassword1",
        priv_protocol=PrivProtocol.AES128,
        priv_key=b"privpassword1",
    )


class _FakeClock:
    def __init__(self, *, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _FakeUdpSendOnlyClient:
    def __init__(self, sent: list[bytes] | None = None) -> None:
        self.sent = sent if sent is not None else []

    async def open(self) -> None:
        pass

    async def close(self) -> None:
        pass

    async def send(self, data: bytes) -> None:
        self.sent.append(data)

    async def receive(self, timeout: float) -> bytes:
        del timeout
        raise AssertionError("no response expected")


def _skip_if_udp_restricted(exc: Exception) -> None:
    cause = exc.__cause__
    if isinstance(cause, OSError) and cause.errno in {1, 13}:
        pytest.skip(f"UDP sockets are not permitted in this environment: {cause}")


def _listener_port(listener: V3NotificationListener) -> int:
    local = listener.local_address
    assert local is not None
    return local[1]


def _make_raw_notification(
    *,
    user: UsmUser,
    pdu_type: PduType,
    request_id: int,
    username: str | None = None,
    local_engine: UsmLocalEngine | None = None,
    peer_engine: UsmLocalEngine | None = None,
) -> bytes:
    selected_user = (
        user if username is None else _make_user(level="noAuthNoPriv", username=username)
    )
    model = UsmModel(user=selected_user, local_engine=local_engine)
    if peer_engine is not None:
        model._engine_id = peer_engine.engine_id
        model._engine_boots = peer_engine.engine_boots
        model._engine_time = peer_engine.engine_time
    return model.wrap_pdu(
        Pdu(
            pdu_type=pdu_type,
            request_id=request_id,
            error_status=0,
            error_index=0,
            varbinds=(RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1, 1, 0), value=IntegerValue(7)),),
        )
    )


@dataclass(frozen=True, slots=True)
class _FakeDatagram:
    data: bytes
    source_address: SocketAddress


class _FakeServer:
    def __init__(self, items: list[_FakeDatagram | Exception]) -> None:
        self._items = list(items)
        self.sent: list[tuple[bytes, SocketAddress]] = []
        self.local_address: SocketAddress | None = ("127.0.0.1", 40162)

    async def receive(self) -> _FakeDatagram:
        item = self._items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    async def sendto(self, data: bytes, addr: SocketAddress) -> None:
        self.sent.append((data, addr))


@pytest.mark.parametrize(
    ("level", "fill"),
    [
        ("noAuthNoPriv", 0x11),
        ("authNoPriv", 0x22),
        ("authPriv", 0x33),
    ],
)
def test_v3_notification_listener_receives_trap_event(level: str, fill: int) -> None:
    async def scenario() -> None:
        user = _make_user(level=level)
        listener_engine = _make_local_engine(fill + 1)
        sender_engine = _make_local_engine(fill + 2)
        try:
            async with V3NotificationListener(
                host="127.0.0.1",
                port=0,
                user=user,
                local_engine=listener_engine,
            ) as listener:
                async with V3Notifier(
                    host="127.0.0.1",
                    port=_listener_port(listener),
                    user=user,
                    local_engine=sender_engine,
                    timeout=0.2,
                    retries=0,
                ) as notifier:
                    send_task = asyncio.create_task(
                        notifier.send_trap(
                            "1.3.6.1.6.3.1.1.5.3",
                            varbinds=[("1.3.6.1.2.1.2.2.1.1.7", IntegerValue(7))],
                            uptime=123,
                        )
                    )
                    event = await asyncio.wait_for(listener.receive(), timeout=1.0)
                    request_id = await send_task
        except Exception as exc:
            _skip_if_udp_restricted(exc)
            raise

        assert event.community is None
        assert event.snmp_version == "3"
        assert event.username == "listener"
        assert event.security_level == level
        assert event.pdu_type == "snmpv2-trap"
        assert event.request_id == request_id
        assert event.source_host == "127.0.0.1"
        assert event.source_port > 0
        assert event.authoritative_engine_id == sender_engine.engine_id
        assert event.context_engine_id == sender_engine.engine_id

    asyncio.run(scenario())


def test_v3_notification_listener_acknowledges_authpriv_informs() -> None:
    async def scenario() -> None:
        user = _make_user(level="authPriv")
        listener_engine = _make_local_engine(0x44, boots=13, time=456)
        notifier_engine = _make_local_engine(0x45, boots=2, time=33)
        try:
            async with V3NotificationListener(
                host="127.0.0.1",
                port=0,
                user=user,
                local_engine=listener_engine,
            ) as listener:
                async with V3Notifier(
                    host="127.0.0.1",
                    port=_listener_port(listener),
                    user=user,
                    local_engine=notifier_engine,
                    timeout=1.0,
                    retries=0,
                ) as notifier:
                    inform_task = asyncio.create_task(
                        notifier.send_inform(
                            "1.3.6.1.6.3.1.1.5.3",
                            varbinds=[("1.3.6.1.2.1.2.2.1.1.7", IntegerValue(7))],
                            uptime=55,
                        )
                    )
                    event = await asyncio.wait_for(listener.receive(), timeout=2.0)
                    response = await asyncio.wait_for(inform_task, timeout=2.0)
        except Exception as exc:
            _skip_if_udp_restricted(exc)
            raise

        assert event.is_inform is True
        assert event.security_level == "authPriv"
        assert event.authoritative_engine_id == listener_engine.engine_id
        assert event.context_engine_id == listener_engine.engine_id
        assert response.error_status is ErrorStatus.NO_ERROR
        assert response.request_id == event.request_id

    asyncio.run(scenario())


def test_v3_notification_listener_skips_wrong_user_and_bad_auth() -> None:
    user = _make_user(level="authNoPriv", username="good")
    other_user = _make_user(level="authNoPriv", username="other")
    peer_engine = _make_local_engine(0x55)
    listener_engine = _make_local_engine(0x56)
    valid = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=3,
        local_engine=peer_engine,
    )
    wrong_user = _make_raw_notification(
        user=other_user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=1,
        local_engine=peer_engine,
    )
    downgraded = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=2,
        username="good",
        local_engine=peer_engine,
    )
    view = decode_v3_message(valid)
    invalid_reportable = encode_v3_message(
        view.msg_id,
        view.msg_max_size,
        view.msg_flags[0] | MSG_FLAG_REPORTABLE,
        UsmParams(
            engine_id=listener_engine.engine_id,
            engine_boots=listener_engine.engine_boots,
            engine_time=listener_engine.engine_time,
            username=view.usm_params.username,
            auth_params=b"\x00" * 12,
            priv_params=view.usm_params.priv_params,
        ),
        view.msg_data_bytes,
    )
    invalid_reportable = UsmModel(user=user)._stamp_auth(
        invalid_reportable, listener_engine.engine_id
    )
    bad_auth = (
        valid[: view.auth_params_offset]
        + bytes([valid[view.auth_params_offset] ^ 0xFF])
        + valid[view.auth_params_offset + 1 :]
    )
    server = _FakeServer(
        [
            _FakeDatagram(data=wrong_user, source_address=("127.0.0.1", 40000)),
            _FakeDatagram(data=downgraded, source_address=("127.0.0.1", 40001)),
            _FakeDatagram(data=invalid_reportable, source_address=("127.0.0.1", 40002)),
            _FakeDatagram(data=bad_auth, source_address=("127.0.0.1", 40003)),
            _FakeDatagram(data=valid, source_address=("127.0.0.1", 40004)),
        ]
    )

    async def scenario() -> None:
        listener = V3NotificationListener(user=user, local_engine=_make_local_engine(0x56))
        listener._server = server  # type: ignore[attr-defined]
        event = await listener.receive()

        assert event.request_id == 3
        assert event.source_address == ("127.0.0.1", 40004)
        assert server.sent == []

    asyncio.run(scenario())


def test_v3_notification_listener_responds_to_discovery_probe() -> None:
    user = _make_user(level="noAuthNoPriv")
    listener_engine = _make_local_engine(0x66, boots=9, time=222)
    probe = UsmModel(user=user)._build_discovery_probe()
    valid = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=4,
        local_engine=_make_local_engine(0x67),
    )
    server = _FakeServer(
        [
            _FakeDatagram(data=probe, source_address=("127.0.0.1", 40010)),
            _FakeDatagram(data=valid, source_address=("127.0.0.1", 40011)),
        ]
    )

    async def scenario() -> None:
        listener = V3NotificationListener(user=user, local_engine=listener_engine)
        listener._server = server  # type: ignore[attr-defined]
        event = await listener.receive()

        assert event.request_id == 4
        assert len(server.sent) == 1
        response, addr = server.sent[0]
        assert addr == ("127.0.0.1", 40010)
        view = decode_v3_message(response)
        assert view.usm_params.engine_id == listener_engine.engine_id
        assert view.usm_params.engine_boots == listener_engine.engine_boots
        assert view.usm_params.engine_time == listener_engine.engine_time

    asyncio.run(scenario())


def test_v3_notification_listener_exported_from_package() -> None:
    import trishul_snmp

    assert trishul_snmp.V3NotificationListener is V3NotificationListener


def test_v3_notification_listener_anext_re_raises_transport_when_not_closed() -> None:
    async def scenario() -> None:
        listener = V3NotificationListener(
            user=_make_user(level="noAuthNoPriv"),
            local_engine=_make_local_engine(0x77),
        )
        listener._server = _FakeServer([TransportError("boom")])  # type: ignore[attr-defined]
        with pytest.raises(TransportError, match="boom"):
            await listener.__anext__()

    asyncio.run(scenario())


def test_v3_notification_listener_drops_replayed_authpriv_trap() -> None:
    user = _make_user(level="authPriv")
    replayed = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=11,
        local_engine=_make_local_engine(0x42, boots=5, time=100),
    )
    fresh = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=12,
        local_engine=_make_local_engine(0x42, boots=5, time=101),
    )
    server = _FakeServer(
        [
            _FakeDatagram(data=replayed, source_address=("127.0.0.1", 40020)),
            _FakeDatagram(data=replayed, source_address=("127.0.0.1", 40021)),
            _FakeDatagram(data=fresh, source_address=("127.0.0.1", 40022)),
        ]
    )

    async def scenario() -> None:
        listener = V3NotificationListener(user=user, local_engine=_make_local_engine(0x43))
        listener._server = server  # type: ignore[attr-defined]
        first_event = await listener.receive()
        second_event = await listener.receive()

        # the identical replay is dropped, only the fresh trap surfaces
        assert first_event.request_id == 11
        assert second_event.request_id == 12
        assert second_event.source_address == ("127.0.0.1", 40022)

    asyncio.run(scenario())


def test_v3_notification_listener_accepts_distinct_salts_with_advancing_time() -> None:
    user = _make_user(level="authPriv")
    first = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=21,
        local_engine=_make_local_engine(0x51, boots=5, time=100),
    )
    second = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=22,
        local_engine=_make_local_engine(0x51, boots=5, time=101),
    )
    server = _FakeServer(
        [
            _FakeDatagram(data=first, source_address=("127.0.0.1", 40030)),
            _FakeDatagram(data=second, source_address=("127.0.0.1", 40031)),
        ]
    )

    async def scenario() -> None:
        listener = V3NotificationListener(user=user, local_engine=_make_local_engine(0x52))
        listener._server = server  # type: ignore[attr-defined]
        first_event = await listener.receive()
        second_event = await listener.receive()

        assert first_event.request_id == 21
        assert second_event.request_id == 22

    asyncio.run(scenario())


def test_v3_notification_listener_drops_out_of_window_time() -> None:
    user = _make_user(level="authPriv")
    first = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=31,
        local_engine=_make_local_engine(0x61, boots=5, time=100),
    )
    stale = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=32,
        local_engine=_make_local_engine(0x61, boots=5, time=1100),
    )
    fresh = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=33,
        local_engine=_make_local_engine(0x61, boots=5, time=101),
    )
    server = _FakeServer(
        [
            _FakeDatagram(data=first, source_address=("127.0.0.1", 40040)),
            _FakeDatagram(data=stale, source_address=("127.0.0.1", 40041)),
            _FakeDatagram(data=fresh, source_address=("127.0.0.1", 40042)),
        ]
    )

    async def scenario() -> None:
        listener = V3NotificationListener(user=user, local_engine=_make_local_engine(0x62))
        listener._server = server  # type: ignore[attr-defined]
        first_event = await listener.receive()
        second_event = await listener.receive()

        assert first_event.request_id == 31
        # the out-of-window datagram is dropped, the fresh one surfaces
        assert second_event.request_id == 33

    asyncio.run(scenario())


def test_v3_notification_listener_accepts_higher_boots_reboot() -> None:
    user = _make_user(level="authPriv")
    before_reboot = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=41,
        local_engine=_make_local_engine(0x71, boots=5, time=100),
    )
    after_reboot = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=42,
        local_engine=_make_local_engine(0x71, boots=6, time=100),
    )
    server = _FakeServer(
        [
            _FakeDatagram(data=before_reboot, source_address=("127.0.0.1", 40050)),
            _FakeDatagram(data=after_reboot, source_address=("127.0.0.1", 40051)),
        ]
    )

    async def scenario() -> None:
        listener = V3NotificationListener(user=user, local_engine=_make_local_engine(0x72))
        listener._server = server  # type: ignore[attr-defined]
        first_event = await listener.receive()
        second_event = await listener.receive()

        assert first_event.request_id == 41
        assert second_event.request_id == 42

    asyncio.run(scenario())


def test_v3_notification_listener_does_not_ack_replayed_inform() -> None:
    user = _make_user(level="authPriv")
    receiver_engine = _make_local_engine(0x81, boots=13, time=456)
    replayed = _make_raw_notification(
        user=user,
        pdu_type=PduType.INFORM_REQUEST,
        request_id=51,
        peer_engine=receiver_engine,
    )
    fresh = _make_raw_notification(
        user=user,
        pdu_type=PduType.INFORM_REQUEST,
        request_id=52,
        peer_engine=_make_local_engine(0x81, boots=13, time=457),
    )
    server = _FakeServer(
        [
            _FakeDatagram(data=replayed, source_address=("127.0.0.1", 40060)),
            _FakeDatagram(data=replayed, source_address=("127.0.0.1", 40061)),
            _FakeDatagram(data=fresh, source_address=("127.0.0.1", 40062)),
        ]
    )

    async def scenario() -> None:
        listener = V3NotificationListener(user=user, local_engine=receiver_engine)
        listener._server = server  # type: ignore[attr-defined]
        first_event = await listener.receive()
        second_event = await listener.receive()

        assert first_event.request_id == 51
        assert second_event.request_id == 52
        # exactly one ack per accepted inform; the replayed one gets none
        assert len(server.sent) == 2

    asyncio.run(scenario())


def test_v3_notification_listener_counts_replay_drops_under_shared_taxonomy() -> None:
    user = _make_user(level="authPriv")
    dropped: list[tuple[DropReason, SocketAddress, bytes]] = []

    def on_error(reason: DropReason, addr: SocketAddress, prefix: bytes) -> None:
        dropped.append((reason, addr, prefix))

    replayed = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=61,
        local_engine=_make_local_engine(0x91, boots=5, time=100),
    )
    fresh = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=62,
        local_engine=_make_local_engine(0x91, boots=5, time=101),
    )
    server = _FakeServer(
        [
            _FakeDatagram(data=replayed, source_address=("127.0.0.1", 40070)),
            _FakeDatagram(data=replayed, source_address=("127.0.0.1", 40071)),
            _FakeDatagram(data=replayed, source_address=("127.0.0.1", 40072)),
            _FakeDatagram(data=fresh, source_address=("127.0.0.1", 40073)),
        ]
    )

    async def scenario() -> None:
        listener = V3NotificationListener(
            user=user,
            local_engine=_make_local_engine(0x92),
            on_error=on_error,
        )
        listener._server = server  # type: ignore[attr-defined]
        first_event = await listener.receive()
        second_event = await listener.receive()

        assert first_event.request_id == 61
        assert second_event.request_id == 62
        assert listener.dropped == 2
        assert listener.drop_counts == {DropReason.DUPLICATE_SALT: 2}
        assert sum(listener.drop_counts.values()) == listener.dropped
        assert dropped == [
            (DropReason.DUPLICATE_SALT, ("127.0.0.1", 40071), replayed[:8]),
            (DropReason.DUPLICATE_SALT, ("127.0.0.1", 40072), replayed[:8]),
        ]

    asyncio.run(scenario())


def test_v3_notification_listener_counts_decode_and_auth_drops() -> None:
    user = _make_user(level="authNoPriv", username="good")
    other_user = _make_user(level="authNoPriv", username="other")
    peer_engine = _make_local_engine(0x95)
    valid = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=71,
        local_engine=peer_engine,
    )
    view = decode_v3_message(valid)
    bad_auth = (
        valid[: view.auth_params_offset]
        + bytes([valid[view.auth_params_offset] ^ 0xFF])
        + valid[view.auth_params_offset + 1 :]
    )
    wrong_user = _make_raw_notification(
        user=other_user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=72,
        local_engine=peer_engine,
    )
    server = _FakeServer(
        [
            _FakeDatagram(data=b"not-snmp", source_address=("127.0.0.1", 40080)),
            _FakeDatagram(data=bad_auth, source_address=("127.0.0.1", 40081)),
            _FakeDatagram(data=wrong_user, source_address=("127.0.0.1", 40082)),
            _FakeDatagram(data=valid, source_address=("127.0.0.1", 40083)),
        ]
    )

    async def scenario() -> None:
        listener = V3NotificationListener(user=user, local_engine=_make_local_engine(0x96))
        listener._server = server  # type: ignore[attr-defined]
        event = await listener.receive()

        assert event.request_id == 71
        assert listener.dropped == 3
        assert listener.drop_counts == {
            DropReason.UNDECODABLE_BER: 1,
            DropReason.AUTHENTICATION_FAILED: 1,
            DropReason.WRONG_USER: 1,
        }
        assert sum(listener.drop_counts.values()) == listener.dropped

    asyncio.run(scenario())


def test_v3_notification_listener_decodes_header_once_per_datagram(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user(level="noAuthNoPriv")
    peer_engine = _make_local_engine(0x41)
    probe = UsmModel(user=user)._build_discovery_probe()
    wrong_user = _make_raw_notification(
        user=_make_user(level="noAuthNoPriv", username="other"),
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=1,
        local_engine=peer_engine,
    )
    valid = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=2,
        local_engine=peer_engine,
    )
    server = _FakeServer(
        [
            _FakeDatagram(data=probe, source_address=("127.0.0.1", 40010)),
            _FakeDatagram(data=wrong_user, source_address=("127.0.0.1", 40011)),
            _FakeDatagram(data=b"not-snmp", source_address=("127.0.0.1", 40012)),
            _FakeDatagram(data=valid, source_address=("127.0.0.1", 40013)),
        ]
    )

    calls = 0
    real_decode = decode_v3_message

    def counting(data: bytes) -> V3MessageView:
        nonlocal calls
        calls += 1
        return real_decode(data)

    monkeypatch.setattr("trishul_snmp.notify.v3.decode_v3_message", counting)

    async def scenario() -> None:
        listener = V3NotificationListener(user=user, local_engine=_make_local_engine(0x42))
        listener._server = server  # type: ignore[attr-defined]
        event = await listener.receive()

        assert event.request_id == 2
        assert event.source_address == ("127.0.0.1", 40013)
        assert len(server.sent) == 1  # exactly one report for the discovery probe
        assert calls == 4

    asyncio.run(scenario())


def test_v3_notification_listener_decode_count_scales_with_datagrams(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user(level="noAuthNoPriv")
    peer_engine = _make_local_engine(0x44)
    first = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=21,
        local_engine=peer_engine,
    )
    second = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=22,
        local_engine=peer_engine,
    )
    server = _FakeServer(
        [
            _FakeDatagram(data=first, source_address=("127.0.0.1", 40020)),
            _FakeDatagram(data=second, source_address=("127.0.0.1", 40021)),
        ]
    )

    calls = 0
    real_decode = decode_v3_message

    def counting(data: bytes) -> V3MessageView:
        nonlocal calls
        calls += 1
        return real_decode(data)

    monkeypatch.setattr("trishul_snmp.notify.v3.decode_v3_message", counting)

    async def scenario() -> None:
        listener = V3NotificationListener(user=user, local_engine=_make_local_engine(0x45))
        listener._server = server  # type: ignore[attr-defined]
        first_event = await listener.receive()
        second_event = await listener.receive()

        assert first_event.request_id == 21
        assert second_event.request_id == 22
        assert calls == 2

    asyncio.run(scenario())


def test_classify_v3_unmatched_accepts_raw_bytes() -> None:
    user = _make_user(level="noAuthNoPriv")
    peer_engine = _make_local_engine(0x46)
    raw = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=7,
        local_engine=peer_engine,
    )

    assert (
        classify_v3_unmatched(raw, user=_make_user(level="noAuthNoPriv", username="other"))
        is DropReason.WRONG_USER
    )
    assert classify_v3_unmatched(b"not-snmp", user=user) is DropReason.UNDECODABLE_BER


def test_v3_notification_listener_drops_matching_user_non_notification() -> None:
    user = _make_user(level="noAuthNoPriv")
    peer_engine = _make_local_engine(0x47)
    listener_engine = _make_local_engine(0x48)
    get_message = _make_raw_notification(
        user=user,
        pdu_type=PduType.GET,
        request_id=5,
        peer_engine=listener_engine,
    )
    valid = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=6,
        local_engine=peer_engine,
    )
    server = _FakeServer(
        [
            _FakeDatagram(data=get_message, source_address=("127.0.0.1", 40030)),
            _FakeDatagram(data=valid, source_address=("127.0.0.1", 40031)),
        ]
    )

    async def scenario() -> None:
        listener = V3NotificationListener(user=user, local_engine=_make_local_engine(0x48))
        listener._server = server  # type: ignore[attr-defined]
        event = await listener.receive()

        assert event.request_id == 6
        assert listener.dropped == 1
        assert listener.drop_counts == {DropReason.NOT_NOTIFICATION: 1}

    asyncio.run(scenario())


def test_is_discovery_probe_rejects_probe_shaped_variants() -> None:
    user = _make_user(level="noAuthNoPriv")
    probe = UsmModel(user=user)._build_discovery_probe()
    view = decode_v3_message(probe)

    with_context = encode_v3_message(
        view.msg_id,
        view.msg_max_size,
        view.msg_flags[0],
        view.usm_params,
        encode_scoped_pdu(
            b"\x80\x00\x01\x02\x03",
            b"",
            Pdu(
                pdu_type=PduType.GET,
                request_id=1,
                error_status=0,
                error_index=0,
                varbinds=(RawVarBind(oid=(1, 3, 6, 1, 6, 3, 15, 1, 1, 4, 0), value=NullValue()),),
            ),
        ),
    )
    too_many_varbinds = encode_v3_message(
        view.msg_id,
        view.msg_max_size,
        view.msg_flags[0],
        view.usm_params,
        encode_scoped_pdu(
            b"",
            b"",
            Pdu(
                pdu_type=PduType.GET,
                request_id=1,
                error_status=0,
                error_index=0,
                varbinds=(
                    RawVarBind(oid=(1, 3, 6, 1, 6, 3, 15, 1, 1, 4, 0), value=NullValue()),
                    RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1, 1, 0), value=NullValue()),
                ),
            ),
        ),
    )

    assert is_discovery_probe(with_context) is False
    assert is_discovery_probe(too_many_varbinds) is False
    assert is_discovery_probe(probe) is True


def test_v3_notification_listener_reuses_codec_key_caches() -> None:
    """Two packets for one user/engine must derive localized keys once each."""
    user = _make_passphrase_user()
    peer_engine = _make_local_engine(0x31)
    first = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=81,
        local_engine=peer_engine,
    )
    second = _make_raw_notification(
        user=user,
        pdu_type=PduType.SNMPV2_TRAP,
        request_id=82,
        local_engine=peer_engine,
    )
    server = _FakeServer(
        [
            _FakeDatagram(data=first, source_address=("127.0.0.1", 41020)),
            _FakeDatagram(data=second, source_address=("127.0.0.1", 41021)),
        ]
    )

    ku_calls: list[bytes] = []
    codec_localized_size: list[int] = []

    async def scenario() -> None:
        listener = V3NotificationListener(user=user, local_engine=_make_local_engine(0x32))
        listener._server = server  # type: ignore[attr-defined]
        real_ku = listener._codec._ku

        def counting(password: bytes) -> bytes:
            ku_calls.append(password)
            return real_ku(password)

        listener._codec._ku = counting  # type: ignore[method-assign]
        first_event = await listener.receive()
        second_event = await listener.receive()

        assert first_event.request_id == 81
        assert second_event.request_id == 82
        codec_localized_size.append(len(listener._codec._localized_cache))

    asyncio.run(scenario())

    # auth + priv passphrase-to-key derivation, once each — not once per packet
    assert len(ku_calls) == 2
    assert set(ku_calls) == {b"authpassword1", b"privpassword1"}
    assert codec_localized_size == [2]


def test_v3_notification_listener_discovery_report_engine_time_advances() -> None:
    """Discovery REPORTs carry configured engineTime advanced with the clock."""
    user = _make_user(level="noAuthNoPriv")
    listener_engine = _make_local_engine(0x41, time=100)
    clock = _FakeClock(start=1000.0)
    probe = UsmModel(user=user)._build_discovery_probe()

    def trap(request_id: int) -> bytes:
        return _make_raw_notification(
            user=user,
            pdu_type=PduType.SNMPV2_TRAP,
            request_id=request_id,
            local_engine=_make_local_engine(0x50 + request_id),
        )

    server = _FakeServer(
        [
            _FakeDatagram(data=probe, source_address=("127.0.0.1", 41030)),
            _FakeDatagram(data=trap(1), source_address=("127.0.0.1", 41031)),
            _FakeDatagram(data=probe, source_address=("127.0.0.1", 41032)),
            _FakeDatagram(data=trap(2), source_address=("127.0.0.1", 41033)),
            _FakeDatagram(data=probe, source_address=("127.0.0.1", 41034)),
            _FakeDatagram(data=trap(3), source_address=("127.0.0.1", 41035)),
        ]
    )

    async def scenario() -> None:
        listener = V3NotificationListener(user=user, local_engine=listener_engine, clock=clock)
        listener._server = server  # type: ignore[attr-defined]
        await listener.receive()
        clock.advance(149.0)
        await listener.receive()
        clock.advance(2.0)
        await listener.receive()

    asyncio.run(scenario())

    report_times = [decode_v3_message(data).usm_params.engine_time for data, _addr in server.sent]
    assert report_times == [100, 249, 251]


def test_v3_notification_listener_inform_response_engine_time_advances() -> None:
    """Inform RESPONSEs carry configured engineTime advanced with the clock."""
    user = _make_user(level="noAuthNoPriv")
    listener_engine = _make_local_engine(0x61, time=100)
    clock = _FakeClock(start=1000.0)

    def inform(request_id: int) -> bytes:
        return _make_raw_notification(
            user=user,
            pdu_type=PduType.INFORM_REQUEST,
            request_id=request_id,
            peer_engine=listener_engine,
        )

    server = _FakeServer(
        [
            _FakeDatagram(data=inform(1), source_address=("127.0.0.1", 41040)),
            _FakeDatagram(data=inform(2), source_address=("127.0.0.1", 41041)),
            _FakeDatagram(data=inform(3), source_address=("127.0.0.1", 41042)),
        ]
    )

    async def scenario() -> None:
        listener = V3NotificationListener(user=user, local_engine=listener_engine, clock=clock)
        listener._server = server  # type: ignore[attr-defined]
        await listener.receive()
        clock.advance(149.0)
        await listener.receive()
        clock.advance(2.0)
        await listener.receive()

    asyncio.run(scenario())

    ack_times = [decode_v3_message(data).usm_params.engine_time for data, _addr in server.sent]
    assert ack_times == [100, 249, 251]


def test_v3notifier_trap_engine_time_advances_with_monotonic_clock() -> None:
    """Repeated traps carry increasing engineTime anchored to a monotonic clock."""
    user = _make_user(level="noAuthNoPriv")
    notifier_engine = _make_local_engine(0x01, time=100)
    clock = _FakeClock(start=1000.0)
    sent: list[bytes] = []

    async def scenario() -> None:
        with patch("trishul_snmp.security.usm.time.monotonic", clock):
            notifier = V3Notifier(
                host="127.0.0.1",
                port=162,
                user=user,
                local_engine=notifier_engine,
                timeout=0.2,
                retries=0,
            )
            fake_client = _FakeUdpSendOnlyClient(sent)
            notifier._session._client = fake_client  # type: ignore[attr-defined]
            notifier._session._dispatcher = RequestDispatcher(  # type: ignore[attr-defined]
                fake_client,
                security=notifier._session._security,
                timeout=0.2,
                retries=0,
            )
            await notifier.open()
            await notifier.send_trap("1.3.6.1.6.3.1.1.5.3", uptime=1)
            clock.advance(149.0)
            await notifier.send_trap("1.3.6.1.6.3.1.1.5.3", uptime=2)
            clock.advance(2.0)
            await notifier.send_trap("1.3.6.1.6.3.1.1.5.3", uptime=3)
            await notifier.close()

    asyncio.run(scenario())

    times = [decode_v3_message(data).usm_params.engine_time for data in sent]
    assert times == [100, 249, 251]


def test_v3_notification_listener_accepts_advancing_trap_engine_time() -> None:
    """A sender advancing engineTime with the same clock stays inside the window."""
    user = _make_user(level="authPriv")
    clock = _FakeClock(start=1000.0)
    received: list[int] = []

    async def scenario() -> None:
        listener_engine = _make_local_engine(0x21, time=100)
        notifier_engine = _make_local_engine(0x22, time=100)
        try:
            with patch("trishul_snmp.security.usm.time.monotonic", clock):
                async with V3NotificationListener(
                    host="127.0.0.1",
                    port=0,
                    user=user,
                    local_engine=listener_engine,
                    clock=clock,
                ) as listener:
                    async with V3Notifier(
                        host="127.0.0.1",
                        port=_listener_port(listener),
                        user=user,
                        local_engine=notifier_engine,
                        timeout=0.2,
                        retries=0,
                    ) as notifier:
                        for _ in range(3):
                            send_task = asyncio.create_task(
                                notifier.send_trap("1.3.6.1.6.3.1.1.5.3", uptime=1)
                            )
                            event = await asyncio.wait_for(listener.receive(), timeout=1.0)
                            received.append(event.request_id)
                            await send_task
                            clock.advance(151.0)
        except Exception as exc:
            _skip_if_udp_restricted(exc)
            raise

    asyncio.run(scenario())

    # A notifier that froze engineTime at 100 would be dropped once the clock
    # moved more than the ±150 s window; all three advancing traps are accepted.
    assert len(received) == 3
