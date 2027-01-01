# trishul-snmp — Architecture

> **Source baseline:** merged 0.7.4 checkout (not a release announcement).

---

## 1. Overview

`trishul-snmp` is a package-first SNMP runtime. The core runtime handles wire
codec, UDP transport, request dispatch, manager operations, outbound
notification send, inbound notification receive, and a narrow read-only
responder with no MIB compiler dependency. Optional compiled-JSON artifacts add
symbolic translation and richer display.

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                             Python API / CLI                                 │
│  V1Manager / V2cManager / V3Manager · V1Notifier / V2cNotifier / V3Notifier  │
│  V2cNotificationListener / V3NotificationListener  ·  V2cResponder           │
│  SnmpClientPool · decode_notification()                                      │
├──────────────────────────────────────────────────────────────────────────────┤
│ manager/      target normalization, request shaping, walk logic              │
│ notify/       send, listen, and offline notification decode                  │
│ responder/    read-only request handling and simulator sources               │
│ security/     SecurityModel protocol · CommunityModel · UsmModel (v3 USM)    │
│ session.py    shared UdpClient + Dispatcher + Lock + MibBundle               │
│ transport/    UDP client/server, request matching, retries                   │
│ wire/         BER / ASN.1 / SNMPv1, v2c and v3 message + PDU codec           │
│ mib/          optional bundle loading, registry, rendering                   │
└──────────────────────────────────────────────────────────────────────────────┘
```

The CLI is intentionally thin. It does not define a second architecture.

---

## 2. Package structure

```text
trishul_snmp/
├── __init__.py          ← public package surface + dynamic version
├── __main__.py          ← `python -m trishul_snmp`
├── py.typed             ← PEP 561 typing marker
├── _runtime.py          ← shared target normalization and response shaping
├── errors.py            ← exception hierarchy (incl. AuthenticationError, EngineRecoveryReportError)
├── types.py             ← public response and SNMP value models
├── session.py           ← shared UdpClient + Dispatcher + Lock + MibBundle + engine recovery
                                                                               │
├── security/
│   ├── model.py         ← SecurityModel protocol (structural)
│   ├── community.py     ← CommunityModel for SNMPv1 and SNMPv2c
│   ├── usm_crypto.py    ← unified _AuthSpec table, HMAC auth, AES-CFB / 3DES-EDE ciphers
│   ├── usm_keys.py      ← RFC 3414 / Blumenthal / Reeder KDFs + bounded LRU key cache
│   └── usm.py           ← UsmModel, UsmUser, UsmLocalEngine, discovery & timeliness
                                                                               │
├── wire/
│   ├── ber.py           ← BER primitives
│   ├── asn1.py          ← ASN.1 value encoding/decoding helpers
│   ├── message.py       ← SNMPv1 and SNMPv2c message encode/decode
│   ├── v3message.py     ← SNMPv3 outer message + ScopedPDU + USM params codec
│   └── pdu.py           ← PDU models (incl. SET, REPORT, v1 TRAP) and PDU encode/decode
                                                                               │
├── transport/
│   ├── pool.py          ← shared IPv4/IPv6 transport, target resolution and pending pool requests
│   ├── _timeout.py      ← request-expiry callback
│   ├── udp.py           ← DatagramProtocol UdpClient and bounded-queue UdpServer
│   └── dispatcher.py    ← request ids, multiplexed pending futures, timeout/retry
                                                                               │
├── manager/
│   ├── pool.py          ← SnmpClientPool target operations and per-peer USM state
│   ├── _v1_bulk.py      ← GETNEXT-based v1 bulk emulation shared with the pool
│   ├── client.py        ← SnmpManager base · V1Manager · V2cManager · V3Manager (GET/NEXT/BULK/SET/walk)
│   ├── operations.py    ← target normalization and response shaping
│   └── walk.py          ← subtree walk stop rules, WalkError, and streaming iter_walk_subtree
                                                                               │
