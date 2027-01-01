# Reproduce and replay a three-wheel comparison

For the separate post-merge test of just one reused pool polling 64 endpoints, see the [January 1 method, checked counts and paired results](benchmarks-pool64-merged.md). Do not replay that study as a full-matrix run or combine its samples with the run below.

For the current corrected 0.7.4 audit results see [the corrected installed-wheel rerun](benchmarks-0.7.4-corrected.md). The [prior #114 candidate report](benchmarks-0.7.4-final.md) remains historical and unchanged. This guide preserves the earlier measured identity and original collection/replay entrypoints.

The [December 29 study](benchmarks-0.7.4.md) used candidate `71f7db3`. Its numbers and runner hash remain historical. For a new study, pin the new candidate, record its actual wheel hash, and keep the raw JSON. A matching version string alone does not identify a candidate wheel.

## Historical installed-wheel result: candidate da9eae3

One complete Linux x86-64 run (AMD EPYC 7763 VM, CPython 3.12.16), with the client pinned to CPU 4 and the responder to CPU 6. A/B matched the published wheel digests; C at `da9eae3799483b5daef5fbe44d8ee269b9ed72d2` produced wheel SHA-256 `c0e71d2cfdc8c1a5f41145ed20918bb63ad01f5da3b47f70523dc20e1f0315f0`. The measured driver SHA-256 was `01fb726ff0e4ce290a10b55bfbbee1fcbdeeae0e6e09b271c52780bce5b58d58`. All 102,024 timed results completed and passed the per-sample checks. No second full CPU-swapped trial is included in this result.

**Capped GETBULK:** For the exact same 12 rows / 476 bytes, the candidate used 0.428× the wall time and 0.428× the builder CPU time of 0.7.3 (six of six paired medians lower). Peak traced bytes were 4,682 / 6,342 / 4,721 (A/B/C). A separate builder-only corroboration (28,800 additional checked outputs, not part of the 102,024) found C/B 0.426× wall and 0.427× CPU for the capped case. Already-fitting replies had no consistent directional change: 0.993× wall in the full study, 0.999× in the builder-only corroboration. The capped integer packing difference (A: 12 rows, B/C: 23) is not included in the latency comparison.

**MIB:** A filtered hit read 10 / 10 / 1 files and the stale-manifest imported-enum case read 10 / 10 / 6. The correct cold-qualified negative cost more: 0 / 0 / 10 reads. Scalar-instance lookup took 1 / 1 / 10; filtered misses took 10 for every release. Warm repeat probes added zero reads. This is a fresh bundle with warm OS file caches, not cold storage.

**Loopback:** For warm pools the 16-endpoint median C/B ratio was 0.957×; at 64 endpoints it was 1.004×. Both directional magnitudes were smaller than observed same-wheel variation. Unlike the earlier CPU-swapped runs, the 64-endpoint C/B p95 was lower; none of these are a portable fleet claim. The host reported 3.7–9.9% steal during release workers; topology and cgroup quota counters were unavailable.

Each A/B/C column is the median of six worker wall p50s in µs per operation (per whole batch for fan-out). Ratios and faster counts are paired within a launch block. The p95 and CPU ratios are also computed within block; A/A max uses wall p50. See replay output for all per-release quantiles and six individual contrasts per metric.

| Case | A µs | B µs | C µs | C/A p50 | C/B p50 | C faster vs B | C/B p95 | C/B CPU p50 | A/A max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Capped string builder | 128.0 | 266.2 | 112.3 | 0.889 | 0.428 | 6/6 | 0.414 | 0.428 | 1.03 |
| Fitting integer builder | 96.3 | 96.9 | 95.9 | 1.003 | 0.993 | 3/6 | 1.069 | 0.993 | 1.04 |
| Filtered MIB hit | 825.1 | 762.1 | 538.8 | 0.623 | 0.658 | 6/6 | 0.720 | 0.659 | 1.21 |
| MIB hit + imported enum | 822.2 | 774.8 | 655.1 | 0.805 | 0.825 | 6/6 | 0.611 | 0.825 | 1.18 |
| Filtered MIB miss | 811.8 | 747.3 | 795.4 | 0.975 | 1.017 | 2/6 | 1.061 | 1.017 | 1.15 |
| Qualified MIB miss | 482.4 | 429.6 | 800.5 | 1.690 | 1.740 | 0/6 | 2.164 | 1.739 | 1.23 |
| Scalar instance .0 | 547.2 | 525.0 | 822.4 | 1.517 | 1.519 | 0/6 | 1.515 | 1.518 | 1.11 |
| GET 1 | 261.8 | 260.9 | 264.8 | 1.031 | 1.014 | 2/6 | 0.989 | 1.012 | 1.45 |
| GET 10 | 488.1 | 473.1 | 480.8 | 1.001 | 0.977 | 4/6 | 1.061 | 0.962 | 1.28 |
| GETBULK 25 | 561.0 | 583.4 | 551.2 | 0.979 | 0.947 | 6/6 | 0.949 | 0.910 | 1.19 |
| BULKWALK 200 | 5,078.1 | 5,082.7 | 5,006.5 | 0.997 | 0.990 | 3/6 | 1.096 | 0.960 | 1.07 |
| Reused pool, 1 | 312.0 | 356.8 | 349.0 | 1.026 | 0.983 | 3/6 | 0.945 | 0.964 | 1.25 |
| Reused pool, 4 | 686.4 | 719.8 | 735.2 | 1.035 | 0.987 | 4/6 | 0.955 | 0.959 | 1.03 |
| Reused pool, 16 | 1,979.9 | 2,275.9 | 2,217.3 | 1.071 | 0.957 | 5/6 | 0.958 | 0.942 | 1.36 |
| Reused pool, 64 | 6,524.8 | 7,885.6 | 7,241.3 | 1.167 | 1.004 | 3/6 | 0.881 | 1.005 | 1.34 |
| New pool, 1 | 466.3 | 494.4 | 499.9 | 1.082 | 1.011 | 2/6 | 1.025 | 1.019 | 1.08 |
| New pool, 4 | 747.4 | 884.5 | 868.7 | 1.158 | 0.947 | 5/6 | 1.095 | 0.922 | 1.08 |
| New pool, 16 | 2,138.8 | 2,364.2 | 2,133.4 | 1.086 | 0.880 | 4/6 | 1.004 | 0.858 | 1.47 |
| New pool, 64 | 6,617.2 | 8,450.0 | 8,301.1 | 1.137 | 0.984 | 3/6 | 0.996 | 0.973 | 1.48 |
| Reused managers, 1 | 303.7 | 306.6 | 308.4 | 1.029 | 0.996 | 4/6 | 1.021 | 0.986 | 1.12 |
| Reused managers, 4 | 673.3 | 703.5 | 711.4 | 1.064 | 1.021 | 2/6 | 0.994 | 1.005 | 1.11 |
| Reused managers, 16 | 1,539.1 | 2,048.3 | 2,003.0 | 1.163 | 0.995 | 4/6 | 1.007 | 0.976 | 1.15 |
| Reused managers, 64 | 5,875.7 | 6,851.7 | 6,650.6 | 1.040 | 1.000 | 3/6 | 0.972 | 1.065 | 1.37 |

## Collect

Collection requires Linux with `taskset`, two allowed logical CPUs, Git, Python 3.11+ (for the driver's `-P`), pip and IPv4 loopback. The separate responder binds only to `127.0.0.1`. Do not run other tests or benchmarks concurrently. Choose two CPUs on separate physical cores if the host exposes the topology. The measured package and the benchmark tools came from **different revisions**.
To reproduce this historical run, use checkout
`6f0e59bdebe35f13de05bd8677ca0b6484ffb721` for the two scripts below
(replay SHA-256 `56a9b2d2789758ab8a920ac099aa6f9c6db26c57c5900dcb8d29c921297c05b4`),
and the separately pinned A/B/C checkouts for the wheels. The older candidate
checkout at `da9eae3` does not contain this replay script. A new candidate's
measurements belong in a separate report; do not replace C in this historical
result.

```sh
set -eu
work=$(mktemp -d)
git worktree add --detach "$work/A" 2402b901b3899a38f10c09fd8d7163423e63ee30
git worktree add --detach "$work/B" 6458689a3c2ac7f6f902d695d03af66d651ec919
git worktree add --detach "$work/C" da9eae3799483b5daef5fbe44d8ee269b9ed72d2
python3.12 -m venv "$work/tools"
py="$work/tools/bin/python"
"$py" -I -m pip install pip==26.3.1 hatchling==1.33.0
for side in A B C; do
  "$py" -I -m pip wheel --no-cache-dir --no-deps --no-build-isolation \
    --wheel-dir "$work/wheels" "$work/$side"
done

# Substitute two CPU numbers from this list.
"$py" -c 'import os; print(sorted(os.sched_getaffinity(0)))'
client_cpu=4
fixture_cpu=6
"$py" -B -P -S scripts/benchmark_release_pair.py \
  --study --baseline "$work/A" --midpoint "$work/B" --candidate "$work/C" \
  --wheelhouse "$work/wheels" --verify-published \
  --client-cpu "$client_cpu" --fixture-cpu "$fixture_cpu" \
  --controls 4 --pairs 6 --out "$work/run"
```

Build environments may use pre-provisioned dependencies. Wheel installation by the benchmark itself is offline. With `--verify-published`, A and B must match the two recorded published wheels byte-for-byte or the run fails. All three wheels' package file lists and bytes, including non-Python package data, must match the pinned package tree and installed payload. Distribution metadata and loaded module origins are checked by the workers. Without that optional flag the existing source and locally built wheel modes remain available.

One fresh client worker runs at a time, with four alternating A/A pairs, then `ABC, CBA, BCA, ACB, CAB, BAC`. Each build occupies each launch position twice. The same fixed responder serves all 26 workers; an action is a whole batch for fan-out, not an individual packet. The 23 timed cases produce 3,924 samples per worker (31,392 A/A and 70,632 release samples). The 24th case is a deliberately untimed packing difference. For the expected results and workload sizes see the [fixture definition](benchmarks-0.7.4.md#what-we-compared). Each timed result is checked **outside** the timing region. Incorrect results abort; failed runs are not speed measurements.

## Replay without measuring again

```sh
python3 -B scripts/replay_release_study.py "$work/run" > "$work/replayed.json"
```

Replay needs only Python 3.10+ and both scripts in the same directory; it does not need Linux, UDP, an installed SNMP package or the wheels. It requires a three-wheel run from the enhanced driver, not historical summary tables. It checks the full sample manifest, CPU/wall counts, identities recorded by each worker (both A/A labels must use release A, and all three release origins must be distinct), result proofs against preflight, MIB read counts, observed launch positions and nonoverlap, six release orders, controls, required host and per-worker observations (missing counters use explicit null fields), aggregate clocks, and agreement with the per-block summaries. It recomputes p50 and nearest-rank p95 from the raw samples. Reporting the recorded artifact digests is not a substitute for authenticating the evidence archive; verify its separately supplied hash when available.

For each case and clock, the output gives the median of each release's six worker medians (or six worker p95s). Ratios use matching workers **within a block** before taking the median. Check all six ratios and direction counts; do not divide the three displayed aggregates to recreate a paired ratio. C/B is 0.7.4/0.7.3; C/A is 0.7.4/0.7.2. Values below 1 mean the candidate took less time. The A/A maximum is descriptive, not a confidence interval, proof of equivalence, or an automatic pass/fail threshold. Client-process CPU excludes the responder and scheduler waiting. Use the reported wall tails, per-worker scheduler counters and raw arrays alongside it.

To share or archive results, retain `environment.json`, host snapshots and every JSON file in the `AA` and `ABC` directories. Do not include installed package directories or virtual environments. When sanitizing, replace absolute module paths consistently in both reports and preflights so origin checks remain meaningful. No external SNMP targets, hardware performance, production fleet throughput or release-wide speedup are measured.
