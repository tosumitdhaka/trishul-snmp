"""Notification event models and helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from trishul_snmp._runtime import public_varbinds_from_raw_varbinds
from trishul_snmp.errors import ProtocolError, UnknownOidError
from trishul_snmp.mib.bundle import MibBundle
from trishul_snmp.mib.models import MibMemberRef, MibNode
from trishul_snmp.notify.v3 import V3NotificationEnvelope, decode_v3_notification_message
from trishul_snmp.security.usm import UsmUser
from trishul_snmp.types import (
    OID,
    ObjectIdentifierValue,
    SocketAddress,
    TimeTicksValue,
    VarBind,
)
from trishul_snmp.wire.message import (
    SNMP_V1_VERSION,
    SNMP_V2C_VERSION,
    SnmpMessage,
    decode_message,
)
from trishul_snmp.wire.pdu import Pdu, PduType

_PDU_TYPE_NAMES = {
    PduType.TRAP: "trap",
    PduType.SNMPV2_TRAP: "snmpv2-trap",
    PduType.INFORM_REQUEST: "inform-request",
}
_SYS_UPTIME_INSTANCE_OID: OID = (1, 3, 6, 1, 2, 1, 1, 3, 0)
_SNMP_TRAP_OID_INSTANCE_OID: OID = (1, 3, 6, 1, 6, 3, 1, 1, 4, 1, 0)
_RESERVED_NOTIFICATION_OIDS = frozenset((_SYS_UPTIME_INSTANCE_OID, _SNMP_TRAP_OID_INSTANCE_OID))
_SNMP_TRAPS_PREFIX: OID = (1, 3, 6, 1, 6, 3, 1, 1, 5)


@dataclass(frozen=True, slots=True)
class NotificationMemberBinding:
    """A declared notification member paired with its received varbind."""

    member: MibMemberRef
    varbind: VarBind | None

    @property
    def symbolic(self) -> str:
        return self.member.symbolic


@dataclass(frozen=True, slots=True)
class NotificationEvent:
    """Structured inbound notification event."""

    request_id: int
    community: str | None
    source_address: SocketAddress | None
    pdu_type: str
    varbinds: tuple[VarBind, ...]
    notification_oid: OID | None = None
    notification_name: str | None = None
    notification_description: str | None = None
    uptime: int | None = None
    member_bindings: tuple[NotificationMemberBinding, ...] = ()
    snmp_version: str | None = None
    username: str | None = None
    security_level: str | None = None
    context_engine_id: bytes | None = None
    context_name: bytes | None = None
    authoritative_engine_id: bytes | None = None
    authoritative_engine_boots: int | None = None
    authoritative_engine_time: int | None = None
    # v1 Trap-PDU (RFC 1157) metadata — populated only when the source is a v1 trap.
    enterprise: OID | None = None
    agent_addr: str | None = None
    generic_trap: int | None = None
    specific_trap: int | None = None
    timestamp: int | None = None

    @property
    def source_host(self) -> str | None:
        if self.source_address is None:
            return None
        return self.source_address[0]

    @property
    def source_port(self) -> int | None:
        if self.source_address is None:
            return None
        return self.source_address[1]

    @property
    def is_inform(self) -> bool:
        return self.pdu_type == "inform-request"

    @property
    def declared_members(self) -> tuple[MibMemberRef, ...]:
        return tuple(binding.member for binding in self.member_bindings)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-safe dict representation of this event."""
        payload: dict[str, Any] = {
            "request_id": self.request_id,
            "community": self.community,
            "source_host": self.source_host,
            "source_port": self.source_port,
            "pdu_type": self.pdu_type,
            "notification_oid": (
                ".".join(str(arc) for arc in self.notification_oid)
                if self.notification_oid is not None
                else None
            ),
            "notification_name": self.notification_name,
            "notification_description": self.notification_description,
            "uptime": self.uptime,
            "varbinds": [
                {
                    "oid": vb.oid_str,
                    "display_name": vb.display_name,
                    "value_type": vb.value_type,
                    "value": vb.display_value,
                }
                for vb in self.varbinds
            ],
            "member_bindings": [
                {
                    "symbolic": binding.symbolic,
                    "oid": binding.varbind.oid_str if binding.varbind is not None else None,
                    "value_type": (
                        binding.varbind.value_type if binding.varbind is not None else None
                    ),
                    "value": binding.varbind.display_value if binding.varbind is not None else None,
                }
                for binding in self.member_bindings
            ],
        }
        if self.enterprise is not None:
            payload["enterprise"] = ".".join(str(arc) for arc in self.enterprise)
        if self.agent_addr is not None:
            payload["agent_addr"] = self.agent_addr
        if self.generic_trap is not None:
            payload["generic_trap"] = self.generic_trap
        if self.specific_trap is not None:
            payload["specific_trap"] = self.specific_trap
        if self.timestamp is not None:
            payload["timestamp"] = self.timestamp
        if self.snmp_version is not None:
            payload["snmp_version"] = self.snmp_version
        if self.username is not None:
            payload["username"] = self.username
        if self.security_level is not None:
            payload["security_level"] = self.security_level
        if self.context_engine_id is not None:
            payload["context_engine_id"] = self.context_engine_id.hex()
        if self.context_name is not None:
            payload["context_name"] = self.context_name.hex()
        if self.authoritative_engine_id is not None:
            payload["authoritative_engine_id"] = self.authoritative_engine_id.hex()
        if self.authoritative_engine_boots is not None:
            payload["authoritative_engine_boots"] = self.authoritative_engine_boots
        if self.authoritative_engine_time is not None:
            payload["authoritative_engine_time"] = self.authoritative_engine_time
        return payload


