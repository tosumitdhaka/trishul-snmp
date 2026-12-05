"""Tests for PR 4 modularization, SnmpManager.set(), streaming walks, and arc-trie MIB."""

from __future__ import annotations

from pathlib import Path

import pytest

import trishul_snmp
from trishul_snmp import (
    AuthProtocol,
    ErrorStatus,
    IntegerValue,
    OctetStringValue,
    PrivProtocol,
    TimeTicksValue,
    UsmUser,
    V1Manager,
    V2cManager,
    V2cResponder,
    V3Manager,
    WalkError,
)
from trishul_snmp.cli import args as cli_args
from trishul_snmp.cli import common as cli_common
from trishul_snmp.cli import security as cli_security
from trishul_snmp.cli import values as cli_values
from trishul_snmp.errors import UnknownOidError
from trishul_snmp.mib import registry as mib_registry
from trishul_snmp.mib import schema as mib_schema
from trishul_snmp.mib.bundle import MibBundle
from trishul_snmp.mib.models import MibModuleRecord, MibNode, MibTypeRecord
from trishul_snmp.mib.registry import MibRegistry, _OidIndexEntry
from trishul_snmp.mib.render import enrich_varbinds
from trishul_snmp.security import usm, usm_crypto, usm_keys
from trishul_snmp.types import OID, VarBind
from trishul_snmp.wire.message import SnmpMessage, decode_message, encode_message
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind


class _StubUdpClient:
    """In-memory UDP client for testing SnmpManager without real sockets."""

    def __init__(self, handler: object) -> None:
        self._handler = handler
        self.sent: list[bytes] = []
        self._inbox: list[bytes] = []
        self._open = False

    @property
    def is_open(self) -> bool:
        return self._open

    async def open(self) -> None:
        self._open = True

    async def close(self) -> None:
        self._open = False

    async def send(self, data: bytes) -> None:
        self.sent.append(data)
        reply = self._handler(data)  # type: ignore[operator]
        if reply is not None:
            self._inbox.append(reply)

    async def receive(self, timeout: float | None = None) -> bytes:
        del timeout
        return self._inbox.pop(0)


def _node(
    *,
    module: str,
    name: str,
    oid: OID,
    class_name: str = "objecttype",
    object_type: str = "OBJECT-TYPE",
    nodetype: str | None = None,
    syntax: str | None = None,
    enums: dict[str, int] | None = None,
    units: str | None = None,
) -> MibNode:
    return MibNode(
        module=module,
        name=name,
        oid=oid,
        class_name=class_name,
        object_type=object_type,
        nodetype=nodetype,
        syntax=syntax,
        max_access=None,
        status="current",
        index=None,
        augments=None,
        description=None,
        members=None,
        constraints=None,
        enums=enums,
        units=units,
    )


def _module(
    *,
    module: str,
    imports: dict[str, tuple[str, ...]] | None = None,
    objects: dict[str, MibNode] | None = None,
    types: dict[str, MibTypeRecord] | None = None,
) -> MibModuleRecord:
    return MibModuleRecord(
        module=module,
        language="SMIv2",
        generated_by="trishul-smi",
        generated_at="2026-12-05T00:00:00Z",
        schema_version="1.1",
        producer_version="0.4.3",
        imports=imports or {},
        objects=objects or {},
        notifications={},
        types=types or {},
        module_metadata={},
    )


def _sample_bundle() -> MibBundle:
    tc_module = _module(
        module="SAMPLE-TC",
        types={
            "AdminState": MibTypeRecord(
                module="SAMPLE-TC",
                name="AdminState",
                class_name="textualconvention",
                base_type="Integer32",
                display_hint=None,
                status="current",
                constraints={"kind": "enum", "data": [["enabled", 1], ["disabled", 2]]},
            ),
        },
    )
    app_module = _module(
        module="SAMPLE-MIB",
        imports={"SAMPLE-TC": ("AdminState",)},
        objects={
            "sampleRoot": _node(
                module="SAMPLE-MIB",
                name="sampleRoot",
                oid=(1, 3, 6, 1, 4, 1, 55555),
                class_name="objectidentity",
                object_type="OBJECT IDENTIFIER",
            ),
            "sysName": _node(
                module="SAMPLE-MIB",
                name="sysName",
                oid=(1, 3, 6, 1, 4, 1, 55555, 1),
                class_name="objecttype",
                object_type="OBJECT-TYPE",
                nodetype="scalar",
                syntax="DisplayString",
            ),
            "adminState": _node(
                module="SAMPLE-MIB",
                name="adminState",
                oid=(1, 3, 6, 1, 4, 1, 55555, 2),
                class_name="objecttype",
                object_type="OBJECT-TYPE",
                nodetype="scalar",
                syntax="AdminState",
            ),
            "portSpeed": _node(
                module="SAMPLE-MIB",
                name="portSpeed",
                oid=(1, 3, 6, 1, 4, 1, 55555, 3),
                class_name="objecttype",
                object_type="OBJECT-TYPE",
                nodetype="column",
                syntax="Integer32",
                enums={"fast": 100, "gigabit": 1000},
                units="Mbps",
            ),
        },
    )
    registry = MibRegistry({"SAMPLE-TC": tc_module, "SAMPLE-MIB": app_module})
    return MibBundle(registry, source=Path("sample.json"))


