# Benchmarks

**Current cross-library study:** [Python trishul-snmp 0.7.4 vs both PySNMP 7.1.38 asyncio APIs](benchmarks/trishul-snmp-0.7.4_vs_pysnmp-7.1.38/README.md), with one logical CPU and a 1 GiB address-space limit per process. Includes exact loopback v2c results, raw timings, controls, and a runnable harness.

**Heavy-table extension:** [200 tables / one million addressable records](benchmarks/trishul-snmp-0.7.4_vs_pysnmp-7.1.38/heavy/README.md), including full million-binding BULKWALK sweeps per client, sustained GET and GETNEXT, capped streaming fixtures and independent replicated smaller-profile controls.

**Notification integration:** [public SNMPv2c trap send, actual listener receipt and INFORM ACK](benchmarks/trishul-snmp-0.7.4_vs_pysnmp-7.1.38/notifications/README.md), including serial and bounded bursts, exact delivery evidence and an observed PySNMP v1arch background-error limitation.

**SNMPv3 polling integration:** [cold discovery and warmed authNoPriv/authPriv GET](benchmarks/trishul-snmp-0.7.4_vs_pysnmp-7.1.38/v3/README.md), with identical verified public GET results and normal discovery/secured exchange counts, pinned independent localhost Net-SNMP fixture, wall/CPU and RSS controls.

**Mixed polling/notification collector:** [isolated and mixed 30-second trials](benchmarks/trishul-snmp-0.7.4_vs_pysnmp-7.1.38/collector/README.md), with scheduled and completed requests, deadline misses, verified trap receipts, latency tails and RSS trends. These are repeated short windows, not a continuous soak test.

**Reusable comparison runner:** [configuration and adapter guide](benchmarks/common-harness/README.md) and [six-participant demonstration results](benchmarks/common-harness/DEMO.md), covering actual configurable numeric v2c workloads including 500 sequential GETs and shared-session 32 × 20 GETs. The capability grid distinguishes currently runnable neutral cases from pinned specialist profiles and unsupported operations.

**Wide sparse tables:** [realistic mixed-type sparse WALK/BULKWALK workloads](benchmarks/trishul-snmp-0.7.4_vs_pysnmp-7.1.38/wide-table/README.md), including full 32-column × 1,000-row sparse BULKWALK with exact cell/order/termination and complete wire count proof.

**Post-merge, January 1:** [warm 64-endpoint retest](benchmarks-pool64-merged.md) compares the merged 0.7.4 wheel with 0.7.2 and 0.7.3. Paired wall p50 versus 0.7.2 was +6.6%/+9.6%, rather than the full study’s +35.9%/+29.8%. Only this reused-pool case was timed.

**Full-matrix results:** [corrected 0.7.4 installed-wheel audit rerun](benchmarks-0.7.4-corrected.md). After three compatibility corrections, including reverting the measured walk optimization, the same full two-placement and four-wheel matrix was rerun on the exact corrected candidate, which remains unreleased. The report gives the cap improvement, MIB verification costs, inherited pooled and V1 signals, adverse timings and measured correction tradeoffs, with exact identities and controls.

