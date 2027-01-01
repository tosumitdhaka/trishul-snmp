# Compare installed SNMP clients on the same work

Use this runner to compare versions of the same distribution, different packages, or different public APIs of one package. Participants come from a JSON config, not a fixed winner/loser pair. It uses a small independent, standard-library-only IPv4 loopback agent. It does **not** replace the [frozen full studies](../trishul-snmp-0.7.4_vs_pysnmp-7.1.38/README.md).

**Observed results:** [two real manifests, six public participant rows, exact 500 and 32×20 GET evidence](DEMO.md). All declared eligibility decisions and raw outputs are retained.

### Quick start: two released wheels

From the repository root on Linux with CPython 3.10+, `venv`, modern pip (22.3+ with `--python`), and at least three allowed logical CPUs:

```sh
h=docs/benchmarks/common-harness
work=$(mktemp -d)
mkdir "$work/wheels"
python3 "$h/run.py" "$h/pair.json" --wheelhouse "$work/wheels" --fetch --out "$work/pair.json"
python3 "$h/report.py" "$h/pair.json" "$work/pair.json"
```

This public-only example admits the PyO3 wheel on **Linux x86-64/glibc** CPython 3.10+; choose compatible wheels for your platform. Leave off `--fetch` for offline operation. To exercise the larger config, put the exact `trishul_snmp-0.7.4-py3-none-any.whl` in the wheelhouse (local source pin `fedcf83afed976cf80379afeb160986eb4b8f92f`; [existing reproducible build instructions](../trishul-snmp-0.7.4_vs_pysnmp-7.1.38/README.md)). Then:

```sh
python3 "$h/info.py" "$h/example.json"
python3 "$h/run.py" "$h/example.json" --wheelhouse "$work/wheels" --fetch --out "$work/full-demo.json"
python3 "$h/replay.py" "$h/example.json" "$work/full-demo.json"
python3 "$h/report.py" "$h/example.json" "$work/full-demo.json" --relative-to trishul-0.7.3
python3 "$h/test_harness.py"
```

`example.json` selects pure-Python Trishul 0.7.2, 0.7.3 and the measured merged-main 0.7.4 wheel; PySNMP 7.1.38's public `v1arch.asyncio` dispatcher and `v3arch.asyncio` engine (both **v2c** traffic); and the distinct [trishul-snmp-rust 0.2.4 PyO3 wheel](https://pypi.org/project/trishul-snmp-rust/0.2.4/). No native Cargo CLI is timed. The files `pair.json` and `example.json` are input manifests; neither contains a measured result.

### Change a participant, not the runner

Copy a config next to its adapter directory; change `participants`, or add a row with its own `id`, `adapter` path (relative to the config or absolute), `variant`, and `wheels`. For each wheel, pin canonical `package`, exact `version`, archive `file`, `sha256`, and `source` (`local` or `pypi`). Include every runtime dependency. Shipped manifests also pin each wheel’s optional `payload` count and digest, so offline replay binds installed bytes to an independent manifest rather than trusting a repeated value from the raw run. Optional `python` chooses the base interpreter (command name or path); optional `python_sha256` additionally requires the interpreter's executable bytes. Omitting them uses the controller's interpreter and records its actual identity. An unknown/incompatible public path is not silently replaced by another API.

Run one clean venv per participant even when names or versions coincide. Pip performs wheel-platform selection; wheel file identity and metadata are checked, and installed metadata, modules, native extensions, and data are verified against actual archive members inside that venv. Version labels alone are insufficient. The preparation step accepts trusted wheel files/configs/adapter code only: isolated imports and resource limits are not a security sandbox. Workers and the fixture use no external targets. Reference environment needs Linux affinity, `/proc`, and `RLIMIT_AS`; this is not a Windows/macOS benchmark recipe.

### FAQ: how do I add an internal wheel?

Put the wheel in the local wheelhouse, run `sha256sum path/to/package.whl`, and copy a compatible participant row. Give it a new ID, choose its public adapter/variant, and replace the wheel's filename, canonical distribution name, exact version, archive hash and `"source": "local"`. Do the same for every required dependency. If replacing a wheel, **do not copy the old optional payload pin**: omit it or regenerate it from the new archive. `install.audit_wheel(path, wheel_record)` returns the member-to-hash map; the optional pin is `[len(map), contract.digest(map)]`. Fresh runs always verify the newly installed bytes against the actual archive regardless of whether that extra offline-replay pin is supplied. Optionally set `python` and `python_sha256` for this row. If measuring a library difference, hold the interpreter constant; recording different interpreters doesn't isolate a library effect.

