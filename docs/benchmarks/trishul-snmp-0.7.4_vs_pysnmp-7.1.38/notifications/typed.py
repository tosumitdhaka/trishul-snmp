"""Adapters for typed public notification rows and the common benign wire fixture."""

from spec import base, notice, payload, seq_of, verify_rows


def trishul_value(t, v):
    import trishul_snmp as s

    cls = {
        "integer": s.IntegerValue,
        "octet-string": s.OctetStringValue,
        "object-identifier": s.ObjectIdentifierValue,
        "counter32": s.Counter32Value,
        "gauge32": s.Gauge32Value,
        "timeticks": s.TimeTicksValue,
        "ip-address": s.IpAddressValue,
    }
    return cls[t](bytes.fromhex(v) if t == "octet-string" else v)


def t_rows(rows):
    p = []
    for b in rows:
        k = b.value.type_name
        v = b.value.value
        if k == "octet-string":
            v = v.hex()
        p.append((b.oid, k, v))
    return tuple(p)


def t_args(seq, case):
    return tuple((o, trishul_value(t, v)) for o, t, v in payload(seq, "large" in case))


def p_args(m, seq, case):
    from pysnmp.proto.api import v2c

    cls = {
        "integer": v2c.Integer32,
        "octet-string": v2c.OctetString,
        "object-identifier": v2c.ObjectIdentifier,
        "counter32": v2c.Counter32,
        "gauge32": v2c.Gauge32,
        "timeticks": v2c.TimeTicks,
        "ip-address": v2c.IpAddress,
    }
    return tuple(
        m.ObjectType(m.ObjectIdentity(o), cls[t](bytes.fromhex(v) if t == "octet-string" else v))
        for o, t, v in notice(seq, case)
    )


def p_rows(rows):
    from pysnmp.proto.api import v2c

    p = []
    tags = {
        x.tagSet: k
        for x, k in [
            (v2c.Integer32, "integer"),
            (v2c.OctetString, "octet-string"),
            (v2c.ObjectIdentifier, "object-identifier"),
            (v2c.Counter32, "counter32"),
            (v2c.Gauge32, "gauge32"),
            (v2c.TimeTicks, "timeticks"),
            (v2c.IpAddress, "ip-address"),
        ]
    }
    for oid, v in rows:
        k = tags[v.tagSet]
        if hasattr(oid, "get_oid"):
            oid = oid.get_oid()
        if k == "octet-string":
            val = v.asOctets().hex()
        elif k == "object-identifier":
            val = tuple(v)
        elif k == "ip-address":
            val = v.prettyPrint()
        else:
            val = int(v)
        p.append((tuple(oid), k, val))
    return tuple(p)


def packet(seq, case):
    from trishul_snmp.wire.message import SnmpMessage, encode_message
    from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind

    pdu = Pdu(
        PduType.INFORM_REQUEST if case.startswith("inform") else PduType.SNMPV2_TRAP,
        seq,
        0,
        0,
        tuple(RawVarBind(o, trishul_value(t, v)) for o, t, v in notice(seq, case)),
    )
    return encode_message(SnmpMessage(1, base.COMMUNITY, pdu))


def decode(raw, case, seq, ack=False, request_id=None):
    from trishul_snmp.wire.message import decode_message

    m = decode_message(raw)
    typ = "RESPONSE" if ack else "INFORM_REQUEST" if case.startswith("inform") else "SNMPV2_TRAP"
    base.need(
        m.version == 1
        and m.community == base.COMMUNITY
        and m.pdu.pdu_type.name == typ
        and m.pdu.error_status == m.pdu.error_index == 0,
        "wire header",
    )
    if request_id is not None:
        base.need(m.pdu.request_id == request_id, "wire request ID")
    rows = t_rows(m.pdu.varbinds)
    if seq is None:
        seq = seq_of(rows)
    verify_rows(rows, case, seq)
    return m, seq, rows


def ack(m):
    from trishul_snmp.wire.message import SnmpMessage, encode_message
    from trishul_snmp.wire.pdu import Pdu, PduType

    return encode_message(
        SnmpMessage(
            1, base.COMMUNITY, Pdu(PduType.RESPONSE, m.pdu.request_id, 0, 0, m.pdu.varbinds)
        )
    )
