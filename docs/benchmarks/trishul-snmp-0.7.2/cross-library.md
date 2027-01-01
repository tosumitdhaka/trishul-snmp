# 0.7.2 historical cross-library comparisons

## Historical Environment & Methodology

- **Packages:** `trishul-snmp 0.7.2` (`trishul-snmp[v3]`), `pysnmp 7.1.32`, `pyasn1 0.6.5`, `cryptography 51.0.1`, Net-SNMP `5.9.3`
- **Runtime:** CPython `3.11.2`, isolated virtualenv (no external `PYTHONPATH`)
- **Hardware / OS:** Linux `6.12.105+` (`x86_64`), Intel Xeon 6985P-C (2 vCPUs)
- **Out-of-process loopback responders (`127.0.0.1`):**
  - **SNMPv2c (`V2cResponder`):** 1,000 OIDs — 200 mixed-type OIDs under `1.3.6.1.4.1.99999.1.1.{1..200}` (cycling `OctetString`, `Integer32`, `Counter32`, `Gauge32`, `TimeTicks`) plus 800 trailing OIDs under `1.3.6.1.4.1.99999.2.1.{1..800}` so every walk terminates cleanly at the subtree boundary.
  - **Multi-host fleet:** 16 distinct `V2cResponder` ports in a background process, polled concurrently via `SnmpClientPool` (`socket_count == 1`) vs. a single shared `pysnmp` `SnmpEngine` with 16 `UdpTransportTarget` instances.
  - **SNMPv3 `authPriv`:** Separate-process live `pysnmp` command responder configured with `HMAC-SHA-256` (`USM_AUTH_HMAC192_SHA256`) and `AES-128-CFB` (`USM_PRIV_CFB128_AES`), queried by both `trishul-snmp` and `pysnmp`.
- **Sampling & Fairness:** Warmup iterations precede every timed block. `pysnmp` runs with `lookupMib=False` (numeric mode) and reuses `SnmpEngine` + transport/auth objects in hot tests. OS RSS (`ru_maxrss`) and `tracemalloc` peak heap are measured in clean standalone subprocesses (median of 5 runs).

---

## Startup & Memory

PEP 562 lazy imports in `trishul_snmp/__init__.py` avoid eagerly loading `asyncio`, transport, responder, notification, MIB, or USM modules on `import trishul_snmp`.

| Workload | Median / p95 (ms) | Peak `tracemalloc` (MiB) | Peak OS RSS (MiB) | Notes |
|---|---:|---:|---:|---|
| Empty Python (`pass`) | 8.27 / 8.47 | 0.00 | 7.63 | CPython 3.11 baseline (n=20) |
| `import trishul_snmp` (`0.7.2` lazy) | **16.96** / 17.44 | **0.66** | **9.48** | **5.48× faster** & **15.4× lower** heap than `pysnmp` |
| `from trishul_snmp import V2cManager` | 77.91 / 79.34 | 7.50 | 21.38 | **1.19× faster**, 8.9 MiB lower RSS than `pysnmp` |
| `import pysnmp.hlapi.v3arch.asyncio` (`7.1.32`) | 92.92 / 94.06 | 10.16 | 30.27 | Eagerly loads ASN.1, MIB, and engine machinery |
| Active workload (`trishul-snmp 0.7.2`)* | — | **3.35** | **22.65** | **2.91× lower** heap, **37.7% lower** OS RSS |
| Active workload (`pysnmp 7.1.32`)* | — | 9.74 | 36.33 | 5× `bulkwalk` (200 OIDs) + 10× 16-concurrent `GET` |

*\*Active workload `tracemalloc` starts after `import asyncio` in both runners to isolate library + workload heap; OS RSS covers the full process.*

---

## Python API (`trishul-snmp 0.7.2` vs `pysnmp 7.1.32`)

All hot workloads reuse an open client/engine (`V2cManager` / `V3Manager` / `SnmpClientPool` vs. `SnmpEngine`).

| Operation | `trishul-snmp 0.7.2` med / p95 (ms) | `trishul-snmp` ops/s | `pysnmp 7.1.32` med / p95 (ms) | Speedup |
|---|---:|---:|---:|---:|
| v2c `GET` 1 OID (hot) | **0.111** / 0.141 | **9,019** | 0.593 / 0.685 | **5.34×** |
| v2c `GET` 1 OID (cold setup+call) | **0.295** / 0.700 | **3,391** | 50.321 / 59.632 | **170.6×** |
| v2c `GET` 10 OIDs in 1 PDU (hot) | **0.219** / 0.266 | **4,573** | 1.961 / 2.222 | **8.97×** |
| v2c `GET` 16 concurrent (`asyncio.gather`) | **0.925** / 1.024 | **17,300 req/s** | 7.948 / 8.503 *(2,013 req/s)* | **8.59×** |
| v2c **16-host fleet (`SnmpClientPool`, 1 sock; historical)** | **0.873** / 0.966 | **18,321 req/s** | 8.022 / 8.296 *(1,995 req/s)* | **9.19×** |
| v2c `GETBULK` (`max_rep=25`, hot) | **0.251** / 0.266 | **3,978** | 1.881 / 2.002 | **7.48×** |
| v2c `bulkwalk` 200 OIDs (`-Cr25`, hot) | **2.384** / 2.652 | **419** | 18.618 / 19.479 | **7.81×** |
| v2c `walk` (`GETNEXT`) 200 OIDs (hot) | **22.582** / 23.586 | **44.3** | 124.634 / 139.006 | **5.52×** |
| v3 `authPriv` `GET` (cold: disc + KDF) | **3.304** / 3.636 | **303** | 62.063 / 78.370 | **18.79×** |
| v3 `authPriv` `GET` (warm: cached keys) | **0.997** / 1.149 | **1,003** | 1.921 / 2.171 | **1.93×** |

