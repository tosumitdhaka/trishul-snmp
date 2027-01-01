# Python SNMPv2c clients with one CPU and a 1 GiB address-space limit

**On this localhost fixture, Trishul 0.7.4 had a lower median warm wall time than either PySNMP 7.1.38 asyncio backend on all eight workloads in both CPU placements.** T = Trishul; D = PySNMP's community dispatcher; E = PySNMP's full engine. The clearest signal is fleet64: Trishul took **11.24 / 14.04 ms per 64-request batch**; paired D/T was **5.32 / 4.77**, and E/T **7.98 / 5.08**, with T lower in every comparison block. Median-derived fleet rates were 5,696 / 4,557 replies/s for T, 1,086 / 1,022 for D, and 719 / 872 for E. These are rates implied by typical batches, not sustained throughput.

**Where that does not hold:** E beat T on GET1 wall p50 in one of the twelve paired blocks. At GET1 p95, T was lower in only 9 of 12 blocks against each backend; in one placement an E/E tail control changed by 10.48×. Cold startup did not produce a dependable T advantage over D: D's constructor had lower paired medians in both placements, and T won import-through-first-GET only 4/6 and 3/6 blocks versus D. Do not generalize a warm ratio to first use, tails, SNMPv3, or remote networks.

<!-- numbers:start -->
Collection: **2027-01-01T09:48:21+00:00 to 2027-01-01T09:59:22+00:00** (UTC), 60 fresh workers, 12,540 timed network calls/batches, 396,060 timed request/reply exchanges, 687,420 timed delivered bindings, plus 43,200 warmup exchanges. All workers completed. Zero timeouts, mismatched results, missing/extra exchanges or rejected samples in the completed schedule.

### Warm results: whole-operation wall latency

Each cell gives **placement 1 / placement 2**. Times are ms, median of six within-worker p50s. D/T and E/T are median within-block wall ratios: above 1 means T used less time. Fan-out is latency for the whole batch, not for one packet.

| Operation | T ms | D ms | E ms | D/T | E/T |
|---|---|---|---|---|---|
| GET1 | 0.405 / 0.683 | 1.279 / 1.530 | 1.409 / 1.476 | 2.92 / 2.22 | 2.68 / 2.07 |
| GET10 | 0.746 / 0.623 | 3.131 / 4.011 | 3.267 / 3.407 | 4.43 / 4.71 | 4.45 / 4.62 |
| Same16 | 2.612 / 3.489 | 15.387 / 15.774 | 20.655 / 18.423 | 5.89 / 4.33 | 8.11 / 5.82 |
| Fleet16 | 2.965 / 3.358 | 16.565 / 15.492 | 20.097 / 20.711 | 4.79 / 4.52 | 6.84 / 5.39 |
| Fleet64 | 11.236 / 14.044 | 58.940 / 62.635 | 89.002 / 73.375 | 5.32 / 4.77 | 7.98 / 5.08 |
| GETBULK25 | 0.770 / 0.866 | 5.002 / 4.789 | 5.357 / 5.093 | 6.54 / 4.86 | 6.48 / 5.16 |
| WALK200 | 61.958 / 80.105 | 307.630 / 357.227 | 438.564 / 394.359 | 4.80 / 3.54 | 6.91 / 4.90 |
| BULKWALK200 | 8.480 / 8.761 | 52.133 / 52.293 | 66.701 / 61.588 | 6.70 / 5.48 | 7.89 / 6.81 |

### Tail latency and client CPU

Left: wall p95, median of six worker p95s. Right: median client process CPU p50 for the same completed observation. All columns are ms, placement 1 / 2.

| Operation | T wall p95 | D wall p95 | E wall p95 | T CPU p50 | D CPU p50 | E CPU p50 |
|---|---|---|---|---|---|---|
| GET1 | 1.088 / 2.532 | 3.889 / 4.026 | 3.313 / 3.314 | 0.197 / 0.266 | 0.879 / 1.086 | 1.068 / 1.139 |
| GET10 | 2.251 / 2.647 | 8.137 / 7.892 | 8.972 / 7.466 | 0.335 / 0.335 | 2.725 / 3.244 | 2.813 / 2.832 |
| Same16 | 4.426 / 5.645 | 24.732 / 27.053 | 36.460 / 35.236 | 2.613 / 3.468 | 15.390 / 15.776 | 20.656 / 18.418 |
| Fleet16 | 5.795 / 7.676 | 25.944 / 25.843 | 37.748 / 29.249 | 2.966 / 3.271 | 16.421 / 15.486 | 20.091 / 20.710 |
| Fleet64 | 16.492 / 26.992 | 83.747 / 99.702 | 134.590 / 114.738 | 11.242 / 14.045 | 58.939 / 62.636 | 89.001 / 73.376 |
| GETBULK25 | 1.606 / 3.067 | 10.717 / 11.612 | 9.252 / 10.950 | 0.396 / 0.431 | 4.369 / 4.234 | 4.396 / 4.564 |
| WALK200 | 72.874 / 162.332 | 467.113 / 436.523 | 597.611 / 499.108 | 37.499 / 45.708 | 240.156 / 259.017 | 354.897 / 325.121 |
| BULKWALK200 | 12.894 / 25.610 | 81.305 / 73.167 | 87.641 / 86.438 | 4.758 / 4.939 | 44.062 / 45.619 | 59.133 / 54.041 |

