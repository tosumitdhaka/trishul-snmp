# Heavy Python SNMPv2c polling: 200 tables and one million addressable rows

**One million delivered integer bindings, 200 complete table walks:** Trishul took **44.66 s**, PySNMP community dispatcher **189.08 s**, and PySNMP full engine **193.90 s**, including streamed validation, on this shared, capped localhost fixture. Observed whole-sweep rates were approximately **22,393 / 5,289 / 5,157 delivered bindings/s** respectively. Peak client RSS after the sweep was 20.50 / 28.14 / 28.91 MiB. Full stress is one complete pass per arm, not a replicated speedup claim. The separately replicated 20,000-binding sweeps had lower Trishul elapsed time in every paired block.

**Where the advantage was weaker or reversed:** Full-stress GET1 p95 favored D (2.359–2.425 ms bound vs T 2.556–2.621 ms). In the swapped placement, two GET10 comparisons (one versus each PySNMP backend) favored PySNMP despite aggregate paired medians favoring T. GET1 D/T was only 1.11× in that placement, within observed same-build fluctuation (T/T 2.04×, D/D 1.79×). Do not generalize a million-row sweep ratio to each individual request or to other devices or workloads. See the per-arm controls and shared-VM steal observations.

<!-- tables:start -->
### Completed work

Full: 3 fresh workers; 138,633 verified non-warmup request/reply exchanges, 3,105,000 delivered integer bindings, 3,135,033 returned wire bindings. Repeat: 30 workers; 240,210 exchanges, 855,000 delivered bindings, 861,090 wire bindings. Warmup exchanges excluded: 9/90. No incomplete, failed, extra or missing request/response in the accepted runs.

Full collection 2027-01-01T10:09:30+00:00 to 2027-01-01T10:18:41+00:00 UTC; repeat collection 2027-01-01T10:18:41+00:00 to 2027-01-01T10:25:56+00:00 UTC.

### Full stress: one sweep per arm

Wall seconds for each complete phase, including checked-result processing; client process CPU seconds in its own columns. These are one-pass descriptive ratios, not replicated median speedups.

| Case | T wall s | D wall s | E wall s | T CPU s | D CPU s | E CPU s | D/T wall | E/T wall |
|---|---|---|---|---|---|---|---|---|
| GET1 | 9.468 | 12.515 | 30.851 | 4.533 | 9.185 | 23.741 | 1.32 | 3.26 |
| GET10 | 1.302 | 2.981 | 6.032 | 0.611 | 2.369 | 5.173 | 2.29 | 4.63 |
| GETNEXT slices (1k each) | 4.436 | 15.784 | 17.778 | 2.239 | 10.975 | 13.864 | 3.56 | 4.01 |
| GETNEXT whole table (5k) | 2.800 | 8.014 | 7.307 | 1.332 | 5.671 | 5.911 | 2.86 | 2.61 |
| GETBULK whole tables (5k each) | 44.657 | 189.081 | 193.903 | 18.597 | 159.325 | 165.922 | 4.23 | 4.34 |

**Delivered bindings/s** over the whole checked phase (not packet/s or saturated wire capacity):

| Case | T | D | E |
|---|---|---|---|
| GET1 | 1,056 | 799 | 324 |
| GET10 | 7,678 | 3,354 | 1,658 |
| GETNEXT slices (1k each) | 2,254 | 634 | 562 |
| GETNEXT whole table (5k) | 1,786 | 624 | 684 |
| GETBULK whole tables (5k each) | 22,393 | 5,289 | 5,157 |

Per-operation wall latency bounds (ms), not per-row or per-PDU walk latency. P95 suppressed where fewer than 20 observations. Memory is MiB: process peak RSS before→after, current /proc RSS and virtual size at end.

