"""Comprehensive PR 3 tests: RFC 2579 DISPLAY-HINT, MIB hardening, responder, v1, CLI, exports."""

from __future__ import annotations

import argparse
import importlib
import io
import json
import random
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

import trishul_snmp
from trishul_snmp import (
    BundleValidationError,
    CallbackObjectSource,
    Counter32Value,
    DropReason,
    EndOfMibViewValue,
    ErrorStatus,
    Gauge32Value,
    IntegerValue,
    InvalidOidError,
    IpAddressValue,
    MibBundle,
    NodeValueMetadata,
    NoSuchInstanceValue,
    NoSuchObjectValue,
    NullValue,
    ObjectIdentifierValue,
    OctetStringValue,
    OpaqueValue,
    RandomNumericRule,
    Response,
    SnmpManager,
    SnmpNotificationListener,
    SnmpNotifier,
    TimestampRule,
    TimeTicksValue,
    TransportError,
    TsnmpError,
    UdpServer,
    UptimeRule,
    V1Manager,
    V1Notifier,
    V2cManager,
    V2cResponder,
    V3Manager,
    V3Notifier,
    VarBind,
    WalkError,
    load_bundle,
)
from trishul_snmp.cli.common import (
    V2cCliSecurity,
    V2cListenerCliSecurity,
    V3CliSecurity,
    parse_cli_security,
    parse_listener_cli_security,
    parse_notification_varbind,
    parse_snmp_value,
    validate_network_options,
    validate_trap_version_flags,
)
from trishul_snmp.cli.main import build_parser
from trishul_snmp.cli.main import main as cli_main
from trishul_snmp.cli.output import render_notification_event, render_response
from trishul_snmp.mib.models import MibMemberRef, MibModuleRecord, MibNode
from trishul_snmp.mib.registry import (
    MibRegistry,
    _OidIndexEntry,
    is_numeric_oid_text,
    normalize_module_payload,
    parse_oid,
    validate_schema_version,
)
from trishul_snmp.mib.render import (
    enrich_varbinds,
    format_integer_display_hint,
    format_octet_display_hint,
)
from trishul_snmp.notify.events import NotificationEvent, notification_event_from_message
from trishul_snmp.notify.listener import (
    _is_allowed_notification_pdu,
)
from trishul_snmp.notify.listener import (
    _normalize_communities as listener_normalize_communities,
)
from trishul_snmp.responder.server import (
    _normalize_communities as responder_normalize_communities,
)
from trishul_snmp.wire.message import (
    SNMP_V1_VERSION,
    SNMP_V2C_VERSION,
    SnmpMessage,
    decode_message,
    encode_message,
)
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind, build_trap_pdu


def _write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _base_module(module: str, *, schema_version: str = "1.1") -> dict[str, object]:
    return {
        "module": module,
        "language": "SMIv2",
        "generated_by": "trishul-smi",
        "schema_version": schema_version,
        "imports": {},
        "objects": {},
        "notifications": {},
        "types": {},
        "module_metadata": {},
    }


# ---------------------------------------------------------------------------
# 1. RFC 2579 DISPLAY-HINT, OctetStringValue, BITS, MIB Registry & Loader
# ---------------------------------------------------------------------------


def test_integer_display_hints() -> None:
    assert format_integer_display_hint("d", 42) == "42"
    assert format_integer_display_hint("d-0", 42) == "42"
    assert format_integer_display_hint("d-2", 1234) == "12.34"
    assert format_integer_display_hint("d-2", 5) == "0.05"
    assert format_integer_display_hint("d-2", -5) == "-0.05"
    assert format_integer_display_hint("d-2", 0) == "0.00"
    assert format_integer_display_hint("x", 255) == "ff"
    assert format_integer_display_hint("o", 8) == "10"
    assert format_integer_display_hint("b", 5) == "101"
    assert format_integer_display_hint("invalid", 5) is None
    assert format_integer_display_hint("d-abc", 5) is None


def test_octet_display_hints() -> None:
    # MacAddress (1x:)
    assert format_octet_display_hint("1x:", b"\x00\x0a\x95\x9d\x68\x16") == "00:0a:95:9d:68:16"
    # InetAddressIPv4 (1d.)
    assert format_octet_display_hint("1d.", bytes([192, 0, 2, 1])) == "192.0.2.1"
    # DateAndTime (8-byte and 11-byte)
    dt8 = bytes([0x07, 0xEA, 12, 5, 14, 30, 0, 0])
    assert format_octet_display_hint("2d-1d-1d,1d:1d:1d.1d,1a1d:1d", dt8) == "2026-12-5,14:30:0.0"
    dt11 = dt8 + bytes([ord("+"), 5, 30])
    assert (
        format_octet_display_hint("2d-1d-1d,1d:1d:1d.1d,1a1d:1d", dt11)
        == "2026-12-5,14:30:0.0,+5:30"
    )
    # DisplayString (255a) & UTF-8 (255t) & octal (1o-)
    assert format_octet_display_hint("255a", b"Cisco\r\nIOS\t15") == "Cisco\r\nIOS\t15"
    assert format_octet_display_hint("255t", "café".encode()) == "café"
    assert format_octet_display_hint("1o-", bytes([8, 9])) == "10-11"
    # Repeat indicator '*' with display separator and repeat terminator
    assert format_octet_display_hint("*1x:/1d", bytes([3, 0xAA, 0xBB, 0xCC, 42])) == "aa:bb:cc/42"
    assert format_octet_display_hint("*1x:/1d", bytes([0, 42])) == "42"
    assert format_octet_display_hint("*1x:", bytes([2, 0x0A, 0x0B, 1, 0x0C])) == "0a:0b:0c"
    # Empty data & invalid hints
    assert format_octet_display_hint("1x:", b"") == ""
    assert format_octet_display_hint("", b"\x01") is None
    assert format_octet_display_hint("0x:", b"\x01") is None
    assert format_octet_display_hint("1z", b"\x01") is None
    assert format_octet_display_hint("255a", b"\xff") is None


