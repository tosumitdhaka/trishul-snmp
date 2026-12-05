# Benchmarks

Verified performance measurements comparing `trishul-snmp 0.7.1` against `pysnmp 7.1.32` (latest PyPI) and Net-SNMP `5.9.3` C CLI tools (`snmpget`, `snmpwalk`, `snmpbulkwalk`).

Every timed workload verifies exact OID and value equivalence across all compared implementations before measurement begins.

---

## Environment & Methodology

- **Packages:** `trishul-snmp 0.7.1` (`trishul-snmp[v3]`), `pysnmp 7.1.32`, `cryptography 51.0.1`, Net-SNMP `5.9.3`
- **Runtime:** CPython `3.11.2`, isolated virtualenv (no external `PYTHONPATH`)
- **Hardware / OS:** Linux `6.12.105+` (`x86_64`), Intel Xeon 6985P-C (2 vCPUs)
- **Responders:**
  - **SNMPv2c:** Local out-of-process `V2cResponder` on `127.0.0.1` serving 200 synthetic OIDs (`1.3.6.1.4.1.99999.1.1` through `.200`, alternating `OctetString` and `Integer32`) plus a trailing sentinel OID (`1.3.6.1.4.1.99999.9.1`) so every walk terminates on the exact same 200 varbinds.
  - **SNMPv3 `authPriv`:** Local out-of-process `pysnmp` SNMPv3 command responder on `127.0.0.1` configured with `HMAC-SHA-256` (`usmHMAC192SHA256AuthProtocol`) and `AES-128-CFB` (`usmAesCfb128Protocol`).
- **Sampling:** Warmup iterations precede every timed block. Subprocess benchmarks report median and p95 across 11–15 fresh processes; Python API benchmarks report median and p95 across 20–200 iterations. Memory is peak RSS (`resource.getrusage(RUSAGE_SELF).ru_maxrss`) across 5 fresh subprocesses.

---

## Startup & Memory

PEP 562 lazy imports in `trishul_snmp/__init__.py` (introduced in `0.7.1`) avoid eagerly loading `asyncio`, transport, responder, notification, MIB, or USM modules on `import trishul_snmp`.

| Import / Baseline | Median (ms) | p95 (ms) | Peak RSS (MiB) | Notes |
|---|---:|---:|---:|---|
| Empty Python (`python -c "pass"`) | 9.01 | 10.22 | 21.91 | CPython 3.11 baseline |
| `import trishul_snmp` (`0.7.1` lazy) | **18.36** | 19.02 | **21.91** | **6.3× faster** than `pysnmp`; down from 83.22 ms in `0.7.0` |
| `from trishul_snmp import V2cManager` | 89.12 | 90.70 | **21.91** | **1.3× faster** & 8.4 MiB lower RSS than `pysnmp` |
| `import pysnmp.hlapi.v3arch.asyncio` (`7.1.32`) | 114.79 | 122.46 | 30.34 | Eagerly loads ASN.1, MIB, and engine machinery |

---

## Python API (`trishul-snmp 0.7.1` vs `pysnmp 7.1.32`)

All v2c tests run against the same local UDP responder; v3 `authPriv` tests run against the same live `pysnmp` v3 command responder.

