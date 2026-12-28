"""Tests for v0.7.2 performance & scalability upgrades:

(A) Wire codec hot-path optimizations (OID 7-bit fast path, multi-byte arcs, BER/PDU/message).
(B) Single-pass VarBind construction, lazy display_value, and walk _request_oids fast path.
(C) Shared-socket SnmpClientPool (O(1) FDs, v1/v2c/v3, concurrent polling, recovery, cancellation).
(D) Lazy MIB module loading & string interning.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from pathlib import Path

import pytest

import trishul_snmp
from tests._bundle_fixtures import _base_module, _write_json, write_scalar_instance_alias_bundle
from trishul_snmp import (
    AuthProtocol,
    ErrorStatus,
    InMemoryObjectSource,
    IntegerValue,
    OctetStringValue,
    PrivProtocol,
    ProtocolError,
    RequestTimeoutError,
    SnmpClientPool,
    TransportError,
    UsmUser,
    V2cManager,
    V2cResponder,
    VarBind,
    load_bundle,
)
from trishul_snmp._runtime import public_varbinds_from_raw_varbinds
from trishul_snmp.manager import SnmpClientPool as ManagerSnmpClientPool
from trishul_snmp.mib import loader as mib_loader
from trishul_snmp.mib.render import enrich_varbinds
from trishul_snmp.security.usm import UsmModel
from trishul_snmp.transport.pool import SharedUdpTransport
from trishul_snmp.transport.udp import UdpServer
from trishul_snmp.types import (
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
from trishul_snmp.wire.asn1 import (
    _OID_ARC_MAX,
    _decode_oid,
    _decode_signed_integer,
    _decode_unsigned_integer,
    _encode_base128,
    _encode_oid,
    _encode_signed_integer,
    _encode_unsigned_integer,
    decode_value,
    encode_value,
)
from trishul_snmp.wire.ber import (
    append_tlv,
    decode_length,
    decode_tlv,
    encode_length,
    encode_tlv,
)
from trishul_snmp.wire.message import (
    SNMP_V1_VERSION,
    SNMP_V2C_VERSION,
    SnmpMessage,
    decode_message,
    encode_message,
)
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind, _encode_varbind, decode_pdu, encode_pdu
from trishul_snmp.wire.v3message import (
    MSG_FLAG_AUTH,
    MSG_FLAG_PRIV,
    UsmParams,
    decode_scoped_pdu,
    decode_v3_message,
    encode_scoped_pdu,
    encode_v3_message,
)

# ── (A) Wire Codec Hot-Path Optimization ────────────────────────────────────


def test_wire_oid_7bit_fast_path_and_multibyte_edge_cases() -> None:
    test_oids = [
        (1, 3, 6, 1, 2, 1, 1, 1, 0),
        (0, 0),
        (0, 39, 0, 127),
        (1, 39, 128, 16383, 16384),
        (2, 0, 127, 128),
        (2, 40, 2097151, 2097152),
        (2, 999, 268435455, 268435456, _OID_ARC_MAX),
        (2, _OID_ARC_MAX, 1),
    ]
    for oid in test_oids:
        encoded = _encode_oid(oid)
        assert _decode_oid(encoded) == oid
        assert _decode_oid(memoryview(encoded)) == oid

    # Leading 0x80 must be rejected (X.690 minimal encoding)
    with pytest.raises(ProtocolError, match="leading 0x80"):
        _decode_oid(b"\x2b\x80\x01")
    with pytest.raises(ProtocolError, match="leading 0x80"):
        _decode_oid(b"\x80\x2b")

    # Max 128 arcs allowed, 129 rejected
    max_oid = (1, 3) + (1,) * 126
    assert _decode_oid(_encode_oid(max_oid)) == max_oid
    with pytest.raises(ProtocolError, match="maximum of 128 arcs"):
        _encode_oid((1, 3) + (1,) * 127)
    with pytest.raises(ProtocolError, match="maximum of 128 arcs"):
        _decode_oid(b"\x2b" + b"\x01" * 127)

    # Arc > _OID_ARC_MAX rejected
    with pytest.raises(ProtocolError, match="exceeds maximum"):
        _encode_oid((1, 3, _OID_ARC_MAX + 1))
    with pytest.raises(ProtocolError, match="cannot be negative"):
        _encode_oid((1, 3, -1))

    # _encode_base128 covers both < 0x80 and >= 0x80
    assert _encode_base128(0) == b"\x00"
    assert _encode_base128(127) == b"\x7f"
    assert _encode_base128(128) == b"\x81\x00"
    assert _encode_base128(_OID_ARC_MAX) == b"\x8f\xff\xff\xff\x7f"


def test_wire_ber_and_integer_fast_paths() -> None:
    # Multi-byte BER lengths: <128, 128..255, 256..65535, >=65536
    for length in (0, 1, 127, 128, 255, 256, 65535, 65536):
        encoded_len = encode_length(length)
        decoded_len, offset = decode_length(encoded_len, 0)
        assert decoded_len == length
        assert offset == len(encoded_len)

        payload = b"x" * length
        tlv = encode_tlv(0x04, payload)
        tag, content, end = decode_tlv(tlv, 0)
        assert tag == 0x04
        assert content == payload
        assert end == len(tlv)

        buf = bytearray()
        append_tlv(buf, 0x04, payload)
        assert bytes(buf) == tlv

    # Signed integer boundaries across 1, 2, 3, 4 bytes
    for value in (
        -2147483648,
        -8388609,
        -8388608,
        -32769,
        -32768,
        -129,
        -128,
        -1,
        0,
        1,
        127,
        128,
        32767,
        32768,
        8388607,
        8388608,
        2147483647,
    ):
        enc = _encode_signed_integer(value)
        assert _decode_signed_integer(enc) == value

    # Unsigned integer boundaries
    for value in (0, 1, 127, 128, 255, 65535, (1 << 32) - 1, (1 << 64) - 1):
        enc = _encode_unsigned_integer(value, max_value=(1 << 64) - 1)
        assert _decode_unsigned_integer(enc, max_value=(1 << 64) - 1) == value

    with pytest.raises(ProtocolError, match="exceeds maximum"):
        _encode_unsigned_integer(10, max_value=5, field="Test")
    with pytest.raises(ProtocolError, match="exceeds maximum"):
        _decode_unsigned_integer(b"\x0a", max_value=5, field="Test")
    with pytest.raises(ProtocolError, match="not minimally encoded"):
        _decode_unsigned_integer(b"\x80", max_value=255, field="Test")

    # All SNMP value types round-trip + PDU & message flat buffer encode
    values = [
        NullValue(),
        IntegerValue(-42),
        OctetStringValue(b"hello"),
        ObjectIdentifierValue((1, 3, 6, 1, 4, 1, 8072, 3, 2, 10)),
        Counter32Value(123456),
        Gauge32Value(789),
        TimeTicksValue(99999),
        Counter64Value(1 << 40),
        IpAddressValue("192.0.2.1"),
        OpaqueValue(b"\xde\xad"),
        NoSuchObjectValue(),
        NoSuchInstanceValue(),
        EndOfMibViewValue(),
    ]
    for val in values:
        assert decode_value(encode_value(val)) == val

    vbs = tuple(
        RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1, i, 0), value=val) for i, val in enumerate(values, 1)
    )
    assert _encode_varbind(vbs[0])
    pdu = Pdu(
        pdu_type=PduType.RESPONSE, request_id=4242, error_status=0, error_index=0, varbinds=vbs
    )
    assert decode_pdu(encode_pdu(pdu)) == pdu

    for ver in (SNMP_V1_VERSION, SNMP_V2C_VERSION):
        msg = SnmpMessage(version=ver, community="public", pdu=pdu)
        assert decode_message(encode_message(msg)) == msg


# ── (B) Single-Pass VarBind, Lazy display_value & Walk Fast Path ────────────


def test_varbind_lazy_display_value_and_single_pass_construction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0
    orig = IntegerValue.to_display_string

    def _counting_display(self: IntegerValue) -> str:
        nonlocal calls
        calls += 1
        return orig(self)

    monkeypatch.setattr(IntegerValue, "to_display_string", _counting_display)

    raw = (
        RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1, 1, 0), value=IntegerValue(42)),
        RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1, 2, 0), value=IntegerValue(99)),
    )
    vbs = public_varbinds_from_raw_varbinds(raw, bundle=None)
    assert calls == 0  # Lazy: not formatted eagerly!

    # Equality between two lazy VarBinds does not trigger formatting
    vb_copy = VarBind(oid=(1, 3, 6, 1, 2, 1, 1, 1, 0), value=IntegerValue(42))
    assert vbs[0] == vb_copy
    assert calls == 0

    # First access computes & caches display_value
    assert vbs[0].display_value == "42"
    assert calls == 1
    assert vbs[0].display_value == "42"
    assert calls == 1  # Cached!

    # Equality and hash match eagerly constructed VarBind
    vb_eager = VarBind(oid=(1, 3, 6, 1, 2, 1, 1, 1, 0), value=IntegerValue(42), display_value="42")
    assert vbs[0] == vb_eager
    assert hash(vbs[0]) == hash(vb_eager)
    assert vb_copy == vb_eager
    assert "VarBind(" in repr(vbs[0])

    # Explicit empty display_value="" is preserved (not treated as None)
    vb_empty = VarBind(oid=(1, 3, 6, 1), value=OctetStringValue(b"\x00"), display_value="")
    assert vb_empty.display_value == ""

    # Immutability preserved
    with pytest.raises(AttributeError):
        vbs[0].display_name = "x"  # type: ignore[misc]
    with pytest.raises(AttributeError):
        del vbs[0].display_name  # type: ignore[misc]

    # Single-pass enrich_varbinds directly from RawVarBind
    enriched_none = enrich_varbinds(None, raw)
    assert len(enriched_none) == 2
    assert enriched_none[1].display_value == "99"


@pytest.mark.asyncio
async def test_walk_fast_path_skips_normalize_targets_per_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = InMemoryObjectSource(
        objects=[
            ((1, 3, 6, 1, 2, 1, 2, 2, 1, 2, 1), OctetStringValue(b"eth0")),
            ((1, 3, 6, 1, 2, 1, 2, 2, 1, 2, 2), OctetStringValue(b"eth1")),
            ((1, 3, 6, 1, 2, 1, 2, 2, 1, 2, 3), OctetStringValue(b"eth2")),
            ((1, 3, 6, 1, 2, 1, 2, 2, 1, 2, 4), OctetStringValue(b"eth3")),
        ]
    )
    responder = V2cResponder(source=source, communities=("public",), host="127.0.0.1", port=0)
    await responder.open()
    serve_task = asyncio.create_task(responder.serve_forever())
    assert responder.local_address is not None
    port = responder.local_address[1]

    import trishul_snmp.manager.client as client_mod

    orig_norm = client_mod.normalize_targets
    norm_calls = 0

    def _counting_norm(*args: object, **kwargs: object) -> tuple[tuple[int, ...], ...]:
        nonlocal norm_calls
        norm_calls += 1
        return orig_norm(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(client_mod, "normalize_targets", _counting_norm)

    try:
        async with V2cManager(host="127.0.0.1", port=port, community="public") as mgr:
            norm_calls = 0
            walked_bulk = await mgr.walk("1.3.6.1.2.1.2.2.1.2", bulk=True, max_repetitions=2)
            assert len(walked_bulk) == 4
            assert norm_calls == 1  # Only once for root, NOT per PDU step!

            norm_calls = 0
            walked_next = await mgr.walk("1.3.6.1.2.1.2.2.1.2", bulk=False)
            assert len(walked_next) == 4
            assert norm_calls == 1  # Only once for root across 5 GETNEXT PDUs!
    finally:
        await responder.close()
        serve_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await serve_task


# ── (C) Shared-Socket SnmpClientPool ────────────────────────────────────────


def test_snmp_client_pool_exports() -> None:
    assert SnmpClientPool is ManagerSnmpClientPool
    assert "SnmpClientPool" in trishul_snmp.__all__


@pytest.mark.asyncio
async def test_snmp_client_pool_multihost_concurrent_v2c_and_v1() -> None:
    responders: list[V2cResponder] = []
    tasks: list[asyncio.Task[None]] = []
    ports: list[int] = []
    try:
        for idx in range(4):
            src = InMemoryObjectSource(
                objects=[
                    ((1, 3, 6, 1, 2, 1, 1, 1, 0), OctetStringValue(f"host-{idx}".encode())),
                    ((1, 3, 6, 1, 2, 1, 1, 3, 0), TimeTicksValue(1000 + idx)),
                    ((1, 3, 6, 1, 2, 1, 2, 2, 1, 2, 1), OctetStringValue(f"eth0-{idx}".encode())),
                    ((1, 3, 6, 1, 2, 1, 2, 2, 1, 2, 2), OctetStringValue(f"eth1-{idx}".encode())),
                ]
            )
            resp = V2cResponder(source=src, communities=("public",), host="127.0.0.1", port=0)
            await resp.open()
            tasks.append(asyncio.create_task(resp.serve_forever()))
            assert resp.local_address is not None
            responders.append(resp)
            ports.append(resp.local_address[1])

        async with SnmpClientPool(timeout=1.5, retries=1, rcvbuf=262144, sndbuf=262144) as pool:
            assert pool.is_open
            assert pool.socket_count == 1  # O(1) IPv4 socket!

            # Concurrent GET across all 4 responders over 1 shared socket
            responses = await asyncio.gather(
                *(
                    pool.get("127.0.0.1", "1.3.6.1.2.1.1.1.0", port=p, community="public")
                    for p in ports
                )
            )
            assert [r.varbinds[0].display_value for r in responses] == [
                "host-0",
                "host-1",
                "host-2",
                "host-3",
            ]
            assert pool.socket_count == 1  # Still 1 socket!

            # get_next, get_bulk, set, walk, bulkwalk, iter_walk, iter_bulkwalk
            nxt = await pool.get_next(
                "127.0.0.1", "1.3.6.1.2.1.1.1", port=ports[0], community="public"
            )
            assert nxt.varbinds[0].oid == (1, 3, 6, 1, 2, 1, 1, 1, 0)

            bulk = await pool.get_bulk(
                "127.0.0.1",
                "1.3.6.1.2.1.2.2.1.2",
                max_repetitions=5,
                port=ports[1],
                community="public",
            )
            assert len(bulk.varbinds) >= 2

            set_resp = await pool.set(
                "127.0.0.1",
                ("1.3.6.1.2.1.1.1.0", OctetStringValue(b"updated")),
                port=ports[0],
                community="public",
            )
            assert set_resp.error_status in (
                ErrorStatus.NO_ERROR,
                ErrorStatus.NOT_WRITABLE,
                ErrorStatus.READ_ONLY,
            )

            walked = await pool.walk(
                "127.0.0.1", "1.3.6.1.2.1.2.2.1.2", port=ports[2], community="public"
            )
            assert [vb.display_value for vb in walked] == ["eth0-2", "eth1-2"]

            bulkwalked = await pool.bulkwalk(
                "127.0.0.1", "1.3.6.1.2.1.2.2.1.2", port=ports[3], community="public"
            )
            assert [vb.display_value for vb in bulkwalked] == ["eth0-3", "eth1-3"]

            streamed = [
                vb
                async for vb in pool.iter_bulkwalk(
                    "127.0.0.1", "1.3.6.1.2.1.2.2.1.2", port=ports[2], community="public"
                )
            ]
            assert [vb.display_value for vb in streamed] == ["eth0-2", "eth1-2"]

            # Also test non-bulk GETNEXT walk on v2c
            walked_next = await pool.walk(
                "127.0.0.1", "1.3.6.1.2.1.2.2.1.2", bulk=False, port=ports[2], community="public"
            )
            assert [vb.display_value for vb in walked_next] == ["eth0-2", "eth1-2"]
            assert pool.bundle is None

            assert pool.socket_count == 1
        assert not pool.is_open
        assert pool.socket_count == 0
    finally:
        for resp in responders:
            await resp.close()
        for t in tasks:
            t.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await t


@pytest.mark.asyncio
async def test_snmp_client_pool_timeout_cancel_and_validation() -> None:
    # Silent UDP server to trigger deterministic timeout and cancellation
    silent = UdpServer("127.0.0.1", 0)
    await silent.open()
    assert silent.local_address is not None
    silent_port = silent.local_address[1]

    try:
        with pytest.raises(ValueError, match="timeout"):
            SnmpClientPool(timeout=0)
        with pytest.raises(ValueError, match="retries"):
            SnmpClientPool(retries=-1)

        pool = SnmpClientPool(timeout=0.05, retries=0)
        with pytest.raises(TransportError, match="not open"):
            await pool.get("127.0.0.1", "1.3.6.1.2.1.1.1.0", port=silent_port, community="public")

        async with pool:
            # Validation errors
            with pytest.raises(ValueError, match="community or user"):
                await pool.get("127.0.0.1", "1.3.6.1.2.1.1.1.0", port=silent_port)
            with pytest.raises(ValueError, match="not both"):
                await pool.get(
                    "127.0.0.1",
                    "1.3.6.1.2.1.1.1.0",
                    port=silent_port,
                    community="public",
                    user=UsmUser(username="u"),
                )
            with pytest.raises(ValueError, match="version=3"):
                await pool.get(
                    "127.0.0.1",
                    "1.3.6.1.2.1.1.1.0",
                    port=silent_port,
                    user=UsmUser(username="u"),
                    version=2,
                )
            with pytest.raises(ValueError, match="version must be 1 or 2"):
                await pool.get(
                    "127.0.0.1",
                    "1.3.6.1.2.1.1.1.0",
                    port=silent_port,
                    community="public",
                    version=3,
                )
            with pytest.raises(ValueError, match="non_repeaters"):
                await pool.get_bulk(
                    "127.0.0.1",
                    "1.3.6.1.2.1.1",
                    non_repeaters=-1,
                    port=silent_port,
                    community="public",
                )
            with pytest.raises(ValueError, match="max_repetitions"):
                await pool.get_bulk(
                    "127.0.0.1",
                    "1.3.6.1.2.1.1",
                    max_repetitions=-1,
                    port=silent_port,
                    community="public",
                )
            with pytest.raises(ValueError, match="At least one"):
                await pool.set("127.0.0.1", port=silent_port, community="public")

            # Timeout cleans up pending tables
            with pytest.raises(RequestTimeoutError):
                await pool.get(
                    "127.0.0.1", "1.3.6.1.2.1.1.1.0", port=silent_port, community="public"
                )
            assert not pool._transport._pending_v12
            assert not pool._transport._issued_request_ids

            # Cancellation cleans up pending tables
            task = asyncio.create_task(
                pool.get(
                    "127.0.0.1",
                    "1.3.6.1.2.1.1.1.0",
                    port=silent_port,
                    community="public",
                    timeout=5.0,
                )
            )
            await asyncio.sleep(0.02)
            assert len(pool._transport._pending_v12) == 1
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert not pool._transport._pending_v12
            assert not pool._transport._issued_request_ids
    finally:
        await silent.close()


@pytest.mark.asyncio
async def test_snmp_client_pool_v3_discovery_caching_and_time_window_recovery() -> None:
    """Verify SnmpClientPool v3 engine discovery, cached UsmModel, and REPORT recovery."""
    engine_id = b"\x80\x00\x1f\x88\x80\x11\x22\x33\x44\x55\x66\x77"
    user = UsmUser(
        username="pooluser",
        auth_protocol=AuthProtocol.SHA256,
        auth_key=b"authpassphrase123",
        priv_protocol=PrivProtocol.AES128,
        priv_key=b"privpassphrase123",
    )
    agent_model = UsmModel(user=user)
    agent_model._engine_id = engine_id
    agent_model._engine_boots = 5
    agent_model._engine_time = 200

    server = UdpServer("127.0.0.1", 0)
    await server.open()
    assert server.local_address is not None
    port = server.local_address[1]

    discovery_count = 0
    inject_stale_report = True
    request_count = 0

    async def _serve_v3() -> None:
        nonlocal discovery_count, inject_stale_report, request_count
        while True:
            try:
                datagram = await server.receive()
            except TransportError:
                return
            view = decode_v3_message(datagram.data)
            # 1. Engine discovery probe (empty engine_id)
            if not view.usm_params.engine_id:
                discovery_count += 1
                report_pdu = Pdu(
                    pdu_type=PduType.REPORT,
                    request_id=0,
                    error_status=0,
                    error_index=0,
                    varbinds=(
                        RawVarBind(
                            oid=(1, 3, 6, 1, 6, 3, 15, 1, 1, 4, 0),
                            value=Counter32Value(discovery_count),
                        ),
                    ),
                )
                scoped = encode_scoped_pdu(engine_id, b"", report_pdu)
                reply = encode_v3_message(
                    msg_id=view.msg_id,
                    msg_max_size=65507,
                    flags=0,
                    usm_params=UsmParams(
                        engine_id=engine_id,
                        engine_boots=5,
                        engine_time=200,
                        username=b"",
                        auth_params=b"",
                        priv_params=b"",
                    ),
                    msg_data_bytes=scoped,
                )
                await server.sendto(reply, datagram.source_address)
                continue

            # 2. First authenticated request triggers usmStatsNotInTimeWindows REPORT
            if inject_stale_report:
                inject_stale_report = False
                report_pdu = Pdu(
                    pdu_type=PduType.REPORT,
                    request_id=0,
                    error_status=0,
                    error_index=0,
                    varbinds=(
                        RawVarBind(
                            oid=(1, 3, 6, 1, 6, 3, 15, 1, 1, 2, 0),
                            value=Counter32Value(1),
                        ),
                    ),
                )
                scoped = encode_scoped_pdu(engine_id, b"", report_pdu)
                auth_params = b"\x00" * agent_model._auth_tag_len()
                raw_report = encode_v3_message(
                    msg_id=view.msg_id,
                    msg_max_size=65507,
                    flags=MSG_FLAG_AUTH,
                    usm_params=UsmParams(
                        engine_id=engine_id,
                        engine_boots=6,
                        engine_time=500,
                        username=user.username.encode(),
                        auth_params=auth_params,
                        priv_params=b"",
                    ),
                    msg_data_bytes=scoped,
                )
                signed_report = agent_model._stamp_auth(raw_report, engine_id)
                await server.sendto(signed_report, datagram.source_address)
                continue

            # 3. Normal encrypted authPriv request -> decrypt and reply
            request_count += 1
            plaintext = agent_model._decrypt_scoped_pdu(
                view.msg_data_bytes,
                view.usm_params.priv_params,
                view.usm_params.engine_id,
                view.usm_params.engine_boots,
                view.usm_params.engine_time,
            )
            _, _, req_pdu = decode_scoped_pdu(plaintext)
            resp_pdu = Pdu(
                pdu_type=PduType.RESPONSE,
                request_id=req_pdu.request_id,
                error_status=0,
                error_index=0,
                varbinds=(
                    RawVarBind(
                        oid=req_pdu.varbinds[0].oid,
                        value=OctetStringValue(f"v3-ok-{request_count}".encode()),
                    ),
                ),
            )
            resp_scoped = encode_scoped_pdu(engine_id, b"", resp_pdu)
            engine_state = trishul_snmp.UsmLocalEngine(
                engine_id=engine_id,
                engine_boots=6,
                engine_time=500,
            )
            priv_params, encrypted = agent_model._encrypt_scoped_pdu(resp_scoped, engine_state)
            auth_params = b"\x00" * agent_model._auth_tag_len()
            raw_resp = encode_v3_message(
                msg_id=view.msg_id,
                msg_max_size=65507,
                flags=MSG_FLAG_AUTH | MSG_FLAG_PRIV,
                usm_params=UsmParams(
                    engine_id=engine_id,
                    engine_boots=6,
                    engine_time=500,
                    username=user.username.encode(),
                    auth_params=auth_params,
                    priv_params=priv_params,
                ),
                msg_data_bytes=encrypted,
            )
            signed_resp = agent_model._stamp_auth(raw_resp, engine_id)
            await server.sendto(signed_resp, datagram.source_address)

    server_task = asyncio.create_task(_serve_v3())
    try:
        async with SnmpClientPool(timeout=1.0, retries=1) as pool:
            # First call: runs discovery + recovers from usmStatsNotInTimeWindows REPORT!
            resp1 = await pool.get("127.0.0.1", "1.3.6.1.2.1.1.1.0", port=port, user=user)
            assert resp1.varbinds[0].display_value == "v3-ok-1"
            assert discovery_count == 1

            # Second call: reuses cached UsmModel without re-discovering
            resp2 = await pool.get("127.0.0.1", "1.3.6.1.2.1.1.1.0", port=port, user=user)
            assert resp2.varbinds[0].display_value == "v3-ok-2"
            assert discovery_count == 1
            assert pool.socket_count == 1
    finally:
        await server.close()
        server_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await server_task


@pytest.mark.asyncio
async def test_shared_udp_transport_validation_and_resolve_errors() -> None:
    with pytest.raises(ValueError, match="max_datagram_size"):
        SharedUdpTransport(max_datagram_size=0)
    transport = SharedUdpTransport()
    async with SnmpClientPool() as pool:
        assert pool.socket_count == 1
        # Hostname resolution (localhost) works
        family, addr = await pool._transport.resolve_target("localhost", 161)
        assert family in (2, 10)  # AF_INET or AF_INET6
        assert addr[1] == 161
    assert transport.socket_count == 0


# ── (D) Lazy MIB Module Loading & String Interning ──────────────────────────


def _write_multi_module_bundle(bundle_dir: Path, count: int = 10) -> Path:
    bundle_dir.mkdir(parents=True, exist_ok=True)
    manifest_modules: list[dict[str, str]] = []
    oid_entries: dict[str, dict[str, object]] = {}

    for idx in range(count):
        mod_name = f"MOD-{idx:02d}-MIB"
        payload = _base_module(module=mod_name)
        payload["objects"] = {
            f"obj{idx}": {
                "oid": f"1.3.6.1.4.1.99999.{idx + 1}.1",
                "oid_path": [1, 3, 6, 1, 4, 1, 99999, idx + 1, 1],
                "object_type": "OBJECT-TYPE",
                "class": "objecttype",
                "nodetype": "scalar",
                "syntax": "Integer32",
                "max_access": "read-only",
                "status": "current",
                "description": f"Metric number {idx}",
            }
        }
        payload["notifications"] = {
            f"trap{idx}": {
                "oid": f"1.3.6.1.4.1.99999.{idx + 1}.2",
                "oid_path": [1, 3, 6, 1, 4, 1, 99999, idx + 1, 2],
                "object_type": "NOTIFICATION-TYPE",
                "class": "notificationtype",
                "status": "current",
                "description": f"Trap number {idx}",
            }
        }
        _write_json(bundle_dir / f"{mod_name}.json", payload)
        manifest_modules.append({"module": mod_name, "file": f"{mod_name}.json"})
        oid_entries[f"1.3.6.1.4.1.99999.{idx + 1}.1"] = {
            "module": mod_name,
            "object": f"obj{idx}",
        }
        oid_entries[f"1.3.6.1.4.1.99999.{idx + 1}.2"] = {
            "module": mod_name,
            "object": f"trap{idx}",
        }

    _write_json(
        bundle_dir / "manifest.json",
        {
            "schema_version": "1.1",
            "producer_version": "0.4.1",
            "generated_by": "trishul-smi",
            "modules": manifest_modules,
        },
    )
    _write_json(
        bundle_dir / "oid_index.json",
        {
            "schema_version": "1.1",
            "producer_version": "0.4.1",
            "generated_by": "trishul-smi",
            "oids": oid_entries,
        },
    )
    return bundle_dir


def test_lazy_bundle_demand_loads_only_hit_module_and_materializes_on_scan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle_dir = _write_multi_module_bundle(tmp_path / "bundle", count=10)

    loaded_files: list[str] = []
    orig_load = mib_loader._load_module_json

    def _spy_load(path: Path) -> object:
        loaded_files.append(path.name)
        return orig_load(path)

    monkeypatch.setattr(mib_loader, "_load_module_json", _spy_load)

    bundle = load_bundle(bundle_dir, lazy=True)
    # 0 module JSON files parsed during load_bundle(..., lazy=True)!
    assert loaded_files == []

    # An exact indexed numeric lookup hits only MOD-03-MIB.
    match = bundle.lookup("1.3.6.1.4.1.99999.4.1")
    assert match.module == "MOD-03-MIB"
    assert match.symbol == "obj3"
    assert match.suffix == ()
    assert loaded_files == ["MOD-03-MIB.json"]

    # resolve_symbolic hits only MOD-07-MIB
    oid = bundle.resolve("MOD-07-MIB::obj7.0")
    assert oid == (1, 3, 6, 1, 4, 1, 99999, 8, 1, 0)
    assert loaded_files == ["MOD-03-MIB.json", "MOD-07-MIB.json"]

    # resolve_node hits only MOD-01-MIB
    node = bundle.resolve_node("MOD-01-MIB", "obj1")
    assert node is not None
    assert node.name == "obj1"
    assert loaded_files == ["MOD-03-MIB.json", "MOD-07-MIB.json", "MOD-01-MIB.json"]

    # String interning check: repeated schema strings share identity across modules
    node3 = bundle.resolve_node("MOD-03-MIB", "obj3")
    assert node3 is not None
    assert node.object_type is node3.object_type
    assert node.class_name is node3.class_name
    assert node.nodetype is node3.nodetype
    assert node.max_access is node3.max_access
    assert node.status is node3.status
    assert node.syntax is node3.syntax

    # A proper prefix cannot exclude an omitted descendant. Read each remaining module once.
    assert bundle.lookup("1.3.6.1.4.1.99999.4.1.0").suffix == (0,)
    assert len(set(loaded_files)) == len(loaded_files) == 10
    assert bundle.lookup("1.3.6.1.4.1.99999.4.1.0").suffix == (0,)
    assert len(loaded_files) == 10

    found = bundle.search("Metric number 9")
    assert len(found) == 1
    assert found[0].module == "MOD-09-MIB"
    assert len(loaded_files) == 10
    assert len(bundle.modules) == 10
    assert len(list(bundle.iter_objects())) == 10
    assert len(list(bundle.iter_notifications())) == 10


def test_lazy_bundle_scalar_alias_and_fallback(tmp_path: Path) -> None:
    alias_dir = tmp_path / "alias"
    alias_dir.mkdir()
    write_scalar_instance_alias_bundle(alias_dir)

    bundle = load_bundle(alias_dir, lazy=True)
    # Resolving exact .0 alias loads parent scalar module so display policy matches eager load
    assert bundle.display_symbolic("1.3.6.1.2.1.1.3.0") == "SNMPv2-MIB::sysUpTime.0"

    # Single-file bundle with lazy=True falls back cleanly to eager load
    single = load_bundle(alias_dir / "SNMPv2-MIB.json", lazy=True)
    assert single.resolve("SNMPv2-MIB::sysUpTime") == (1, 3, 6, 1, 2, 1, 1, 3)

    # Directory without oid_index.json with lazy=True falls back cleanly to eager load
    no_idx_dir = tmp_path / "no_idx"
    no_idx_dir.mkdir()
    (no_idx_dir / "SNMPv2-MIB.json").write_text(
        json.dumps(json.loads((alias_dir / "SNMPv2-MIB.json").read_text())),
        encoding="utf-8",
    )
    eager_fallback = load_bundle(no_idx_dir, lazy=True)
    assert eager_fallback.resolve("SNMPv2-MIB::sysUpTime") == (1, 3, 6, 1, 2, 1, 1, 3)


@pytest.mark.asyncio
async def test_snmp_client_pool_v1_get_bulk_and_walk() -> None:
    """Verify SnmpClientPool SNMPv1 GET, GETBULK downgrade, and GETNEXT walk."""
    ordered = [
        ((1, 3, 6, 1, 2, 1, 1, 1, 0), OctetStringValue(b"v1-host")),
        ((1, 3, 6, 1, 2, 1, 2, 2, 1, 2, 1), OctetStringValue(b"eth0")),
        ((1, 3, 6, 1, 2, 1, 2, 2, 1, 2, 2), OctetStringValue(b"eth1")),
    ]
    exact = dict(ordered)
    server = UdpServer("127.0.0.1", 0)
    await server.open()
    assert server.local_address is not None
    port = server.local_address[1]

    async def _serve_v1() -> None:
        while True:
            try:
                datagram = await server.receive()
            except TransportError:
                return
            msg = decode_message(datagram.data)
            if msg.version != SNMP_V1_VERSION:
                continue
            out_vbs: list[RawVarBind] = []
            err_status = 0
            err_index = 0
            for idx, vb in enumerate(msg.pdu.varbinds, 1):
                if msg.pdu.pdu_type is PduType.GET:
                    if vb.oid in exact:
                        out_vbs.append(RawVarBind(oid=vb.oid, value=exact[vb.oid]))
                    else:
                        err_status = ErrorStatus.NO_SUCH_NAME
                        err_index = idx
                        break
                elif msg.pdu.pdu_type is PduType.GET_NEXT:
                    nxt = next(((k, v) for k, v in ordered if k > vb.oid), None)
                    if nxt is not None:
                        out_vbs.append(RawVarBind(oid=nxt[0], value=nxt[1]))
                    else:
                        err_status = ErrorStatus.NO_SUCH_NAME
                        err_index = idx
                        break
            reply_pdu = Pdu(
                pdu_type=PduType.RESPONSE,
                request_id=msg.pdu.request_id,
                error_status=err_status,
                error_index=err_index,
                varbinds=tuple(out_vbs) if err_status == 0 else msg.pdu.varbinds,
            )
            await server.sendto(
                encode_message(
                    SnmpMessage(version=SNMP_V1_VERSION, community=msg.community, pdu=reply_pdu)
                ),
                datagram.source_address,
            )

    task = asyncio.create_task(_serve_v1())
    try:
        async with SnmpClientPool(timeout=1.0, retries=0) as pool:
            v1_get = await pool.get(
                "127.0.0.1", "1.3.6.1.2.1.1.1.0", port=port, community="public", version=1
            )
            assert v1_get.varbinds[0].display_value == "v1-host"

            v1_bulk = await pool.get_bulk(
                "127.0.0.1",
                "1.3.6.1.2.1.1.1",
                "1.3.6.1.2.1.2.2.1.2",
                non_repeaters=1,
                max_repetitions=3,
                port=port,
                community="public",
                version=1,
            )
            assert [vb.display_value for vb in v1_bulk.varbinds[:3]] == ["v1-host", "eth0", "eth1"]

            v1_walk = await pool.walk(
                "127.0.0.1", "1.3.6.1.2.1.2.2.1.2", port=port, community="public", version=1
            )
            assert [vb.display_value for vb in v1_walk] == ["eth0", "eth1"]
    finally:
        await server.close()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


@pytest.mark.asyncio
async def test_shared_udp_transport_dispatch_and_close_edge_cases() -> None:
    """Cover malformed packets, wrong community/port/PDU type, and close failing pending futures."""
    from trishul_snmp.transport.pool import _peek_snmp_version

    assert _peek_snmp_version(b"") is None
    assert _peek_snmp_version(b"\x04\x01a") is None
    assert _peek_snmp_version(b"\x30\x03\x04\x01a") is None

    # Server that echoes a malformed packet, wrong community, and non-RESPONSE PDU
    server = UdpServer("127.0.0.1", 0)
    await server.open()
    assert server.local_address is not None
    port = server.local_address[1]

    async def _serve_quirky() -> None:
        while True:
            try:
                datagram = await server.receive()
            except TransportError:
                return
            msg = decode_message(datagram.data)
            # Send junk, wrong community, then wrong PDU type (GET instead of RESPONSE)
            await server.sendto(b"\xff\xff", datagram.source_address)
            wrong_comm = encode_message(
                SnmpMessage(
                    version=SNMP_V2C_VERSION,
                    community="wrong",
                    pdu=Pdu(
                        pdu_type=PduType.RESPONSE,
                        request_id=msg.pdu.request_id,
                        error_status=0,
                        error_index=0,
                        varbinds=(),
                    ),
                )
            )
            await server.sendto(wrong_comm, datagram.source_address)
            wrong_type = encode_message(
                SnmpMessage(
                    version=SNMP_V2C_VERSION,
                    community=msg.community,
                    pdu=Pdu(
                        pdu_type=PduType.GET,
                        request_id=msg.pdu.request_id,
                        error_status=0,
                        error_index=0,
                        varbinds=(),
                    ),
                )
            )
            await server.sendto(wrong_type, datagram.source_address)

    task = asyncio.create_task(_serve_quirky())
    try:
        async with SnmpClientPool(timeout=0.5, retries=0) as pool:
            with pytest.raises(ProtocolError, match="Expected RESPONSE PDU"):
                await pool.get("127.0.0.1", "1.3.6.1.2.1.1.1.0", port=port, community="public")

            # Close while a request is in-flight fails the pending future with TransportError
            silent = UdpServer("127.0.0.1", 0)
            await silent.open()
            assert silent.local_address is not None
            try:
                pending_task = asyncio.create_task(
                    pool.get(
                        "127.0.0.1",
                        "1.3.6.1.2.1.1.1.0",
                        port=silent.local_address[1],
                        community="public",
                        timeout=5.0,
                    )
                )
                await asyncio.sleep(0.02)
                await pool.close()
                with pytest.raises(TransportError, match="closed"):
                    await pending_task
            finally:
                await silent.close()
    finally:
        await server.close()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def test_lazy_bundle_imported_type_and_unknown_oid(tmp_path: Path) -> None:
    bundle_dir = tmp_path / "tc_bundle"
    bundle_dir.mkdir()
    tc_mod = _base_module(module="TC-MIB")
    tc_mod["types"] = {
        "MyStatus": {
            "class": "textualconvention",
            "base_type": "INTEGER",
            "display_hint": "d",
            "status": "current",
        }
    }
    app_mod = _base_module(module="APP-MIB", imports={"TC-MIB": ["MyStatus"]})
    app_mod["objects"] = {
        "appStatus": {
            "oid": "1.3.6.1.4.1.99999.1.1",
            "oid_path": [1, 3, 6, 1, 4, 1, 99999, 1, 1],
            "object_type": "OBJECT-TYPE",
            "class": "objecttype",
            "nodetype": "scalar",
            "syntax": "MyStatus",
            "max_access": "read-only",
            "status": "current",
        }
    }
    _write_json(bundle_dir / "TC-MIB.json", tc_mod)
    _write_json(bundle_dir / "APP-MIB.json", app_mod)
    _write_json(
        bundle_dir / "manifest.json",
        {
            "schema_version": "1.1",
            "producer_version": "0.4.1",
            "generated_by": "trishul-smi",
            "modules": [
                {"module": "TC-MIB", "file": "TC-MIB.json"},
                {"module": "APP-MIB", "file": "APP-MIB.json"},
            ],
        },
    )
    _write_json(
        bundle_dir / "oid_index.json",
        {
            "schema_version": "1.1",
            "producer_version": "0.4.1",
            "generated_by": "trishul-smi",
            "oids": {"1.3.6.1.4.1.99999.1.1": {"module": "APP-MIB", "object": "appStatus"}},
        },
    )

    bundle = load_bundle(bundle_dir, lazy=True)
    # Demand-loads APP-MIB and then TC-MIB via imports
    tc = bundle.resolve_type("APP-MIB", "MyStatus")
    assert tc is not None
    assert tc.display_hint == "d"

    # Unknown OID triggers fallback cleanly and raises UnknownOidError
    with pytest.raises(trishul_snmp.UnknownOidError):
        bundle.lookup("1.3.6.1.4.1.88888.999")


@pytest.mark.asyncio
async def test_shared_udp_transport_ipv6_resolve_and_v3_error_paths() -> None:
    """Cover IPv6 literal resolution, v3 discovery timeout, and v3 AuthenticationError."""
    from trishul_snmp.errors import AuthenticationError
    from trishul_snmp.wire.pdu import _decode_varbind, _encode_varbind_list

    # Exercise _encode_varbind_list and _decode_varbind directly
    raw_vb = RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1, 1, 0), value=IntegerValue(1))
    encoded_list = _encode_varbind_list((raw_vb,))
    assert encoded_list[0] == 0x30
    encoded_vb = _encode_varbind(raw_vb)
    decoded_vb, end = _decode_varbind(encoded_vb, 0)
    assert decoded_vb == raw_vb
    assert end == len(encoded_vb)

    # Silent server for v3 discovery timeout
    silent = UdpServer("127.0.0.1", 0)
    await silent.open()
    assert silent.local_address is not None
    silent_port = silent.local_address[1]

    # Server that returns a bad HMAC for v3 authenticated request
    engine_id = b"\x80\x00\x1f\x88\x80\xaa\xbb\xcc\xdd\xee\xff\x00"
    user = UsmUser(
        username="badhmac",
        auth_protocol=AuthProtocol.SHA256,
        auth_key=b"authpassphrase123",
    )
    bad_srv = UdpServer("127.0.0.1", 0)
    await bad_srv.open()
    assert bad_srv.local_address is not None
    bad_port = bad_srv.local_address[1]

    async def _serve_bad_hmac() -> None:
        while True:
            try:
                datagram = await bad_srv.receive()
            except TransportError:
                return
            view = decode_v3_message(datagram.data)
            if not view.usm_params.engine_id:
                report_pdu = Pdu(
                    pdu_type=PduType.REPORT,
                    request_id=0,
                    error_status=0,
                    error_index=0,
                    varbinds=(
                        RawVarBind(oid=(1, 3, 6, 1, 6, 3, 15, 1, 1, 4, 0), value=Counter32Value(1)),
                    ),
                )
                reply = encode_v3_message(
                    msg_id=view.msg_id,
                    msg_max_size=65507,
                    flags=0,
                    usm_params=UsmParams(
                        engine_id=engine_id,
                        engine_boots=1,
                        engine_time=10,
                        username=b"",
                        auth_params=b"",
                        priv_params=b"",
                    ),
                    msg_data_bytes=encode_scoped_pdu(engine_id, b"", report_pdu),
                )
                await bad_srv.sendto(reply, datagram.source_address)
                continue

            # Reply with invalid auth tag (all 0x11 bytes)
            resp_pdu = Pdu(
                pdu_type=PduType.RESPONSE,
                request_id=1,
                error_status=0,
                error_index=0,
                varbinds=(),
            )
            bad_reply = encode_v3_message(
                msg_id=view.msg_id,
                msg_max_size=65507,
                flags=MSG_FLAG_AUTH,
                usm_params=UsmParams(
                    engine_id=engine_id,
                    engine_boots=1,
                    engine_time=10,
                    username=user.username.encode(),
                    auth_params=b"\x11" * 16,
                    priv_params=b"",
                ),
                msg_data_bytes=encode_scoped_pdu(engine_id, b"", resp_pdu),
            )
            await bad_srv.sendto(bad_reply, datagram.source_address)

    srv_task = asyncio.create_task(_serve_bad_hmac())
    try:
        async with SnmpClientPool(timeout=0.08, retries=0) as pool:
            # IPv6 literal resolution fast path
            fam, addr = await pool._transport.resolve_target("::1", 161)
            assert fam == 10  # AF_INET6
            assert addr[:2] == ("::1", 161)

            # Unresolvable hostname raises TransportError
            with pytest.raises(TransportError, match="Unable to resolve"):
                await pool._transport.resolve_target("nonexistent.invalid.test.local", 161)

            # v3 discovery timeout
            with pytest.raises(RequestTimeoutError):
                await pool.get("127.0.0.1", "1.3.6.1.2.1.1.1.0", port=silent_port, user=user)

            # v3 invalid HMAC surfaces AuthenticationError
            with pytest.raises(AuthenticationError):
                await pool.get("127.0.0.1", "1.3.6.1.2.1.1.1.0", port=bad_port, user=user)
    finally:
        await silent.close()
        await bad_srv.close()
        srv_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await srv_task
