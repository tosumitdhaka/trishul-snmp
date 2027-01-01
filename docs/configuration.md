# Configuration Reference

All runtime configuration is explicit on the manager, notifier, listener, and responder
constructors and `load_bundle()`. The CLI maps directly to these knobs; there is no hidden
global config layer.

This reference describes the merged source checkout. For version-specific additions, see the [changelog](CHANGELOG.md). For examples, call signatures, return values and lifecycle, see [Python API](python-api.md).

---

## `SnmpClientPool`: defaults vs. per-request settings

Pool constructor (keyword-only):

| Parameter | Type | Default | Purpose |
|---|---|---|---|
| `timeout` | `float` | `2.0` | Seconds per attempt |
| `retries` | `int` | `1` | Additional attempts after the first |
| `bundle` | `MibBundle \| None` | `None` | Symbolic resolution/enrichment |
| `max_datagram_size` | `int` | `65535` | Receive datagram size limit |
| `rcvbuf`, `sndbuf` | `int \| None` | `None` | Socket receive/send buffer sizes |

Per-request: supply a host, target(s), port (default `161`), and **either**
`community` or `user`. With a community, omit `version` for v2c or use integer
`2`; use integer `1` for v1. With a USM user, omit `version` or use `3`.
Do not supply the CLI string `"2c"` to the Python pool. For v3, `context_name`
defaults to `b""`. A request may override the pool timeout/retries; `None`
uses the constructor values.

