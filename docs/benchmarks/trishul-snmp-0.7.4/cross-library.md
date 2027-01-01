# Python SNMP 0.7.4: what the localhost benchmarks measured

On the eight warm SNMPv2c manager workloads, the measured **pre-release** Trishul 0.7.4 wheel (same runtime code as published 0.7.4) had lower median wall time than both PySNMP 7.1.38 asyncio APIs on both CPU placements. The published distribution itself was not retimed. That did not carry over to every cold start or tail, or make it faster than its own previous releases. For example, a reused 64-endpoint pool remained slower than Trishul 0.7.2 in three separate studies.

The [full release benchmark matrix](README.md) links every workload family and the historical ten-case six-participant grid. The [evidence and replay guide](evidence-and-replay.md) identifies the measured wheels, immutable harness sources, reports and raw-data boundaries. These are existing measurements, not new timings from a documentation build. All restricted cross-library tests used synthetic data on one shared Linux VM. Each measured process had one logical CPU and a 1 GiB **address-space** limit, not a dedicated core or physical RAM reservation.

## Manager and traversal

**T** = Python Trishul 0.7.4; **D** = PySNMP 7.1.38 dispatcher; **E** = PySNMP 7.1.38 full engine. D and E are two public paths of one wheel. Both use v2c on the wire here. Each cell below gives wall p50 in milliseconds for CPU placement 1 / 2, per completed operation or **whole** batch. D/T and E/T are medians of matched-block wall-time ratios (dispatcher or engine divided by T), not quotients of the displayed medians; above 1 means T took less time. The [baseline report][baseline] has the complete CPU, tails and same-build controls.

| Baseline operation | T ms | D ms | E ms | D/T × | E/T × |
|---|---:|---:|---:|---:|---:|
| One numeric GET | 0.405 / 0.683 | 1.279 / 1.530 | 1.409 / 1.476 | 2.92 / 2.22 | 2.68 / 2.07 |
| GET, 10 bindings in one PDU | 0.746 / 0.623 | 3.131 / 4.011 | 3.267 / 3.407 | 4.43 / 4.71 | 4.45 / 4.62 |
| 16 concurrent GETs, one endpoint | 2.612 / 3.489 | 15.387 / 15.774 | 20.655 / 18.423 | 5.89 / 4.33 | 8.11 / 5.82 |
| Reused pool, 16 endpoints | 2.965 / 3.358 | 16.565 / 15.492 | 20.097 / 20.711 | 4.79 / 4.52 | 6.84 / 5.39 |
| Reused pool, 64 endpoints | 11.236 / 14.044 | 58.940 / 62.635 | 89.002 / 73.375 | 5.32 / 4.77 | 7.98 / 5.08 |
| GETBULK, 25 bindings | 0.770 / 0.866 | 5.002 / 4.789 | 5.357 / 5.093 | 6.54 / 4.86 | 6.48 / 5.16 |
| GETNEXT walk, 200 bindings | 61.958 / 80.105 | 307.630 / 357.227 | 438.564 / 394.359 | 4.80 / 3.54 | 6.91 / 4.90 |
| BULKWALK, 200 bindings | 8.480 / 8.761 | 52.133 / 52.293 | 66.701 / 61.588 | 6.70 / 5.48 | 7.89 / 6.81 |

Across 60 workers the fixture checked 396,060 timed exchanges and 687,420 delivered bindings. T won only 9/12 paired GET1 wall-p95 comparisons against each PySNMP path. Cold import through first GET favored T over D in only 4/6 and 3/6 blocks. Do not turn batch medians into a sustained fleet rate.

- [Million-binding BULKWALK][heavy]: 200 single-column tables × 5,000 bindings; each client streamed and checked the entire sweep once. Elapsed T/D/E: **44.657 / 189.081 / 193.903 s**. Single full passes are descriptive; repeated smaller sweeps are reported separately. Full single-GET p95 favored D.
- [Sparse mixed-type BULKWALK][sparse]: 32 columns × 1,000 possible indexes, **23,064 actual cells**, 923 exchanges. Median complete traversal T/D/E: **0.996 / 4.229 / 4.181 s**. GETNEXT was measured on the smaller 736-cell slice only.

## Why slower-than-0.7.2 pool results remain visible

These are **three separate schedules**, not different estimates from one experiment. Entries are paired median wall-time ratios for whole warm64 batches, placement 1 / 2. Above 1 means the numerator took longer. The cross-library baseline above is a fourth, different fixture.