def test_enrich_varbinds_applies_display_hint_and_bits_and_scalar_zero(tmp_path: Path) -> None:
    payload = _base_module("HINT-MIB")
    payload["types"] = {
        "MacAddress": {
            "class": "textualconvention",
            "base_type": "OCTET STRING",
            "display_hint": "1x:",
        },
        "TenthsC": {
            "class": "textualconvention",
            "base_type": "Integer32",
            "display_hint": "d-1",
        },
        "FlagBits": {
            "class": "textualconvention",
            "base_type": "BITS",
            "constraints": {"kind": "bits", "data": [["alpha", 0], ["beta", 1]]},
        },
    }
    payload["objects"] = {
        "ifPhysAddr": {
            "oid": "1.3.6.1.4.1.9999.1",
            "oid_path": [1, 3, 6, 1, 4, 1, 9999, 1],
            "object_type": "OBJECT-TYPE",
            "class": "objecttype",
            "nodetype": "scalar",
            "syntax": "MacAddress",
        },
        "tempReading": {
            "oid": "1.3.6.1.4.1.9999.2",
            "oid_path": [1, 3, 6, 1, 4, 1, 9999, 2],
            "object_type": "OBJECT-TYPE",
            "class": "objecttype",
            "nodetype": "scalar",
            "syntax": "TenthsC",
            "units": "degrees-C",
        },
        # Colliding OBJECT IDENTIFIER at tempReading.0 to test scalar .0 resolution
        "tempReadingZeroAlias": {
            "oid": "1.3.6.1.4.1.9999.2.0",
            "oid_path": [1, 3, 6, 1, 4, 1, 9999, 2, 0],
            "object_type": "OBJECT IDENTIFIER",
            "class": "objectidentity",
        },
        "flags": {
            "oid": "1.3.6.1.4.1.9999.3",
            "oid_path": [1, 3, 6, 1, 4, 1, 9999, 3],
            "object_type": "OBJECT-TYPE",
            "class": "objecttype",
            "nodetype": "scalar",
            "syntax": "FlagBits",
        },
    }
    mod_file = tmp_path / "HINT-MIB.json"
    _write_json(mod_file, payload)
    bundle = load_bundle(mod_file)

    # lookup_metadata resolves scalar .0 past the OBJECT IDENTIFIER alias
    meta = bundle.lookup_metadata((1, 3, 6, 1, 4, 1, 9999, 2, 0))
    assert meta is not None
    assert meta.units == "degrees-C"
    assert meta.syntax == "TenthsC"

    enriched = enrich_varbinds(
        bundle,
        (
            VarBind(
                oid=(1, 3, 6, 1, 4, 1, 9999, 1, 0),
                value=OctetStringValue(b"\xaa\xbb\xcc\xdd\xee\xff"),
            ),
            VarBind(oid=(1, 3, 6, 1, 4, 1, 9999, 2, 0), value=IntegerValue(235)),
            # BITS with 0 bits set -> "" (not "00")
            VarBind(oid=(1, 3, 6, 1, 4, 1, 9999, 3, 0), value=OctetStringValue(b"\x00")),
            # BITS with labeled bit 0 and unlabeled bit 5 -> "alpha(0) bit(5)"
            VarBind(oid=(1, 3, 6, 1, 4, 1, 9999, 3, 0), value=OctetStringValue(b"\x84")),
            # Empty ObjectIdentifierValue triggers InvalidOidError in translate -> caught cleanly
            VarBind(oid=(1, 3, 6, 1, 4, 1, 9999, 1, 0), value=ObjectIdentifierValue(())),
        ),
    )
    assert enriched[0].display_value == "aa:bb:cc:dd:ee:ff"
    assert enriched[1].display_value == "23.5"
    assert enriched[1].units == "degrees-C"
    assert enriched[2].display_value == ""
    assert enriched[3].display_value == "alpha(0) bit(5)"
    assert enriched[4].display_value == ""


def test_octet_string_multiline_banner_printable() -> None:
    banner = b"Linux router 6.1\r\nBuild:\t2026-12-05"
    assert OctetStringValue(banner).to_display_string() == "Linux router 6.1\r\nBuild:\t2026-12-05"
    assert OctetStringValue(b"bad\x00byte").to_display_string() == "6261640062797465"