Use `python3 info.py your-config.json` from this directory to inspect the **case and eligibility declarations** without importing your package. Then run `python3 run.py your-config.json --wheelhouse /path/to/wheels --out /new/path/raw.json` and `python3 replay.py your-config.json /new/path/raw.json`. The public adapter contract below applies when the package is compatible; a new public API can have its own standalone adapter file, without changing the runner. The native-binding and pure-Python arms in the two observed configurations are a tested example of switching both packages and public paths.

### What must match

* Contract `neutral-loopback/1`: exact numeric documentation-enterprise OIDs, synthetic community, signed INTEGER values, output order, terminator, request PDU type, NULL request bindings, non-repeaters 0, max-repetitions 8, timeout 2 s, retries 0, one outstanding operation except in the explicitly concurrent 32-task case, one loopback source per cell. GET10 is **one PDU containing ten ordered OIDs**, not ten GETs. A terminal out-of-subtree response is counted on the wire but never counted as a delivered row.
* The larger config also runs **500 single-OID GETs serially** and **32 actual asyncio tasks, each issuing 20 single-OID GETs serially** (640 total), on the already-open public session. Every operation has a unique deterministic OID and value. There is no extra warmup batch: earlier cases warmed the session. Neither study sends a combined multi-GET or uses multiple transports. Per-task request transcripts preserve true task-local order; only cross-task interleaving is deliberately unordered. A single source port is required across the full worker. Each call records start/end offsets; replay verifies no task overlaps itself, exact completion and a peak of 32 overlapping public calls (one in the serial case). This is **not** proof that 32 packets were simultaneously in the network. No artificial wire barrier delays the fixture. An ineligible synchronous adapter cannot substitute 32 threads or sockets.
* CSV reports the median of per-block call p50s and nearest-rank p95s, whole-batch elapsed and process CPU, and requests/s computed using **all** 500/640 completions. Whole-batch timing starts before the serial loop or task creation and stops after draining replies; typed checking is outside that interval and equal-sized reply lists are retained until it finishes. Overlapping per-call process-CPU windows must never be added. The frozen [heavy repeat](../trishul-snmp-0.7.4_vs_pysnmp-7.1.38/heavy/README.md) already measures a distinct 500-call GET1 phase; do not combine its data with this fixture. The [frozen baseline](../trishul-snmp-0.7.4_vs_pysnmp-7.1.38/README.md) already contains actual 200-row GETNEXT and maxRepetitions=25 BULKWALK; the smaller common traversals are not substitutes for those measurements.
* Baseline covers GET1, GET10, full 16-row GETNEXT WALK and BULKWALK. Sparse-wide here means 3 gapped columns × 8 indexes; scaled-heavy here means 256 contiguous rows returned by a completed BULKWALK. All these walks materialize the full public result; they are not streamed million-row sweeps or fleet workloads.
* The fixture independently decodes valid synthetic requests, returns rows by lexicographic search, and hashes the ordered requests **and** responses. The worker checks public result type/OID/value/order against the contract; a rank-based oracle checks the fixture transcript and exact counts. Timing alone cannot qualify a result. The PyO3 `V2cClient.get` exposes a Python `int`, not an ASN.1 wrapper; the wire proof verifies INTEGER on this fixture. `get_many` fans out separate GETs, so it is expressly **unsupported** for GET10. Native walks are not admitted by this adapter. Its blocking, GIL-releasing single-call API is measured only on closed-loop single GETs, including the serial 500-call batch; no async scheduling, concurrency or general Rust speed claim follows.
* Fresh client + fresh fixture for each job; all children are pinned **before exec** to one logical CPU and have their soft *and* hard address-space limit set to 1 GiB. Controller, fixture and client occupy distinct requested CPUs. All live threads are checked; an extra 1 GiB virtual mapping must fail with ENOMEM. This is **not** a cgroup physical memory limit, a dedicated core or process-tree memory accounting. The raw file records controller Python, Linux kernel/CPU model, all-thread masks, per-job client and fixture CPU tick/steal counters and monotonic RSS. Both child stderr pipes are drained continuously with bounded buffers; only byte/line counts, sanitized category counts and their hash are retained. Any nonempty stderr disqualifies the complete job from a clean comparison. The single-placement demo is a parity demonstration, not a stable publication benchmark. Set `placements: 2` to swap fixture and client CPUs; specify `--cpus client,fixture,controller` if desired.
* First GET is fresh-interpreter package/adapter import + open + first completed public call (sum of two measured intervals). It excludes package-byte audits, worker bootstrap, normalized OID input construction, result validation and neutral control IPC; it is not a cold OS/page-cache measure. Warm cases reuse this client, have one excluded checked warmup, and time each public operation through materialization; validation follows the clocks. Raw wall and process CPU durations are separate; high-water client RSS is per process, not per-case allocation.
* Latin rotations put every arm in every within-block position; adjacent repeated-arm pairs use two new independent workers. Jobs never overlap. Reports keep placement/case boundaries, use medians of per-block medians, and show the ratio of larger/smaller independent same-arm controls. Optional ratio is the median of within-block arm / explicitly named reference, not a quotient of aggregate medians. One control pair and small samples are not confidence intervals; do not generalize their direction.
* Raw JSON keeps every declared slot and status (`ok`, `unsupported`, `error`, `mismatch`, failed child), including expected exclusions. Expected unsupported rows must be named in the config by case and stable reason. An unplanned exclusion, missing exchange, unexpected result, timeout or failure prevents the CSV from being presented as a clean comparison. A failed launch/preparation is not a measurement. Reference replay validates exact shape, clocks, output/workload hashes, sampled work, ordering, resources and identities; hardware timings are observations, not reproducible values.

