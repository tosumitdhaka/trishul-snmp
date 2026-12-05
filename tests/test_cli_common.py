from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from trishul_snmp.cli.common import (
    V2cCliSecurity,
    V2cListenerCliSecurity,
    V3CliSecurity,
    load_bundle_from_args,
    parse_cli_security,
    parse_decode_notification_user,
    parse_hex_bytes,
    parse_listener_cli_security,
    parse_notification_varbind,
    parse_notification_varbinds,
    parse_snmp_value,
    resolve_oid_target,
    validate_inform_version,
    validate_trap_version_flags,
)
from trishul_snmp.security.usm import AuthProtocol, PrivProtocol
from trishul_snmp.types import (
    Counter32Value,
    Counter64Value,
    Gauge32Value,
    IntegerValue,
    IpAddressValue,
    NullValue,
    ObjectIdentifierValue,
    OctetStringValue,
    OpaqueValue,
    TimeTicksValue,
)


def _write_json(path: Path, payload: dict[object, object]) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _base_module(*, module: str) -> dict[object, object]:
    return {
        "module": module,
        "language": "SMIv2",
        "generated_by": "trishul-smi",
        "generated_at": "2026-05-06T12:00:00Z",
        "imports": {},
        "objects": {},
        "types": {},
        "notifications": {},
        "module_metadata": {"lastupdated": None, "revisions": []},
    }


def _if_mib_payload() -> dict[object, object]:
    payload = _base_module(module="IF-MIB")
    payload["objects"] = {
        "ifDescr": {
            "oid": "1.3.6.1.2.1.2.2.1.2",
            "oid_path": [1, 3, 6, 1, 2, 1, 2, 2, 1, 2],
            "object_type": "OBJECT-TYPE",
            "class": "objecttype",
            "nodetype": "column",
            "syntax": "DisplayString",
            "max_access": "read-only",
            "status": "current",
        }
    }
    return payload


def _security_args(**overrides: object) -> argparse.Namespace:
    data: dict[str, object] = {
        "snmp_version": "2c",
        "community": None,
        "username": None,
        "auth_protocol": "none",
        "auth_key": None,
        "auth_key_env": None,
        "priv_protocol": "none",
        "priv_key": None,
        "priv_key_env": None,
        "context_name": "",
        "local_engine_id": None,
        "local_engine_boots": None,
        "local_engine_time": None,
    }
    data.update(overrides)
    return argparse.Namespace(**data)


def _listener_security_args(**overrides: object) -> argparse.Namespace:
    data: dict[str, object] = {
        "snmp_version": "2c",
        "communities": None,
        "username": None,
        "auth_protocol": "none",
        "auth_key": None,
        "auth_key_env": None,
        "priv_protocol": "none",
        "priv_key": None,
        "priv_key_env": None,
        "local_engine_id": None,
        "local_engine_boots": None,
        "local_engine_time": None,
    }
    data.update(overrides)
    return argparse.Namespace(**data)


def _decode_security_args(**overrides: object) -> argparse.Namespace:
    data: dict[str, object] = {
        "snmp_version": "2c",
        "username": None,
        "auth_protocol": "none",
        "auth_key": None,
        "auth_key_env": None,
        "priv_protocol": "none",
        "priv_key": None,
        "priv_key_env": None,
    }
    data.update(overrides)
    return argparse.Namespace(**data)


def test_load_bundle_from_args_handles_missing_and_present_bundle(tmp_path: Path) -> None:
    assert load_bundle_from_args(argparse.Namespace(bundle=None)) is None

    _write_json(tmp_path / "IF-MIB.json", _if_mib_payload())
    bundle = load_bundle_from_args(argparse.Namespace(bundle=tmp_path / "IF-MIB.json"))

    assert bundle is not None
    assert bundle.resolve("IF-MIB::ifDescr.7") == (1, 3, 6, 1, 2, 1, 2, 2, 1, 2, 7)


def test_parse_cli_security_defaults_to_v2c_public() -> None:
    parsed = parse_cli_security(_security_args())

    assert isinstance(parsed, V2cCliSecurity)
    assert parsed.community == "public"


