"""Shared CLI argument helpers."""

from __future__ import annotations

import argparse
import ipaddress
import math
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from trishul_snmp.mib.bundle import MibBundle
from trishul_snmp.mib.loader import load_bundle
from trishul_snmp.mib.registry import parse_oid
from trishul_snmp.security.usm import AuthProtocol, PrivProtocol, UsmLocalEngine, UsmUser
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
    SnmpValueType,
    TimeTicksValue,
)

_INT32_MIN = -(2**31)
_INT32_MAX = 2**31 - 1
_UINT32_MAX = 2**32 - 1
_UINT64_MAX = 2**64 - 1


@dataclass(frozen=True, slots=True)
class V2cCliSecurity:
    community: str
    version: str = "2c"


@dataclass(frozen=True, slots=True)
class V2cListenerCliSecurity:
    communities: tuple[str, ...] | None


@dataclass(frozen=True, slots=True)
class V3CliSecurity:
    user: UsmUser
    context_name: bytes
    local_engine: UsmLocalEngine | None = None


CliSecurity = V2cCliSecurity | V3CliSecurity
ListenerCliSecurity = V2cListenerCliSecurity | V3CliSecurity


def add_bundle_option(parser: argparse.ArgumentParser, *, required: bool = False) -> None:
    """Add the standard bundle option to *parser*."""
    parser.add_argument(
        "--bundle",
        type=Path,
        required=required,
        help="Compiled module JSON file or bundle directory for symbolic translation",
    )


def add_live_options(parser: argparse.ArgumentParser) -> None:
    """Add common options for live manager commands."""
    parser.add_argument("--host", required=True, help="Target agent hostname or IP address")
    parser.add_argument("--port", type=int, default=161, help="Target UDP port (default: 161)")
    _add_security_options(parser)
    parser.add_argument(
        "--timeout",
        type=float,
        default=2.0,
        help="Request timeout in seconds (default: 2.0)",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=1,
        help="Retry count per request (default: 1)",
    )
    add_bundle_option(parser, required=False)
    parser.add_argument(
        "--numeric",
        action="store_true",
        help="Render numeric OIDs in text output even when a bundle is loaded",
    )
    parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Emit machine-readable JSON output",
    )


def add_notifier_options(parser: argparse.ArgumentParser) -> None:
    """Add common options for outbound notification commands."""
    parser.add_argument("--host", required=True, help="Target notification receiver hostname or IP")
    parser.add_argument("--port", type=int, default=162, help="Target UDP port (default: 162)")
    _add_security_options(parser)
    parser.add_argument(
        "--timeout",
        type=float,
        default=2.0,
        help="Request timeout in seconds (default: 2.0)",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=1,
        help="Retry count per request (default: 1)",
    )
    add_bundle_option(parser, required=False)


def add_local_engine_options(parser: argparse.ArgumentParser, *, hidden: bool = False) -> None:
    """Add SNMPv3 local authoritative engine inputs for trap send flows."""
    parser.add_argument(
        "--local-engine-id",
        help=argparse.SUPPRESS if hidden else "SNMPv3 sender local engine-id as hex bytes",
    )
    parser.add_argument(
        "--local-engine-boots",
        type=int,
        default=None,
        help=argparse.SUPPRESS if hidden else "SNMPv3 sender local engineBoots",
    )
    parser.add_argument(
        "--local-engine-time",
        type=int,
        default=None,
        help=argparse.SUPPRESS if hidden else "SNMPv3 sender local engineTime",
    )