├── notify/
│   ├── client.py        ← SnmpNotifier base · V1Notifier · V2cNotifier · V3Notifier
│   ├── listener.py      ← V2c/V3 notification listener public receive APIs
│   ├── v3.py            ← listener-side v3 decode/report/response helpers and replay guard
│   ├── events.py        ← notification event model + live/offline decode (v1/v2c/v3)
│   └── __init__.py      ← notification package export
                                                                               │
├── responder/
│   ├── server.py        ← V2cResponder public API
│   ├── sources.py       ← in-memory and callback-backed data sources
│   ├── rules.py         ← simulation rules for dynamic OID values
│   └── __init__.py      ← responder package export
                                                                               │
├── mib/
│   ├── loader.py        ← bundle file/directory loading
│   ├── bundle.py        ← public MibBundle abstraction
│   ├── schema.py        ← JSON schema normalization and OID parsing helpers
│   ├── registry.py      ← arc-trie OID lookup, symbol registry, cached reverse enum maps
│   ├── models.py        ← normalized compiled-JSON records
│   └── render.py        ← single-pass varbind enrichment, DISPLAY-HINT, BITS & enum rendering
                                                                               │
└── cli/
    ├── main.py          ← argument parser and command handlers
    ├── args.py          ← argparse option builders and network/version validators
    ├── security.py      ← CLI security dataclasses, flag validation, secret resolution
    ├── values.py        ← OID=TYPE:VALUE and hex payload parsing
    ├── common.py        ← backward-compatible re-export facade
    └── output.py        ← manager and notification text/JSON rendering