def test_parse_cli_security_builds_v3_noauthnopriv() -> None:
    parsed = parse_cli_security(
        _security_args(snmp_version="3", username="alice", context_name="alerts")
    )

    assert isinstance(parsed, V3CliSecurity)
    assert parsed.user.username == "alice"
    assert parsed.user.auth_protocol is AuthProtocol.NONE
    assert parsed.user.priv_protocol is PrivProtocol.NONE
    assert parsed.context_name == b"alerts"
    assert parsed.local_engine is None


def test_parse_cli_security_builds_v3_authpriv_from_env(monkeypatch) -> None:
    monkeypatch.setenv("TSNMP_AUTH", "auth-secret")
    monkeypatch.setenv("TSNMP_PRIV", "priv-secret")

    parsed = parse_cli_security(
        _security_args(
            snmp_version="3",
            username="alice",
            auth_protocol="sha256",
            auth_key_env="TSNMP_AUTH",
            priv_protocol="aes128",
            priv_key_env="TSNMP_PRIV",
        )
    )

    assert isinstance(parsed, V3CliSecurity)
    assert parsed.user.auth_protocol is AuthProtocol.SHA256
    assert parsed.user.auth_key == b"auth-secret"
    assert parsed.user.priv_protocol is PrivProtocol.AES128
    assert parsed.user.priv_key == b"priv-secret"


def test_parse_cli_security_rejects_v3_with_community() -> None:
    with pytest.raises(ValueError, match="--community is invalid with --snmp-version 3"):
        parse_cli_security(_security_args(snmp_version="3", community="public", username="alice"))


def test_parse_cli_security_rejects_missing_auth_key() -> None:
    with pytest.raises(
        ValueError, match="exactly one of --auth-key, --auth-key-env, or --auth-key-file"
    ):
        parse_cli_security(
            _security_args(
                snmp_version="3",
                username="alice",
                auth_protocol="md5",
            )
        )


def test_parse_cli_security_rejects_priv_without_auth() -> None:
    with pytest.raises(ValueError, match="--priv-protocol requires --auth-protocol"):
        parse_cli_security(
            _security_args(
                snmp_version="3",
                username="alice",
                priv_protocol="aes128",
                priv_key="secret",
            )
        )


def test_parse_cli_security_requires_local_engine_for_v3_trap() -> None:
    with pytest.raises(ValueError, match="SNMPv3 trap requires --local-engine-id"):
        parse_cli_security(
            _security_args(snmp_version="3", username="alice"),
            require_local_engine=True,
            allow_local_engine=True,
        )


def test_parse_cli_security_builds_v3_local_engine_for_trap() -> None:
    parsed = parse_cli_security(
        _security_args(
            snmp_version="3",
            username="alice",
            local_engine_id="80:00:01:02:03",
            local_engine_boots=7,
            local_engine_time=99,
        ),
        require_local_engine=True,
        allow_local_engine=True,
    )

    assert isinstance(parsed, V3CliSecurity)
    assert parsed.local_engine is not None
    assert parsed.local_engine.engine_id == bytes.fromhex("8000010203")
    assert parsed.local_engine.engine_boots == 7
    assert parsed.local_engine.engine_time == 99


def test_parse_cli_security_rejects_local_engine_when_not_allowed() -> None:
    with pytest.raises(ValueError, match="only valid for SNMPv3 trap"):
        parse_cli_security(
            _security_args(
                snmp_version="3",
                username="alice",
                local_engine_id="8000010203",
                local_engine_boots=1,
                local_engine_time=2,
            )
        )


def test_parse_cli_security_rejects_missing_env_secret(monkeypatch) -> None:
    monkeypatch.delenv("TSNMP_AUTH", raising=False)

    with pytest.raises(ValueError, match="Environment variable TSNMP_AUTH is not set"):
        parse_cli_security(
            _security_args(
                snmp_version="3",
                username="alice",
                auth_protocol="sha1",
                auth_key_env="TSNMP_AUTH",
            )
        )


def test_parse_cli_security_builds_v1_community() -> None:
    parsed = parse_cli_security(_security_args(snmp_version="1", community="private"))

    assert isinstance(parsed, V2cCliSecurity)
    assert parsed.community == "private"
    assert parsed.version == "1"


def test_parse_cli_security_v1_defaults_to_public_community() -> None:
    parsed = parse_cli_security(_security_args(snmp_version="1"))

    assert isinstance(parsed, V2cCliSecurity)
    assert parsed.community == "public"
    assert parsed.version == "1"