def add_listener_options(parser: argparse.ArgumentParser) -> None:
    """Add common options for inbound notification listener commands."""
    parser.add_argument(
        "--host",
        default="0.0.0.0",
        help="Listener bind hostname or IP address (default: 0.0.0.0)",
    )
    parser.add_argument("--port", type=int, default=162, help="Listener UDP port (default: 162)")
    _add_snmp_version_option(
        parser,
        help_text=(
            "SNMP version for inbound notifications (default: 2c); "
            "v1 and 2c share the community-based listener"
        ),
    )
    parser.add_argument(
        "--community",
        dest="communities",
        action="append",
        default=None,
        help="Allowed SNMPv1/v2c community string; repeat to allow multiple values",
    )
    parser.add_argument(
        "--community-env",
        dest="community_envs",
        action="append",
        default=None,
        help="Environment variable holding an allowed SNMPv1/v2c community string",
    )
    _add_v3_usm_options(parser, include_context_name=False)
    add_local_engine_options(parser)
    add_bundle_option(parser, required=False)
    parser.add_argument(
        "--numeric",
        action="store_true",
        help="Render numeric OIDs in text output even when a bundle is loaded",
    )
    parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Emit one JSON object per received notification",
    )


def add_decode_security_options(parser: argparse.ArgumentParser) -> None:
    """Add optional SNMPv3 credentials for offline notification decode."""
    _add_snmp_version_option(
        parser,
        help_text="SNMP version of the encoded notification (default: 2c)",
    )
    _add_v3_usm_options(parser, include_context_name=False)


def load_bundle_from_args(args: argparse.Namespace) -> MibBundle | None:
    """Load the optional bundle attached to *args*."""
    bundle_path = getattr(args, "bundle", None)
    if bundle_path is None:
        return None
    return load_bundle(bundle_path)


def validate_network_options(
    args: argparse.Namespace, *, allow_ephemeral_port: bool = False
) -> None:
    """Validate numeric bounds on common network CLI flags."""
    port = getattr(args, "port", None)
    if port is not None:
        min_port = 0 if allow_ephemeral_port else 1
        if port < min_port or port > 65535:
            raise ValueError(f"--port must be between {min_port} and 65535")
    timeout = getattr(args, "timeout", None)
    if timeout is not None:
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("--timeout must be a finite positive number")
    retries = getattr(args, "retries", None)
    if retries is not None and retries < 0:
        raise ValueError("--retries cannot be negative")


def parse_cli_security(
    args: argparse.Namespace,
    *,
    require_local_engine: bool = False,
    allow_local_engine: bool = False,
) -> CliSecurity:
    """Build validated v1/v2c/v3 security configuration from CLI arguments."""
    version = getattr(args, "snmp_version", "2c")
    if version == "3":
        return _parse_v3_cli_security(
            args,
            require_local_engine=require_local_engine,
            allow_local_engine=allow_local_engine,
        )
    return _parse_community_cli_security(args, version=version)


def parse_listener_cli_security(args: argparse.Namespace) -> ListenerCliSecurity:
    """Build validated v1/v2c/v3 listener security configuration from CLI arguments."""
    version = getattr(args, "snmp_version", "2c")
    communities = getattr(args, "communities", None)
    community_envs = getattr(args, "community_envs", None)
    if version == "3":
        if communities is not None:
            raise ValueError("--community is invalid with --snmp-version 3")
        if community_envs is not None:
            raise ValueError("--community-env is invalid with --snmp-version 3")
        return V3CliSecurity(
            user=_parse_v3_user(args),
            context_name=b"",
            local_engine=_parse_local_engine(
                args,
                required=True,
                allowed=True,
                usage="listener",
            ),
        )

    _reject_v3_flags_for_community(args, version=version, include_local_engine=True)

    resolved: list[str] = []
    if communities is not None:
        resolved.extend(communities)
    if community_envs is not None:
        for env_var in community_envs:
            env_value = os.environ.get(str(env_var))
            if env_value is None:
                raise ValueError(f"Environment variable {env_var} is not set for SNMP community")
            resolved.append(env_value)
    if communities is not None or community_envs is not None:
        return V2cListenerCliSecurity(communities=tuple(resolved))
    return V2cListenerCliSecurity(communities=None)


def parse_decode_notification_user(args: argparse.Namespace) -> UsmUser | None:
    """Build optional SNMPv3 credentials for offline decode commands."""
    version = getattr(args, "snmp_version", "2c")
    if version == "3":
        return _parse_v3_user(args)

    _reject_v3_flags_for_community(args, version=version, include_local_engine=False)
    return None


