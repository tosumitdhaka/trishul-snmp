"""Standalone lifecycle contracts for literal resolution and candidate ordering."""

from __future__ import annotations

import asyncio
import errno
import json
import socket
import subprocess
import sys
from unittest.mock import Mock

import pytest

from trishul_snmp import CommunityModel, SnmpManager, TransportError, UsmModel, UsmUser, V2cManager
from trishul_snmp.transport import udp


def manager(host: str) -> V2cManager:
    return V2cManager(host=host, port=161, community="lab", timeout=0.25, retries=0)


@pytest.mark.asyncio
@pytest.mark.parametrize("host", ["127.0.0.1", "::1"])
async def test_canonical_literal_resolves_and_route_checked_on_every_reopen(monkeypatch, host):
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    if family == socket.AF_INET6:
        try:
            with socket.socket(family, socket.SOCK_DGRAM) as probe:
                probe.bind((host, 0))
        except OSError:
            pytest.skip("IPv6 loopback unavailable")
    loop = asyncio.get_running_loop()
    submit = Mock(wraps=loop.run_in_executor)
    monkeypatch.setattr(loop, "run_in_executor", submit)
    route = Mock(wraps=udp._probe_udp_route)
    monkeypatch.setattr(udp, "_probe_udp_route", route)
    mgr = manager(host)
    for _ in range(2):
        async with mgr:
            await mgr.open()  # already open is a no-op
            assert mgr._session._client.is_open
    assert submit.call_count == 2
    expected = (host, 161, 0, 0) if family == socket.AF_INET6 else (host, 161)
    assert [c.args for c in route.call_args_list] == [
        (family, socket.SOCK_DGRAM, socket.IPPROTO_UDP, expected)
    ] * 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "host",
    [
        "localhost",
        "127.1",
        "0177.0.0.1",
        "0x7f000001",
        "2001:0DB8::1",
        "fe80::1%lo",
        "fe80::1%3",
        "[::1]",
        "ß.example",
        "x\x00y",
    ],
)
async def test_unusual_hosts_always_use_resolver(monkeypatch, host):
    loop = asyncio.get_running_loop()
    # Exercise the *standard* resolver entry point. Only its thread submission
    # is scripted, so even platform-specific inputs never hit DNS or the wire.
    seen = []

    def submit(_executor, _fn, name, port, _family, socktype, proto, _flags):
        seen.append(name)
        result = loop.create_future()
        result.set_result([(socket.AF_INET, socktype, proto, "", ("127.0.0.1", port))])
        return result

    monkeypatch.setattr(loop, "run_in_executor", submit)
    async with manager(host):
        pass
    assert seen == [host]


@pytest.mark.asyncio
async def test_overridden_resolver_retains_literal_error_precedence(monkeypatch):
    loop = asyncio.get_running_loop()

    async def reject(*args, **kwargs):
        raise OSError(errno.EACCES, "resolver refused")

    monkeypatch.setattr(loop, "getaddrinfo", reject)
    with pytest.raises(TransportError, match="Unable to resolve UDP target") as caught:
        await manager("127.0.0.1").open()
    assert caught.value.__cause__.errno == errno.EACCES


@pytest.mark.asyncio
async def test_literal_cancellation_closes_unpublished_fd_and_reopens(monkeypatch):
    loop = asyncio.get_running_loop()
    original = loop.create_datagram_endpoint
    entered = asyncio.Event()
    owned = []

    async def block(factory, *, sock):
        owned.append(sock)
        entered.set()
        await asyncio.Future()

    mgr = manager("127.0.0.1")
    monkeypatch.setattr(loop, "create_datagram_endpoint", block)
    task = asyncio.create_task(mgr.open())
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(owned) == 1
    assert owned[0].fileno() == -1
    monkeypatch.setattr(loop, "create_datagram_endpoint", original)
    async with mgr:
        assert mgr._session._client.is_open


