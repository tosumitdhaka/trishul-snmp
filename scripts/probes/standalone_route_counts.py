"""Untimed local scripted route fallback census for the I08 experiments."""

from __future__ import annotations

import asyncio
import errno
import json
import socket
from typing import Any
from unittest.mock import patch

from trishul_snmp import V2cManager
from trishul_snmp.transport import udp


async def count() -> dict[str, int]:
    loop = asyncio.get_running_loop()
    stats = {"binds": 0, "probes": 0, "socket_creations": 0, "open_successes": 0}
    sockets: list[socket.socket] = []

    async def resolve(
        _host: str, port: int, *, type: int, proto: int
    ) -> list[tuple[int, int, int, str, tuple[str, int]]]:
        return [(socket.AF_INET, type, proto, "", ("127.0.0.1", port))] * 2

    class TrackingSocket(socket.socket):
        def bind(self, address: Any) -> None:
            stats["binds"] += 1
            super().bind(address)

    def create(*args: Any) -> socket.socket:
        stats["socket_creations"] += 1
        sock = TrackingSocket(*args)
        sockets.append(sock)
        return sock

    def route(*args: Any) -> None:
        stats["probes"] += 1
        if stats["probes"] == 1:
            raise OSError(errno.ENETUNREACH, "scripted first local route miss")

    with (
        patch.object(loop, "getaddrinfo", resolve),
        patch.object(socket, "socket", create),
        patch.object(udp, "_probe_udp_route", route),
    ):
        async with V2cManager(host="fixture.invalid", port=161, community="lab") as mgr:
            stats["open_successes"] += int(mgr._session._client.is_open)
    stats["unclosed"] = sum(s.fileno() != -1 for s in sockets)
    return stats


if __name__ == "__main__":
    print(json.dumps(asyncio.run(count()), sort_keys=True))
