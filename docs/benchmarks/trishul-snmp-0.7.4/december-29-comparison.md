# Installed-wheel benchmarks for 0.7.4

**December 29, 2026.** We benchmarked the revised 0.7.4 candidate against both prior releases on one Linux VM. Both runs used the same three wheels. The second run swapped the client and responder CPUs.

- **Capped GETBULK** took about 58% less time to build than in 0.7.3. The candidate returned the same 476 bytes and had the lower median in all 12 matched comparisons. The median paired time ratios were 0.424 and 0.421. For a reply that already fit, the ratios were 1.03 and 0.98.
- **Filtered MIB hits** needed one file instead of ten. The candidate took 25% and 36% less time than 0.7.3 for a fresh load and first search. Explicitly verifying an unknown module or an unindexed scalar instance cost more in all 12 comparisons.
- **Loopback timing varied.** For a reused pool, the candidate took about 3% more time at 16 endpoints and 9% less at 64 in both runs. At 64 endpoints its p95 was higher in both runs. Same-build variation exceeded both median differences. These measurements cannot establish a general change in fleet performance.

## Lazy MIB lookups

Each timed sample opens a fresh lazy bundle, parses both sidecars and executes the query. The OS file cache was warm. The fixture contains nine scalar modules and one type-only module. Module 8 imports an enum from module 5, whose manifest label is stale. Every version had to return the expected symbol and, for the import case, the label `ready`.

The table counts module JSON loads in a separate untimed probe. It excludes the two sidecars. Repeating the query on the same bundle read **zero additional files** in every case.

| Query | 0.7.2 | 0.7.3 | 0.7.4 |
|---|---:|---:|---:|
| Filtered hit | 10 | 10 | 1 |
| Hit + imported enum | 10 | 10 | 6 |
| Filtered miss | 10 | 10 | 10 |
| Qualified miss | 0 | 0 | 10 |
| Scalar instance .0 | 1 | 1 | 10 |