Common validation: timeout must be finite and greater than zero; retries
must be nonnegative; datagram and explicitly supplied socket buffer sizes
must be positive. Booleans are not valid values for these fields. See
[pool usage and lifecycle](python-api.md#snmpclientpool).

---

## `V2cManager` fields

| Field | Type | Default | Description |
|---|---|---|---|
| `host` | `str` | required | Target hostname or IP address |
| `community` | `str` | required | Community string (v1/v2c) |
| `port` | `int` | `161` | Target UDP port |
| `timeout` | `float` | `2.0` | Per-request timeout in seconds |
| `retries` | `int` | `1` | Retry count after the first attempt |
| `bundle` | `MibBundle \| None` | `None` | Optional bundle used for symbolic translation and enrichment |
| `max_datagram_size` | `int` | `65535` | Maximum UDP datagram size for receive operations; positive, not bool |

Validation notes:

- `timeout` must be finite and greater than zero; `retries` must be nonnegative. Neither can be boolean.
- UDP port is an integer in 0–65535 (not bool); use port 0 for an OS-assigned **local bind**, not as the remote agent port.
- symbolic targets require a loaded bundle

---

## `V1Manager` fields

The [community manager table](#v2cmanager-fields) applies unchanged, with SNMPv1 semantics. See [V1 bulk emulation](python-api.md#v1manager) for the operation differences.

---

## `V3Manager` fields

Uses the [common manager fields](#v2cmanager-fields), replacing `community` with
a required `user: UsmUser` and adding `context_name: bytes = b""`.
Base install supports noAuthNoPriv/authNoPriv. Install the `[v3]` extra
for authPriv.

## `UsmUser` fields

| Field | Type | Default | Description |
|---|---|---|---|
| `username` | `str` | required | USM security name |
| `auth_protocol` | `AuthProtocol` | `AuthProtocol.NONE` | HMAC algorithm |
| `auth_key` | `bytes` | `b""` | Auth passphrase (or pre-localized key if `auth_key_localized=True`) |
| `auth_key_localized` | `bool` | `False` | Skip RFC 3414 key derivation and use `auth_key` bytes directly |
| `priv_protocol` | `PrivProtocol` | `PrivProtocol.NONE` | Privacy algorithm |
| `priv_key` | `bytes` | `b""` | Priv passphrase |

Validation notes:

- privacy requires authentication (noAuthPriv is forbidden)
- a non-`NONE` `auth_protocol` or `priv_protocol` with empty/missing key material raises `ProtocolError` at `UsmUser` construction
- a localized auth key (`auth_key_localized=True`) must be exactly the protocol's digest length: MD5 16, SHA-1 20, SHA-224 28, SHA-256 32, SHA-384 48, SHA-512 64 octets

`AuthProtocol` values: `NONE`, `MD5`, `SHA1`, `SHA224`, `SHA256`, `SHA384`, `SHA512` (RFC 7860 SHA-2 family)

`PrivProtocol` values: `NONE`, `DES`, `AES128`, `AES192`, `AES256`, `THREEDES_EDE` (`DES` is recognized but raises `ProtocolError` at construction)

## `UsmLocalEngine` fields

| Field | Type | Description |
|---|---|---|
| `engine_id` | `bytes` | Local authoritative engine-id |
| `engine_boots` | `int` | Local authoritative `engineBoots` |
| `engine_time` | `int` | Local authoritative `engineTime` |

All three fields are required for explicit local engine configuration. `engine_boots` and `engine_time` must be between 0 and 2147483647 inclusive. Callers are responsible for persisting engine boots across restarts.

---

## `V3Notifier` fields

Uses the [v3 manager configuration](#v3manager-fields) with `port=162` and
`local_engine: UsmLocalEngine | None = None`. Supply
[local engine state](#usmlocalengine-fields) for traps.

See [discovery and send behavior](python-api.md#v3notifier).

## `V2cNotifier` fields

Uses the [community manager fields](#v2cmanager-fields) with `port=162`;
timeout and retries apply to inform request/response exchanges. See the
[notification send API](python-api.md#v2cnotifier).

## `V1Notifier` fields

Uses the [v2c notifier fields](#v2cnotifier-fields). The
[v1 trap signature and timestamp semantics](python-api.md#v1notifier) differ;
v1 has no inform.

---

## `V2cNotificationListener` fields

| Field | Type | Default | Description |
|---|---|---|---|
| `host` | `str` | `0.0.0.0` | Listener bind hostname or IP address |
| `port` | `int` | `162` | Listener UDP port |
| `communities` | `Sequence[str] \| None` | `None` | Optional community allowlist (v2c traps/informs and SNMPv1 traps) |
| `bundle` | `MibBundle \| None` | `None` | Optional bundle used for inbound enrichment |
| `on_error` | `Callable[[DropReason, SocketAddress, bytes], None] \| None` | `None` | Called with `(reason, source_address, data_prefix)` for each datagram rejected after dequeue; not called on queue overflow |
| `clock` | `Callable[[], float]` | `time.monotonic` | Time source used for drop-log throttling |

Behavior notes:

- `communities=None` accepts any community string
- in Python, an empty sequence permits none; entries are matched literally, so `[""]` permits only an empty community
- the same allowlist gates both v1 and v2c messages; see [community listener behavior](python-api.md#v2cnotificationlistener)

---

## `V3NotificationListener` fields

Base install covers `noAuthNoPriv` and `authNoPriv` listeners; add
`pip install "trishul-snmp[v3]"` for SNMPv3 privacy (authPriv) listeners.

| Field | Type | Default | Description |
|---|---|---|---|
| `host` | `str` | `0.0.0.0` | Listener bind hostname or IP address |
| `port` | `int` | `162` | Listener UDP port |
| `user` | `UsmUser` | required | USM credentials for one configured inbound user |
| `local_engine` | `UsmLocalEngine` | required | Local authoritative engine state used for discovery REPORTs and inform acknowledgements |
| `bundle` | `MibBundle \| None` | `None` | Optional bundle used for inbound enrichment |
| `on_error` | `Callable[[DropReason, SocketAddress, bytes], None] \| None` | `None` | Called with `(reason, source_address, data_prefix)` for each datagram rejected after dequeue; not called on queue overflow |
| `clock` | `Callable[[], float]` | `time.monotonic` | Time source used for drop-log throttling |

For discovery, acknowledgments and event handling, see the [USM listener API](python-api.md#v3notificationlistener).

In the **unreleased 0.7.4 checkout**, both listeners expose `udp_queue_drops`
for application UDP queue overflow. Published 0.7.3 does not expose that
listener property. In both versions, `dropped` and `drop_counts` count datagrams
rejected after dequeue, not queue overflow. None of these counters measures
network or kernel loss.

---

## `V2cResponder` fields

| Field | Type | Default | Description |
|---|---|---|---|
| `host` | `str` | `0.0.0.0` | Responder bind hostname or IP address |
| `port` | `int` | `161` | Responder UDP port |
| `communities` | `Sequence[str] \| None` | `None` | Optional SNMPv2c community allowlist |
| `source` | `ResponderSource \| None` | `None` | Optional custom read-only source |
| `objects` | iterable | empty | Initial object seed for the default in-memory source |
| `bundle` | `MibBundle \| None` | `None` | Optional bundle for symbolic object registration in the default in-memory source |
| `max_bulk_repetitions` | `int` | `1000` | Upper bound on wire `max-repetitions` per GETBULK request |
| `max_bulk_varbinds` | `int` | `256` | Maximum total varbinds, including non-repeaters, assembled per GETBULK response |
| `max_response_bytes` | `int` | `4096` | Encoded SNMP response size limit; accepted range `484` to `65507` inclusive |

Behavior notes:

- when `source` is omitted, `V2cResponder` creates an `InMemoryObjectSource`
- `objects` cannot be combined with a custom `source`
- The repetition and varbind caps bound the assembled GETBULK reply. Zero
  repetitions still allow non-repeaters; a zero varbind cap produces no
  varbinds. The separate byte cap keeps the longest ordered prefix of
  complete varbinds from that assembled reply that fits; it can end
  partway through a row. The byte cap does not skip callbacks or validation
  for assembled rows that are discarded.
- See [responder response semantics](python-api.md#v2cresponder) for misses, exhaustion and oversized replies.

---

## Transport & walk tuning

- `UdpClient` accepts optional `rcvbuf` and `sndbuf` (`int | None`) to configure `SO_RCVBUF`/`SO_SNDBUF` socket buffers, plus `queue_capacity` for received datagrams.
- `UdpServer` accepts `queue_capacity` (default `1024`), `rcvbuf`, and `sndbuf` when constructed directly. `queue_capacity` is not a `V2cResponder` constructor argument.
- Use `max_repetitions` to tune bulk requests/walks. See [walk behavior](python-api.md#operations) for the stop and error rules.

---

## Bundle loading

`load_bundle(path, *, lazy=False)` defaults to eager loading; the CLI uses this
default. Set `lazy=True` in Python only when demand loading is useful for a
directory with both sidecars. The [bundle contract](bundles.md) owns accepted
inputs, sidecar names, discovery and validation rules.

---

## CLI mapping

The CLI is a direct wrapper over the same runtime configuration:

| CLI option | Runtime mapping |
|---|---|
| `--host` | Manager, notifier, or listener constructor `host=...` depending on the command |
| `--port` | Manager, notifier, or listener constructor `port=...` depending on the command |
| `--snmp-version` | Chooses the v1/v2c/v3 manager, notifier, listener, or decode path |
| `--community` / `--community-env` | `V1Manager`/`V2cManager`/`V1Notifier`/`V2cNotifier` `community=...`, or community listener allowlist entries |
| `--username` | `UsmUser(username=...)` for SNMPv3 manager/notifier/listener/decode commands |
| `--auth-protocol` | `UsmUser(auth_protocol=...)` |
| `--auth-key` / `--auth-key-env` / `--auth-key-file` | `UsmUser(auth_key=...)` (`'-'` reads from stdin) |
| `--priv-protocol` | `UsmUser(priv_protocol=...)` |
| `--priv-key` / `--priv-key-env` / `--priv-key-file` | `UsmUser(priv_key=...)` (`'-'` reads from stdin) |
| `--context-name` | `V3Manager(context_name=...)` or `V3Notifier(context_name=...)` |
| `--local-engine-id` / `--local-engine-boots` / `--local-engine-time` | `V3Notifier(local_engine=UsmLocalEngine(...))` for SNMPv3 trap, or `V3NotificationListener(local_engine=UsmLocalEngine(...))` for SNMPv3 listen |
| `--timeout` | Manager or notifier `timeout=...` |
| `--retries` | Manager or notifier `retries=...` |
| `--bundle` | `load_bundle(path)` plus optional runtime bundle attachment |
| `--json` | Output rendering only; no runtime behavior change |
| `--numeric` | Output rendering only; no runtime behavior change |
| `--non-repeaters` | `get_bulk(..., non_repeaters=...)` |
| `--max-repetitions` | `get_bulk(...)`, `walk(...)`, or `bulkwalk(...)` |
| `--no-bulk` | `walk(..., bulk=False)` |
| `--uptime` | `send_trap(..., uptime=...)` or `send_inform(..., uptime=...)` |
| `--varbind` | Notification varbind parsing at the CLI edge before calling the notifier |
| `--count` | Listener receive loop exit condition only |

CLI defaults differ slightly from the Python API:

- Community-based CLI manager and send commands default to `public`. For a community listener, no allowlist means accept any community, **not** just `public`.
- Python v1/v2c managers and notifiers require an explicit community. The pool needs either a community or a USM user per request; v3 uses a user, not a community.
- CLI notification send defaults `--port` to `162`
- CLI listener defaults `--host` to `0.0.0.0` and `--count` to `0`

---

## Behavioral notes

- The runtime core stays numeric internally.
- Bundles affect only translation at input boundaries and enrichment at output boundaries.
- No environment-variable or config-file layer is part of the runtime.
- Raw MIB files are not accepted as runtime input.
- The responder is intentionally narrow and simulator-oriented, not a full agent framework.