def parse_notification_varbinds(
    values: list[str] | None,
    *,
    bundle: MibBundle | None,
) -> tuple[tuple[str, SnmpValueType], ...]:
    """Parse repeated CLI notification varbind specifications."""
    if not values:
        return ()
    return tuple(parse_notification_varbind(value, bundle=bundle) for value in values)


def parse_notification_varbind(
    value: str,
    *,
    bundle: MibBundle | None,
) -> tuple[str, SnmpValueType]:
    """Parse a single ``OID=TYPE:VALUE`` CLI varbind specification."""
    oid_text, sep, value_spec = value.partition("=")
    oid_target = oid_text.strip()
    if not sep or not oid_target:
        raise ValueError(f"Varbind must use OID=TYPE:VALUE form: {value}")
    return oid_target, parse_snmp_value(value_spec.lstrip(), bundle=bundle)


def parse_snmp_value(value: str, *, bundle: MibBundle | None) -> SnmpValueType:
    """Parse a typed CLI value specification."""
    type_name, sep, raw_value = value.partition(":")
    normalized_type = type_name.strip().lower()
    if not normalized_type:
        raise ValueError(f"Value type cannot be empty: {value}")

    if normalized_type == "null":
        if sep and raw_value.strip():
            raise ValueError("null values must not include a payload")
        return NullValue()

    if not sep:
        raise ValueError(f"Value must use TYPE:VALUE form: {value}")

    if normalized_type in {"int", "integer"}:
        return IntegerValue(
            _parse_bounded_int(raw_value, field="integer", low=_INT32_MIN, high=_INT32_MAX)
        )
    if normalized_type in {"str", "string"}:
        return OctetStringValue(raw_value.encode("utf-8"))
    if normalized_type == "hex":
        return OctetStringValue(parse_hex_bytes(raw_value))
    if normalized_type == "oid":
        return ObjectIdentifierValue(resolve_oid_target(raw_value.strip(), bundle=bundle))
    if normalized_type in {"ip", "ip-address"}:
        ip_text = raw_value.strip()
        try:
            addr = ipaddress.IPv4Address(ip_text)
        except ipaddress.AddressValueError as exc:
            raise ValueError(f"Invalid IPv4 address: {ip_text}") from exc
        return IpAddressValue(str(addr))
    if normalized_type == "counter32":
        return Counter32Value(
            _parse_bounded_int(raw_value, field="counter32", low=0, high=_UINT32_MAX)
        )
    if normalized_type == "gauge32":
        return Gauge32Value(_parse_bounded_int(raw_value, field="gauge32", low=0, high=_UINT32_MAX))
    if normalized_type == "timeticks":
        return TimeTicksValue(
            _parse_bounded_int(raw_value, field="timeticks", low=0, high=_UINT32_MAX)
        )
    if normalized_type == "opaque":
        return OpaqueValue(parse_hex_bytes(raw_value))
    if normalized_type == "counter64":
        return Counter64Value(
            _parse_bounded_int(raw_value, field="counter64", low=0, high=_UINT64_MAX)
        )

    raise ValueError(f"Unsupported value type: {type_name.strip()}")


def resolve_oid_target(target: str, *, bundle: MibBundle | None) -> tuple[int, ...]:
    """Resolve a numeric or symbolic OID target for CLI inputs."""
    if "::" in target:
        if bundle is None:
            raise ValueError(f"Symbolic OID requires --bundle: {target}")
        return bundle.resolve(target)
    return parse_oid(target)


def parse_hex_bytes(value: str) -> bytes:
    """Parse raw hex bytes while tolerating common separators."""
    normalized = (
        value.strip()
        .removeprefix("0x")
        .replace(" ", "")
        .replace("\n", "")
        .replace("\t", "")
        .replace(":", "")
        .replace("-", "")
    )
    if len(normalized) % 2 != 0:
        raise ValueError(f"Hex payload must contain an even number of digits: {value}")
    try:
        return bytes.fromhex(normalized)
    except ValueError as exc:
        raise ValueError(f"Invalid hex payload: {value}") from exc


