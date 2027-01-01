"""Independent stdlib responder for this finite synthetic v2c fixture, not a general SNMP agent."""

import bisect
import json
import selectors
import socket
import sys

from contract import ALL_ROWS, COMMUNITY, HOST, REP, Wire, emit, need, resources


def tlv(t, b):
    n = len(b)
    k = max(1, (n.bit_length() + 7) // 8)
    return bytes([t]) + (bytes([n]) if n < 128 else bytes([128 + k]) + n.to_bytes(k, "big")) + b


def pieces(b):
    i = 0
    while i < len(b):
        tag, n = b[i : i + 2]
        i += 2
        if n >= 128:
            k = n - 128
            need(1 <= k <= 3 and i + k <= len(b), "length")
            n = int.from_bytes(b[i : i + k], "big")
            i += k
        need(i + n <= len(b), "truncated TLV")
        yield tag, b[i : i + n]
        i += n


def number(n):
    k = 1
    while not -(1 << (8 * k - 1)) <= n < (1 << (8 * k - 1)):
        k += 1
    return tlv(2, n.to_bytes(k, "big", signed=True))


def oidbytes(oid):
    out = bytearray()
    for arc in (40 * oid[0] + oid[1], *oid[2:]):
        buf = [arc & 127]
        arc >>= 7
        while arc:
            buf.append(128 | (arc & 127))
            arc >>= 7
        out.extend(reversed(buf))
    return tlv(6, bytes(out))


def decode_oid(b):
    arcs = []
    v = 0
    for x in b:
        v = (v << 7) | (x & 127)
        if not x & 128:
            arcs.append(v)
            v = 0
    need(arcs and not b[-1] & 128, "OID")
    first = min(2, arcs[0] // 40)
    return (first, arcs[0] - 40 * first, *arcs[1:])


KEYS = [r[0] for r in ALL_ROWS]
VALUES = dict(zip(KEYS, ALL_ROWS, strict=True))


def respond(packet):
    ((s, b),) = pieces(packet)
    (v, ver), (c, comm), (tag, pdu) = pieces(b)
    need((s, v, ver, c, comm) == (48, 2, b"\1", 4, COMMUNITY.encode()), "v2c envelope")
    op = {160: "get", 161: "next", 165: "bulk"}[tag]
    (it, request_id), (st, stat), (ct, count), (vt, bindings) = pieces(pdu)
    need((it, st, ct, vt) == (2, 2, 2, 48), "request header")
    nr, rep = (int.from_bytes(x, "big", signed=True) for x in (stat, count))
    need(nr == 0 and rep == (REP if op == "bulk" else 0), "bulk parameters")
    oids = []
    for seq, payload in pieces(bindings):
        (ot, oid), (nt, val) = pieces(payload)
        need((seq, ot, nt, val) == (48, 6, 5, b""), "request types")
        oids.append(decode_oid(oid))
    if op == "get":
        rows = [VALUES[o] for o in oids]
    else:
        need(len(oids) == 1, "one-column cursor")
        start = bisect.bisect_right(KEYS, oids[0])
        rows = ALL_ROWS[start : start + (rep if op == "bulk" else 1)]
        need(rows, "fixture boundary")
    vbs = b"".join(tlv(48, oidbytes(oid) + number(value)) for oid, _, value in rows)
    resp = tlv(162, tlv(2, request_id) + number(0) + number(0) + tlv(48, vbs))
    return tlv(48, number(1) + tlv(4, comm) + resp), [op, nr, rep, oids, rows]


def main():
    cpu = int(sys.argv[1])
    with (
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock,
        selectors.DefaultSelector() as sel,
    ):
        sock.bind((HOST, 0))
        sel.register(sock, selectors.EVENT_READ)
        sel.register(sys.stdin, selectors.EVENT_READ)
        emit({"port": sock.getsockname()[1], "guard": resources(cpu)})
        wire = Wire()
        sources = set()
        lifetime = set()
        errors = 0
        while True:
            for key, _ in sel.select():
                if key.fileobj is sock:
                    data, peer = sock.recvfrom(65535)
                    try:
                        need(peer[0] == HOST, "nonloopback source")
                        reply, event = respond(data)
                        need(sock.sendto(reply, peer) == len(reply), "send")
                        sources.add(peer)
                        lifetime.add(peer)
                        wire.add(event)
                    except (ValueError, KeyError, IndexError):
                        errors += 1
                else:
                    line = sys.stdin.readline()
                    if not line:
                        return
                    cmd = json.loads(line)
                    emit(
                        {
                            "wire": wire.result(),
                            "sources": len(sources),
                            "lifetime_sources": len(lifetime),
                            "fixture_errors": errors,
                            "guard": resources(cpu),
                        }
                    )
                    if cmd == "stop":
                        return
                    need(cmd == "snapshot", "fixture command")
                    wire = Wire()
                    sources.clear()
                    errors = 0


if __name__ == "__main__":
    main()
