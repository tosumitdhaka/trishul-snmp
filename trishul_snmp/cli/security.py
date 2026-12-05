"""CLI security dataclasses, flag validation, and secret resolution."""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from trishul_snmp.security.usm import AuthProtocol, PrivProtocol, UsmLocalEngine, UsmUser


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

    _reject_v3_flags(args, version=version, include_local_engine=True)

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

    _reject_v3_flags(args, version=version, include_local_engine=False)
    return None


def _reject_v3_flags(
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


_reject_v3_flags_for_community = _reject_v3_flags


def _parse_community_cli_security(args: argparse.Namespace, *, version: str) -> V2cCliSecurity:
    _reject_v3_flags(args, version=version, include_local_engine=True)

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


def _validate_v3_secret_combinations(
    auth_protocol: AuthProtocol,
    priv_protocol: PrivProtocol,
    auth_supplied: list[str],
    priv_supplied: list[str],
) -> None:
    from trishul_snmp.security.usm import AuthProtocol, PrivProtocol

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
        return

    if auth_protocol is AuthProtocol.NONE:
        raise ValueError("--priv-protocol requires --auth-protocol to be enabled")
    if not priv_supplied:
        raise ValueError(
            "SNMPv3 privacy requires exactly one of --priv-key, --priv-key-env, or --priv-key-file"
        )


def _parse_v3_user(args: argparse.Namespace) -> UsmUser:
    from trishul_snmp.security.usm import AuthProtocol, PrivProtocol, UsmUser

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
    _validate_v3_secret_combinations(auth_protocol, priv_protocol, auth_supplied, priv_supplied)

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
        if str(file_path) == "-":
            raw_text = sys.stdin.read()
        else:
            from pathlib import Path

            raw_text = Path(str(file_path)).read_bytes().decode("utf-8")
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

    from trishul_snmp.cli.values import _INT32_MAX, parse_hex_bytes
    from trishul_snmp.security.usm import UsmLocalEngine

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
