# Post-merge check: one warm pool, 64 loopback endpoints

**January 1, 2027.** Polling the same 64 endpoints with a reused pool took **6.6% and 9.6% longer than 0.7.2** in the two CPU placements (paired median wall time per batch). The [prior full candidate study](benchmarks-0.7.4-corrected.md#why-the-apparent-warm-64-slowdown-changed-versus-114) found **35.9% and 29.8% longer**. The adverse direction recurred; its size did not. Versus 0.7.3 the merged checkout took **1.1% and 4.9% less** wall time. This retest adds one result, not a rerun of the other workloads or evidence of real-fleet performance.

## Measured builds

| Arm | Installed distribution | Wheel SHA-256 |
|---|---|---|
| A | Published 0.7.2 | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` |
| B | Published 0.7.3 | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` |
| C | Merged 0.7.4 source, unreleased | `ab481d4eca9a28e8c4023a814c2212073569ddba20dc46392e6a6fc6f400eba1` |

C was built with Hatchling 1.33.0 from [merge `30d815e`](https://github.com/tosumitdhaka/trishul-snmp/commit/30d815ea4022653297fe6aea00fd025e6294e595), source tree `a0f0c0b63a657e0121a0dbb8393c5e55b7fe5307`, runtime subtree `80de7d9cfd0201d1d54023d5801355dc28b02d8e`. The full corrected study measured wheel `628ed2465a56ee570bba9c1e961d25b78cf2fc0b59e9a9cf35ee40704d47f2b5`: same runtime files, different distribution metadata. README changes enter the wheel's long description; rebuilding later docs at version 0.7.4 need not reproduce either measured wheel. No timings here come from a later docs rebuild.

## Results per whole batch

A, B and C are milliseconds: the median of six worker medians (p50) or six worker 95th percentiles (p95). Ratios are medians of the six **within-block** ratios, not ratios of the displayed columns. Below 1 means the numerator took less time. CPU measures client process CPU only. A/A is the largest symmetric ratio among four same-build pairs, not a confidence interval.

| Client / fixture CPU | Metric | A (ms) | B (ms) | C (ms) | B/A | C/A | C/B | A/A max |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 4 / 6 | Wall p50 | 7.794 | 8.489 | 8.181 | 1.0879 | 1.0664 | 0.9886 | 1.0411 |
| 4 / 6 | Wall p95 | 10.138 | 10.620 | 9.170 | 1.0435 | 0.9653 | 0.8599 | 1.0483 |
| 4 / 6 | CPU p50 | 7.703 | 8.483 | 8.160 | 1.0895 | 1.0702 | 0.9862 | 1.0431 |
| 4 / 6 | CPU p95 | 10.111 | 10.508 | 9.065 | 1.0609 | 0.9522 | 0.9030 | 1.1491 |
| 6 / 4 | Wall p50 | 7.532 | 8.592 | 8.240 | 1.1314 | 1.0961 | 0.9508 | 1.1338 |
| 6 / 4 | Wall p95 | 8.900 | 12.602 | 11.103 | 1.2461 | 1.2291 | 0.9555 | 2.2882 |
| 6 / 4 | CPU p50 | 7.532 | 8.595 | 8.191 | 1.1282 | 1.0955 | 0.9473 | 1.1433 |
| 6 / 4 | CPU p95 | 8.759 | 11.921 | 10.310 | 1.2819 | 1.1780 | 0.8686 | 2.4114 |

C/A wall p50 was higher in 11/12 matched blocks, B/A in 12/12, and C/B lower in 8/12. C/A exceeded wall-p50 A/A variation in the first placement but not the second. Wall-p95 C/A changed direction (0.9653 vs. 1.2291); the second placement's p95 A/A was 2.2882. There is no consistent tail-latency result.

## What ran and what did not

- CPython 3.12.16 on one shared x86-64 AMD EPYC 7763 VM. Each wheel ran from its own clean virtual environment. A single fixed C fixture per placement served 64 distinct IPv4 loopback ports; client and fixture were pinned to different logical CPUs, then swapped.
- The [pinned runner](https://github.com/tosumitdhaka/trishul-snmp/blob/30d815ea4022653297fe6aea00fd025e6294e595/scripts/benchmark_release_pair.py) (SHA-256 `01fb726ff0e4ce290a10b55bfbbee1fcbdeeae0e6e09b271c52780bce5b58d58`) supplied the fixture and `study_fanout(..., "pool_reused", 64)`. Each batch issued 64 concurrent SNMPv2c GETs through one reused IPv4 pool socket (2 s timeout, no retries). Every returned OID, integer type and distinct per-endpoint value was checked outside the timed region.
- Per placement: preflight each build; four serial A/A pairs; then six release blocks in all six orders (order sequence reversed in the second placement). Each timed worker was a fresh process with 16 warmups and 64 timed batches. Across both placements there were 52 timed workers, **3,328 timed batches** (1,024 controls + 2,304 release batches), **212,992 checked replies**, zero failures. Warmups and preflights are excluded.
- The short idle calibration saw at most 0.331% steal. During release workers, client steal ranged **4.65–18.69%** and **3.90–16.82%**; fixture steal ranged **0–8.26%** and **1.04–11.96%**. CPU quota counters were unavailable. Neither a quiet host nor an independent physical host was established.
- The published A/B wheels did not change, yet their paired wall medians (B/A) shifted from **1.311/1.396** in the full study to **1.0879/1.1314** here. A single-case schedule is not a rotated full matrix. Do not pool the studies, attribute the shift to a particular fix, or infer equivalence to 0.7.3.

The earlier [three-wheel collection and replay guide](benchmark-release-replay.md) describes a full-matrix runner. Running it unmodified does **not** reproduce this single-case schedule. This page publishes aggregate results and the method, not individual timing samples or a standalone retest wrapper.
