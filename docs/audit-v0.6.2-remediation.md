# v0.6.2 Comprehensive Audit & v0.7.0 Remediation Tracker

Baseline commit: `1b01976` (`v0.6.2`)
Target release: `v0.7.0`
Parent integration branch: `release/v0.7.0`

## Baseline Verification (`v0.6.2`, Python 3.11.2)

- Unit/integration tests: **783 passed, 31 skipped** (`@pytest.mark.snmpd`), **96.86% coverage**
- `ruff check trishul_snmp tests scripts`: 0 errors (base ruleset `E, F, I, B, UP, N`); 33 findings under expanded ruleset (`S, SIM, PERF, RUF, C90, PT, ASYNC`)
- `mypy trishul_snmp`: 0 errors (`strict = true`); `mypy scripts`: 6 errors in `scripts/validate_ecosystem.py`
- Hot-path baseline (`PYTHONPATH=. python3 scripts/benchmark_hotpaths.py`):
  - `v2c_encode_1vb`: 11.99 µs/op (83,370 ops/s) | `v2c_decode_1vb`: 9.85 µs/op (101,500 ops/s)
  - `v2c_encode_20vb`: 115.74 µs/op (8,640 ops/s) | `v2c_decode_20vb`: 92.07 µs/op (10,861 ops/s)
  - `v3_wrap_cold_authpriv`: **94,065 µs/op (94.1 ms)** | `v3_wrap_warm_authpriv`: 72.02 µs/op | `v3_unwrap_warm_authpriv`: 50.78 µs/op
  - `mib_lookup_exact_5k`: 1.47 µs/op | `mib_lookup_prefix_5k`: 2.02 µs/op
  - `responder_bulk_load_1500`: 1,511.47 µs | `responder_lookup_exact`: 4.77 µs/op | `responder_get_1vb`: 21.62 µs/op | `responder_getbulk_r25`: 437.64 µs/op
  - `loopback_seq_get`: 152.73 µs/op (6,548 ops/s) | `loopback_conc16_get`: 163.09 µs/op (6,132 ops/s)

## PR 1 — `pr1/p0-wire-usm-security` (Protocol Security & Wire/USM Hardening)

- [x] Add `PduType.REPORT = 0xA8` (`wire/pdu.py`) and remove duplicated ScopedPDU/REPORT decoders in `security/usm.py` and `notify/v3.py`.
- [x] Fix `authPriv` `usmStatsNotInTimeWindows` REPORT decryption in `UsmModel.unwrap_message` (branch on `view.msg_flags[0] & MSG_FLAG_PRIV`, allow cleartext only for authenticated `REPORT`).
- [x] Implement RFC 3414 §3.2.7 timeliness (`±150s`), boot-latch (`2147483647`), and replay/monotonic-advance checks in `UsmModel.unwrap_message` and `_handle_inbound_report`.
- [x] Reject forbidden `noAuthPriv` (`priv=1, auth=0`) in `wire/v3message.py` and `UsmUser.__post_init__`; reject unimplemented `PrivProtocol.DES` at construction; enforce exact `len(received_tag) == tag_len` in `_verify_auth` and `MSG_FLAG_AUTH` parity in `unwrap_message`.
- [x] Fix `V3NotificationListener` `INFORM_REQUEST` authoritative-engine rules (enforce local `engine_id`, local `(boots, time) ± 150s`, emit `usmStatsUnknownEngineIDs` / `usmStatsNotInTimeWindows` REPORTs).
- [x] Fix `V3ReplayGuard` (`noAuthNoPriv` timeliness exemption, `authNoPriv` replay dedup, latched boot rejection, monotonic drift update) and bound `_baselines`/`_salt_caches` with LRU eviction.
- [x] Fix `is_discovery_probe()` / `encode_discovery_report()` to accept standard RFC 3414 empty-varbind discovery probes, set `contextEngineID = local_engine.engine_id`, and maintain a real counter.
- [x] Enforce RFC 3412/3414 integer bounds (`0..2^31-1`) on `msg_id`, `msg_max_size`, `engine_boots`, `engine_time`, `request_id`, `specific_trap`; validate 3DES block alignment (`% 8 == 0`) to prevent uncaught `struct.error`/`ValueError` crashes.
- [x] Harden BER/ASN.1 codec: reject X.690-reserved `0xFF` length, non-minimal base-128 OID arcs & >128 arcs, non-minimal signed integers & out-of-range `Integer32`, and enforce byte-length ceilings before `int.from_bytes`/shifts.
- [x] Enforce version-vs-PDU validation in `wire/message.py` (check version before parsing community/PDU) and wrap `_msg_id_counter` modulo `2^31 - 1`.
- [x] Bound `V2cResponder` with `max_bulk_varbinds`, cap default `max_response_bytes <= 65507` (default `4096`), and enforce `ErrorStatus.TOO_BIG` on `GET`/`GETNEXT`/`SET`.
- [x] Add `repr=False` to `UsmUser.auth_key` / `priv_key`, use `hmac.compare_digest` in `CommunityModel`, and add Hypothesis fuzz tests for SNMPv3 (`decode_v3_message`, `decode_scoped_pdu`, `decode_notification(..., user=...)`).

## PR 2 — `pr2/p1-transport-perf-packaging` (Transport Rewrite, Hot-Path Perf & CI/Packaging)