def _add_security_options(parser: argparse.ArgumentParser) -> None:
    _add_snmp_version_option(
        parser,
        help_text="SNMP version for live operations (default: 2c)",
    )
    parser.add_argument(
        "--community",
        default=None,
        help="SNMPv1/v2c community string (default when omitted: public)",
    )
    parser.add_argument(
        "--community-env",
        default=None,
        help="Environment variable holding the SNMPv1/v2c community string",
    )
    _add_v3_usm_options(parser, include_context_name=True)


def _add_snmp_version_option(parser: argparse.ArgumentParser, *, help_text: str) -> None:
    parser.add_argument(
        "--snmp-version",
        choices=("1", "2c", "3"),
        default="2c",
        help=help_text,
    )


def _add_v3_usm_options(parser: argparse.ArgumentParser, *, include_context_name: bool) -> None:
    parser.add_argument("--username", help="SNMPv3 username")
    parser.add_argument(
        "--auth-protocol",
        choices=("none", "md5", "sha1", "sha224", "sha256", "sha384", "sha512"),
        default="none",
        help="SNMPv3 auth protocol (default: none)",
    )
    parser.add_argument("--auth-key", help="SNMPv3 auth passphrase")
    parser.add_argument("--auth-key-env", help="Environment variable holding the SNMPv3 auth key")
    parser.add_argument(
        "--auth-key-file",
        help="Path to file holding the SNMPv3 auth key (use '-' for stdin)",
    )
    parser.add_argument(
        "--priv-protocol",
        choices=("none", "des", "aes128", "aes192", "aes256", "3des-ede"),
        default="none",
        help="SNMPv3 privacy protocol (default: none)",
    )
    parser.add_argument("--priv-key", help="SNMPv3 privacy passphrase")
    parser.add_argument("--priv-key-env", help="Environment variable holding the SNMPv3 priv key")
    parser.add_argument(
        "--priv-key-file",
        help="Path to file holding the SNMPv3 priv key (use '-' for stdin)",
    )
    if include_context_name:
        parser.add_argument(
            "--context-name",
            default=None,
            help="SNMPv3 contextName as UTF-8 text (default: empty)",
        )


def add_v1_trap_options(parser: argparse.ArgumentParser) -> None:
    """Add SNMPv1 Trap-PDU specific options for the trap command."""
    parser.add_argument(
        "--enterprise",
        default=None,
        help="SNMPv1 enterprise OID for the Trap-PDU (required with --snmp-version 1)",
    )
    parser.add_argument(
        "--agent-addr",
        default=None,
        help="SNMPv1 agent-address field of the Trap-PDU (default: 0.0.0.0)",
    )
    parser.add_argument(
        "--generic-trap",
        type=int,
        default=None,
        help="SNMPv1 generic-trap code, 0-6 (default: 6, enterpriseSpecific)",
    )
    parser.add_argument(
        "--specific-trap",
        type=int,
        default=None,
        help="SNMPv1 specific-trap code (default: 0)",
    )
    parser.add_argument(
        "--timestamp",
        type=int,
        default=None,
        help="SNMPv1 timestamp in centiseconds (default: 0)",
    )