| Operation | `trishul-snmp 0.7.1` median (ms) | `trishul-snmp` p95 (ms) | `pysnmp 7.1.32` median (ms) | `pysnmp` p95 (ms) | Speedup |
|---|---:|---:|---:|---:|---:|
| v2c `GET` 1 OID (warm) | **0.132** | 0.161 | 0.671 | 1.017 | **5.1×** |
| v2c `GET` 1 OID (cold / fresh client) | **0.331** | 0.637 | 61.742 | 133.884 | **186.5×** |
| v2c `GET` 10 OIDs (single PDU) | **0.316** | 0.366 | 2.272 | 2.861 | **7.2×** |
| v2c `GET` 16 concurrent (`asyncio.gather`) | **1.093** | 1.216 | 8.788 | 9.468 | **8.0×** |
| v2c `GETBULK` (25 repetitions) | **0.383** | 0.481 | 3.239 | 3.559 | **8.5×** |
| v2c `bulkwalk` 200 OIDs (`max_rep=25`) | **3.671** | 4.267 | 29.051 | 46.047 | **7.9×** |
| v2c `walk` 200 OIDs (`GETNEXT`) | **28.216** | 29.990 | 136.016 | 139.440 | **4.8×** |
| v3 `authPriv` `GET` (cold: discovery + KDF) | **3.842** | 4.207 | 79.288 | 117.201 | **20.6×** |
| v3 `authPriv` `GET` (warm: cached keys) | **1.047** | 1.638 | 2.333 | 2.743 | **2.2×** |

---

## CLI (`tsnmp 0.7.1` vs `pysnmp` wrapper vs Net-SNMP C)

Each measurement spawns a fresh OS subprocess against the local v2c responder (`200` OIDs for walk tests). The `pysnmp` column uses a minimal `asyncio` wrapper script around `pysnmp.hlapi.v3arch.asyncio`.

| Command | `tsnmp 0.7.1` median (ms) | `pysnmp 7.1.32` wrapper (ms) | Net-SNMP `5.9.3` C (ms) | `tsnmp` vs `pysnmp` |
|---|---:|---:|---:|---:|
| `version` | **20.83** *(was 98.15 in 0.7.0)* | — | 1.61 (`snmpget --version`) | — |
| `--help` | **28.85** *(was 97.96 in 0.7.0)* | — | — | — |
| `get` (1 OID) | **113.43** | 191.01 | 3.86 (`snmpget`) | **1.7× faster** |
| `bulkwalk` (200 OIDs, `-Cr25`) | **114.37** | 223.89 | 6.42 (`snmpbulkwalk`) | **2.0× faster** |
| `walk --no-bulk` (200 OIDs) | **154.14** | 337.29 | 20.56 (`snmpwalk`) | **2.2× faster** |

---

## Honest Engineering Notes

- **Where Net-SNMP C tools win:** For one-shot shell commands (`snmpget`, `snmpwalk`, `snmpbulkwalk`), compiled C binaries finish in `1.6–20.6 ms` because they pay zero CPython interpreter startup or `asyncio` import cost. Notice that `tsnmp get` (`113.4 ms`) and `tsnmp bulkwalk` of 200 OIDs (`114.4 ms`) take almost the same wall time: ~110 ms is Python + `asyncio` + manager module import, while the SNMP wire exchange itself takes `< 4 ms`. If you need sub-10 ms one-shot shell invocations in tight bash loops, Net-SNMP C tools remain the right choice.
- **Where `trishul-snmp` wins:** Inside any long-lived Python process (async pollers, telemetry collectors, FastAPI/asyncio services, test harnesses, or simulators), `trishul-snmp` avoids per-call engine initialization overhead, multiplexes concurrent requests over a single `DatagramProtocol` socket, and uses a lightweight in-tree BER/ASN.1 codec—delivering **2.2× to 186×** lower latency than `pysnmp` with ~28% lower baseline memory (`21.9 MiB` vs `30.3 MiB`).
- **Where `pysnmp` wins:** `pysnmp` has a much broader legacy feature set, including on-the-fly SMIv1/SMIv2 MIB compilation via `pysmi`, a full SNMPv3 command responder/agent engine with VACM, AgentX support, and decades of workarounds for obscure legacy devices. `trishul-snmp` intentionally separates MIB compilation into `trishul-smi` (`tsmi`) and focuses on a fast, strictly typed async runtime.
- **Reproducing locally:** You can also run the repo's in-tree microbenchmarks with `python3 scripts/benchmark_hotpaths.py` (no external responder required) or live `snmpd` benchmarks with `python3 scripts/benchmark_snmpd.py`.
