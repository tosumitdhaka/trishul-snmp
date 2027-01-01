# Responder byte-path study for 0.7.3 and the 0.7.4 candidate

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