The qualified miss took 1.75× and 1.57× the 0.7.3 time. A manifest name can be stale, so the candidate checks unread files before concluding that a module is absent. The scalar instance took 1.54× and 1.57× as long because the OID index can omit a deeper duplicate. These costs apply to an unresolved bundle. See the [bundle contract](../../bundles.md#duplicate-oids-and-lazy-lookup).

## Wall time

Each cell gives **median / p95 in microseconds** per operation or whole batch. We compute the median and nearest-rank p95 within each worker, then take the median of each statistic across six workers per version. A, B and C denote 0.7.2, 0.7.3 and 0.7.4.

**C/B** is the median of the six ratios of worker medians within the same launch block. Below 1 means the candidate took less time. **C faster** counts the blocks where C took less time than B. **A/A max** is the largest ratio of slower to faster medians across four pairs of identical 0.7.2 launches. It indicates host variation and does not give a confidence interval.

### Run 1

| Workload | 0.7.2 | 0.7.3 | 0.7.4 | C/B | C faster | A/A max |
|---|---:|---:|---:|---:|---:|---:|
| Capped GETBULK | 95.9 / 275.2 | 202.4 / 466.8 | 87.0 / 305.7 | 0.42× | 6/6 | 1.04× |
| Fitting GETBULK | 73.2 / 220.5 | 73.4 / 162.0 | 74.7 / 262.7 | 1.03× | 1/6 | 1.05× |
| Filtered hit | 673.8 / 1,355.9 | 702.0 / 1,403.7 | 490.1 / 896.4 | 0.75× | 6/6 | 1.31× |
| Hit + imported enum | 613.3 / 1,069.4 | 696.7 / 1,473.3 | 602.8 / 1,263.0 | 0.92× | 4/6 | 1.14× |
| Filtered miss | 674.1 / 1,387.2 | 646.2 / 1,203.3 | 750.2 / 1,687.1 | 1.13× | 2/6 | 1.18× |
| Qualified miss | 386.5 / 810.7 | 380.9 / 955.8 | 692.0 / 1,395.3 | 1.75× | 0/6 | 1.26× |
| Scalar instance .0 | 416.3 / 928.7 | 458.6 / 1,046.6 | 737.0 / 1,563.1 | 1.54× | 0/6 | 1.24× |
| GET 1 | 152.4 / 210.6 | 143.8 / 315.3 | 130.1 / 467.3 | 0.84× | 5/6 | 1.69× |
| GET 10 | 342.9 / 600.2 | 339.3 / 612.3 | 307.5 / 481.9 | 0.92× | 4/6 | 1.25× |
| GETBULK 25 | 421.7 / 819.4 | 482.0 / 1,009.6 | 405.3 / 763.2 | 0.88× | 5/6 | 1.53× |
| Walk 200 | 4,489.5 / 7,592.5 | 4,881.4 / 10,519.3 | 4,069.4 / 6,678.5 | 0.88× | 6/6 | 1.58× |
| Reused pool, 1 | 190.8 / 409.1 | 203.3 / 354.5 | 213.3 / 492.5 | 0.99× | 3/6 | 2.13× |
| Reused pool, 4 | 364.1 / 558.9 | 370.9 / 561.7 | 328.5 / 521.2 | 0.88× | 5/6 | 1.23× |
| Reused pool, 16 | 1,131.6 / 2,023.0 | 1,190.3 / 2,505.8 | 1,232.1 / 2,194.0 | 1.03× | 2/6 | 1.26× |
| Reused pool, 64 | 4,572.9 / 7,587.8 | 5,246.5 / 8,673.8 | 4,676.0 / 11,898.9 | 0.91× | 5/6 | 1.65× |
| New pool, 1 | 378.0 / 1,181.3 | 338.2 / 711.3 | 348.7 / 677.1 | 1.00× | 3/6 | 2.17× |
| New pool, 4 | 484.5 / 1,165.1 | 516.2 / 821.6 | 526.6 / 1,546.0 | 1.04× | 1/6 | 1.29× |
| New pool, 16 | 1,377.8 / 2,372.2 | 1,322.7 / 1,692.9 | 1,683.2 / 3,458.9 | 1.17× | 1/6 | 1.75× |
| New pool, 64 | 5,179.1 / 8,457.1 | 5,705.0 / 8,307.2 | 5,284.0 / 7,900.4 | 0.93× | 4/6 | 1.21× |
| Reused managers, 1 | 182.5 / 278.1 | 169.0 / 339.5 | 148.8 / 246.7 | 0.90× | 4/6 | 1.24× |
| Reused managers, 4 | 333.7 / 533.4 | 316.3 / 558.7 | 335.8 / 793.1 | 1.00× | 3/6 | 1.17× |
| Reused managers, 16 | 1,153.4 / 2,095.8 | 1,018.7 / 1,535.6 | 1,054.7 / 1,940.8 | 1.03× | 2/6 | 1.24× |
| Reused managers, 64 | 4,532.3 / 6,668.6 | 4,061.5 / 7,207.2 | 4,259.2 / 7,192.5 | 0.91× | 3/6 | 1.74× |

### Run 2

| Workload | 0.7.2 | 0.7.3 | 0.7.4 | C/B | C faster | A/A max |
|---|---:|---:|---:|---:|---:|---:|
| Capped GETBULK | 95.8 / 314.4 | 200.2 / 519.0 | 84.2 / 279.5 | 0.42× | 6/6 | 1.06× |
| Fitting GETBULK | 73.5 / 215.4 | 74.3 / 246.4 | 72.1 / 161.7 | 0.98× | 5/6 | 1.08× |
| Filtered hit | 707.3 / 1,928.7 | 689.7 / 1,926.0 | 406.0 / 1,086.1 | 0.64× | 6/6 | 1.62× |
| Hit + imported enum | 682.1 / 1,555.3 | 687.9 / 1,251.4 | 581.6 / 1,340.9 | 0.86× | 5/6 | 1.16× |
| Filtered miss | 736.8 / 1,651.2 | 698.9 / 1,242.2 | 700.3 / 1,669.4 | 0.98× | 3/6 | 1.19× |
| Qualified miss | 368.1 / 903.7 | 413.5 / 699.1 | 624.0 / 1,487.7 | 1.57× | 0/6 | 1.21× |
| Scalar instance .0 | 446.1 / 1,562.5 | 405.9 / 903.8 | 624.9 / 1,305.6 | 1.57× | 0/6 | 1.27× |
| GET 1 | 130.1 / 175.3 | 125.9 / 243.1 | 125.6 / 264.8 | 0.98× | 3/6 | 1.07× |
| GET 10 | 307.6 / 461.2 | 305.9 / 630.9 | 311.9 / 460.7 | 1.02× | 2/6 | 1.39× |
| GETBULK 25 | 453.8 / 1,070.3 | 461.2 / 1,268.8 | 404.3 / 602.1 | 0.88× | 6/6 | 1.08× |
| Walk 200 | 4,229.4 / 10,022.9 | 3,977.6 / 7,149.7 | 4,075.3 / 7,393.8 | 0.99× | 3/6 | 1.33× |
| Reused pool, 1 | 162.4 / 272.6 | 174.3 / 323.3 | 177.4 / 312.9 | 1.02× | 3/6 | 2.06× |
| Reused pool, 4 | 315.4 / 590.2 | 322.0 / 472.1 | 360.3 / 709.1 | 1.07× | 0/6 | 1.17× |
| Reused pool, 16 | 1,041.3 / 2,368.4 | 1,140.7 / 2,239.3 | 1,176.4 / 2,100.7 | 1.03× | 3/6 | 1.58× |
| Reused pool, 64 | 4,241.1 / 5,868.1 | 5,218.5 / 8,819.0 | 4,875.4 / 9,957.5 | 0.91× | 4/6 | 1.27× |
| New pool, 1 | 309.1 / 922.9 | 335.9 / 913.7 | 332.3 / 814.8 | 0.97× | 4/6 | 2.89× |
| New pool, 4 | 530.4 / 1,159.6 | 515.2 / 889.6 | 559.1 / 1,086.5 | 1.00× | 3/6 | 1.38× |
| New pool, 16 | 1,278.0 / 2,817.7 | 1,475.5 / 2,325.9 | 1,384.0 / 3,315.9 | 1.03× | 3/6 | 2.57× |
| New pool, 64 | 4,403.4 / 6,759.2 | 5,519.4 / 10,129.5 | 4,910.5 / 8,074.4 | 0.89× | 4/6 | 1.89× |
| Reused managers, 1 | 163.9 / 396.3 | 154.2 / 341.2 | 155.8 / 271.2 | 0.99× | 4/6 | 2.79× |
| Reused managers, 4 | 320.6 / 720.6 | 315.5 / 433.9 | 333.1 / 899.8 | 1.05× | 2/6 | 2.17× |
| Reused managers, 16 | 1,013.7 / 2,977.5 | 948.3 / 1,441.0 | 1,021.4 / 1,753.8 | 1.05× | 1/6 | 2.52× |
| Reused managers, 64 | 3,952.7 / 8,431.0 | 4,229.9 / 8,028.1 | 3,800.0 / 5,374.9 | 0.95× | 4/6 | 1.21× |

## CPU time and memory

The process CPU clock covered the client or the in-process builder, excluding the separate responder process. The capped reply used about 42% of the 0.7.3 builder CPU time in each run. One separate warmed call per worker measured peak Python allocations with `tracemalloc`. These values exclude setup and timing samples.

| Workload | Run | 0.7.2 CPU µs | 0.7.3 CPU µs | 0.7.4 CPU µs | Peak bytes A / B / C |
|---|---:|---:|---:|---:|---:|
| Capped GETBULK | 1 | 96.3 | 203.0 | 87.4 | 4,682 / 6,342 / 4,721 |
| Capped GETBULK | 2 | 96.2 | 200.8 | 84.6 | 4,682 / 6,342 / 4,721 |
| Fitting GETBULK | 1 | 73.7 | 73.8 | 75.2 | 3,332 / 3,309 / 3,309 |
| Fitting GETBULK | 2 | 74.0 | 74.8 | 72.6 | 3,332 / 3,309 / 3,309 |
| Filtered hit | 1 | 674.9 | 704.6 | 491.3 | 20,312 / 20,310 / 14,915 |
| Filtered hit | 2 | 708.7 | 691.0 | 407.1 | 20,312 / 20,312 / 14,913 |
| Hit + imported enum | 1 | 615.7 | 698.0 | 604.4 | 20,312 / 20,310 / 18,125 |
| Hit + imported enum | 2 | 683.6 | 689.3 | 583.3 | 20,312 / 20,312 / 18,123 |
| Filtered miss | 1 | 675.7 | 649.7 | 751.7 | 20,267 / 20,265 / 21,347 |
| Filtered miss | 2 | 738.8 | 700.4 | 701.9 | 20,267 / 20,267 / 21,345 |
| Qualified miss | 1 | 387.7 | 382.6 | 693.8 | 10,289 / 10,287 / 20,851 |
| Qualified miss | 2 | 369.5 | 414.7 | 625.2 | 10,289 / 10,289 / 20,849 |
| Scalar instance .0 | 1 | 417.6 | 459.9 | 739.5 | 14,352 / 14,350 / 20,912 |
| Scalar instance .0 | 2 | 447.7 | 407.3 | 626.4 | 14,352 / 14,352 / 20,910 |

## What we compared

We built one wheel per clean revision with the same interpreter, pip and Hatchling. The driver checked every packaged Python file against its checkout and installed each wheel offline in its own directory. It verified the imported paths, package versions and metadata. The [PR base](https://github.com/tosumitdhaka/trishul-snmp/commit/c0ad9a1719ce7ebbb4dd158fab5adfe278153e49) differed from v0.7.3 only in the README.

| Build | Revision | Wheel SHA-256 |
|---|---|---|
| A · v0.7.2 | [2402b90](https://github.com/tosumitdhaka/trishul-snmp/commit/2402b901b3899a38f10c09fd8d7163423e63ee30) | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` |
| B · v0.7.3 | [6458689](https://github.com/tosumitdhaka/trishul-snmp/commit/6458689a3c2ac7f6f902d695d03af66d651ec919) | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` |
| C · 0.7.4 candidate | [71f7db3](https://github.com/tosumitdhaka/trishul-snmp/commit/71f7db398f4be702f490a862e9f328385d599e24) | `0697c4481ba0958989fcabad6ab029a179518d844d3ad589e95309a1dcd67e68` |

Each run began with four control pairs using the A wheel in alternating order. Then we ran six blocks in the orders `ABC`, `CBA`, `BCA`, `ACB`, `CAB`, `BAC`. Each build ran twice in each position. Workers ran one at a time in fresh processes with a fixed Python hash seed. The starting network workload rotated by block and stayed the same for all builds in the block.

A single separate 0.7.4 responder process served all clients on 64 distinct IPv4 loopback ports. Each fan-out batch sent one GET per endpoint, with a different expected value for each port. A new pool includes setup and close in each sample. Reused pools shared one socket. Reused managers had one socket per endpoint. Clients had a two-second timeout and zero retries.

| Workload per worker | Warm-ups per case | Timed samples per case |
|---|---:|---:|
| GET 1, GET 10, GETBULK with 25 repetitions | 30 | 200 |
| BULKWALK over 200 OIDs | 12 | 72 |
| Each of three client modes at 1 and 4 endpoints | 16 | 128 |
| Each of three client modes at 16 and 64 endpoints | 16 | 64 |
| Each of two in-process reply builders | 100 | 800 |
| Each of five fresh bundle queries | 10 | 100 |

That gives 3,924 timed operations per worker across 23 cases. The two runs total **141,264 release samples and 62,784 controls**. Each timed result was checked after stopping the clocks against the preflight result, including ordered OIDs, types and values for network calls, expected MIB query results and exact wire bytes for the builders. An error, timeout or mismatch aborts the run. Both runs completed.

The builders used the same 1,500-row table and requested 25 rows starting after row 750. The fitting integer reply used 507 bytes under a 4,096-byte limit. For the 484-byte cap, fixed 20-byte strings yielded 12 rows in 476 bytes. A thirteenth row would require 513 bytes. We excluded the separate 484-byte **integer** case from timing because 0.7.2 returned 12 rows in 257 bytes while 0.7.3 and 0.7.4 returned 23 in 469 bytes.

## Reproduce

We used CPython 3.12.14 on Linux 6.18.64 x86-64, AMD EPYC 9V74, with three virtual CPUs and a two-CPU quota. Across release workers, the client CPU spent 6.1–27.1% of time waiting for the hypervisor in run 1 and 7.8–28.5% in run 2. The cgroup was throttled in 3 and 12 scheduling periods respectively. Treat the loopback results as host-specific. These runs used no physical SNMP devices or third-party clients.

From a clone containing the three commits, use Linux with `taskset`, Git, loopback UDP and two available CPU IDs. Substitute those IDs for 1 and 2 if necessary. Run the two trials sequentially.

```sh
set -e
work=$(mktemp -d)
git worktree add --detach "$work/a" 2402b901b3899a38f10c09fd8d7163423e63ee30
git worktree add --detach "$work/b" 6458689a3c2ac7f6f902d695d03af66d651ec919
git worktree add --detach "$work/revised" 71f7db398f4be702f490a862e9f328385d599e24
python3.12 -m venv "$work/build"
py="$work/build/bin/python"
"$py" -I -m pip install --upgrade pip==26.3.1
"$py" -I -m pip install hatchling==1.33.0
for side in a b revised; do
  "$py" -I -m pip wheel --no-cache-dir --quiet --no-deps --no-build-isolation \
    --wheel-dir "$work/matched" "$work/$side"
done
run_study() {
  "$py" -B -P -S "$work/revised/scripts/benchmark_release_pair.py" \
    --study --baseline "$work/a" --midpoint "$work/b" --candidate "$work/revised" \
    --wheelhouse "$work/matched" --client-cpu "$1" --fixture-cpu "$2" \
    --controls 4 --pairs 6 --out "$work/$3"
}
run_study 1 2 run1
run_study 2 1 run2
```

Each run directory contains `environment.json`, host counters, and `AA/` and `ABC/` subdirectories with preflight results, raw nanosecond samples and `summary.json`. The [driver](https://github.com/tosumitdhaka/trishul-snmp/blob/71f7db398f4be702f490a862e9f328385d599e24/scripts/benchmark_release_pair.py) SHA-256 was `d86930792c563423e5bdceba140a95659858cd729d6af48abd54a6f849439242`.