def test_registry_oid_index_validation_and_duplicate_precedence() -> None:
    oid = (1, 3, 6, 1, 4, 1, 8888, 1)
    oid_other = (1, 3, 6, 1, 4, 1, 8888, 2)
    mod_a = MibModuleRecord(
        module="A-MIB",
        language="SMIv2",
        generated_by="trishul-smi",
        generated_at=None,
        schema_version="1.1",
        producer_version=None,
        imports={},
        objects={
            "aliasNode": MibNode(
                module="A-MIB",
                name="aliasNode",
                oid=oid,
                class_name="objectidentity",
                object_type="OBJECT IDENTIFIER",
                nodetype=None,
                syntax=None,
                max_access=None,
                status=None,
                index=None,
                augments=None,
                description=None,
                members=None,
                constraints=None,
            ),
            "otherNode": MibNode(
                module="A-MIB",
                name="otherNode",
                oid=oid_other,
                class_name="objecttype",
                object_type="OBJECT-TYPE",
                nodetype="scalar",
                syntax="Integer32",
                max_access="read-only",
                status="current",
                index=None,
                augments=None,
                description=None,
                members=None,
                constraints=None,
            ),
        },
        notifications={},
        types={},
        module_metadata={},
    )
    mod_b = MibModuleRecord(
        module="B-MIB",
        language="SMIv2",
        generated_by="trishul-smi",
        generated_at=None,
        schema_version="1.1",
        producer_version=None,
        imports={},
        objects={
            "realObject": MibNode(
                module="B-MIB",
                name="realObject",
                oid=oid,
                class_name="objecttype",
                object_type="OBJECT-TYPE",
                nodetype="scalar",
                syntax="Integer32",
                max_access="read-only",
                status="current",
                index=None,
                augments=None,
                description=None,
                members=None,
                constraints=None,
            ),
        },
        notifications={},
        types={},
        module_metadata={},
    )

    # Corrupt oid_index entry pointing oid -> otherNode (whose oid is oid_other) must be ignored
    reg1 = MibRegistry(
        {"A-MIB": mod_a, "B-MIB": mod_b},
        oid_index={oid: _OidIndexEntry(module="A-MIB", symbol="otherNode")},
    )
    reg2 = MibRegistry({"B-MIB": mod_b, "A-MIB": mod_a})

    # OBJECT-TYPE beats OBJECT IDENTIFIER regardless of module order
    assert reg1.lookup_oid(oid).symbol == "realObject"
    assert reg2.lookup_oid(oid).symbol == "realObject"


def test_registry_validation_hardening_and_search_limit_zero(tmp_path: Path) -> None:
    # Schema version tuple comparison
    assert validate_schema_version("1.1.0", path=tmp_path) == "1.1.0"
    assert validate_schema_version("1.0.0", path=tmp_path) == "1.0.0"
    with pytest.raises(BundleValidationError):
        validate_schema_version("1.1.1", path=tmp_path)
    with pytest.raises(BundleValidationError):
        validate_schema_version("١.1", path=tmp_path)

    # parse_oid hardening: removeprefix("."), ASCII digits, bool rejection
    assert parse_oid(".1.3.6.1") == (1, 3, 6, 1)
    with pytest.raises(InvalidOidError):
        parse_oid("..1.3.6.1")
    with pytest.raises(InvalidOidError):
        parse_oid("١.3.6")
    with pytest.raises(InvalidOidError):
        parse_oid([1, True, 3])
    assert not is_numeric_oid_text("..1.3.6")
    assert not is_numeric_oid_text("١.3.6")

    # Empty oid_path and bool in oid_path rejected with BundleValidationError
    bad_empty = _base_module("BAD-MIB")
    bad_empty["objects"] = {
        "x": {"oid_path": [], "object_type": "OBJECT-TYPE", "class": "objecttype"}
    }
    with pytest.raises(BundleValidationError):
        normalize_module_payload(bad_empty, path=tmp_path / "bad.json")

    bad_bool = _base_module("BAD-MIB")
    bad_bool["objects"] = {
        "x": {"oid_path": [1, True], "object_type": "OBJECT-TYPE", "class": "objecttype"}
    }
    with pytest.raises(BundleValidationError):
        normalize_module_payload(bad_bool, path=tmp_path / "bad.json")

    bad_oid_str = _base_module("BAD-MIB")
    bad_oid_str["objects"] = {
        "x": {"oid": "..1.3.6", "object_type": "OBJECT-TYPE", "class": "objecttype"}
    }
    with pytest.raises(BundleValidationError):
        normalize_module_payload(bad_oid_str, path=tmp_path / "bad.json")

    # Loader wraps UnicodeDecodeError, OSError, and InvalidOidError in BundleValidationError
    bad_utf8 = tmp_path / "bad_utf8.json"
    bad_utf8.write_bytes(b"\xff\xfe\xfd")
    with pytest.raises(BundleValidationError) as exc_info:
        load_bundle(bad_utf8)
    assert exc_info.value.path == bad_utf8

    bundle_dir = tmp_path / "dir_bundle"
    bundle_dir.mkdir()
    good = _base_module("GOOD-MIB")
    good["objects"] = {
        "sysName": {
            "oid": "1.3.6.1.2.1.1.5",
            "oid_path": [1, 3, 6, 1, 2, 1, 1, 5],
            "object_type": "OBJECT-TYPE",
            "class": "objecttype",
        }
    }
    _write_json(bundle_dir / "GOOD-MIB.json", good)
    _write_json(
        bundle_dir / "oid_index.json", {"..1.3.6": {"module": "GOOD-MIB", "object": "sysName"}}
    )
    with pytest.raises(BundleValidationError) as idx_exc:
        load_bundle(bundle_dir)
    assert idx_exc.value.path == bundle_dir / "oid_index.json"

    # MibBundle.search(..., limit=0) returns []
    (bundle_dir / "oid_index.json").unlink()
    bundle = load_bundle(bundle_dir)
    assert bundle.search("sys", limit=0) == []
    assert bundle.search("sys", limit=-5) == []
    assert len(bundle.search("sys", limit=1)) == 1