def validate_trap_version_flags(args: argparse.Namespace) -> None:
    """Validate SNMP version-specific flag mixing and numeric bounds for the trap command."""
    if getattr(args, "snmp_version", "2c") == "1":
        if getattr(args, "notification", None) is not None:
            raise ValueError(
                "a positional notification OID is invalid with --snmp-version 1; use --enterprise"
            )
        if getattr(args, "uptime", None) is not None:
            raise ValueError("--uptime is invalid with --snmp-version 1; use --timestamp")
        enterprise = getattr(args, "enterprise", None)
        if enterprise is None or not str(enterprise).strip():
            raise ValueError("--enterprise is required with --snmp-version 1")
        generic_trap = getattr(args, "generic_trap", None)
        if generic_trap is not None and not (0 <= generic_trap <= 6):
            raise ValueError("--generic-trap must be between 0 and 6")
        specific_trap = getattr(args, "specific_trap", None)
        if specific_trap is not None and not (0 <= specific_trap <= _INT32_MAX):
            raise ValueError(f"--specific-trap must be between 0 and {_INT32_MAX}")
        timestamp = getattr(args, "timestamp", None)
        if timestamp is not None and not (0 <= timestamp <= _UINT32_MAX):
            raise ValueError(f"--timestamp must be between 0 and {_UINT32_MAX}")
        agent_addr = getattr(args, "agent_addr", None)
        if agent_addr is not None:
            try:
                ipaddress.IPv4Address(agent_addr)
            except ipaddress.AddressValueError as exc:
                raise ValueError(f"Invalid --agent-addr IPv4 address: {agent_addr}") from exc
        return

    for flag, name in (
        ("enterprise", "--enterprise"),
        ("agent_addr", "--agent-addr"),
        ("generic_trap", "--generic-trap"),
        ("specific_trap", "--specific-trap"),
        ("timestamp", "--timestamp"),
    ):
        if getattr(args, flag, None) is not None:
            raise ValueError(f"{name} requires --snmp-version 1")

    uptime = getattr(args, "uptime", None)
    if uptime is not None and not (0 <= uptime <= _UINT32_MAX):
        raise ValueError(f"--uptime must be between 0 and {_UINT32_MAX}")


def validate_inform_version(args: argparse.Namespace) -> None:
    """Fail fast when an inform is requested over SNMPv1 or with out-of-range uptime."""
    if getattr(args, "snmp_version", "2c") == "1":
        raise ValueError("SNMPv1 has no inform operations — use trap")
    uptime = getattr(args, "uptime", None)
    if uptime is not None and not (0 <= uptime <= _UINT32_MAX):
        raise ValueError(f"--uptime must be between 0 and {_UINT32_MAX}")


def _reject_v3_flags_for_community(
    args: argparse.Namespace,
    *,
    version: str,
    include_local_engine: bool,
) -> None:
    if getattr(args, "username", None) is not None:
        raise ValueError(f"--username is invalid with --snmp-version {version}")
    if getattr(args, "auth_protocol", "none") != "none":
        raise ValueError(f"--auth-protocol is invalid with --snmp-version {version}")
    if (
        getattr(args, "auth_key", None) is not None
        or getattr(args, "auth_key_env", None) is not None
        or getattr(args, "auth_key_file", None) is not None
    ):
        raise ValueError(
            "--auth-key, --auth-key-env, and --auth-key-file "
            f"are invalid with --snmp-version {version}"
        )
    if getattr(args, "priv_protocol", "none") != "none":
        raise ValueError(f"--priv-protocol is invalid with --snmp-version {version}")
    if (
        getattr(args, "priv_key", None) is not None
        or getattr(args, "priv_key_env", None) is not None
        or getattr(args, "priv_key_file", None) is not None
    ):
        raise ValueError(
            "--priv-key, --priv-key-env, and --priv-key-file "
            f"are invalid with --snmp-version {version}"
        )
    if getattr(args, "context_name", None) is not None and getattr(args, "context_name", "") != "":
        raise ValueError(f"--context-name is invalid with --snmp-version {version}")
    if include_local_engine and _local_engine_supplied(args):
        raise ValueError(f"--local-engine-* options are invalid with --snmp-version {version}")


def _parse_community_cli_security(args: argparse.Namespace, *, version: str) -> V2cCliSecurity:
    _reject_v3_flags_for_community(args, version=version, include_local_engine=True)

    inline_community = getattr(args, "community", None)
    community_env = getattr(args, "community_env", None)
    if inline_community is not None and community_env is not None:
        raise ValueError("Use only one of --community or --community-env")
    if community_env is not None:
        env_value = os.environ.get(str(community_env))
        if env_value is None:
            raise ValueError(f"Environment variable {community_env} is not set for SNMP community")
        return V2cCliSecurity(community=env_value, version=version)
    if inline_community is not None:
        return V2cCliSecurity(community=str(inline_community), version=version)
    return V2cCliSecurity(community="public", version=version)