- [ ] Rewrite `UdpClient` on `loop.create_datagram_endpoint()` (`DatagramProtocol`) for Windows `ProactorEventLoop` compatibility, `getaddrinfo` IPv6→IPv4 fallback, `CancelledError`-safe `open()`, clean `close()`, multi-homed agent support, and `SO_RCVBUF`/`SO_SNDBUF` options.
- [ ] Fix `RequestDispatcher`: keep `request_id` reserved across retries, check `request_id` before `pdu_type`, re-wrap USM PDUs per retry attempt (fresh `msg_id`/`engine_time`/salt), validate `math.isfinite(timeout)`, and add `pending: dict[int, asyncio.Future[Pdu]]` multiplexing.
- [ ] Guard concurrent `open()`/`close()` in `SnmpSession` and wake all concurrent waiters on `UdpServer.connection_lost()`.
- [ ] Vectorize `UsmModel._password_to_ku` via chunked `hashlib` updates (>30× cold speedup) and remove non-thread-safe `warnings.catch_warnings()` in AES-CFB.
- [ ] Replace `@runtime_checkable Protocol` `isinstance(stored, SimulationRule)` in `InMemoryObjectSource` with concrete `isinstance(stored, SnmpValue)` check; make `set_objects()`/`from_bundle()` $O(N \log N)$.
- [ ] Add `__slots__ = ()` to `SnmpValue` base class and reuse singletons for zero-field values.
- [ ] Eliminate double BER encoding in `V2cResponder._truncate_bulk_response` (incremental byte budget), in-place auth stamping in `encode_v3_message`, and redundant TLV re-encoding via `decode_value_from(tag, content)` over `memoryview`.
- [ ] Add `asyncio.gather` concurrency/pipelining tests (16–32 in-flight requests).
- [ ] Add PEP 561 `trishul_snmp/py.typed` + `"Typing :: Typed"`, Hatchling dynamic versioning, and harden `.github/workflows/release.yml` (per-job `permissions`, `concurrency` with `cancel-in-progress: false`, `timeout-minutes`, `twine check` + sdist smoke, pinned Action SHAs).

## PR 3 — `pr3/p2-rfc-mib-responder-cli` (RFC Completeness, MIB/Responder/CLI & Public API)

- [ ] Implement RFC 2579 `DISPLAY-HINT` formatting (integer & octet-string) in `mib/render.py`.
- [ ] Fix `OctetStringValue.to_display_string()` for multiline `\r`/`\n`/`\t` text, fix empty/unlabeled BITS rendering, and apply scalar `.0` resolution in `lookup_metadata()`/`enrich_varbinds()`.
- [ ] Validate `oid_index.json` entries against `node.oid == oid`, enforce deterministic duplicate-OID precedence, reject `bool` in OID/enum checks, fix schema version tuple comparison, wrap loader I/O/decode errors in `BundleValidationError`, and fix `search(..., limit=0)`.
- [ ] Fix `V2cResponder` `noSuchInstance` on `GET`, RFC 3416 §4.2.3 fixed-stride `GETBULK` padding, `genErr` handling on callback/rule exceptions, empty community normalization, `RandomNumericRule` validation, and injectable `rng`/`clock` in simulation rules (removing `time.sleep` from `test_simulation_rules.py`).
- [ ] Fix `V1Notifier.send_trap()` (stop prepending `sysUpTime.0`), implement RFC 3584 v1→`notification_oid`/uptime decoding and version-vs-PDU filtering in `notify/listener.py` & `events.py`.
- [ ] Fix `V1Manager.get_bulk()` (validate `non_repeaters >= 0`, map `error_index`, enrich synthetic `EndOfMibView`, non-increasing guard, batched multi-OID `GETNEXT`).
- [ ] Fix CLI `--community ""` security bypass, add `--community-env` and `--*-key-file`/stdin, add `flush=True` + clean Ctrl-C exit on `tsnmp listen`, fix `parse_snmp_value` whitespace/bounds, fix CLI numeric range validation & JSON output schema (`community`, `context_name`, typed `value`).
- [ ] Export missing public symbols (`TsnmpError`, `WalkError`, `NodeValueMetadata`, `SnmpManager`, `V3Manager`, `UdpServer`, notifier classes) and unify `send_with_engine_recovery()` on `SnmpSession`.

## PR 4 — `pr4/p3-modularization-api-docs` (Modularization, New APIs, Strict Linting & Docs)

- [ ] Split `security/usm.py` into `usm_keys.py`, `usm_crypto.py` (unified `_AuthSpec` table), and `usm.py`.
- [ ] Split `mib/registry.py` deserialization into `mib/schema.py`, add arc-trie `lookup_oid` + validated-OID fast path, single-pass `enrich_varbinds`, and cached reverse enum maps.
- [ ] Split `cli/common.py` into `cli/args.py`, `cli/security.py`, `cli/values.py` and deduplicate `cli/main.py` listen loop & factory helpers.
- [ ] Add `SnmpManager.set()` and streaming `iter_walk()` / `iter_bulkwalk()`.
- [ ] Expand `ruff` lint rules (`S, SIM, PERF, RUF, C90, PT, ASYNC`), replace all 4 production `assert` statements (`S101`), add `scripts/` to CI `ruff`/`mypy`, fix 6 `mypy` errors in `scripts/validate_ecosystem.py`, set `asyncio_default_fixture_loop_scope = "function"`, and guard `hypothesis` with `pytest.importorskip`.
- [ ] Sync `README.md` (`Reeder` → `Blumenthal`), `docs/python-api.md`, `docs/architecture.md`, `docs/configuration.md`, `docs/cli.md`, and `docs/CHANGELOG.md` for `v0.7.0`.
- [ ] Re-run `scripts/benchmark_hotpaths.py` and `scripts/run_release_gate.py` for final pre-release verification.