# ---------------------------------------------------------------------------
# 2. Responder & Simulation Rules
# ---------------------------------------------------------------------------


def test_responder_get_nosuchinstance_vs_nosuchobject() -> None:
    responder = V2cResponder(
        objects=[
            ("1.3.6.1.2.1.1.1.0", OctetStringValue(b"router")),
            ("1.3.6.1.2.1.2.2.1.10.1", Counter32Value(100)),
        ]
    )
    req = SnmpMessage(
        version=SNMP_V2C_VERSION,
        community="public",
        pdu=Pdu(
            pdu_type=PduType.GET,
            request_id=7,
            error_status=0,
            error_index=0,
            varbinds=(
                RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1, 1, 1), value=NullValue()),  # wrong scalar idx
                RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1, 1), value=NullValue()),  # missing .0
                RawVarBind(
                    oid=(1, 3, 6, 1, 2, 1, 2, 2, 1, 10, 99), value=NullValue()
                ),  # missing row
                RawVarBind(oid=(1, 3, 6, 1, 2, 1, 99, 1, 0), value=NullValue()),  # unknown object
            ),
        ),
    )
    resp = responder._build_response_message(req)
    assert resp is not None
    assert resp.pdu.varbinds[0].value == NoSuchInstanceValue()
    assert resp.pdu.varbinds[1].value == NoSuchInstanceValue()
    assert resp.pdu.varbinds[2].value == NoSuchInstanceValue()
    assert resp.pdu.varbinds[3].value == NoSuchObjectValue()


def test_responder_getbulk_fixed_stride_interleaving() -> None:
    responder = V2cResponder(
        objects=[
            ("1.3.6.1.2.1.1.1.0", IntegerValue(1)),
            ("1.3.6.1.2.1.1.2.0", IntegerValue(2)),
            ("1.3.6.1.2.1.1.3.0", IntegerValue(3)),
        ]
    )
    vbs = responder._build_bulk_varbinds(
        (
            RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1), value=NullValue()),
            RawVarBind(oid=(9, 9, 9), value=NullValue()),
        ),
        non_repeaters=0,
        max_repetitions=5,
    )
    # 3 live rows + 1 row where col 0 hits endOfMibView = 4 rows * stride 2 = 8 varbinds
    assert len(vbs) == 8
    # Column 1 (odd indices) is always endOfMibView on every row
    for row in range(4):
        assert vbs[row * 2 + 1] == RawVarBind(oid=(9, 9, 9), value=EndOfMibViewValue())
    assert vbs[6].value == EndOfMibViewValue()


@pytest.mark.asyncio
async def test_responder_catches_source_exception_and_returns_gen_err() -> None:
    def boom(_oid: tuple[int, ...]) -> None:
        raise RuntimeError("backend database down")

    source = CallbackObjectSource(exact_lookup=boom, next_lookup=lambda _oid: None)
    responder = V2cResponder(host="127.0.0.1", port=0, source=source)

    req_bytes = encode_message(
        SnmpMessage(
            version=SNMP_V2C_VERSION,
            community="public",
            pdu=Pdu(
                pdu_type=PduType.GET,
                request_id=99,
                error_status=0,
                error_index=0,
                varbinds=(RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1, 1, 0), value=NullValue()),),
            ),
        )
    )
    sent: list[bytes] = []

    class _FakeDatagram:
        def __init__(self, data: bytes) -> None:
            self.data = data
            self.source_address = ("127.0.0.1", 55555)

    responder._server.receive = AsyncMock(return_value=_FakeDatagram(req_bytes))  # type: ignore[method-assign]

    async def _capture_sendto(data: bytes, _addr: object) -> None:
        sent.append(data)

    responder._server.sendto = _capture_sendto  # type: ignore[method-assign]
    await responder.handle_request()

    assert len(sent) == 1
    reply = decode_message(sent[0])
    assert reply.pdu.request_id == 99
    assert reply.pdu.error_status == int(ErrorStatus.GEN_ERR)
    assert reply.pdu.error_index == 0