def test_parse_cli_security_rejects_v3_flags_with_v1() -> None:
    with pytest.raises(ValueError, match="--username is invalid with --snmp-version 1"):
        parse_cli_security(_security_args(snmp_version="1", username="alice"))
    with pytest.raises(ValueError, match="--context-name is invalid with --snmp-version 1"):
        parse_cli_security(_security_args(snmp_version="1", context_name="alerts"))
    with pytest.raises(
        ValueError, match=r"--local-engine-\* options are invalid with --snmp-version 1"
    ):
        parse_cli_security(
            _security_args(
                snmp_version="1",
                local_engine_id="8000010203",
                local_engine_boots=1,
                local_engine_time=2,
            )
        )


def test_parse_listener_cli_security_accepts_v1_community_listener() -> None:
    parsed = parse_listener_cli_security(
        _listener_security_args(snmp_version="1", communities=["public"])
    )

    assert isinstance(parsed, V2cListenerCliSecurity)
    assert parsed.communities == ("public",)


def test_parse_listener_cli_security_rejects_v3_flags_with_v1() -> None:
    with pytest.raises(ValueError, match="--auth-protocol is invalid with --snmp-version 1"):
        parse_listener_cli_security(_listener_security_args(snmp_version="1", auth_protocol="md5"))


def test_parse_decode_notification_user_accepts_v1_without_credentials() -> None:
    assert parse_decode_notification_user(_decode_security_args(snmp_version="1")) is None


def test_parse_decode_notification_user_rejects_v3_flags_with_v1() -> None:
    with pytest.raises(ValueError, match="--username is invalid with --snmp-version 1"):
        parse_decode_notification_user(_decode_security_args(snmp_version="1", username="alice"))


@pytest.mark.parametrize(
    ("auth_choice", "protocol"),
    [
        ("sha224", AuthProtocol.SHA224),
        ("sha384", AuthProtocol.SHA384),
        ("sha512", AuthProtocol.SHA512),
    ],
)
def test_parse_cli_security_supports_sha2_auth_choices(auth_choice: str, protocol) -> None:
    parsed = parse_cli_security(
        _security_args(
            snmp_version="3",
            username="alice",
            auth_protocol=auth_choice,
            auth_key="secret",
        )
    )

    assert isinstance(parsed, V3CliSecurity)
    assert parsed.user.auth_protocol is protocol


@pytest.mark.parametrize(
    ("priv_choice", "protocol"),
    [
        ("aes192", PrivProtocol.AES192),
        ("aes256", PrivProtocol.AES256),
        ("3des-ede", PrivProtocol.THREEDES_EDE),
    ],
)
def test_parse_cli_security_supports_reeder_priv_choices(priv_choice: str, protocol) -> None:
    parsed = parse_cli_security(
        _security_args(
            snmp_version="3",
            username="alice",
            auth_protocol="md5",
            auth_key="secret",
            priv_protocol=priv_choice,
            priv_key="priv-secret",
        )
    )

    assert isinstance(parsed, V3CliSecurity)
    assert parsed.user.priv_protocol is protocol


def test_parse_cli_security_rejects_des_priv_at_cli_level() -> None:
    with pytest.raises(ValueError, match="single-DES primitive"):
        parse_cli_security(
            _security_args(
                snmp_version="3",
                username="alice",
                auth_protocol="md5",
                auth_key="secret",
                priv_protocol="des",
                priv_key="priv-secret",
            )
        )


def _trap_args(**overrides: object) -> argparse.Namespace:
    data: dict[str, object] = {
        "snmp_version": "2c",
        "notification": "1.3.6.1.6.3.1.1.5.3",
        "uptime": None,
        "enterprise": None,
        "agent_addr": None,
        "generic_trap": None,
        "specific_trap": None,
        "timestamp": None,
    }
    data.update(overrides)
    return argparse.Namespace(**data)


def test_validate_trap_version_flags_passes_v1_with_enterprise() -> None:
    validate_trap_version_flags(
        _trap_args(
            snmp_version="1",
            notification=None,
            enterprise="1.3.6.1.4.1.999",
        )
    )


def test_validate_trap_version_flags_rejects_v1_without_enterprise() -> None:
    with pytest.raises(ValueError, match="--enterprise is required with --snmp-version 1"):
        validate_trap_version_flags(_trap_args(snmp_version="1", notification=None))


