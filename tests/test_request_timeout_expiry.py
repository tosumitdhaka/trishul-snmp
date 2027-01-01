"""Expiry callback leaves settled request futures untouched."""

from __future__ import annotations

import asyncio

import pytest

from trishul_snmp.errors import RequestTimeoutError
from trishul_snmp.transport._timeout import _expire_request


def test_expiry_changes_only_unsettled_future() -> None:
    async def scenario() -> None:
        loop = asyncio.get_running_loop()
        waiting: asyncio.Future[int] = loop.create_future()
        _expire_request(waiting, "request expiry")
        error = waiting.exception()
        assert isinstance(error, RequestTimeoutError)
        assert str(error) == "request expiry"
        # A repeat cannot overwrite the original exception.
        _expire_request(waiting, "second expiry")
        assert waiting.exception() is error

        answered: asyncio.Future[int] = loop.create_future()
        answered.set_result(42)
        _expire_request(answered, "request expiry")
        assert await answered == 42

        cancelled: asyncio.Future[int] = loop.create_future()
        assert cancelled.cancel()
        _expire_request(cancelled, "request expiry")
        with pytest.raises(asyncio.CancelledError):
            await cancelled

    asyncio.run(scenario())