@pytest.mark.asyncio
async def test_responder_logs_and_continues_on_transient_sendto_error() -> None:
    responder = V2cResponder(
        host="127.0.0.1",
        port=0,
        objects=[("1.3.6.1.2.1.1.1.0", IntegerValue(1))],
    )
    req_bytes = encode_message(
        SnmpMessage(
            version=SNMP_V2C_VERSION,
            community="public",
            pdu=Pdu(
                pdu_type=PduType.GET,
                request_id=10,
                error_status=0,
                error_index=0,
                varbinds=(RawVarBind(oid=(1, 3, 6, 1, 2, 1, 1, 1, 0), value=NullValue()),),
            ),
        )
    )

    class _FakeDatagram:
        def __init__(self, data: bytes) -> None:
            self.data = data
            self.source_address = ("127.0.0.1", 55555)

    responder._server.receive = AsyncMock(  # type: ignore[method-assign]
        side_effect=[_FakeDatagram(req_bytes), _FakeDatagram(req_bytes)]
    )
    calls = 0

    async def _flaky_sendto(_data: bytes, _addr: object) -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise TransportError("transient ENOBUFS")

    responder._server.sendto = _flaky_sendto  # type: ignore[method-assign]
    await responder.handle_request()
    assert calls == 2


def test_normalize_communities_preserves_empty_string() -> None:
    assert responder_normalize_communities([""]) == frozenset({""})
    assert listener_normalize_communities([""]) == frozenset({""})
    assert responder_normalize_communities(None) is None
    assert listener_normalize_communities(None) is None


def test_simulation_rules_validation_and_injectable_rng_clock() -> None:
    with pytest.raises(ValueError, match="min cannot exceed max"):
        RandomNumericRule(min=10, max=5)
    with pytest.raises(ValueError, match="exceed wire range"):
        RandomNumericRule(min=-1, max=10, value_type=Gauge32Value)
    with pytest.raises(ValueError, match="exceed wire range"):
        RandomNumericRule(min=0, max=2**32, value_type=Gauge32Value)
    with pytest.raises(ValueError, match="exceed wire range"):
        RandomNumericRule(min=-(2**31) - 1, max=0, value_type=IntegerValue)

    r1 = RandomNumericRule(min=0, max=1000, rng=random.Random(12345))
    r2 = RandomNumericRule(min=0, max=1000, rng=random.Random(12345))
    assert [r1.get_value() for _ in range(5)] == [r2.get_value() for _ in range(5)]

    now = [500.0]
    uptime = UptimeRule(clock=lambda: now[0])
    assert uptime.get_value() == TimeTicksValue(0)
    now[0] += 1.25
    assert uptime.get_value() == TimeTicksValue(125)

    epoch = [1700000000.0]
    ts = TimestampRule(clock=lambda: epoch[0])
    assert ts.get_value() == IntegerValue(1700000000)
    epoch[0] += 42.0
    assert ts.get_value() == IntegerValue(1700000042)


# ---------------------------------------------------------------------------
# 3. SNMPv1 Notifications & Bulk Emulation
# ---------------------------------------------------------------------------