def test_version_bumped_to_0_7_0() -> None:
    assert trishul_snmp.__version__ == "0.7.2"


def test_modularization_reexports_backward_compatible() -> None:
    # USM re-exports
    assert usm.AuthProtocol is usm_crypto.AuthProtocol
    assert usm.PrivProtocol is usm_crypto.PrivProtocol
    assert usm._AuthSpec is usm_crypto._AuthSpec
    assert usm._AUTH_TAG_LENGTHS is usm_crypto._AUTH_TAG_LENGTHS
    assert usm._AUTH_LOCALIZED_KEY_LENGTHS is usm_crypto._AUTH_LOCALIZED_KEY_LENGTHS
    assert usm._import_3des_algorithm is usm_crypto._import_3des_algorithm
    assert usm._require_cryptography is usm_crypto._require_cryptography
    assert usm._LocalizedKeyCache is usm_keys._LocalizedKeyCache
    assert usm._password_to_ku is usm_keys._password_to_ku
    assert usm._localize_key is usm_keys._localize_key
    assert usm._localize_key_rfc3414 is usm_keys._localize_key_rfc3414

    # MIB schema re-exports
    assert mib_registry.parse_oid is mib_schema.parse_oid
    assert mib_registry.oid_to_string is mib_schema.oid_to_string
    assert mib_registry.normalize_module_payload is mib_schema.normalize_module_payload
    assert mib_registry.normalize_node_map is mib_schema.normalize_node_map
    assert mib_registry.normalize_type_map is mib_schema.normalize_type_map
    assert mib_registry.validate_schema_version is mib_schema.validate_schema_version

    # CLI common re-exports
    assert cli_common.add_live_options is cli_args.add_live_options
    assert cli_common.validate_network_options is cli_args.validate_network_options
    assert cli_common.parse_cli_security is cli_security.parse_cli_security
    assert cli_common.parse_listener_cli_security is cli_security.parse_listener_cli_security
    assert cli_common._reject_v3_flags is cli_security._reject_v3_flags
    assert cli_common.parse_snmp_value is cli_values.parse_snmp_value
    assert cli_common.parse_hex_bytes is cli_values.parse_hex_bytes


def test_arc_trie_registry_exact_prefix_miss_and_precedence() -> None:
    oid = (1, 3, 6, 1, 4, 1, 77777, 1)
    structural = _node(
        module="A-MIB",
        name="structAlias",
        oid=oid,
        class_name="objectidentity",
        object_type="OBJECT IDENTIFIER",
    )
    object_type = _node(
        module="Z-MIB",
        name="realObj",
        oid=oid,
        class_name="objecttype",
        object_type="OBJECT-TYPE",
        nodetype="column",
        enums={"ok": 1, "fail": 2},
        units="items",
    )
    mod_a = _module(
        module="A-MIB",
        objects={"structAlias": structural},
    )
    mod_z = _module(
        module="Z-MIB",
        objects={"realObj": object_type},
    )
    reg = MibRegistry(
        {"A-MIB": mod_a, "Z-MIB": mod_z},
        oid_index={oid: _OidIndexEntry(module="A-MIB", symbol="structAlias")},
    )

    # Exact hit prefers OBJECT-TYPE over OBJECT IDENTIFIER
    exact = reg.lookup_oid(oid)
    assert exact.symbol == "realObj"
    assert exact.module == "Z-MIB"
    assert exact.suffix == ()

    # Prefix hit walks arc trie without slicing
    prefix = reg.lookup_oid((*oid, 42, 7))
    assert prefix.symbol == "realObj"
    assert prefix.suffix == (42, 7)

    # Fast-path validated OID returns identical match
    assert reg._lookup_validated_oid((*oid, 42, 7)) == prefix

    # Unknown OID raises UnknownOidError
    with pytest.raises(UnknownOidError):
        reg.lookup_oid((1, 3, 6, 1, 9, 9, 9))

    # Reverse enum map is cached by identity
    rev1 = reg.reverse_enum_map("Z-MIB", "realObj")
    rev2 = reg.reverse_enum_map("Z-MIB", "realObj")
    assert rev1 is rev2
    assert rev1 == {1: "ok", 2: "fail"}


