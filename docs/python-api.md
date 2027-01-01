# Python API

Import `trishul_snmp` directly for runtime use. The CLI is a thin wrapper over the
same package surface.

---

## Main entry points

| Symbol | Kind | Purpose |
|---|---|---|
| `V1Manager` | class | Async SNMPv1 manager client |
| `V2cManager` | class | Async SNMPv2c manager client |
| `V3Manager` | class | Async SNMPv3 USM manager client |
| `SnmpClientPool` | class | Shared-socket (`O(1)` FD) async pool for multi-host v1/v2c/v3 polling |
| `V1Notifier` | class | Async SNMPv1 trap sender |
| `V2cNotifier` | class | Async SNMPv2c trap and inform sender |
| `V3Notifier` | class | Async SNMPv3 USM notifier; informs use peer discovery, traps require `UsmLocalEngine` |
| `V2cNotificationListener` | class | Async listener for SNMPv1 traps and SNMPv2c traps/informs |
| `V3NotificationListener` | class | Async SNMPv3 USM notification listener for one configured user |
| `V2cResponder` | class | Async SNMPv2c read-only responder for simulator-style use |
| `decode_notification(data, *, bundle=None, source_address=None, user=None)` | function | Offline decode for BER-encoded v1 traps, v2c traps/informs, or strict SNMPv3 USM notifications |
| `load_bundle(path, *, lazy=False)` | function | Load a compiled module JSON file or bundle directory (optional demand-loading when `lazy=True`) |
| `MibBundle` | class | Bundle translation and enrichment handle |
| `InMemoryObjectSource` | class | Mutable in-memory responder object source; accepts static values and simulation rules |
| `CallbackObjectSource` | class | Callback-backed responder object source |
| `SimulationRule` | protocol | Protocol for dynamic OID value rules |
| `CounterRule` | class | Monotonically-increasing counter rule |
| `RandomNumericRule` | class | Random integer in a range, re-sampled on each read |
| `UptimeRule` | class | Auto-incrementing timeticks (centiseconds) since construction |
| `TimestampRule` | class | Current Unix epoch time as a scalar value |
| `SnmpManager` | class | Base async SNMP manager (`V1Manager`, `V2cManager`, `V3Manager`) |
| `UdpServer` | class | Async bound UDP datagram server used by listeners and responders |
| `Response` | dataclass | Result for `get`, `get_next`, `get_bulk`, and `set` |
| `WalkError` | exception | Raised when a walk/streaming walk aborts on a nonzero agent error status |
| `VarBind` | class | OID/value pair plus optional enrichment fields |
| `NotificationEvent` | dataclass | Structured inbound notification event |
| `NotificationMemberBinding` | dataclass | Declared notification member paired with the received varbind |

SNMPv3 USM types (base install covers `noAuthNoPriv` and `authNoPriv`; add
`pip install "trishul-snmp[v3]"` for SNMPv3 privacy (authPriv)):

- `UsmUser`
- `UsmLocalEngine`
- `AuthProtocol`
- `PrivProtocol`
- `UsmModel`

Important public enums and value models:

- `ErrorStatus`
- `DropReason`
- `IntegerValue`
- `OctetStringValue`
- `ObjectIdentifierValue`
- `TimeTicksValue`
- `Counter32Value`
- `Counter64Value`
- `Gauge32Value`
- `IpAddressValue`
- `NoSuchObjectValue`
- `NoSuchInstanceValue`
- `EndOfMibViewValue`
- `NodeValueMetadata` — dataclass returned by `MibBundle.lookup_metadata()`: ordered `enums` (label→number), `units`, and `syntax`

---

## `SnmpClientPool`