def test_v1_listener_version_vs_pdu_and_rfc3584_derivation(tmp_path: Path) -> None:
    assert _is_allowed_notification_pdu(SNMP_V1_VERSION, PduType.TRAP)
    assert not _is_allowed_notification_pdu(SNMP_V1_VERSION, PduType.SNMPV2_TRAP)
    assert not _is_allowed_notification_pdu(SNMP_V1_VERSION, PduType.INFORM_REQUEST)
    assert _is_allowed_notification_pdu(SNMP_V2C_VERSION, PduType.SNMPV2_TRAP)
    assert _is_allowed_notification_pdu(SNMP_V2C_VERSION, PduType.INFORM_REQUEST)
    assert not _is_allowed_notification_pdu(SNMP_V2C_VERSION, PduType.TRAP)

    # RFC 3584 §3.1: generic trap 2 (linkDown) -> 1.3.6.1.6.3.1.1.5.3
    msg_generic = SnmpMessage(
        version=SNMP_V1_VERSION,
        community="public",
        pdu=build_trap_pdu(
            enterprise=(1, 3, 6, 1, 4, 1, 999),
            agent_addr="192.0.2.1",
            generic_trap=2,
            specific_trap=0,
            timestamp=4321,
            varbinds=(),
        ),
    )
    ev_generic = notification_event_from_message(msg_generic, source_address=None, bundle=None)
    assert ev_generic.snmp_version == "1"
    assert ev_generic.notification_oid == (1, 3, 6, 1, 6, 3, 1, 1, 5, 3)
    assert ev_generic.uptime == 4321

    # RFC 3584 §3.1: enterpriseSpecific (6) with specific=7 -> enterprise.0.7
    payload = _base_module("ALARM-MIB")
    payload["objects"] = {
        "objA": {
            "oid": "1.3.6.1.4.1.999.1",
            "oid_path": [1, 3, 6, 1, 4, 1, 999, 1],
            "object_type": "OBJECT-TYPE",
            "class": "objecttype",
        },
        "objB": {
            "oid": "1.3.6.1.4.1.999.2",
            "oid_path": [1, 3, 6, 1, 4, 1, 999, 2],
            "object_type": "OBJECT-TYPE",
            "class": "objecttype",
        },
    }
    payload["notifications"] = {
        "customAlarm": {
            "oid": "1.3.6.1.4.1.999.0.7",
            "oid_path": [1, 3, 6, 1, 4, 1, 999, 0, 7],
            "object_type": "NOTIFICATION-TYPE",
            "class": "notificationtype",
            "members": [
                {"module": "ALARM-MIB", "object": "objA"},
                {"module": "ALARM-MIB", "object": "objB"},
            ],
        }
    }
    mod_file = tmp_path / "ALARM-MIB.json"
    _write_json(mod_file, payload)
    bundle = load_bundle(mod_file)

    # Swapped varbinds (objB.1 first, objA.1 second): OID-prefix matching binds correctly
    msg_ent = SnmpMessage(
        version=SNMP_V1_VERSION,
        community="public",
        pdu=build_trap_pdu(
            enterprise=(1, 3, 6, 1, 4, 1, 999),
            agent_addr="192.0.2.1",
            generic_trap=6,
            specific_trap=7,
            timestamp=9876,
            varbinds=(
                RawVarBind(oid=(1, 3, 6, 1, 4, 1, 999, 2, 1), value=IntegerValue(20)),
                RawVarBind(oid=(1, 3, 6, 1, 4, 1, 999, 1, 1), value=IntegerValue(10)),
            ),
        ),
    )
    ev_ent = notification_event_from_message(msg_ent, source_address=None, bundle=bundle)
    assert ev_ent.notification_oid == (1, 3, 6, 1, 4, 1, 999, 0, 7)
    assert ev_ent.notification_name == "ALARM-MIB::customAlarm"
    assert ev_ent.member_bindings[0].member == MibMemberRef("ALARM-MIB", "objA")
    assert ev_ent.member_bindings[0].varbind is not None
    assert ev_ent.member_bindings[0].varbind.value == IntegerValue(10)
    assert ev_ent.member_bindings[1].member == MibMemberRef("ALARM-MIB", "objB")
    assert ev_ent.member_bindings[1].varbind is not None
    assert ev_ent.member_bindings[1].varbind.value == IntegerValue(20)


@pytest.mark.asyncio
async def test_v1_manager_get_bulk_validation_error_index_eomv_and_loop_guard(
    tmp_path: Path,
) -> None:
    payload = _base_module("BULK-MIB")
    payload["objects"] = {
        "sysDescr": {
            "oid": "1.3.6.1.2.1.1.1",
            "oid_path": [1, 3, 6, 1, 2, 1, 1, 1],
            "object_type": "OBJECT-TYPE",
            "class": "objecttype",
        }
    }
    mod_file = tmp_path / "BULK-MIB.json"
    _write_json(mod_file, payload)
    bundle = load_bundle(mod_file)

    v2 = V2cManager(host="127.0.0.1", community="public")
    with pytest.raises(ValueError, match="non_repeaters"):
        await v2.get_bulk("1.3.6.1.2.1.1", non_repeaters=-1)
    with pytest.raises(ValueError, match="max_repetitions"):
        await v2.get_bulk("1.3.6.1.2.1.1", max_repetitions=-1)

    v1 = V1Manager(host="127.0.0.1", community="public", bundle=bundle)
    with pytest.raises(ValueError, match="non_repeaters"):
        await v1.get_bulk("1.3.6.1.2.1.1", non_repeaters=-1)
    with pytest.raises(ValueError, match="max_repetitions"):
        await v1.get_bulk("1.3.6.1.2.1.1", max_repetitions=-1)

    # 1. Error index mapping for 2nd target (1st repeater column failing with GEN_ERR)
    async def _fake_get_next_err(*targets: object) -> Response:
        if len(targets) == 1:
            return Response(
                request_id=1,
                error_status=ErrorStatus.NO_ERROR,
                error_index=0,
                varbinds=(VarBind(oid=(1, 3, 6, 1, 2, 1, 1, 1, 0), value=IntegerValue(1)),),
            )
        return Response(
            request_id=2,
            error_status=ErrorStatus.GEN_ERR,
            error_index=2,  # 2nd repeater -> 3rd overall target (1 non-repeater + 2)
            varbinds=(),
        )

    v1.get_next = _fake_get_next_err  # type: ignore[method-assign]
    err_resp = await v1.get_bulk(
        "1.3.6.1.2.1.1",
        "1.3.6.1.2.1.2",
        "1.3.6.1.2.1.3",
        non_repeaters=1,
        max_repetitions=2,
    )
    assert err_resp.error_status is ErrorStatus.GEN_ERR
    assert err_resp.error_index == 3

    # 2. Enriched synthetic EndOfMibViewValue on noSuchName & non-increasing OID guard
    calls = 0

    async def _fake_get_next_loop(*targets: object) -> Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            # Non-repeater hits noSuchName -> enriched synthetic EOMV
            return Response(
                request_id=1,
                error_status=ErrorStatus.NO_SUCH_NAME,
                error_index=1,
                varbinds=(),
            )
        # Repeater returns non-increasing OID (same OID back) -> guard stops column
        return Response(
            request_id=2,
            error_status=ErrorStatus.NO_ERROR,
            error_index=0,
            varbinds=(VarBind(oid=(1, 3, 6, 1, 2, 1, 1, 1, 0), value=IntegerValue(9)),),
        )

    v1.get_next = _fake_get_next_loop  # type: ignore[method-assign]
    resp = await v1.get_bulk(
        "1.3.6.1.2.1.1.1.0",
        "1.3.6.1.2.1.1.1.0",
        non_repeaters=1,
        max_repetitions=5,
    )
    assert calls == 2  # Stopped after non-increasing OID instead of looping 5 times
    assert len(resp.varbinds) == 2
    assert resp.varbinds[0].value == EndOfMibViewValue()
    assert resp.varbinds[0].display_name == "BULK-MIB::sysDescr.0"
    assert resp.varbinds[0].display_value == "endOfMibView"
    assert resp.varbinds[1].value == EndOfMibViewValue()