### Fresh-process costs

Wall ms, placement 1 / 2. Interpret the combined boundary before comparing individual setup phases.

| Boundary | T | D | E | D/T | E/T |
|---|---|---|---|---|---|
| Launch + harness | 118.781 / 156.803 | 131.817 / 149.117 | 126.256 / 120.871 | 1.00 / 0.93 | 0.99 / 0.77 |
| Usable API import | 51.924 / 79.430 | 60.997 / 84.306 | 70.017 / 79.311 | 1.38 / 1.09 | 1.53 / 0.97 |
| Local construction | 0.054 / 0.055 | 0.040 / 0.040 | 109.896 / 116.293 | 0.73 / 0.71 | 2149.91 / 1903.34 |
| First target ready/open | 5.158 / 10.850 | 6.711 / 8.002 | 5.873 / 5.257 | 1.19 / 0.79 | 1.00 / 0.63 |
| First GET | 0.720 / 1.405 | 2.329 / 4.092 | 34.423 / 33.868 | 3.04 / 3.02 | 51.35 / 21.87 |
| Import through first GET | 58.413 / 93.481 | 70.744 / 96.289 | 239.433 / 236.467 | 1.42 / 1.04 | 4.10 / 2.50 |

### Memory, contention and controls

Median of the six comparison workers per placement. RSS is absolute high-water MiB (1 MiB = 1,048,576 B); baseline includes the interpreter and harness. “Active” is after all checked workloads, before final provenance hashing. The final column is client lifetime process CPU seconds up to that point, **including** validation, warmups and harness overhead.

| Arm | Baseline RSS | After import | After first GET | Active RSS | Process CPU s |
|---|---|---|---|---|---|
| T | 17.62 / 17.62 | 19.37 / 19.37 | 20.49 / 20.49 | 20.87 / 20.87 | 1.76 / 2.25 |
| D | 17.62 / 17.62 | 22.24 / 22.24 | 23.49 / 23.49 | 28.20 / 28.21 | 10.01 / 10.37 |
| E | 17.62 / 17.62 | 22.48 / 22.48 | 27.83 / 27.83 | 30.13 / 30.13 | 14.40 / 13.11 |

Placement 1: client CPU 0, fixture CPU 1; per-worker steal 10.7–46.4% (client CPU), 4.3–19.6% (fixture CPU). Worst observed hot same-build symmetric wall-p50 ratio across cases and arms: 2.37×. Fixture peak RSS 25.8 MiB, cumulative process CPU 61.0 s.

Placement 2: client CPU 1, fixture CPU 0; per-worker steal 13.6–39.5% (client CPU), 5.4–25.0% (fixture CPU). Worst observed hot same-build symmetric wall-p50 ratio across cases and arms: 2.13×. Fixture peak RSS 25.8 MiB, cumulative process CPU 61.2 s.
<!-- numbers:end -->

## What was compared

