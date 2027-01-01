
# Home Assistant Core SNMP Parity Requirements (#124)

Tracking the remaining pre-PR requirements for migrating `home-assistant/core` (`homeassistant/components/snmp/`, currently `pysnmp==7.1.38`) and downstream `bieniu/brother` to `trishul-snmp`.

**Completed:**
- [x] Python 3.14 & 3.15 support in `pyproject.toml` and CI (complete on both `trishul-snmp` and `trishul-smi`).

## Scope & Acceptance Criteria

### 1. Surface non-time-window `REPORT` PDUs as typed exceptions
- **Files:** `trishul_snmp/security/usm.py` (`_handle_inbound_report`), `trishul_snmp/transport/dispatcher.py`, `trishul_snmp/transport/pool.py`
- Export a typed `ReportError` carrying `report_oid: str` (and optional counter value) for:
  - `snmpUnknownContexts` (`1.3.6.1.6.3.12.1.5.*`)
  - `usmStatsUnknownUserNames` (`1.3.6.1.6.3.15.1.1.3.0`)
  - `usmStatsWrongDigests` (`1.3.6.1.6.3.15.1.1.5.0`)
  - `usmStatsDecryptionErrors` (`1.3.6.1.6.3.15.1.1.6.0`)
  - `usmStatsUnsupportedSecLevels` (`1.3.6.1.6.3.15.1.1.1.0`)
  - Unexpected `REPORT` OIDs.
- Resolve matching in-flight futures immediately for RFC 3414 §7.2.7.2 unauthenticated `REPORT` PDUs matched by `msg_id`; continue dropping unmatched/spoofed packets.

### 2. Fail-fast propagation for matched-`msg_id` `ProtocolError` and `AuthenticationError`
- **Files:** `trishul_snmp/transport/pool.py`, `trishul_snmp/transport/dispatcher.py`
- Resolve the matching pending future immediately when decoding/USM verification raises `ProtocolError` or `AuthenticationError` for a known in-flight `msg_id`.
- Continue dropping unmatched/spoofed packets.

### 3. Optional legacy single-DES privacy (`PrivProtocol.DES`)
- **Files:** `trishul_snmp/security/usm.py`, `trishul_snmp/security/usm_crypto.py`
- Implement a pure-Python RFC 3414 DES-CBC fallback (documented as legacy-only, zero new C/OpenSSL dependencies) so HA Core's `"des": "usmDESPrivProtocol"` configs and tests pass.
- Add RFC 3414 / Net-SNMP known-answer test vectors and a loopback v3 `authPriv` (DES) round-trip test.

### 4. Lazy default standard-IETF MIB bundle for symbolic OID resolution
- **Files:** `trishul_snmp/_runtime.py` (`normalize_targets`)
- Bundle a lightweight pre-compiled JSON MIB bundle (generated offline via `trishul-smi`) for `SNMPv2-MIB`, `IF-MIB`, `IP-MIB`, `HOST-RESOURCES-MIB`, and `RFC1213-MIB`.
- **Invariant:** Load strictly lazily on symbolic OIDs only; default numeric-OID construction, `open()`, and `GET`/`WALK` must perform **zero** scoped MIB-artifact file reads.

### 5. Nice-to-Have & Benchmark Parity Polish
- Expose optional `context_engine_id: bytes | None = None` on `V3Manager`, `UsmModel`, and `SnmpClientPool`.
- Export `Unsigned32Value` alias/helper (tag `0x42`) from package root for HA Core `switch.py` mapping.
- Verify and test that `V2cManager.walk()` and `bulk_walk()` raise on non-zero `error_status` / `error_index` consistently with `get()`.
- Update `README.md` / `docs/benchmarks.md` links to reference `tosumitdhaka/trishul-snmp-bench` cleanly.