# ---------------------------------------------------------------------------
# 4. CLI Hardening
# ---------------------------------------------------------------------------


def test_cli_community_empty_string_and_env_and_key_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Listener --community "" must NOT turn into communities=None (accept-all)!
    listener_sec = parse_listener_cli_security(
        argparse.Namespace(snmp_version="2c", communities=[""], community_envs=None)
    )
    assert listener_sec == V2cListenerCliSecurity(communities=("",))

    # Client --community "" must NOT turn into "public"
    client_sec = parse_cli_security(
        argparse.Namespace(snmp_version="2c", community="", community_env=None)
    )
    assert client_sec == V2cCliSecurity(community="", version="2c")

    # --community-env
    monkeypatch.setenv("TSNMP_TEST_COMM", "s3cr3t")
    env_sec = parse_cli_security(
        argparse.Namespace(snmp_version="2c", community=None, community_env="TSNMP_TEST_COMM")
    )
    assert env_sec == V2cCliSecurity(community="s3cr3t", version="2c")

    with pytest.raises(ValueError, match="Use only one of --community or --community-env"):
        parse_cli_security(
            argparse.Namespace(
                snmp_version="2c", community="public", community_env="TSNMP_TEST_COMM"
            )
        )

    # --auth-key-file and --priv-key-file (file and stdin '-')
    auth_file = tmp_path / "auth.key"
    auth_file.write_text("my-auth-passphrase\n", encoding="utf-8")
    priv_file = tmp_path / "priv.key"
    priv_file.write_text("my-priv-passphrase\r\n", encoding="utf-8")

    v3_sec = parse_cli_security(
        argparse.Namespace(
            snmp_version="3",
            username="alice",
            auth_protocol="sha256",
            auth_key=None,
            auth_key_env=None,
            auth_key_file=str(auth_file),
            priv_protocol="aes128",
            priv_key=None,
            priv_key_env=None,
            priv_key_file=str(priv_file),
            context_name=None,
        )
    )
    assert isinstance(v3_sec, V3CliSecurity)
    assert v3_sec.user.auth_key == b"my-auth-passphrase"
    assert v3_sec.user.priv_key == b"my-priv-passphrase"

    monkeypatch.setattr("sys.stdin", io.StringIO("stdin-auth-secret\n"))
    v3_stdin = parse_cli_security(
        argparse.Namespace(
            snmp_version="3",
            username="alice",
            auth_protocol="sha256",
            auth_key=None,
            auth_key_env=None,
            auth_key_file="-",
            priv_protocol="none",
            priv_key=None,
            priv_key_env=None,
            priv_key_file=None,
            context_name=None,
        )
    )
    assert isinstance(v3_stdin, V3CliSecurity)
    assert v3_stdin.user.auth_key == b"stdin-auth-secret"


