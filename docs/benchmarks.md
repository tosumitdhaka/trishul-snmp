# Benchmarks

Historical performance measurements comparing `trishul-snmp 0.7.2` against `pysnmp 7.1.32` and Net-SNMP `5.9.3` C CLI tools (`snmpget`, `snmpwalk`, `snmpbulkwalk`).

For the unreleased 0.7.4 candidate, see the [paired responder measurements](#paired-073-and-074-candidate-results) against 0.7.3. The older cross-library comparisons below report OID and value equivalence checks and were not rerun for 0.7.4.

---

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

The [README](../README.md#performance--benchmarks) reports **4.6×** (8,144 vs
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

## Responder byte-path benchmark

From the repository root:

```sh
PYTHONPATH=. python3 scripts/benchmark_hotpaths.py --responder-only
```

This in-process test measures `V2cResponder._build_response_bytes`, the builder
whose output the UDP responder sends. It starts with a decoded request, so
socket I/O, request decoding and community filtering are outside the timing.
The harness does not encode the returned bytes a second time. GETBULK uses the
same request and 1,500-row integer source in both cases: start after row 750
and request 25 successors. Only the response byte limit changes.

Before timing, the harness compares the decoded reply and its wire bytes with
the expected response, including the ordered OIDs, values, request ID and error
fields. For a capped reply it also verifies that adding the next row would
exceed the byte limit.

Each case runs five times in one process: one warmup, then 200 individually
timed calls per run. Median and nearest-rank p95 are per-call latencies, not
percentiles of batch averages. Peak memory is the `tracemalloc` peak for one
separate, untimed call per run; it excludes fixture setup and is not process RSS.
The command emits JSON with every run and the verified reply sizes.

### Paired 0.7.3 and 0.7.4 candidate results

On 2026-12-28 we compared the **same three in-process v2c replies** on
[main, 0.7.3 (A)](https://github.com/tosumitdhaka/trishul-snmp/commit/c0ad9a1719ce7ebbb4dd158fab5adfe278153e49)
and the [unreleased 0.7.4 candidate (B)](https://github.com/tosumitdhaka/trishul-snmp/commit/ed95873104d56fe8e536958464d3665795f793a2).
Both ran the candidate's corrected `--responder-only` harness, not A's older
harness. That matters: only the former times the encoded bytes sent by the
responder without a second encode.

| Workload (byte limit; verified reply) | A median / p95 (µs) | B median / p95 (µs) | A → B peak traced heap (B) |
|---|---:|---:|---:|
| GET (4,096 B; 1 row, 45 B) | 9.1 / 28.9 | 9.1 / 24.7 | 722 → 722 |
| GETBULK R25, fits (4,096 B; 25 rows, 507 B) | 99.6 / 516.6 | 103.1 / 649.5 | 3,309 → 3,309 |
| GETBULK R25, capped (484 B; 23 rows, 469 B) | 436.5 / 1,911.5 | 132.1 / 775.1 | 5,313 → 4,264 |

**Result:** The capped reply took less time on B in all six matched pairs:
A's process median was 3.00–3.87× B's. B also used 1,049 fewer peak traced
bytes on this case. The fitting reply and GET control did not show a
consistent latency win, and their peak traced heap was unchanged. This is a
responder-encoding measurement, not a manager, network, real-device,
fleet-throughput or cross-library comparison.

**How to read the table:** Each column summarizes 30 runs per workload per
revision (6 fresh processes × 5 runs × 200 calls = 6,000 timed calls).
The two latency figures are the median of the 30 run medians and the median
of the 30 run p95s; neither is a pooled percentile. Each run has one untimed
warmup after the case's prevalidation, then samples individual calls with
`perf_counter_ns`. The peak comes from one additional untimed, traced call
per run, after the timing samples. All 30 peaks agreed for each cell; they
measure Python allocations, not RSS.

**Controls:** CPython 3.12.16, Linux 6.18.64 x86_64, AMD EPYC 7763 virtual
machine; both processes ran sequentially on logical CPU 0 (nine visible),
hash seed 0, no site packages. The virtual CPU was not reserved and host load
and frequency were not controlled. Individual run p95s for the capped reply
ranged from 747 to 4,706 µs on A and 343 to 2,790 µs on B. Do not treat these
tail measurements as latency guarantees.

Before collecting timings we compared all three wire replies byte for byte
between A and B, and checked the decoded envelope and ordered OIDs, integer
types and values against the expected fixture. The capped reply was exactly
the first 23 successors (751–773); 24 rows would require 488 B and exceed
the 484 B limit. Each timed process also reran the harness's own expected
reply and maximal-prefix checks. Every process checked its package imports
came from the selected source tree.

<details>
<summary>Six matched process pairs and their order</summary>

Each cell is <strong>A median / p95 → B median / p95</strong> in µs, regardless
of launch order. Each figure is the median of the five corresponding run
statistics in that process.

| Pair (launch order) | GET | GETBULK fits | GETBULK capped |
|---|---:|---:|---:|
| 1 (AB) | 9.29 / 23.51 → 8.75 / 23.48 | 98.06 / 477.96 → 97.77 / 542.37 | 435.35 / 1,546.01 → 126.87 / 650.79 |
| 2 (BA) | 8.77 / 18.32 → 8.69 / 21.50 | 95.62 / 319.61 → 103.97 / 847.60 | 431.78 / 1,905.92 → 131.73 / 780.58 |
| 3 (AB) | 9.06 / 21.55 → 9.39 / 85.88 | 107.01 / 786.32 → 108.99 / 963.83 | 533.81 / 2,929.61 → 141.21 / 851.12 |
| 4 (BA) | 9.88 / 50.14 → 9.16 / 34.18 | 107.55 / 683.74 → 106.12 / 690.96 | 432.61 / 2,059.21 → 132.44 / 620.53 |
| 5 (AB) | 9.59 / 50.27 → 9.15 / 23.15 | 110.27 / 951.36 → 100.49 / 484.59 | 556.40 / 1,917.12 → 143.72 / 1,066.81 |
| 6 (BA) | 9.28 / 33.23 → 8.88 / 21.59 | 94.82 / 375.79 → 104.07 / 627.24 | 370.81 / 1,521.63 → 123.42 / 629.52 |

</details>

<details>
<summary>Reproduce the paired run and save every run statistic (Linux)</summary>

From a checkout containing both commits, with Python 3.12 and `taskset`:

```sh
set -eu
out=$(mktemp -d)
A="$out/A"; B="$out/B"
git worktree add --detach "$A" c0ad9a1719ce7ebbb4dd158fab5adfe278153e49
git worktree add --detach "$B" ed95873104d56fe8e536958464d3665795f793a2
h="$B/scripts/benchmark_hotpaths.py"
# Use B's checked-in harness for BOTH versions.
test "$(git hash-object "$h")" = e661680001a4583c06a082ffbd01a7a62f66de70
cat > "$out/pair.py" <<'PY'
import json, os, sys
from dataclasses import replace
from pathlib import Path

tree, harness, mode = Path(os.environ["PYTHONPATH"]), Path(sys.argv[1]), sys.argv[2]
sys.path.append(str(harness.parent))
import benchmark_hotpaths as h
import trishul_snmp

assert Path(h.__file__).resolve() == harness
assert all(Path(mod.__file__).resolve().is_relative_to(tree / "trishul_snmp")
           for name, mod in sys.modules.items()
           if name == "trishul_snmp" or name.startswith("trishul_snmp."))

if mode == "check":
    def capture(responder, request, full, limit, *, capped=False):
        raw = responder._build_response_bytes(request)
        assert raw is not None and len(raw) <= limit
        reply = h.decode_message(raw)
        rows = full.pdu.varbinds
        n = len(reply.pdu.varbinds)
        def prefix(k):
            return replace(full, pdu=replace(full.pdu, varbinds=rows[:k]))
        assert reply == prefix(n) and raw == h.encode_message(prefix(n))
        next_size = len(h.encode_message(prefix(n + 1))) if capped else None
        assert (0 < n < len(rows) and next_size > limit) if capped else n == len(rows)
        return [raw.hex(), [(vb.oid, type(vb.value).__name__, vb.value.value)
                            for vb in reply.pdu.varbinds], next_size]
    h._bench_reply = capture
    data = h._bench_responder()
    print(json.dumps([v for k, v in data.items() if k.startswith("responder_get")]))
else:
    assert mode == "time"
    sys.argv = [str(harness), "--responder-only"]
    raise SystemExit(h.main())
PY
cpu=$(python3 -c 'import os; print(min(os.sched_getaffinity(0)))')
run() {
  PYTHONHASHSEED=0 PYTHONPATH="$1" taskset -c "$cpu" python3 -B -P -S "$out/pair.py" "$h" "$2"
}
run "$A" check > "$out/check-A.json"
run "$B" check > "$out/check-B.json"
cmp "$out/check-A.json" "$out/check-B.json"
for p in 1 2 3 4 5 6; do
  if [ $((p % 2)) -eq 1 ]; then order='A B'; else order='B A'; fi
  for x in $order; do
    if [ "$x" = A ]; then tree=$A; else tree=$B; fi
    run "$tree" time > "$out/$p-$x.json"
  done
done
printf 'Per-run JSON and preflight replies: %s\n' "$out"
```

`check-A.json` and `check-B.json` contain the full wire and decoded fixtures;
the shell stops before timing if they differ. Each `{pair}-{A,B}.json` contains
five per-run medians, p95s and peaks for each reply. Ignore the fixture-load
and lookup microbenchmarks for this comparison.

</details>

### Earlier unpaired main-branch example

The following example predates the paired measurement; it was not used to
calculate any of the results above.

Example on CPython 3.12.16, Linux 6.18.64 x86_64, AMD EPYC 7763 virtualized
host, with responder code at `c0ad9a1`. Each cell is **median µs / p95 µs /
peak bytes**. The long tails on this shared host are part of the sample; these
are not release thresholds or network latency estimates.

| Run | GET, 4,096 B limit (1 row, 45 B) | GETBULK, 4,096 B limit (25 rows, 507 B) | GETBULK, 484 B limit (23 rows, 469 B) |
|---:|---:|---:|---:|
| 1 | 9.34 / 24.88 / 722 | 191.59 / 384.20 / 3,309 | 733.10 / 6,657.40 / 5,313 |
| 2 | 8.70 / 14.58 / 722 | 188.34 / 434.56 / 3,309 | 693.83 / 2,299.68 / 5,313 |
| 3 | 8.69 / 38.65 / 722 | 189.65 / 348.10 / 3,309 | 1,054.70 / 8,812.07 / 5,313 |
| 4 | 8.29 / 18.15 / 722 | 196.13 / 540.99 / 3,309 | 2,361.03 / 21,813.65 / 5,313 |
| 5 | 16.99 / 57.87 / 722 | 190.13 / 370.14 / 3,309 | 1,547.21 / 22,230.25 / 5,313 |

---

## `v0.7.1` → `v0.7.2` Hot-Path & Lazy MIB Gains

The responder rows below use the historical harness, not the byte-path benchmark above. Do not use those rows as a before/after baseline for the corrected measurement.

Measured with `PYTHONPATH=. python3 scripts/benchmark_hotpaths.py` on CPython `3.11.2` (`x86_64`) before and after the four `v0.7.2` upgrades (inlined 7-bit OID fast paths + flat `bytearray` PDU/message buffers, single-pass lazy `VarBind` + walk `_request_oids` fast path, shared-socket `SnmpClientPool`, and lazy MIB loading + string interning):

| Microbenchmark | `0.7.1` (µs/op) | `0.7.2` (µs/op) | `0.7.2` (ops/sec) | Speedup |
|---|---:|---:|---:|---:|
| `v2c_encode_1vb` | 8.07 | **2.85** | 350,712 | **2.83×** |
| `v2c_decode_1vb` | 9.03 | **5.63** | 177,529 | **1.60×** |
| `v2c_encode_20vb` | 97.68 | **23.80** | 42,012 | **4.10×** |
| `v2c_decode_20vb` | 75.36 | **39.46** | 25,342 | **1.91×** |
| `v3_wrap_warm_authpriv` | 33.79 | **24.57** | 40,692 | **1.38×** |
| `v3_unwrap_warm_authpriv` | 31.49 | **26.48** | 37,771 | **1.19×** |
| `responder_get_1vb` | 19.68 | **9.85** | 101,528 | **2.00×** |
| `responder_getbulk_r25` | 251.16 | **90.91** | 11,000 | **2.76×** |
| `loopback_seq_get` | 108.86 | **91.92** | 10,880 | **1.18×** |
| `loopback_conc16_get` | 98.68 | **80.95** | 12,354 | **1.22×** |
| 50-module (5,000-object) MIB load + 1st lookup | 60.52 ms *(eager)* | **18.76 ms** *(lazy)* | — | **3.23×** |

---

## Issues #56–#65 A/B/C Microbenchmark Comparison

Measured on CPython 3.11.2 (Linux x86_64) in isolated processes comparing (A) pre-change `main` baseline, (B) PR branch (`#56`–`#65`), and (C) `pysnmp 7.1.32` where applicable.

| Workload | Baseline main (A) | PR branch (B) | pysnmp 7.1.32 (C) | Speedup (B vs A) |
|---|---:|---:|---:|---:|
| 50-peer shared-credential `Ku` setup | 31.27 ms | **0.75 ms** | N/A | **41.9×** |
| Display hint MAC (`1x:`) | 2.80 µs | **1.48 µs** | N/A | **1.89×** |
| BER encode (20 varbinds) | 28.76 µs | **28.45 µs** | 274.66 µs | **1.01×** |
| BER decode (20 varbinds) | 46.21 µs | 47.63 µs | 1239.48 µs | 0.97× |
| USM HMAC-SHA1 verify (1500 B, single-shot `<= 4096 B`) | 3.11 µs | 3.16 µs | N/A | 0.98× |

Notes:
- BER encode on the PR branch is 9.65× faster than `pysnmp 7.1.32`, and BER decode is 26.0× faster than `pysnmp 7.1.32`.
- On `bytes` inputs, `trishul_snmp/wire/pdu.py` uses `decode_tlv()` on its hot loop (recovering the prior `decode_tlv_view()` overhead), while `decode_tlv_view()` remains exported from `trishul_snmp/wire/ber.py` as a public zero-copy `memoryview` API.
- `verify_auth_tag()` uses single-shot `hmac.digest()` with precomputed zero-padding for packets ≤ 4096 B (3.16 µs vs 2.96 µs local `hmac.new` copy baseline, 0.94×; improved from 3.41 µs) and switches to 3-slice `memoryview` updates for packets > 4096 B to avoid copying large frames.

---

## Honest Engineering Notes

- **Where Net-SNMP C tools win:** For one-shot shell commands (`snmpget`, `snmpwalk`, `snmpbulkwalk`), compiled C binaries finish in 1.5–17.1 ms because they pay zero CPython interpreter startup or `asyncio` import cost. `tsnmp get` (85.1 ms) and `tsnmp bulkwalk` of 200 OIDs (94.2 ms) take almost the same wall time: ~78 ms is Python + `asyncio` + manager import, while the SNMP wire exchange itself takes < 3 ms. For tight bash loops, Net-SNMP C tools remain the right choice.
- **Where `trishul-snmp` wins:** Inside any long-lived Python process (async pollers, telemetry collectors, FastAPI/asyncio services, test harnesses, or simulators), `trishul-snmp` avoids per-call engine initialization overhead, multiplexes concurrent requests and multi-host fleets (`SnmpClientPool`) over a single `DatagramProtocol` socket (`O(1)` FDs), and uses a flat-buffer BER/ASN.1 codec—delivering **5.3× to 9.2×** higher hot v2c throughput in the historical comparison (**18,321 req/s** across 16 hosts), **18.8×** faster cold v3 `authPriv`, and **37.7% lower** OS RSS than `pysnmp 7.1.32`.
- **Where `pysnmp` wins:** `pysnmp` has a much broader legacy feature set, including on-the-fly SMIv1/SMIv2 MIB compilation via `pysmi`, a full SNMPv3 command responder/agent engine with VACM, AgentX support, and decades of workarounds for obscure legacy devices. `trishul-snmp` intentionally separates MIB compilation into `trishul-smi` (`tsmi`) and focuses on a fast, strictly typed async runtime.
- **Reproducing locally:** Run the repo's in-tree microbenchmarks with `PYTHONPATH=. python3 scripts/benchmark_hotpaths.py` (no external responder required; use `--responder-only` for the offline v2c builder) or live `snmpd` benchmarks with `python3 scripts/benchmark_snmpd.py`.