| Comparison | 0.7.3 / 0.7.2 | Pre-release 0.7.4 / 0.7.2 | Pre-release 0.7.4 / 0.7.3 |
|---|---:|---:|---:|
| [Original full study][original], before compatibility fixes (superseded) | 1.166 / 1.125 | 1.089 / 1.089 | 0.925 / 0.942 |
| [Corrected full study][corrected] | 1.311 / 1.396 | 1.359 / 1.298 | 0.981 / 0.959 |
| [Merged-source, pool-only repeat][pool] | 1.0879 / 1.1314 | 1.0664 / 1.0961 | 0.9886 / 0.9508 |

The unchanged published wheels also moved relative to one another. The same-session old/new comparison needed to attribute the shift to a particular fix does not exist. In the corrected full study the 476-byte capped GETBULK builder improved vs 0.7.3 (0.406 / 0.414 wall p50); fitting responses were mixed. Filtered MIB hits read 1 module instead of 10; qualified misses and unindexed scalar instances needed **more** reads to verify the answer. These are different workloads and must not be averaged.

## Other public paths: results and limits

| Profile | Observation | Limit or adverse outcome |
|---|---|---|
| [Notifications][notify] | 41,472 verified timed receipts; 3,456 actual INFORM ACKs. A 16-trap sender burst with 26 bindings reached its last receipt in T 5.909 / 5.825 ms vs E 96.615 / 122.397 ms (p50). | D delivered messages but emitted unhandled asynchronous errors; **operational failure**, not a clean arm. Listener timestamps are at public delivery, not packet arrival. |
| [Ordinary SNMPv3 polling][v3] | AuthPriv cold GET including setup/discovery: T 22.231 / 24.595 ms, E 185.904 / 203.707. Warm: T 0.587 / 0.662, E 2.612 / 2.326 ms. AuthNoPriv rows are in the report. | 1,680 timed GETs against the same Net-SNMP fixture, same verified typed work. Not cryptographic throughput, security or device latency. |
| [Mixed collector][collector] | 24 × 30 s windows; 7,200 GETs and 1,440 traps verified. Mixed poll p95: T 2.789 / 2.719 ms vs E 7.156 / 7.143. | Mixed deadline misses: T 1/1,800, E 0/1,800. In a [separate continuous 180 s pair][sustain], all work completed but T/E missed 15/14 deadlines. Neither is a production soak. |
| [BER codec][codec] | Eight fixed wire vectors; 221,184 native encodes and as many decodes. A 25-binding RESPONSE decoded in T 144.182 / 120.471 vs PySNMP 2,899.684 / 3,439.331 µs per message (normalized batch p50). | Prebuilt valid messages; one shared PySNMP codec, not two engines. Not manager latency. |
| [Startup and MIB][startup] | Public import plus local construction, p50 ms: T 50.678 / 50.084, D 58.739 / 62.270, E 156.270 / 166.903. Default numeric T manager without a bundle showed zero **scoped MIB-data** reads through first GET. | D had a lower combined p95 in placement 1. Cold explicit T symbolic lookup read a module on the event-loop thread; offload moved the read, not necessarily the lag. Unequal symbolic representations preclude a speedup ratio. |
| [Responder capacity][capacity] | All 2,354,064 requests returned correct typed replies. **Original 144-cell strict schedule failed:** one poller high-water reading decreased. 3 cells rejected, 3 matched partners excluded; 138 retained for post-hoc paired diagnostics only. | No cap breach established. A [separate 12-cell follow-up][follow] passed (181,573 verified replies); it neither replaces nor repairs the original. Configured poller lanes are not measured wire concurrency or a maximum rate. |

## What the configurable harness proved

The [original six-participant demo][demo] completed 48 fresh workers, 424 eligible cells and 56 declared exclusions. It checked 500 serial GETs and, where supported, 32 × 20 shared-session async GETs. The Rust-backed Python wheel's synchronous GET was real; unsupported async and multi-binding operations were **not** scored. One placement proves the setup worked, not a six-library ranking.

A [separate controlled study][neutral] checked 84/84 slots. With the same deferred Python peer, 0.7.4 took **12.8% / 34.7% longer than 0.7.3** for serial 500-GET batches; the direction for 32 × 20 reversed across placements. The 17-slot functional proof and [audit ledger][ledger] distinguish values-only contracts, source topology, overlapping process CPU and launcher-influenced lifetime RSS. No universal performance or memory ranking follows.