### Adapter and profile extension

Place a trusted standalone Python file anywhere, point a participant's `adapter` to it, and select a public API with `variant`. The loader hashes the adapter, then imports it by path inside that participant's installed environment. It never needs a runner edit or registry entry. Use `adapters/trishul.py` as a short working example. Contract:

```text
API = 1
Adapter(variant)                          # import the selected public API
async open(host, port, community, timeout, retries)
supports(spec) -> None | stable-reason     # never silently substitute different wire work
operation(spec) -> async callable()       # public result fully ready on return
rows(spec, result) -> iterable[(tuple_of_int_OID, "INTEGER", exact_int)]
async close()
```

The neutral side owns `spec` (op, ordered numeric OIDs, repetitions, timeout, retries), fixture data, filtering/stop rule, resource limits, timers, validation and schedule. Adapters only translate the public API. An unimplemented operation must use a stable reason; don't synthesize a success value. New packages need matching public operations, an installable Linux wheel and dependency lock. Unmatched public behavior is reported; this is not universal drop-in support for arbitrary PySNMP generations.

| Profile family | Selectable by participant config **now** | Full specialist study / how to change versions |
|---|---|---|
| Baseline manager | Yes: GET1/10, serial 500, 32×20 async, dense WALK/BULKWALK. | The [original baseline](../trishul-snmp-0.7.4_vs_pysnmp-7.1.38/README.md) fixes three arms, including 200-row GETNEXT and maxRep25 BULKWALK. Select an admitted common case for a new wheel; add a separately reviewed case for full original workload parity. |
| Heavy | Yes for 256 **materialized** rows only (`scaled-bulkwalk`). | The [historical heavy suite](../trishul-snmp-0.7.4_vs_pysnmp-7.1.38/heavy/README.md) fixes its own adapters for streamed large tables. To change participants in that full study, version a new streaming adapter/profile and verify boundaries; do not change the frozen evidence. |
| Sparse-wide | Yes for 3 gapped × 8 INTEGER rows (`sparse-walk`, `sparse-bulkwalk`). | Full mixed-type/sparse streaming has a separate fixture and typed streaming oracle. A new version needs a compatible full-profile adapter, not a new arm ID on this scaled run. |
| Notifications | No. | Run the specialist's frozen reproducer for its pinned arms, or version new sender/listener adapters and test delivery, source identity and ACK equivalence. |
| Responder capacity | No. | The participant must be the responder. Use the pinned specialist study or add a separately reviewed server adapter behind its fixed poller/reply oracle. |
| Ordinary v3 integration | No. Both PySNMP paths in the common runner are **v2c**. | Use the specialist's pinned ordinary integration setup; for a new wheel, implement its public v3 integration adapter and prove equal setup/session work. |
| Collector | No. | Use the pinned collector study or write a new adapter for its scheduling, deadline and job-completion contract. A completed manager GET is not a completed collector job. |


`info.py` emits this distinction as machine-readable metadata. For a new manager case, version the catalogue and oracle in `contract.py`, fixture behavior in `fixture.py`, and add an independent positive/negative transcript test. For a different role (e.g. listener), create a **new** versioned fixture/profile contract and review it before running; do not relabel these v1 cells or mutate earlier raw reports. Raw evidence is tied to the exact runner/fixture/adapter sources; retain the corresponding revision to replay an older run. An unimplemented family is never included in performance totals.
