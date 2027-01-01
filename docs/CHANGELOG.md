# Changelog

All notable changes to `trishul-snmp` are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versioning follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [0.7.4] — 2027-01-01

### Fixed

- **Lazy MIB bundles (#50, partial #51, #72)** now retry failed reads and reuse loaded modules. An accurate manifest name directs filtered queries to one file. Qualified names and imported enum labels also resolve when a file has a stale label, including after a filtered search. A cold miss may still read every file to verify the module is absent; the zero-read cold-miss goal in #51 remains open. Numeric lookup of an unindexed descendant such as `sysUpTime.0` checks the remaining modules for duplicate aliases. Displaying a matching structural scalar instance obtained from another bundle also verifies an unindexed parent in the receiving bundle, rather than missing an unread canonical scalar. See the [external-match study](benchmarks/trishul-snmp-0.7.4/studies/external-match-display.md) and the [bundle contract](bundles.md) for canonical ordering and read costs.
- **SNMPv1 bulk requests (#52):** A pooled GETBULK emulated with GETNEXT keeps returning results from longer columns when another column ends, like the standalone manager. On an agent error, both entry points keep previously collected results and the last GETNEXT request ID. Valid indices identify the original caller target; zero or an out-of-range index identifies no target and is returned as zero.
- **Pooled request cleanup (#98):** If a pooled SNMPv1 or v2c request cannot be encoded, the pool releases its reserved request ID.
- **UDP lifecycle (#71):** Closing a dual-stack pool starts shutdown for both socket families before waiting. Server shutdown coordinates with an in-progress bind, and opening a manager again after endpoint loss no longer trusts a stale open flag. A delayed callback from a retired pool socket no longer fails requests after the pool reopens (#90).
- **Release checks (#70)** refuse populated virtualenv destinations. The local gate builds into a fresh directory under `--dist-dir`, upgrades pip in each smoke environment and checks both CLI versions and the installed module for each artifact outside the checkout. A checkout on `PYTHONPATH` can no longer hide missing CLI files.
- **Ecosystem validation** preserves existing worker configuration and compile directories when a caller reuses a work directory. The validator now passes its generated worker configuration through a private pipe rather than leaving it in that directory and redacts community strings from validation failures (#100). The worker and its CLIs ignore the caller's `PYTHONPATH` and `PYTHONHOME` so they test the requested installation.

### Added

- **CPython support (#101, #102, #126):** Requires Python 3.10 or later; full Linux tests cover CPython 3.10–3.15, including the newly tested stable 3.14 and 3.15 series. Main runs 11 Linux checks; PRs run 15 checks including targeted Windows junction/UDP tests. The Linux Net-SNMP integration, Windows regressions, and installation of the same wheel and sdist on Linux cover CPython 3.12, 3.14 and 3.15. Only the tag workflow publishes; see the [release checklist](release-checklist.md).
- **Compiler pairing:** A pre-release 0.7.4 wheel passed all 13 [ecosystem checks with Python trishul-smi 0.6.3](ecosystem.md#recorded-end-to-end-pairing) using standard MIBs and a loopback agent. Numeric queries do not require the compiler.
- **Notification drop metrics (#73):** Both listener classes expose `udp_queue_drops` for datagrams discarded before the listener could dequeue them. Existing `dropped` and `drop_counts` still count listener rejections only. Queue overflows do not trigger `on_error`.

### Changed

- **Post-merge benchmark supplement:** the [warm pool64 check](benchmarks/trishul-snmp-0.7.4/warm-pool64.md) used the merged 0.7.4 wheel for this one loopback case. The slowdown versus 0.7.2 recurred, but not at the same magnitude as in the prior full study.
- The [corrected installed-wheel comparison](benchmarks/trishul-snmp-0.7.4/corrected-comparison.md) measured 0.7.2, 0.7.3 and the pre-release 0.7.4 wheel after three compatibility fixes. It reports checked replies, cold MIB read costs and loopback regressions separately. The [December 29 comparison](benchmarks/trishul-snmp-0.7.4/december-29-comparison.md) measured an earlier candidate.
- **Size-capped GETBULK replies (#75, #109):** The responder reuses encoded varbinds when fitting a reply to its byte limit. The live byte path no longer constructs an unused truncated message, and repeater preparation is bounded by the remaining varbind budget. Source callback order, validation of discarded rows, the ordered response prefix and wire bytes are preserved. See the [responder work study](benchmarks/trishul-snmp-0.7.4/studies/responder-work.md).
- **Request allocations (#107):** Standalone and pooled request expiry reuse callbacks; smaller private pooled pending records keep the correlation keys and validation state. The [allocation study](benchmarks/trishul-snmp-0.7.4/studies/dispatch-expiry.md) measures resource use without claiming lower fleet latency.
- **Community wire codec (#103, #108):** Encoding removes intermediate message-body and per-row OID payload copies. Only an exact built-in empty tuple uses the empty-list shortcut; tuple subclasses retain iteration-based encoding without consulting their custom truth or length methods. See the [tuple-subclass compatibility study](benchmarks/trishul-snmp-0.7.4/studies/varbind-tuple-compatibility.md). Decoding avoids a redundant version peek on the community-only pooled path, uses a fast path for OIDs with only single-octet BER subidentifiers, and uses bounded offsets for immutable-byte varbind lists. Mixed routing, public value types and validation remain intact. See the [encoder](benchmarks/trishul-snmp-0.7.4/studies/community-encode.md) and [decoder](benchmarks/trishul-snmp-0.7.4/studies/community-decode.md) studies for workload-specific evidence.
- **Subtree walks:** The exclusive-bound experiment (#111) is reverted to preserve the original prefix, strict ordering and duplicate checks for response OIDs supplied by custom security models. The earlier 15–21% CPU-time reduction in isolated 200-row fixtures is **not shipped**. Restoring the original checks raised paired median CPU time versus the optimized candidate by 22.9%/21.1% for GETBULK and 13.9%/13.9% for GETNEXT in two matched runs; versus the published wheels the ratios were within 3.3% of unity, not proof of equivalence. This is an in-process traversal measurement, not network latency. Compatibility takes precedence. See the [walk and rollback study](benchmarks/trishul-snmp-0.7.4/studies/walk-bounds.md).
- **Notification member binding:** Reuse the reserved-OID set and avoid repeatedly scanning already-consumed leading payload entries. Preserve earliest-unused prefix matching, positional fallback for unresolved members, raw varbinds and strict validation. See the [notification work study](benchmarks/trishul-snmp-0.7.4/studies/notification-work.md).
- Evaluated but rejected alternatives for [standalone lifecycle](benchmarks/trishul-snmp-0.7.4/studies/standalone-lifecycle.md), [pooled fan-out](benchmarks/trishul-snmp-0.7.4/studies/pool-fanout.md), [lazy MIB discovery](benchmarks/trishul-snmp-0.7.4/studies/lazy-mib-trie.md) and [responder table operations](benchmarks/trishul-snmp-0.7.4/studies/responder-table.md) do not ship. The responder work study also rejects the bounded-prefix buffer and the cooperative scheduling change. The [queue-overload trial](benchmarks/trishul-snmp-0.7.4/studies/notification-work.md) did not justify its cost on accepted traffic; the original UDP queue behavior is retained. Unknown-module cold misses still require discovery when optional sidecars cannot prove completeness (#51).
- **Cross-library benchmarks:** The [0.7.4 / PySNMP 7.1.38 report](benchmarks/trishul-snmp-0.7.4/cross-library.md) separates warm manager wins from cold starts, tails and workloads that missed their gates. Its [replay guide](benchmarks/trishul-snmp-0.7.4/evidence-and-replay.md) pins the original harness and measured wheel; the distribution prepared for publication was not timed.
- **Benchmark interpretation (#74):** The [responder benchmark](benchmarks/trishul-snmp-0.7.4/responder-byte-path.md#responder-byte-path-benchmark) times the bytes the responder sends, checks them before timing, and reports fitting and capped replies separately. The two published 16-host comparisons are historical; neither has a paired runner in this checkout.

---

## [0.7.3] — 2026-12-21

Security hardening, correctness fixes, and hot-path optimizations covering issues #56–#65.

### Security

- **Source IP validation in `SharedUdpTransport` (#56)** — preserve normalized `(ip, port)` peer addresses (unwrapping IPv4-mapped IPv6) on inbound datagrams and key SNMPv3 / discovery tracking maps by `(peer_ip, peer_port, msg_id)` to prevent cross-host response spoofing/hijacking on shared port 161 sockets.
- **Isolated `AuthenticationError` handling in `RequestDispatcher` (#57)** — log and drop unauthenticated inbound datagrams in `_handle_inbound_datagram()` instead of aborting unrelated in-flight requests.

### Fixed

- **Discovery and pending-request cleanup on transport closure (#58)** — `SharedUdpTransport._handle_family_closed()` now fails and removes `_pending_v12`, `_pending_v3`, and `_pending_discovery` entries belonging to the closed address family.
- **Multi-context SNMPv3 pooling (#59)** — `SnmpClientPool._get_v3_peer_state()` now includes `context_name` in its cache key.
- **Maximal GETBULK response packing (#60)** — `V2cResponder._truncate_bulk_response_with_bytes()` now uses binary search over the varbind prefix length instead of halving.
- **Strict IPv4 parsing and concurrent `UdpServer.open()` (#61)** — `_encode_ip_address()` validates canonical ASCII IPv4 octets (`isascii()` and `isdigit()`) plus `ipaddress.IPv4Address.packed` (raising `ProtocolError` on Unicode digits, signs, and leading zeros), and `UdpServer.open()` guards socket binding with an `asyncio.Lock`.

### Performance

- **Shared bounded LRU `Ku` cache (#62)** — `SnmpClientPool` shares a single `_LocalizedKeyCache` across all pooled `UsmModel` instances (41.9× faster 50-peer shared-credential setup: 31.27 ms → 0.75 ms), cleared on `close()`.
- **Zero-copy `decode_tlv_view()` and reduced encode copies (#63)** — added public `decode_tlv_view()` (`memoryview`) while using `decode_tlv()` on the `bytes` hot loop in `trishul_snmp/wire/pdu.py` to avoid per-TLV `memoryview` overhead, and removed intermediate `bytes(buf)` copies during PDU encoding.
- **USM crypto caching & fast-path HMAC verification (#64)** — cached lazy `cryptography` imports at module level, precomputed per-protocol zero-padding on `_AuthSpec`, switched `verify_auth_tag()` to single-shot `hmac.digest()` for packets ≤ 4096 B and 3-slice `memoryview` updates for larger frames, and cached `_username_bytes` on `UsmModel`.
- **Hot-path overhead reductions (#65)** — skipped duplicate `decode_v3_message()` calls via optional `_view` parameter on `UsmModel.unwrap_message()`, replaced per-request `asyncio.wait_for()` wrapper tasks with `loop.call_later()`, decorated `_parse_octet_display_hint()` with `@lru_cache(maxsize=256)` returning immutable tuples (1.89× faster MAC hint formatting: 2.80 µs → 1.48 µs), and simplified `SnmpClientPool.iter_bulkwalk()` to return `iter_walk()` directly.

### Tests & Documentation

- Added `tests/test_pr_issues_56_65.py` with regression tests covering issues #56–#65.
- Updated `docs/benchmarks.md` with A/B/C benchmark results comparing pre-change `main`, this branch, and `pysnmp 7.1.32`.

---

## [0.7.2] — 2026-12-05

Pure-Python wire codec hot-path optimization, single-pass lazy `VarBind` & walk fast path, O(1) shared-socket `SnmpClientPool`, and lazy MIB module loading with string interning.

### Added

- **Shared-socket `SnmpClientPool` (`trishul_snmp.transport.pool`, `trishul_snmp.manager.pool`)** — async-first multi-host client pool backed by a single shared unconnected IPv4 `DatagramTransport` (plus a lazy IPv6 socket when an IPv6 target is polled), giving O(1) file descriptors for arbitrary fleet sizes. Multiplexes in-flight requests by `request_id` (v1/v2c) and pool-unique `(port, msg_id)` (v3) with per-request `asyncio.Future[Pdu]`, timeouts, retries, and `CancelledError`-safe cleanup. Supports SNMPv1, SNMPv2c (`community`), and SNMPv3 (`user: UsmUser`, caching per-`(host, port, username)` `UsmModel` with engine discovery and epoch-based `usmStatsNotInTimeWindows` recovery). Exposes `get()`, `get_next()`, `get_bulk()`, `set()`, `walk()`, `bulkwalk()`, `iter_walk()`, and `iter_bulkwalk()`, and is exported from `trishul_snmp` (PEP 562 lazy) and `trishul_snmp.manager`.
- **Lazy MIB module loading (`load_bundle(path, *, lazy=False)`)** — when `lazy=True` on a directory bundle containing `manifest.json` + `oid_index.json`, parses only the sidecar indexes up front and demand-loads individual module JSONs on first `lookup_oid()` / `resolve_symbolic()` / `resolve_node()` / `resolve_type()` hit, transparently materializing all remaining modules when `modules` / `search()` / `iter_objects()` / `iter_notifications()` are called (`3.23×` faster on a 50-module / 5,000-object bundle: `60.52 ms` → `18.76 ms`).

### Performance

- **Wire codec hot-path optimization (`trishul_snmp/wire/`)** — inlined 7-bit fast paths in `_encode_oid` / `_decode_oid` (preserving strict X.690 validation: no leading `0x80`, `<= 128` arcs, `<= 2^32 - 1`), added single-byte signed/unsigned integer and BER length fast paths, and switched `encode_pdu` / `_encode_varbind_list` / `encode_message` to flat `bytearray` buffers. Improved `v2c_encode_1vb` by **2.83×** (`8.07 → 2.85 µs`), `v2c_encode_20vb` by **4.10×** (`97.68 → 23.80 µs`), `v2c_decode_20vb` by **1.91×** (`75.36 → 39.46 µs`), `responder_get_1vb` by **2.00×** (`19.68 → 9.85 µs`), and `responder_getbulk_r25` by **2.76×** (`251.16 → 90.91 µs`).
- **Single-pass `VarBind`, lazy `display_value` & walk fast path (`types.py`, `_runtime.py`, `mib/render.py`, `manager/client.py`)** — eliminated double `VarBind` allocation in `public_varbinds_from_raw_varbinds()` → `enrich_varbinds()`, made `VarBind.display_value` lazy-computed and cached on first access when un-enriched (preserving constructor, equality, hash, immutability, and explicit `display_value=""` semantics), and added `SnmpManager._request_oids()` so `_walk_next_request` / `_walk_bulk_request` skip `normalize_targets()` / `parse_oid()` on every PDU step.
- **MIB string interning & bytes JSON loading (`mib/schema.py`, `mib/loader.py`)** — interned repeated schema strings (`module`, `class_name`, `object_type`, `nodetype`, `max_access`, `status`, `syntax`) via `sys.intern()` and switched `_read_json()` to `json.loads(path.read_bytes())`.

### Tests & Documentation

- Added `tests/test_v072_optimizations.py` covering `SnmpClientPool` (multi-host concurrent v2c over 1 socket, v1, v3 discovery + `usmStatsNotInTimeWindows` recovery, timeouts, cancellation, error paths), lazy MIB loading & string interning, wire OID/BER/integer edge cases, lazy `VarBind.display_value`, and walk `_request_oids` fast path.
- Updated `docs/benchmarks.md`, `docs/python-api.md`, `docs/CHANGELOG.md`, and `README.md` with `v0.7.2` measurements and API documentation.

---

## [0.7.1] — 2026-12-05

PEP 562 lazy top-level imports, fast CLI startup, and verified benchmark documentation.

### Performance

- **PEP 562 lazy top-level imports (`trishul_snmp/__init__.py`)** — replaced eager runtime imports with `_LAZY_IMPORTS`, `__getattr__` (caching resolved attributes in `globals()` for O(1) subsequent lookups), and `__dir__`, while preserving full `if TYPE_CHECKING:` static types for `mypy --strict` and IDEs. Cold `import trishul_snmp` dropped from `83.2 ms` to `18.4 ms` (~4.5× faster) without loading `asyncio`, `manager`, `notify`, `responder`, `mib`, or `security`.
- **Fast CLI startup (`trishul_snmp/cli/`)** — deferred heavy runtime imports (`asyncio`, `pathlib`, `manager`, `notify`, `mib`, `security`, `cli.output`, `cli.security`, `cli.values`) inside command handlers while preserving monkeypatch compatibility on `trishul_snmp.cli.main` and 100% backward compatibility in `trishul_snmp.cli.common`. Added a zero-parser fast path for `tsnmp version` (keeping `tsnmp version --help` via `argparse`), cutting `tsnmp version` from `98.2 ms` to `20.8 ms` (~4.7× faster) and `tsnmp --help` from `98.0 ms` to `28.8 ms` (~3.4× faster).

### Documentation

- Added [Benchmarks](benchmarks/README.md) with verified `trishul-snmp 0.7.1` vs `pysnmp 7.1.32` vs Net-SNMP `5.9.3` measurements (cold import/RSS, Python API v2c & live v3 `authPriv`, and CLI) and honest trade-off notes.
- Added a **Performance & Benchmarks** highlight table to `README.md` and linked `docs/benchmarks.md` from `docs/index.md`.

### Tests

- Added `tests/test_lazy_imports.py` covering subprocess import isolation for `trishul_snmp` and `trishul_snmp.cli.main`, `tsnmp version` fast path and `--help`, full `__all__` / `dir()` resolution + caching, and `AttributeError` on unknown attributes.

---

## [0.7.0] — 2026-12-05

Comprehensive security hardening, transport/hot-path performance overhaul, RFC completeness, modularization, and new manager APIs.

### Added

- **`SnmpManager.set()`** — SNMP `SET` (`PduType.SET = 0xA3`) across `V1Manager`, `V2cManager`, and `V3Manager` with symbolic target resolution and MIB varbind enrichment.
- **Streaming walks (`iter_walk()` / `iter_bulkwalk()`)** — async generators (`AsyncIterator[VarBind]`) on `SnmpManager`, `V1Manager`, `V2cManager`, and `V3Manager` allowing incremental consumption and early termination without buffering entire subtrees.
- **RFC 2579 `DISPLAY-HINT` formatting** — integer (`d`, `d-N`, `x`, `o`, `b`) and octet-string (`*`, length, `d`/`x`/`o`/`a`/`t`, separators, terminators) textual-convention rendering in `trishul_snmp.mib.render`.
- **PEP 561 typing & expanded public exports** — shipped `trishul_snmp/py.typed` + `"Typing :: Typed"`, Hatchling dynamic versioning from `trishul_snmp/__init__.py`, and top-level exports for `TsnmpError`, `WalkError`, `NodeValueMetadata`, `SnmpManager`, `V3Manager`, `UdpServer`, and notifier classes.
- **CLI secret & JSON improvements** — `--community-env`, `--auth-key-file` / `--priv-key-file` (including `'-'` for stdin), typed `"value"` and `"context_name_text"` JSON fields, and clean Ctrl-C handling with flushed output on `tsnmp listen`.
- **Transport & responder controls** — `SO_RCVBUF`/`SO_SNDBUF` options on `UdpClient`/`UdpServer`, `max_bulk_varbinds` on `V2cResponder`, and injectable `rng`/`clock` on simulation rules.

### Changed

- **Modularized core subsystems (100% backward-compatible re-exports)**:
  - Split `security/usm.py` into `security/usm_keys.py` (KDFs & bounded LRU cache), `security/usm_crypto.py` (unified `_AuthSpec` table & AES-CFB/3DES-EDE ciphers), and `security/usm.py`.
  - Split `mib/registry.py` JSON schema normalization into `mib/schema.py`, replaced prefix tuple-slicing with an arc trie + `_lookup_validated_oid()` fast path, single-pass `enrich_varbinds()`, and cached reverse `dict[int, str]` enum maps per `(module, symbol)`.
  - Split `cli/common.py` into `cli/args.py`, `cli/security.py`, and `cli/values.py`, and deduplicated `cli/main.py` listener loop and client factory dispatch.
- **Expanded lint & type-checking gates** — enabled Ruff `S`, `SIM`, `PERF`, `RUF`, `C90`, `PT`, and `ASYNC` rules (`max-complexity = 15`), replaced all production `assert` statements with explicit `RuntimeError` checks, included `scripts/` in `ruff` and `mypy`, set `asyncio_default_fixture_loop_scope = "function"`, and guarded `hypothesis` with `pytest.importorskip`.

### Security

- **USM & wire hardening** — enforced RFC 3414 §3.2.7 timeliness (`±150s`), boot-latch (`2147483647`), and replay/monotonic-advance checks; rejected forbidden `noAuthPriv`, unimplemented `PrivProtocol.DES`, exact HMAC tag-length mismatches, and `MSG_FLAG_AUTH` parity mismatches; fixed `authPriv` cleartext `usmStatsNotInTimeWindows` REPORT handling; added `repr=False` to `UsmUser` keys and `hmac.compare_digest` in `CommunityModel`.
- **BER/ASN.1 & listener/responder bounds** — rejected X.690-reserved `0xFF` length, non-minimal base-128 OID arcs & >128 arcs, non-minimal signed integers, out-of-range `Integer32`, and unaligned 3DES ciphertext; bounded `V3ReplayGuard` engine/salt caches with LRU eviction; enforced `V3NotificationListener` `INFORM_REQUEST` authoritative-engine rules; capped `V2cResponder` `max_response_bytes` (default `4096`, max `65507`) with `ErrorStatus.TOO_BIG` on `GET`/`GETNEXT`/`SET`; fixed CLI `--community ""` bypass.

### Performance

- **Async UDP transport & request multiplexing** — rewrote `UdpClient` on `loop.create_datagram_endpoint()` (`DatagramProtocol`) with IPv6→IPv4 fallback and `pending: dict[int, asyncio.Future[Pdu]]` request multiplexing in `RequestDispatcher`.
- **Hot-path optimizations** — vectorized `_password_to_ku` via chunked `hashlib` updates (~3× cold v3 wrap speedup), eliminated `@runtime_checkable Protocol` checks in `InMemoryObjectSource` (~48× exact lookup speedup), added `__slots__ = ()` + zero-field singletons on `SnmpValue`, incremental byte budgeting in `V2cResponder._truncate_bulk_response`, in-place auth stamping in `encode_v3_message`, and zero-copy `decode_value_from(tag, content)` over `memoryview`.

### Fixed

- **RFC completeness** — `PduType.REPORT = 0xA8`, `V2cResponder` `noSuchInstance` on `GET` and RFC 3416 §4.2.3 fixed-stride `GETBULK` padding, `V1Notifier.send_trap()` without spurious `sysUpTime.0`, RFC 3584 v1→`notification_oid`/uptime decoding, `V1Manager.get_bulk()` batched multi-OID `GETNEXT` + error-index mapping, multiline `OctetStringValue.to_display_string()`, empty/unlabeled `BITS` rendering, scalar `.0` resolution in `lookup_metadata()`, deterministic duplicate-OID precedence, and `search(..., limit=0)`.

---

## [0.6.2] — 2026-09-29

Hardening and interoperability release: nine confirmed defects fixed (#31–#39), no new feature surface.

### Fixed

- **3DES-EDE decryption rejects draft-compliant peers (#31)** — `_decrypt_3des_ede` enforced strict PKCS#7 unpadding, so RFC 3414-style zero-padded senders (pysnmp 7.1.30: 0/6 3DES-EDE requests accepted) were rejected as undecodable. Per draft-reeder-snmpv3-usm-3desede-00 §5.1.3 ("when decrypting, the padding is ignored"), the decrypted plaintext is now truncated to the ScopedPDU's own BER extent: zero-padded peers, our PKCS#7 outbound, and wrong-key garbage (still fails BER identically) all behave correctly. Encrypt path unchanged; AES paths unaffected.
- **Valid 2.x BER OBJECT IDENTIFIER arcs (#34)** — the combined first subidentifier was encoded/decoded as a single byte, silently misdecoding every OID with first arc 2 and second arc ≥ 40 (BER for 2.100.3 decoded as 2.49.52.3) and rejecting (2, 100) at encode time. Now base-128 encoded like every other subidentifier; the <40 rule applies only to first arcs 0 and 1; oversized/truncated first-subidentifier encodings fail cleanly. Wire-affecting: values that previously failed to encode now encode correctly. Error-message wording changed accordingly: negative arcs now raise "OID arcs cannot be negative" and the <40 message now reads "…when the first arc is 0 or 1".
- **SNMPv3 notification key and engine-time state across messages (#33)** — the listener built a fresh `UsmModel` per datagram, losing the localized-key cache (each invalid-MAC packet repeated the ~1 MiB password-to-key derivation); local engine time was frozen at the configured value, so long-running senders' traps were rejected by receivers' replay guard after the 150-second window. The listener now owns a persistent codec with a bounded per-engine LRU (capacity 64, mirroring the replay guard's salt cache), and local authoritative engineTime advances with the monotonic clock for traps, discovery REPORTs, and inform RESPONSEs (clamped to the signed 32-bit wire maximum; caller persists engineBoots).
- **Dispatcher request-ID leaks (#35)** — IDs were released only in `receive_response`, so every fire-and-forget trap retained its ID for the notifier's lifetime and wrap/send failures could strand IDs. Explicit release lifecycle: send-only sends release after the send; wrap, send, receive failures and cancellation release; retries keep the same reserved ID until the operation ends.
- **Walk errors silently swallowed (#36)** — `walk_subtree` never checked `error_status`: a tooBig/genErr response became an empty or partial "successful" walk and the CLI exited 0. Nonzero statuses now raise `WalkError` (CLI exits nonzero); SNMPv1 noSuchName at the end of a walk is its distinct termination case. `V1Manager` GETBULK emulation now emits repeaters in RFC 3416 repetition-major order (x1,y1,x2,y2) with non-repeaters first and per-column end-of-MIB exhaustion.
- **Unbounded responder and transport work under hostile traffic (#32)** — the responder looped the raw wire `max_repetitions` (100000 varbinds for one missing OID) and kept appending endOfMibView for exhausted repeaters; the UDP receive queue was unbounded. Now: exhausted repeater columns freeze (one endOfMibView each, early stop), effective repetitions are capped by `max_bulk_repetitions`, responses truncate per RFC 3416 §4.2.3 to `max_response_bytes`; the receive queue is bounded (`queue_capacity`, default 1024) with drop counting, a `dropped` counter, rate-limited warnings (one per 5 s), and close() wakes a pending receiver even with a full queue.
- **Invalid v1 traffic and simulation overflow at the responder (#37)** — the v2c responder accepted SNMPv1 requests and would have answered with v2-only exception values; `CounterRule`/`UptimeRule` grew past their wire types' limits and the next response's `ProtocolError` could terminate `serve_forever`. v1 requests are now dropped at the receive boundary; Counter32/Counter64 and TimeTicks wrap at their moduli (a Counter32 at 2³²−1 wraps to 0 on the next read); rule inputs are validated at construction; an unencodable value drops its response instead of killing the service loop.
- **Silent duplicate module declarations (#38)** — two bundle JSON files declaring the same module name silently overwrote each other (file order decided resolution). `load_bundle` now raises `BundleValidationError` naming the module and both conflicting paths; same-file manifest references still dedupe.

### Changed

- **Tag releases gate on the full CI quality suite (#39)** — the release workflow previously ran only pytest before publishing. Quality gates (ruff, format, strict mypy, 3.10–3.13 test matrix with ≥95% coverage, live snmpd suite) are extracted into a reusable `quality.yml` invoked by both main-branch CI and tags; the tag path adds a wheel smoke job that installs the built wheel and fails unless the installed version matches the tag. Publish provably cannot start unless every gate passed. Release checklist updated (trishul-smi pairing 0.5.0 → 0.5.2).

### Added

- Responder bounding options: `max_bulk_repetitions` (default 1000) and `max_response_bytes` (default 65535) on `V2cResponder`; `queue_capacity` (default 1024), `dropped`, and `clock` on `UdpServer`.
- `WalkError` (`trishul_snmp.manager.walk`) raised for nonzero walk error-status responses; `walk_subtree` accepts a `v1` keyword (SNMPv1 noSuchName termination handling — set automatically by `V1Manager.walk`).
- Internal-seam keywords with behavior-preserving defaults: `codec` on `decode_v3_notification_message` and `codec`/`engine_time` on `encode_discovery_report`/`encode_inform_response` (listener key-cache reuse and engine-time advancement, #33); `RequestDispatcher.release_request()` and the `issued_request_ids` property (#35).

### Tests

- Regression coverage for every fix: cross-padding 3DES-EDE vectors (zero-pad 1–8 bytes, PKCS#7 roundtrip, wrong-key rejection), OID 2.39/2.40/2.47/2.48/2.100 round trips and external BER vectors, dispatcher ID lifecycle (send-only/failure/cancellation/retry), walk tooBig/genErr visibility and two-column v1 bulk ordering, GETBULK exhaustion/clamp/truncation and queue overflow/shutdown, counter/timeticks rollover, v1 responder rejection, duplicate module rejection, fake-clock engineTime advancement at 0/149/151 s, and localized-key cache reuse.
- snmpd live-agent matrix unchanged (31 tests, green); ecosystem validated against `trishul-smi 0.5.2`.

---

## [0.6.1] — 2026-09-28

0.6.0 was published to PyPI unintentionally, in fragments across an interrupted release workflow and its failed re-run; it has been yanked there — the same content ships as 0.6.1.

### Added

- **Rendering fidelity from bundle metadata** — consumes the `trishul-smi` 0.5.2 object-level IR (`enums`, `units`, `constraints`): pysnmp-style enum labels in CLI text output (`IF-MIB::ifOperStatus.1 = up(1)`), BITS values render set bits as space-joined `label(bit)`, and `enum_label`/`units` join the JSON output as additive keys. Enrichment is automatic when the loaded bundle carries the metadata; bundles without it render byte-identically to previous versions (tsmi `#35` consumer follow-up).

### Fixed

- **AES-192/256 privacy key derivation (#30)** — the "Reeder" derivation wrongly extended Ku to the cipher key length before localization (a double extension), breaking every auth-digest ≠ cipher-key-length combination against standard agents ((SHA-256, AES-192), (SHA-224, AES-256), (SHA-384, AES-192), (SHA-512, AES-256) all failed; only 32==32 worked). Corrected to what net-snmp's default `AES-192/256` actually implements — draft-blumenthal-aes-usm-04 3.1.2: plain RFC 3414 localization, then truncate the localized key to the cipher length, or extend the localized key when the auth digest is shorter. Verified byte-exact against net-snmp 5.9.4 persistent-store ground-truth keys and by live-agent GETs for all combinations. The "Reeder" naming was a misattribution: no Reeder AES extension exists in the IETF archive; the Reeder-style chain applies to 3DES-EDE only.
- **3DES-EDE key derivation for short-digest auth** — now the draft-reeder-snmpv3-usm-3desede-00 chained password-to-key algorithm for digests < 32 octets (Appendix B test vectors byte-exact); plain RFC 3414 localization for SHA-256/384/512.
- **Walk termination hardening (#25)** — walks now deduplicate repeated rows and continue (a duplicate previously truncated the walk silently); a response echoing the requested OID is dropped instead of being accepted as a phantom row; zero-progress responses terminate the walk. Looping is impossible by construction.
- **`_import_3des_algorithm` on cryptography ≥ 41** — the lazy `__getattr__` deprecation shim broke the TripleDES lookup (latent `KeyError`); resolved via `getattr`.
- **CI snmpd crypto matrix** — the v3 matrix now runs the intended AES-192/256 combinations (the temporary AES-128 workaround from the #27 work is gone), each live-verified.

### Tests

- snmpd integration suite 5 → 31 tests: v1 ops (GET/GETNEXT/walk, GETBULK downgrade), v3 SHA-2 matrix, real-agent notifications (v1 trap metadata, v2c trap, inform with ACK), responder under real `snmpget`/`snmpwalk` clients, VACM restricted-view and v3-only agents (`#26`, `#27`).
- New walk quirk suite (12 tests) driving the real manager/UDP path against a scripted misbehaving agent (`#25`).
- Net-snmp ground-truth KDF vectors, 3DES draft vectors, per-protocol tag-length and SHA-2 notification acceptance pins.
- Skipif-guarded end-to-end test against a real `trishul-smi` 0.5.2 compile.

### Ecosystem

- Validated against `trishul-smi 0.5.2` (13/13 steps; IR additions are additive, `schema_version` stays `1.1`).

---

## [0.5.2] — 2026-09-28

### Fixed

- **USM auth tag truncation (#28)** — RFC 7860 per-protocol truncated MAC lengths on every path: SHA-224 → 16, SHA-256 → 24, SHA-384 → 32, SHA-512 → 48 bytes (MD5/SHA-1 correctly remain 12 per RFC 3414). Previously all protocols used 12 bytes, so v3 SHA-2 requests were rejected by standard agents with `usmStatsWrongDigests` (0/17 combinations accepted against pysnmp 7.1.29 and net-snmp in cross-stack testing) and the listener dropped standard-compliant SHA-2-authed notifications. Fixed end-to-end: `UsmModel` compute/stamp/verify, `notify/v3.py` inbound field-length validation and inform-response placeholder. Wire-verified against a live net-snmp 5.9.4 agent with a positive test (SHA-256/AES-256 GET accepted) and a negative control (forced 12-byte tag → `AuthenticationError`, `usmStatsWrongDigests` counter incrementing).
- **Cross-agent v3 CI case** — the snmpd CI job now runs a live authPriv SHA-256/AES-256 GET against a configured `createUser`/`rouser` (previously v2c-only, the coverage gap that let #28 ship silently).
- **Ecosystem pairing** — validated against `trishul-smi 0.5.2`: 13/13 steps PASS (IR additions are additive; `schema_version` stays `1.1`).

---

## [0.5.1] — 2026-09-24

### Fixed

- **`UsmUser` key-material validation (#16)** — construction-time `ProtocolError` for empty/missing auth/priv key material (messages name the field, the problem, and the protocol) and for localized auth keys of the wrong length (MD5 16 … SHA-512 64). The silent empty-key HMAC misconfiguration is no longer constructible.
- **Engine-recovery latency (#18)** — a `usmStatsNotInTimeWindows` REPORT now surfaces immediately as `EngineRecoveryReportError` (newly exported) instead of costing a full request timeout, and `V3Notifier.send_inform` now retries once after engine re-adoption, matching the manager.
- **v3 listener decode dedup (#17)** — each inbound datagram is BER-decoded exactly once (`V3DecodedDatagram` threaded through verification); previously the v3 path decoded 2–3 times per datagram. No behavior change to drop taxonomy, replay checks, or event payloads.

---

## [0.5.0] — 2026-09-24

### Added

- **SNMPv1 support (#8)** — `V1Manager` (GET/GETNEXT with GETBULK downgraded to GETNEXT loops), `V1Notifier` v1 trap send (enterprise/agent-addr/generic/specific/timestamp), v1 trap receive on the community listener (one allowlist serves both v1 and v2c datagrams), and `decode_notification` v1 support with the trap metadata on `NotificationEvent` and `to_dict()`. CLI: `--snmp-version 1` across manager, trap, listen, and decode-notification commands.
- **USM crypto parity (#10)** — SHA-224/SHA-384/SHA-512 auth (RFC 7860), AES-192/AES-256 privacy with Reeder key derivation, and 3DES-EDE privacy. Blumenthal (RFC 8963) variants remain deferred.
- **Listener observability (#9)** — shared `DropReason` taxonomy (including the v0.4.3 replay verdicts), drop counters (`dropped`, `drop_counts`), rate-limited warning logging, and `on_error` callbacks on both the community and v3 listeners.
- **Decoder fuzz/property tests and snmpd CI** — `hypothesis` property tests asserting the BER decoder never crashes on arbitrary input (no decoder bugs found), plus snmpd-backed live integration tests (`pytest -m snmpd`) with a dedicated CI job.

### Known limitations

- **DES-CBC (#11) remains unimplemented** — empirically blocked: the `cryptography` backend (48.0.0) exposes no single-DES primitive (TripleDES only). `PrivProtocol.DES` and the CLI `--priv-protocol des` selection fail fast with accurate errors instead of wire-time surprises.
- SNMPv1 has no inform operations; `inform --snmp-version 1` fails fast.

---

## [0.4.3] — 2026-09-24

### Fixed

- **USM session state (#12)** — RFC 3414 key derivation is now cached per user/engine instead of re-running the 1 MiB password-to-key loop for every message; engine time advances monotonically after discovery; and a `usmStatsNotInTimeWindows` REPORT now triggers engine re-adoption with a single automatic manager retry instead of leaving the session permanently broken.
- **v3 listener replay protection (#13)** — the v3 notification path now enforces RFC 3414 §3.2.7 receive checks (engine boots/time window plus a bounded per-user salt cache). Replayed traps are dropped and replayed informs are no longer acknowledged.
- **Wire codec hardening (#14)** — unsigned integer ranges are validated on encode and decode (Counter32/Gauge32/TimeTicks ≤ 2^32-1, Counter64 ≤ 2^64-1), non-minimal unsigned BER is rejected, OID arc overflow raises `ProtocolError` instead of `ValueError`, and non-UTF-8 community strings round-trip via latin-1 fallback.
- **Dispatcher robustness (#15)** — malformed datagrams no longer abort in-flight requests for v2c (matching v3 behavior), request IDs are urandom-derived per RFC 3412, and per-request deadlines cannot be extended by junk datagrams.

### Added

- **Bundle schema-version gate** — `schema_version` above the supported maximum (`1.1`) is rejected at load time (module payloads and `manifest.json`) with an actionable error, implementing the consumer-side half of the documented `tsmi` bundle-compatibility policy.
- **`trishul-snmp` CLI entry point** — the package now installs both `tsnmp` and `trishul-snmp` console scripts targeting the same CLI.

### Changed

- CLI usage strings now display the invoked command name (`tsnmp` or `trishul-snmp`).

### Compatibility

- Validated end-to-end against `trishul-smi 0.5.0` via `scripts/validate_ecosystem.py` (compile, bundle contract, runtime load, CLI translate, live agent, notification, responder).

---

## [0.4.2] — 2026-06-05

### Added

- **SNMPv3 notification listener** — `V3NotificationListener` now handles one configured USM user, inbound auth/decrypt, discovery REPORT replies for notifier engine discovery, and automatic v3 inform acknowledgement.
- **Offline SNMPv3 notification decode** — `decode_notification(..., user=...)` and `tsnmp decode-notification --snmp-version 3` now support strict USM-backed v3 notification decode.

### Changed

- **Notification event model and rendering** — `NotificationEvent` now carries additive v3 metadata (`username`, `security_level`, context engine/name, authoritative engine state); CLI text/JSON rendering stays stable for v2c and emits the extra v3 metadata when present.
- **CLI inbound notification coverage** — `tsnmp listen --snmp-version 3` now routes through `V3NotificationListener` and requires explicit `--local-engine-id`, `--local-engine-boots`, and `--local-engine-time`.

---

## [0.4.1] — 2026-06-01

### Added

- **Sender-authoritative SNMPv3 traps** — `UsmLocalEngine` is now public and `V3Notifier.send_trap()` is supported when the caller supplies explicit local authoritative engine state (`engine_id`, `engine_boots`, `engine_time`).
- **SNMPv3 live CLI support** — `tsnmp` now supports SNMPv3 `get`, `getnext`, `getbulk`, `walk`, `bulkwalk`, `trap`, and `inform` through explicit `--snmp-version {2c,3}` selection.
- **CLI SNMPv3 security parsing** — `--username`, auth/priv protocol and secret inputs, `--context-name`, and trap-only `--local-engine-*` options are now validated before any network I/O.

### Changed

- **`V3Notifier` behavior** — `send_inform()` discovers peer engine state lazily on first use, while trap-capable notifiers no longer depend on a discovery roundtrip during `open()`.
- **CLI error handling** — missing `[v3]` extras for privacy/authPriv workflows now surface as ordinary CLI errors with the install hint instead of a Python traceback.
- **Documentation and release guidance** — package docs now describe the shipped SNMPv3 CLI surface and the `V3Notifier.send_trap()` local-engine requirement.

### Known limitations

- `listen` and `decode-notification` remain SNMPv2c-only in `0.4.1`; SNMPv3 inbound/offline notification work is deferred to `0.4.2`.
- DES-CBC privacy remains deferred; `PrivProtocol.DES` is retained only for wire-level identification and still raises `ProtocolError` at runtime.

---

## [0.4.0] — 2026-05-28

### Added

- **SNMPv3 USM** — full noAuthNoPriv, authNoPriv (HMAC-MD5 / SHA-1 / SHA-256), and authPriv (AES-128-CFB) support. DES-CBC intentionally omitted — broken cipher, not present in `cryptography>=41`.
- **Engine discovery** — `UsmModel.prepare(dispatcher)` sends an RFC 3414 probe and caches engineID / engineBoots / engineTime; `SnmpSession.open()` awaits it automatically when the security model exposes the method.
- **`V3Manager`** — thin subclass of `SnmpManager` that accepts a `UsmUser` and wires a `UsmModel` internally, mirroring the `V2cManager` pattern.
- **`V3Notifier`** — `send_inform()` supported; `send_trap()` raises `ProtocolError`. SNMPv3 traps require the sender's own authoritative engine state (RFC 3412 §7.1.9), which is unavailable after engine discovery against the receiver.
- **`AuthenticationError`** — new exception raised on HMAC verification failure; subclass of `ProtocolError`.
- **`cryptography>=40` optional extra** — `pip install trishul-snmp[v3]`; the package imports and works without it, `noAuthNoPriv` and `authNoPriv` stay available, and privacy/authPriv calls fail with a clear install hint when the extra is absent.

### Changed

- **CI and release workflows** now install `.[dev,v3]` so the full test suite runs with crypto support.
- **`dispatcher.py`** gained `send_raw_and_receive(data) -> bytes` for the USM discovery path; never used by normal `send_pdu` / `send_only` flows.

---

## [0.3.1] — 2026-05-15

### Fixed

- **`from_bundle()` now assigns simulation rules for dynamic syntax types** — counters (`Counter32`, `Counter64`, and variants) get a `CounterRule` that increments on every poll, timetick/timestamp syntaxes (`TimeTicks`, `TimeStamp`, `TimeInterval`) get an `UptimeRule`, and gauges (`Gauge32`, `Unsigned32`) get a `RandomNumericRule(min=0, max=1000)`. Previously all three were frozen at `0` as static values, making the simulator non-responsive over time.

---

## [0.3.0] — 2026-05-15

### Added

- **Simulation rule engine** — `CounterRule`, `RandomNumericRule`, `UptimeRule`, and `TimestampRule` let `InMemoryObjectSource` serve dynamic OID values (monotonically-increasing counters, random gauges, auto-incrementing timeticks, epoch timestamps) without any application-side callback code. The `SimulationRule` protocol is public for custom rules.
- **`InMemoryObjectSource.from_bundle()`** — class method that auto-populates a source from a `MibBundle`, generating scalar `.0` instances and column instances up to `max_instances`, with syntax-appropriate default values and optional deprecated-object filtering.
- **`MibBundle` iteration helpers** — `iter_objects()`, `iter_notifications()`, and `search()` allow callers to iterate or substring-search bundle nodes in memory without a separate database, enabling browser UIs and catalog features to query the bundle directly.
- **`NotificationEvent.to_dict()`** — returns a fully JSON-safe `dict` representation of a notification event, including varbinds and member bindings, suitable for WebSocket broadcast or storage without additional application-side serialization.

---

## [0.2.0] — 2026-05-08

### Added

- **SNMPv2c notification runtime** — `V2cNotifier` now supports outbound trap and inform send, and `V2cNotificationListener` supports inbound trap/inform receive with automatic inform acknowledgement.
- **Offline notification decode** — `decode_notification()` turns captured BER payloads into the same public `NotificationEvent` model used by the live listener.
- **Narrow read-only responder / simulator** — `V2cResponder`, `InMemoryObjectSource`, and `CallbackObjectSource` now cover `GET`, `GET_NEXT`, and `GET_BULK` for tests, demos, and simulator-style use.
- **Ecosystem validation harness** — `scripts/validate_ecosystem.py` now creates an isolated venv, validates `tsmi` CLI bundle output, exercises live manager flows against a real agent, and checks local notification and responder behavior end to end.

### Changed

- **Notification metadata retention and rendering** — `NotificationEvent` now carries notification OID/name/description, uptime, and declared member bindings derived from compiled JSON metadata when available.
- **CLI surface expanded** — `tsnmp` now includes `trap`, `inform`, `listen`, and `decode-notification` in addition to the manager polling commands.
- **Documentation refreshed for the current runtime surface** — README and package docs now describe notification and responder support rather than a manager-only baseline.
- **Release validation guidance expanded** — the release checklist now includes the dedicated ecosystem validation flow and host MIB directory guidance for real-world pairing checks.

---

## [0.1.1] — 2026-05-07

### Added

- **Live benchmark harness** — `scripts/benchmark_snmpd.py` compares raw vs enriched API and CLI paths against a live SNMP agent.
- **Alias-policy regression fixtures** — dedicated tests now separate `tsmi` sidecar contract validation from `tsnmp` display-policy behavior.

### Changed

- **Canonical display rendering for scalar instance aliases** — numeric translation and enrichment now prefer `MODULE::symbol.0` when an exact `.0` alias is an `OBJECT IDENTIFIER` for a scalar `OBJECT-TYPE`, without changing low-level exact lookup semantics.

---

## [0.1.0] — 2026-05-07

### Added

- **Async-first SNMPv2c manager runtime** — `V2cManager` is the primary public API.
- **Read-only manager operations** — `get`, `get_next`, `get_bulk`, `walk`, and `bulkwalk`.
- **In-tree wire codec** — BER / ASN.1 / SNMPv2c message and PDU encode/decode.
- **UDP transport and request dispatcher** — timeout, retry, community filtering, and request-id matching.
- **Optional compiled-JSON bundle loading** — single module JSON file or directory of module JSON files.
- **Optional symbolic translation and response enrichment** — bundle-backed input resolution and display rendering.
- **Thin CLI** — `translate`, `get`, `getnext`, `getbulk`, `walk`, `bulkwalk`, and `version`.
- **Project automation** — CI, release workflow, and package documentation baseline.

### Known limitations

- manager-only
- SNMPv2c-only
- read-only operations only
- package-first Python API first, CLI second
- no raw MIB ingestion or runtime compiler dependency
- no public generic JSON normalization layer for foreign schemas

See [v0.1.0 release notes](archive/v0.1.0.md) for the fuller
release summary.
