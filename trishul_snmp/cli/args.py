"""CLI argparse builders and network/version flag validation helpers."""

from __future__ import annotations

import argparse
import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    from trishul_snmp.mib.bundle import MibBundle

_INT32_MAX = 2_147_483_647
_UINT32_MAX = 4_294_967_295


def _parse_path(value: str) -> Path:
    from pathlib import Path

    return Path(value)


def add_bundle_option(parser: argparse.ArgumentParser, *, required: bool = False) -> None:
    """Add the standard bundle option to *parser*."""
    parser.add_argument(
        "--bundle",
        type=_parse_path,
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
        default="0.0.0.0",  # noqa: S104 - intentional wildcard default for trap listener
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


def load_bundle_from_args(args: argparse.Namespace) -> MibBundle | None:
    """Load the optional bundle attached to *args*."""
    bundle_path = getattr(args, "bundle", None)
    if bundle_path is None:
        return None
    from trishul_snmp.mib.loader import load_bundle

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
    if timeout is not None and (not math.isfinite(timeout) or timeout <= 0):
        raise ValueError("--timeout must be a finite positive number")
    retries = getattr(args, "retries", None)
    if retries is not None and retries < 0:
        raise ValueError("--retries cannot be negative")


def _validate_v1_trap_flags(args: argparse.Namespace) -> None:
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
        import ipaddress

        try:
            ipaddress.IPv4Address(agent_addr)
        except ipaddress.AddressValueError as exc:
            raise ValueError(f"Invalid --agent-addr IPv4 address: {agent_addr}") from exc


def validate_trap_version_flags(args: argparse.Namespace) -> None:
    """Validate SNMP version-specific flag mixing and numeric bounds for the trap command."""
    if getattr(args, "snmp_version", "2c") == "1":
        _validate_v1_trap_flags(args)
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
