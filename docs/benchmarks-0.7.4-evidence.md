# Reproduce the Python 0.7.4 benchmark evidence

Start with the [results by workload](benchmarks-0.7.4-pysnmp.md). This release uses the harness that actually produced its measurements. You do **not** need a standalone harness release to audit or reproduce 0.7.4. For the **next release**, pin a released standalone harness and record its version, commit, package hashes and workload configuration in that release's report. Do not substitute a moving branch or draft checkout for either study.

## Which bytes matter?

| Material | Exact identity and purpose |
|---|---|
| Measured cross-library client | [Upstream source `fedcf83a`][source], runtime Git tree `80de7d9cfd0201d1d54023d5801355dc28b02d8e`; wheel SHA-256 `638ff1e4ff9f5c66a356b471ec4b3cc962b0d975fce59fea6fc867dfdbe1888b`. Both PySNMP public paths use the same 7.1.38 wheel. The [wheel lock][lock] pins each filename, SHA-256 and role. A docs-only rebuild is **untimed**, even if its wheel bytes match. |
| Original public scripts and data | [Archived PR snapshot `c89f9cc4`][frozen]; Git tree of `docs/benchmarks`: `684a484f07698d76ab3295b84176562324c7b573`. Includes the complete baseline, heavy, notifications, ordinary v3, short collector, wide table and original configurable demo, their raw/compact files, checksums, fixtures and tests. |
| Additional historical evidence | [Fixed archive `86d8a28c`][extended] also preserves the later codec, startup/MIB, sustained collector, responder capacity and generic studies. The [path migration manifest][map] records the moved files and hashes. This is an immutable archive locator, **not** a released harness, install dependency or new measurement. |
| Earlier internal version studies | The [corrected full report][corrected] measured wheel `628ed2465a56ee570bba9c1e961d25b78cf2fc0b59e9a9cf35ee40704d47f2b5`; the [merged pool64 repeat][pool] measured `ab481d4eca9a28e8c4023a814c2212073569ddba20dc46392e6a6fc6f400eba1`. Their own reports identify the published 0.7.2/0.7.3 wheels, scopes and controls. Do not replay these as PySNMP trials. |

## Replay original results without SNMP packages or device access

Use Linux with Git and Python 3.12. Only the download needs network access. In a shell, create a temporary checkout at the **old** PR commit, not the current docs branch:

```sh
set -eu
work=$(mktemp -d)
upstream=https://github.com/tosumitdhaka/trishul-snmp.git
archive=c89f9cc40ef54fe3f3d9c95abeb665b0b4b88713
git init -q "$work/original"
git -C "$work/original" fetch -q --depth=1 "$upstream" "$archive"
git -C "$work/original" checkout -q --detach "$archive"
test "$(git -C "$work/original" rev-parse HEAD)" = "$archive"
root="$work/original/docs/benchmarks"
study="$root/trishul-snmp-0.7.4_vs_pysnmp-7.1.38"
cd "$study"
python3 replay.py --reference
python3 report_tables.py --check
python3 heavy/replay.py all --reference
python3 heavy/report_tables.py --check
python3 notifications/replay.py --reference
python3 notifications/report_tables.py --check
python3 v3/replay.py v3/results.json --check v3/summary.csv
python3 collector/check_payload.py
(cd wide-table && python3 replay.py full.json --csv "$work/wide.csv" &&
 cmp "$work/wide.csv" summary.csv &&
 python3 report.py full.json --output "$work/wide.md" && cmp "$work/wide.md" RESULTS.md)
(cd "$root/common-harness" && sha256sum -c design-freeze.sha256 &&
 sha256sum -c evidence.sha256 && python3 evidence/check.py)
```

The reference commands check recorded observations, not new elapsed times. The original [baseline instructions][baseline] also give the fresh local collection commands; run them only if you want **new** numbers. To rebuild its measured wheel, continue in the same shell:

