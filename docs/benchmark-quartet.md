# Benchmark one 0.7.4 child change

For the corrected aggregate audit comparison (A/B/initial candidate/corrected candidate), see [the corrected installed-wheel rerun](benchmarks-0.7.4-corrected.md). The earlier [#114 candidate report](benchmarks-0.7.4-final.md) remains historical. The child-focused interpretation below still applies to isolated changes.

Use this companion to the [historical three-release study](benchmarks.md) on a quiet
Linux host. It measures an **installed-wheel operation**, not end-to-end fleet
throughput. A/B are the exact published 0.7.2 and 0.7.3 wheels; X/Y are clean
offline builds of an exact 0.7.4 child base/head. X must be an ancestor of Y.
Both report 0.7.4; cite their full commits, wheel hashes **and** probe hash.

## Run and replay

Prerequisites: Git, Python >=3.10, pip and the project's hatchling backend already
installed in that interpreter, the two release wheels, a **local** Git repository
holding all four commits, and read access to Linux CPU affinity, `/proc/stat` and
`/proc/self/schedstat`. No package fetch, checkout modification, device access
or privileged operation is needed. Each build and install uses a fresh temporary
directory. The named raw output must not already exist.

For an entry-point smoke test, the example below uses two distinct historical
0.7.4 commits with identical package payloads. This demonstration is **not**
evidence of a performance improvement. Replace X/Y and the probe for a real child.

```sh
# In this checkout; A_WHEEL and B_WHEEL are paths to the actual release wheels.
X=da9eae3799483b5daef5fbe44d8ee269b9ed72d2
Y=6f0e59bdebe35f13de05bd8677ca0b6484ffb721
PROBE=scripts/quartet_example_probe.py
python scripts/benchmark_quartet.py run --repo . \
  --a-wheel "$A_WHEEL" --b-wheel "$B_WHEEL" --x "$X" --y "$Y" \
  --probe "$PROBE" --samples 9 --out quartet.raw.json > quartet.summary.json
python scripts/benchmark_quartet.py replay quartet.raw.json --probe "$PROBE" > replay.json
cmp quartet.summary.json replay.json
```

Save the raw JSON, probe, driver/helper revisions and command. Replay does not run
the probe, build packages or remeasure time. It checks the local driver/helper
bytes and, with `--probe`, the probe too. The archive is not a signed attestation;
keep an independently recorded digest of the raw file. Elapsed intervals and CPU
samples use nanoseconds. Worker IDs are build labels, not private filesystem paths.

## Probe contract

Supply **one trusted local file**, using stdlib plus the tested wheel only. It is
Python code, not a sandboxed data format. Use synthetic in-process operations or
localhost only. Do not put real endpoints, device data, credentials or machine-
specific paths in a probe. Do not print. Set up temporary resources in
`prepare()`; use local closures and register cleanup with `atexit` if needed.

* `prepare()` returns the **same nonempty case-name set** for all builds. Case
  and fixture IDs start with a lowercase ASCII letter; use up to 64 lowercase
  letters, digits, underscores or hyphens.
* Each value is `(fixture_id, action, verify)` or the literal `"unsupported"`.
  Use the latter when an arm cannot perform the case; do **not** simulate it
  with a different implementation. `action()` runs precisely one operation
  or predeclared fixed batch and returns its observable result. Keep setup,
  resets and expected-value construction outside the timed path where possible;
  if resets must be timed, declare them and apply them identically.
* `verify(result)` independently checks the fixture oracle and returns nonempty
  canonical **bytes** representing all compared outputs (including ordering,
  cardinality, errors, counters, or wire bytes where relevant). Do not return
  a constant token without verifying the operation. When X/Y intentionally
  change semantics, give the distinct semantics different fixture IDs and
  verify *both* expected outcomes. Different fixtures or unsupported arms yield
  **incomparable**, not a speed ratio. Different proofs for the **same** fixture
  abort. A synchronous closure can drive an async operation on a loop created
  once for that worker.
* Each fresh process has a scrubbed environment, fixed hash seed 0, no site
  packages and one explicitly installed wheel. The driver verifies tracked wheel
  and installed package payloads against the checked-out sources, distribution
  and module versions/origins, per-launch package digest, affinities, schedule
  and sampled proofs. A/B wheel hashes are independently pinned. If an operation
  needs an optional dependency, do not silently use a developer installation.

## Schedule and interpretation

The driver first checks semantic proofs in four untimed launch processes.
Controls and test blocks then run **sequentially**, one process per letter:

```text
AA XX XX AA | ABXY YXBA BXYA AYXB XYAB BAYX YABX XBAY | XX AA AA XX
```

Every arm occupies each quartet slot twice. Each of A and X gets four independent
same-build control pairs. Use `--cpu N` to select a permitted logical CPU;
otherwise the first permitted CPU is pinned. Each measured launch runs an
untimed verified call, one verified warmup and N verified samples per supported
case. The wall and process CPU clocks cover the action, not its oracle. N defaults
to 50; choose and document a count/batch size before measuring. Very short calls
are dominated by clock overhead. The example deliberately illustrates this.

For every case the summary reports the median of the eight within-launch
quantiles (median and nearest-rank p95; wall and process CPU), eight paired
ratios for each comparable contrast, and the larger/smaller ratio for each of
the four supported A/A and X/X controls. Below 1 means a lower numerator cost.
**Use Y/X for attributing the child's effect**. B/A and the comparisons against
the historical wheels are context, not causal isolation. Inspect *both* controls,
all eight ratios, per-worker CPU tick deltas (user, nice, system, idle, iowait,
irq, softirq, steal) and task scheduler deltas (running ns, runnable-wait ns,
timeslices). Small or reversing signals, tiny samples, clock overhead, unrelated
load and differing fixture semantics do not establish a speedup.