- **T:** `trishul-snmp 0.7.4`, built from [merged main `fedcf83`](https://github.com/tosumitdhaka/trishul-snmp/commit/fedcf83afed976cf80379afeb160986eb4b8f92f), not from PyPI or a previous release candidate. Runtime tree `80de7d9cfd0201d1d54023d5801355dc28b02d8e`; wheel SHA-256 `638ff1e4ff9f5c66a356b471ec4b3cc962b0d975fce59fea6fc867dfdbe1888b`. No optional dependencies.
- **D:** [PySNMP 7.1.38](https://pypi.org/project/pysnmp/7.1.38/), lightweight `hlapi.v1arch.asyncio.SnmpDispatcher`. **E:** the same installed PySNMP wheel and interpreter, `hlapi.v3arch.asyncio.SnmpEngine`. The architecture names do **not** denote the on-wire SNMP version: all three use **v2c**. PyPI listed 7.1.38 as latest stable at collection; non-yanked wheel SHA-256 `215a8351169ece2b45f26f9d46e6c91f54bcc3ff4b498e9e11c745d95e0b0d5e`, with its sole required dependency [pyasn1 0.6.5](https://pypi.org/project/pyasn1/0.6.5/). No optional extras; no MIB source downloads.
- The [lock](wheels.lock) pins each wheel, including Hatchling 1.33.0, the build dependency closure, and pip 26.3. A clean build reproduced the Trishul wheel hash. Worker evidence verifies installed package contents against wheel-derived digests: 53 Trishul files, 155 PySNMP files, 32 pyasn1 files, installation inside the intended venv, no extra distributions. Both clients use the same CPython runtime.

## Limits and fixture

One shared Linux 6.18.64 x86-64 VM, guest CPU model AMD EPYC 7763, CPython 3.12.16; nine guest logical CPUs were available. No delegated/mounted cgroup filesystem. A single-threaded controller applies a singleton CPU affinity mask and hard **and** soft Linux `RLIMIT_AS = 1,073,741,824` bytes **before exec** for every client and fixture. All threads observed at the ending checks had the intended singleton affinity. The controller itself uses a third CPU and the same limits. An additional 1 GiB private anonymous mapping with no access permissions fails with `ENOMEM` in every client, fixture and controller; it is not a resident-memory stress test.

**This is an address-space ceiling, not a physical-memory cgroup or reserved RAM.** RSS is observed Linux process high-water RSS, not a heap allocation measure or additive fleet memory estimate. A pinned guest logical CPU is not an exclusive physical CPU. Two placements exchange client and fixture CPUs; unrelated host activity, VM steal, SMT placement and scheduling remain possible. The raw JSON includes CPU-model/kernel labels, per-worker client/fixture tick and steal deltas, actual cap/affinity, client process CPU and RSS, fixture cumulative usage, and phase high-water marks. No host identifier, real device address or production configuration is needed.

The fixed server is one separately constrained process running the measured Trishul wheel’s `V2cResponder` on 64 ephemeral IPv4 loopback UDP ports. Each has 200 integer OIDs under the documentation enterprise number 32473, unique integer values per (port index, OID), and an out-of-subtree sentinel. This is **one common local simulator**, not an independent device implementation, a device-fleet throughput test, or a responder comparison. All arms use the same server for the whole placement; only one client arm runs at a time. No external network targets, device discovery, or WAN latency.

### Equal work and timing boundaries

| Workload | Work per timed observation | Required UDP requests → replies |
|---|---|---:|
| GET1 / GET10 | One request, 1 or 10 ordered numeric integer bindings | 1 → 1 |
| Same16 | 16 concurrent single-OID GETs to one endpoint via a reused client | 16 → 16 |
| Fleet16 / Fleet64 | One concurrent GET to each of 16 / 64 distinct localhost ports on a single shared client socket | 16 → 16 / 64 → 64 |
| GETBULK25 | One root, zero non-repeaters, max repetitions 25, 25 bindings | 1 → 1 |
| WALK200 | Full subtree via GETNEXT, including the terminating out-of-prefix request | 201 → 201 |
| BULKWALK200 | Full subtree via GETBULK, 25 repetitions, including termination | 9 → 9 |

Trishul reuses a numeric `V2cManager` for one endpoint and `SnmpClientPool` for the fleet. PySNMP reuses its dispatcher/engine, community auth, transport targets, and (where applicable) context. Numeric OIDs, no optional Trishul MIB bundle, `lookupMib=False`, equal 2 s timeout and zero retries. D passes raw numeric (OID, NULL) tuples so its public command generator does not silently enable MIB lookup for `ObjectType` inputs. E gets reusable numeric `ObjectType` inputs; its public command path resolves them internally. PySNMP walkers construct a starting MIB view as part of the public API. Neither identical implementation cost nor full MIB avoidance is implied. Prebuilding numeric bindings is excluded from hot timing. Python’s ordinary garbage collector stays enabled.

Each timed operation awaits its public response, complete concurrent batch, or fully materialized walk before stopping both clocks. Typed OID/value/order, row count, success status and endpoint are checked **after** both clocks, including warmups. The fixture counts datagrams received and successfully sent. Workload barriers require identical canonical fingerprints over (endpoint, PDU, bulk parameters, ordered NULL request OIDs) and exact RX/TX totals; every workload must use one distinct client UDP source port. Extra traffic after a worker or at shutdown fails collection. Request IDs and ephemeral port numbers need not be numerically equal. In the separate [three-arm preflight](preflight.json) only, the fixture also decodes response headers, matching request IDs and typed payloads; the full timed fixture leaves this extra decode disabled for **all** arms. Hashing/counter bookkeeping on the common server is part of this setup, not an estimate of bare-device latency.

**CPU-clock caveat:** Wall and process CPU clocks are sampled separately. Some recorded client CPU deltas exceed the paired wall deltas, particularly on short intervals. One GET1 observation had CPU/wall 2.75. Timer boundaries and guest accounting may contribute; this run did not establish a cause. These are process-clock readings, not utilization percentages or evidence of using more than the allowed logical CPU. The paired wall results are primary; no samples were filtered or retimed.

**Cold boundaries:** the launch observation is parent wall time from before `Popen` through exec, standard-library harness loading, cap checks and “ready to import” handshake; it is not a Python import benchmark. “Import” loads the public manager and integer type for T, the chosen asyncio HLAPI and protocol types for D/E, after the same standard-library harness is loaded. “Construct” prepares the first numeric input plus a local manager/dispatcher/engine/auth/context. “Ready” is Trishul’s explicit UDP `open()` or PySNMP’s first asynchronous numeric target creation; readiness is not identical because PySNMP can bind/configure lazily during the first GET. “First” is the first one-OID request/response. **Cold total** directly spans usable API import through completion of the first GET, inclusive of intervening accounting, excluding interpreter launch and subsequent validation. Cold numbers are fresh **processes**, not cold OS filesystem caches. Cumulative RSS is recorded at baseline and these phases; final workload RSS/CPU is taken before cleanup and package hashing, but includes warmups, validation and harness overhead.

### Sampling and interpretation

Each placement runs all six permutations of T/D/E, interspersed with two T/T, two D/D and two E/E controls. The second placement reverses block order and worker order and swaps CPUs. Every block uses the same cyclic hot-case order for its arms. Each cell starts with excluded warmups: GET1/GET10/GETBULK25 **4 + 32** timed; same16/fleet16/fleet64 **3 + 24**; walks **2 + 20**. No simultaneous timed competitors. Each fresh worker covers all cases; they are not independent of other cases in that worker. A failed result aborts; no slow observations are deleted.

The [machine-readable summary](summary.csv) reports separate placements, six independent three-arm blocks per placement, wall and client CPU, median of worker medians or nearest-rank worker p95s, within-block ratios and min/max, direction counts and two same-arm control pairs per arm per placement. Nearest-rank p95 in a 20-sample block is the 19th ordered observation; it is descriptive, not a population tail estimate. Single-observation cold phases have no within-worker p95. The worst symmetric control ratio is max(larger/smaller) over the two control pairs; it is **not** a confidence interval or noise correction. Ratios use paired block results, not division of displayed aggregate times. “Rows/s” is returned varbinds per median operation wall duration (including full batch time), not sustained throughput, network bandwidth, or requests/s for GET10 or walks. Raw [paired wall/CPU ns and resource evidence](results.json) includes controls as well as comparison blocks.

**Out of scope:** SNMPv1, SNMPv3 security/discovery, traps/informs, retries/loss, symbolic MIB lookups, CLI, IPv6, WAN, sustained saturation and production devices. The common fixture speaks v2c only; the D arm is not a v3 protocol substitute. None of the comparisons estimates these cases. A future v1 comparison needs a common v1-capable fixture with matched error/termination behavior; v3 needs identical security level and separately verified discovery versus steady-state exchanges. Traps and informs require a receiving listener and distinct unacknowledged/acknowledged completion criteria, not this GET responder. Historical [0.7.2 versus PySNMP 7.1.32](../../benchmarks.md#python-api-trishul-snmp-072-vs-pysnmp-7132) and [post-merge release comparison](../../benchmarks-pool64-merged.md) used other inputs; do not pool their measurements.

## Reproduce or audit

On Linux with Python 3.12, at least three allowed logical CPUs, `git`, and access to public wheels **during setup only**:

```bash
# From the repository root, using a new local work area.
bench="$PWD/docs/benchmarks/trishul-snmp-0.7.4_vs_pysnmp-7.1.38"
work="$(mktemp -d)"
git worktree add --detach "$work/source" fedcf83afed976cf80379afeb160986eb4b8f92f
python3 "$bench/prepare.py" "$work/source" "$work/env"
# Use --wheelhouse /path/to/public/wheels with prepare.py for disconnected setup.
# The harness refuses to overwrite output; --cpus X,Y,Z overrides first three allowed CPUs.
python3 "$bench/run.py" --trishul "$work/env/T/bin/python" --pysnmp "$work/env/P/bin/python" \
  --smoke --output "$work/preflight.json"
python3 "$bench/run.py" --trishul "$work/env/T/bin/python" --pysnmp "$work/env/P/bin/python" \
  --output "$work/new.json"
python3 "$bench/replay.py" "$work/new.json" --write-csv "$work/new.csv"
```

Offline on Linux, with **no SNMP packages** installed, run `python3 "$bench/replay.py" --reference` to verify the checked-in checksums, source/package identities, schedule, exact sample sizes, resource bounds, semantic wire proofs and byte-for-byte regenerated CSV. Use `python3 "$bench/report_tables.py" --check` to verify the report tables against the raw data, and `python3 "$bench/test_replay.py"` for negative/completeness tests. Plain checksums detect accidental drift relative to this repository revision, not malicious rewriting of the repository. Timings are observations, not deterministic output; a fresh run should satisfy the same functional/resource/shape checks but is not expected to match these numbers.