def test_validate_trap_version_flags_rejects_v1_positional_target() -> None:
    with pytest.raises(ValueError, match="positional notification OID is invalid"):
        validate_trap_version_flags(_trap_args(snmp_version="1", enterprise="1.3.6.1.4.1.999"))


def test_validate_trap_version_flags_rejects_v1_uptime() -> None:
    with pytest.raises(ValueError, match="--uptime is invalid with --snmp-version 1"):
        validate_trap_version_flags(
            _trap_args(
                snmp_version="1",
                notification=None,
                enterprise="1.3.6.1.4.1.999",
                uptime=55,
            )
        )


@pytest.mark.parametrize(
    ("flag", "name"),
    [
        ("enterprise", "--enterprise"),
        ("agent_addr", "--agent-addr"),
        ("generic_trap", "--generic-trap"),
        ("specific_trap", "--specific-trap"),
        ("timestamp", "--timestamp"),
    ],
)
def test_validate_trap_version_flags_rejects_v1_flags_with_v2c(flag: str, name: str) -> None:
    with pytest.raises(ValueError, match=f"{name} requires --snmp-version 1"):
        validate_trap_version_flags(_trap_args(**{flag: 1}))


def test_validate_inform_version_passes_for_v2c_and_v3() -> None:
    validate_inform_version(_trap_args(snmp_version="2c"))
    validate_inform_version(_trap_args(snmp_version="3"))


def test_validate_inform_version_rejects_v1() -> None:
    with pytest.raises(ValueError, match="SNMPv1 has no inform operations — use trap"):
        validate_inform_version(_trap_args(snmp_version="1"))


def test_parse_listener_cli_security_defaults_to_v2c() -> None:
    parsed = parse_listener_cli_security(_listener_security_args())

    assert isinstance(parsed, V2cListenerCliSecurity)
    assert parsed.communities is None


def test_parse_listener_cli_security_builds_v3_listener() -> None:
    parsed = parse_listener_cli_security(
        _listener_security_args(
            snmp_version="3",
            username="alice",
            local_engine_id="80:00:01:02:03",
            local_engine_boots=7,
            local_engine_time=99,
        )
    )

    assert isinstance(parsed, V3CliSecurity)
    assert parsed.user.username == "alice"
    assert parsed.local_engine is not None
    assert parsed.local_engine.engine_id == bytes.fromhex("8000010203")


def test_parse_listener_cli_security_requires_local_engine() -> None:
    with pytest.raises(ValueError, match="SNMPv3 listener requires --local-engine-id"):
        parse_listener_cli_security(_listener_security_args(snmp_version="3", username="alice"))


def test_parse_listener_cli_security_rejects_community_on_v3() -> None:
    with pytest.raises(ValueError, match="--community is invalid with --snmp-version 3"):
        parse_listener_cli_security(
            _listener_security_args(
                snmp_version="3",
                username="alice",
                communities=["public"],
                local_engine_id="8000010203",
                local_engine_boots=1,
                local_engine_time=2,
            )
        )


def test_parse_decode_notification_user_defaults_to_v2c() -> None:
    assert parse_decode_notification_user(_decode_security_args()) is None


def test_parse_decode_notification_user_builds_v3_user() -> None:
    parsed = parse_decode_notification_user(
        _decode_security_args(
            snmp_version="3",
            username="alice",
            auth_protocol="md5",
            auth_key="secret",
        )
    )

    assert parsed is not None
    assert parsed.username == "alice"
    assert parsed.auth_protocol is AuthProtocol.MD5
    assert parsed.auth_key == b"secret"


def test_parse_decode_notification_user_rejects_v2c_with_v3_args() -> None:
    with pytest.raises(ValueError, match="--username is invalid with --snmp-version 2c"):
        parse_decode_notification_user(_decode_security_args(username="alice"))


def test_parse_notification_varbinds_empty_returns_empty_tuple() -> None:
    assert parse_notification_varbinds(None, bundle=None) == ()
    assert parse_notification_varbinds([], bundle=None) == ()