```

---

## 3. Layer responsibilities

### 3.1 `wire/`

Pure protocol codec. Responsibilities:

- BER primitives
- ASN.1 value encoding/decoding
- SNMPv1, SNMPv2c and SNMPv3 message and PDU encode/decode
- SNMPv3 outer message framing, ScopedPDU, and USM security parameters codec (`v3message.py`)

Non-responsibilities:

- no UDP socket handling
- no retry/timeout logic
- no bundle translation or enrichment
- no cryptography (`security/` owns auth/priv)

### 3.1a `security/`

Security model abstraction. Responsibilities:

- `SecurityModel` structural protocol: `wrap_pdu(pdu) -> bytes`, `unwrap_message(data) -> Pdu | None`
- `CommunityModel`: SNMPv1/v2c community string wrapping/matching
- `UsmModel`: SNMPv3 USM — RFC 3414 key derivation, HMAC auth, AES-128/192/256-CFB and 3DES-EDE privacy, engine discovery, and sender-authoritative trap handling
- `UsmUser`: immutable credential dataclass (username, auth protocol/key, priv protocol/key)
- `UsmLocalEngine`: explicit sender-authoritative engine state for SNMPv3 traps

`UsmModel` imports `cryptography` lazily inside privacy methods only; the class is always
importable without the `[v3]` extra, and base install still covers `noAuthNoPriv` plus
`authNoPriv`.

### 3.2 `transport/`

Owns request/response transport behavior:

- Standalone managers/notifiers: one bound, **unconnected** UDP client for the resolved destination. A short-lived route probe uses `connect()`; the data socket uses `sendto()`. The dispatcher correlates received responses with pending requests.
- Pooled managers: a shared unconnected IPv4 socket and an IPv6 socket opened on demand; pending requests from different targets share the family socket. Socket count does not bound request concurrency.
- bound UDP server behavior for listener/responder flows
- timeout and retry handling for request/response paths
- request-id matching in dispatcher-managed flows

### 3.3 `manager/`

Owns the public runtime behavior:

- normalize numeric or symbolic targets to numeric OIDs
- construct request varbinds
- issue GET / GETNEXT / GETBULK / SET requests
- implement batch (`walk` / `bulkwalk`) and streaming (`iter_walk` / `iter_bulkwalk`) subtree walk logic and stop rules
- shape public `Response` and `VarBind` models

### 3.4 `notify/`

Owns notification-specific runtime behavior:

- normalize numeric or symbolic notification OIDs
- normalize explicit varbind OIDs for outbound notifications
- auto-populate `sysUpTime.0` and `snmpTrapOID.0`
- send traps as fire-and-forget
- send informs and wait for matching responses
- receive trap and inform PDUs as structured events
- decode BER-encoded trap/inform messages offline into the same public event model
- auto-acknowledge informs on the listener path
- apply optional community allowlists on the v2c listener path
- authenticate/decrypt inbound SNMPv3 notifications for one configured USM user
- reply to v3 discovery probes and inform requests using explicit local authoritative engine state
- map notification member metadata to received varbinds when a bundle is present

### 3.5 `responder/`

Owns the narrow read-only simulator behavior:

- receive `GET`, `GET_NEXT`, and `GET_BULK` over UDP
- resolve exact and next lexicographic objects from a pluggable source
- synthesize `noSuchObject` and `endOfMibView` where appropriate
- keep source interfaces small enough for fixtures and callback-backed simulation
- simulation rules (`CounterRule`, `RandomNumericRule`, `UptimeRule`, `TimestampRule`) generate dynamic values on each lookup without application-side callbacks
- `InMemoryObjectSource.from_bundle()` populates a source from compiled JSON metadata with sensible defaults

### 3.6 `mib/`

Owns optional symbolic services:

- load a single compiled module JSON file or bundle directory
- validate module JSON and optional sidecars
- resolve `MODULE::symbol` input
- reverse-lookup numeric OIDs for enrichment
- render display names and values
- `MibBundle.iter_objects()`, `iter_notifications()`, and `search()` provide in-memory iteration and substring search over loaded nodes

### 3.7 `cli/`

Owns command-line UX only:

- parse arguments
- validate v2c/v3 security option combinations before network I/O
- load the optional bundle
- call the same Python API as library users
- render text or JSON output
- current live-command protocol coverage includes SNMPv1, SNMPv2c, plus SNMPv3 manager, outbound notification send, inbound notification listen, and offline decode

---

## 4. End-to-end call flows

### 4.1 Numeric GET with no bundle

1. Caller invokes `await manager.get("1.3.6.1.2.1.1.3.0")`.
2. `normalize_targets()` parses the numeric OID.
3. `build_request_varbinds()` creates NULL placeholder varbinds.
4. `RequestDispatcher.send_pdu()` assigns a request id, encodes the SNMP message, and sends it over UDP.
5. The live UDP datagram callback passes the reply to the dispatcher, which unwraps it with the selected security model and completes the matching pending request. A timed-out attempt follows the request's retry policy.
6. `response_from_pdu()` builds the public `Response`.
7. With no bundle loaded, enrichment is effectively pass-through.

This flow is shown with `V2cManager`. `V3Manager` follows the same request path after
`SnmpSession.open()` performs engine discovery and `UsmModel` wraps/unwraps the PDU.

### 4.2 Symbolic GET with a bundle

1. Caller loads a bundle once via `load_bundle(path)`.
2. `normalize_targets()` resolves `MODULE::symbol` input through `MibBundle.resolve()`.
3. Network I/O remains numeric only.
4. After response decode, `enrich_varbinds()` uses bundle lookup and render helpers to populate `display_name` and `display_value`.

### 4.3 Walk / bulkwalk

1. `walk()` resolves the root once at the API boundary.
2. `iter_walk_subtree()` iterates via GETNEXT or GETBULK.
3. A duplicate at the cursor is skipped, not an immediate stop. An empty or non-progressing reply, a backward OID, leaving the subtree, or an end marker terminates the walk.
4. The final result is a tuple of `VarBind` objects, optionally enriched by the bundle.

### 4.4 Offline translation

1. `load_bundle()` builds a `MibRegistry` from compiled JSON artifacts.
2. `bundle.translate()`, `bundle.resolve()`, and `bundle.lookup()` operate with no network I/O.
3. A single module JSON file is sufficient for narrow translation use cases.

### 4.5 Outbound trap/inform send

1. Caller invokes `await V2cNotifier.send_trap(...)`, `await V2cNotifier.send_inform(...)`, `await V3Notifier.send_trap(...)`, or `await V3Notifier.send_inform(...)`.
2. Numeric or symbolic notification OIDs are normalized at the API edge.
3. `sysUpTime.0` and `snmpTrapOID.0` are inserted first unless explicitly provided.
4. The notification PDU is encoded and sent over UDP.
5. Trap send stops after send; inform send waits for a matching `RESPONSE` PDU.
6. `V3Notifier.send_inform()` uses peer-discovered receiver engine state. `V3Notifier.send_trap()` requires explicit `UsmLocalEngine` so the outbound message carries the sender's own authoritative engine state and does not depend on peer discovery during `open()`.

### 4.6 Inbound trap/inform receive

1. Caller opens `V2cNotificationListener(...)` or `V3NotificationListener(...)`.
2. `UdpServer` binds the requested host and port.
3. The listener receives inbound datagrams and decodes SNMP messages.
4. For v2c, non-notification PDUs and filtered communities are ignored.
5. For v3, discovery probes are answered with REPORTs and malformed/wrong-user/auth-failed datagrams are dropped, counted (`dropped`/`drop_counts`), rate-limit-logged, and surfaced through the listener's `on_error` callback.
6. Informs are acknowledged automatically with a matching `RESPONSE` PDU.
7. The listener returns a `NotificationEvent` carrying source address, PDU kind, decoded varbinds, notification metadata, and additive v3 security metadata when present.

### 4.7 Offline trap/inform decode

1. Omit `user` in `decode_notification(raw_bytes, bundle=...)` for v1/v2c community messages. Supply `user=UsmUser(...)` for strict v3 USM decode.
2. The community path reads the wire version: v1 Trap-PDUs carry their own enterprise, trap code and timestamp; v2c traps and informs carry notification metadata in varbinds.
3. The low-level decode builds the public `NotificationEvent`.
4. An optional bundle resolves the notification OID and declared member bindings. The OID comes from the v1 Trap-PDU header or the v2c/v3 `snmpTrapOID.0` value.
5. No UDP transport or dispatcher code is involved.

### 4.8 Read-only responder flow

1. Caller configures `V2cResponder` with an in-memory or callback-backed source.
2. `UdpServer` binds the requested host and port.
3. The responder receives inbound SNMPv2c messages and filters by community.
4. `GET`, `GET_NEXT`, and `GET_BULK` are answered from the configured source using lexicographic OID ordering.
5. A known object with a missing instance yields `noSuchInstance`; an unknown object yields `noSuchObject`. Next/bulk exhaustion yields `endOfMibView`. SET is rejected, not applied.
   The built-in responder accepts **SNMPv2c only**; v1 and v3 support in the manager is independent of responder support.
6. The responder sends a matching `RESPONSE` PDU back to the request source address.

---

## 5. Bundle boundary

The runtime/compiler split is a deliberate architectural boundary:

- `tsnmp` does not import `trishul-smi` at runtime
- a single module JSON file must be enough for core enrichment use cases
- `manifest.json` and `oid_index.json` are optional accelerators, not correctness requirements
- module JSON is the source of truth
- public generic third-party schema normalization is not part of `v0.1`

This keeps deployment simple and lets callers supply only the compiled JSON they
actually need.

---

## 6. Scope guardrails

The current main-branch scope is still intentionally narrower than a full SNMP
stack:

- SNMPv1 (community), SNMPv2c, and SNMPv3 USM (noAuthNoPriv, authNoPriv, authPriv AES-128/192/256 and 3DES-EDE)
- async-first package API first, CLI second
- manager operations plus notification send/receive and narrow read-only response
- live CLI coverage for SNMPv1, SNMPv2c, plus SNMPv3 manager, notifier, listener, and offline decode paths
- not attempting a full `pysnmp` replacement

Raw MIB ingestion, compiler workflows, writable responder support, and full
agent framework support remain outside the current implemented architecture.