### Historical fleet comparisons

The [historical 0.7.3 README](https://github.com/tosumitdhaka/trishul-snmp/blob/6458689a3c2ac7f6f902d695d03af66d651ec919/README.md#performance--benchmarks) reports **4.6×** (8,144 vs
1,783 requests/s). The 16-host row above reports **9.19×** (18,321 vs 1,995
requests/s). They are separate historical measurements, not two summaries of
the same run. Neither paired comparison is reproducible from the checked-in
harness. The `loopback_conc16_get` case sends 16 concurrent requests to **one**
endpoint using trishul-snmp only; it is not a substitute for a 16-host run
against both clients.

---

## CLI (`tsnmp 0.7.2` vs `pysnmp` wrapper vs Net-SNMP C)

Each measurement spawns a fresh OS subprocess against the separate-process 1,000-OID v2c responder (15 runs after 3 warmups). The `pysnmp` column uses a minimal `asyncio` wrapper script around `pysnmp.hlapi.v3arch.asyncio`.

| Command | `tsnmp 0.7.2` med / p95 (ms) | `pysnmp 7.1.32` wrapper (ms) | Net-SNMP `5.9.3` C (ms) | `tsnmp` vs `pysnmp` |
|---|---:|---:|---:|---:|
| `version` | **17.60** / 17.93 *(was 98.15 in 0.7.0)* | — | **1.46** (`snmpget --version`) | — |
| `--help` | **24.53** / 25.58 *(was 97.96 in 0.7.0)* | — | — | — |
| `get` (1 OID) | **85.12** / 86.86 | 146.31 / 150.50 | **2.97** (`snmpget`) | **1.72× faster** |
| `bulkwalk` (200 OIDs, `-Cr25`) | **94.22** / 114.33 | 182.05 / 188.48 | **6.21** (`snmpbulkwalk`) | **1.93× faster** |
| `walk --no-bulk` (200 OIDs) | **129.50** / 140.75 | 307.81 / 325.48 | **17.13** (`snmpwalk`) | **2.38× faster** |

---

## Honest Engineering Notes

- **Where Net-SNMP C tools win:** For one-shot shell commands (`snmpget`, `snmpwalk`, `snmpbulkwalk`), compiled C binaries finish in 1.5–17.1 ms because they pay zero CPython interpreter startup or `asyncio` import cost. `tsnmp get` (85.1 ms) and `tsnmp bulkwalk` of 200 OIDs (94.2 ms) take almost the same wall time: ~78 ms is Python + `asyncio` + manager import, while the SNMP wire exchange itself takes < 3 ms. For tight bash loops, Net-SNMP C tools remain the right choice.
- **Where `trishul-snmp` wins:** Inside any long-lived Python process (async pollers, telemetry collectors, FastAPI/asyncio services, test harnesses, or simulators), `trishul-snmp` avoids per-call engine initialization overhead, multiplexes concurrent requests and multi-host fleets (`SnmpClientPool`) over a single `DatagramProtocol` socket (`O(1)` FDs), and uses a flat-buffer BER/ASN.1 codec—delivering **5.3× to 9.2×** higher hot v2c throughput in the historical comparison (**18,321 req/s** across 16 hosts), **18.8×** faster cold v3 `authPriv`, and **37.7% lower** OS RSS than `pysnmp 7.1.32`.
- **Where `pysnmp` wins:** `pysnmp` has a much broader legacy feature set, including on-the-fly SMIv1/SMIv2 MIB compilation via `pysmi`, a full SNMPv3 command responder/agent engine with VACM, AgentX support, and decades of workarounds for obscure legacy devices. `trishul-snmp` intentionally separates MIB compilation into `trishul-smi` (`tsmi`) and focuses on a fast, strictly typed async runtime.
- **Reproducing locally:** Run the repo's in-tree microbenchmarks with `PYTHONPATH=. python3 scripts/benchmark_hotpaths.py` (no external responder required; use `--responder-only` for the offline v2c builder) or live `snmpd` benchmarks with `python3 scripts/benchmark_snmpd.py`.