@pytest.mark.asyncio
@pytest.mark.parametrize("conditional", [False, True])
async def test_route_reordering_does_not_mask_bind_failure(monkeypatch, conditional):
    # An OSError from both final bind and route has a user-visible winning cause.
    # With multiple candidates an earlier non-OSError (e.g. binding policy) must
    # propagate immediately, not be hidden by a route miss and later success.
    loop = asyncio.get_running_loop()
    seen = []
    owned = []

    async def resolve(_host, port, *, type, proto):
        return [(socket.AF_INET, type, proto, "", ("127.0.0.1", port))] * (2 if conditional else 1)

    class FailureSocket(socket.socket):
        def bind(self, address):
            seen.append("bind")
            if conditional:
                if self is owned[0]:
                    raise RuntimeError("bind policy")
                return super().bind(address)
            raise OSError(errno.EACCES, "bind refused")

    def create(*args):
        sock = FailureSocket(*args)
        owned.append(sock)
        return sock

    def fail_route(*_args):
        seen.append("route")
        if not conditional or len(owned) == 1:
            raise OSError(errno.ENETUNREACH, "scripted route miss")

    monkeypatch.setattr(loop, "getaddrinfo", resolve)
    monkeypatch.setattr(udp, "_probe_udp_route", fail_route)
    monkeypatch.setattr(socket, "socket", create)
    mgr = manager("local-fixture")
    try:
        if conditional:
            with pytest.raises(RuntimeError, match="bind policy"):
                await mgr.open()
        else:
            with pytest.raises(TransportError, match="Unable to open UDP socket") as caught:
                await mgr.open()
            assert caught.value.__cause__.errno == errno.EACCES
    finally:
        await mgr.close()
    assert seen == ["bind"]
    assert len(owned) == 1 and owned[0].fileno() == -1


def test_live_epoch_and_custom_classification():
    class Custom(CommunityModel):
        @property
        def __class__(self):
            return UsmModel if self.enabled else Custom

        @property
        def engine_recovery_epoch(self):
            return self.epoch

    custom = Custom("lab")
    custom.enabled, custom.epoch = False, 4
    sess = SnmpManager(host="127.0.0.1", security=custom)._session
    assert sess.engine_recovery_epoch == 0
    custom.enabled = True
    assert sess.engine_recovery_epoch == 4
    custom.epoch += 1
    assert sess.engine_recovery_epoch == 5
    custom.enabled = False
    assert sess.engine_recovery_epoch == 0

    model = UsmModel(UsmUser("lab"))
    sess = SnmpManager(host="127.0.0.1", security=model)._session
    for epoch in (0, 1, 2):
        model._engine_recovery_epoch = epoch
        assert sess.engine_recovery_epoch == epoch


# Run in a fresh interpreter: a pre-import wrapper must be installed before
# package modules load; an audit hook cannot be removed from the current process.
_RESOLUTION_POLICY_FIXTURE = """import asyncio
import errno
import json
import socket
import sys
import threading

kind = sys.argv[1]
events = []


def refuse(*args, **kwargs):
    events.append("denied")
    raise OSError(errno.EADDRNOTAVAIL, "local resolver policy")


if kind == "preimport-resolver":
    socket.getaddrinfo = refuse
elif kind == "thread-audit":
    loop_thread = threading.get_ident()

    def audit(event, arguments):
        if event == "socket.getaddrinfo" and arguments[0] == "127.0.0.1":
            if threading.get_ident() != loop_thread:
                refuse()
            events.append("loop-thread")
    sys.addaudithook(audit)

from trishul_snmp import TransportError, V2cManager


class DebugResolver(asyncio.SelectorEventLoop):
    _getaddrinfo_debug = refuse


class ExecutorResolver(asyncio.SelectorEventLoop):
    def run_in_executor(self, executor, func, *args):
        if func is socket.getaddrinfo:
            refuse()
        return super().run_in_executor(executor, func, *args)


async def scenario():
    manager = V2cManager(host="127.0.0.1", port=161, community="lab")
    try:
        await manager.open()
    except TransportError as exc:
        cause = exc.__cause__
        result = {
            "status": (
                "resolution-error" if str(exc).startswith("Unable to resolve") else "other-error"
            ),
            "expected_errno": getattr(cause, "errno", None) == errno.EADDRNOTAVAIL,
        }
    else:
        result = {"status": "opened"}
    finally:
        await manager.close()
    print(json.dumps({**result, "events": events}, sort_keys=True))


if kind == "debug-resolver":
    loop = DebugResolver()
    loop.set_debug(True)
elif kind == "executor-resolver":
    loop = ExecutorResolver()
else:
    loop = asyncio.new_event_loop()
try:
    loop.run_until_complete(scenario())
    loop.run_until_complete(loop.shutdown_default_executor())
finally:
    loop.close()
"""


@pytest.mark.parametrize(
    "policy",
    ["preimport-resolver", "debug-resolver", "executor-resolver", "thread-audit"],
)
def test_numeric_literal_respects_resolution_policy(policy):
    result = subprocess.run(
        [sys.executable, "-c", _RESOLUTION_POLICY_FIXTURE, policy],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert json.loads(result.stdout) == {
        "status": "resolution-error",
        "expected_errno": True,
        "events": ["denied"],
    }
