"""Per-attempt expiry for pending UDP requests."""

from __future__ import annotations

import asyncio
from typing import Any

from trishul_snmp.errors import RequestTimeoutError


def _expire_request(future: asyncio.Future[Any], message: str) -> None:
    if not future.done():
        future.set_exception(RequestTimeoutError(message))