```sh
source_rev=fedcf83afed976cf80379afeb160986eb4b8f92f
git -C "$work/original" fetch -q --depth=1 "$upstream" "$source_rev"
git -C "$work/original" worktree add --detach "$work/source" "$source_rev"
python3.12 "$study/prepare.py" "$work/source" "$work/env"
(cd "$work/env/wheels" &&
 echo '638ff1e4ff9f5c66a356b471ec4b3cc962b0d975fce59fea6fc867dfdbe1888b  trishul_snmp-0.7.4-py3-none-any.whl' | sha256sum -c -)
```

Preparation fetches and verifies the pinned public dependencies, builds from a clean source tree and checks the resulting wheel's hash. For disconnected setup pass `--wheelhouse /path/to/locked/wheels` to `prepare.py`.

## Replay the later studies and their failures

From the same shell, download the additional archive **by its exact commit**, then run its existing offline evidence gate:

```sh
ext=86d8a28c7da757a00721e5570dae9e5fdf5e4757
git init -q "$work/extended"
git -C "$work/extended" fetch -q --depth=1 https://github.com/tosumitdhaka/trishul-snmp-bench.git "$ext"
git -C "$work/extended" checkout -q --detach "$ext"
test "$(git -C "$work/extended" rev-parse HEAD)" = "$ext"
(cd "$work/extended" && python3 -B tools/verify_reference.py)
```

A successful **archive** check means the original 144-cell capacity replay **still fails** the recorded nonmonotone high-water gate, the exact quarantine regenerates the published diagnostic, and the separate 12-cell follow-up passes. It is **not** a clean 144-cell result. Public compact evidence reproduces the CSV, exact order statistics and status; [private raw hashes and limits][capmethod] are documented, but individual request chronology is not public. The default gate checks specialist version-switch slot/hash accounting; replaying those optional install/staging proofs also requires the matching wheelhouse. The archived [specialist ledger][switch] preserves two older-build proof-counter gaps, seven native exclusions and the initially failed v3 staging attempt separately from its repair.

[source]: https://github.com/tosumitdhaka/trishul-snmp/commit/fedcf83afed976cf80379afeb160986eb4b8f92f
[lock]: https://github.com/tosumitdhaka/trishul-snmp/blob/c89f9cc40ef54fe3f3d9c95abeb665b0b4b88713/docs/benchmarks/trishul-snmp-0.7.4_vs_pysnmp-7.1.38/wheels.lock
[frozen]: https://github.com/tosumitdhaka/trishul-snmp/tree/c89f9cc40ef54fe3f3d9c95abeb665b0b4b88713/docs/benchmarks
[extended]: https://github.com/tosumitdhaka/trishul-snmp-bench/blob/86d8a28c7da757a00721e5570dae9e5fdf5e4757/docs/benchmarks/trishul-snmp-0.7.4/INDEX.md
[map]: https://github.com/tosumitdhaka/trishul-snmp-bench/blob/86d8a28c7da757a00721e5570dae9e5fdf5e4757/docs/benchmarks/trishul-snmp-0.7.4/path-migration.json
[corrected]: https://github.com/tosumitdhaka/trishul-snmp/blob/4d426fc99d573c1148f201db19785652a7331dea/docs/benchmarks-0.7.4-corrected.md
[pool]: https://github.com/tosumitdhaka/trishul-snmp/blob/fedcf83afed976cf80379afeb160986eb4b8f92f/docs/benchmarks-pool64-merged.md
[baseline]: https://github.com/tosumitdhaka/trishul-snmp/blob/c89f9cc40ef54fe3f3d9c95abeb665b0b4b88713/docs/benchmarks/trishul-snmp-0.7.4_vs_pysnmp-7.1.38/README.md
[capmethod]: https://github.com/tosumitdhaka/trishul-snmp-bench/blob/86d8a28c7da757a00721e5570dae9e5fdf5e4757/docs/benchmarks/trishul-snmp-0.7.4/responder-capacity/README.md
[switch]: https://github.com/tosumitdhaka/trishul-snmp-bench/blob/86d8a28c7da757a00721e5570dae9e5fdf5e4757/docs/benchmarks/trishul-snmp-0.7.4/specialist-version-smoke/DEMO.md