def _is_allowed_notification_pdu(version: int, pdu_type: PduType) -> bool:
    if version == SNMP_V1_VERSION:
        return pdu_type is PduType.TRAP
    if version == SNMP_V2C_VERSION:
        return pdu_type in {PduType.SNMPV2_TRAP, PduType.INFORM_REQUEST}
    return False


def _snmp_version_label(version: int) -> str | None:
    if version == SNMP_V1_VERSION:
        return "1"
    if version == SNMP_V2C_VERSION:
        return "2c"
    return None


def notification_event_from_message(
    message: SnmpMessage,
    *,
    source_address: SocketAddress | None,
    bundle: MibBundle | None,
) -> NotificationEvent:
    """Convert a low-level notification message into the public event model."""
    if not _is_allowed_notification_pdu(message.version, message.pdu.pdu_type):
        raise ValueError(
            f"Unsupported notification PDU type {message.pdu.pdu_type!r} "
            f"for SNMP version {message.version!r}"
        )
    return _notification_event_from_pdu(
        pdu=message.pdu,
        request_id=message.pdu.request_id,
        community=message.community,
        source_address=source_address,
        bundle=bundle,
        snmp_version=_snmp_version_label(message.version),
    )


def notification_event_from_v3_envelope(
    envelope: V3NotificationEnvelope,
    *,
    source_address: SocketAddress | None,
    bundle: MibBundle | None,
) -> NotificationEvent:
    """Convert a decoded v3 notification envelope into the public event model."""
    return _notification_event_from_pdu(
        pdu=envelope.pdu,
        request_id=envelope.pdu.request_id,
        community=None,
        source_address=source_address,
        bundle=bundle,
        snmp_version="3",
        username=envelope.view.usm_params.username.decode("utf-8"),
        security_level=envelope.security_level,
        context_engine_id=envelope.context_engine_id,
        context_name=envelope.context_name,
        authoritative_engine_id=envelope.view.usm_params.engine_id,
        authoritative_engine_boots=envelope.view.usm_params.engine_boots,
        authoritative_engine_time=envelope.view.usm_params.engine_time,
    )


def decode_notification(
    data: bytes,
    *,
    bundle: MibBundle | None = None,
    source_address: SocketAddress | None = None,
    user: UsmUser | None = None,
) -> NotificationEvent:
    """Decode a BER-encoded trap or inform message.

    When ``user`` is omitted, the current SNMPv1/v2c path is used. Supplying
    ``user=...`` switches the function to strict SNMPv3 USM decode.
    """
    if user is None:
        return notification_event_from_message(
            decode_message(data),
            source_address=source_address,
            bundle=bundle,
        )

    envelope = decode_v3_notification_message(data, user=user)
    if envelope is None:
        raise ProtocolError("Message is not a valid SNMPv3 trap or inform for the configured user")
    return notification_event_from_v3_envelope(
        envelope,
        source_address=source_address,
        bundle=bundle,
    )


def _derive_v1_notification_oid(
    enterprise: OID | None,
    generic_trap: int | None,
    specific_trap: int | None,
) -> OID | None:
    """Derive SNMPv2 notification OID from SNMPv1 Trap-PDU fields (RFC 3584 §3.1)."""
    if generic_trap is None:
        return None
    if 0 <= generic_trap <= 5:
        return (*_SNMP_TRAPS_PREFIX, generic_trap + 1)
    if generic_trap == 6 and enterprise is not None and specific_trap is not None:
        return (*enterprise, 0, specific_trap)
    return None