def test_single_pass_enrich_varbinds_uses_cached_enum_maps() -> None:
    bundle = _sample_bundle()
    varbinds = (
        VarBind(oid=(1, 3, 6, 1, 4, 1, 55555, 2, 0), value=IntegerValue(1)),
        VarBind(oid=(1, 3, 6, 1, 4, 1, 55555, 3, 5), value=IntegerValue(1000)),
        VarBind(oid=(1, 3, 6, 1, 4, 1, 99999, 1, 0), value=IntegerValue(7)),
    )
    enriched = enrich_varbinds(bundle, varbinds)
    assert enriched[0].display_name == "SAMPLE-MIB::adminState.0"
    assert enriched[0].display_value == "enabled(1)"
    assert enriched[0].enum_label == "enabled"
    assert enriched[1].display_name == "SAMPLE-MIB::portSpeed.5"
    assert enriched[1].display_value == "gigabit(1000)"
    assert enriched[1].units == "Mbps"
    assert enriched[2].display_name is None
    assert enriched[2].display_value == "7"


@pytest.mark.asyncio
async def test_manager_set_v1_and_v2c_and_validation() -> None:
    bundle = _sample_bundle()

    def echo_set_handler(data: bytes) -> bytes:
        req = decode_message(data)
        assert req.pdu.pdu_type is PduType.SET
        resp = SnmpMessage(
            version=req.version,
            community=req.community,
            pdu=Pdu(
                pdu_type=PduType.RESPONSE,
                request_id=req.pdu.request_id,
                error_status=0,
                error_index=0,
                varbinds=req.pdu.varbinds,
            ),
        )
        return encode_message(resp)

    # Empty targets rejected
    v2c = V2cManager(host="127.0.0.1", community="private", bundle=bundle)
    with pytest.raises(ValueError, match="At least one"):
        await v2c.set()

    # v2c SET with symbolic target + MIB enrichment
    v2c._session._client = _StubUdpClient(echo_set_handler)  # type: ignore[assignment]
    v2c._session._dispatcher._client = v2c._session._client
    resp_v2c = await v2c.set(
        ("SAMPLE-MIB::sysName.0", OctetStringValue(b"core-rtr-1")),
        ("SAMPLE-MIB::adminState.0", IntegerValue(2)),
    )
    assert resp_v2c.error_status is ErrorStatus.NO_ERROR
    assert resp_v2c.varbinds[0].display_name == "SAMPLE-MIB::sysName.0"
    assert resp_v2c.varbinds[0].display_value == "core-rtr-1"
    assert resp_v2c.varbinds[1].display_value == "disabled(2)"

    # v1 SET encodes version 0
    v1 = V1Manager(host="127.0.0.1", community="private", bundle=bundle)
    stub_v1 = _StubUdpClient(echo_set_handler)
    v1._session._client = stub_v1  # type: ignore[assignment]
    v1._session._dispatcher._client = stub_v1
    resp_v1 = await v1.set(("1.3.6.1.4.1.55555.1.0", OctetStringValue(b"v1-box")))
    assert resp_v1.error_status is ErrorStatus.NO_ERROR
    assert decode_message(stub_v1.sent[0]).version == 0


@pytest.mark.asyncio
async def test_manager_set_v3_and_error_response() -> None:
    user = UsmUser(
        username="writer",
        auth_protocol=AuthProtocol.SHA256,
        auth_key=b"authsecret123",
        priv_protocol=PrivProtocol.AES128,
        priv_key=b"privsecret123",
    )
    v3 = V3Manager(host="127.0.0.1", user=user)
    agent_model = usm.UsmModel(user=user)
    engine_id = b"\x80\x00\x1f\x88\x80" + b"\x11" * 8
    agent_model._engine_id = engine_id
    agent_model._engine_boots = 1
    agent_model._engine_time = 100

    # Pre-seed client engine state
    client_model = v3._session._security
    assert isinstance(client_model, usm.UsmModel)
    client_model._adopt_engine_state(engine_id, 1, 100)

    def v3_handler(data: bytes) -> bytes:
        pdu = agent_model.unwrap_message(data)
        assert pdu is not None
        assert pdu.pdu_type is PduType.SET
        reply_pdu = Pdu(
            pdu_type=PduType.RESPONSE,
            request_id=pdu.request_id,
            error_status=int(ErrorStatus.NOT_WRITABLE),
            error_index=1,
            varbinds=pdu.varbinds,
        )
        return agent_model.wrap_pdu(reply_pdu)

    stub = _StubUdpClient(v3_handler)
    v3._session._client = stub  # type: ignore[assignment]
    v3._session._dispatcher._client = stub
    resp = await v3.set(("1.3.6.1.2.1.1.5.0", OctetStringValue(b"newname")))
    assert resp.error_status is ErrorStatus.NOT_WRITABLE
    assert resp.error_index == 1


