"""Public wire and community-pool regressions for narrow decode paths."""

from __future__ import annotations

import asyncio
import contextlib

import pytest

from trishul_snmp import (
    Counter64Value,
    IntegerValue,
    ObjectIdentifierValue,
    OctetStringValue,
    OpaqueValue,
    SnmpClientPool,
)
from trishul_snmp.transport import pool as pool_module
from trishul_snmp.transport.udp import UdpServer
from trishul_snmp.wire import Pdu, PduType, RawVarBind, SnmpMessage, decode_message, encode_message
from trishul_snmp.wire.asn1 import decode_value, encode_value
from trishul_snmp.wire.ber import decode_tlv
from trishul_snmp.wire.pdu import decode_pdu, decode_pdu_from, encode_pdu


@pytest.mark.parametrize(
    "oid",
    [
        (0, 0),
        (1, 39, 127),
        (2, 47, 0, 127),
        (2, 48, 128, 16384),
        (2, 2**32 - 1, 2**32 - 1),
        (1, 3, *(127,) * 126),
    ],
)
def test_oid_decode_types_and_boundaries(oid: tuple[int, ...]) -> None:
    wanted = ObjectIdentifierValue(oid)
    actual = decode_value(encode_value(wanted))
    assert actual == wanted
    assert isinstance(actual, ObjectIdentifierValue)
    assert type(actual.value) is tuple


class BytesSubclass(bytes):
    pass


@pytest.mark.parametrize("size", [0, 1, 25, 256])
def test_public_decode_buffers_and_leaf_types(size: int) -> None:
    rows = tuple(
        RawVarBind((1, 3, 6, 1, 2, 1, i % 127), value)
        for i, value in enumerate(
            (
                OctetStringValue(b"x" * 230),
                OpaqueValue(b"y" * 256),
                ObjectIdentifierValue((2, 200, 16384)),
                Counter64Value(1 << 40),
            )
            * size
        )
    )
    pdu = Pdu(PduType.RESPONSE, 12345, 0, 0, rows)
    wire = encode_pdu(pdu)
    tag, content, end = decode_tlv(wire)
    assert end == len(wire)
    for wrapped in (wire, bytearray(wire), memoryview(wire), BytesSubclass(wire)):
        decoded = decode_pdu(wrapped)
        assert decoded == pdu
        assert type(decoded.varbinds) is tuple
        assert encode_pdu(decoded) == wire
    for wrapped in (content, bytearray(content), memoryview(content), BytesSubclass(content)):
        decoded = decode_pdu_from(tag, wrapped)
        assert decoded == pdu
        for row in decoded.varbinds:
            assert type(row.oid) is tuple
            if isinstance(row.value, (OctetStringValue, OpaqueValue)):
                assert type(row.value.value) is bytes
    msg = SnmpMessage(1, "public", pdu)
    assert decode_message(encode_message(msg)) == msg


@pytest.mark.asyncio
async def test_community_only_pool_public_get_decodes_once(monkeypatch: pytest.MonkeyPatch) -> None:
    oid = (1, 3, 6, 1, 2, 1, 1, 1, 0)
    # A normal loopback peer returns the matching response for either version.
    responder = UdpServer("127.0.0.1", 0)
    await responder.open()
    assert responder.local_address is not None
    port = responder.local_address[1]

    async def serve() -> None:
        for _ in range(2):
            datagram = await responder.receive()
            request = decode_message(datagram.data)
            assert request.pdu.pdu_type is PduType.GET
            response = SnmpMessage(
                request.version,
                request.community,
                Pdu(
                    PduType.RESPONSE,
                    request.pdu.request_id,
                    0,
                    0,
                    (RawVarBind(oid, IntegerValue(42)),),
                ),
            )
            await responder.sendto(encode_message(response), datagram.source_address)

    task = asyncio.create_task(serve())
    count = 0
    decoder = pool_module.decode_message

    def measured(data: bytes) -> SnmpMessage:
        nonlocal count
        count += 1
        return decoder(data)

    def unnecessary_peek(data: bytes) -> int | None:
        pytest.fail("ordinary community-only response repeated the envelope/version parse")

    monkeypatch.setattr(pool_module, "decode_message", measured)
    monkeypatch.setattr(pool_module, "_peek_snmp_version", unnecessary_peek)
    try:
        async with SnmpClientPool(timeout=1, retries=0) as pool:
            responses = await asyncio.gather(
                *(
                    pool.get(
                        "127.0.0.1",
                        oid,
                        port=port,
                        community="public",
                        version=version,
                    )
                    for version in (1, 2)
                )
            )
            assert count == 2
            for response in responses:
                (row,) = response.varbinds
                assert row.oid == oid and row.value == IntegerValue(42)
            assert not pool._transport._pending_v12
            assert not pool._transport._issued_request_ids
    finally:
        await responder.close()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