def test_parse_notification_varbind_rejects_invalid_shape() -> None:
    with pytest.raises(ValueError, match="OID=TYPE:VALUE"):
        parse_notification_varbind("IF-MIB::ifDescr.1", bundle=None)
    with pytest.raises(ValueError, match="OID=TYPE:VALUE"):
        parse_notification_varbind("=int:1", bundle=None)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("null", NullValue()),
        ("integer:-7", IntegerValue(-7)),
        ("string:eth0", OctetStringValue(b"eth0")),
        ("hex:61:62-63 64", OctetStringValue(b"abcd")),
        ("ip-address:192.0.2.1", IpAddressValue("192.0.2.1")),
        ("counter32:7", Counter32Value(7)),
        ("gauge32:8", Gauge32Value(8)),
        ("timeticks:9", TimeTicksValue(9)),
        ("opaque:aa bb", OpaqueValue(bytes.fromhex("aabb"))),
        ("counter64:10", Counter64Value(10)),
        ("oid:1.3.6.1.2.1", ObjectIdentifierValue((1, 3, 6, 1, 2, 1))),
    ],
)
def test_parse_snmp_value_supports_expected_types(value: str, expected) -> None:
    assert parse_snmp_value(value, bundle=None) == expected


def test_parse_snmp_value_supports_symbolic_oid_with_bundle(tmp_path: Path) -> None:
    _write_json(tmp_path / "IF-MIB.json", _if_mib_payload())
    bundle = load_bundle_from_args(argparse.Namespace(bundle=tmp_path / "IF-MIB.json"))

    parsed = parse_snmp_value("oid:IF-MIB::ifDescr.7", bundle=bundle)

    assert parsed == ObjectIdentifierValue((1, 3, 6, 1, 2, 1, 2, 2, 1, 2, 7))


def test_parse_notification_varbinds_parses_multiple_values(tmp_path: Path) -> None:
    _write_json(tmp_path / "IF-MIB.json", _if_mib_payload())
    bundle = load_bundle_from_args(argparse.Namespace(bundle=tmp_path / "IF-MIB.json"))

    parsed = parse_notification_varbinds(
        [
            "IF-MIB::ifDescr.1=string:eth0",
            "1.3.6.1.2.1.2.2.1.2.2=oid:IF-MIB::ifDescr.7",
        ],
        bundle=bundle,
    )

    assert parsed == (
        ("IF-MIB::ifDescr.1", OctetStringValue(b"eth0")),
        (
            "1.3.6.1.2.1.2.2.1.2.2",
            ObjectIdentifierValue((1, 3, 6, 1, 2, 1, 2, 2, 1, 2, 7)),
        ),
    )


def test_parse_snmp_value_rejects_invalid_forms(tmp_path: Path) -> None:
    _write_json(tmp_path / "IF-MIB.json", _if_mib_payload())
    bundle = load_bundle_from_args(argparse.Namespace(bundle=tmp_path / "IF-MIB.json"))

    with pytest.raises(ValueError, match="Value type cannot be empty"):
        parse_snmp_value(":7", bundle=None)
    with pytest.raises(ValueError, match="null values must not include a payload"):
        parse_snmp_value("null:1", bundle=None)
    with pytest.raises(ValueError, match="TYPE:VALUE"):
        parse_snmp_value("integer", bundle=None)
    with pytest.raises(ValueError, match="Unsupported value type"):
        parse_snmp_value("unknown:1", bundle=None)
    with pytest.raises(ValueError, match="Symbolic OID requires --bundle"):
        resolve_oid_target("IF-MIB::ifDescr.1", bundle=None)
    with pytest.raises(ValueError, match="Invalid integer value"):
        parse_snmp_value("integer:nope", bundle=None)
    with pytest.raises(ValueError, match="counter32 value out of range"):
        parse_snmp_value("counter32:-1", bundle=None)
    with pytest.raises(ValueError, match="Invalid hex payload"):
        parse_snmp_value("opaque:zz", bundle=None)
    with pytest.raises(ValueError, match="Symbolic OID requires --bundle"):
        parse_snmp_value("oid:IF-MIB::ifDescr.1", bundle=None)

    assert resolve_oid_target("IF-MIB::ifDescr.3", bundle=bundle) == (
        1,
        3,
        6,
        1,
        2,
        1,
        2,
        2,
        1,
        2,
        3,
    )


def test_parse_hex_bytes_rejects_odd_and_invalid_payloads() -> None:
    with pytest.raises(ValueError, match="even number of digits"):
        parse_hex_bytes("abc")
    with pytest.raises(ValueError, match="Invalid hex payload"):
        parse_hex_bytes("zz")
