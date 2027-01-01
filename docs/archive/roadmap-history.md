# Archived roadmap notes

Historical snapshot of the roadmap at the merged 0.7.4 source baseline. These tables describe their original release and decision context; they are not current defaults, support claims, release plans or compatibility certifications. See [current roadmap](../roadmap.md), [configuration](../configuration.md) and [changelog](../CHANGELOG.md).

Tracks shipped scope, near-term work, and deferred work.
Status: `planned` | `in progress` | `done` | `deferred`

---

## 0.7.x: released features vs. merged work

| Version | State in this history | Operator-visible changes |
|---|---|---|
| 0.7.4 | Merged source, unreleased | Pooled v1 bulk parity, UDP shutdown/reopen handling, lazy MIB lookup fixes, listener queue-drop counts and capped v2c responder replies. A cold miss still may read the whole bundle ([#51](https://github.com/tosumitdhaka/trishul-snmp/issues/51)). |
| 0.7.3 | Released | Pooled reply matching and lifecycle corrections, v3 context handling and response-size packing. |
| 0.7.2 | Released | Shared-socket fleet pool and lazy bundle loading. |
| 0.7.1 | Released | Lazy top-level imports and CLI startup changes. |
| 0.7.0 | Released | Standalone Python manager SET, streaming walks, and DISPLAY-HINT rendering. |

See the [changelog](../CHANGELOG.md) for exact release history and the [benchmarks](../benchmarks.md) for workload-specific evidence. Older tables below describe their named release, not current API limits.

---

## v0.6.2 — shipped 2026-09-29

| # | Item | Status | Notes |
|---|---|---|---|
| 1 | 3DES-EDE draft-compliant decrypt | done | `#31`. Padding ignored per draft-reeder-3desede-00 §5.1.3: the decrypted plaintext is truncated to the ScopedPDU's own BER extent, so zero-padded RFC 3414-style peers (pysnmp 7.1.30: previously 0/6 accepted) and our PKCS#7 outbound both decrypt to identical bytes; wrong-key garbage still fails BER. Encrypt path and AES paths unchanged. |
| 2 | BER OID 2.x arcs | done | `#34`. The combined first subidentifier is now base-128 encoded/decoded (previously one byte: 2.100.3 silently misdecoded as 2.49.52.3, and (2, 100) failed to encode). <40 rule applies only to first arcs 0/1; truncated/oversized first-subidentifier encodings fail cleanly. |
| 3 | v3 notification state across messages | done | `#33`. Listener owns a persistent `UsmModel` codec (bounded per-engine LRU, capacity 64) so localized keys derive once instead of per datagram; local authoritative engineTime advances monotonically for traps, discovery REPORTs, and inform RESPONSEs (frozen values previously failed the receiver's replay guard after 150 s). `UsmLocalEngine` configuration shape preserved. |
| 4 | Dispatcher request-ID lifecycle | done | `#35`. Explicit release on send-only completion, wrap/send/receive failure, and cancellation; retries keep one reserved ID for the whole operation. Previously every fire-and-forget trap leaked its ID for the notifier lifetime. |
| 5 | Walk error surfacing + v1 GETBULK order | done | `#36`. Nonzero `error_status` during a walk raises `WalkError` (CLI exits nonzero instead of printing a partial success); v1 noSuchName at walk end is the protocol's termination case. `V1Manager` GETBULK emulation now returns repetition-major rows (x1,y1,x2,y2), non-repeaters first. |
| 6 | Bounded responder/transport work | done | `#32`. Exhausted GETBULK repeater columns freeze (no more endOfMibView spam), effective repetitions capped (`max_bulk_repetitions`, default 1000), responses truncated per RFC 3416 §4.2.3 to `max_response_bytes` (default 65535); UDP receive queue bounded (`queue_capacity`, default 1024) with `dropped` counter, rate-limited warnings, and close() that wakes a pending receiver even with a full queue. |
| 7 | v1 rejection + simulation wrap | done | `#37`. v1 requests dropped at the responder's receive boundary (v2c-only contract); Counter32/Counter64 and TimeTicks simulation rules wrap at their wire moduli (2³²−1 → 0 on next read); rule inputs validated at construction; unencodable values drop the response instead of terminating `serve_forever`. |
| 8 | Duplicate module rejection | done | `#38`. `load_bundle` raises `BundleValidationError` naming the module and both conflicting file paths (previously silent last-wins by file order); same-file manifest references still dedupe. |
| 9 | Full-CI release gate | done | `#39`. Quality gates (ruff, format, strict mypy, 3.10–3.13 matrix with ≥95% coverage, live snmpd suite) extracted into a reusable `quality.yml` used by both main CI and tags; the tag path adds wheel smoke with version-matches-tag verification before publish. Checklist pairing updated to trishul-smi 0.5.2. |

---

## v0.6.1 — shipped 2026-09-28

| # | Item | Status | Notes |
|---|---|---|---|
| 1 | Rendering fidelity from bundle metadata | done | Near-term item 2 / tsmi `#35` consumer follow-up. Consumes the tsmi 0.5.2 object-level `enums`/`units`/`constraints` IR: pysnmp-style enum labels in text output (`up(1)`), BITS rendering (`red(0) green(1)`), `enum_label`/`units` additive JSON keys; older bundles render byte-identically. Verified end-to-end against a real tsmi 0.5.2-compiled bundle. |
| 2 | Walk/bulkwalk termination hardening | done | `#25`. Scripted quirk-agent suite (12 tests) driving the real manager/UDP path. Two genuine defects fixed in `walk.py`: first-response echoes were accepted as phantom rows; duplicate rows silently truncated the walk (now deduped — walk continues). Zero-progress guard makes looping impossible by construction. |
| 3 | Live-agent protocol coverage | done | `#27`. snmpd suite: v1 ops (GET/GETNEXT/walk, GETBULK downgrade), v3 SHA-2 crypto matrix, v1/v2c trap + inform receive against `trapsink`/`trap2sink`/`informsink`, responder answering real `snmpget`/`snmpwalk` clients. |
| 4 | Device/agent-stack quirks | done | `#26`. VACM restricted-view agent (v2c `noSuchObject` / v1 `noSuchName` / walk truncates at the view boundary), v3-only agent (community requests → clean timeout). net-snmp 5.8 variance assessed and deliberately not added (identical outcomes, flaky build surface). |
| 5 | AES-192/256 priv key derivation correction | done | `#30`. The v0.5.0 "Reeder" derivation wrongly extended Ku before localization (double extension) — broken for every digest≠keylen combination. Corrected to Blumenthal (draft-blumenthal-aes-usm-04 3.1.2: plain localization, then truncate or extend the localized key) — what net-snmp's default AES-192/256 actually implements; 3DES-EDE short-digest auth now uses the draft-reeder-3desede chain. Byte-exact against net-snmp 5.9.4 ground-truth keys; all combos live-verified. |

---

## v0.5.2 — shipped 2026-09-28

| # | Item | Status | Notes |
|---|---|---|---|
| 1 | USM auth tag truncation | done | `#28`. RFC 7860 per-protocol truncated MAC lengths (SHA-224/256/384/512 → 16/24/32/48; MD5/SHA-1 → 12) across manager, notifier, and listener paths; wire-verified against net-snmp with positive and negative controls. |
| 2 | Cross-agent v3 CI case | done | The snmpd CI job now exercises a live authPriv SHA-256/AES-256 GET against a configured `rouser` (closes the v2c-only coverage gap that let `#28` ship). |
| 3 | tsmi 0.5.2 pairing | done | Full ecosystem validation against `trishul-smi 0.5.2`: 13/13 PASS (`schema_version` stays `1.1`; the IR additions are additive). |

---

## v0.5.1 — shipped 2026-09-24

| # | Item | Status | Notes |
|---|---|---|---|
| 1 | `UsmUser` key-material validation | done | `#16`. Construction-time `ProtocolError` for empty/missing auth/priv key material and wrong localized auth-key lengths; noAuthNoPriv unaffected. |
| 2 | v3 listener decode dedup | done | `#17`. Exactly one BER decode per inbound datagram (`V3DecodedDatagram`); drop taxonomy, replay guard, and event payloads unchanged. |
| 3 | Engine recovery | done | `#18`. `EngineRecoveryReportError` surfaced at dispatch (no timeout cost); `send_inform` retry after re-adoption. |

---

## v0.5.0 — shipped 2026-09-24

| # | Item | Status | Notes |
|---|---|---|---|
| 1 | SNMPv1 support | done | `#8`. v1 message/PDU codec (0xa0–0xa4 incl. Trap-PDU), `V1Manager` GET/GETNEXT (GETBULK downgrades to GETNEXT loops), `V1Notifier` trap send, v1 trap receive on the community listener, and `decode_notification` v1 support with enterprise/agent-addr/generic/specific/timestamp metadata on `NotificationEvent`. CLI `--snmp-version 1` across manager/trap/listen/decode. |
| 2 | USM crypto parity (Reeder) | done | `#10`. SHA-224/384/512 auth (RFC 7860), AES-192/256, and 3DES-EDE. The v0.5.0 "Reeder" AES naming was a misattribution — `#30` (v0.6.1) corrected the AES-192/256 derivation to Blumenthal (draft-blumenthal-aes-usm-04 3.1.2), which is what net-snmp's default `AES-192/256` actually implements. |
| 3 | DES-CBC privacy | dropped | `#11`/`#29`. Formally dropped (2026-09-25): `cryptography` exposes no single-DES primitive and pure-Python crypto is not justified for a broken cipher. `PrivProtocol.DES` stays for wire identification, fails fast with an accurate error; consumers should reject `priv: DES` at config validation with a migration note to 3DES-EDE/AES. Revisit only if a concrete legacy device requires it. |
| 4 | Listener observability | done | `#9`. Shared `DropReason` taxonomy (including the v0.4.3 replay verdicts), drop counters, rate-limited warnings, and `on_error` callbacks on both community and v3 listeners. |
| 5 | Decoder fuzz/property tests and real-agent CI | done | `hypothesis` property/fuzz coverage for the untrusted-input BER decode path (no decoder bugs found: 700+ arbitrary inputs, only `ProtocolError` or clean decodes) plus snmpd-backed integration tests (`-m snmpd`) with a CI job on 127.0.0.1:1161. |

---

## v0.4.3 — shipped 2026-09-24

| # | Item | Status | Notes |
|---|---|---|---|
| 1 | USM session-state fixes | done | `#12`. RFC 3414 key-derivation caching (Ku plus localized keys per user/engine), monotonic engine-time advance after discovery, and `usmStatsNotInTimeWindows` REPORT recovery with engine re-adoption and a single automatic manager retry. authPriv throughput is no longer KDF-bound (previously ~0.073s per message). |
| 2 | v3 listener replay protection | done | `#13`. RFC 3414 §3.2.7 receive-side checks: engine boots/time window tracking and a bounded per-user salt cache. Replayed traps are dropped and replayed informs are no longer re-ACKed. Drop reasons are plumbed (verdict enum) for the observability work in `#9`. |
| 3 | Wire codec hardening | done | `#14`. Encode/decode range validation for Counter32/Gauge32/TimeTicks (≤ 2^32-1) and Counter64 (≤ 2^64-1), rejection of non-minimal unsigned BER, `ProtocolError` for OID first/second-arc overflow, and latin-1 fallback for non-UTF-8 community strings. |
| 4 | Dispatcher robustness | done | `#15`. Malformed datagrams no longer abort in-flight requests (behavior now uniform across v2c and v3 security models), request IDs are urandom-derived per RFC 3412, and per-request deadlines cannot be extended by junk datagrams. |
| 5 | Bundle schema-version gate | done | `schema_version` above the supported maximum (`1.1`) is rejected at load time (module payloads and `manifest.json`) with an actionable error — the consumer-side half of the documented `tsmi` bundle-compatibility policy. |
| 6 | `trishul-snmp` CLI entry point | done | Both `tsnmp` and `trishul-snmp` console scripts now install and invoke the same CLI; usage strings reflect the invoked name. |
| 7 | `trishul-smi 0.5.0` compatibility | done | Full ecosystem validation via `scripts/validate_ecosystem.py` (compile, bundle contract, runtime load, CLI translate, live agent, notification, responder) passes against `trishul-smi 0.5.0`. |

---

---

## v0.4.2 — shipped 2026-06-05

| # | Item | Status | Notes |
|---|---|---|---|
| 1 | SNMPv3 notification listener | done | `V3NotificationListener` now supports one configured USM user, inbound auth/decrypt, discovery REPORT handling for `V3Notifier.send_inform()`, and automatic v3 inform acknowledgement. The existing `SnmpNotificationListener` / `V2cNotificationListener` surface remains v2c-compatible. |
| 2 | Offline SNMPv3 notification decode | done | `decode_notification(..., user=...)` now performs strict v3 decode, and `tsnmp decode-notification --snmp-version 3` accepts explicit user/auth/priv inputs for offline USM notification analysis. |
| 3 | Notification event model expansion for v3 | done | `NotificationEvent` now carries additive v3 metadata (`username`, `security_level`, context engine/name, authoritative engine state) while keeping current v2c text/JSON output stable. |

---

---

## v0.4.1 — shipped 2026-06-01

| # | Item | Status | Notes |
|---|---|---|---|
| 1 | Sender-authoritative SNMPv3 trap support | done | `UsmLocalEngine` is public and `V3Notifier.send_trap()` now works when explicit local authoritative engine state is provided. Trap-capable notifiers no longer depend on a peer discovery roundtrip during `open()`. |
| 2 | Shared CLI v2c/v3 security option model | done | `tsnmp` now accepts explicit `--snmp-version {2c,3}` selection, validates mixed v2c/v3 flag sets early, supports env-backed secrets, and surfaces missing `[v3]` extras for privacy/authPriv flows as ordinary CLI errors. |
| 3 | CLI SNMPv3 manager commands | done | `get`, `getnext`, `getbulk`, `walk`, and `bulkwalk` route through `V3Manager` when `--snmp-version 3` is selected. |
| 4 | CLI SNMPv3 notification send | done | `inform` and `trap` route through `V3Notifier` for `--snmp-version 3`; traps require explicit `--local-engine-id`, `--local-engine-boots`, and `--local-engine-time`. `listen` and `decode-notification` remain SNMPv2c-only. |
| 5 | CLI/docs/test/release parity | done | Docs, tests, and release smoke guidance now reflect the shipped Python and CLI SNMPv3 surface consistently. |

---

---

## v0.4.0 — shipped 2026-05-28

| # | Item | Status | Notes |
|---|---|---|---|
| 1 | Session architecture refactor | done | Extracted shared `UdpClient + Dispatcher + Lock + MibBundle` into `session.py`. Added `security/model.py` (`SecurityModel` protocol) + `security/community.py` (`CommunityModel` for v2c). `dispatcher.py` takes `security=` instead of `community=`. `V2cManager` / `V2cNotifier` are subclasses of new `SnmpManager` / `SnmpNotifier` bases; `V2cNotificationListener` is an alias — no public API breakage. |
| 2 | SNMPv3 USM client stack | done | Shipped noAuthNoPriv + authNoPriv (HMAC-MD5/SHA-1/SHA-256) + authPriv (AES-128-CFB) for manager operations and SNMPv3 informs. DES-CBC intentionally deferred — broken cipher, not present in `cryptography>=41`. Engine discovery via optional async `prepare(dispatcher)` hook on `UsmModel`; `session.py` awaits it on open. Discovery uses a dedicated `dispatcher.send_raw_and_receive(data) -> bytes` path that never surfaces to the normal request flow — REPORT never reaches `send_pdu()` or `response_from_pdu()`. `wrap_pdu`/`unwrap_message` stay synchronous. `security/usm.py` never imports `cryptography` at module level; privacy methods call `_require_cryptography()` which raises `ImportError` with install instructions if the package is absent. `UsmModel` is imported unconditionally in `__init__.py` — it always works; base install covers `noAuthNoPriv` plus `authNoPriv`, while privacy/authPriv flows require `[v3]`. CI installs `.[dev,v3]`. A dedicated test blocks `cryptography` via `patch.dict(sys.modules, {'cryptography': None})` and reimports `usm` to catch top-level import regressions even with `[v3]` installed. `V3Manager` mirrors `V2cManager`. `V3Notifier` supports `send_inform()` only — `send_trap()` raises `ProtocolError` because SNMPv3 traps require the sender's own authoritative engine state (RFC 3412 §7.1.9), which is not available after discovery against the receiver. v3 listener out of scope for this release. Requires `cryptography>=40` (optional extra `[v3]`). |

---

---

## v0.3.0 — shipped 2026-05-15

| # | Item | Status | Notes |
|---|---|---|---|
| 1 | Simulation rule engine | done | `CounterRule`, `RandomNumericRule`, `UptimeRule`, `TimestampRule` plus `SimulationRule` protocol. `InMemoryObjectSource` now stores and evaluates rules alongside static values. |
| 2 | `InMemoryObjectSource.from_bundle()` | done | Auto-populates a source from a `MibBundle` with syntax-appropriate defaults, instance suffix generation, and deprecated-object filtering. |
| 3 | `MibBundle` iteration helpers | done | `iter_objects()`, `iter_notifications()`, and `search()` allow in-memory bundle queries without a separate database layer. |
| 4 | `NotificationEvent.to_dict()` | done | JSON-safe dict serialization for WebSocket broadcast and storage use cases. |

---

---

## v0.2.0 — shipped 2026-05-08

Tracked by GitHub milestone `0.2.0` and umbrella issue `#7`.

| # | Item | Status | Notes |
|---|---|---|---|
| 1 | Notification metadata retention and shared plumbing | done | `#2`. `description` and structured `members` are retained, and lower-level request prep helpers are shared across manager and notify paths. |
| 2 | Outbound SNMPv2c trap/inform send APIs | done | `#4`. `V2cNotifier` sends numeric or symbolic notifications and auto-populates standard SNMPv2 notification varbinds. |
| 3 | Inbound SNMPv2c notification listener/server transport | done | `#3`. `V2cNotificationListener` supports bind controls, community allowlists, trap/inform decode, and automatic inform acknowledgement. |
| 4 | Notification event/render/decode/CLI tooling | done | `#5`. `NotificationEvent` now carries notification metadata and member bindings; CLI trap/inform/listen/decode commands are wired. |
| 5 | Narrow read-only responder / simulator layer | done | `#6`. `V2cResponder` plus in-memory and callback-backed sources now cover `GET`, `GET_NEXT`, and `GET_BULK` for tests, demos, and simulator-style use. |

See [v0.2.0 Implementation Prep](../v0.2.0-implementation-prep.md) for the
coding sequence, package evolution, and pre-implementation lock decisions.

---

---

## v0.1.1 — shipped 2026-05-07

| # | Item | Status | Notes |
|---|---|---|---|
| 1 | Canonical display rendering for scalar instance aliases | done | Numeric translation and enrichment prefer `MODULE::symbol.0` for scalar `.0` display without changing exact lookup semantics. |
| 2 | Live benchmark harness | done | `scripts/benchmark_snmpd.py` compares raw vs enriched API and CLI paths against a live SNMP agent. |
| 3 | Alias-policy regression fixtures | done | Synthetic bundle fixtures isolate `tsmi` sidecar contract validation from `tsnmp` display-policy behavior. |

---

---

## v0.1.0 — shipped 2026-05-07

| # | Item | Status | Notes |
|---|---|---|---|
| 1 | Async SNMPv2c manager runtime | done | `V2cManager` is the primary public entry point. |
| 2 | Read-only manager operations | done | `get`, `get_next`, `get_bulk`, `walk`, `bulkwalk`. |
| 3 | In-tree wire codec | done | BER / ASN.1 / SNMPv2c message and PDU encode/decode live under `wire/`. |
| 4 | UDP transport and request dispatcher | done | Timeout, retry, community matching, and request-id matching. |
| 5 | Optional compiled-JSON bundle loading | done | Single module JSON or bundle directory; sidecars optional. |
| 6 | Offline translation and live enrichment | done | Symbolic input resolution and display rendering stay optional. |
| 7 | Thin CLI | done | Package wrapper for smoke tests and simple operator workflows. |
| 8 | CI, release automation, and docs baseline | done | Lint, typecheck, tests, coverage, release workflow, and package docs. |

---

---

## Near-term hardening

| # | Item | Status | Notes |
|---|---|---|---|
| 1 | Forward-compatibility with future `tsmi` IR version fields | done | Landed in `v0.4.3`: explicit `schema_version` metadata is read and enforced at load time (accept ≤ `1.1`, reject newer with an actionable error) without making sidecars mandatory. |
| 2 | Better optional rendering fidelity from bundle metadata | done | `v0.6.1` (tsmi `#35`): consumes the tsmi 0.5.2 object-level `enums`/`units`/`constraints` IR — `up(1)` enum labels in text output, BITS rendering, `enum_label`/`units` as additive JSON keys; older bundles render byte-identically. Verified end-to-end against a real tsmi 0.5.2-compiled bundle. |
| 3 | Broader live-agent compatibility coverage | done | `v0.6.1` via `#25` (walk/bulkwalk termination edge cases — quirk-agent suite + `walk.py` hardening), `#26` (VACM restricted-view and v3-only agents), `#27` (v1 ops, v3 crypto matrix, real-agent notifications, responder-under-real-clients). The snmpd CI suite grew 5 → 31 tests. |

---
## Explicitly deferred

| # | Item | Status | Notes |
|---|---|---|---|
| 1 | Raw MIB file or raw MIB directory ingestion | deferred | Keep the runtime/compiler split clear; use compiled JSON only. |
| 2 | Direct runtime dependency on `trishul-smi` | deferred | `tsnmp` consumes artifacts, not the compiler package. |
| 3 | Public generic JSON normalization layer for non-`tsmi` schemas | deferred | Only add with an explicit adapter contract and real cross-schema use cases. |
| 4 | `pysnmp` API compatibility layer | deferred | Avoid carrying legacy surface area in `v0.1`. |
| 5 | Sync wrapper | deferred | Async-first package API remains the primary runtime surface. |
| 6 | Broader SNMPv3 server-side/runtime work beyond `v0.4.2` | deferred | `v0.4.2` covers the inbound listener and offline decode path. Larger server-side SNMPv3 work such as responder/agent behavior, multi-user listeners, and deeper state-management infrastructure remains follow-on. |
| 7 | CLI SET | deferred | The Python managers and pool already support SET against writable agents. No CLI SET command or writable built-in responder is implemented. |
| 8 | Daemon/service packaging for long-running listeners | deferred | Library-level listener and responder APIs exist on main branch; daemonization is still out of scope. |
| 9 | Full agent framework or writable responder support | deferred | `v0.2.0` only targets a narrow read-only simulator/responder. |
| 10 | Native codec experiment | deferred | Pure codec microbenchmarks improved, but end-to-end manager and responder paths did not justify the extra Rust build, packaging, and dual-implementation maintenance cost. Revisit only if a broader native hot-path effort is planned. The v0.4.3 USM key-caching work removed the main end-to-end performance motivation. |
| 11 | Blumenthal AES-192/256 key derivation (RFC 8963) | done | Via `#30` (v0.6.1): net-snmp's default AES-192/256 already implements Blumenthal (RFC 8963 / draft-blumenthal-aes-usm-04 3.1.2 — localize, then truncate or extend the localized key); verified byte-exact against net-snmp 5.9.4 ground-truth keys and live-agent GETs for all digest/keylen combinations. The v0.5.0 "Reeder-first" plan was based on a misattribution; no separate Reeder AES variant exists in the IETF archive. |
| 12 | DES-CBC privacy (single DES) | dropped | `#11`/`#29`. Formally dropped (2026-09-25): the `cryptography` backend exposes no single-DES primitive (TripleDES only, in `decrepit`); `PrivProtocol.DES` fails fast with an accurate error. Revisit only if a legacy device absolutely requires single-DES and a supported backend appears. |
