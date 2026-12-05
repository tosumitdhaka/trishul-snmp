"""Shared public types."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import TypeAlias

OID: TypeAlias = tuple[int, ...]
SocketAddress: TypeAlias = tuple[str, int] | tuple[str, int, int, int]


class ErrorStatus(IntEnum):
    """SNMP PDU error status values."""

    NO_ERROR = 0
    TOO_BIG = 1
    NO_SUCH_NAME = 2
    BAD_VALUE = 3
    READ_ONLY = 4
    GEN_ERR = 5
    NO_ACCESS = 6
    WRONG_TYPE = 7
    WRONG_LENGTH = 8
    WRONG_ENCODING = 9
    WRONG_VALUE = 10
    NO_CREATION = 11
    INCONSISTENT_VALUE = 12
    RESOURCE_UNAVAILABLE = 13
    COMMIT_FAILED = 14
    UNDO_FAILED = 15
    AUTHORIZATION_ERROR = 16
    NOT_WRITABLE = 17
    INCONSISTENT_NAME = 18

    @property
    def label(self) -> str:
        return self.name.lower()


class SnmpValue:
    """Base SNMP value object."""

    __slots__ = ()

    type_name = "value"

    def to_display_string(self) -> str:
        raise NotImplementedError


@dataclass(frozen=True, slots=True)
class IntegerValue(SnmpValue):
    value: int
    type_name = "integer"

    def to_display_string(self) -> str:
        return str(self.value)


@dataclass(frozen=True, slots=True)
class OctetStringValue(SnmpValue):
    value: bytes
    type_name = "octet-string"

    def to_display_string(self) -> str:
        if not self.value:
            return ""
        try:
            decoded = self.value.decode("utf-8")
        except UnicodeDecodeError:
            return self.value.hex()
        if all(ch.isprintable() or ch in "\r\n\t" for ch in decoded):
            return decoded
        return self.value.hex()


@dataclass(frozen=True, slots=True)
class NullValue(SnmpValue):
    type_name = "null"

    def to_display_string(self) -> str:
        return "null"


@dataclass(frozen=True, slots=True)
class ObjectIdentifierValue(SnmpValue):
    value: OID
    type_name = "object-identifier"

    def to_display_string(self) -> str:
        return ".".join(str(arc) for arc in self.value)


@dataclass(frozen=True, slots=True)
class IpAddressValue(SnmpValue):
    value: str
    type_name = "ip-address"

    def to_display_string(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Counter32Value(SnmpValue):
    value: int
    type_name = "counter32"

    def to_display_string(self) -> str:
        return str(self.value)


@dataclass(frozen=True, slots=True)
class Gauge32Value(SnmpValue):
    value: int
    type_name = "gauge32"

    def to_display_string(self) -> str:
        return str(self.value)


@dataclass(frozen=True, slots=True)
class TimeTicksValue(SnmpValue):
    value: int
    type_name = "timeticks"

    def to_display_string(self) -> str:
        return str(self.value)


@dataclass(frozen=True, slots=True)
class OpaqueValue(SnmpValue):
    value: bytes
    type_name = "opaque"

    def to_display_string(self) -> str:
        return self.value.hex()


@dataclass(frozen=True, slots=True)
class Counter64Value(SnmpValue):
    value: int
    type_name = "counter64"

    def to_display_string(self) -> str:
        return str(self.value)


@dataclass(frozen=True, slots=True)
class NoSuchObjectValue(SnmpValue):
    type_name = "no-such-object"

    def to_display_string(self) -> str:
        return "noSuchObject"


@dataclass(frozen=True, slots=True)
class NoSuchInstanceValue(SnmpValue):
    type_name = "no-such-instance"

    def to_display_string(self) -> str:
        return "noSuchInstance"


@dataclass(frozen=True, slots=True)
class EndOfMibViewValue(SnmpValue):
    type_name = "end-of-mib-view"

    def to_display_string(self) -> str:
        return "endOfMibView"


NULL_VALUE = NullValue()
NO_SUCH_OBJECT_VALUE = NoSuchObjectValue()
NO_SUCH_INSTANCE_VALUE = NoSuchInstanceValue()
END_OF_MIB_VIEW_VALUE = EndOfMibViewValue()


SnmpValueType: TypeAlias = (
    IntegerValue
    | OctetStringValue
    | NullValue
    | ObjectIdentifierValue
    | IpAddressValue
    | Counter32Value
    | Gauge32Value
    | TimeTicksValue
    | OpaqueValue
    | Counter64Value
    | NoSuchObjectValue
    | NoSuchInstanceValue
    | EndOfMibViewValue
)


@dataclass(frozen=True, slots=True)
class OidMatch:
    """Resolved view of a numeric OID against the loaded bundle."""

    oid: OID
    module: str
    symbol: str
    matched_oid: OID
    suffix: OID = ()
    class_name: str | None = None
    object_type: str | None = None
    nodetype: str | None = None

    @property
    def symbolic(self) -> str:
        base = f"{self.module}::{self.symbol}"
        if not self.suffix:
            return base
        suffix = ".".join(str(arc) for arc in self.suffix)
        return f"{base}.{suffix}"


class VarBind:
    """Public response varbind model with lazy ``display_value`` formatting."""

    __slots__ = (
        "_display_value",
        "display_name",
        "enum_label",
        "match",
        "oid",
        "units",
        "value",
    )

    oid: OID
    value: SnmpValueType
    match: OidMatch | None
    display_name: str | None
    _display_value: str | None
    enum_label: str | None
    units: str | None

    def __init__(
        self,
        oid: OID,
        value: SnmpValueType,
        match: OidMatch | None = None,
        display_name: str | None = None,
        display_value: str | None = None,
        enum_label: str | None = None,
        units: str | None = None,
    ) -> None:
        object.__setattr__(self, "oid", oid)
        object.__setattr__(self, "value", value)
        object.__setattr__(self, "match", match)
        object.__setattr__(self, "display_name", display_name)
        object.__setattr__(self, "_display_value", display_value)
        object.__setattr__(self, "enum_label", enum_label)
        object.__setattr__(self, "units", units)

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError(f"cannot assign to field {name!r}")

    def __delattr__(self, name: str) -> None:
        raise AttributeError(f"cannot delete field {name!r}")

    @property
    def display_value(self) -> str:
        cached = self._display_value
        if cached is None:
            cached = self.value.to_display_string()
            object.__setattr__(self, "_display_value", cached)
        return cached

    @property
    def oid_str(self) -> str:
        return ".".join(str(arc) for arc in self.oid)

    @property
    def value_type(self) -> str:
        return self.value.type_name

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, VarBind):
            return NotImplemented
        if (
            self.oid != other.oid
            or self.value != other.value
            or self.match != other.match
            or self.display_name != other.display_name
            or self.enum_label != other.enum_label
            or self.units != other.units
        ):
            return False
        if self._display_value is None and other._display_value is None:
            return True
        return self.display_value == other.display_value

    def __hash__(self) -> int:
        return hash(
            (
                self.oid,
                self.value,
                self.match,
                self.display_name,
                self.display_value,
                self.enum_label,
                self.units,
            )
        )

    def __repr__(self) -> str:
        return (
            f"VarBind(oid={self.oid!r}, value={self.value!r}, match={self.match!r}, "
            f"display_name={self.display_name!r}, display_value={self._display_value!r}, "
            f"enum_label={self.enum_label!r}, units={self.units!r})"
        )


@dataclass(frozen=True, slots=True)
class Response:
    """Public manager response model."""

    request_id: int
    error_status: ErrorStatus
    error_index: int
    varbinds: tuple[VarBind, ...]