def test_cli_varbind_trailing_space_value_bounds_and_flag_validation() -> None:
    # Trailing spaces in str: values preserved
    oid, val = parse_notification_varbind("1.3.6.1.2.1.1.1.0=str:hello   ", bundle=None)
    assert oid == "1.3.6.1.2.1.1.1.0"
    assert val == OctetStringValue(b"hello   ")

    # SMIv2 integer range enforcement & IPv4 validation
    with pytest.raises(ValueError, match="out of range"):
        parse_snmp_value(f"int:{2**31}", bundle=None)
    with pytest.raises(ValueError, match="out of range"):
        parse_snmp_value(f"counter32:{2**32}", bundle=None)
    with pytest.raises(ValueError, match="out of range"):
        parse_snmp_value(f"counter64:{2**64}", bundle=None)
    with pytest.raises(ValueError, match="Invalid IPv4 address"):
        parse_snmp_value("ip:999.1.2.3", bundle=None)
    assert parse_snmp_value("ip:192.0.2.1", bundle=None) == IpAddressValue("192.0.2.1")

    # Network & trap numeric bounds
    with pytest.raises(ValueError, match="--port"):
        validate_network_options(argparse.Namespace(port=0, timeout=1.0, retries=0))
    validate_network_options(
        argparse.Namespace(port=0, timeout=1.0, retries=0), allow_ephemeral_port=True
    )
    with pytest.raises(ValueError, match="--timeout"):
        validate_network_options(argparse.Namespace(port=161, timeout=float("nan"), retries=0))
    with pytest.raises(ValueError, match="--retries"):
        validate_network_options(argparse.Namespace(port=161, timeout=1.0, retries=-1))

    # --uptime 0 rejected with --snmp-version 1 (since default is None)
    parser = build_parser()
    v1_args = parser.parse_args(
        [
            "trap",
            "--host",
            "127.0.0.1",
            "--snmp-version",
            "1",
            "--enterprise",
            "1.3.6.1.4.1.999",
            "--uptime",
            "0",
        ]
    )
    with pytest.raises(ValueError, match="--uptime is invalid with --snmp-version 1"):
        validate_trap_version_flags(v1_args)

    v1_bad_generic = parser.parse_args(
        [
            "trap",
            "--host",
            "127.0.0.1",
            "--snmp-version",
            "1",
            "--enterprise",
            "1.3.6.1.4.1.999",
            "--generic-trap",
            "7",
        ]
    )
    with pytest.raises(ValueError, match="--generic-trap must be between 0 and 6"):
        validate_trap_version_flags(v1_bad_generic)


def test_cli_keyboard_interrupt_exit_codes() -> None:
    with patch("trishul_snmp.cli.main._handle_listen", side_effect=KeyboardInterrupt):
        assert cli_main(["listen", "--port", "0"]) == 0
    with patch("trishul_snmp.cli.main._handle_get", side_effect=KeyboardInterrupt):
        assert cli_main(["get", "--host", "127.0.0.1", "1.3.6.1.2.1.1.1.0"]) == 130


def test_cli_output_json_schema_empty_display_value_and_ipv6() -> None:
    # Empty display_value (e.g. 0-bit BITS) must not fall back to to_display_string() ("00")
    vb = VarBind(oid=(1, 3, 6, 1, 4, 1, 9, 1, 0), value=OctetStringValue(b"\x00"), display_value="")
    resp = Response(request_id=1, error_status=ErrorStatus.NO_ERROR, error_index=0, varbinds=(vb,))
    assert render_response(resp, json_output=False, numeric=True) == "1.3.6.1.4.1.9.1.0 = "
    parsed = json.loads(render_response(resp, json_output=True, numeric=True))
    assert parsed["varbinds"][0]["display_value"] == ""
    assert parsed["varbinds"][0]["value"] == "00"

    # Non-UTF8 context_name falls back to hex, community=None omitted, IPv6 bracketed in text
    ev = NotificationEvent(
        request_id=3,
        community=None,
        source_address=("::1", 40162, 0, 0),
        pdu_type="snmpv2-trap",
        varbinds=(
            VarBind(oid=(1, 3, 6, 1, 1), value=OpaqueValue(b"\xab"), display_value="ab"),
            VarBind(oid=(1, 3, 6, 1, 2), value=NullValue(), display_value="null"),
        ),
        snmp_version="3",
        username="bob",
        context_name=b"\xff\xfe",
    )
    text = render_notification_event(ev, json_output=False, numeric=True)
    assert "source=[::1]:40162" in text
    data = json.loads(render_notification_event(ev, json_output=True, numeric=True))
    assert "community" not in data
    assert data["context_name"] == "fffe"
    assert data["varbinds"][0]["value"] == "ab"
    assert data["varbinds"][1]["value"] is None


def test_main_module_is_importable_without_executing_cli() -> None:
    mod = importlib.import_module("trishul_snmp.__main__")
    assert hasattr(mod, "run")


# ---------------------------------------------------------------------------
# 5. Public Exports & Session Recovery Unification
# ---------------------------------------------------------------------------


def test_public_exports_match_package_and_subpackages() -> None:
    from trishul_snmp import manager, mib, notify, transport

    for name in (
        "TsnmpError",
        "WalkError",
        "NodeValueMetadata",
        "SnmpManager",
        "V3Manager",
        "UdpServer",
        "V1Notifier",
        "V3Notifier",
        "SnmpNotifier",
        "SnmpNotificationListener",
        "DropReason",
    ):
        assert hasattr(trishul_snmp, name), f"Missing top-level export: {name}"
        assert name in trishul_snmp.__all__, f"Missing from __all__: {name}"

    assert manager.SnmpManager is SnmpManager
    assert manager.V3Manager is V3Manager
    assert manager.WalkError is WalkError
    assert mib.NodeValueMetadata is NodeValueMetadata
    assert mib.MibBundle is MibBundle
    assert transport.UdpServer is UdpServer
    assert notify.V1Notifier is V1Notifier
    assert notify.V3Notifier is V3Notifier
    assert notify.SnmpNotifier is SnmpNotifier
    assert notify.SnmpNotificationListener is SnmpNotificationListener
    assert notify.DropReason is DropReason
    assert issubclass(WalkError, TsnmpError)