@pytest.mark.asyncio
async def test_manager_set_against_v2c_responder() -> None:
    async with V2cResponder(host="127.0.0.1", port=0, communities=["public"]) as responder:
        port = (responder.local_address or ("127.0.0.1", 0))[1]
        async with V2cManager(host="127.0.0.1", port=port, community="public") as mgr:
            import asyncio

            serve_task = asyncio.create_task(responder.serve(count=1))
            resp = await mgr.set(("1.3.6.1.2.1.1.5.0", OctetStringValue(b"router")))
            await serve_task
    assert resp.error_status is ErrorStatus.NOT_WRITABLE
    assert resp.error_index == 1


@pytest.mark.asyncio
async def test_streaming_iter_walk_and_iter_bulkwalk() -> None:
    root: OID = (1, 3, 6, 1, 4, 1, 55555, 3)
    table = [RawVarBind(oid=(*root, i), value=IntegerValue(i * 10)) for i in range(1, 7)]

    def table_handler(data: bytes) -> bytes:
        req = decode_message(data)
        start = req.pdu.varbinds[0].oid
        max_rep = req.pdu.error_index if req.pdu.pdu_type is PduType.GET_BULK else 1
        out = [vb for vb in table if vb.oid > start][:max_rep]
        if not out:
            if req.version == 0:
                resp_pdu = Pdu(
                    pdu_type=PduType.RESPONSE,
                    request_id=req.pdu.request_id,
                    error_status=int(ErrorStatus.NO_SUCH_NAME),
                    error_index=1,
                    varbinds=req.pdu.varbinds,
                )
            else:
                resp_pdu = Pdu(
                    pdu_type=PduType.RESPONSE,
                    request_id=req.pdu.request_id,
                    error_status=0,
                    error_index=0,
                    varbinds=(
                        RawVarBind(oid=(1, 3, 6, 1, 4, 1, 55556, 1), value=TimeTicksValue(0)),
                    ),
                )
        else:
            resp_pdu = Pdu(
                pdu_type=PduType.RESPONSE,
                request_id=req.pdu.request_id,
                error_status=0,
                error_index=0,
                varbinds=tuple(out),
            )
        return encode_message(
            SnmpMessage(version=req.version, community=req.community, pdu=resp_pdu)
        )

    # v2c streaming early termination: break after 2 items with max_repetitions=2 -> only 1 PDU!
    v2c = V2cManager(host="127.0.0.1", community="public")
    stub_v2c = _StubUdpClient(table_handler)
    v2c._session._client = stub_v2c  # type: ignore[assignment]
    v2c._session._dispatcher._client = stub_v2c

    streamed: list[VarBind] = []
    async for vb in v2c.iter_bulkwalk(root, max_repetitions=2):
        streamed.append(vb)
        if len(streamed) == 2:
            break
    assert [vb.oid for vb in streamed] == [(*root, 1), (*root, 2)]
    assert len(stub_v2c.sent) == 1

    # Full iter_walk matches walk()
    full_stream = [vb async for vb in v2c.iter_walk(root, bulk=False)]
    full_walk = list(await v2c.walk(root, bulk=False))
    assert full_stream == full_walk
    assert len(full_stream) == 6

    # v1 iter_bulkwalk streams via GETNEXT and terminates cleanly on noSuchName
    v1 = V1Manager(host="127.0.0.1", community="public")
    stub_v1 = _StubUdpClient(table_handler)
    v1._session._client = stub_v1  # type: ignore[assignment]
    v1._session._dispatcher._client = stub_v1
    v1_stream = [vb async for vb in v1.iter_bulkwalk(root)]
    assert len(v1_stream) == 6
    assert all(decode_message(raw).pdu.pdu_type is PduType.GET_NEXT for raw in stub_v1.sent)

    # Error propagation during streaming raises WalkError
    def err_handler(data: bytes) -> bytes:
        req = decode_message(data)
        return encode_message(
            SnmpMessage(
                version=req.version,
                community=req.community,
                pdu=Pdu(
                    pdu_type=PduType.RESPONSE,
                    request_id=req.pdu.request_id,
                    error_status=int(ErrorStatus.GEN_ERR),
                    error_index=1,
                    varbinds=req.pdu.varbinds,
                ),
            )
        )

    v2c_err = V2cManager(host="127.0.0.1", community="public")
    stub_err = _StubUdpClient(err_handler)
    v2c_err._session._client = stub_err  # type: ignore[assignment]
    v2c_err._session._dispatcher._client = stub_err
    with pytest.raises(WalkError, match="gen_err"):
        _ = [vb async for vb in v2c_err.iter_walk(root)]
