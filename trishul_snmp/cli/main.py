"""Thin CLI over the trishul-snmp Python API."""

from __future__ import annotations

import argparse
import os
import sys
from typing import TYPE_CHECKING, Any, cast

from trishul_snmp import __version__
from trishul_snmp.cli.args import (
    _parse_path,
    add_bundle_option,
    add_decode_security_options,
    add_listener_options,
    add_live_options,
    add_local_engine_options,
    add_notifier_options,
    add_v1_trap_options,
    load_bundle_from_args,
    validate_inform_version,
    validate_network_options,
    validate_trap_version_flags,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Coroutine, Sequence
    from pathlib import Path
    from typing import TypeAlias

    from trishul_snmp.manager.client import SnmpManager, V1Manager, V2cManager, V3Manager
    from trishul_snmp.mib.bundle import MibBundle
    from trishul_snmp.notify.client import SnmpNotifier, V1Notifier, V2cNotifier, V3Notifier
    from trishul_snmp.notify.listener import V2cNotificationListener, V3NotificationListener
    from trishul_snmp.types import Response

    HandlerResult: TypeAlias = int | Coroutine[object, object, int]
    Handler: TypeAlias = Callable[[argparse.Namespace], HandlerResult]
    ResponseOperation: TypeAlias = Callable[[SnmpManager, argparse.Namespace], Awaitable[Response]]

_LAZY_CLI_SYMBOLS: dict[str, tuple[str, str]] = {
    "V1Manager": ("trishul_snmp.manager.client", "V1Manager"),
    "V2cManager": ("trishul_snmp.manager.client", "V2cManager"),
    "V3Manager": ("trishul_snmp.manager.client", "V3Manager"),
    "V1Notifier": ("trishul_snmp.notify.client", "V1Notifier"),
    "V2cNotifier": ("trishul_snmp.notify.client", "V2cNotifier"),
    "V3Notifier": ("trishul_snmp.notify.client", "V3Notifier"),
    "V2cNotificationListener": ("trishul_snmp.notify.listener", "V2cNotificationListener"),
    "V3NotificationListener": ("trishul_snmp.notify.listener", "V3NotificationListener"),
    "decode_notification": ("trishul_snmp.notify.events", "decode_notification"),
}


def __getattr__(name: str) -> Any:
    target = _LAZY_CLI_SYMBOLS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from importlib import import_module

    module_name, attr_name = target
    value = getattr(import_module(module_name), attr_name)
    globals()[name] = value
    return value


def _resolve_cli_symbol(name: str) -> Any:
    """Resolve a lazily imported CLI symbol, respecting test monkeypatches."""
    if name in globals():
        return globals()[name]
    return __getattr__(name)


def _invoked_prog() -> str:
    """Report the console-script name the CLI was invoked as, when known."""
    invoked = os.path.basename(sys.argv[0]) if sys.argv else ""
    return invoked if invoked in {"tsnmp", "trishul-snmp"} else "tsnmp"


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser."""
    parser = argparse.ArgumentParser(
        prog=_invoked_prog(),
        description="Modern SNMP manager runtime CLI with optional compiled-JSON MIB enrichment",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    translate = subparsers.add_parser(
        "translate",
        help="Translate numeric OIDs and symbolic names using a compiled bundle",
    )
    add_bundle_option(translate, required=True)
    translate.add_argument("target", help="Numeric OID or MODULE::symbol target")
    translate.set_defaults(handler=_handle_translate)

    get = subparsers.add_parser("get", help="Perform an SNMP GET request")
    add_live_options(get)
    get.add_argument("targets", nargs="+", help="Numeric OIDs or MODULE::symbol targets")
    get.set_defaults(handler=_handle_get)

    get_next = subparsers.add_parser("getnext", help="Perform an SNMP GETNEXT request")
    add_live_options(get_next)
    get_next.add_argument("targets", nargs="+", help="Numeric OIDs or MODULE::symbol targets")
    get_next.set_defaults(handler=_handle_get_next)

    get_bulk = subparsers.add_parser("getbulk", help="Perform an SNMP GETBULK request")
    add_live_options(get_bulk)
    get_bulk.add_argument("targets", nargs="+", help="Numeric OIDs or MODULE::symbol targets")
    get_bulk.add_argument(
        "--non-repeaters",
        type=int,
        default=0,
        help="Number of non-repeaters (default: 0)",
    )
    get_bulk.add_argument(
        "--max-repetitions",
        type=int,
        default=10,
        help="Maximum repetitions per repeating target (default: 10)",
    )
    get_bulk.set_defaults(handler=_handle_get_bulk)

    walk = subparsers.add_parser("walk", help="Walk an SNMP subtree")
    add_live_options(walk)
    walk.add_argument("root", help="Numeric OID or MODULE::symbol subtree root")
    walk.add_argument(
        "--max-repetitions",
        type=int,
        default=10,
        help="Maximum repetitions for bulk walk steps (default: 10)",
    )
    walk.add_argument(
        "--no-bulk",
        action="store_false",
        dest="bulk",
        help="Use GETNEXT rather than GETBULK during the walk",
    )
    walk.set_defaults(handler=_handle_walk, bulk=True)

    bulk_walk = subparsers.add_parser("bulkwalk", help="Walk an SNMP subtree using GETBULK")
    add_live_options(bulk_walk)
    bulk_walk.add_argument("root", help="Numeric OID or MODULE::symbol subtree root")
    bulk_walk.add_argument(
        "--max-repetitions",
        type=int,
        default=10,
        help="Maximum repetitions per bulk request (default: 10)",
    )
    bulk_walk.set_defaults(handler=_handle_bulk_walk)

    trap = subparsers.add_parser("trap", help="Send an SNMP trap")
    _add_notification_send_arguments(trap)
    add_v1_trap_options(trap)
    add_local_engine_options(trap)
    trap.set_defaults(handler=_handle_trap)

    inform = subparsers.add_parser("inform", help="Send an SNMP inform")
    _add_notification_send_arguments(inform)
    add_local_engine_options(inform, hidden=True)
    inform.add_argument(
        "--numeric",
        action="store_true",
        help="Render numeric OIDs in text output even when a bundle is loaded",
    )
    inform.set_defaults(handler=_handle_inform)

    listen = subparsers.add_parser("listen", help="Listen for inbound SNMP notifications")
    add_listener_options(listen)
    listen.add_argument(
        "--count",
        type=int,
        default=0,
        help=(
            "Number of notifications to receive before exiting (default: 0, run until interrupted)"
        ),
    )
    listen.set_defaults(handler=_handle_listen)

    decode_cmd = subparsers.add_parser(
        "decode-notification",
        help="Decode a BER-encoded SNMP trap or inform message",
    )
    add_bundle_option(decode_cmd, required=False)
    add_decode_security_options(decode_cmd)
    decode_input_group = decode_cmd.add_mutually_exclusive_group(required=True)
    decode_input_group.add_argument("--hex", dest="hex_input", help="Hex-encoded SNMP message")
    decode_input_group.add_argument(
        "--file",
        dest="file_input",
        type=_parse_path,
        help="Path to raw BER-encoded SNMP message bytes",
    )
    decode_cmd.add_argument(
        "--numeric",
        action="store_true",
        help="Render numeric OIDs in text output even when a bundle is loaded",
    )
    decode_cmd.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Emit machine-readable JSON output",
    )
    decode_cmd.set_defaults(handler=_handle_decode_notification)

    version = subparsers.add_parser("version", help="Print the installed version")
    version.set_defaults(handler=_handle_version)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return the process exit code."""
    raw_argv = list(argv) if argv is not None else sys.argv[1:]
    if raw_argv == ["version"]:
        print(__version__)
        return 0

    parser = build_parser()
    args = parser.parse_args(raw_argv)
    handler = cast("Handler", args.handler)

    try:
        result = handler(args)
        if isinstance(result, int):
            return result
        import asyncio

        return asyncio.run(result)
    except KeyboardInterrupt:
        return 0 if args.command == "listen" and args.count == 0 else 130
    except (ImportError, OSError, ValueError) as exc:
        print(f"tsnmp: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        from trishul_snmp.errors import TsnmpError

        if isinstance(exc, TsnmpError):
            print(f"tsnmp: {exc}", file=sys.stderr)
            return 1
        raise


def run() -> None:
    """Console script entry point."""
    raise SystemExit(main())


def _handle_version(_: argparse.Namespace) -> int:
    print(__version__)
    return 0


def _handle_translate(args: argparse.Namespace) -> int:
    from trishul_snmp.cli.output import render_translation

    bundle = load_bundle_from_args(args)
    if bundle is None:
        raise ValueError("translate requires --bundle")
    print(render_translation(bundle.translate(args.target)))
    return 0


async def _handle_get(args: argparse.Namespace) -> int:
    return await _run_response_command(args, _perform_get)


async def _handle_get_next(args: argparse.Namespace) -> int:
    return await _run_response_command(args, _perform_get_next)


async def _handle_get_bulk(args: argparse.Namespace) -> int:
    if args.non_repeaters < 0:
        raise ValueError("--non-repeaters cannot be negative")
    if args.max_repetitions < 0:
        raise ValueError("--max-repetitions cannot be negative")
    return await _run_response_command(args, _perform_get_bulk)


async def _handle_walk(args: argparse.Namespace) -> int:
    from trishul_snmp.cli.output import render_walk

    validate_network_options(args)
    bundle = load_bundle_from_args(args)
    async with _manager_from_args(args, bundle=bundle) as manager:
        varbinds = await manager.walk(
            args.root,
            bulk=args.bulk,
            max_repetitions=args.max_repetitions,
        )
    print(render_walk(varbinds, json_output=args.json_output, numeric=args.numeric))
    return 0


async def _handle_bulk_walk(args: argparse.Namespace) -> int:
    from trishul_snmp.cli.output import render_walk

    validate_network_options(args)
    bundle = load_bundle_from_args(args)
    async with _manager_from_args(args, bundle=bundle) as manager:
        varbinds = await manager.bulkwalk(
            args.root,
            max_repetitions=args.max_repetitions,
        )
    print(render_walk(varbinds, json_output=args.json_output, numeric=args.numeric))
    return 0


async def _run_response_command(args: argparse.Namespace, operation: ResponseOperation) -> int:
    from trishul_snmp.cli.output import render_response
    from trishul_snmp.types import ErrorStatus

    validate_network_options(args)
    bundle = load_bundle_from_args(args)
    async with _manager_from_args(args, bundle=bundle) as manager:
        response = await operation(manager, args)
    print(render_response(response, json_output=args.json_output, numeric=args.numeric))
    return 0 if response.error_status is ErrorStatus.NO_ERROR else 1


async def _handle_trap(args: argparse.Namespace) -> int:
    from trishul_snmp.cli.output import render_request_id, render_v1_trap_timestamp
    from trishul_snmp.cli.values import parse_notification_varbinds

    validate_network_options(args)
    validate_trap_version_flags(args)
    bundle = load_bundle_from_args(args)
    varbinds = parse_notification_varbinds(args.varbinds, bundle=bundle)
    if args.snmp_version == "1":
        v1_notifier = cast("V1Notifier", _notifier_from_args(args, bundle=bundle))
        async with v1_notifier:
            timestamp = await v1_notifier.send_trap(
                args.enterprise,
                agent_addr=args.agent_addr or "0.0.0.0",  # noqa: S104 - RFC 1157 unspecified addr
                generic_trap=args.generic_trap if args.generic_trap is not None else 6,
                specific_trap=args.specific_trap if args.specific_trap is not None else 0,
                timestamp=args.timestamp if args.timestamp is not None else 0,
                varbinds=varbinds,
            )
        print(render_v1_trap_timestamp(timestamp, json_output=args.json_output))
        return 0

    if args.notification is None:
        raise ValueError("trap requires a notification OID target")
    uptime = args.uptime if args.uptime is not None else 0
    async with _notifier_from_args(args, bundle=bundle, require_local_engine=True) as notifier:
        request_id = await notifier.send_trap(
            args.notification,
            varbinds=varbinds,
            uptime=uptime,
        )
    print(render_request_id(request_id, json_output=args.json_output))
    return 0


async def _handle_inform(args: argparse.Namespace) -> int:
    from trishul_snmp.cli.output import render_response
    from trishul_snmp.cli.values import parse_notification_varbinds
    from trishul_snmp.types import ErrorStatus

    validate_network_options(args)
    validate_inform_version(args)
    if args.notification is None:
        raise ValueError("inform requires a notification OID target")
    bundle = load_bundle_from_args(args)
    varbinds = parse_notification_varbinds(args.varbinds, bundle=bundle)
    uptime = args.uptime if args.uptime is not None else 0
    async with _notifier_from_args(args, bundle=bundle) as notifier:
        response = await notifier.send_inform(
            args.notification,
            varbinds=varbinds,
            uptime=uptime,
        )
    print(render_response(response, json_output=args.json_output, numeric=args.numeric))
    return 0 if response.error_status is ErrorStatus.NO_ERROR else 1


def _listener_from_args(
    args: argparse.Namespace,
    *,
    bundle: MibBundle | None,
) -> V2cNotificationListener | V3NotificationListener:
    from trishul_snmp.cli.security import V2cListenerCliSecurity, parse_listener_cli_security

    security = parse_listener_cli_security(args)
    if isinstance(security, V2cListenerCliSecurity):
        v2c_listener_cls = cast(
            "type[V2cNotificationListener]",
            _resolve_cli_symbol("V2cNotificationListener"),
        )
        return v2c_listener_cls(
            host=args.host,
            port=args.port,
            communities=list(security.communities) if security.communities is not None else None,
            bundle=bundle,
        )
    if security.local_engine is None:
        raise RuntimeError("SNMPv3 listener security missing required local_engine")
    v3_listener_cls = cast(
        "type[V3NotificationListener]",
        _resolve_cli_symbol("V3NotificationListener"),
    )
    return v3_listener_cls(
        host=args.host,
        port=args.port,
        user=security.user,
        local_engine=security.local_engine,
        bundle=bundle,
    )


async def _handle_listen(args: argparse.Namespace) -> int:
    from trishul_snmp.cli.output import render_notification_event

    validate_network_options(args, allow_ephemeral_port=True)
    if args.count < 0:
        raise ValueError("--count cannot be negative")

    bundle = load_bundle_from_args(args)
    remaining = args.count
    received = 0

    async with _listener_from_args(args, bundle=bundle) as listener:
        while remaining == 0 or received < remaining:
            event = await listener.receive()
            if received > 0 and not args.json_output:
                print(flush=True)
            print(
                render_notification_event(
                    event,
                    json_output=args.json_output,
                    numeric=args.numeric,
                    compact=args.json_output,
                ),
                flush=True,
            )
            received += 1

    return 0


def _handle_decode_notification(args: argparse.Namespace) -> int:
    from trishul_snmp.cli.output import render_notification_event
    from trishul_snmp.cli.security import parse_decode_notification_user

    bundle = load_bundle_from_args(args)
    user = parse_decode_notification_user(args)
    decode_fn = cast("Callable[..., Any]", _resolve_cli_symbol("decode_notification"))
    event = decode_fn(
        _load_notification_bytes(args),
        bundle=bundle,
        user=user,
    )
    print(
        render_notification_event(
            event,
            json_output=args.json_output,
            numeric=args.numeric,
        )
    )
    return 0


def _manager_from_args(args: argparse.Namespace, *, bundle: MibBundle | None) -> SnmpManager:
    from trishul_snmp.cli.security import V2cCliSecurity, parse_cli_security

    security = parse_cli_security(args)
    if isinstance(security, V2cCliSecurity):
        cls = cast(
            "type[V1Manager | V2cManager]",
            _resolve_cli_symbol("V1Manager" if security.version == "1" else "V2cManager"),
        )
        return cls(
            host=args.host,
            port=args.port,
            community=security.community,
            timeout=args.timeout,
            retries=args.retries,
            bundle=bundle,
        )
    v3_cls = cast("type[V3Manager]", _resolve_cli_symbol("V3Manager"))
    return v3_cls(
        host=args.host,
        port=args.port,
        user=security.user,
        timeout=args.timeout,
        retries=args.retries,
        bundle=bundle,
        context_name=security.context_name,
    )


def _notifier_from_args(
    args: argparse.Namespace,
    *,
    bundle: MibBundle | None,
    require_local_engine: bool = False,
) -> SnmpNotifier:
    from trishul_snmp.cli.security import V2cCliSecurity, parse_cli_security

    security = parse_cli_security(
        args,
        require_local_engine=require_local_engine,
        allow_local_engine=require_local_engine,
    )
    if isinstance(security, V2cCliSecurity):
        cls = cast(
            "type[V1Notifier | V2cNotifier]",
            _resolve_cli_symbol("V1Notifier" if security.version == "1" else "V2cNotifier"),
        )
        return cls(
            host=args.host,
            port=args.port,
            community=security.community,
            timeout=args.timeout,
            retries=args.retries,
            bundle=bundle,
        )
    v3_cls = cast("type[V3Notifier]", _resolve_cli_symbol("V3Notifier"))
    return v3_cls(
        host=args.host,
        port=args.port,
        user=security.user,
        timeout=args.timeout,
        retries=args.retries,
        bundle=bundle,
        context_name=security.context_name,
        local_engine=security.local_engine,
    )


async def _perform_get(manager: SnmpManager, args: argparse.Namespace) -> Response:
    return await manager.get(*args.targets)


async def _perform_get_next(manager: SnmpManager, args: argparse.Namespace) -> Response:
    return await manager.get_next(*args.targets)


async def _perform_get_bulk(manager: SnmpManager, args: argparse.Namespace) -> Response:
    return await manager.get_bulk(
        *args.targets,
        non_repeaters=args.non_repeaters,
        max_repetitions=args.max_repetitions,
    )


def _add_notification_send_arguments(parser: argparse.ArgumentParser) -> None:
    add_notifier_options(parser)
    parser.add_argument(
        "notification",
        nargs="?",
        help="Numeric OID or MODULE::symbol notification target (not used with --snmp-version 1)",
    )
    parser.add_argument(
        "--uptime",
        type=int,
        default=None,
        help="sysUpTime.0 value in centiseconds (default: 0)",
    )
    parser.add_argument(
        "--varbind",
        dest="varbinds",
        action="append",
        default=None,
        help="Repeatable OID=TYPE:VALUE notification varbind",
    )
    parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Emit machine-readable JSON output",
    )


def _load_notification_bytes(args: argparse.Namespace) -> bytes:
    if args.hex_input is not None:
        from trishul_snmp.cli.values import parse_hex_bytes

        return parse_hex_bytes(args.hex_input)
    if args.file_input is not None:
        return cast("Path", args.file_input).read_bytes()
    raise ValueError("decode-notification requires --hex or --file")