Shared-socket async client pool for polling large fleets over `O(1)` UDP file
descriptors (one shared IPv4 socket, plus one lazy IPv6 socket if an IPv6 target
is polled). Supports SNMPv1, SNMPv2c (`community`), and SNMPv3 (`user: UsmUser`
with per-`(host, port, username, context_name)` `UsmModel` caching, a shared
bounded LRU `Ku` cache across all pooled `UsmModel` instances (#62) cleared on
`close()`, automatic engine discovery, and epoch-based `usmStatsNotInTimeWindows`
recovery). Use `async with` to give these sockets and caches a clear lifetime. Inspect `pool.is_open` or `pool.socket_count` to check that a pool is being reused; neither measures outstanding requests.

```python
import asyncio
from trishul_snmp import SnmpClientPool, UsmUser, AuthProtocol, PrivProtocol

async def poll_fleet() -> None:
    user = UsmUser(
        username="netops",
        auth_protocol=AuthProtocol.SHA256,
        auth_key=b"authpass123",
        priv_protocol=PrivProtocol.AES128,
        priv_key=b"privpass123",
    )
    async with SnmpClientPool(timeout=2.0, retries=1, rcvbuf=1_048_576) as pool:
        r1, r2 = await asyncio.gather(
            pool.get("10.0.0.10", "1.3.6.1.2.1.1.1.0", community="public"),
            pool.get("10.0.0.20", "1.3.6.1.2.1.1.1.0", user=user),
        )
        rows = await pool.bulkwalk("10.0.0.10", "1.3.6.1.2.1.2.2.1.2", community="public")
```

The pool takes the host first: `get`, `get_next`, and `get_bulk` then take one or more OID targets; walks take one root; `set` takes typed `(target, value)` pairs. Use **either** `community=...` (v2c by default, `version=1` for v1) **or** `user=...` for v3. See [pool settings](configuration.md#snmpclientpool-defaults-vs-per-request-settings).

---

## `V2cManager`

```python
from trishul_snmp import V2cManager

manager = V2cManager(
    host="10.0.0.10",
    community="public",
    port=161,
    timeout=2.0,
    retries=1,
    bundle=None,
    max_datagram_size=65535,
)
```

### Constructor fields

| Field | Type | Default | Description |
|---|---|---|---|
| `host` | `str` | required | Target hostname or IP address |
| `community` | `str` | required | SNMPv2c community string |
| `port` | `int` | `161` | Target UDP port |
| `timeout` | `float` | `2.0` | Per-request timeout in seconds |
| `retries` | `int` | `1` | Retry count after the first attempt |
| `bundle` | `MibBundle \| None` | `None` | Optional bundle for symbolic resolution and enrichment |
| `max_datagram_size` | `int` | `65535` | Maximum datagram size for UDP receive |

### Lifecycle

Use it as an async context manager:

```python
async with V2cManager(host="10.0.0.10", community="public") as manager:
    ...
```

Or manage transport explicitly:

```python
manager = V2cManager(host="10.0.0.10", community="public")
await manager.open()
try:
    ...
finally:
    await manager.close()
```

---

## `V1Manager`

```python
from trishul_snmp import V1Manager

manager = V1Manager(
    host="10.0.0.10",
    community="public",
    port=161,
    timeout=2.0,
    retries=1,
    bundle=None,
    max_datagram_size=65535,
)
```

Constructor fields and lifecycle are identical to `V2cManager` (`host`,
`community`, `port`, `timeout`, `retries`, `bundle`, `max_datagram_size`).

SNMPv1 has no GETBULK PDU (RFC 1157), so the bulk operations downgrade
transparently to GETNEXT loops:

- `get_bulk()` chains GETNEXT requests mirroring GETBULK semantics: each of the
  first `non_repeaters` targets yields a single successor and every remaining
  target yields up to `max_repetitions` successors
- If one repeater reaches the end of the MIB, other columns continue. On an
  agent error, the response retains the varbinds collected so far. A valid error
  index maps back to the original one-based target position, even after a column
  drops out or a batch is retried one target at a time. Zero or an out-of-range
  index becomes zero: no target is identified. The response uses the last
  GETNEXT request ID, or zero if no request was issued. This also applies to
  `SnmpClientPool.get_bulk(..., version=1)`.
- `bulkwalk()` and `walk()` always use the GETNEXT machinery; the `bulk` and
  `max_repetitions` arguments are accepted for interface compatibility with
  `V2cManager` but ignored

`get()` and `get_next()` behave exactly like `V2cManager`.

---

## `V3Manager`

Base install covers `noAuthNoPriv` and `authNoPriv`. Add
`pip install "trishul-snmp[v3]"` for SNMPv3 privacy (authPriv).

```python
from trishul_snmp import V3Manager, UsmUser, AuthProtocol, PrivProtocol

user = UsmUser(
    username="myuser",
    auth_protocol=AuthProtocol.SHA1,
    auth_key=b"my-auth-passphrase",
    priv_protocol=PrivProtocol.AES128,
    priv_key=b"my-priv-passphrase",
)

async with V3Manager(host="10.0.0.10", user=user) as manager:
    response = await manager.get("1.3.6.1.2.1.1.3.0")
```

### Constructor fields

| Field | Type | Default | Description |
|---|---|---|---|
| `host` | `str` | required | Target hostname or IP address |
| `user` | `UsmUser` | required | USM credentials |
| `port` | `int` | `161` | Target UDP port |
| `timeout` | `float` | `2.0` | Per-request timeout in seconds |
| `retries` | `int` | `1` | Retry count after the first attempt |
| `bundle` | `MibBundle \| None` | `None` | Optional bundle for symbolic resolution and enrichment |
| `max_datagram_size` | `int` | `65535` | Maximum datagram size for UDP receive |
| `context_name` | `bytes` | `b""` | SNMPv3 context name |

`V3Manager.open()` runs RFC 3414 engine discovery automatically before the first request.
All manager operations (`get`, `get_next`, `get_bulk`, `set`, `walk`, `bulkwalk`) are identical
to `V2cManager`.

### `UsmUser` fields

| Field | Type | Default | Description |
|---|---|---|---|
| `username` | `str` | required | USM security name |
| `auth_protocol` | `AuthProtocol` | `AuthProtocol.NONE` | HMAC algorithm |
| `auth_key` | `bytes` | `b""` | Auth passphrase (or pre-localized key if `auth_key_localized=True`) |
| `auth_key_localized` | `bool` | `False` | Skip RFC 3414 key derivation and use `auth_key` bytes directly |
| `priv_protocol` | `PrivProtocol` | `PrivProtocol.NONE` | Privacy algorithm |
| `priv_key` | `bytes` | `b""` | Priv passphrase |

Validation notes:

- a non-`NONE` `auth_protocol` or `priv_protocol` with empty/missing key material raises `ProtocolError` at `UsmUser` construction
- a localized auth key (`auth_key_localized=True`) must be exactly the protocol's digest length: MD5 16, SHA-1 20, SHA-224 28, SHA-256 32, SHA-384 48, SHA-512 64 octets

`AuthProtocol` values: `NONE`, `MD5`, `SHA1`, `SHA224`, `SHA256`, `SHA384`, `SHA512` (RFC 7860 SHA-2 family)

`PrivProtocol` values: `NONE`, `DES`, `AES128`, `AES192`, `AES256`, `THREEDES_EDE` (`DES` raises `ProtocolError` at runtime; the enum value is retained for wire identification)

---

## Operations

| Method | Returns | Notes |
|---|---|---|
| `get(*targets)` | `Response` | SNMP GET |
| `get_next(*targets)` | `Response` | SNMP GETNEXT |
| `get_bulk(*targets, non_repeaters=0, max_repetitions=10)` | `Response` | SNMP GETBULK |
| `set(*varbinds)` | `Response` | SNMP SET with `(target, SnmpValueType)` pairs (v1, v2c, v3) |
| `walk(root, bulk=True, max_repetitions=10)` | `tuple[VarBind, ...]` | Subtree walk using GETBULK by default |
| `bulkwalk(root, max_repetitions=10)` | `tuple[VarBind, ...]` | Explicit GETBULK subtree walk |
| `iter_walk(root, bulk=True, max_repetitions=10)` | `AsyncIterator[VarBind]` | Streaming subtree walk yielding varbinds incrementally |
| `iter_bulkwalk(root, max_repetitions=10)` | `AsyncIterator[VarBind]` | Streaming GETBULK subtree walk (downgrades to GETNEXT on v1) |

Examples:

```python
response = await manager.get("1.3.6.1.2.1.1.3.0")
response = await manager.get("IF-MIB::ifDescr.1", "IF-MIB::ifIndex.1")
response = await manager.get_next("1.3.6.1.2.1.2.2")
response = await manager.get_bulk("IF-MIB::ifTable", non_repeaters=0, max_repetitions=10)
response = await manager.set(("SNMPv2-MIB::sysName.0", OctetStringValue(b"core-rtr-1")))
rows = await manager.walk("IF-MIB::ifTable")
rows = await manager.walk("IF-MIB::ifTable", bulk=False)
rows = await manager.bulkwalk("IF-MIB::ifTable", max_repetitions=10)
async for varbind in manager.iter_bulkwalk("IF-MIB::ifTable", max_repetitions=20):
    print(varbind.display_name, "=", varbind.display_value)
```

Subtree walks yield only forward OIDs within the requested subtree. Duplicate
OIDs at the current cursor are skipped. An empty reply, an end-of-MIB marker,
an OID outside the subtree, a backward OID, or a whole reply with no progress
ends the walk. SNMPv1 `noSuchName` is normal termination; other nonzero agent
error statuses raise `WalkError` with the agent's status and index. Standalone
and pooled walks follow the same rules. The original prefix, strict `<` and
`==` duplicate checks are retained for custom `SecurityModel` responses;
OID tuple subclasses do not need to support additional `<=` or `>=`
comparisons.

`trishul-snmp` ships PEP 561 `py.typed` metadata for strict type checkers and applies RFC 2579 `DISPLAY-HINT` formatting (integer and octet-string textual conventions) automatically during bundle enrichment.

---

## Input rules

All manager operations accept:

- numeric OID text such as `1.3.6.1.2.1.1.3.0`
- numeric OID sequences such as `(1, 3, 6, 1, 2, 1, 1, 3, 0)`
- symbolic targets such as `IF-MIB::ifDescr.1` only when a bundle is loaded

If symbolic input is used with no bundle loaded, `UnknownSymbolError` is raised.

---

## Response model

`get`, `get_next`, `get_bulk`, and `set` return a `Response`. For emulated v1 bulk,
see the [request ID and error index rules](#v1manager).

| Field | Description |
|---|---|
| `request_id` | SNMP request identifier used for the exchange |
| `error_status` | `ErrorStatus` enum describing agent-side request status |
| `error_index` | Agent-provided index into the request varbind list |
| `varbinds` | Tuple of decoded `VarBind` objects |

Each `VarBind` exposes:

| Field | Description |
|---|---|
| `oid` | Numeric OID tuple |
| `oid_str` | Dotted-string OID |
| `value` | Raw typed SNMP value object |
| `value_type` | Stable type label for display and JSON output |
| `match` | Optional bundle lookup match |
| `display_name` | Optional symbolic name derived from the bundle |
| `display_value` | Rendered value string with optional bundle-aware formatting |
| `enum_label` | Optional label when an INTEGER value matches the object's enum map; BITS labels appear in `display_value` |
| `units` | Optional UNITS clause declared by the owning object |

The raw typed value is always preserved. Enrichment only affects the additional
display fields, and is automatic when the loaded bundle carries the metadata:
INTEGER values whose enum matches render `up(1)`-style display values with
`enum_label` set, BITS octet strings render their set bits as space-joined
`label(bit)` entries, and `units` carries the object's UNITS clause. Output
stays byte-identical when the bundle has no metadata, and older bundles whose
`constraints` still carry enum data render the same way.

---

## Bundle helpers

Use `load_bundle(path, lazy=True)` to defer reading module files in a directory
with both sidecars. Qualified names, imported types and filtered queries use
the module names in the files. A stale manifest label or an unknown module
can require scanning the remaining files. See [bundle discovery](bundles.md#directory-discovery-rules)
for the lookup rules and [file-read counts for the corrected candidate](benchmarks-0.7.4-corrected.md#corrected-full-study-results-and-limitations).

```python
from trishul_snmp import load_bundle

bundle = load_bundle("./mibs-json")

print(bundle.translate("IF-MIB::ifDescr.7"))
print(bundle.translate("1.3.6.1.2.1.2.2.1.2.7"))
print(bundle.resolve("IF-MIB::ifDescr.7"))
print(bundle.lookup("1.3.6.1.2.1.2.2.1.2.7"))

metadata = bundle.lookup_metadata("1.3.6.1.2.1.2.2.1.8.1")
print(metadata.enums)  # {"up": 1, "down": 2, "testing": 3}
print(metadata.units)  # None — ifOperStatus declares no UNITS clause
```

Main bundle methods:

- `translate()`
- `resolve()`
- `lookup()`
- `display_match(match)` / `display_symbolic_from_match(match)` — normalize scalar instance display; a match from another bundle may require discovering an unindexed scalar parent in this bundle
- `lookup_metadata(oid)` — `NodeValueMetadata | None`: value-rendering metadata (`enums`, `units`, `syntax`) for the object owning `oid`, or `None` when nothing matches
- `resolve_node()`
- `resolve_type()`
- `modules`
- `iter_objects(*, module=None, type_filter=None)` — iterate over object nodes
- `iter_notifications(*, module=None)` — iterate over notification nodes
- `search(query, *, module=None, type_filter=None, limit=100)` — case-insensitive substring search over node names and descriptions

---

## Error model

Bundle and translation errors:

- `BundleError`
- `BundleValidationError`
- `TranslationError`
- `UnknownSymbolError`
- `UnknownOidError`
- `InvalidOidError`

Runtime and protocol errors:

- `TransportError`
- `RequestTimeoutError`
- `EngineRecoveryReportError` (raised when a `usmStatsNotInTimeWindows` REPORT arrives for an in-flight SNMPv3 request; the manager and `send_inform()` retry the request once automatically after adopting the peer's authoritative engine state)
- `ProtocolError`
- `AuthenticationError` (subclass of `ProtocolError`; raised on USM HMAC verification failure)

---

## Notes

- The runtime core stays numeric internally.
- Bundle-backed translation happens at the API edge before send.
- Bundle-backed enrichment happens after receive.
- `tsnmp` does not require `trishul-smi` to be installed at runtime.

---

## `V2cNotifier`

```python
from trishul_snmp import V2cNotifier

notifier = V2cNotifier(
    host="10.0.0.20",
    community="public",
    port=162,
    timeout=2.0,
    retries=1,
    bundle=None,
    max_datagram_size=65535,
)
```

Use it as an async context manager just like `V2cManager`.

Available methods:

| Method | Returns | Notes |
|---|---|---|
| `send_trap(notification, *, varbinds=(), uptime=0)` | `int` | Fire-and-forget SNMPv2c trap send; returns the assigned request id |
| `send_inform(notification, *, varbinds=(), uptime=0)` | `Response` | Sends an SNMPv2c inform and waits for the matching response |

Input rules:

- `notification` accepts numeric OIDs or `MODULE::symbol` when a bundle is loaded
- `varbinds` accepts `(target, value)` pairs where `target` is numeric or symbolic
- `sysUpTime.0` and `snmpTrapOID.0` are auto-populated if not provided explicitly

Example:

```python
from trishul_snmp import IntegerValue, V2cNotifier, load_bundle

bundle = load_bundle("./mibs-json")

async with V2cNotifier(host="10.0.0.20", community="public", bundle=bundle) as notifier:
    await notifier.send_trap(
        "IF-MIB::linkDown",
        varbinds=[("IF-MIB::ifIndex.7", IntegerValue(7))],
        uptime=123,
    )
```

---

## `V1Notifier`

```python
from trishul_snmp import V1Notifier

notifier = V1Notifier(
    host="10.0.0.20",
    community="public",
    port=162,
    timeout=2.0,
    retries=1,
    bundle=None,
    max_datagram_size=65535,
)
```

Constructor fields are identical to `V2cNotifier`.

SNMPv1 traps identify themselves through the Trap-PDU's enterprise, agent
address, generic-trap, specific-trap, and timestamp fields rather than a
`snmpTrapOID` varbind, so `send_trap()` has a distinct signature:

| Parameter | Type | Default | Description |
|---|---|---|---|
| `enterprise` | `str \| Sequence[int]` | required | Enterprise OID of the Trap-PDU |
| `agent_addr` | `str` | `"0.0.0.0"` | Originating agent address in canonical dotted-decimal IPv4 form (four ASCII decimal octets, no leading zeros) |
| `generic_trap` | `int` | `6` | Generic trap code (0-6); `6` is `enterpriseSpecific` |
| `specific_trap` | `int` | `0` | Specific trap code, used with generic trap 6 |
| `timestamp` | `int` | `0` | Trap timestamp in centiseconds |
| `varbinds` | sequence | `()` | Payload varbinds in `(target, value)` form |

`send_trap()` returns the supplied trap timestamp (`int`), not a request ID.
SNMPv1 Trap-PDUs carry no request ID; neither `sysUpTime.0` nor
`snmpTrapOID.0` is added automatically. An explicit `sysUpTime.0` is just a
payload varbind and does not change the header timestamp or returned value.

`send_inform()` always raises `ProtocolError`: SNMPv1 has no inform concept.

---

## `V3Notifier`

Base install covers `noAuthNoPriv` and `authNoPriv`. Add
`pip install "trishul-snmp[v3]"` for SNMPv3 privacy (authPriv).

Constructor fields are identical to `V2cNotifier` except `community` is replaced by
`user: UsmUser`, and SNMPv3 adds `context_name: bytes = b""` plus
`local_engine: UsmLocalEngine | None = None`.

`send_inform()` is fully supported. Informs are confirmed-class PDUs that require the
receiver's engine parameters; `V3Notifier` discovers those lazily on first use.

`send_trap()` is also supported, but only when `local_engine` is configured. SNMPv3 traps are
unconfirmed PDUs that must carry the sender's own authoritative engine state (RFC 3412 §7.1.9),
so the caller must supply it explicitly.

### `UsmLocalEngine` fields

| Field | Type | Description |
|---|---|---|
| `engine_id` | `bytes` | Sender authoritative engine-id |
| `engine_boots` | `int` | Sender authoritative `engineBoots` |
| `engine_time` | `int` | Sender authoritative `engineTime` |

Example:

```python
from trishul_snmp import UsmLocalEngine, UsmUser, V3Notifier

user = UsmUser(username="notify")
local_engine = UsmLocalEngine(
    engine_id=bytes.fromhex("8000010203"),
    engine_boots=7,
    engine_time=99,
)

async with V3Notifier(host="10.0.0.20", user=user, local_engine=local_engine) as notifier:
    await notifier.send_trap("1.3.6.1.6.3.1.1.5.3")
```

---

## `V2cNotificationListener`

```python
from trishul_snmp import V2cNotificationListener

listener = V2cNotificationListener(
    host="0.0.0.0",
    port=162,
    communities=["public"],
    bundle=None,
)
```

Use it as an async context manager, then either call `receive()` directly or
iterate over it asynchronously.

Available methods and properties:

| Symbol | Returns | Notes |
|---|---|---|
| `receive()` | `NotificationEvent` | Waits for the next matching trap or inform |
| `local_address` | `SocketAddress \| None` | Bound local address once the listener is open |
| `dropped` | `int` | Datagrams rejected by the listener after dequeue |
| `drop_counts` | `Mapping[DropReason, int]` | Breakdown of `dropped` by reason |
| `udp_queue_drops` | `int` | Datagrams discarded because the UDP receive queue was full (0.7.4 checkout only; not in published 0.7.3) |
| `__aiter__()` | async iterator | Async iterator-first consumption model |

Behavior:

- trap PDUs are surfaced as events
- inform PDUs are acknowledged automatically before the event is returned
- `communities=None` accepts any community string
- `communities=[...]` acts as an allowlist; the same allowlist gates SNMPv1
  traps and SNMPv2c traps/informs

Observability:

- `dropped` and `drop_counts` count only datagrams the listener dequeued and then
  rejected during decoding or filtering
- **Unreleased 0.7.4:** `udp_queue_drops` counts each datagram discarded by the full application-level
  UDP queue before decoding. These drops do not increment `dropped` or
  `drop_counts` or invoke `on_error`. The count persists across close and reopen
  of the same listener; it does not measure packet loss in the kernel or network.
  Published 0.7.3 does not expose this listener property. Its `dropped` and
  `drop_counts` still count listener rejections, not receive-queue overflow.
- `DropReason` values: `UNDECODABLE_BER`, `WRONG_COMMUNITY`, `UNSUPPORTED_VERSION`,
  `WRONG_USER`, `NOT_NOTIFICATION`, `AUTHENTICATION_FAILED`, `ENGINE_BOOTS_REPLAY`,
  `OUTSIDE_TIME_WINDOW`, `DUPLICATE_SALT`
- the optional `on_error` constructor callback is invoked as
  `on_error(reason, source_address, data_prefix)` for each datagram counted in `dropped`
- the optional `clock` constructor param injects the time source used for
  drop-log throttling (defaults to `time.monotonic`)

Example:

```python
from trishul_snmp import V2cNotificationListener

async with V2cNotificationListener(host="127.0.0.1", port=9162, communities=["public"]) as listener:
    event = await listener.receive()
    print(event.pdu_type, event.community, event.source_address)
```

`NotificationEvent` currently exposes:

| Field | Description |
|---|---|
| `request_id` | SNMP request identifier carried by the v2c/v3 trap or inform; `0` for v1 traps (which have no wire request ID) |
| `community` | Source SNMPv1/v2c community string, or `None` for v3 events |
| `source_address` | Remote UDP source address tuple, or `None` for offline decode |
| `pdu_type` | `"trap"` (SNMPv1 Trap-PDU), `"snmpv2-trap"`, or `"inform-request"` |
| `varbinds` | Tuple of decoded `VarBind` objects |
| `notification_oid` | Numeric notification OID derived from the v1 Trap-PDU header, or extracted from `snmpTrapOID.0` when present in v2c/v3 |
| `notification_name` | Bundle-backed symbolic notification name when available |
| `notification_description` | Retained notification description when available |
| `uptime` | Header timestamp for a v1 trap; numeric `sysUpTime.0` value when present in a v2c/v3 event |
| `member_bindings` | Declared notification members paired with received varbinds |

Additional v3 event fields:

| Field | Description |
|---|---|
| `snmp_version` | `"3"` when the event came from SNMPv3 |
| `username` | Decoded USM username |
| `security_level` | `noAuthNoPriv`, `authNoPriv`, or `authPriv` |
| `context_engine_id` | ScopedPDU context engine-id bytes |
| `context_name` | ScopedPDU context name bytes |
| `authoritative_engine_id` | USM authoritative engine-id bytes |
| `authoritative_engine_boots` | USM authoritative `engineBoots` |
| `authoritative_engine_time` | USM authoritative `engineTime` |

Additional v1 event fields (populated only when the source is an SNMPv1 Trap-PDU):

| Field | Description |
|---|---|
| `enterprise` | Numeric enterprise OID of the Trap-PDU |
| `agent_addr` | Trap-PDU agent address |
| `generic_trap` | Trap-PDU generic trap code (0-6) |
| `specific_trap` | Trap-PDU specific trap code |
| `timestamp` | Trap-PDU timestamp in centiseconds |

These v1 fields are also included in `to_dict()` output.

Convenience properties:

- `source_host`
- `source_port`
- `is_inform`
- `declared_members`

Methods:

- `to_dict()` — returns a JSON-safe summary with `source_host` / `source_port` and display strings for varbind and member values. This is not the CLI JSON schema, which also exposes typed varbind values

`NotificationMemberBinding` exposes:

| Field | Description |
|---|---|
| `member` | Retained `MibMemberRef` from the compiled JSON notification metadata |
| `varbind` | Matching decoded `VarBind`, or `None` when no match is available |

Member bindings follow the declaration order in the compiled bundle. Binding
ignores the reserved `sysUpTime.0` and `snmpTrapOID.0` varbinds, but the event retains any such
varbinds in its original payload. For each resolved member, the earliest unused payload
varbind with the member's OID prefix is selected, even when payload order
differs from declaration order. Only unresolved members fall back to their own
payload position if it is still unused. A missing resolved member stays
unmatched; each payload entry is used at most once.

Convenience property:

- `symbolic`

---

## `V3NotificationListener`

```python
from trishul_snmp import V3NotificationListener, UsmLocalEngine, UsmUser

user = UsmUser(username="notify")
local_engine = UsmLocalEngine(
    engine_id=bytes.fromhex("8000010203"),
    engine_boots=7,
    engine_time=99,
)

listener = V3NotificationListener(
    host="0.0.0.0",
    port=162,
    user=user,
    local_engine=local_engine,
    bundle=None,
)
```

`V3NotificationListener` shares the same async context-manager, iterator, and
observability model as `V2cNotificationListener` (`dropped`, `drop_counts`,
`on_error`, `clock`, and, in the unreleased 0.7.4 checkout, `udp_queue_drops`),
but handles one configured USM user, replies to
discovery probes for `V3Notifier.send_inform()`, and automatically acknowledges
inbound informs with matching v3 RESPONSE messages.

Base install covers `noAuthNoPriv` and `authNoPriv` listeners. Add
`pip install "trishul-snmp[v3]"` for SNMPv3 privacy (authPriv) listeners.

---

## Offline notification decode

```python
from trishul_snmp import AuthProtocol, UsmUser, decode_notification, load_bundle

bundle = load_bundle("./mibs-json")
event = decode_notification(raw_bytes, bundle=bundle)

user = UsmUser(
    username="notify",
    auth_protocol=AuthProtocol.SHA256,
    auth_key=b"authpass123",
)
event_v3 = decode_notification(raw_v3_bytes, bundle=bundle, user=user)

print(event.notification_name)
print(event.member_bindings)
```

`decode_notification()` accepts a BER-encoded trap or inform message and returns
the same `NotificationEvent` model used by the live listener API.

Notes:

- omit `user` for SNMPv1 or SNMPv2c offline decode; v1 Trap-PDUs populate their
  `enterprise`, `agent_addr`, `generic_trap`, `specific_trap`, and `timestamp`
  metadata on the returned event
- supply `user=UsmUser(...)` for strict SNMPv3 USM offline decode
- SNMPv3 auth failure raises `AuthenticationError`
- `source_address` is optional because offline payloads may not have transport metadata
- bundle-backed enrichment is optional; numeric decode still works with no bundle

---

## `V2cResponder`

```python
from trishul_snmp import V2cResponder

responder = V2cResponder(
    host="127.0.0.1",
    port=1161,
    communities=["public"],
)
```

`V2cResponder` is a narrow read-only responder meant for tests, demos, and
simulator-style use. It handles `GET`, `GET_NEXT`, and `GET_BULK`. Its Python
`set_object()` seeds the local simulator; it does not enable writes over SNMP.

Constructor fields:

| Field | Type | Default | Description |
|---|---|---|---|
| `host` | `str` | `0.0.0.0` | Listener bind hostname or IP address |
| `port` | `int` | `161` | Listener UDP port |
| `communities` | `Sequence[str] \| None` | `None` | Optional SNMPv2c community allowlist |
| `source` | `ResponderSource \| None` | `None` | Optional custom data source |
| `objects` | iterable | empty | Initial object seed when using the default in-memory source |
| `bundle` | `MibBundle \| None` | `None` | Optional bundle for symbolic object registration in the default in-memory source |
| `max_bulk_repetitions` | `int` | `1000` | Maximum repeater rows assembled per GETBULK request |
| `max_bulk_varbinds` | `int` | `256` | Maximum total varbinds assembled, including non-repeaters |
| `max_response_bytes` | `int` | `4096` | Maximum encoded response size in bytes (`484` to `65507` inclusive) |

Available methods and properties:

| Symbol | Returns | Notes |
|---|---|---|
| `serve(count=0)` | `int` | Serves up to `count` requests, or runs until closed when `count=0` |
| `serve_forever()` | `None` | Infinite serve loop until closed |
| `handle_request()` | `None` | Handles the next supported request |
| `local_address` | `SocketAddress \| None` | Bound local address once open |
| `source` | `ResponderSource` | Active data source object |
| `set_object(...)` | `OID` | Convenience mutator for the default in-memory source only |
| `set_objects(...)` | `tuple[OID, ...]` | Convenience bulk mutator for the default in-memory source only |
| `clear_objects()` | `None` | Clears the default in-memory source only |

Behavior:

- On a `GET` miss, the responder returns `noSuchInstance` if the source recognizes the object prefix, and `noSuchObject` otherwise. A custom source without `has_object_prefix` always returns the latter on a miss.
- GETBULK assembles results within the repetition and varbind limits, then
  truncates trailing varbinds to meet the byte limit; it does not require a
  complete final row. The byte cap does not skip source callbacks or validation
  for assembled rows that will be discarded. See
  [responder limits](configuration.md#v2cresponder-fields).
- `GET_NEXT` and `GET_BULK` return `endOfMibView` at the end of the object set
- `SET` requests are rejected as `notWritable`
- unsupported inbound PDU types are ignored

Example:

```python
import asyncio

from trishul_snmp import IntegerValue, OctetStringValue, V2cResponder, load_bundle

bundle = load_bundle("./mibs-json")


async def main() -> None:
    async with V2cResponder(
        host="127.0.0.1",
        port=1161,
        communities=["public"],
        bundle=bundle,
    ) as responder:
        responder.set_objects(
            [
                ("IF-MIB::ifIndex.1", IntegerValue(1)),
                ("IF-MIB::ifDescr.1", OctetStringValue(b"eth0")),
            ]
        )
        await responder.serve_forever()


asyncio.run(main())
```

---

## Responder sources

`V2cResponder` uses a small read-only source interface:

- `lookup_exact(oid)` -> `SnmpValueType | None`
- `lookup_next(oid)` -> `tuple[OID, SnmpValueType] | None`

Included helpers:

- `InMemoryObjectSource`
- `CallbackObjectSource`

`InMemoryObjectSource` accepts numeric or symbolic targets when constructed with a
bundle. `CallbackObjectSource` is useful when the simulated values need to be
derived dynamically rather than stored in a static table.

---

## Simulation rules

`InMemoryObjectSource` accepts simulation rules alongside static values. Rules
are evaluated on every `lookup_exact` or `lookup_next` call.

```python
from trishul_snmp import (
    CounterRule, RandomNumericRule, UptimeRule, TimestampRule,
    InMemoryObjectSource,
)

source = InMemoryObjectSource()
source.set_object("1.3.6.1.2.1.1.3.0", UptimeRule())
source.set_object("1.3.6.1.2.1.2.2.1.10.1", CounterRule(increment=1024))
source.set_object("1.3.6.1.2.1.2.2.1.5.1", RandomNumericRule(min=1_000_000, max=1_000_000_000))
```

| Rule | Default value type | Behavior |
|---|---|---|
| `CounterRule(*, start=0, increment=1, value_type=Counter32Value)` | `Counter32Value` | Increments by `increment` on each read |
| `RandomNumericRule(*, min, max, value_type=Gauge32Value)` | `Gauge32Value` | Returns `random.randint(min, max)` on each read |
| `UptimeRule()` | `TimeTicksValue` | Elapsed centiseconds since the rule was constructed |
| `TimestampRule(*, value_type=IntegerValue)` | `IntegerValue` | Current Unix epoch time on each read |

Use `InMemoryObjectSource.from_bundle()` to auto-populate a source from a bundle:

```python
from trishul_snmp import InMemoryObjectSource, load_bundle

bundle = load_bundle("./mibs-json")
source = InMemoryObjectSource.from_bundle(bundle, max_instances=2)
```

This generates scalar `.0` instances and column instances `1..max_instances` for scalars and columns only. Not-accessible and obsolete objects are skipped; deprecated objects are skipped unless `include_deprecated=True`. Recognized counter, gauge and TimeTicks syntaxes receive dynamic rules rather than fixed values. Other syntaxes receive defaults (for example, an empty octet string).
