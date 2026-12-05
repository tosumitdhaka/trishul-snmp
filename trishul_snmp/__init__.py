"""Public package surface for trishul-snmp."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from trishul_snmp.errors import (
        AuthenticationError,
        BundleError,
        BundleValidationError,
        EngineRecoveryReportError,
        InvalidOidError,
        ProtocolError,
        RequestTimeoutError,
        TranslationError,
        TransportError,
        TsnmpError,
        UnknownOidError,
        UnknownSymbolError,
    )
    from trishul_snmp.manager.client import SnmpManager, V1Manager, V2cManager, V3Manager
    from trishul_snmp.manager.pool import SnmpClientPool
    from trishul_snmp.manager.walk import WalkError
    from trishul_snmp.mib.bundle import MibBundle
    from trishul_snmp.mib.loader import load_bundle
    from trishul_snmp.mib.registry import NodeValueMetadata
    from trishul_snmp.notify.client import SnmpNotifier, V1Notifier, V2cNotifier, V3Notifier
    from trishul_snmp.notify.events import (
        NotificationEvent,
        NotificationMemberBinding,
        decode_notification,
    )
    from trishul_snmp.notify.listener import (
        SnmpNotificationListener,
        V2cNotificationListener,
        V3NotificationListener,
    )
    from trishul_snmp.notify.v3 import DropReason
    from trishul_snmp.responder.rules import (
        CounterRule,
        RandomNumericRule,
        SimulationRule,
        TimestampRule,
        UptimeRule,
    )
    from trishul_snmp.responder.server import V2cResponder
    from trishul_snmp.responder.sources import (
        CallbackObjectSource,
        InMemoryObjectSource,
        ResponderSource,
    )
    from trishul_snmp.security.community import CommunityModel
    from trishul_snmp.security.model import SecurityModel
    from trishul_snmp.security.usm import (
        AuthProtocol,
        PrivProtocol,
        UsmLocalEngine,
        UsmModel,
        UsmUser,
    )
    from trishul_snmp.session import SnmpSession
    from trishul_snmp.transport.udp import UdpServer
    from trishul_snmp.types import (
        OID,
        Counter32Value,
        Counter64Value,
        EndOfMibViewValue,
        ErrorStatus,
        Gauge32Value,
        IntegerValue,
        IpAddressValue,
        NoSuchInstanceValue,
        NoSuchObjectValue,
        NullValue,
        ObjectIdentifierValue,
        OctetStringValue,
        OidMatch,
        OpaqueValue,
        Response,
        SnmpValue,
        SnmpValueType,
        SocketAddress,
        TimeTicksValue,
        VarBind,
    )

__version__ = "0.7.2"

_LAZY_IMPORTS: dict[str, tuple[str, str]] = {
    "OID": ("trishul_snmp.types", "OID"),
    "AuthProtocol": ("trishul_snmp.security.usm", "AuthProtocol"),
    "AuthenticationError": ("trishul_snmp.errors", "AuthenticationError"),
    "BundleError": ("trishul_snmp.errors", "BundleError"),
    "BundleValidationError": ("trishul_snmp.errors", "BundleValidationError"),
    "CallbackObjectSource": ("trishul_snmp.responder.sources", "CallbackObjectSource"),
    "CommunityModel": ("trishul_snmp.security.community", "CommunityModel"),
    "Counter32Value": ("trishul_snmp.types", "Counter32Value"),
    "Counter64Value": ("trishul_snmp.types", "Counter64Value"),
    "CounterRule": ("trishul_snmp.responder.rules", "CounterRule"),
    "DropReason": ("trishul_snmp.notify.v3", "DropReason"),
    "EndOfMibViewValue": ("trishul_snmp.types", "EndOfMibViewValue"),
    "EngineRecoveryReportError": ("trishul_snmp.errors", "EngineRecoveryReportError"),
    "ErrorStatus": ("trishul_snmp.types", "ErrorStatus"),
    "Gauge32Value": ("trishul_snmp.types", "Gauge32Value"),
    "InMemoryObjectSource": ("trishul_snmp.responder.sources", "InMemoryObjectSource"),
    "IntegerValue": ("trishul_snmp.types", "IntegerValue"),
    "InvalidOidError": ("trishul_snmp.errors", "InvalidOidError"),
    "IpAddressValue": ("trishul_snmp.types", "IpAddressValue"),
    "MibBundle": ("trishul_snmp.mib.bundle", "MibBundle"),
    "NoSuchInstanceValue": ("trishul_snmp.types", "NoSuchInstanceValue"),
    "NoSuchObjectValue": ("trishul_snmp.types", "NoSuchObjectValue"),
    "NodeValueMetadata": ("trishul_snmp.mib.registry", "NodeValueMetadata"),
    "NotificationEvent": ("trishul_snmp.notify.events", "NotificationEvent"),
    "NotificationMemberBinding": ("trishul_snmp.notify.events", "NotificationMemberBinding"),
    "NullValue": ("trishul_snmp.types", "NullValue"),
    "ObjectIdentifierValue": ("trishul_snmp.types", "ObjectIdentifierValue"),
    "OctetStringValue": ("trishul_snmp.types", "OctetStringValue"),
    "OidMatch": ("trishul_snmp.types", "OidMatch"),
    "OpaqueValue": ("trishul_snmp.types", "OpaqueValue"),
    "PrivProtocol": ("trishul_snmp.security.usm", "PrivProtocol"),
    "ProtocolError": ("trishul_snmp.errors", "ProtocolError"),
    "RandomNumericRule": ("trishul_snmp.responder.rules", "RandomNumericRule"),
    "RequestTimeoutError": ("trishul_snmp.errors", "RequestTimeoutError"),
    "ResponderSource": ("trishul_snmp.responder.sources", "ResponderSource"),
    "Response": ("trishul_snmp.types", "Response"),
    "SecurityModel": ("trishul_snmp.security.model", "SecurityModel"),
    "SimulationRule": ("trishul_snmp.responder.rules", "SimulationRule"),
    "SnmpClientPool": ("trishul_snmp.manager.pool", "SnmpClientPool"),
    "SnmpManager": ("trishul_snmp.manager.client", "SnmpManager"),
    "SnmpNotificationListener": ("trishul_snmp.notify.listener", "SnmpNotificationListener"),
    "SnmpNotifier": ("trishul_snmp.notify.client", "SnmpNotifier"),
    "SnmpSession": ("trishul_snmp.session", "SnmpSession"),
    "SnmpValue": ("trishul_snmp.types", "SnmpValue"),
    "SnmpValueType": ("trishul_snmp.types", "SnmpValueType"),
    "SocketAddress": ("trishul_snmp.types", "SocketAddress"),
    "TimeTicksValue": ("trishul_snmp.types", "TimeTicksValue"),
    "TimestampRule": ("trishul_snmp.responder.rules", "TimestampRule"),
    "TranslationError": ("trishul_snmp.errors", "TranslationError"),
    "TransportError": ("trishul_snmp.errors", "TransportError"),
    "TsnmpError": ("trishul_snmp.errors", "TsnmpError"),
    "UdpServer": ("trishul_snmp.transport.udp", "UdpServer"),
    "UnknownOidError": ("trishul_snmp.errors", "UnknownOidError"),
    "UnknownSymbolError": ("trishul_snmp.errors", "UnknownSymbolError"),
    "UptimeRule": ("trishul_snmp.responder.rules", "UptimeRule"),
    "UsmLocalEngine": ("trishul_snmp.security.usm", "UsmLocalEngine"),
    "UsmModel": ("trishul_snmp.security.usm", "UsmModel"),
    "UsmUser": ("trishul_snmp.security.usm", "UsmUser"),
    "V1Manager": ("trishul_snmp.manager.client", "V1Manager"),
    "V1Notifier": ("trishul_snmp.notify.client", "V1Notifier"),
    "V2cManager": ("trishul_snmp.manager.client", "V2cManager"),
    "V2cNotificationListener": ("trishul_snmp.notify.listener", "V2cNotificationListener"),
    "V2cNotifier": ("trishul_snmp.notify.client", "V2cNotifier"),
    "V2cResponder": ("trishul_snmp.responder.server", "V2cResponder"),
    "V3Manager": ("trishul_snmp.manager.client", "V3Manager"),
    "V3NotificationListener": ("trishul_snmp.notify.listener", "V3NotificationListener"),
    "V3Notifier": ("trishul_snmp.notify.client", "V3Notifier"),
    "VarBind": ("trishul_snmp.types", "VarBind"),
    "WalkError": ("trishul_snmp.manager.walk", "WalkError"),
    "decode_notification": ("trishul_snmp.notify.events", "decode_notification"),
    "load_bundle": ("trishul_snmp.mib.loader", "load_bundle"),
}

__all__ = [
    "OID",
    "AuthProtocol",
    "AuthenticationError",
    "BundleError",
    "BundleValidationError",
    "CallbackObjectSource",
    "CommunityModel",
    "Counter32Value",
    "Counter64Value",
    "CounterRule",
    "DropReason",
    "EndOfMibViewValue",
    "EngineRecoveryReportError",
    "ErrorStatus",
    "Gauge32Value",
    "InMemoryObjectSource",
    "IntegerValue",
    "InvalidOidError",
    "IpAddressValue",
    "MibBundle",
    "NoSuchInstanceValue",
    "NoSuchObjectValue",
    "NodeValueMetadata",
    "NotificationEvent",
    "NotificationMemberBinding",
    "NullValue",
    "ObjectIdentifierValue",
    "OctetStringValue",
    "OidMatch",
    "OpaqueValue",
    "PrivProtocol",
    "ProtocolError",
    "RandomNumericRule",
    "RequestTimeoutError",
    "ResponderSource",
    "Response",
    "SecurityModel",
    "SimulationRule",
    "SnmpClientPool",
    "SnmpManager",
    "SnmpNotificationListener",
    "SnmpNotifier",
    "SnmpSession",
    "SnmpValue",
    "SnmpValueType",
    "SocketAddress",
    "TimeTicksValue",
    "TimestampRule",
    "TranslationError",
    "TransportError",
    "TsnmpError",
    "UdpServer",
    "UnknownOidError",
    "UnknownSymbolError",
    "UptimeRule",
    "UsmLocalEngine",
    "UsmModel",
    "UsmUser",
    "V1Manager",
    "V1Notifier",
    "V2cManager",
    "V2cNotificationListener",
    "V2cNotifier",
    "V2cResponder",
    "V3Manager",
    "V3NotificationListener",
    "V3Notifier",
    "VarBind",
    "WalkError",
    "__version__",
    "decode_notification",
    "load_bundle",
]


def __getattr__(name: str) -> Any:
    target = _LAZY_IMPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from importlib import import_module

    module_name, attr_name = target
    value = getattr(import_module(module_name), attr_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