def _parse_v3_cli_security(
    args: argparse.Namespace,
    *,
    require_local_engine: bool,
    allow_local_engine: bool,
) -> V3CliSecurity:
    if getattr(args, "community", None) is not None:
        raise ValueError("--community is invalid with --snmp-version 3")
    if getattr(args, "community_env", None) is not None:
        raise ValueError("--community-env is invalid with --snmp-version 3")

    local_engine = _parse_local_engine(
        args,
        required=require_local_engine,
        allowed=allow_local_engine,
        usage="trap",
    )
    context_name = getattr(args, "context_name", None)
    return V3CliSecurity(
        user=_parse_v3_user(args),
        context_name=(context_name or "").encode("utf-8"),
        local_engine=local_engine,
    )


def _parse_v3_user(args: argparse.Namespace) -> UsmUser:
    username = getattr(args, "username", None)
    if not username:
        raise ValueError("--username is required with --snmp-version 3")

    auth_protocol = AuthProtocol(getattr(args, "auth_protocol", "none"))
    priv_protocol = PrivProtocol(getattr(args, "priv_protocol", "none"))
    if priv_protocol is PrivProtocol.DES:
        raise ValueError(
            "DES-CBC privacy is unavailable: the installed cryptography package no longer "
            "exposes a single-DES primitive; use aes128, aes192, aes256, or 3des-ede"
        )
    auth_supplied = _supplied_secret_flags(
        args,
        inline_name="auth_key",
        env_name="auth_key_env",
        file_name="auth_key_file",
    )
    priv_supplied = _supplied_secret_flags(
        args,
        inline_name="priv_key",
        env_name="priv_key_env",
        file_name="priv_key_file",
    )

    if auth_protocol is AuthProtocol.NONE:
        if auth_supplied:
            raise ValueError(
                "--auth-key, --auth-key-env, and --auth-key-file require --auth-protocol to be "
                "md5, sha1, sha224, sha256, sha384, or sha512"
            )
    elif not auth_supplied:
        raise ValueError(
            "SNMPv3 auth requires exactly one of --auth-key, --auth-key-env, or --auth-key-file"
        )

    if priv_protocol is PrivProtocol.NONE:
        if priv_supplied:
            raise ValueError(
                "--priv-key, --priv-key-env, and --priv-key-file require --priv-protocol to be "
                "aes128, aes192, aes256, or 3des-ede"
            )
    else:
        if auth_protocol is AuthProtocol.NONE:
            raise ValueError("--priv-protocol requires --auth-protocol to be enabled")
        if not priv_supplied:
            raise ValueError(
                "SNMPv3 privacy requires exactly one of --priv-key, "
                "--priv-key-env, or --priv-key-file"
            )

    auth_key_file = getattr(args, "auth_key_file", None)
    priv_key_file = getattr(args, "priv_key_file", None)
    if (
        auth_key_file is not None
        and priv_key_file is not None
        and str(auth_key_file) == "-"
        and str(priv_key_file) == "-"
    ):
        raise ValueError("--auth-key-file and --priv-key-file cannot both read from stdin ('-')")

    auth_key = _resolve_secret(
        args,
        inline_name="auth_key",
        env_name="auth_key_env",
        file_name="auth_key_file",
        label="auth",
    )
    priv_key = _resolve_secret(
        args,
        inline_name="priv_key",
        env_name="priv_key_env",
        file_name="priv_key_file",
        label="priv",
    )

    return UsmUser(
        username=username,
        auth_protocol=auth_protocol,
        auth_key=auth_key or b"",
        priv_protocol=priv_protocol,
        priv_key=priv_key or b"",
    )


