# Two manifest runs, one unchanged harness

[Six-participant lock](example.json) · [lossless raw manifest](evidence/six-arm/manifest.json) · [verified CSV](demo.csv)
[Two-participant lock](pair.json) · [lossless raw manifest](evidence/two-arm/manifest.json) · [verified CSV](pair-demo.csv)

Both configurations ran from the same source freeze on their first attempt. This is a **single-placement compatibility demonstration** with six Latin comparison blocks and one independent same-arm pair per participant in the six-arm run, not a performance ranking. The smaller configuration changes the arms, order and cases by editing only JSON.

| Configuration | Fresh jobs | Matching cells | Declared unsupported | Timed calls | Typed delivered bindings | Wire exchanges incl. warmups |
|---|---:|---:|---:|---:|---:|---:|
| Two-arm | 8 | 20 | 4 | 20 | 56 | 32 |
| Six-arm | 48 | 424 | 56 | 50,224 | 77,424 | 59,752 |

No failed jobs, timeouts, wire or public-result mismatches, or unexpected exclusions. Each worker created one public V2cManager, SnmpDispatcher, SnmpEngine or V2cClient, reused it throughout, and the independent fixture observed exactly one loopback source tuple across that worker’s lifetime. No worker or fixture emitted stderr. The one-core soft/hard 1 GiB address-space limit and negative additional-mapping check held for all roles.

### Exact steady-state workloads

All 48 six-arm workers completed the serial **500 GETs**, for 24,000 timed GETs. All 40 eligible asynchronous workers completed **32 tasks × 20 sequential GETs**, for 25,600 more. Recorded call windows independently show peak 1 and 32, respectively; there were no overlapping calls within any task. This measures concurrent public requests, not how many packets were in flight inside the network.

Descriptive observations from this VM, one placement. Rates are the median of per-block whole-batch completed requests/s; latency values are medians of the six per-block call p50 and nearest-rank p95s in microseconds. The raw files and CSV retain the control results; there are no imputed ratios for unsupported cells.

| Participant | Serial 500 req/s | Serial p50 / p95 µs | 32×20 req/s | 32×20 p50 / p95 µs |
|---|---:|---:|---:|---:|
| trishul-0.7.2 | 4,228.8 | 209.2 / 322.3 | 6,593.0 | 4,726.6 / 6,026.5 |
| trishul-0.7.3 | 4,326.0 | 211.4 / 300.8 | 7,068.4 | 4,540.4 / 5,165.8 |
| trishul-0.7.4 | 4,326.5 | 210.2 / 297.6 | 6,855.3 | 4,561.8 / 5,686.0 |
| pysnmp-v1arch | 1,193.3 | 741.7 / 1,300.4 | 1,248.6 | 23,462.3 / 37,142.2 |
| pysnmp-v3arch | 713.1 | 1,092.9 / 2,296.8 | 829.5 | 35,820.0 / 57,460.8 |
| native-binding | 7,897.1 | 111.8 / 171.8 | not supported | — |

The Rust row is the actual installed PyO3 binary `trishul_snmp_rust/trishul_snmp_rust.abi3.so`, distribution `trishul-snmp-rust==0.2.4`. The clean installed public methods `V2cClient.get(self, /, oid)`, `get_many(self, /, oids)` and `bulkwalk(self, /, root_oid, max_repetitions=25)` are synchronous, not Python coroutine functions. Its `get` ran against the same integer fixture. Its `get_many` fan-out was not substituted for a single ten-varbind GET or the 32 asyncio task chains. Native walk methods exist but were not admitted in this contract; their rows are explicitly unsupported, not zero-time results. Both PySNMP architectures used v2c, not v3.

### Provenance and offline reproduction

Started UTC: two-arm 2027-01-01T11:13:41Z; six-arm 2027-01-01T11:13:51Z. Linux 6.18.64, x86_64, AMD EPYC 7763 64-Core Processor; controller Python 3.12.16. Client/fixture/controller logical CPUs [0, 1, 2]. Across roles' client/fixture job windows with positive tick deltas, observed CPU steal ranged 1.3–28.2%; no dedicated-CPU or cross-host inference. The pure-Python 0.7.4 candidate is the exact merged-main build in the lock, not an assumed PyPI upload.

The actual collection commands below used a prepopulated verified wheelhouse, so they needed no downloads. `h` is `docs/benchmarks/common-harness`; `work` is a private scratch directory with `wheels/` and no existing outputs. Adjust CPU IDs to your host. The [quick start and capability grid](README.md) explain which public paths and families can accept other wheels today.

```sh
python3 -B "$h/info.py" "$h/example.json"
python3 -B "$h/run.py" "$h/pair.json" --wheelhouse "$work/wheels" --cpus 0,1,2 --out "$work/pair.attempt-1.json"
python3 -B "$h/run.py" "$h/example.json" --wheelhouse "$work/wheels" --cpus 0,1,2 --out "$work/full.attempt-1.json"
```

Offline from this directory:
```sh
sha256sum -c design-freeze.sha256
sha256sum -c evidence.sha256
python3 evidence/check.py
# Or reassemble a new exact raw file for your own analysis:
python3 evidence/unpack.py evidence/six-arm/manifest.json /tmp/neutral-six-arm.json
python3 report.py example.json /tmp/neutral-six-arm.json | cmp - demo.csv
```

Checksums detect drift relative to this revision. They do not authenticate hardware or independently attest observed timings. For fresh collection, see the [quick start](README.md); reported times may vary.