| Case | Arm | Operations | P50 bound | P95 bound | Peak RSS | End VmRSS | End VmSize |
|---|---|---|---|---|---|---|---|
| GET1 | T | 10000 | 0.541–0.557 | 2.556–2.621 | 20.38 → 20.50 | 20.65 | 113.25 |
| GET1 | D | 10000 | 0.983–0.999 | 2.359–2.425 | 23.58 → 23.58 | 23.72 | 117.25 |
| GET1 | E | 10000 | 2.359–2.425 | 6.160–6.291 | 28.04 → 28.41 | 28.60 | 121.93 |
| GET10 | T | 1000 | 0.885–0.901 | 3.015–3.080 | 20.50 → 20.50 | 20.66 | 113.25 |
| GET10 | D | 1000 | 2.228–2.294 | 5.505–5.636 | 23.58 → 23.71 | 23.73 | 117.25 |
| GET10 | E | 1000 | 5.374–5.505 | 9.699–9.961 | 28.41 → 28.54 | 28.64 | 121.93 |
| GETNEXT slices (1k each) | T | 10 | 402.653–411.042 | — | 20.50 → 20.50 | 20.69 | 113.25 |
| GETNEXT slices (1k each) | D | 10 | 1509.949–1543.504 | — | 23.71 → 28.14 | 27.61 | 120.48 |
| GETNEXT slices (1k each) | E | 10 | 1644.167–1677.722 | — | 28.54 → 28.66 | 28.70 | 121.93 |
| GETNEXT whole table (5k) | T | 1 | 2800.172–2800.172 | — | 20.50 → 20.50 | 20.69 | 113.25 |
| GETNEXT whole table (5k) | D | 1 | 8013.639–8013.639 | — | 28.14 → 28.14 | 27.61 | 120.48 |
| GETNEXT whole table (5k) | E | 1 | 7307.346–7307.346 | — | 28.66 → 28.66 | 28.73 | 121.93 |
| GETBULK whole tables (5k each) | T | 200 | 209.715–213.910 | 310.378–318.767 | 20.50 → 20.50 | 20.70 | 113.25 |
| GETBULK whole tables (5k each) | D | 200 | 905.970–922.747 | 1275.068–1308.623 | 28.14 → 28.14 | 27.62 | 120.48 |
| GETBULK whole tables (5k each) | E | 200 | 939.524–956.301 | 1241.514–1275.068 | 28.66 → 28.91 | 28.94 | 121.93 |

### Replicated smaller profile

Each cell is placement 1 / 2; three independent three-arm blocks in each placement. Wall seconds are medians of full phase durations. Ratios are medians of within-block ratios. Direction count is number of paired blocks with competitor taking longer (out of three each placement).

| Case | T wall s | D wall s | E wall s | D/T | D slower | E/T | E slower |
|---|---|---|---|---|---|---|---|
| GET1 | 0.230 / 0.645 | 0.853 / 0.793 | 0.929 / 0.921 | 3.58 / 1.11 | 3/3 / 3/3 | 4.04 / 1.43 | 3/3 / 3/3 |
| GET10 | 0.129 / 0.182 | 0.289 / 0.411 | 0.633 / 0.535 | 2.96 / 2.26 | 3/3 / 2/3 | 4.84 / 2.94 | 3/3 / 2/3 |
| GETNEXT slices (1k each) | 1.113 / 1.170 | 3.274 / 4.103 | 4.039 / 3.623 | 2.89 / 2.75 | 3/3 / 3/3 | 3.63 / 3.10 | 3/3 / 3/3 |
| GETNEXT whole table (5k) | 2.465 / 2.507 | 8.213 / 7.335 | 9.757 / 9.475 | 3.26 / 2.93 | 3/3 / 3/3 | 4.66 / 3.49 | 3/3 / 3/3 |
| GETBULK whole tables (5k each) | 0.804 / 0.786 | 4.178 / 4.208 | 4.112 / 4.545 | 4.89 / 5.35 | 3/3 / 3/3 | 4.82 / 3.76 | 3/3 / 3/3 |

Same-build controls: larger/smaller phase wall duration for the one duplicate pair per arm/placement, not confidence intervals.

| Case | T/T | D/D | E/E |
|---|---|---|---|
| GET1 | 1.02 / 2.04 | 1.86 / 1.79 | 1.16 / 1.08 |
| GET10 | 1.14 / 1.72 | 2.59 / 1.44 | 1.20 / 1.16 |
| GETNEXT slices (1k each) | 1.04 / 1.16 | 2.37 / 1.41 | 1.19 / 1.23 |
| GETNEXT whole table (5k) | 1.23 / 1.03 | 1.08 / 1.64 | 1.04 / 1.06 |
| GETBULK whole tables (5k each) | 1.30 / 1.19 | 1.21 / 1.09 | 1.28 / 1.09 |

### Environment observations

full, placement 1, client/fixture CPUs [0, 1]: client steal 16.0–23.0%, fixture steal 6.1–16.7%. Fixture high-water RSS 22.25 → 22.38 MiB. Fixture process CPU through shutdown snapshot 114.6s.

repeat, placement 1, client/fixture CPUs [0, 1]: client steal 5.9–33.4%, fixture steal 4.2–16.2%. Fixture high-water RSS 22.12 → 22.37 MiB. Fixture process CPU through shutdown snapshot 52.8s.

repeat, placement 2, client/fixture CPUs [1, 0]: client steal 7.3–31.5%, fixture steal 5.0–23.9%. Fixture high-water RSS 22.12 → 22.38 MiB. Fixture process CPU through shutdown snapshot 52.8s.
<!-- tables:end -->