def _supplied_secret_flags(
    args: argparse.Namespace,
    *,
    inline_name: str,
    env_name: str,
    file_name: str,
) -> list[str]:
    return [
        flag
        for flag, val in (
            (f"--{inline_name.replace('_', '-')}", getattr(args, inline_name, None)),
            (f"--{env_name.replace('_', '-')}", getattr(args, env_name, None)),
            (f"--{file_name.replace('_', '-')}", getattr(args, file_name, None)),
        )
        if val is not None
    ]


def _strip_single_line_ending(text: str) -> str:
    if text.endswith("\r\n"):
        return text.removesuffix("\r\n")
    return text.removesuffix("\n")


def _resolve_secret(
    args: argparse.Namespace,
    *,
    inline_name: str,
    env_name: str,
    file_name: str,
    label: str,
) -> bytes | None:
    supplied = _supplied_secret_flags(
        args,
        inline_name=inline_name,
        env_name=env_name,
        file_name=file_name,
    )
    if len(supplied) > 1:
        raise ValueError(f"Use only one of {', '.join(supplied)}")
    inline_value = getattr(args, inline_name, None)
    if inline_value is not None:
        return str(inline_value).encode("utf-8")
    env_var = getattr(args, env_name, None)
    if env_var is not None:
        env_value = os.environ.get(str(env_var))
        if env_value is None:
            raise ValueError(
                f"Environment variable {env_var} is not set for SNMPv3 {label} credentials"
            )
        return env_value.encode("utf-8")
    file_path = getattr(args, file_name, None)
    if file_path is not None:
        raw_text = (
            sys.stdin.read()
            if str(file_path) == "-"
            else Path(str(file_path)).read_bytes().decode("utf-8")
        )
        return _strip_single_line_ending(raw_text).encode("utf-8")
    return None


def _local_engine_supplied(args: argparse.Namespace) -> bool:
    return any(
        getattr(args, name, None) is not None
        for name in ("local_engine_id", "local_engine_boots", "local_engine_time")
    )


def _parse_local_engine(
    args: argparse.Namespace,
    *,
    required: bool,
    allowed: bool,
    usage: str,
) -> UsmLocalEngine | None:
    supplied = _local_engine_supplied(args)
    if supplied and not allowed:
        raise ValueError(f"--local-engine-* options are only valid for SNMPv3 {usage}")
    if not supplied:
        if required:
            raise ValueError(
                f"SNMPv3 {usage} requires --local-engine-id, "
                "--local-engine-boots, and --local-engine-time"
            )
        return None

    if getattr(args, "local_engine_id", None) is None:
        raise ValueError(f"SNMPv3 {usage} requires --local-engine-id")
    if getattr(args, "local_engine_boots", None) is None:
        raise ValueError(f"SNMPv3 {usage} requires --local-engine-boots")
    if getattr(args, "local_engine_time", None) is None:
        raise ValueError(f"SNMPv3 {usage} requires --local-engine-time")

    engine_boots = int(args.local_engine_boots)
    engine_time = int(args.local_engine_time)
    if engine_boots < 0 or engine_boots > _INT32_MAX:
        raise ValueError(f"--local-engine-boots must be between 0 and {_INT32_MAX}")
    if engine_time < 0 or engine_time > _INT32_MAX:
        raise ValueError(f"--local-engine-time must be between 0 and {_INT32_MAX}")

    engine_id = parse_hex_bytes(str(args.local_engine_id))
    if not engine_id:
        raise ValueError("--local-engine-id cannot be empty")
    return UsmLocalEngine(
        engine_id=engine_id,
        engine_boots=engine_boots,
        engine_time=engine_time,
    )


def _parse_int(value: str, *, field: str) -> int:
    try:
        return int(value.strip(), 10)
    except ValueError as exc:
        raise ValueError(f"Invalid {field} value: {value}") from exc


def _parse_bounded_int(value: str, *, field: str, low: int, high: int) -> int:
    parsed = _parse_int(value, field=field)
    if parsed < low or parsed > high:
        raise ValueError(f"{field} value out of range [{low}, {high}]: {value}")
    return parsed
