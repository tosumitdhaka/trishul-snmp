"""Simulation rules for dynamic responder values."""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from typing import Protocol, runtime_checkable

from trishul_snmp.types import (
    Counter32Value,
    Counter64Value,
    Gauge32Value,
    IntegerValue,
    SnmpValueType,
    TimeTicksValue,
)

_INT32_MIN = -(2**31)
_INT32_MAX = 2**31 - 1
_UINT32_MAX = 2**32 - 1
_UINT64_MAX = 2**64 - 1


class _IntConstructible(Protocol):
    def __call__(self, value: int, /) -> SnmpValueType: ...


def _wire_modulus(value_type: _IntConstructible) -> int | None:
    """Return the wire modulus for *value_type*, or ``None`` when unbounded.

    Counter32, Gauge32, and TimeTicks share the 32-bit unsigned limit;
    Counter64 uses 64 bits. Types without a wire modulus (e.g. plain
    ``IntegerValue``) never wrap.
    """
    if value_type in (Counter32Value, Gauge32Value, TimeTicksValue):
        return 2**32
    if value_type is Counter64Value:
        return 2**64
    return None


def _wire_bounds(value_type: _IntConstructible) -> tuple[int, int] | None:
    """Return inclusive ``(low, high)`` wire bounds for *value_type*, if known."""
    if value_type in (Counter32Value, Gauge32Value, TimeTicksValue):
        return (0, _UINT32_MAX)
    if value_type is Counter64Value:
        return (0, _UINT64_MAX)
    if value_type is IntegerValue:
        return (_INT32_MIN, _INT32_MAX)
    return None


@runtime_checkable
class SimulationRule(Protocol):
    """Protocol for dynamic OID value simulation rules."""

    def get_value(self) -> SnmpValueType:
        """Return the current simulated value."""
        ...


class CounterRule:
    """Monotonically increasing counter, incremented on each read.

    Values wrap at the wire modulus of the configured value type so a
    long-running simulation never produces a value that cannot be encoded
    on the wire: a Counter32 at ``2**32 - 1`` wraps to ``0`` on the next
    read, and a Counter64 wraps at ``2**64``.
    """

    def __init__(
        self,
        *,
        start: int = 0,
        increment: int = 1,
        value_type: _IntConstructible = Counter32Value,
    ) -> None:
        if start < 0:
            raise ValueError("CounterRule start cannot be negative")
        if increment < 0:
            raise ValueError("CounterRule increment cannot be negative")
        modulus = _wire_modulus(value_type)
        if modulus is not None and start >= modulus:
            raise ValueError(
                "CounterRule start must be below the wire modulus "
                f"{modulus} of {getattr(value_type, '__name__', str(value_type))}"
            )
        self._current = start
        self._increment = increment
        self._value_type = value_type
        self._modulus = modulus

    def get_value(self) -> SnmpValueType:
        value = self._current
        self._current += self._increment
        if self._modulus is not None and self._current >= self._modulus:
            self._current %= self._modulus
        return self._value_type(value)


class RandomNumericRule:
    """Random integer in a range, re-sampled on each read."""

    def __init__(
        self,
        *,
        min: int,
        max: int,
        value_type: _IntConstructible = Gauge32Value,
        rng: random.Random | None = None,
    ) -> None:
        if min > max:
            raise ValueError("RandomNumericRule min cannot exceed max")
        bounds = _wire_bounds(value_type)
        if bounds is not None:
            low, high = bounds
            if min < low or max > high:
                type_name = getattr(value_type, "__name__", str(value_type))
                raise ValueError(
                    f"RandomNumericRule bounds [{min}, {max}] exceed wire range "
                    f"[{low}, {high}] for {type_name}"
                )
        self._min = min
        self._max = max
        self._value_type = value_type
        self._rng = rng

    def get_value(self) -> SnmpValueType:
        if self._rng is not None:
            return self._value_type(self._rng.randint(self._min, self._max))
        return self._value_type(random.randint(self._min, self._max))  # noqa: S311


class UptimeRule:
    """Auto-incrementing timeticks (centiseconds) since construction.

    The value wraps at the TimeTicks wire modulus (``2**32``) so a
    long-running simulation never produces an unencodable value.
    """

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._start = self._clock()

    def get_value(self) -> SnmpValueType:
        elapsed_cs = int((self._clock() - self._start) * 100) % 2**32
        return TimeTicksValue(elapsed_cs)


class TimestampRule:
    """Current Unix epoch time as a scalar value."""

    def __init__(
        self,
        *,
        value_type: _IntConstructible = IntegerValue,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._value_type = value_type
        self._clock = clock

    def get_value(self) -> SnmpValueType:
        return self._value_type(int(self._clock()))


__all__ = [
    "CounterRule",
    "RandomNumericRule",
    "SimulationRule",
    "TimestampRule",
    "UptimeRule",
]
