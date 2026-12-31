# Final 0.7.4 installed-wheel audit benchmark

**Unreleased 0.7.4, not a release announcement.** The comparison uses the frozen candidate after the issue-closure performance audit. The last published baseline is 0.7.3. It does not replace the [earlier December 29 study](benchmarks-0.7.4.md), the [da9eae3 result and replay](benchmark-release-replay.md), or the two separate [historical fleet comparisons](benchmarks.md#historical-fleet-comparisons).

## Results and limitations

**Capped GETBULK:** for the exact same 12 string rows / 476 bytes at a 484-byte cap, the candidate took 0.410× and 0.411× as much wall time as 0.7.3 (6/6 faster pairs in each placement), and 0.857× and 0.852× as much as 0.7.2 (6/6 each). Client CPU confirms the direction. Peak traced Python bytes, in separate untimed calls, were 4,682 / 6,342 / 4,721 in A/B/G in both runs. Fitting 25 integer rows / 507 bytes took 0.976× and 0.997× B wall time, within control variation; fitting peak traced bytes were 3,332 / 3,309 / 2,901. The alternate integer-cap case returns 12 rows / 257 bytes in A and 23 / 469 in B/G, so it is **untimed**, not an equivalent-output speedup. B's repeated prefix encoding and G's once-only encoding account for a concrete capped-path work difference; this does not attribute the whole timing difference to one child.

**MIB:** fresh filtered hits took 0.664× and 0.632× B wall time (6/6 each). Imported enum hits took 0.884× and 0.862×. These are small synthetic bundles with warm operating-system caches, not cold disk or a vendor corpus. The preflight/read-count probes (module reads only; sidecars excluded) gave the same results in both placements:

| Query | A | B | G |
|---|---:|---:|---:|
| Filtered hit | 10 | 10 | 1 |
| Hit + imported enum (stale manifest label) | 10 | 10 | 6 |
| Filtered miss | 10 | 10 | 10 |
| Qualified miss | 0 | 0 | 10 |
| Unindexed scalar instance .0 | 1 | 1 | 10 |

Every settled repeat added zero reads. Qualified misses and scalar instances produced the same checked answer, but G verifies unresolved modules or potential duplicate aliases that earlier versions could leave unchecked. Qualified miss G/B was 1.796× / 1.850×; scalar G/B 1.492× / 1.743×. These are **verification-cost differences, not equivalent-work regressions**. The separate four-wheel MIB probe does not time A/B on two cases requiring the strengthened contract. A complete immutable catalog/producer guarantee is not proved; issue #51's cold-unknown-module zero-read requirement remains open.

**Pool and standalone:** no blanket claim of speedup, regression-free behavior, or equivalence. Reused pool G/A wall p50 at 16 endpoints was 1.116× / 1.114×, with G slower in all 12 pairs. The first placement's A/A drift reached 1.530×; the second's reached 1.068×. Cold pool G/A at 4 and 16 endpoints was slower in 11/12 and 12/12 pairs, respectively. Cold16 G/A 1.111× / 1.130× sits alongside A/A maxima 1.046× / 1.393×. Standalone64 G/A reversed from 1.205× to 0.973×; this cautions against attributing all network differences to pooled dispatch. Reused pool64 G/B was 0.925× / 0.942× (6/6 and 5/6 faster), and G/A 1.089× / 1.089×; both directions are smaller than the corresponding A/A drift. In both placements GET10 G/B was 1.026× / 1.031× wall p50 and 1.078× / 1.066× client CPU p50, just two faster wall pairs across both runs; controls were mainly broader. Standalone4 G/B wall p95 1.163× / 1.221× (second placement exceeds the 1.142× A/A max). Cold64 G/B second-placement wall p95 1.128× with 0/6 faster, but A/A max 1.372×. The underlying typed outputs and error-free fixture results do not prove fleet latency or tail equivalence.

**Valid SNMPv1 traps:** an independent exact-wire probe uses two legal traps (59 B with one integer varbind, 79 B with integer and IpAddress varbinds), actual public notifier send and listener receive at local transport seams, exact typed event equality and literal BER reference data. Wire encoding alone shows the inherited A→B shift: B/A paired wall p50 was 1.395× / 1.473× for the single address field, 1.529× / 1.576× for the two address fields. G/A was 1.423× / 1.459× and 1.571× / 1.597× respectively (all 16/16 pairs slower, beyond both control maxima in both placements); process CPU confirms this. G/B was 1.011× / 1.002× and 1.023× / 1.018×, within controls. G/G0 0.998× / 1.002× and 1.023× / 1.035× does not establish a new regression. Public two-address send G/A 1.150× / 1.180× (0/8 faster each), G/B 0.982× / 1.020×. Wire decode, public event decode and listener receive are separate operations: e.g. integer-event G/B wall p95 reversed from 2.108× to 0.953×, so no broad tail claim. The [notification investigation](benchmark-studies/notification-work.md) shows the additional strict IPv4 parser work introduced in 0.7.3; it repeats the split and IPv4Address validation for each address field. That mechanism is a plausible contributor to the observed encoding difference, not an isolated elapsed causal share. Earlier acceptance of malformed spellings is a different contract; do not weaken the validation to obtain a faster timing.

The capped quartet independently corroborates the full study: G/A 0.832× in both placements (8/8 faster each), G/B 0.402× / 0.412×; G/G0 0.925× / 0.950× (8/8 and 7/8 faster). The G/G0 magnitude lies within the second placement's controls; do not assign an aggregate gain to a single later optimization. Already-fitting G/G0 1.008× / 1.013×. Plain lazy-bundle opening G/G0 1.097× (7/8 slower; X/X max 1.094×) in placement 1, but 1.009× in placement 2 (4/8 faster), where drift was broader. First numeric G/G0 1.034× / 0.943× changes direction. Unverified A/B work remains incomparable for the two stronger-contract cases.

The local pooled fixtures repeat the inherited A→B direction: selected B/A ratios at warm16 v1 are 1.209× / 1.144× and warm16 v2c 1.143× / 1.312×. G/A remains 1.094× / 1.087× and 1.161× / 1.224× respectively. At warm64 v1 G/A 1.157× / 1.086×, G/B 0.935× / 0.967×, G/G0 0.938× / 0.905×; 7/8 G/G0 paired wins in both placements but broad control variation. At warm64 v2c G/A 1.102× / 1.237×, G/B 0.993× / 0.951×, G/G0 0.962× / 0.990×. G/A warm16 and warm64 v2c exceed both same-build control maxima only in placement 2. Cold4 v1 and v2c G/A 1.129× / 1.170× and 1.109× / 1.250×, with no faster G pairs in the second placement; control maxima are broad. Standalone single-response G/B and G/G0 are near unity with mixed direction counts. These results are in-process request/response fixtures, not actual loopback or fleet throughput.

The [earlier dispatch study](benchmark-studies/dispatch-expiry.md) found two additional peer canonicalizations per pooled request in B versus A, not present in standalone. The timer transition changed callback mechanics but measured timer/future/task/wakeup counts were the same; the [community decode study](benchmark-studies/community-decode.md) showed redundant peek work already present in both A and B. Above all, no single elapsed cause for the inherited 0.7.2→0.7.3 pool signal or portable magnitude has been established. Accepted resource-saving patches and rejected O1 prototypes should not be mistaken for a full recovery of A's latency. For valid V1 traps, single-address public send G/A 1.126× / 1.138×; wire decode G/A 1.064× / 1.049× (14/16 slower). Decode does not invoke the strict IPv4 encoder; these are separate decoder-path observations.

## Audit decisions: isolate work before keeping it

These are independently reviewed child decisions. Tests that compared a rejected prototype describe the trial, not the shipped runtime. The final comparisons below measure the aggregate G; only the linked isolated studies support individual attribution.

| Area | Retained change or tested tradeoff |
|---|---|
| Failure cleanup and release safety | Release issued pooled request IDs on local construction failure; retire stale sockets safely as in the earlier 0.7.4 work. Keep two distinct local pytest passes (normal async scheduling and coverage), private diagnostics, native Windows regression checks, and a nonpublishing package gate on PRs. |
| [Community encode](benchmark-studies/community-encode.md) | Keep the removed whole-body freeze and private row OID scratch buffer; measured construction counts improve without changing public immutable bytes. |
| [Request expiry](benchmark-studies/dispatch-expiry.md) | Keep shared callbacks and removal of unread duplicate pending slots; fewer closure/record allocations, not fewer deadlines, futures or wakes. |
| [Community decode](benchmark-studies/community-decode.md) | Keep redundant-parse removal for community-only pending work, seven-bit immutable OID fast path and bounded immutable VarBindList offsets. Retain full validation and mixed/view/subclass fallback. Targeted short-25 decode improved in its isolated study; no generic network claim. |
| [Responder work](benchmark-studies/responder-work.md) | Keep bytes-only capped fitting and bound repeater preparation to reachable columns. Reject the prefix-buffer prototype's extra normal-path work and periodic yields that changed a stateful callback's observable response. |
| [Walk bounds](benchmark-studies/walk-bounds.md) | Keep the ordinary-int tuple exclusive bound and advancing check; preserve comparison behavior for nonordinary numeric arcs. |
| [Notification work](benchmark-studies/notification-work.md) | Keep constant reserved OIDs and earliest-unused payload cursor; reject early overflow queue shortcut despite saturation benefit (accepted path repeatedly more expensive). Keep literal V1 IPv4 validation. |
| [Pool fan-out](benchmark-studies/pool-fanout.md) | Reject canonical-peer reuse and repeated-target preparation under the full guard; reject the numeric cache cap because above-cap rescans erode its substantial memory saving. Retain supported behavior, not a claim of equivalence. |
| [Standalone lifecycle](benchmark-studies/standalone-lifecycle.md) | Reject strict-literal resolver and early route reorder for real compatibility failures; reject session fast classification on measured normal-path guards. |
| [Responder table](benchmark-studies/responder-table.md) | Reject monotonic append and bisect deletion due to admitted numeric subclass semantics, parent-presence index for memory cost, and successor cursor for weak measured benefit plus comparison/callback incompatibility. |
| [Lazy MIB](benchmark-studies/lazy-mib-trie.md) | Reject deferred reverse trie despite retained-heap reduction: large-catalog first-use guard failed. No complete immutable catalog contract, so #51 stays open and cold misses still verify unresolved files. |

## Exact inputs, controls and interpretation

A and B were rebuilt offline from the tagged commits and compared byte-for-byte with the independently pinned published wheels. X (G0) and G both identify **unreleased** 0.7.4; G includes all retained runtime changes and the updated README used in wheel metadata. The freezes are different commits even though the version strings match. The measured local G commit has full source tree df3a806cc1cc15f2021062fca22c9129dc858149 and package subtree 97e445713df9e25442bba0036274a4b16f6dd995. The hosted integration commit 037b80128889a5b1b88928a594f9571d1e4e897b was verified to have that exact full tree. Measurement was performed on the local commit, not remeasured on the hosted commit.

| Arm | Measured commit | Wheel SHA-256 | Installed package SHA-256 |
|---|---|---|---|
| A (0.7.2) | `2402b901b3899a38f10c09fd8d7163423e63ee30` | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` | `858b2c8121cdebebb2891a1e5e272f14557760851029f38f23cb9e40b564ead5` |
| B (0.7.3) | `6458689a3c2ac7f6f902d695d03af66d651ec919` | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` | `5ae2d5a71983bc47598d5bef3a3daf983af3c5f868b7946ebda2e073f89498ae` |
| X = G0 (0.7.4) | `6f0e59bdebe35f13de05bd8677ca0b6484ffb721` | `c0e71d2cfdc8c1a5f41145ed20918bb63ad01f5da3b47f70523dc20e1f0315f0` | `ba2545c1840a16f05b273ff06a76a6bb7e23ac61b888604f63fd9960e01270a7` |
| Y = G (0.7.4) | `0070d0255c078f98436dff7b3dc4dfdda35d8b19` | `aa7e1fe0d1a0ab839ba0b4c7a00daa03867f791fcf416eccf3d280599db58b95` | `c89b2ca33b81c86fbebba7adb6013583cc78e16add2c21c84a1eeedc974e4056` |

Both full runs used CPython 3.12.16, Hatchling 1.33.0, pip 26.3.1, Linux 6.18.64 x86-64 on an AMD EPYC 7763 VM. Placement 1 pinned the client to logical CPU 4 and the fixed G responder to logical CPU 6; placement 2 swapped them. This is one host with two placements, not two hosts. Physical-core topology and cgroup quota/throttle counters were unavailable. The release workers' pinned-client steal was 4.4–11.8% and 4.6–13.3%. The fixed responder binds only to 64 distinct IPv4 loopback endpoints. All three client builds use the same responder in each placement. One worker ran at a time, with four A/A pairs and six balanced permutations (each arm twice in each launch position). There were 31,392 control plus 70,632 release samples per placement, each independently checked. A fan-out batch counts once. Unequal integer packing is intentionally untimed. Separate builder heap and MIB read probes are not timed samples.

The four-wheel runs use five exact frozen probes; no devices or external traffic. Each has four A/A and four X/X pairs bracketing eight balanced ABXY quartets. The local CPU is pinned to 4 and then 6; the second placement reverses probe order. Per timed worker, pool (16 cases), standalone (4) and MIB (9) have 50 samples per supported case; reply builders (2) and valid V1 trap (10) have 100. Each case's complete expected typed or wire proof is verified in the untimed preflight and every timed sample. The pooled and standalone GET cases use an in-process local datagram fixture; the standalone reference times single sync/deferred responses, not fleet traffic. MIB fixtures use 8 scalar modules ×64 OIDs plus one type module; unsupported A/B cold-unknown and prefix-descendant cases are not timed on those versions. Builder outputs are the same 507 and 476 B as the full studies. The literal V1 fixtures verify both wire representations and actual public sends/receives at local seams. These runs are separate from the full loopback studies.

Each placement adds 124,800 verified quartet samples (38,400 pool, 9,600 standalone, 9,600 builders, 19,200 MIB and 48,000 valid V1 trap). Combined with the full studies that is **453,648 checked timed results**: 204,048 full and 249,600 isolated. Each of the ten quartet strict replays byte-matched its original aggregate. Both full study strict replays succeeded; the final identity cross-check matched the same four installed-wheel identities for all ten runs and the candidate/published wheel bytes across both full studies. No sample failures or timeouts in these completed fixtures. Aggregate pinned-CPU steal across measured quartet launches varied from 9.7–20.3% (placement 1) and 10.5–13.9% (placement 2), with host runnable wait in the raw scheduler observations. Short runs have coarse scheduler tick granularity. Retain weaker and reversing directions rather than deleting them.

Wall and process CPU p50/p95 are computed within each worker, then aggregated as the median of worker quantiles. The displayed ratios are medians of **within-block** matched ratios (do not divide aggregate medians); parentheses count comparisons where the numerator took less time. A/A and X/X observed symmetric drift are descriptive controls, not confidence intervals, pass/fail significance tests or proof of equivalence. Client CPU excludes the responder and sleeping/waiting; in-process CPU measures the whole local action. No real devices, authenticated/encrypted network throughput, cross-platform timing, or general release/fleet speedup was established. The historical README 4.6× and docs 9.19× were different runs and are not reproduced here.

## Reproduce or replay

The [three-release collector/replay guide](benchmark-release-replay.md) pins its **historical** candidate; use its documented commands with a new candidate checkout at the equivalent hosted G tree (037b80128889a5b1b88928a594f9571d1e4e897b) and two fresh runs with the CPUs swapped. The wheel and package digests must match or the new run has a different identity. The new checkout's Git commit will differ from the measured local G commit above. Preserve it as a new run; do not rewrite the old report's identities.

Use the [four-wheel collector/replay guide](benchmark-quartet.md) with A/B wheels, X=6f0e59bdebe35f13de05bd8677ca0b6484ffb721, and Y=the equivalent hosted G commit, and the exact plain-source probe snapshots under [final-probes](benchmark-studies/final-probes/). The suffix .py.txt marks frozen fixture source, not application modules; the harness accepts a trusted local file path. Per placement run each probe sequentially, using --samples 50 for pool, standalone, and mib, or 100 for responder and v1trap. Reverse probe order and CPU for the second placement. For each run the quartet replay with --probe checks the exact snapshot hash before regenerating its summary. The original raw evidence and probe/driver sources were retained privately for independent replay; large raw timing arrays and host-specific paths are not committed. Every number in these tables is a human-readable aggregate from that checked evidence.

| Probe | Exact input SHA-256 | Samples per supported case/worker |
|---|---|---:|
| [mib](benchmark-studies/final-probes/mib.py.txt) | `e0d9031d52fb5d79f413d9a5c9bd5ca068eddd3c47ac991058914df33f477be3` | 50 |
| [pool](benchmark-studies/final-probes/pool.py.txt) | `0e3555524d1c370ee0b5aa4f142ae154ba83bfd977e13973a60f31651fd949c3` | 50 |
| [responder](benchmark-studies/final-probes/responder.py.txt) | `f11b26056da5444d81a4c48badc2eb56d39bad3ad412d5f1cdf85e5ba886f020` | 100 |
| [standalone](benchmark-studies/final-probes/standalone.py.txt) | `9a862dfb7ca7aa61527767e653e0b1c7211fbdd01fb5f187f7e28ae464e1026a` | 50 |
| [v1trap](benchmark-studies/final-probes/v1trap.py.txt) | `d3efe8561406475c1342c1d9a8c05e81c04acbcf8b8533e395d535f2ba7e603d` | 100 |

Driver files are unchanged from their pinned historical implementations: `benchmark_quartet.py` SHA-256 `aca1062c2df721a504292d3730ce8fb8a503f60b54945b37d65dd7835e7c33d4`, `benchmark_release_pair.py` SHA-256 `01fb726ff0e4ce290a10b55bfbbee1fcbdeeae0e6e09b271c52780bce5b58d58`, `replay_release_study.py` SHA-256 `56a9b2d2789758ab8a920ac099aa6f9c6db26c57c5900dcb8d29c921297c05b4`.

## Full three-wheel studies

Each cost cell lists wall p50 / wall p95 / client CPU p50 / client CPU p95 in microseconds per operation (whole batch for fan-out). Ratio cells are paired wall p50 medians, with the number of blocks where the numerator was faster. A/A is the maximum of the four symmetric wall-p50 control ratios. X/G0 is not a full-study arm. * marks the same checked answer but a stronger candidate verification contract: the work is not equivalent.

### Placement 1

| Case | A | B | G | B/A | G/A | G/B | A/A max | G/A, G/B CPU p50 | G/A, G/B wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Capped builder (476 B) | 124.5/290.6/125.1/292.1 | 268.4/527.3/269.2/529.4 | 108.2/263.3/109.0/265.0 | 2.148 (0/6) | 0.857 (6/6) | 0.410 (6/6) | 1.038 | 0.858, 0.411 | 0.752, 0.526 |
| Fitting builder (507 B) | 96.0/232.7/96.5/234.1 | 95.4/194.1/95.9/195.5 | 93.3/159.5/93.8/160.5 | 1.003 (3/6) | 0.980 (4/6) | 0.976 (5/6) | 1.087 | 0.980, 0.976 | 0.971, 0.900 |
| Filtered MIB hit | 740.1/1228.5/741.5/1230.7 | 804.3/1494.5/805.9/1496.8 | 521.0/894.7/522.6/896.5 | 1.057 (3/6) | 0.692 (6/6) | 0.664 (6/6) | 1.300 | 0.693, 0.665 | 0.756, 0.563 |
| Hit + imported enum | 830.5/1421.1/832.2/1447.4 | 795.2/1421.1/796.9/1422.9 | 695.7/1238.4/700.5/1240.4 | 0.994 (3/6) | 0.899 (4/6) | 0.884 (4/6) | 1.439 | 0.899, 0.889 | 0.978, 0.937 |
| Filtered MIB miss | 809.7/1156.1/811.3/1165.9 | 804.8/1416.8/806.3/1418.9 | 802.1/1131.4/804.8/1133.4 | 1.016 (3/6) | 1.047 (2/6) | 1.082 (2/6) | 1.404 | 1.049, 1.083 | 1.065, 0.941 |
| Qualified MIB miss* | 445.1/783.5/446.4/787.1 | 482.6/841.8/484.0/843.5 | 858.3/1473.8/859.4/1472.3 | 1.091 (2/6) | 1.890 (0/6) | 1.796 (0/6) | 1.354 | 1.886, 1.795 | 1.630, 1.573 |
| Scalar instance .0* | 544.1/905.7/548.0/907.7 | 577.1/993.0/578.9/995.0 | 815.9/1197.5/817.5/1199.2 | 1.047 (2/6) | 1.558 (0/6) | 1.492 (0/6) | 1.119 | 1.547, 1.487 | 1.477, 1.364 |
| GET 1 | 232.9/284.7/144.5/190.4 | 233.6/289.3/138.8/179.7 | 231.2/288.9/136.8/180.5 | 1.016 (3/6) | 1.051 (3/6) | 0.994 (4/6) | 1.268 | 1.005, 0.991 | 1.016, 1.004 |
| GET 10 | 463.6/550.4/232.7/314.8 | 476.6/752.8/233.3/419.5 | 486.1/779.2/253.3/432.8 | 1.018 (1/6) | 1.054 (0/6) | 1.026 (1/6) | 1.116 | 1.035, 1.078 | 1.285, 1.065 |
| GETBULK R25 | 527.1/846.5/284.2/488.4 | 525.6/732.4/274.3/442.9 | 552.4/891.3/294.6/550.3 | 0.997 (3/6) | 1.037 (2/6) | 1.054 (1/6) | 1.046 | 1.025, 1.045 | 1.037, 1.255 |
| BULKWALK 200 | 4970.2/7840.5/2745.1/4397.3 | 4863.9/6731.9/2633.3/3704.1 | 4897.1/7842.7/2677.9/4335.4 | 0.981 (5/6) | 0.979 (4/6) | 0.998 (3/6) | 1.609 | 0.964, 0.985 | 0.970, 1.065 |
| Reused pool, 1 | 277.6/376.3/184.0/253.1 | 323.1/499.1/201.7/326.5 | 329.3/496.5/206.1/327.2 | 1.152 (2/6) | 1.204 (0/6) | 1.013 (2/6) | 1.415 | 1.122, 1.012 | 1.139, 0.971 |
| Reused pool, 4 | 511.0/663.4/500.0/643.6 | 618.8/802.6/620.5/793.3 | 598.5/819.5/600.0/719.3 | 1.196 (1/6) | 1.163 (1/6) | 0.967 (5/6) | 1.330 | 1.189, 0.967 | 1.213, 0.921 |
| Reused pool, 16 | 1715.8/1869.1/1717.6/1870.9 | 1940.3/2778.4/1938.6/2736.0 | 1899.2/2099.0/1900.4/2094.5 | 1.114 (1/6) | 1.116 (0/6) | 0.979 (4/6) | 1.530 | 1.115, 0.980 | 1.144, 0.825 |
| Reused pool, 64 | 6326.7/7273.5/6328.9/7255.6 | 7313.3/9313.6/7301.1/9264.0 | 6913.1/8029.7/6908.6/8033.1 | 1.166 (0/6) | 1.089 (2/6) | 0.925 (6/6) | 1.258 | 1.087, 0.926 | 1.124, 0.828 |
| New pool, 1 | 428.0/653.8/296.3/488.9 | 477.1/804.3/338.1/548.0 | 480.0/696.4/334.9/492.6 | 1.171 (0/6) | 1.156 (0/6) | 1.012 (2/6) | 1.144 | 1.166, 0.994 | 1.003, 0.937 |
| New pool, 4 | 679.1/933.1/673.7/812.5 | 750.8/1019.1/750.7/957.2 | 760.6/1276.2/756.5/1188.9 | 1.153 (2/6) | 1.169 (1/6) | 1.013 (2/6) | 1.239 | 1.141, 1.005 | 1.183, 0.898 |
| New pool, 16 | 1853.9/2268.7/1850.9/2254.8 | 2085.0/2807.5/2087.0/2689.2 | 2039.4/2816.8/2041.4/2717.9 | 1.141 (2/6) | 1.111 (0/6) | 1.057 (3/6) | 1.046 | 1.112, 1.054 | 1.093, 1.045 |
| New pool, 64 | 6309.2/7683.6/6304.7/7537.3 | 7442.7/9275.7/7416.7/8989.4 | 7314.8/8486.1/7287.6/8488.4 | 1.210 (1/6) | 1.161 (1/6) | 0.962 (4/6) | 1.131 | 1.153, 0.963 | 1.074, 0.909 |
| Reused managers, 1 | 273.0/336.4/177.2/229.9 | 291.5/464.7/177.7/254.0 | 268.6/348.8/168.9/224.3 | 1.068 (2/6) | 1.000 (3/6) | 0.921 (4/6) | 1.278 | 0.960, 0.949 | 1.019, 0.787 |
| Reused managers, 4 | 525.5/616.0/527.3/604.1 | 529.7/682.6/522.8/617.1 | 534.4/890.0/496.2/748.6 | 1.020 (2/6) | 1.042 (2/6) | 1.022 (2/6) | 1.152 | 0.969, 1.007 | 1.249, 1.163 |
| Reused managers, 16 | 1573.2/1865.6/1568.8/1867.8 | 1548.6/2352.9/1540.2/2123.8 | 1555.2/1906.4/1554.3/1758.1 | 0.983 (5/6) | 0.983 (5/6) | 1.001 (3/6) | 1.336 | 0.983, 1.007 | 0.956, 0.770 |
| Reused managers, 64 | 4448.6/6336.7/4406.0/6326.7 | 5590.0/6239.2/5585.0/6241.7 | 5584.2/6622.2/5586.2/6532.5 | 1.279 (1/6) | 1.205 (1/6) | 1.004 (2/6) | 1.038 | 1.197, 1.001 | 1.156, 1.062 |

### Placement 2

| Case | A | B | G | B/A | G/A | G/B | A/A max | G/A, G/B CPU p50 | G/A, G/B wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Capped builder (476 B) | 124.9/294.3/125.5/297.7 | 260.9/479.1/261.7/480.9 | 106.0/231.6/106.5/233.4 | 2.038 (0/6) | 0.852 (6/6) | 0.411 (6/6) | 1.033 | 0.852, 0.412 | 0.803, 0.468 |
| Fitting builder (507 B) | 96.1/244.9/96.7/247.1 | 96.8/230.6/97.4/232.3 | 94.5/208.2/95.0/209.9 | 1.000 (3/6) | 0.992 (4/6) | 0.997 (3/6) | 1.023 | 0.992, 0.997 | 0.988, 1.039 |
| Filtered MIB hit | 816.0/2162.6/817.8/2164.6 | 812.3/1298.2/815.8/1299.9 | 506.1/777.7/507.7/779.3 | 1.041 (2/6) | 0.638 (6/6) | 0.632 (6/6) | 1.186 | 0.639, 0.631 | 0.423, 0.638 |
| Hit + imported enum | 791.6/1394.9/796.1/1396.5 | 863.9/1401.1/865.8/1402.9 | 734.9/1143.2/736.7/1145.1 | 1.064 (2/6) | 0.916 (5/6) | 0.862 (6/6) | 1.354 | 0.916, 0.860 | 0.947, 0.859 |
| Filtered MIB miss | 814.0/1296.3/815.6/1297.9 | 822.7/1262.1/824.6/1275.9 | 785.9/1343.1/793.3/1345.3 | 0.988 (4/6) | 1.004 (3/6) | 1.038 (2/6) | 1.253 | 1.004, 1.037 | 0.947, 1.067 |
| Qualified MIB miss* | 490.6/844.8/492.0/847.1 | 445.7/788.6/446.9/790.2 | 846.4/1505.1/848.1/1507.4 | 0.927 (5/6) | 1.593 (0/6) | 1.850 (0/6) | 1.618 | 1.592, 1.848 | 1.949, 1.854 |
| Scalar instance .0* | 524.6/884.8/526.0/886.6 | 513.4/912.8/515.1/915.2 | 916.5/1771.3/918.3/1766.6 | 0.932 (4/6) | 1.649 (0/6) | 1.743 (0/6) | 1.030 | 1.648, 1.741 | 1.956, 1.831 |
| GET 1 | 234.4/307.3/144.0/210.7 | 232.5/285.5/139.4/184.0 | 234.9/298.4/139.2/190.6 | 1.005 (3/6) | 1.009 (2/6) | 1.006 (2/6) | 1.080 | 0.956, 0.993 | 1.019, 1.028 |
| GET 10 | 469.1/732.1/237.8/415.7 | 476.7/649.4/232.7/386.4 | 492.5/802.6/254.9/486.6 | 0.985 (4/6) | 1.033 (1/6) | 1.031 (1/6) | 1.083 | 1.045, 1.066 | 0.839, 1.126 |
| GETBULK R25 | 583.2/1103.2/320.8/632.9 | 554.7/853.9/294.1/524.5 | 570.1/948.9/301.4/585.4 | 0.942 (4/6) | 0.967 (3/6) | 1.026 (3/6) | 1.044 | 0.961, 1.021 | 0.863, 1.252 |
| BULKWALK 200 | 4985.5/7882.9/2786.1/4185.8 | 4922.1/6678.9/2703.0/3745.4 | 4847.8/7340.5/2652.9/4332.1 | 0.969 (3/6) | 0.977 (4/6) | 0.954 (4/6) | 1.092 | 0.957, 0.955 | 0.879, 1.094 |
| Reused pool, 1 | 294.8/438.0/188.2/260.2 | 328.4/388.8/210.5/261.8 | 307.3/414.1/198.1/258.2 | 1.124 (0/6) | 1.063 (2/6) | 0.911 (5/6) | 1.568 | 1.054, 0.936 | 1.025, 1.066 |
| Reused pool, 4 | 545.4/684.4/547.5/686.5 | 602.9/831.2/604.0/772.9 | 608.9/857.4/601.1/845.7 | 1.104 (1/6) | 1.121 (0/6) | 1.003 (3/6) | 1.553 | 1.125, 0.997 | 1.371, 0.945 |
| Reused pool, 16 | 1727.2/2107.6/1728.0/2056.9 | 1908.0/2282.2/1907.5/2280.9 | 1924.6/2480.1/1927.4/2304.6 | 1.116 (1/6) | 1.114 (0/6) | 0.999 (3/6) | 1.068 | 1.115, 1.000 | 1.104, 0.968 |
| Reused pool, 64 | 6511.6/8650.5/6517.0/8653.4 | 7298.2/8874.2/7300.3/8872.7 | 7006.0/8089.2/6992.0/8092.1 | 1.125 (1/6) | 1.089 (1/6) | 0.942 (5/6) | 1.093 | 1.087, 0.941 | 1.022, 0.922 |
| New pool, 1 | 455.2/985.9/326.3/614.9 | 475.1/640.0/338.3/512.0 | 472.6/761.3/334.8/530.4 | 1.049 (2/6) | 1.015 (3/6) | 0.991 (4/6) | 1.226 | 1.019, 0.981 | 0.669, 1.117 |
| New pool, 4 | 677.7/988.7/647.2/892.7 | 744.9/1106.7/737.0/1037.8 | 732.4/1098.2/731.0/986.8 | 1.082 (0/6) | 1.097 (0/6) | 1.011 (3/6) | 1.113 | 1.120, 1.008 | 1.094, 0.891 |
| New pool, 16 | 1852.0/2160.4/1851.8/2162.2 | 2074.2/2632.3/2056.9/2634.1 | 2061.7/2706.8/2063.5/2538.6 | 1.100 (1/6) | 1.130 (0/6) | 1.035 (3/6) | 1.393 | 1.129, 1.045 | 1.143, 1.178 |
| New pool, 64 | 6647.9/9218.2/6657.8/9167.1 | 7315.0/9159.2/7317.3/8899.6 | 7442.4/13104.3/7445.8/11389.1 | 1.108 (1/6) | 1.074 (1/6) | 0.994 (3/6) | 1.343 | 1.079, 0.993 | 1.526, 1.128 |
| Reused managers, 1 | 288.7/422.8/187.1/280.3 | 272.0/343.8/172.4/232.6 | 278.2/370.4/171.7/239.0 | 0.983 (3/6) | 0.977 (4/6) | 1.009 (3/6) | 1.274 | 0.928, 1.013 | 0.903, 0.993 |
| Reused managers, 4 | 530.3/610.2/532.2/611.1 | 529.4/617.7/527.9/587.6 | 528.7/790.9/517.4/654.0 | 1.009 (3/6) | 0.994 (3/6) | 0.993 (4/6) | 1.013 | 0.953, 0.985 | 1.261, 1.221 |
| Reused managers, 16 | 1566.7/1731.6/1568.5/1733.4 | 1557.9/1819.7/1559.7/1820.7 | 1547.5/1721.8/1549.2/1723.5 | 0.997 (4/6) | 0.981 (5/6) | 0.993 (4/6) | 1.113 | 0.981, 0.994 | 0.966, 0.934 |
| Reused managers, 64 | 5840.8/7474.8/5836.9/7477.5 | 5601.3/7069.5/5603.5/7071.7 | 5653.7/8032.8/5617.9/7579.5 | 0.963 (5/6) | 0.973 (4/6) | 1.001 (3/6) | 1.250 | 0.970, 0.997 | 1.093, 1.061 |

## Four-wheel studies, isolated fixtures

Each cost cell lists wall p50 / wall p95 / process CPU p50 / process CPU p95 (µs). Paired wall-p50 ratios include the number of faster numerator blocks out of eight. A/A and X/X are observed maxima of four control pairs each. The two MIB cases marked unsupported on A/B do not receive substitute ratios. No aggregation across placements.

### Pooled v1/v2c GETs

Placement 1:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cold_16_v1 | 1151.3/2126.4/1153.5/2128.5 | 1288.7/2622.8/1290.7/2624.9 | 1180.1/2194.3/1181.3/2196.5 | 1265.8/2139.5/1267.7/2142.2 | 1.121 (0/8) | 1.120 (2/8) | 0.906 (5/8) | 1.008 (4/8) | 1.302; 1.236 | 1.120, 0.906, 1.008 | 1.014, 0.949, 1.201 |
| cold_16_v2 | 1132.9/2173.0/1134.9/2174.8 | 1311.4/2468.2/1313.6/2470.2 | 1329.1/2505.2/1331.0/2508.0 | 1154.0/2308.9/1163.9/2311.3 | 1.109 (1/8) | 1.012 (4/8) | 0.854 (6/8) | 0.835 (6/8) | 1.113; 1.111 | 1.011, 0.854, 0.840 | 0.866, 0.811, 0.864 |
| cold_1_v1 | 143.1/351.0/144.4/353.3 | 168.0/392.2/169.2/394.4 | 155.5/361.4/156.7/362.7 | 162.1/355.1/163.3/356.5 | 1.114 (2/8) | 1.122 (2/8) | 1.003 (4/8) | 1.013 (3/8) | 1.289; 1.186 | 1.121, 1.000, 1.013 | 1.187, 1.107, 1.042 |
| cold_1_v2 | 136.4/299.7/137.5/301.5 | 152.4/322.5/153.5/324.3 | 165.2/330.8/166.5/327.2 | 154.9/322.1/156.2/323.6 | 1.167 (1/8) | 1.089 (1/8) | 0.990 (4/8) | 0.899 (5/8) | 1.177; 1.136 | 1.088, 0.990, 0.899 | 1.085, 0.949, 1.062 |
| cold_4_v1 | 339.1/676.1/340.6/678.0 | 398.2/746.4/399.7/744.2 | 394.1/685.2/395.5/687.6 | 412.6/927.3/414.0/929.2 | 1.159 (1/8) | 1.129 (0/8) | 1.070 (2/8) | 1.048 (3/8) | 1.283; 1.593 | 1.127, 1.070, 1.050 | 1.458, 1.027, 1.256 |
| cold_4_v2 | 357.1/695.4/358.7/697.3 | 403.3/915.2/404.8/917.1 | 370.8/732.8/374.8/734.6 | 397.3/734.8/404.5/733.1 | 1.143 (1/8) | 1.109 (2/8) | 0.956 (4/8) | 1.030 (4/8) | 1.232; 1.167 | 1.124, 0.956, 1.046 | 0.978, 0.712, 1.052 |
| cold_64_v1 | 4281.8/6184.3/4284.2/6188.0 | 5246.8/9580.1/5249.7/9583.9 | 4691.2/8740.0/4687.8/8723.1 | 4986.9/8699.8/4990.3/8714.0 | 1.182 (1/8) | 1.158 (1/8) | 0.938 (5/8) | 1.029 (4/8) | 1.236; 1.107 | 1.158, 0.938, 1.029 | 1.331, 0.871, 1.029 |
| cold_64_v2 | 4190.3/7284.5/4192.9/7271.9 | 5040.9/8527.7/5044.0/8531.5 | 4852.2/8127.8/4854.8/8132.2 | 4515.4/7994.1/4517.8/7998.5 | 1.153 (1/8) | 1.041 (3/8) | 0.869 (6/8) | 0.904 (6/8) | 1.177; 1.312 | 1.042, 0.869, 0.902 | 0.941, 0.875, 0.840 |
| warm_16_v1 | 973.0/1630.3/974.9/1632.2 | 1174.7/2151.9/1176.5/2154.5 | 1148.1/1866.3/1149.9/1868.7 | 1119.0/1997.1/1121.0/2001.6 | 1.209 (1/8) | 1.094 (2/8) | 0.944 (5/8) | 0.915 (6/8) | 1.202; 1.175 | 1.094, 0.944, 0.915 | 1.092, 0.976, 1.128 |
| warm_16_v2 | 993.4/1489.9/994.9/1491.6 | 1091.9/2016.6/1093.9/2019.0 | 1130.5/1672.1/1132.1/1674.1 | 1117.2/1659.6/1119.2/1661.8 | 1.143 (2/8) | 1.161 (2/8) | 1.013 (4/8) | 0.975 (5/8) | 1.402; 1.228 | 1.161, 1.012, 0.976 | 1.055, 0.935, 0.989 |
| warm_1_v1 | 106.1/248.2/107.0/249.5 | 110.8/291.3/111.7/293.2 | 119.1/347.8/120.0/349.3 | 108.1/253.5/109.0/254.9 | 1.120 (2/8) | 1.060 (3/8) | 0.996 (5/8) | 0.923 (6/8) | 1.278; 1.165 | 1.060, 0.996, 0.921 | 1.064, 0.985, 0.724 |
| warm_1_v2 | 99.1/258.6/99.9/260.8 | 107.9/248.7/108.8/249.9 | 107.9/257.1/108.9/258.7 | 105.8/269.3/106.7/270.9 | 1.078 (3/8) | 1.072 (3/8) | 0.990 (5/8) | 0.999 (4/8) | 1.132; 1.181 | 1.071, 0.990, 0.999 | 1.023, 1.005, 0.943 |
| warm_4_v1 | 287.0/586.8/288.5/588.2 | 312.1/734.0/313.5/735.6 | 357.7/737.5/359.0/739.2 | 314.8/565.6/315.9/567.4 | 1.146 (2/8) | 1.089 (3/8) | 0.962 (5/8) | 0.872 (6/8) | 1.459; 1.139 | 1.088, 0.962, 0.872 | 0.987, 0.729, 0.960 |
| warm_4_v2 | 312.7/659.7/313.9/661.5 | 328.7/601.6/330.1/603.1 | 332.6/696.6/334.3/712.6 | 310.1/548.3/311.4/549.8 | 1.062 (2/8) | 1.022 (4/8) | 0.969 (5/8) | 0.944 (6/8) | 1.386; 1.224 | 1.022, 0.968, 0.945 | 0.813, 0.954, 0.885 |
| warm_64_v1 | 3756.9/5323.0/3759.2/5326.1 | 4446.0/6535.5/4449.6/6539.0 | 4493.3/6322.0/4500.3/6325.7 | 4237.8/5989.2/4240.2/5992.3 | 1.197 (1/8) | 1.157 (0/8) | 0.935 (6/8) | 0.938 (7/8) | 1.261; 1.129 | 1.157, 0.935, 0.938 | 1.108, 0.957, 0.966 |
| warm_64_v2 | 3982.7/6718.0/3985.9/6721.6 | 4392.4/7013.7/4394.7/7017.1 | 4486.2/6952.3/4480.6/6956.0 | 4333.1/6723.1/4335.3/6727.2 | 1.150 (1/8) | 1.102 (1/8) | 0.993 (5/8) | 0.962 (5/8) | 1.145; 1.318 | 1.102, 0.993, 0.963 | 1.004, 0.962, 0.929 |

Placement 2:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cold_16_v1 | 1008.8/1446.1/1010.8/1448.4 | 1170.8/1581.5/1172.6/1583.2 | 1190.6/2456.0/1192.2/2458.5 | 1151.1/1633.4/1152.9/1635.1 | 1.225 (0/8) | 1.160 (2/8) | 0.948 (5/8) | 0.901 (6/8) | 1.203; 1.252 | 1.160, 0.949, 0.903 | 1.265, 0.991, 0.810 |
| cold_16_v2 | 975.9/1511.2/977.6/1512.9 | 1212.4/1903.5/1212.9/1905.4 | 1219.9/1680.6/1221.6/1682.6 | 1211.2/1793.4/1213.2/1795.1 | 1.241 (0/8) | 1.145 (0/8) | 0.969 (5/8) | 0.958 (5/8) | 1.148; 1.109 | 1.144, 0.970, 0.958 | 1.187, 0.954, 1.015 |
| cold_1_v1 | 137.0/298.6/138.1/300.2 | 169.4/414.9/170.6/416.6 | 157.3/306.3/158.4/307.7 | 160.1/379.1/161.3/380.6 | 1.169 (0/8) | 1.183 (1/8) | 0.951 (5/8) | 1.051 (3/8) | 1.273; 1.476 | 1.183, 0.952, 1.050 | 1.379, 0.986, 1.287 |
| cold_1_v2 | 130.2/243.0/131.2/244.6 | 158.9/365.4/160.2/367.0 | 152.3/315.2/153.6/316.8 | 152.5/341.5/153.7/343.4 | 1.175 (0/8) | 1.179 (1/8) | 0.969 (5/8) | 0.997 (4/8) | 1.406; 1.101 | 1.179, 0.969, 0.998 | 1.472, 0.944, 0.978 |
| cold_4_v1 | 321.6/524.7/323.1/526.5 | 368.7/660.2/372.5/692.2 | 372.7/624.0/374.0/626.0 | 378.9/612.9/382.1/614.8 | 1.171 (1/8) | 1.170 (0/8) | 0.999 (4/8) | 0.981 (4/8) | 1.123; 1.171 | 1.169, 0.999, 0.977 | 1.251, 0.957, 0.985 |
| cold_4_v2 | 310.4/584.3/311.7/586.1 | 390.6/770.0/392.0/771.7 | 382.2/619.5/383.7/621.4 | 398.3/805.8/399.8/807.5 | 1.226 (1/8) | 1.250 (0/8) | 1.002 (4/8) | 1.092 (2/8) | 1.276; 1.220 | 1.250, 1.002, 1.093 | 1.278, 0.992, 1.331 |
| cold_64_v1 | 3713.3/6107.8/3715.4/6110.7 | 4669.0/7306.0/4671.5/7308.8 | 4706.5/6993.5/4706.9/6996.1 | 4168.8/8214.6/4170.9/8217.0 | 1.265 (0/8) | 1.150 (1/8) | 0.915 (8/8) | 0.867 (6/8) | 1.136; 1.106 | 1.150, 0.915, 0.867 | 1.294, 1.119, 1.191 |
| cold_64_v2 | 3728.0/4697.0/3730.1/4699.2 | 4620.7/7814.4/4623.4/7763.0 | 4513.3/8258.7/4515.3/8261.7 | 4383.8/5997.2/4386.0/6000.9 | 1.242 (0/8) | 1.143 (1/8) | 0.901 (6/8) | 0.910 (5/8) | 1.142; 1.104 | 1.143, 0.901, 0.911 | 1.252, 0.801, 0.752 |
| warm_16_v1 | 908.2/1348.0/909.7/1349.9 | 1099.1/1579.7/1100.8/1581.6 | 1167.2/1928.0/1169.0/1930.0 | 990.5/1444.9/992.1/1446.5 | 1.144 (0/8) | 1.087 (2/8) | 0.876 (7/8) | 0.842 (6/8) | 1.103; 1.337 | 1.086, 0.876, 0.842 | 1.096, 0.966, 0.755 |
| warm_16_v2 | 851.5/1196.9/853.3/1198.6 | 1152.2/1862.8/1154.0/1866.0 | 998.9/1590.7/1000.6/1592.2 | 1053.7/1550.7/1055.4/1552.6 | 1.312 (0/8) | 1.224 (1/8) | 0.938 (5/8) | 1.021 (4/8) | 1.112; 1.051 | 1.223, 0.938, 1.021 | 1.448, 0.895, 1.026 |
| warm_1_v1 | 97.6/192.4/98.5/193.6 | 110.9/258.3/112.0/259.6 | 116.2/296.8/117.2/298.3 | 106.4/219.2/107.3/220.7 | 1.140 (0/8) | 1.101 (0/8) | 0.980 (7/8) | 0.908 (6/8) | 1.191; 1.162 | 1.101, 0.978, 0.907 | 1.201, 0.927, 0.819 |
| warm_1_v2 | 92.9/162.8/93.7/164.1 | 108.6/255.8/109.4/257.2 | 106.0/255.4/106.9/259.2 | 104.1/204.0/104.9/206.3 | 1.158 (0/8) | 1.132 (0/8) | 1.011 (4/8) | 0.994 (4/8) | 1.083; 1.143 | 1.132, 1.011, 0.994 | 1.236, 0.950, 0.806 |
| warm_4_v1 | 266.8/436.6/267.9/442.0 | 309.6/697.0/310.7/698.7 | 330.4/671.2/331.0/672.7 | 300.2/509.5/301.4/511.0 | 1.179 (2/8) | 1.152 (2/8) | 0.965 (7/8) | 0.858 (6/8) | 1.105; 1.331 | 1.151, 0.965, 0.860 | 1.180, 0.749, 0.707 |
| warm_4_v2 | 261.7/445.5/262.8/446.9 | 324.9/540.2/326.1/541.8 | 306.8/621.2/307.9/623.0 | 310.3/551.8/311.5/553.3 | 1.290 (0/8) | 1.169 (1/8) | 0.940 (5/8) | 0.938 (5/8) | 1.199; 1.213 | 1.169, 0.939, 0.938 | 1.295, 0.940, 0.907 |
| warm_64_v1 | 3590.9/5549.5/3597.5/5552.0 | 4070.5/6057.4/4077.1/6060.0 | 4215.9/5987.3/4218.3/5993.7 | 3929.1/5079.8/3931.1/5084.0 | 1.173 (0/8) | 1.086 (2/8) | 0.967 (6/8) | 0.905 (7/8) | 1.149; 1.172 | 1.086, 0.966, 0.905 | 1.009, 0.826, 0.930 |
| warm_64_v2 | 3493.3/4982.7/3495.6/4984.8 | 4369.8/6093.9/4372.3/6096.8 | 4454.6/5918.2/4457.0/5920.6 | 4278.6/6476.3/4280.8/6479.6 | 1.278 (0/8) | 1.237 (1/8) | 0.951 (6/8) | 0.990 (4/8) | 1.160; 1.146 | 1.237, 0.951, 0.990 | 1.220, 0.837, 1.100 |

### Standalone v1/v2c GETs

Placement 1:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| stand_deferred_v1 | 78.8/200.1/79.6/201.6 | 76.0/221.5/77.1/223.1 | 71.9/168.0/72.7/169.1 | 72.1/161.4/72.9/162.5 | 0.945 (5/8) | 0.915 (6/8) | 1.000 (4/8) | 0.982 (5/8) | 1.106; 1.147 | 0.916, 1.001, 0.983 | 0.807, 0.939, 0.779 |
| stand_deferred_v2 | 76.7/208.7/77.5/223.3 | 74.1/248.2/74.9/249.8 | 72.5/231.6/73.2/233.1 | 74.9/226.0/75.6/227.8 | 0.926 (7/8) | 0.950 (6/8) | 1.010 (3/8) | 1.033 (2/8) | 1.118; 1.192 | 0.949, 1.009, 1.032 | 1.028, 0.935, 1.083 |
| stand_sync_v1 | 73.7/219.6/74.4/220.9 | 69.6/212.2/70.4/213.4 | 73.2/207.6/74.0/209.0 | 68.3/180.9/69.0/182.1 | 0.940 (7/8) | 0.911 (5/8) | 0.972 (5/8) | 0.979 (4/8) | 1.058; 1.098 | 0.912, 0.971, 0.978 | 0.906, 0.954, 0.903 |
| stand_sync_v2 | 67.7/203.7/68.5/207.2 | 66.1/206.7/66.9/207.9 | 66.6/220.2/67.3/221.7 | 65.1/220.5/65.7/221.9 | 0.950 (6/8) | 0.972 (5/8) | 0.992 (5/8) | 1.007 (4/8) | 1.033; 1.132 | 0.972, 0.992, 1.003 | 1.248, 1.153, 0.966 |

Placement 2:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| stand_deferred_v1 | 74.7/199.5/75.4/201.6 | 71.1/174.0/71.8/175.3 | 71.0/151.3/71.6/160.8 | 70.8/169.9/71.5/171.6 | 0.937 (6/8) | 0.941 (7/8) | 0.998 (4/8) | 0.998 (5/8) | 1.188; 1.142 | 0.940, 0.999, 0.998 | 0.901, 0.922, 1.097 |
| stand_deferred_v2 | 76.3/190.1/77.1/191.6 | 70.1/203.2/70.8/204.6 | 70.9/185.2/71.6/186.9 | 69.4/145.1/70.1/146.2 | 0.935 (6/8) | 0.923 (7/8) | 0.998 (4/8) | 0.998 (4/8) | 1.232; 1.141 | 0.922, 0.998, 0.999 | 0.756, 0.742, 1.002 |
| stand_sync_v1 | 71.0/226.8/71.8/260.5 | 67.0/149.0/67.7/150.1 | 67.0/157.4/67.8/158.6 | 66.8/162.1/67.6/163.5 | 0.936 (8/8) | 0.946 (6/8) | 0.983 (5/8) | 0.984 (6/8) | 1.145; 1.115 | 0.947, 0.984, 0.985 | 0.651, 1.075, 0.917 |
| stand_sync_v2 | 66.7/157.0/67.4/158.2 | 63.1/113.0/63.7/113.9 | 62.5/121.4/63.2/127.5 | 64.5/197.3/65.2/198.9 | 0.934 (7/8) | 0.965 (7/8) | 1.012 (3/8) | 1.028 (3/8) | 1.286; 1.198 | 0.965, 1.014, 1.029 | 1.225, 1.623, 1.443 |

### Reply builders

Placement 1:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cap12 | 134.7/275.7/135.5/279.3 | 279.6/571.4/280.8/574.4 | 122.9/276.0/123.7/277.9 | 112.2/235.3/112.9/237.3 | 2.115 (0/8) | 0.832 (8/8) | 0.402 (8/8) | 0.925 (8/8) | 1.057; 1.056 | 0.833, 0.403, 0.924 | 0.956, 0.358, 0.891 |
| fit25 | 107.0/247.0/107.8/249.6 | 105.1/264.3/105.7/267.2 | 103.0/195.6/103.9/197.3 | 104.4/238.4/105.2/240.3 | 0.986 (5/8) | 0.980 (7/8) | 1.005 (4/8) | 1.008 (2/8) | 1.039; 1.044 | 0.981, 1.008, 1.010 | 1.096, 0.994, 1.085 |

Placement 2:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cap12 | 135.2/278.8/135.9/280.2 | 269.2/513.5/270.2/515.1 | 119.8/238.9/120.4/240.2 | 110.9/235.5/111.5/236.9 | 2.007 (0/8) | 0.832 (8/8) | 0.412 (8/8) | 0.950 (7/8) | 1.073; 1.081 | 0.831, 0.413, 0.951 | 0.773, 0.473, 1.082 |
| fit25 | 104.7/214.5/105.4/219.8 | 105.9/224.5/106.6/226.0 | 102.3/206.4/103.1/208.3 | 103.1/213.9/103.8/215.7 | 1.014 (3/8) | 0.993 (5/8) | 0.990 (5/8) | 1.013 (3/8) | 1.057; 1.080 | 0.994, 0.992, 1.014 | 1.332, 1.091, 1.008 |

### Lazy MIB

Placement 1:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| first_numeric | 624.4/995.9/628.7/999.6 | 613.3/890.9/615.4/893.8 | 620.9/1156.2/624.9/1160.2 | 648.2/1101.4/651.2/1104.5 | 0.997 (5/8) | 1.012 (3/8) | 1.060 (3/8) | 1.034 (3/8) | 1.125; 1.281 | 1.011, 1.060, 1.030 | 0.919, 0.869, 0.882 |
| first_prefix | — | — | 5536.4/8810.2/5539.6/8582.6 | 5355.1/7828.6/5356.6/7833.8 | — | — | — | 0.982 (5/8) | —; 1.154 | —, —, 0.982 | —, —, 0.808 |
| open | 3227.1/5301.5/3230.9/5306.3 | 2994.6/5301.9/2997.4/5307.2 | 3024.5/4378.3/3027.4/4382.5 | 3249.5/5337.8/3252.7/5342.6 | 0.960 (4/8) | 1.027 (3/8) | 1.047 (3/8) | 1.097 (1/8) | 1.045; 1.094 | 1.027, 1.045, 1.097 | 1.083, 1.056, 1.162 |
| open_import_enum | 3769.3/5838.4/3771.6/5842.2 | 3759.9/6747.8/3762.5/6751.2 | 3799.3/5348.3/3802.1/5351.1 | 3697.3/6355.3/3699.1/6359.1 | 1.026 (3/8) | 1.000 (4/8) | 0.999 (4/8) | 0.952 (5/8) | 1.218; 1.322 | 1.000, 0.999, 0.952 | 0.998, 0.860, 1.102 |
| open_known_symbol_miss | 3822.6/5967.3/3826.2/5970.8 | 3684.2/5369.9/3688.0/5374.2 | 3661.8/5582.2/3664.1/5586.1 | 3759.2/5608.8/3761.5/5611.7 | 0.926 (5/8) | 0.968 (5/8) | 1.031 (3/8) | 1.010 (3/8) | 1.240; 1.193 | 0.968, 1.031, 1.010 | 1.025, 1.077, 0.966 |
| open_mixed | 4349.4/6811.8/4352.0/6814.8 | 4381.0/7228.2/4383.1/7233.1 | 4637.1/6922.7/4639.6/6927.2 | 4564.5/6929.8/4567.3/6932.4 | 0.991 (4/8) | 1.012 (3/8) | 0.996 (5/8) | 1.011 (3/8) | 1.246; 1.107 | 1.012, 0.996, 1.010 | 0.969, 0.900, 0.875 |
| open_numeric | 3750.2/6538.7/3753.2/6542.5 | 3636.7/6120.3/3639.2/6123.7 | 3626.8/5147.3/3628.3/5150.8 | 3812.9/6403.4/3815.7/6408.7 | 1.002 (4/8) | 0.984 (5/8) | 1.043 (3/8) | 1.054 (2/8) | 1.167; 1.111 | 0.984, 1.043, 1.054 | 0.902, 1.019, 1.209 |
| open_symbol | 3849.8/6442.4/3852.2/6447.1 | 3581.1/5457.4/3584.0/5461.9 | 3669.6/5924.2/3672.2/5927.9 | 3622.8/6696.0/3625.0/6699.5 | 0.937 (5/8) | 0.950 (5/8) | 1.002 (4/8) | 0.998 (4/8) | 1.205; 1.103 | 0.950, 1.002, 0.998 | 1.174, 1.233, 1.175 |
| open_unknown_module | — | — | 8287.8/15022.0/8290.4/15025.4 | 8724.9/13584.7/8725.5/13590.2 | — | — | — | 1.006 (4/8) | —; 1.174 | —, —, 1.006 | —, —, 0.924 |

Placement 2:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| first_numeric | 612.1/975.5/614.1/978.4 | 630.1/954.7/632.8/958.4 | 638.5/971.6/641.2/974.7 | 612.0/898.2/614.8/901.1 | 1.026 (3/8) | 1.038 (3/8) | 0.963 (5/8) | 0.943 (5/8) | 1.382; 1.164 | 1.039, 0.963, 0.943 | 0.942, 0.929, 0.858 |
| first_prefix | — | — | 5134.9/7335.7/5135.1/7339.8 | 5199.1/8807.3/5202.6/8811.6 | — | — | — | 1.019 (2/8) | —; 1.135 | —, —, 1.020 | —, —, 1.276 |
| open | 3025.5/5119.8/3029.3/5124.6 | 3059.5/4827.2/3062.3/4830.4 | 2975.3/4463.6/2979.3/4466.8 | 2958.4/4871.2/2961.2/4875.0 | 1.052 (3/8) | 1.020 (3/8) | 0.970 (7/8) | 1.009 (4/8) | 1.172; 1.247 | 1.020, 0.970, 1.009 | 1.009, 0.846, 0.982 |
| open_import_enum | 3675.0/6064.3/3677.3/6067.8 | 3822.1/7004.5/3824.3/7007.3 | 3752.1/5772.5/3748.4/5774.9 | 3605.6/5876.1/3608.5/5880.1 | 1.024 (2/8) | 0.981 (4/8) | 0.959 (6/8) | 0.971 (5/8) | 1.136; 1.175 | 0.981, 0.959, 0.971 | 1.036, 1.020, 1.029 |
| open_known_symbol_miss | 3551.2/5002.5/3553.2/5005.3 | 3719.8/5729.4/3722.1/5732.6 | 3730.1/5583.2/3733.1/5586.1 | 3567.5/4992.7/3569.9/4995.3 | 1.036 (3/8) | 1.009 (4/8) | 0.987 (4/8) | 0.983 (5/8) | 1.100; 1.494 | 1.009, 0.987, 0.980 | 0.886, 0.993, 1.036 |
| open_mixed | 4482.7/8453.5/4484.7/8457.6 | 4452.3/6294.5/4454.9/6298.5 | 4336.2/7103.3/4338.5/7107.7 | 4347.8/6744.6/4350.2/6748.8 | 0.992 (4/8) | 0.986 (5/8) | 0.998 (5/8) | 0.982 (5/8) | 1.213; 1.169 | 0.988, 0.999, 0.982 | 0.840, 1.017, 1.013 |
| open_numeric | 3538.6/4973.9/3540.6/4976.2 | 3645.2/5183.7/3646.1/5186.4 | 3595.1/5344.0/3597.8/5346.8 | 3641.6/5555.7/3644.3/5558.9 | 1.037 (3/8) | 1.007 (3/8) | 0.974 (5/8) | 1.006 (4/8) | 1.129; 1.127 | 1.007, 0.974, 1.006 | 1.258, 1.037, 1.023 |
| open_symbol | 3570.8/5880.0/3573.1/5882.9 | 3834.2/7167.5/3836.5/7172.1 | 3607.7/6138.2/3610.1/6140.8 | 3532.5/5302.7/3537.8/5308.4 | 1.056 (1/8) | 1.004 (3/8) | 0.933 (8/8) | 0.947 (5/8) | 1.099; 1.177 | 1.005, 0.934, 0.947 | 0.776, 0.642, 0.977 |
| open_unknown_module | — | — | 8551.6/13515.1/8554.8/13518.9 | 7934.7/12525.3/7937.1/12529.0 | — | — | — | 0.930 (6/8) | —; 1.595 | —, —, 0.930 | —, —, 0.833 |

### Valid V1 traps

Placement 1:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| v1history-int-decode | 14.9/41.9/15.4/42.9 | 15.5/28.9/15.9/35.1 | 15.7/40.2/16.2/41.3 | 15.8/32.5/16.3/34.6 | 1.036 (1/8) | 1.064 (1/8) | 1.029 (1/8) | 1.012 (4/8) | 1.055; 1.033 | 1.062, 1.030, 1.009 | 0.841, 1.067, 1.008 |
| v1history-int-encode | 8.5/14.1/9.0/14.9 | 12.0/20.4/12.4/21.0 | 12.3/32.4/12.7/33.4 | 12.2/18.4/12.6/18.9 | 1.395 (0/8) | 1.423 (0/8) | 1.011 (3/8) | 0.998 (4/8) | 1.094; 1.095 | 1.408, 1.017, 1.000 | 1.300, 0.806, 0.753 |
| v1history-int-event | 23.1/87.2/23.8/106.3 | 22.1/37.7/22.6/39.2 | 22.5/67.5/23.1/68.5 | 23.3/60.3/23.8/61.3 | 0.972 (6/8) | 1.013 (3/8) | 1.052 (2/8) | 1.013 (2/8) | 1.152; 1.019 | 1.007, 1.050, 1.011 | 0.661, 2.108, 1.146 |
| v1history-int-listen | 44.1/151.7/44.9/154.8 | 42.9/152.3/43.5/153.6 | 42.6/131.7/43.3/136.6 | 43.5/133.5/44.2/135.3 | 0.969 (7/8) | 0.956 (5/8) | 1.016 (1/8) | 1.008 (3/8) | 1.101; 1.125 | 0.955, 1.016, 1.011 | 0.883, 1.054, 1.088 |
| v1history-int-send | 39.6/173.5/40.2/179.3 | 44.1/173.0/44.7/174.2 | 42.3/145.8/42.9/147.5 | 44.4/179.1/45.1/180.3 | 1.113 (0/8) | 1.126 (2/8) | 1.018 (3/8) | 0.993 (5/8) | 1.165; 1.182 | 1.123, 1.019, 0.994 | 1.030, 0.864, 1.010 |
| v1history-intip-decode | 19.4/104.4/19.9/105.8 | 19.6/50.0/20.2/51.6 | 19.6/43.3/20.1/44.0 | 20.2/36.5/20.7/37.5 | 1.020 (4/8) | 1.034 (1/8) | 1.025 (1/8) | 1.025 (1/8) | 1.035; 1.033 | 1.030, 1.023, 1.023 | 0.384, 0.932, 0.860 |
| v1history-intip-encode | 11.7/26.5/12.1/27.1 | 17.6/39.7/18.0/40.9 | 17.9/34.1/18.4/34.9 | 18.1/28.5/18.5/29.0 | 1.529 (0/8) | 1.571 (0/8) | 1.023 (2/8) | 1.023 (2/8) | 1.138; 1.067 | 1.553, 1.025, 1.024 | 1.294, 0.966, 0.789 |
| v1history-intip-event | 28.6/82.1/29.2/83.5 | 28.2/78.7/28.7/80.7 | 29.0/101.2/29.5/102.5 | 27.9/65.4/28.5/67.2 | 0.985 (5/8) | 0.976 (5/8) | 1.001 (4/8) | 0.984 (4/8) | 1.047; 1.032 | 0.977, 0.999, 0.985 | 0.944, 0.820, 0.701 |
| v1history-intip-listen | 48.9/160.4/49.6/161.6 | 48.2/140.8/48.9/142.0 | 48.2/131.2/48.9/132.7 | 47.8/126.8/48.5/132.0 | 0.988 (5/8) | 0.987 (5/8) | 0.997 (4/8) | 1.008 (4/8) | 1.183; 1.100 | 0.987, 0.997, 1.007 | 0.684, 0.691, 0.871 |
| v1history-intip-send | 44.7/187.2/45.3/188.4 | 53.2/182.5/53.8/187.4 | 52.4/155.5/53.0/156.8 | 51.7/140.4/52.3/141.9 | 1.175 (0/8) | 1.150 (0/8) | 0.982 (4/8) | 0.989 (5/8) | 1.181; 1.082 | 1.148, 0.984, 0.990 | 0.622, 0.710, 0.875 |

Placement 2:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| v1history-int-decode | 14.8/33.0/15.3/33.9 | 15.9/50.9/16.4/52.8 | 15.4/40.9/15.8/42.3 | 15.6/23.2/16.1/24.0 | 1.061 (1/8) | 1.049 (1/8) | 0.976 (5/8) | 1.014 (3/8) | 1.015; 1.059 | 1.048, 0.978, 1.016 | 0.825, 0.512, 0.747 |
| v1history-int-encode | 8.2/11.5/8.6/11.9 | 12.1/23.8/12.5/24.7 | 11.9/19.3/12.3/19.9 | 11.9/17.7/12.3/18.3 | 1.473 (0/8) | 1.459 (0/8) | 1.002 (3/8) | 1.002 (4/8) | 1.036; 1.034 | 1.442, 1.001, 1.005 | 1.628, 0.896, 0.968 |
| v1history-int-event | 21.8/63.2/22.3/64.9 | 22.6/61.1/23.2/73.4 | 22.0/35.5/22.6/37.1 | 22.5/44.5/23.0/45.8 | 1.050 (3/8) | 1.034 (3/8) | 0.997 (5/8) | 1.018 (1/8) | 1.059; 1.021 | 1.037, 0.996, 1.019 | 0.827, 0.953, 1.235 |
| v1history-int-listen | 41.2/122.3/41.8/125.4 | 43.0/121.8/43.7/123.4 | 41.0/92.0/41.7/93.0 | 41.9/93.6/42.6/94.7 | 1.021 (1/8) | 1.014 (3/8) | 0.978 (6/8) | 1.018 (1/8) | 1.084; 1.048 | 1.015, 0.978, 1.021 | 0.845, 0.718, 1.065 |
| v1history-int-send | 37.2/105.6/37.8/106.6 | 43.4/121.3/44.1/122.5 | 42.7/112.3/43.4/113.4 | 43.1/124.7/43.6/125.8 | 1.163 (0/8) | 1.138 (0/8) | 0.971 (5/8) | 1.013 (3/8) | 1.134; 1.118 | 1.137, 0.971, 1.012 | 1.027, 0.980, 1.025 |
| v1history-intip-decode | 18.7/57.9/19.2/58.8 | 19.7/47.1/20.2/53.4 | 19.5/31.4/20.0/33.6 | 19.8/45.9/20.3/46.8 | 1.060 (1/8) | 1.058 (0/8) | 1.004 (4/8) | 1.014 (1/8) | 1.117; 1.061 | 1.059, 1.005, 1.013 | 1.038, 1.031, 1.433 |
| v1history-intip-encode | 11.0/13.5/11.3/14.0 | 17.3/30.3/17.7/31.2 | 17.2/21.3/17.6/21.7 | 18.0/31.0/18.4/32.0 | 1.576 (0/8) | 1.597 (0/8) | 1.018 (2/8) | 1.035 (1/8) | 1.046; 1.053 | 1.579, 1.019, 1.034 | 2.121, 0.963, 1.001 |
| v1history-intip-event | 27.9/68.9/28.4/70.8 | 28.0/68.9/28.5/70.4 | 27.1/39.1/27.6/42.0 | 27.7/63.9/28.3/65.1 | 1.014 (3/8) | 1.019 (3/8) | 0.999 (4/8) | 1.035 (2/8) | 1.195; 1.018 | 1.019, 0.999, 1.034 | 1.013, 0.872, 1.560 |
| v1history-intip-listen | 47.6/144.8/48.2/146.4 | 47.5/145.3/48.2/146.8 | 46.9/101.2/47.5/102.2 | 47.4/98.5/48.1/99.5 | 1.020 (3/8) | 1.006 (4/8) | 0.989 (5/8) | 0.996 (4/8) | 1.108; 1.129 | 1.007, 0.989, 0.996 | 0.702, 0.690, 0.873 |
| v1history-intip-send | 43.3/112.0/43.9/118.5 | 51.3/105.4/52.0/106.3 | 50.9/103.7/51.6/104.6 | 51.6/122.0/52.2/123.1 | 1.197 (0/8) | 1.180 (0/8) | 1.020 (3/8) | 1.014 (2/8) | 1.165; 1.095 | 1.180, 1.019, 1.013 | 0.904, 1.044, 1.062 |