[baseline]: https://github.com/tosumitdhaka/trishul-snmp/blob/c89f9cc40ef54fe3f3d9c95abeb665b0b4b88713/docs/benchmarks/trishul-snmp-0.7.4_vs_pysnmp-7.1.38/README.md
[heavy]: https://github.com/tosumitdhaka/trishul-snmp/blob/c89f9cc40ef54fe3f3d9c95abeb665b0b4b88713/docs/benchmarks/trishul-snmp-0.7.4_vs_pysnmp-7.1.38/heavy/README.md
[sparse]: https://github.com/tosumitdhaka/trishul-snmp/blob/c89f9cc40ef54fe3f3d9c95abeb665b0b4b88713/docs/benchmarks/trishul-snmp-0.7.4_vs_pysnmp-7.1.38/wide-table/RESULTS.md
[original]: https://github.com/tosumitdhaka/trishul-snmp/blob/efdf42406215b02e1a5f3b827e9d75e77866c64d/docs/benchmarks-0.7.4-final.md
[corrected]: https://github.com/tosumitdhaka/trishul-snmp/blob/4d426fc99d573c1148f201db19785652a7331dea/docs/benchmarks-0.7.4-corrected.md
[pool]: https://github.com/tosumitdhaka/trishul-snmp/blob/fedcf83afed976cf80379afeb160986eb4b8f92f/docs/benchmarks-pool64-merged.md
[notify]: https://github.com/tosumitdhaka/trishul-snmp/blob/c89f9cc40ef54fe3f3d9c95abeb665b0b4b88713/docs/benchmarks/trishul-snmp-0.7.4_vs_pysnmp-7.1.38/notifications/README.md
[v3]: https://github.com/tosumitdhaka/trishul-snmp/blob/c89f9cc40ef54fe3f3d9c95abeb665b0b4b88713/docs/benchmarks/trishul-snmp-0.7.4_vs_pysnmp-7.1.38/v3/README.md
[collector]: https://github.com/tosumitdhaka/trishul-snmp/blob/c89f9cc40ef54fe3f3d9c95abeb665b0b4b88713/docs/benchmarks/trishul-snmp-0.7.4_vs_pysnmp-7.1.38/collector/RESULTS.md
[sustain]: https://github.com/tosumitdhaka/trishul-snmp-bench/blob/86d8a28c7da757a00721e5570dae9e5fdf5e4757/docs/benchmarks/trishul-snmp-0.7.4/collector/sustained/RESULTS-180.md
[codec]: https://github.com/tosumitdhaka/trishul-snmp-bench/blob/86d8a28c7da757a00721e5570dae9e5fdf5e4757/docs/benchmarks/trishul-snmp-0.7.4/codec/README.md
[startup]: https://github.com/tosumitdhaka/trishul-snmp-bench/blob/86d8a28c7da757a00721e5570dae9e5fdf5e4757/docs/benchmarks/trishul-snmp-0.7.4/startup-mib/README.md
[capacity]: https://github.com/tosumitdhaka/trishul-snmp-bench/blob/86d8a28c7da757a00721e5570dae9e5fdf5e4757/docs/benchmarks/trishul-snmp-0.7.4/responder-capacity/RESULTS.md
[follow]: https://github.com/tosumitdhaka/trishul-snmp-bench/blob/86d8a28c7da757a00721e5570dae9e5fdf5e4757/docs/benchmarks/trishul-snmp-0.7.4/responder-capacity/FOLLOWUP.md
[demo]: https://github.com/tosumitdhaka/trishul-snmp/blob/c89f9cc40ef54fe3f3d9c95abeb665b0b4b88713/docs/benchmarks/common-harness/DEMO.md
[neutral]: https://github.com/tosumitdhaka/trishul-snmp-bench/blob/86d8a28c7da757a00721e5570dae9e5fdf5e4757/docs/benchmarks/trishul-snmp-0.7.4/neutral-v2/README.md
[ledger]: https://github.com/tosumitdhaka/trishul-snmp-bench/blob/86d8a28c7da757a00721e5570dae9e5fdf5e4757/docs/benchmarks/trishul-snmp-0.7.4/neutral-v2/AUDIT-DISPOSITIONS.md