def _notification_event_from_pdu(
    *,
    pdu: Pdu,
    request_id: int,
    community: str | None,
    source_address: SocketAddress | None,
    bundle: MibBundle | None,
    snmp_version: str | None = None,
    username: str | None = None,
    security_level: str | None = None,
    context_engine_id: bytes | None = None,
    context_name: bytes | None = None,
    authoritative_engine_id: bytes | None = None,
    authoritative_engine_boots: int | None = None,
    authoritative_engine_time: int | None = None,
) -> NotificationEvent:
    pdu_type = _PDU_TYPE_NAMES.get(pdu.pdu_type)
    if pdu_type is None:
        raise ValueError(f"Unsupported notification PDU type: {pdu.pdu_type!r}")

    varbinds = public_varbinds_from_raw_varbinds(pdu.varbinds, bundle=bundle)
    uptime: int | None
    if pdu.pdu_type is PduType.TRAP:
        enterprise = pdu.enterprise
        agent_addr = pdu.agent_addr
        generic_trap = pdu.generic_trap
        specific_trap = pdu.specific_trap
        timestamp = pdu.timestamp
        notification_oid = _derive_v1_notification_oid(
            enterprise,
            generic_trap,
            specific_trap,
        ) or _extract_notification_oid(varbinds)
        uptime = timestamp if timestamp is not None else _extract_uptime(varbinds)
    else:
        enterprise = None
        agent_addr = None
        generic_trap = None
        specific_trap = None
        timestamp = None
        notification_oid = _extract_notification_oid(varbinds)
        uptime = _extract_uptime(varbinds)

    metadata = _notification_metadata(
        bundle=bundle,
        notification_oid=notification_oid,
        varbinds=varbinds,
    )

    return NotificationEvent(
        request_id=request_id,
        community=community,
        source_address=source_address,
        pdu_type=pdu_type,
        varbinds=varbinds,
        notification_oid=notification_oid,
        notification_name=metadata[0],
        notification_description=metadata[1],
        uptime=uptime,
        member_bindings=metadata[2],
        snmp_version=snmp_version,
        username=username,
        security_level=security_level,
        context_engine_id=context_engine_id,
        context_name=context_name,
        authoritative_engine_id=authoritative_engine_id,
        authoritative_engine_boots=authoritative_engine_boots,
        authoritative_engine_time=authoritative_engine_time,
        enterprise=enterprise,
        agent_addr=agent_addr,
        generic_trap=generic_trap,
        specific_trap=specific_trap,
        timestamp=timestamp,
    )


def _extract_notification_oid(varbinds: tuple[VarBind, ...]) -> OID | None:
    for varbind in varbinds:
        if varbind.oid == _SNMP_TRAP_OID_INSTANCE_OID and isinstance(
            varbind.value,
            ObjectIdentifierValue,
        ):
            return varbind.value.value
    return None


def _extract_uptime(varbinds: tuple[VarBind, ...]) -> int | None:
    for varbind in varbinds:
        if varbind.oid == _SYS_UPTIME_INSTANCE_OID and isinstance(varbind.value, TimeTicksValue):
            return varbind.value.value
    return None


def _notification_metadata(
    *,
    bundle: MibBundle | None,
    notification_oid: OID | None,
    varbinds: tuple[VarBind, ...],
) -> tuple[str | None, str | None, tuple[NotificationMemberBinding, ...]]:
    if bundle is None or notification_oid is None:
        return None, None, ()

    try:
        match = bundle.lookup(notification_oid)
    except UnknownOidError:
        return None, None, ()

    if match.matched_oid != notification_oid or match.suffix:
        return bundle.display_symbolic_from_match(match), None, ()

    notification_name = bundle.display_symbolic_from_match(match)
    notification_node = bundle.resolve_node(match.module, match.symbol)
    if notification_node is None or not _is_notification_node(notification_node):
        return notification_name, None, ()

    return (
        notification_name,
        notification_node.description,
        _build_member_bindings(notification_node, varbinds=varbinds, bundle=bundle),
    )


def _is_notification_node(node: MibNode) -> bool:
    return node.object_type == "NOTIFICATION-TYPE"


def _build_member_bindings(
    notification_node: MibNode,
    *,
    varbinds: tuple[VarBind, ...],
    bundle: MibBundle | None = None,
) -> tuple[NotificationMemberBinding, ...]:
    declared_members = notification_node.members or ()
    if not declared_members:
        return ()

    payload_varbinds = tuple(
        varbind for varbind in varbinds if varbind.oid not in _RESERVED_NOTIFICATION_OIDS
    )

    matched: list[VarBind | None] = [None] * len(declared_members)
    # All positions below first_unused have been consumed. Only out-of-order
    # matches need entries in used_ahead; an ordered payload scans each entry once.
    first_unused = 0
    used_ahead: set[int] = set()
    unresolved_slots: list[int] = []
    payload_count = len(payload_varbinds)
    for slot, member in enumerate(declared_members):
        node = bundle.resolve_node(member.module, member.object) if bundle is not None else None
        if node is None:
            unresolved_slots.append(slot)
            continue
        member_oid = node.oid
        prefix_len = len(member_oid)
        for idx in range(first_unused, payload_count):
            if idx in used_ahead:
                continue
            vb = payload_varbinds[idx]
            if vb.oid[:prefix_len] != member_oid:
                continue
            matched[slot] = vb
            if idx == first_unused:
                first_unused += 1
                while first_unused in used_ahead:
                    used_ahead.remove(first_unused)
                    first_unused += 1
            else:
                used_ahead.add(idx)
            break

    # Only unresolved members fall back to their own positions. These slots
    # are distinct, so assigning one cannot affect another positional claim.
    for slot in unresolved_slots:
        if first_unused <= slot < payload_count and slot not in used_ahead:
            matched[slot] = payload_varbinds[slot]

    return tuple(
        NotificationMemberBinding(member=member, varbind=varbind)
        for member, varbind in zip(declared_members, matched, strict=True)
    )