## Design and measured identities

This extends the [capped baseline](../README.md), not its historical timing samples. Same measured installed packages: **T** = trishul-snmp 0.7.4, exact merged main [fedcf83](https://github.com/tosumitdhaka/trishul-snmp/commit/fedcf83afed976cf80379afeb160986eb4b8f92f), **D** = PySNMP 7.1.38 lightweight v1arch asyncio community dispatcher, **E** = PySNMP 7.1.38 v3arch asyncio full engine. All traffic is SNMPv2c, all numeric OIDs, one reused target/socket, zero retries, 2-second timeout. See the [exact source and wheel closure](../README.md#what-was-compared) and [wheel lock](../wheels.lock); heavy source provenance includes both the immutable baseline resource helper and wheel lock.

One separately constrained Trishul V2cResponder runs a **lazy deterministic data source**, with **200 distinct logical single-column table subtrees, five slices per table and 1,000 integer records per slice, for 5,000 rows per table / 1,000,000 addressable rows**. Each OID has suffix (table, slice, row) under the documentation enterprise number 32473. Values are rank+1; all distinct. Fifty sentinel objects after the final table provide exact termination semantics. The source computes next/exact values from arithmetic, never instantiates a million-row Python collection. This is not a wide multi-column conceptual table, MIB parsing, device-memory benchmark, or a production SNMP agent. All measured traffic is IPv4 UDP localhost; receiver has one port, and each client is checked to use one actual UDP sender port across all phases. The server is fixed across competing arms within a CPU placement.

**Hard and soft RLIMIT_AS = 1,073,741,824 bytes** and singleton logical CPU affinity before exec; independently applied to client, fixture and controller. Controller uses a third logical CPU. Each verifies the actual kernel limits, all observed threads' affinity, and failure of an additional inaccessible 1 GiB mapping with ENOMEM. No delegated cgroup: this is an address-space limit, not a physical RAM cgroup, and pinned guest CPUs are not exclusive physical cores. Per-phase process CPU and Linux ru_maxrss (peak, KiB), /proc/self/status VmRSS (current) and VmSize (virtual) are recorded for clients. The independently sampled /proc RSS may slightly exceed the recorded ru_maxrss; do not infer a contradiction or combine different sources into a single peak. Fixture usage and CPU/steal deltas are recorded. Client phase memory measurements exclude final provenance hashing/teardown. Fixture high-water includes initial package verification and stays cumulative across clients. Process and wall clocks are sampled separately; these are measured clock deltas, not utilization fractions. Scheduling, guest accounting and shared-VM contention can alter both.

### Identical work

| Phase | Full stress per client | Replicated subset per client | UDP exchanges (full / repeat) |
|---|---|---|---:|
| GET1 | 10,000 distinct numeric requests, interleaved across all 200 tables | 500 distinct requests | 10,000 / 500 |
| GET10 | 1,000 requests with 10 distinct OIDs each; same 10,000 OIDs as full GET1 | 100 requests ×10 | 1,000 / 100 |
| WALK slices | 10 separate 1,000-row GETNEXT slice roots in 10 distinct tables | 2 distinct slices ×1,000 | 10,010 / 2,002 |
| WALK table | One fully consumed 5,000-row GETNEXT table | Same size, rotated table | 5,001 / 5,001 |
| BULKWALK tables | 200 separate, fully consumed 5,000-row GETBULK table subtrees, all one million rows | 4 separate 5,000-row tables | 20,200 / 404 |

The BULKWALK sweep is **200 separate public walk invocations**, not one ancestor-root invocation. Each uses max repetitions 50 and zero nonrepeaters, 100 data replies of 50 rows followed by one terminating reply of 50 out-of-table rows. Final table terminates on sentinel rows. Thus full BULKWALK has 1,000,000 **delivered** bindings and 1,010,000 **wire** reply bindings. The next-table termination response is checked even though the public subtree walker discards it. GETNEXT similarly includes the single out-of-prefix final reply per subtree. The fixture generates and verifies all wire typed rows and request IDs/status/parameters (including every termination reply); a separately generated mathematical expected request sequence verifies its per-phase canonical transcript hash. The client checks every yielded typed value/OID and ordering and produces a streamed returned-rank hash. Both hashes are replayed mathematically offline. Any error/timeout, missing/extra packet, incorrect binding, incomplete operation, source-port change or cap mismatch fails collection; a partial attempt ledger is retained locally and partial work is never treated as a completed phase.

The heavy fixture deliberately decodes and audits **every** reply and hashes the entire transcript. This costly, common server-side correctness work is included in wall timing and is identical for all arms. It differs from the baseline's lighter timed fixture and cannot be used to infer the baseline's rates. Trishul uses the public manager and its streaming iterator; PySNMP reuses its chosen dispatcher/engine, numeric auth, reusable UDP target and context where applicable. The dispatcher uses raw numeric OID/NULL inputs to avoid implicit MIB output lookup; the full engine uses numeric ObjectType and both request lookupMib=False. Walk generators can perform internal numeric MIB-view initialization. All walks stream and validate each binding without materializing a whole table in either adapter. The synthetic source and oracle hold at most a reply-sized group plus bounded counters/histograms, not all rows.

**Timing:** GET per-call wall and CPU clocks cover the public await; argument preparation and validation are outside those intervals. Whole GET sweep clocks cover argument preparation, calls, histogram updates and validation. Walk latency is a whole completed **subtree** including streamed verification and generator completion; whole walk sweep includes that verification, argument construction and all table invocations. The APIs yield rows vs response groups differently, so there is no fabricated per-wire-PDU latency distribution. The CSV includes actual exchanges/s, delivered bindings/s, operations/s, wall and CPU clocks, memory and bounded quantiles separately. Operations/s for a walk is complete subtrees/s. All throughput rates are derived from whole checked phases, not network capacity. Histogram bins are powers of two divided into 32 equal subdivisions per octave, recorded with exact sample counts, sums and observed extrema; nearest-rank p50/p95 is a **bounded interval**, not an invented exact timing. No p95 is printed for fewer than 20 operations. The two slice and single whole-table repeat phases therefore have no defensible within-worker tail quantile. Raw JSON records bounded histograms, not millions of measurements.

### Order, limits and interpretation

Warmup: one GET1, one GET10 and a 50-binding GETBULK, three exchanges/61 bindings per worker, excluded from phase results. Fresh processes repeat the same operation order: GET1, GET10, slices, table, BULKWALK. The 3-arm full profile is serial E/D/T, one sweep per arm on one placement, descriptive only. The smaller profile has two CPU-swapped placements, three balanced independent three-arm blocks and one same-arm pair per arm per placement, 30 workers total. The block orders are preregistered in the [design](design.py). Even controls are complete independent worker runs, not adjacent samples in one process. Timing ratios for replicate blocks use matching fixture and workloads within a block; different table roots between blocks deliberately exercise different subtrees. Do not pool full and repeat cohorts or claim equivalent precision.

Only SNMPv2c numeric local polling is measured. No remote device, real OID catalogue, MIB parsing, symbolic lookup, loss/retry stress, SNMPv1, SNMPv3 security, notifications, parallel request fanout, wide-table multi-column acquisition, or saturation is measured here. These are sequential heavy per-device calls and completed subtrees. See the separate baseline for small-request fanout results.

## Reproduce

Use the [baseline preparation entry point](../README.md#reproduce-or-audit), which verifies exact package/build hashes in fresh isolated environments. Then from the repository root:

```bash
bench="$PWD/docs/benchmarks/trishul-snmp-0.7.4_vs_pysnmp-7.1.38"
heavy="$bench/heavy"
work="$(mktemp -d)"
git worktree add --detach "$work/source" fedcf83afed976cf80379afeb160986eb4b8f92f
python3 "$bench/prepare.py" "$work/source" "$work/env"
# Run sequentially; at least three allowed CPUs; optionally pass --cpus X,Y,Z.
for p in smoke full repeat; do
  python3 "$heavy/run.py" --trishul "$work/env/T/bin/python" --pysnmp "$work/env/P/bin/python" \
    --profile "$p" --output "$work/$p.json"
done
```

Full and repeat can take tens of minutes on a shared VM. The runner refuses to overwrite files, writes a flushed attempt ledger alongside the desired output, and emits stage progress. Smoke is parity-only and not a timed benchmark for comparison. Nothing needs Internet access after wheel preparation. Reproduction requires the baseline folder alongside this folder, not just heavy scripts in isolation.

Inspect [full raw](full.json), [repeat raw](repeat.json), [full CSV](full.csv), [repeat CSV](repeat.csv) and [separate parity preflight](smoke.json). With Python stdlib and no SNMP packages installed, run the frozen-evidence replay from the extracted benchmark parent folder:

```bash
python3 heavy/replay.py all --reference
python3 heavy/report_tables.py --check
python3 heavy/test_replay.py
```

Offline replay confirms identities, checkable arithmetic/semantic transcripts, schedule, histogram sample counts/intervals/sums, allowed resource bounds, completion and byte-identical regenerated CSV. It checks [evidence SHA-256](evidence.sha256.json) against the frozen artifacts, not a signature of independent hardware. The table generator reconstructs the displayed figures. New raw measurements may vary; do not expect times to be identical across hosts.