**Previous candidate:** [immutable #114 measurement](https://github.com/tosumitdhaka/trishul-snmp/blob/efdf42406215b02e1a5f3b827e9d75e77866c64d/docs/benchmarks-0.7.4-final.md) ([local historic report](benchmarks-0.7.4-final.md)) measured the prior candidate before the three corrective changes, including the walk prototype now reverted. Do not treat its timing or its then-current retained-change descriptions as measurements or decisions for the corrected release. The corrected report explains the between-run warm-64 shift without inferring a causal cost from unpaired studies.

The [da9eae3 installed-wheel result and replay](benchmark-release-replay.md) and [December 29 two-run comparison](benchmarks-0.7.4.md) retain their original input identities and measurements. The studies below used different snapshots and are not pooled with the corrected study.

Earlier studies include the [three-release benchmark](#three-release-benchmark),
the [64-endpoint release study](#extended-64-endpoint-release-study), the
[16-endpoint comparison](#paired-release-benchmark) and the
[paired responder measurements](#paired-073-and-074-candidate-results).
The comparisons with `pysnmp 7.1.32` and Net-SNMP `5.9.3` used 0.7.2.

---

## Three-release benchmark

This earlier run includes [v0.7.2 (A)](https://github.com/tosumitdhaka/trishul-snmp/commit/2402b901b3899a38f10c09fd8d7163423e63ee30),
[v0.7.3 (B)](https://github.com/tosumitdhaka/trishul-snmp/commit/6458689a3c2ac7f6f902d695d03af66d651ec919),
and the [unreleased 0.7.4 candidate (C)](https://github.com/tosumitdhaka/trishul-snmp/commit/f57579f36c77c0d7533251a2c48c4db94707c4fc).
It does not combine samples with the older two-release studies.

**What 0.7.3 changes:** For the identical capped GETBULK reply, median
wall time was **132 → 294 → 123 µs** across A, B and C. In every launch
order, C took less time than B (median within-triplet ratio **0.43×**;
range **0.38–0.48×**). Client CPU showed the same result. B re-encodes
prefixes while searching for the largest reply that fits; C reuses the
encoded bytes. The replies are identical: 12 rows / 476 bytes, with a
13th row requiring 513 bytes. Peak traced Python heap from one separate
untimed builder call was **4,682 → 6,342 → 4,721 bytes**; each release's
peak was identical across its six workers.

**Pool finding:** At 16 endpoints, reused pool wall ratios B/A, C/B and
C/A were **1.05×, 0.97× and 1.08×**; at 64 they were **0.74×, 1.09× and
0.86×**. The 64-endpoint C/A ratio ranged **0.61–1.69×**, and the
same-build control reached **1.60×**. The previous high-fan-out slowdown
therefore did not reproduce cleanly in this run. The 64-endpoint
standalone managers had a similar C/B direction (**1.17×**). We cannot
call a portable pool regression, equivalence, or a pool-specific cause
from these noisy measurements. The peer-IP normalization documented in
the earlier attribution was already present in 0.7.3, so it cannot by
itself explain a 0.7.3 → 0.7.4 change. All **89,024 timed operations**
finished without exceptions or timeouts.

### Apples-to-apples method

- Each release was built with CPython 3.12.16 and Hatchling 1.33.0.
  Both older wheels were byte-for-byte identical to their published GitHub
  wheels. The harness checked every installed wheel's package Python files
  against its pinned checkout, then used the same fresh offline, no-deps
  install procedure for all three. Each worker verified the distribution
  version and module origins before and after running. Install, import,
  and fixture setup times are outside the timed workloads.
- One fixed candidate-wheel responder process served **64 IPv4 localhost
  ports**; each endpoint returned a distinct known value. On the same Linux
  6.18.64 x86-64 AMD EPYC 7763 VM, client workers were on virtual CPU 2 and
  the fixture on 5; no physical-core placement was proven. All workers
  ran one at a time. Host snapshots include scheduler counters where
  available. The client vCPU reported **15–43%** steal in the release
  workers; cgroup throttle counters were not exposed.
- Four v0.7.2/v0.7.2 noise controls (XY/YX/XY/YX), then six fresh release
  triplets: **ABC, CBA, BCA, ACB, CAB, BAC**. Each release appears twice in
  each position. Within a triplet all releases run the same workload order;
  that order rotates across triplets.
- The proof checks exact ordered OIDs, types and values on both sides of
  each timed case; the two matched builder cases also require byte-identical
  replies. The old 484-byte integer-cap case is **not timed**: v0.7.2 gives
  12 rows / 257 bytes, and v0.7.3 and 0.7.4 give the same 23 rows / 469 bytes.
  Exceptions and timeouts abort a worker; there were no retries.
- Per worker: 200 calls per GET 1/GET 10/GETBULK R25, 72 walks of 200 OIDs,
  128 batches at 1/4 endpoints, 64 batches at 16/64 endpoints, and 800 calls
  per fitting/capped builder. Warm-up counts were 30/12/16/100 for those
  groups, respectively. One pool batch waits for each endpoint's one-OID GET.
  The cold row includes pool construction, opening and closing; the warm row
  reuses one pool. Standalone uses one reusable manager per endpoint.
- Wall timings include loopback and scheduling; the same operations also
  record **worker process CPU** (client, or the in-process builder; not fixture CPU), which excludes
  descheduling but is not a fixed-cycle measurement. Neither is real-device
  latency. SNMPv3, WAN traffic, import latency and third-party comparisons
  are not part of this run.

### Wall time

Each release column gives the median worker p50 / p95, in µs per complete
operation or batch. The three ratios are medians of the **within-triplet
ratios** (above 1 is slower); they are not ratios of the displayed columns.
A/A is the largest same-build fold difference across four controls, a drift
check rather than a confidence interval.

| Workload | A p50 / p95 | B p50 / p95 | C p50 / p95 | B/A · C/B · C/A | Max A/A |
|---|---:|---:|---:|---:|---:|
| Manager GET 1 | 340.8 / 1,467.6 | 269.4 / 606.1 | 265.5 / 447.0 | 0.92× · 0.97× · 0.84× | 3.16× |
| Manager GET 10 | 713.2 / 3,398.4 | 653.7 / 2,083.0 | 606.8 / 2,660.9 | 0.93× · 0.94× · 0.77× | 1.46× |
| Manager GETBULK R25 | 1,052.0 / 3,279.8 | 710.2 / 2,340.4 | 811.7 / 2,831.5 | 0.72× · 1.29× · 0.88× | 1.55× |
| Manager bulkwalk, 200 OIDs | 9,216.3 / 22,741.3 | 9,722.0 / 24,091.3 | 9,871.7 / 28,083.1 | 0.94× · 1.11× · 1.06× | 1.26× |
| Reused pool, 1 | 410.3 / 1,425.2 | 432.3 / 1,197.3 | 558.9 / 2,526.3 | 1.02× · 1.52× · 1.25× | 1.84× |
| Cold pool, 1 | 712.0 / 2,688.9 | 998.1 / 4,300.8 | 747.8 / 2,830.7 | 1.54× · 0.77× · 0.91× | 1.71× |
| Standalone managers, 1 | 387.9 / 1,279.1 | 602.8 / 2,168.4 | 417.4 / 2,288.4 | 1.34× · 1.16× · 1.24× | 1.59× |
| Reused pool, 4 | 974.1 / 3,703.0 | 759.3 / 2,379.4 | 785.7 / 2,094.7 | 0.77× · 1.04× · 0.82× | 2.00× |
| Cold pool, 4 | 1,227.1 / 3,817.1 | 1,043.7 / 2,565.1 | 1,109.6 / 3,648.0 | 1.10× · 0.87× · 0.92× | 1.84× |
| Standalone managers, 4 | 696.7 / 2,190.9 | 750.4 / 2,132.8 | 724.0 / 1,803.4 | 1.01× · 1.02× · 0.97× | 1.64× |
| Reused pool, 16 | 2,604.0 / 5,886.6 | 3,212.3 / 8,798.2 | 2,370.6 / 6,477.1 | 1.05× · 0.97× · 1.08× | 1.23× |
| Cold pool, 16 | 2,537.1 / 7,491.7 | 3,580.3 / 6,966.7 | 4,068.4 / 9,775.7 | 1.22× · 1.35× · 1.32× | 1.35× |
| Standalone managers, 16 | 2,227.8 / 5,294.9 | 2,007.7 / 4,309.7 | 1,947.6 / 4,654.8 | 0.81× · 1.15× · 0.90× | 1.61× |
| Reused pool, 64 | 12,358.2 / 30,953.8 | 9,985.4 / 17,318.2 | 9,822.2 / 20,626.5 | 0.74× · 1.09× · 0.86× | 1.60× |
| Cold pool, 64 | 11,710.5 / 23,478.7 | 11,200.7 / 28,367.8 | 11,669.5 / 22,420.7 | 1.08× · 1.04× · 1.05× | 2.52× |
| Standalone managers, 64 | 8,291.1 / 20,226.1 | 6,873.1 / 15,257.8 | 8,025.5 / 12,751.4 | 0.76× · 1.17× · 0.81× | 1.24× |
| Responder builder, fitting | 98.1 / 504.9 | 104.1 / 410.3 | 106.6 / 718.1 | 1.02× · 0.99× · 1.09× | 1.16× |
| Responder builder, matched cap | 132.4 / 619.9 | 294.5 / 989.3 | 123.4 / 587.7 | 2.24× · 0.43× · 0.94× | 1.19× |

<details>
<summary>Worker process CPU, same operations</summary>

Same units and summaries as for wall time. No fixture/server CPU is included.

| Workload | A p50 / p95 | B p50 / p95 | C p50 / p95 | B/A · C/B · C/A | Max A/A |
|---|---:|---:|---:|---:|---:|
| Manager GET 1 | 182.9 / 654.5 | 153.0 / 332.3 | 148.1 / 261.8 | 0.85× · 0.98× · 0.85× | 2.42× |
| Manager GET 10 | 330.6 / 1,603.4 | 343.3 / 1,327.2 | 306.5 / 1,049.6 | 1.02× · 0.93× · 0.87× | 1.41× |
| Manager GETBULK R25 | 425.5 / 1,612.9 | 360.0 / 1,117.1 | 405.9 / 1,307.0 | 0.79× · 1.12× · 0.97× | 1.52× |
| Manager bulkwalk, 200 OIDs | 4,336.8 / 11,632.9 | 4,735.1 / 10,322.3 | 4,845.2 / 13,013.7 | 1.01× · 1.08× · 1.06× | 1.11× |
| Reused pool, 1 | 222.7 / 742.8 | 247.8 / 670.6 | 274.4 / 1,247.9 | 1.08× · 1.30× · 1.33× | 1.61× |
| Cold pool, 1 | 407.9 / 1,849.2 | 592.6 / 2,669.9 | 488.5 / 1,846.2 | 1.52× · 0.83× · 1.03× | 1.62× |
| Standalone managers, 1 | 207.8 / 608.7 | 245.9 / 1,483.3 | 227.1 / 929.4 | 1.12× · 1.13× · 1.12× | 1.48× |
| Reused pool, 4 | 819.9 / 2,838.7 | 751.6 / 2,242.4 | 774.9 / 1,811.1 | 0.95× · 1.07× · 1.01× | 1.63× |
| Cold pool, 4 | 1,085.7 / 3,524.0 | 1,022.9 / 2,462.7 | 1,056.1 / 2,700.5 | 1.13× · 0.92× · 0.99× | 1.69× |
| Standalone managers, 4 | 693.9 / 1,663.9 | 676.8 / 1,711.6 | 668.4 / 1,711.3 | 0.93× · 1.00× · 0.87× | 1.16× |
| Reused pool, 16 | 2,557.9 / 5,585.1 | 3,200.3 / 8,223.2 | 2,337.8 / 6,366.7 | 1.06× · 0.95× · 1.08× | 1.22× |
| Cold pool, 16 | 2,480.4 / 7,225.0 | 3,452.1 / 6,613.6 | 3,858.0 / 9,720.5 | 1.20× · 1.31× · 1.31× | 1.27× |
| Standalone managers, 16 | 2,214.3 / 5,213.6 | 1,986.3 / 4,313.0 | 1,922.0 / 4,657.6 | 0.81× · 1.12× · 0.90× | 1.58× |
| Reused pool, 64 | 12,297.6 / 30,191.3 | 9,809.5 / 17,314.6 | 9,680.9 / 18,902.5 | 0.73× · 1.07× · 0.85× | 1.58× |
| Cold pool, 64 | 11,702.5 / 22,865.2 | 11,042.8 / 28,371.5 | 11,632.9 / 21,765.4 | 1.06× · 1.05× · 1.04× | 2.45× |
| Standalone managers, 64 | 8,294.2 / 19,305.6 | 6,876.3 / 14,474.2 | 7,893.4 / 12,754.7 | 0.76× · 1.15× · 0.80× | 1.23× |
| Responder builder, fitting | 98.7 / 506.9 | 104.8 / 415.0 | 107.4 / 720.3 | 1.02× · 0.99× · 1.09× | 1.17× |
| Responder builder, matched cap | 133.1 / 653.7 | 295.9 / 991.9 | 124.2 / 590.6 | 2.25× · 0.43× · 0.94× | 1.20× |

</details>

<details>
<summary>Order sensitivity for the higher fan-outs</summary>

Each cell compares the paired wall median ratio when the denominator
release ran first versus when it ran after the numerator (three each).

| Workload | B/A (first / second) | C/B (first / second) | C/A (first / second) |
|---|---:|---:|---:|
| Reused pool, 16 | 1.11× / 0.98× | 1.17× / 0.77× | 1.07× / 1.09× |
| Cold pool, 16 | 0.89× / 1.55× | 1.37× / 1.33× | 1.44× / 1.19× |
| Standalone managers, 16 | 0.85× / 0.77× | 1.28× / 1.01× | 1.15× / 0.78× |
| Reused pool, 64 | 0.67× / 0.75× | 1.05× / 1.13× | 1.37× / 0.84× |
| Cold pool, 64 | 0.98× / 1.19× | 1.14× / 0.91× | 1.28× / 0.93× |
| Standalone managers, 64 | 0.72× / 0.81× | 1.06× / 1.27× | 1.54× / 0.77× |
| Responder builder, matched cap | 2.31× / 2.14× | 0.45× / 0.39× | 0.91× / 0.97× |

</details>

**Independent repeat:** Same installed wheels, a different VM core pair
(client 8, fixture 7), one A/A control, then ABC and CBA for a smaller
subset. The matched capped builder C/B wall ratios were **0.48× and 0.40×**;
worker CPU ratios were **0.48× and 0.41×** (A/A about **1.00×** on both clocks).
Traced heap was identical
to the primary study. The pool comparison changed direction: C/B at 16
endpoints was **1.70× then 0.54×**; at 64 it was **0.85× then 1.52×**.
The repeat reported **30–57%** VM vCPU steal, so it corroborates the builder
result, not a portable wall-latency estimate for the pool.

### Reproduce

To replay this earlier study, use the [original driver at 1668e93](https://github.com/tosumitdhaka/trishul-snmp/blob/1668e93eb1984106c23f5033cf3985780180435c/scripts/benchmark_release_pair.py).
The current driver adds five MIB cases and checks each timed reply.

```sh
work=$(mktemp -d)
git show 1668e93eb1984106c23f5033cf3985780180435c:scripts/benchmark_release_pair.py > "$work/driver.py"
git worktree add --detach "$work/a" 2402b901b3899a38f10c09fd8d7163423e63ee30
git worktree add --detach "$work/b" 6458689a3c2ac7f6f902d695d03af66d651ec919
git worktree add --detach "$work/c" f57579f36c77c0d7533251a2c48c4db94707c4fc
python3 -m venv "$work/build"
"$work/build/bin/python" -m pip install --upgrade pip
"$work/build/bin/python" -m pip install hatchling==1.33.0
for source in "$work/a" "$work/b" "$work/c"; do
  "$work/build/bin/python" -m pip wheel --no-deps --no-build-isolation \
    --wheel-dir "$work/wheels" "$source"
done
"$work/build/bin/python" -B -P -S "$work/driver.py" \
  --study --baseline "$work/a" --midpoint "$work/b" --candidate "$work/c" \
  --wheelhouse "$work/wheels" --client-cpu 2 --fixture-cpu 5 \
  --controls 4 --pairs 6 --out "$work/results"
```

Use Linux and two available CPU numbers. See `environment.json` for artifact
and driver hashes; `AA` and `ABC` contain per-call wall/CPU samples and per-worker
summaries. Omit `--wheelhouse` to reproduce with matched source imports
instead of wheels. Prior paired commands still work without `--midpoint`.

---

## Extended 64-endpoint release study

This is a follow-up to the [first paired release benchmark](#paired-release-benchmark),
not a replacement for it. It compares [tagged v0.7.2](https://github.com/tosumitdhaka/trishul-snmp/commit/2402b901b3899a38f10c09fd8d7163423e63ee30)
with the [0.7.4 candidate](https://github.com/tosumitdhaka/trishul-snmp/commit/e3fb464e60ee6ee08f3a2bee28eb8942e2d952cb).

**Result:** On this shared VM, the candidate's median paired reused-pool
batch latency was higher at every fan-out. At 64 endpoints it was **1.63×** the
v0.7.2 median (pair ratios **0.68–2.17×**), compared with **1.34×** worst
same-build drift. That warrants checking on a quieter host, but is not
a stable pool-only regression: the direction reversed in two pairs, and
the matching set of standalone managers also had higher median ratios at
16 and 64 endpoints (**2.30× and 2.21×**). At 16 endpoints even the
same-build pool controls diverged by up to **2.90×**. All 20 workers
completed **68,480 timed operations** without a timed exception or timeout.
The experiment also does not reproduce the earlier capped-builder speedup
consistently; its median ratio **1.08×** is within the **1.37×** same-build
drift. These are shared-host observations, not release-wide estimates.

**Independent repeat:** A separate invocation used CPU 7 for the client
and CPU 1 for the same fixture code and repeated one A/A control, then BA
and AB. The candidate's reused-pool B/A was **1.52× / 1.62×** at 16
endpoints and **1.70× / 2.84×** at 64 endpoints; corresponding same-build
Y/X ratios were **1.14×** and **1.09×**. At one endpoint, B/A was **0.95× /
0.90×**. That repeats the high-fan-out concern, not a regression at every
load. The client VM CPU reported **26.5–48.3%** steal during those workers,
so the size of the latency difference is still not established on a quiet
host.

### Controls and timing

- Both workers use CPython 3.12.16 and the same dependency-free source
  import procedure from clean pinned Git trees. No wheel-install timings are included.
  One fixed 0.7.4 fixture process serves 64 distinct IPv4 loopback ports.
  Each port supplies a distinct GET value so sending all requests to one
  endpoint would fail validation. Each measurement excludes fixture startup.
- Client processes use CPU 2 and the fixture CPU 5, two distinct cores in the
  topology **reported by the VM**. This does not establish placement on
  distinct physical host cores. The runner records CPU, wall, scheduling and
  available throttle counters outside timing. Cgroup quotas and throttling
  counters were unavailable; CI/cloud scheduling was not controlled.
- First, four same-build control pairs (both workers v0.7.2, labeled X/Y)
  measure drift at identical code. Then six A/B pairs across two sequential
  three-pair blocks, AB/BA/AB followed by BA/AB/BA, sharing the same host and
  fixture invocation. Workload order rotates between pairs but matches
  within each pair. There is only one timed worker; concurrent UDP requests
  inside a fan-out are the workload.
- Reused pool = one opened `SnmpClientPool` transport; reused managers =
  one open `V2cManager` per endpoint; cold pool = construct/open, one batch,
  and close, all inside the timed boundary. All do the same one-OID GET on
  each selected endpoint and await the whole batch. No retries; timeout is
  2 seconds per request. The driver checks expected OID, integer type,
  value, error fields and endpoint count around timed batches; a failed
  timed call aborts the suite instead of entering latency statistics.
- Samples per worker: 200 each for manager GET 1, GET 10, and GETBULK R25;
  72 complete 200-OID bulkwalks with R25; 128 batches at fan-outs of 1 and
  4 or 64 batches at fan-outs of 16 and 64; 800 calls per responder builder
  case. Untimed warmup: 30 per single-PDU manager case, 12 bulkwalks, 16 per
  fan-out case, and 100 builder calls. The builder validates the exact
  bytes and decoded fitting/capped replies; the unequal integer-capped
  reply is not timed or included in ratios.

The first two numeric columns use the median of the six worker medians and
the median of the six worker nearest-rank p95s, in µs per whole operation.
Ratios use matched worker medians, with B/A above 1.00 meaning the candidate
was slower. The same-build maximum is the worst larger/smaller median ratio
across four controls. It is a drift check, **not** a confidence interval.

| Workload | v0.7.2 median / p95 (µs) | 0.7.4 median / p95 (µs) | Median B/A (range) | Largest same-build drift |
|---|---:|---:|---:|---:|
| Manager GET 1 | 593.9 / 3,171.1 | 1,117.5 / 5,368.8 | 1.69× (1.01–7.76) | 1.43× |
| Manager GET 10 | 1,415.8 / 5,497.8 | 1,784.5 / 6,663.9 | 1.55× (0.23–5.99) | 1.49× |
| Manager GETBULK R25 | 1,936.9 / 6,791.7 | 2,509.0 / 11,078.2 | 1.21× (0.46–3.69) | 2.61× |
| Manager 200-OID bulkwalk | 18,703.9 / 61,374.0 | 23,299.8 / 67,602.8 | 1.23× (0.48–2.78) | 1.57× |
| Reused pool, 1 endpoint | 723.4 / 3,549.1 | 1,381.3 / 7,274.4 | 1.53× (0.94–4.38) | 4.39× |
| Cold pool, 1 endpoint | 1,769.0 / 6,672.5 | 1,644.2 / 8,008.3 | 1.09× (0.19–2.02) | 4.69× |
| Reused standalone managers, 1 endpoint | 594.7 / 4,752.6 | 1,063.8 / 4,602.9 | 1.36× (0.37–1.95) | 2.39× |
| Reused pool, 4 endpoints | 1,046.2 / 4,389.3 | 1,689.8 / 9,867.1 | 1.28× (0.38–2.08) | 2.50× |
| Cold pool, 4 endpoints | 1,437.5 / 5,300.6 | 2,098.8 / 7,351.1 | 1.86× (0.19–2.07) | 1.45× |
| Reused standalone managers, 4 endpoints | 2,213.8 / 9,750.5 | 1,280.4 / 5,194.4 | 1.09× (0.10–1.58) | 1.49× |
| Reused pool, 16 endpoints | 4,927.4 / 18,317.7 | 5,409.1 / 24,916.4 | 1.43× (0.30–3.44) | 2.90× |
| Cold pool, 16 endpoints | 4,823.9 / 13,159.8 | 4,956.0 / 12,654.0 | 1.29× (0.36–2.50) | 1.32× |
| Reused standalone managers, 16 endpoints | 2,445.6 / 6,697.9 | 5,669.2 / 20,322.3 | 2.30× (0.69–2.93) | 1.54× |
| Reused pool, 64 endpoints | 13,274.2 / 31,692.3 | 18,760.1 / 50,286.6 | 1.63× (0.68–2.17) | 1.34× |
| Cold pool, 64 endpoints | 15,733.7 / 35,897.2 | 21,948.2 / 58,725.7 | 1.57× (0.29–2.58) | 1.35× |
| Reused standalone managers, 64 endpoints | 10,078.7 / 34,701.6 | 25,746.3 / 68,909.4 | 2.21× (0.85–4.16) | 1.43× |
| Responder builder, fitting | 103.9 / 1,164.3 | 106.7 / 1,411.4 | 0.98× (0.92–1.16) | 1.14× |
| Responder builder, matched cap | 137.4 / 1,052.0 | 151.9 / 1,714.1 | 1.08× (0.82–1.79) | 1.37× |

<details>
<summary>Pool ratios by launch order and block</summary>

| Pool workload | AB | BA | Block 1 | Block 2 |
|---|---:|---:|---:|---:|
| Reused pool, 1 endpoint | 1.55× | 1.51× | 1.51× | 1.55× |
| Cold pool, 1 endpoint | 0.49× | 1.21× | 0.49× | 1.85× |
| Reused pool, 4 endpoints | 1.76× | 0.93× | 0.93× | 1.63× |
| Cold pool, 4 endpoints | 1.93× | 1.79× | 1.79× | 1.93× |
| Reused pool, 16 endpoints | 0.65× | 1.47× | 0.65× | 2.18× |
| Cold pool, 16 endpoints | 1.05× | 1.60× | 1.05× | 1.53× |
| Reused pool, 64 endpoints | 2.01× | 1.61× | 0.95× | 1.66× |
| Cold pool, 64 endpoints | 2.11× | 1.33× | 0.45× | 1.82× |

</details>

Both packages also passed the study's response proofs after clean, untimed
wheel installations built with the same CPython and Hatchling 1.33.0.
The locally built 0.7.2 wheel was byte-for-byte identical to the published
wheel (SHA-256 `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d`).
These checks verify artifact parity, not wheel latency.

### Pool attribution (separate diagnostic)

Unprofiled client process CPU time excludes descheduling, although it still
depends on CPU frequency and kernel/VM behavior. For 96 warmed batches per
worker, the 16-endpoint results were:

| Client path (µs CPU per 16-request batch) | v0.7.2 same-build X / Y | AB: v0.7.2 → 0.7.4 | BA: v0.7.2 → 0.7.4 |
|---|---:|---:|---:|
| Reused pool | 3,449.9 / 3,697.1 | 2,403.3 → 4,715.7 | 3,347.5 → 4,499.0 |
| Reused standalone managers | 4,045.7 / 3,220.8 | 1,943.3 → 4,358.3 | 2,427.7 → 4,600.7 |

This supports extra client work at that load in the measured pairs, but it
is not confined to the pool. The one-endpoint pool differences remained
within the observed same-build variation. In separate cold-pool probes at
16 endpoints (64 cycles per worker), median construction/open CPU was
slightly lower on the candidate in both pairs (169.3 → 154.9 µs and
175.6 → 168.5 µs). Closing took a little more CPU (93.5 → 113.5 µs and
101.9 → 112.1 µs); the first exchange took less in both. This does not point
to setup or teardown as an explanation for the warm-path signal.

**One confirmed source of extra work:** v0.7.2 does not normalize the peer
IP on this successful path. By [tagged v0.7.3](https://github.com/tosumitdhaka/trishul-snmp/commit/6458689a3c2ac7f6f902d695d03af66d651ec919),
the pool normalizes both outbound and inbound IP addresses to validate
the reply address as well as the port. The candidate retains that check.
In a separate profile of 48 batches × 16 GETs, both v0.7.3 and the
candidate called the normalizer and Python's IP parser **1,536 times
each** (two per exchange); v0.7.2 did not. The same earlier change also
replaced `asyncio.wait_for` with a timer and direct future wait. Profiling
establishes that additional normalization runs, not that it causes the
whole latency change. It cannot explain the standalone signal, and it
was already present in 0.7.3. Keep the peer check when investigating
optimizations.

A separate client-only codec check used byte-identical GET requests,
one-row GET replies and 25-row GETBULK replies, alternating release order
and verifying the decoded objects. It timed nine blocks of 1,000
operations for each direction. It did **not** establish a codec regression:
same-build CPU variation reached **6.40×** on one GET case, and the weaker
bulk decode differences were also inside the same-build variation. The
cause of the shared manager-and-pool CPU change remains unresolved.

### Reproduce the study

```sh
work=$(mktemp -d)
git worktree add --detach "$work/v072" v0.7.2
git worktree add --detach "$work/v074" e3fb464e60ee6ee08f3a2bee28eb8942e2d952cb
git show f57579f36c77c0d7533251a2c48c4db94707c4fc:scripts/benchmark_release_pair.py > "$work/driver.py"
python3 -B -P -S "$work/driver.py" --study \
  --baseline "$work/v072" --candidate "$work/v074" \
  --client-cpu 2 --fixture-cpu 5 --controls 4 --pairs 6 --out "$work/results"
```

Linux, CPython 3.12 and `taskset` are required. Substitute two CPU numbers
available on your machine. The output has host snapshots, preflight replies,
worker proofs and every per-operation duration, with A/A, first release
block, and second release block in separate directories.

---

## Paired release benchmark

On 2026-12-28 we compared [tagged **v0.7.2** (A)](https://github.com/tosumitdhaka/trishul-snmp/commit/2402b901b3899a38f10c09fd8d7163423e63ee30)
with the [unreleased **0.7.4 candidate** (B)](https://github.com/tosumitdhaka/trishul-snmp/commit/c78f9b400b75ac6575ad9ad80683bdd263cd3de9).
This is separate from the earlier 0.7.3 → 0.7.4 responder-only benchmark and
the historical PySNMP and Net-SNMP comparisons below.

**Result:** The candidate built the byte-identical capped reply faster in
all six pairs on this host (132.0 → 121.0 µs in the table; 39 more peak
traced bytes). Fitting reply latency was mixed. The loopback results did
not show an across-the-board gain: the candidate's GET 1 and GET 10 medians
were higher in five of six pairs, and its fleet batch median was higher in
four. GETBULK was sensitive to launch order: the candidate was slower in
all three pairs where it ran second and faster in all three where it ran
first. The loopback timings varied substantially across pairs, so these
are local observations, not general regression or speedup estimates.

| Matched workload | A median / p95 (µs) | B median / p95 (µs) | A → B peak traced heap (bytes) |
|---|---:|---:|---:|
| Loopback GET, 1 OID | 451.9 / 1,794.7 | 783.1 / 3,672.0 | Not measured |
| Loopback GET, 10 OIDs | 1,026.9 / 3,925.0 | 1,168.6 / 4,881.8 | Not measured |
| Loopback GETBULK, 25 rows | 1,370.3 / 6,010.3 | 1,470.0 / 7,496.9 | Not measured |
| Loopback fleet, 16 GETs per batch | 4,170.3 / 20,954.5 | 6,222.8 / 17,662.8 | Not measured |
| Responder builder, fitting GETBULK | 99.8 / 952.5 | 103.0 / 792.6 | 3,332 → 3,309 |
| Responder builder, matched capped GETBULK | 132.0 / 1,266.8 | 121.0 / 1,066.7 | 4,682 → 4,721 |

**Independent repeat (not included in the table):** Two more pairs, BA then
AB, used the same fixture and preflight. Matched capped builder medians again
fell (146.5 → 114.4 µs and 135.8 → 122.5 µs), with the same traced heaps.
GET 1 instead favored the candidate in both repeat pairs (840.6 → 712.4 µs and
602.2 → 495.8 µs), unlike five of the six primary pairs. The candidate's
fleet batch median was higher in both repeat pairs (3,784 → 4,872 µs and
3,187 → 5,459 µs).

### What was held constant

- **Execution:** Six sequential process pairs, AB/BA/AB/BA/AB/BA. One version
  process ran at any time, with fresh imports, event loop and clients for
  each launch. Both loaded directly from clean, pinned package source trees
  (no installs, no third-party dependencies or site packages, hash seed 0).
  The driver verified version, module paths and client CPU affinity.
- **Host:** CPython 3.12.16, Linux 6.18.64 x86_64, AMD EPYC 7763 VM (nine
  visible logical CPUs). Client or in-process builder on logical CPU 0,
  loopback fixture on CPU 1. CPU frequency and shared-host scheduling noise
  were not controlled.
- **Public API over UDP:** One unchanged 0.7.4 fixture process served the
  same 1,500 integer OIDs over 16 distinct IPv4 loopback ports throughout.
  Both clients reused one open manager (GET 1, GET 10 and one GETBULK with
  25 repetitions) and one open, one-socket pool (GET 1 on all 16 ports).
  Fleet requests run concurrently *within one measured batch*. No two
  release workers or workload timings ran in parallel. Median and p95 for
  fleet are for a 16-request batch, **not** an individual request. Bulkwalk
  was not timed: one-request GETBULK makes the same request and reply the
  unit of comparison, without walk termination or request-count effects.
- **Responder only:** In-process calls to the live `_build_response_bytes`
  entry point, with the same predecoded request and limit for each release.
  The fitting reply contains 25 integer varbinds (507 bytes, limit 4,096).
  The matched capped reply uses fixed 20-byte OCTET STRING values: both
  produce exactly the first 12 varbinds (476 bytes, limit 484), and 13 would
  take 513 bytes. No request parsing, encoding of the output a second time,
  or socket I/O is timed for these two rows.
- **Equivalence and samples:** Before the first timed pair the driver
  checked ordered OIDs, types, values and error status on the API, and
  decoded content plus exact cross-version wire bytes for both matched
  builder replies. It repeated the fixture checks in each worker outside
  timing. Each worker measured 300 calls per single-request case, 120 fleet
  batches, and 800 calls per builder case (six worker launches per version).
  Before each case: 30 network or 100 builder warmups. Each worker records
  a median and nearest-rank p95 of individual call or batch durations; the
  table shows medians across the six worker summaries, not pooled p95s.
  Builder heap peaks are from one additional untimed `tracemalloc` call per
  worker, outside fixture setup and timing, not process RSS. All six peaks
  agreed in each builder cell. No API heap measurement was taken.

### Different result at the same integer cap (not timed)

At a 484-byte limit, the same 25-row integer request produces **12 rows /
257 bytes** on 0.7.2 and **23 rows / 469 bytes** on 0.7.4. In the old reply,
another row would still fit (278 bytes); in the candidate, a 24th row would
need 488 bytes. Both preserve the correct ordered prefix. This demonstrates
response packing, not a latency comparison, because the replies differ.

<details>
<summary>Raw per-pair latency summaries</summary>

Each cell is **A median / p95 → B median / p95** in µs. Each pair runs one
worker at a time, in the launch order shown. No outliers were removed.

| Pair (launch order) | GET 1 | GET 10 | GETBULK | Fleet batch |
|---|---:|---:|---:|---:|
| 1 (AB) | 299.7 / 504.9 → 819.7 / 3,693.7 | 830.2 / 3,267.8 → 1,062.1 / 3,977.1 | 1,200.0 / 4,541.7 → 1,602.1 / 6,715.5 | 3,152.5 / 13,091.1 → 5,742.4 / 15,240.2 |
| 2 (BA) | 449.9 / 4,496.4 → 517.2 / 3,650.2 | 2,391.5 / 7,932.4 → 747.1 / 3,355.3 | 2,537.3 / 7,478.9 → 1,311.5 / 5,086.6 | 7,414.5 / 22,282.1 → 6,703.2 / 26,261.4 |
| 3 (AB) | 407.7 / 1,836.6 → 1,151.6 / 5,865.9 | 747.8 / 3,210.9 → 1,428.7 / 4,535.0 | 835.1 / 3,559.5 → 1,917.3 / 8,278.4 | 7,810.7 / 31,429.6 → 9,700.8 / 20,085.3 |
| 4 (BA) | 453.9 / 1,257.9 → 533.8 / 2,418.8 | 1,136.9 / 4,311.4 → 1,380.2 / 6,765.2 | 1,808.0 / 15,330.4 → 1,511.9 / 19,957.8 | 4,154.2 / 19,626.9 → 3,995.5 / 9,653.1 |
| 5 (AB) | 493.5 / 1,752.8 → 1,072.0 / 4,595.3 | 1,091.5 / 3,801.3 → 1,151.5 / 5,974.0 | 1,087.2 / 3,523.5 → 1,428.1 / 9,623.9 | 3,048.9 / 18,483.5 → 5,468.8 / 11,810.8 |
| 6 (BA) | 1,120.3 / 4,729.4 → 746.6 / 3,416.2 | 962.3 / 4,048.6 → 1,185.8 / 5,228.5 | 1,540.6 / 7,602.0 → 1,152.0 / 6,031.0 | 4,186.5 / 29,335.0 → 7,963.7 / 36,303.8 |

| Pair (launch order) | Builder fits | Builder capped |
|---|---:|---:|
| 1 (AB) | 100.8 / 629.7 → 107.4 / 1,604.6 | 132.2 / 754.4 → 120.9 / 1,073.5 |
| 2 (BA) | 100.5 / 1,363.8 → 106.3 / 991.8 | 131.7 / 2,042.8 → 128.6 / 1,447.9 |
| 3 (AB) | 96.4 / 831.1 → 95.3 / 593.3 | 128.4 / 1,210.0 → 121.1 / 1,144.5 |
| 4 (BA) | 125.5 / 1,073.9 → 95.9 / 298.8 | 154.5 / 819.4 → 120.7 / 769.1 |
| 5 (AB) | 99.1 / 1,222.5 → 107.2 / 548.5 | 129.0 / 1,323.6 → 128.0 / 814.8 |
| 6 (BA) | 96.9 / 408.0 → 99.8 / 1,709.7 | 137.2 / 1,877.3 → 119.6 / 1,059.9 |

</details>

### Reproduce the paired release run

On Linux with Python 3.12 and `taskset`, from a checkout containing this
benchmark driver, the release tag and the candidate commit:

```sh
work=$(mktemp -d)
git worktree add --detach "$work/v072" v0.7.2
git worktree add --detach "$work/v074" c78f9b400b75ac6575ad9ad80683bdd263cd3de9
git show e3fb464e60ee6ee08f3a2bee28eb8942e2d952cb:scripts/benchmark_release_pair.py > "$work/driver.py"
python3 -B -P -S "$work/driver.py" \
  --baseline "$work/v072" --candidate "$work/v074" --pairs 6 \
  --client-cpu 0 --fixture-cpu 1 --out "$work/results"
```

Use two distinct CPU numbers available to your process. The results directory
contains the exact Git revisions, verified response proofs, each timed
operation's duration (ns), and per-worker summaries. No external device is used.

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
