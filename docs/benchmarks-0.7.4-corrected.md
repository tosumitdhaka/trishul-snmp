# Corrected 0.7.4 installed-wheel audit rerun

**Unreleased 0.7.4, latest corrected comparison.** Published releases remain
0.7.2 and 0.7.3 for this comparison, with 0.7.3 the latest published version.
A fresh parent review after the prior audit found three compatibility blockers;
they were corrected before this new measurement. This report supersedes
the earlier candidate's performance report for current release decisions,
but leaves [the exact prior #114 report](https://github.com/tosumitdhaka/trishul-snmp/blob/efdf42406215b02e1a5f3b827e9d75e77866c64d/docs/benchmarks-0.7.4-final.md)
and its original raw evidence unchanged. That report measured G1, not the
corrected G. The [December 29 study](benchmarks-0.7.4.md), the
[da9eae3 replay](benchmark-release-replay.md), and the
[historical fleet comparisons](benchmarks.md#historical-fleet-comparisons)
also retain their original identities and are not pooled into these results.

## Corrected full-study results and limitations

**Capped GETBULK:** exact same 12 string rows / 476 bytes at a 484-byte cap.
A/B/G wall p50 medians were 122.6/257.2/104.2 µs and 126.7/263.1/107.1 µs;
paired G/B 0.406× and 0.414×, G/A 0.852× and 0.853× (all 12/12 faster
for each contrast), CPU G/B 0.407× and 0.415×. This repeats the work-reduction
direction: B re-encodes prefixes while G reuses bytes. Already-fitting
25 integer rows / 507 bytes took 0.980× and 0.998× B (inside A/A variation
1.077× and 1.069×). Untimed traced peak bytes were 4,682/6,342/4,721 for
capped A/B/G and 3,332/3,309/2,901 fitting, identical in both studies. The
alternate integer-cap response packs 12 rows / 257 bytes in A versus
23 / 469 in B/G, deliberately **untimed** because response work differs.

**MIB:** filtered hits G/B 0.640× and 0.590× (12/12 faster); imported enum
hits 0.839× and 0.730× (11/12). The fixtures are fresh lazy bundles with
warm OS file caches, not a cold-storage or real-vendor dataset. These read
counts exclude the manifest/index and are the same in both placements:

| Query | A | B | G |
|---|---:|---:|---:|
| Filtered hit | 10 | 10 | 1 |
| Hit + imported enum (stale manifest label) | 10 | 10 | 6 |
| Filtered miss | 10 | 10 | 10 |
| Qualified miss | 0 | 0 | 10 |
| Unindexed scalar instance .0 | 1 | 1 | 10 |

Every settled repeat read zero additional files. The same-answer qualified
miss and scalar instance G/B ratios are 1.675×/1.763× and 1.582×/1.528×.
Those earlier releases could leave modules or duplicate candidates unverified;
the extra cost is **not an equivalent-work regression**. An external match
passed directly to the receiving bundle has a similar verification necessity
(see corrective child below). The separate four-wheel MIB probe marks two
stronger-contract A/B cases unsupported. #51 remains open.

**Loopback regression signals:** in these runs, reused-pool G/A wall p50
ratios for 1/4/16/64 endpoints were 1.313/1.280/1.322/1.359 in placement 1
and 1.246/1.313/1.318/1.298 in placement 2 (all 12/12 slower per case).
For 64 endpoints both exceed A/A maxima 1.344/1.126, and B/A itself is
1.311/1.396; G/B is 0.981/0.959. Cold pool16 G/A 1.292/1.270
(12/12 slower, A/A 1.188/1.141) and cold4 1.253/1.222 (11/12 slower,
A/A 1.134/1.115), while their G/B ratios are 1.003/0.972 and
1.019/0.952. These are real adverse observed paired signals against A, not
just a claim of equivalence within noise. Reused standalone16 G/A
1.435/1.123 also exceeds its A/A maxima 1.396/1.095; G/B 1.120/0.979
changes direction. Therefore not all loopback latency differences can
be attributed to the pool. Published B already shows substantial cost
against A, and host contention affects both placements. The earlier
dispatch investigation demonstrated two added peer normalizations per
pooled B request, but timer/future/task/wakeup counts did not increase and
the redundant version peek was present already in A and B. Neither that
work nor these timings establish a single cause or a portable fleet
regression magnitude.

GET1 G/B 1.234/0.965 (CPU 1.289/0.989) reverses between placements.
G/A 1.223/1.164 (all 12/12 slower) sits within the corresponding wall
A/A maxima 1.318/1.323. GET10 G/A 1.111/1.112 (10/12 slower; controls
1.162/1.236) while G/B 1.014/1.011. Whole BULKWALK 200 G/A 1.128/1.017
and G/B 1.037/0.958, with G/B wall p95 1.139/1.077. Cold16 G/B wall
p95 1.217/1.071; reused16 p95 reverses 0.983/1.096. The aggregate
loopback walk is distinct from the isolated traversal-only correction
study below. Among other tails, GET1, standalone1 and colder batches have
mixed directions. Report these adverse values as observed, without a portable
tail-speed or latency-equivalence claim; all measured results nevertheless
passed the checked output fixtures.

### Why the apparent warm-64 slowdown changed versus #114

The earlier G1 study measured **+8.9%** paired warm-pool64 wall p50 versus
0.7.2 in each placement. This corrected study measures **+35.9%/+29.8%**.
The change in the observed gap deserves reporting, not dismissal as a
measurement error. Here are both separately matched studies (µs per whole
64-endpoint batch). B/A, candidate/A, candidate/B and control cells list
wall/CPU paired ratios. A/A is the maximum symmetric drift for its clock.

| Study, placement | A/B/candidate wall p50 | A/B/candidate CPU p50 | B/A wall/CPU | Candidate/A wall/CPU | Candidate/B wall/CPU | A/A max wall/CPU | Release-worker steal |
|---|---:|---:|---:|---:|---:|---:|---:|
| Prior #114, 1 | 6326.7/7313.3/6913.1 | 6328.9/7301.1/6908.6 | 1.166/1.164 | 1.089/1.087 | 0.925/0.926 | 1.258/1.212 | 4.4–11.8% |
| Prior #114, 2 | 6511.6/7298.2/7006.0 | 6517.0/7300.3/6992.0 | 1.125/1.125 | 1.089/1.087 | 0.942/0.941 | 1.093/1.094 | 4.6–13.3% |
| Corrected, 1 | 6263.0/8405.3/8129.9 | 6265.3/8351.3/8126.8 | 1.311/1.306 | 1.359/1.373 | 0.981/0.999 | 1.344/1.340 | 3.6–23.9% |
| Corrected, 2 | 6609.7/9230.5/8499.0 | 6612.6/9232.5/8498.9 | 1.396/1.408 | 1.298/1.309 | 0.959/0.959 | 1.126/1.117 | 4.3–19.4% |

In the earlier run, G1/A wall p50 was lower in 2/6 and 1/6 pairs, whereas
corrected G/A was lower in 0/6 and 0/6 and exceeded both matching wall
and CPU control maxima. The published A/B client wheels are unchanged, yet
B/A shifted from 1.166/1.125 to 1.311/1.396. Both studies have separate host
scheduling/steal conditions and separate fixed responders (each used its
own candidate responder for all clients within that study). Corrected G/B
still has lower paired wall p50 in 4/6 pairs in each placement and ratios
0.981/0.959, versus 0.925/0.942 for G1/B. We cannot subtract these gaps
or divide G1 and corrected G absolute medians to isolate a correction's
cost: that would require a new same-session, same-responder matched G1/G
contrast. The between-run shift is **not attributable to the fixes by these
data**; the larger corrected-G penalty vs A is nonetheless a real, locally
directional finding. The common G0 reference in the isolated four-wheel
probe gives additional context, not a paired G1→G contrast. See results below.

### Common-G0 isolated warm-64 context

Both sets use identical local in-process datagram seams, no fixed live responder or external network I/O, and the same X=G0 wheel. Each ratio is paired within its own study. Parentheses count lower-numerator pairs; A/A and X/X are symmetric wall-p50 maxima. Do not divide prior and corrected ratios to manufacture a direct G1/G contrast.

| Protocol, placement | Prior G1/A | Corrected G/A | Prior G1/B | Corrected G/B | Prior G1/X wall (wins); CPU | Corrected G/X wall (wins); CPU | Prior A/A, X/X | Corrected A/A, X/X |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| v1, 1 | 1.157 (0/8) | 1.115 (2/8) | 0.935 (6/8) | 0.989 (5/8) | 0.938 (7/8); 0.938 (7/8) | 0.916 (6/8); 0.916 (6/8) | 1.261/1.129 | 1.431/1.190 |
| v1, 2 | 1.086 (2/8) | 1.194 (2/8) | 0.967 (6/8) | 1.041 (3/8) | 0.905 (7/8); 0.905 (7/8) | 1.035 (3/8); 1.035 (3/8) | 1.149/1.172 | 1.355/1.303 |
| v2c, 1 | 1.102 (1/8) | 1.161 (1/8) | 0.993 (5/8) | 0.953 (5/8) | 0.962 (5/8); 0.963 (5/8) | 0.944 (6/8); 0.940 (6/8) | 1.145/1.318 | 1.268/1.261 |
| v2c, 2 | 1.237 (1/8) | 1.152 (0/8) | 0.951 (6/8) | 1.018 (4/8) | 0.990 (4/8); 0.990 (4/8) | 0.997 (4/8); 0.997 (4/8) | 1.160/1.146 | 1.093/1.216 |

For corrected warm64 v1, G/X wall 0.916/1.035 changes direction (6/8
and 3/8 faster), versus prior G1/X 0.938/0.905. Corrected v2c
0.944/0.997 (6/8 and 4/8), versus prior 0.962/0.990. G/B reverses
for both versions (v1 0.989/1.041; v2c 0.953/1.018), and the corrected
G/A medians are 1.115/1.194 (v1) and 1.161/1.152 (v2c). These
local four-wheel G0 comparisons do not mirror the large full-loopback
between-run warm64 change; their controls are broad. Aggregate pinned-CPU
steal across quartet measured launches also rose from 9.7–20.3% and
10.5–13.9% in #114 to 17.8–27.8% and 14.9–23.2% here. Neither the
isolated common anchor nor the two full-study aggregates provide a
paired causal G1/G comparison.

Other repeated observations: warm16 v1 G/A 1.115/1.203 (0/8 faster
in each), G/B 1.085/1.081 (2/16 faster total), G/X 0.934/1.022.
The G/B p50 movements lie within the same-build maxima but are
directionally adverse; warm16 v2c G/B 0.894/0.883 and G/X 0.879/0.976
move differently. Cold16 v1 G/A 1.259/1.145 (15/16 slower) but G/B
0.980/1.077 reverses. Warm64 v1 G/B p95 was 1.047/1.236;
cold16 v2c G/X p95 reverses 0.737/1.572. Single standalone local
G/X contrasts are generally small or mixed; for example sync v2c
0.984/0.892 (4/8 and 7/8 faster). The different local fixture and host
behavior, and substantial control variation, forbid extending these
results to fleet or portable tail latency.

### Other isolated quartet cases

The exactly matched capped builder repeats G/A 0.870/0.870 and
G/B 0.408/0.435 (16/16 faster per contrast), G/X 0.905/0.976
(7/8 and 6/8 faster; controls are broader). Fitting G/X 1.025/1.002.
Neither isolated G/X timing nor across-study differences prove a
particular corrective patch's elapsed cost.

The small lazy-MIB fixture's plain opening G/X 1.018/1.108 (4/8
and 2/8 faster), first numeric 1.025/1.016, prefix-descendant first
lookup 1.089/1.007 (1/8 and 2/8 faster; X/X maxima 1.111/1.237),
unknown-module open 0.927/0.990. These changes sit within the matching
control variation; the two stronger-contract A/B comparisons remain
explicitly incomparable. The external-match verification correction
has a separate focused study; it is not a hidden attribution of these
aggregate MIB cases.

### Valid SNMPv1 trap result

Both legal literal-wire fixtures continue to show an inherited encoding cost
against A. For the integer trap (one address field), B/A wall p50 is
1.452/1.459 and corrected G/A 1.417/1.476; for integer+IpAddress (two
address fields), B/A 1.561/1.574 and G/A 1.585/1.615. All 16/16 G/A
paired encodes were slower in each fixture and both placements' G/A
medians exceed both controls. CPU G/A confirms this: 1.399/1.454 and
1.568/1.589. G/B is 0.968/1.009 and 1.020/0.999, respectively, showing
the historical shift remains primarily A→B in these fixtures. G/G0 for
integer encodes is 1.017/1.026 and mixed encodes 1.029/1.019, inside
the relevant same-build variation. F1's correctness guard and its
isolated normal-tuple timings are reported separately.

Public mixed integer+IP notifier send G/A is 1.241/1.315 (15/16 slower,
above both controls in both placements; CPU 1.242/1.312). G/B reverses
0.962/1.055. Integer-only send G/A 1.179/1.195 (all 16 slower, but
broader A/A controls), G/B 0.966/1.026. The strict IPv4 parser introduced
in B demonstrably performs extra work for each address field, plausibly
contributing to encoding/send cost; its isolated elapsed share is not
known. Invalid earlier-accepted spellings must not be used as faster
equivalent work.

Wire decoding is distinct: mixed-trap decode G/A 1.087/1.094 (all 16
slower, above both wall controls in both placements), B/A 1.077/1.079,
G/B 0.989/1.005; integer-only decode G/A 1.100/1.065 (15/16 slower,
one placement's A/A broader). Decoder work does not invoke the strict
IPv4 encoder, so the encoder diagnosis cannot explain decoder timings.
Integer encode G/B p95 reverses 0.649/1.311, and mixed send p95 reverses
0.953/1.358. Public event decode and listener receive are separately
checked; their mixed outcomes do not justify a generic V1 notification
throughput or tail-latency claim. No real V1 notification traffic to
external devices was used in this matrix.

## Corrective compatibility findings (separate matched child studies)

The earlier full study is immutable. Its source was a valid measured snapshot
at the time, but subsequent fresh reviewers found three compatibility blockers.
The corrected candidate restores the original public behavior or stronger
canonical verification; do not attribute its aggregate timing to one correction.

| Correction | Required behavior and cost |
|---|---|
| F1: [Tuple-subclass varbind encoding](benchmark-studies/varbind-tuple-compatibility.md) | The empty-list shortcut now checks the exact built-in tuple type. Iterating a tuple subtype must not call its independent truth or length hook: the old snapshot lost rows or raised. Both published releases and corrected builds retain the bytes. Normal 0/1/25-row Y/X wall p50 1.015/1.017/0.989 and 1.011/1.010/1.002 in the independent child placements; the small empty/single-row cost lies within study controls, not a proof of no cost. No unequal-output subclass timing. |
| F2: [External-match display](benchmark-studies/external-match-display.md) | A structural scalar-instance match passed from another bundle must select the canonical scalar parent without needing a warming query. If unindexed, verify remaining files even when a competing scalar owner was preloaded. A valid indexed scalar reads only its owner; a single-arc root has no scalar parent and needs no reads. Empty-index first display opens 2 modules and nonempty index omitting the parent opens 3 on a fresh corrected bundle (0 opening reads, 0 settled repeats); preloading a competing owner reduces remaining reads to 1 or 2. Earlier wrong display outputs are not equal work and were not timed; eager open in published A/B empty-index fixture is a different contract. Comparable wall Y/X p50 stayed within controls; one CPU p50 settled-symbol exception 1.031x vs 1.022x in placement 1 was not repeated (1.021x vs 1.314x) and indexed-symbol p95 moved adversely in both. #51 remains open: this is verification, not a zero-read negative guarantee or all-case speedup. |
| F3: [Rollback ordered walk bounds](benchmark-studies/walk-bounds.md) | **Original isolated #111 win is not shipped.** Valid public custom security/model response OID tuple subtypes can support strict ordering/equality without non-strict comparisons even when the request root contains plain ints. The upper-bound prototype raised TypeError on real loopback GETNEXT and GETBULK walks; reverting restores prefix test, strict <, and equality check. The corrected traversal costs 1.229x/1.211x BULK25 and 1.139x/1.139x NEXT CPU p50 relative to the still-optimized prior build in two isolated matched studies. Both corrected / published A and B median CPU p50 ratios were within 3.3% of 1.0, not proof of equivalence or an end-to-end speed claim. Existing focused walk tests remain. |

The complete corrected aggregate matrix below is a different measured package,
with corrected G/G0/A/B comparisons. It cannot assess separate compatibility
costs beyond the isolated child probes, and does not reuse prior G1 timings.

## Retained and declined audit changes

The isolated child reports, rather than the aggregate final matrix, support
these work-count and compatibility decisions. Original variant timing does
not become a shipped improvement when a prototype is rejected or reverted.

| Area | Corrected release decision |
|---|---|
| Failure cleanup and release safety | Keep pooled request ID cleanup on local construction failure, retirement of stale socket callbacks, distinct normal/coverage pytest passes, private diagnostics, native Windows regressions and nonpublishing PR package gate. |
| [Community encode](benchmark-studies/community-encode.md) | Keep fewer body and OID payload constructions, with the F1 exact built-in tuple guard protecting subtype iteration. |
| [Request expiry](benchmark-studies/dispatch-expiry.md) | Keep shared callbacks and removal of unread duplicated private slots; resource reductions, not fewer timers/futures/wakeups. |
| [Community decode](benchmark-studies/community-decode.md) | Keep redundant community-only peek removal, immutable all-seven-bit OID path and bounded immutable VarBindList offsets. Mixed-model validation and fallback remain; isolated short-25 decode improved, not general transport. |
| [Responder work](benchmark-studies/responder-work.md) | Keep the bytes-only capped path and reachable repeater state bound. Reject bounded prefix-buffer extra normal-path work and a periodic yield that changes a stateful callback's response. |
| [Walk bounds](benchmark-studies/walk-bounds.md) | Revert #111's measured optimization (F3), keeping original observable ordering/prefix semantics for custom-model response types. Its original speedup must not be counted as shipped. |
| [Notification work](benchmark-studies/notification-work.md) | Keep constant reserved OIDs and earliest-unused payload cursor. Reject early queue-overflow shortcut despite saturation saving because the normal accepted path was repeatedly more expensive. Preserve valid V1 notification behavior and strict IPv4 validation. |
| [Pool fan-out](benchmark-studies/pool-fanout.md) | Reject canonical-peer reuse and same-OID preparation under full guards; reject numeric resolution cap with repeated above-cap rescan penalty. Do not imply no regression or that these prototypes were shipped. |
| [Standalone lifecycle](benchmark-studies/standalone-lifecycle.md) | Reject literal resolver and early route ordering for compatibility; classification fast path does not pass normal-public-path performance guard. |
| [Responder table](benchmark-studies/responder-table.md) | Reject warm append and bisect deletion for numeric subclass semantics, parent-presence index for memory cost, and cursor for compatibility/weak measured benefit. |
| [Lazy MIB](benchmark-studies/lazy-mib-trie.md) | Reject deferred reverse trie for large-catalog first-use guard. No complete immutable catalog proof. F2 strengthens external-match parent verification; #51 remains open. |

All listed timing studies are synthetic and local; the full corrected benchmark
does not time every optimization-specific fixture or guarantee general tail
latency, cross-platform performance, network fleet throughput or exact
equivalence.

## Exact inputs and method

A/B are byte-identical offline rebuilds of the two published releases, not
source-only or developer installations. X (G0) and G are **unreleased 0.7.4**
at distinct exact commits. For clarity the prior #114 report's frozen candidate
is called G1 in this report; G now means corrected G, and all tables below
come from the corrected study only. Full three-release replay uses C=G and
quartet replay uses Y=G, X=G0. The measured corrected local G was
e16cd7e4ee9a64efc2bf028bb813e051fef13dd6, whole source tree
b1b456bc1896355426cb3059143fbfbd7ed32d2f and package tree
80de7d9cfd0201d1d54023d5801355dc28b02d8e. Hosted commit
80269005c0add48d8c739b561d33c900a590ae99 has the identical full tree; it
is the corresponding hosted source, not the commit actually measured. Through
#119, the version and README used to build the measured wheel were unchanged.
The later README correction changes the package description and distribution
hashes, not the 53 files under `trishul_snmp/` or the 0.7.4 version. The wheel
hashes below identify the timed builds, not the later documentation rebuild.

The prior measured local G1 was 0070d0255c078f98436dff7b3dc4dfdda35d8b19, wheel SHA-256 aa7e1fe0d1a0ab839ba0b4c7a00daa03867f791fcf416eccf3d280599db58b95.

| Arm | Exact measured commit | Wheel SHA-256 | Installed package SHA-256 |
|---|---|---|---|
| A (0.7.2) | `2402b901b3899a38f10c09fd8d7163423e63ee30` | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` | `858b2c8121cdebebb2891a1e5e272f14557760851029f38f23cb9e40b564ead5` |
| B (0.7.3) | `6458689a3c2ac7f6f902d695d03af66d651ec919` | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` | `5ae2d5a71983bc47598d5bef3a3daf983af3c5f868b7946ebda2e073f89498ae` |
| X/G0 (0.7.4) | `6f0e59bdebe35f13de05bd8677ca0b6484ffb721` | `c0e71d2cfdc8c1a5f41145ed20918bb63ad01f5da3b47f70523dc20e1f0315f0` | `ba2545c1840a16f05b273ff06a76a6bb7e23ac61b888604f63fd9960e01270a7` |
| Y/G (0.7.4) | `e16cd7e4ee9a64efc2bf028bb813e051fef13dd6` | `628ed2465a56ee570bba9c1e961d25b78cf2fc0b59e9a9cf35ee40704d47f2b5` | `41690c06f725f3f12ba2e893ab3d8a2a31137b3491a5b2d9af297dccf0cedd31` |

Exactly the same workload matrix, probe source and drivers as the prior study
were run again in a separate archive. No new timing was substituted into the
historical report. Both full runs used CPython 3.12.16, Hatchling 1.33.0,
pip 26.3.1, Linux 6.18.64 x86-64 on an AMD EPYC 7763 VM. Placement 1 pinned the
client to logical CPU 4 and the fixed G responder to CPU 6; placement 2 swapped
them. The responder is the corrected G package for every arm within these new
full runs, not the previous G1 responder. One VM, two placements: physical
topology and cgroup quota/throttle counters were unavailable. The responder binds
only to 64 distinct IPv4 loopback endpoints. Four alternating A/A control pairs,
then six balanced A/B/G release triplets; one fresh client at a time. Each release
occurs twice in each triplet position. Every sample checks complete expected
ordered typed results, builder byte identity on comparable cases, or the
expected MIB result. Unequal integer packing is intentionally untimed.

The five separate four-wheel probes are the [same frozen source snapshots](benchmark-studies/final-probes/)
as the earlier study. Four A/A and four X/X pairs bracket eight balanced
four-wheel blocks per probe. Pin CPU 4, then CPU 6, reversing probe order in
the second placement. Per measured worker: pool (16 cases), standalone (4)
and MIB (9) use 50 samples per supported case; builder (2) and valid V1 trap
(10) use 100. Each proof is checked before timings and after each action.
Pooled and standalone fixtures use local in-process datagram seams, not fleet
traffic. MIB probe has eight scalar modules ×64 OIDs and one type module;
unknown-module and prefix-descendant cases are unsupported on A/B and do not
get substituted ratios. Valid V1 trap literal packet oracles check integer and
mixed integer/IpAddress forms, wire encode/decode and actual public notifier
send and listener receive at local seams. No external devices.

Both full strict replays passed: 31,392 controls plus 70,632 release actions per placement. Both sets of five quartet replays (ten total) reproduced their summaries byte-for-byte. Each quartet placement adds 124,800 timed results (38,400 pool, 9,600 standalone, 9,600 builders, 19,200 MIB, 48,000 V1), for **453,648 checked timed results**: 204,048 full and 249,600 isolated, with zero timed failures/timeouts. Cross-study verification matched the four exact commit/wheel/package identities and all input probe hashes across all ten quartets, and the A/B/G wheels against both full studies. Full release workers' pinned-client steal ranged 3.6–23.9% and 4.3–19.4%; measured quartet launch aggregate pinned-CPU steal ranged 17.8–27.8% and 14.9–23.2%. Short scheduler snapshots have coarse tick granularity. These are descriptive host conditions, not a way to adjust the elapsed times into a portable claim.

Cost cells are medians of within-launch quantiles: wall p50, wall nearest-rank
p95, process CPU p50 and CPU p95 (µs per action, whole batch for fan-out).
Ratios are medians of **within-block** matched ratios; do not divide aggregate
medians. Parenthesized counts indicate lower numerator cost. A/A and X/X
are the largest symmetric paired same-build drift, not significance intervals,
portable latency or equivalence thresholds. Full client CPU excludes the
responder and sleeping/waiting; isolated CPU includes the whole local action.
Cross-study G1 vs G may use different responder and host timing/noise; do not
divide those unpaired aggregates as if causal. The linked isolated corrective
studies provide the proper before/after identity-controlled contrasts. No
general hardware, fleet, cross-platform, authenticated/encrypted throughput or
release-wide speedup is established. Historical README 4.6× and docs 9.19×
were different older comparison runs and are not reproduced here.

## Reproduce or replay

Use the [three-release collector/replay guide](benchmark-release-replay.md)
with the corrected G checkout replacing the historical C source. Use the
[four-wheel guide](benchmark-quartet.md) with A/B actual published wheels,
X=6f0e59bdebe35f13de05bd8677ca0b6484ffb721 and corrected G for Y. The
[earlier study's exact plain-source probes](benchmark-studies/final-probes/)
are retained unchanged. Use 50 samples for pool, standalone and MIB or 100
for responder and V1 trap; perform both placements and reverse probe order.
A new checkout's commit hash may differ if using the equivalent hosted tree;
record its own exact run identity rather than relabeling the old archive.
Use the strict replay with each exact probe (the inert .py.txt suffix is not
an application module). All original raw archives and checksums are retained
privately; source hashes and human-readable aggregates below make the
method inspectable without committing raw samples.

| Probe | Exact source SHA-256 | Samples per timed worker/case |
|---|---|---:|
| [mib](benchmark-studies/final-probes/mib.py.txt) | `e0d9031d52fb5d79f413d9a5c9bd5ca068eddd3c47ac991058914df33f477be3` | 50 |
| [pool](benchmark-studies/final-probes/pool.py.txt) | `0e3555524d1c370ee0b5aa4f142ae154ba83bfd977e13973a60f31651fd949c3` | 50 |
| [responder](benchmark-studies/final-probes/responder.py.txt) | `f11b26056da5444d81a4c48badc2eb56d39bad3ad412d5f1cdf85e5ba886f020` | 100 |
| [standalone](benchmark-studies/final-probes/standalone.py.txt) | `9a862dfb7ca7aa61527767e653e0b1c7211fbdd01fb5f187f7e28ae464e1026a` | 50 |
| [v1trap](benchmark-studies/final-probes/v1trap.py.txt) | `d3efe8561406475c1342c1d9a8c05e81c04acbcf8b8533e395d535f2ba7e603d` | 100 |

Exact driver digests: `benchmark_quartet.py` SHA-256 `aca1062c2df721a504292d3730ce8fb8a503f60b54945b37d65dd7835e7c33d4`, `benchmark_release_pair.py` SHA-256 `01fb726ff0e4ce290a10b55bfbbee1fcbdeeae0e6e09b271c52780bce5b58d58`, `replay_release_study.py` SHA-256 `56a9b2d2789758ab8a920ac099aa6f9c6db26c57c5900dcb8d29c921297c05b4`.

## Full three-wheel studies

Each cost cell lists wall p50 / wall p95 / client CPU p50 / client CPU p95 in microseconds per operation (whole batch for fan-out). Ratio cells are paired wall p50 medians, with the number of blocks where the numerator was faster. A/A is the maximum of the four symmetric wall-p50 control ratios. X/G0 is not a full-study arm. * marks the same checked answer but a stronger candidate verification contract: the work is not equivalent.

### Placement 1

| Case | A | B | G | B/A | G/A | G/B | A/A max | G/A, G/B CPU p50 | G/A, G/B wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Capped builder (476 B) | 122.6/241.0/123.1/242.4 | 257.2/475.0/258.0/476.9 | 104.2/180.7/104.7/180.9 | 2.101 (0/6) | 0.852 (6/6) | 0.406 (6/6) | 1.033 | 0.852, 0.407 | 0.841, 0.366 |
| Fitting builder (507 B) | 95.9/170.5/96.5/171.6 | 95.9/202.9/96.5/205.0 | 93.0/167.6/93.5/169.0 | 1.004 (2/6) | 0.967 (6/6) | 0.980 (6/6) | 1.077 | 0.966, 0.980 | 1.049, 0.882 |
| Filtered MIB hit | 725.8/1288.8/727.6/1290.6 | 772.4/1070.4/774.0/1072.2 | 502.5/952.9/504.0/954.6 | 1.064 (1/6) | 0.700 (6/6) | 0.640 (6/6) | 1.188 | 0.700, 0.641 | 0.784, 0.815 |
| Hit + imported enum | 753.6/1087.7/755.4/1089.6 | 771.5/1339.9/773.0/1342.3 | 654.6/1027.5/657.1/1029.2 | 1.033 (2/6) | 0.905 (5/6) | 0.839 (5/6) | 1.282 | 0.906, 0.840 | 1.000, 0.728 |
| Filtered MIB miss | 732.1/1181.9/731.6/1184.3 | 748.3/1290.9/750.0/1292.6 | 750.7/1065.7/752.4/1067.7 | 1.022 (2/6) | 1.036 (2/6) | 1.024 (2/6) | 1.193 | 1.039, 1.024 | 1.036, 0.820 |
| Qualified MIB miss* | 423.1/555.3/424.9/556.8 | 456.0/894.6/457.5/896.6 | 763.6/1162.7/765.2/1164.5 | 1.078 (1/6) | 1.748 (0/6) | 1.675 (0/6) | 1.114 | 1.744, 1.673 | 1.964, 1.519 |
| Scalar instance .0* | 490.2/709.9/491.6/711.8 | 502.2/895.6/503.8/897.4 | 751.3/1159.1/752.8/1160.9 | 1.037 (2/6) | 1.561 (0/6) | 1.582 (0/6) | 1.064 | 1.555, 1.581 | 1.642, 1.605 |
| GET 1 | 226.2/289.1/142.0/183.5 | 217.5/357.7/132.5/227.1 | 268.4/342.6/169.1/229.4 | 0.986 (3/6) | 1.223 (0/6) | 1.234 (1/6) | 1.318 | 1.246, 1.289 | 1.313, 0.952 |
| GET 10 | 441.3/639.4/235.3/405.8 | 494.6/657.2/263.6/396.7 | 494.4/619.4/254.1/360.3 | 1.087 (1/6) | 1.111 (0/6) | 1.014 (3/6) | 1.162 | 1.105, 0.993 | 0.969, 0.869 |
| GETBULK R25 | 528.4/781.9/288.7/471.9 | 571.8/884.0/317.9/523.9 | 558.0/747.8/314.8/461.3 | 1.052 (1/6) | 1.035 (1/6) | 0.984 (4/6) | 1.056 | 1.054, 0.995 | 0.891, 0.909 |
| BULKWALK 200 | 4600.6/6561.1/2581.9/3873.9 | 5047.8/7162.3/2838.4/4354.4 | 5321.9/7324.1/3051.0/4366.9 | 1.091 (1/6) | 1.128 (0/6) | 1.037 (3/6) | 1.118 | 1.164, 1.041 | 1.255, 1.139 |
| Reused pool, 1 | 261.9/361.9/177.9/241.5 | 359.9/560.5/225.4/371.6 | 352.9/584.8/221.1/408.5 | 1.377 (0/6) | 1.313 (0/6) | 0.984 (3/6) | 1.395 | 1.269, 0.986 | 1.612, 1.109 |
| Reused pool, 4 | 540.2/653.7/541.7/654.3 | 691.0/911.8/692.6/852.1 | 684.6/866.6/684.9/860.8 | 1.309 (0/6) | 1.280 (0/6) | 0.984 (4/6) | 1.513 | 1.280, 0.979 | 1.353, 0.989 |
| Reused pool, 16 | 1690.7/2000.2/1692.7/1964.3 | 2256.3/2965.5/2255.6/2967.4 | 2201.5/2703.1/2198.0/2680.0 | 1.330 (0/6) | 1.322 (0/6) | 1.036 (3/6) | 1.329 | 1.319, 1.037 | 1.327, 0.983 |
| Reused pool, 64 | 6263.0/7002.7/6265.3/7007.0 | 8405.3/11352.6/8351.3/10624.7 | 8129.9/10643.0/8126.8/9975.0 | 1.311 (0/6) | 1.359 (0/6) | 0.981 (4/6) | 1.344 | 1.373, 0.999 | 1.564, 0.937 |
| New pool, 1 | 409.2/678.5/298.2/528.8 | 495.1/630.9/361.4/502.7 | 506.7/783.1/357.4/599.8 | 1.220 (0/6) | 1.216 (0/6) | 1.005 (2/6) | 1.080 | 1.216, 1.017 | 1.081, 1.180 |
| New pool, 4 | 673.1/836.9/672.1/809.5 | 826.9/1075.0/827.6/1034.7 | 835.2/1247.8/836.8/1078.5 | 1.221 (0/6) | 1.253 (0/6) | 1.019 (3/6) | 1.134 | 1.255, 1.013 | 1.244, 1.106 |
| New pool, 16 | 1833.3/2027.0/1835.5/2020.4 | 2408.3/3097.8/2406.5/3099.1 | 2300.2/3669.5/2294.9/3605.0 | 1.311 (0/6) | 1.292 (0/6) | 1.003 (3/6) | 1.188 | 1.287, 0.995 | 1.468, 1.217 |
| New pool, 64 | 6649.6/7369.5/6652.4/7287.2 | 8803.7/11590.2/8800.8/11587.7 | 8382.3/11849.9/8372.5/11852.9 | 1.335 (1/6) | 1.322 (0/6) | 0.963 (4/6) | 1.377 | 1.322, 0.963 | 1.621, 1.061 |
| Reused managers, 1 | 266.7/384.6/175.7/284.3 | 328.8/387.4/211.2/272.0 | 330.5/571.3/206.6/354.9 | 1.236 (0/6) | 1.237 (0/6) | 1.006 (2/6) | 1.259 | 1.185, 0.977 | 1.317, 1.256 |
| Reused managers, 4 | 522.6/630.6/524.3/597.3 | 615.0/839.7/607.4/809.9 | 623.4/735.8/624.0/746.6 | 1.179 (0/6) | 1.222 (0/6) | 1.035 (2/6) | 1.399 | 1.208, 1.040 | 1.129, 0.854 |
| Reused managers, 16 | 1192.1/1908.7/1140.6/1711.6 | 1754.4/2084.6/1740.7/2062.0 | 1736.1/2021.0/1733.2/1995.4 | 1.485 (2/6) | 1.435 (0/6) | 1.120 (2/6) | 1.396 | 1.494, 1.116 | 1.044, 0.980 |
| Reused managers, 64 | 4912.2/6863.7/4901.3/6520.6 | 6565.8/9554.1/6565.1/9549.9 | 6770.3/8173.5/6749.7/8118.7 | 1.346 (0/6) | 1.374 (0/6) | 1.031 (1/6) | 1.415 | 1.372, 1.028 | 1.200, 0.846 |

### Placement 2

| Case | A | B | G | B/A | G/A | G/B | A/A max | G/A, G/B CPU p50 | G/A, G/B wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Capped builder (476 B) | 126.7/279.8/127.4/281.1 | 263.1/510.5/263.9/512.1 | 107.1/228.3/107.7/231.2 | 2.060 (0/6) | 0.853 (6/6) | 0.414 (6/6) | 1.145 | 0.854, 0.415 | 0.973, 0.495 |
| Fitting builder (507 B) | 95.2/179.9/95.8/181.3 | 94.7/220.3/95.2/224.7 | 94.5/198.0/95.0/199.4 | 0.995 (5/6) | 0.995 (4/6) | 0.998 (3/6) | 1.069 | 0.995, 0.998 | 1.118, 0.850 |
| Filtered MIB hit | 744.8/1592.6/746.3/1594.3 | 905.3/1591.6/907.1/1593.6 | 512.4/1074.3/514.5/1076.5 | 1.192 (1/6) | 0.696 (6/6) | 0.590 (6/6) | 1.314 | 0.697, 0.590 | 0.644, 0.488 |
| Hit + imported enum | 836.1/1516.2/838.0/1518.0 | 956.4/1566.5/958.5/1568.5 | 724.5/1251.6/728.7/1254.1 | 1.167 (1/6) | 0.894 (5/6) | 0.730 (6/6) | 1.159 | 0.895, 0.731 | 0.905, 0.709 |
| Filtered MIB miss | 818.0/1341.0/819.7/1343.1 | 897.9/1494.2/899.6/1488.2 | 834.3/1444.0/836.1/1445.7 | 1.191 (1/6) | 1.057 (2/6) | 0.918 (6/6) | 1.102 | 1.057, 0.919 | 1.048, 0.947 |
| Qualified MIB miss* | 545.3/1002.6/547.0/1004.7 | 460.7/861.3/462.1/863.9 | 845.4/1351.4/847.1/1353.1 | 0.897 (4/6) | 1.644 (0/6) | 1.763 (0/6) | 1.153 | 1.642, 1.765 | 1.286, 1.927 |
| Scalar instance .0* | 602.3/1102.9/603.5/1104.6 | 547.3/927.5/549.1/935.9 | 796.4/1161.9/798.1/1164.2 | 1.015 (3/6) | 1.505 (0/6) | 1.528 (0/6) | 1.100 | 1.506, 1.524 | 1.044, 1.242 |
| GET 1 | 229.8/292.2/142.7/191.3 | 281.4/334.9/174.7/222.5 | 268.2/398.8/168.3/253.3 | 1.179 (0/6) | 1.164 (0/6) | 0.965 (4/6) | 1.323 | 1.160, 0.989 | 1.374, 1.177 |
| GET 10 | 469.9/920.0/240.6/494.6 | 524.0/1006.5/281.9/653.3 | 517.1/969.2/285.8/575.5 | 1.096 (0/6) | 1.112 (2/6) | 1.011 (2/6) | 1.236 | 1.149, 1.024 | 1.143, 0.928 |
| GETBULK R25 | 533.9/936.2/291.9/479.3 | 659.4/1424.9/362.0/810.8 | 570.0/831.2/309.6/512.7 | 1.172 (1/6) | 1.061 (2/6) | 0.913 (5/6) | 1.297 | 1.038, 0.920 | 0.984, 0.649 |
| BULKWALK 200 | 5013.3/7598.7/2831.8/4310.4 | 5475.1/8625.8/3138.7/4981.9 | 5105.1/8083.8/2862.5/4723.0 | 1.125 (1/6) | 1.017 (3/6) | 0.958 (4/6) | 1.195 | 1.031, 0.914 | 1.125, 1.077 |
| Reused pool, 1 | 286.3/421.6/185.0/263.2 | 356.2/597.3/225.8/406.1 | 353.1/544.0/221.4/371.8 | 1.278 (0/6) | 1.246 (0/6) | 0.983 (4/6) | 1.166 | 1.177, 0.963 | 1.233, 0.893 |
| Reused pool, 4 | 540.7/714.0/542.5/654.0 | 712.6/1040.8/714.6/1024.4 | 706.1/1227.1/706.4/1204.5 | 1.325 (0/6) | 1.313 (0/6) | 0.974 (4/6) | 1.821 | 1.324, 0.974 | 1.606, 1.031 |
| Reused pool, 16 | 1691.5/2221.9/1693.3/2223.7 | 2235.5/2670.3/2237.3/2672.4 | 2290.5/3098.4/2292.6/3100.8 | 1.327 (0/6) | 1.318 (0/6) | 0.970 (4/6) | 1.100 | 1.318, 0.970 | 1.411, 1.096 |
| Reused pool, 64 | 6609.7/8991.4/6612.6/8994.7 | 9230.5/14960.0/9232.5/14963.1 | 8499.0/12302.0/8498.9/11780.9 | 1.396 (0/6) | 1.298 (0/6) | 0.959 (4/6) | 1.126 | 1.309, 0.959 | 1.490, 0.912 |
| New pool, 1 | 446.1/760.1/323.1/580.6 | 532.2/930.8/388.2/701.0 | 519.6/828.2/372.9/635.7 | 1.190 (0/6) | 1.189 (0/6) | 1.013 (2/6) | 1.356 | 1.221, 1.011 | 1.056, 0.800 |
| New pool, 4 | 680.7/911.2/674.5/857.7 | 845.8/1429.2/837.8/1248.0 | 848.0/1229.3/846.2/1185.9 | 1.194 (0/6) | 1.222 (1/6) | 0.952 (5/6) | 1.115 | 1.264, 0.963 | 1.200, 0.919 |
| New pool, 16 | 1837.3/2196.6/1839.0/2038.0 | 2501.9/3313.7/2503.6/3316.0 | 2390.1/3054.5/2392.0/3056.8 | 1.331 (0/6) | 1.270 (0/6) | 0.972 (5/6) | 1.141 | 1.272, 0.970 | 1.498, 1.071 |
| New pool, 64 | 7055.8/10441.2/7007.0/9962.9 | 9194.2/12959.7/9201.5/12480.5 | 8716.5/13707.4/8719.9/13710.8 | 1.269 (0/6) | 1.305 (1/6) | 0.937 (4/6) | 1.730 | 1.318, 0.937 | 1.323, 1.011 |
| Reused managers, 1 | 273.8/403.9/177.5/271.6 | 349.8/562.4/213.8/346.5 | 338.4/464.3/210.8/354.2 | 1.218 (1/6) | 1.108 (2/6) | 0.944 (4/6) | 1.476 | 1.052, 0.970 | 1.084, 0.854 |
| Reused managers, 4 | 526.1/598.5/527.4/595.6 | 632.5/830.9/633.7/823.2 | 621.7/804.2/622.8/779.8 | 1.194 (0/6) | 1.168 (1/6) | 0.947 (5/6) | 1.492 | 1.168, 0.947 | 1.266, 0.963 |
| Reused managers, 16 | 1594.8/1961.8/1591.9/1946.8 | 1825.7/2540.0/1823.3/2343.7 | 1840.5/3081.0/1843.6/3011.8 | 1.174 (1/6) | 1.123 (1/6) | 0.979 (4/6) | 1.095 | 1.140, 0.999 | 1.361, 1.000 |
| Reused managers, 64 | 5741.8/6861.5/5744.1/6864.5 | 6617.5/10297.0/6607.4/10299.2 | 6487.9/7938.2/6485.6/7942.2 | 1.157 (0/6) | 1.183 (1/6) | 0.974 (4/6) | 1.269 | 1.184, 0.977 | 1.185, 0.877 |

## Four-wheel studies, isolated fixtures

Each cost cell lists wall p50 / wall p95 / process CPU p50 / process CPU p95 (µs). Paired wall-p50 ratios include the number of faster numerator blocks out of eight. A/A and X/X are observed maxima of four control pairs each. The two MIB cases marked unsupported on A/B do not receive substitute ratios. No aggregation across placements.

### Pooled v1/v2c GETs

Placement 1:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cold_16_v1 | 1110.6/2418.1/1112.8/2420.1 | 1409.4/2899.3/1413.5/2901.6 | 1347.7/3129.1/1349.4/3130.8 | 1417.1/2274.6/1419.1/2276.2 | 1.224 (0/8) | 1.259 (1/8) | 0.980 (4/8) | 1.026 (4/8) | 1.728; 1.108 | 1.259, 0.980, 1.026 | 1.165, 0.764, 0.791 |
| cold_16_v2 | 1209.1/2104.9/1211.2/2106.8 | 1360.7/2707.9/1362.6/2710.1 | 1419.2/3727.0/1421.2/3731.0 | 1273.9/3045.9/1276.0/3048.9 | 1.087 (1/8) | 1.070 (3/8) | 0.935 (6/8) | 0.866 (7/8) | 1.653; 1.199 | 1.071, 0.935, 0.867 | 1.420, 1.259, 0.737 |
| cold_1_v1 | 149.2/379.3/150.5/380.9 | 177.9/380.4/179.2/382.4 | 201.3/580.7/204.0/582.4 | 161.6/314.6/162.8/316.1 | 1.203 (0/8) | 1.023 (3/8) | 0.873 (6/8) | 0.788 (7/8) | 1.249; 1.369 | 1.023, 0.873, 0.783 | 0.762, 0.843, 0.575 |
| cold_1_v2 | 154.5/388.5/155.6/390.0 | 156.3/379.1/157.6/381.0 | 171.9/405.1/173.3/406.6 | 174.7/473.9/175.9/476.0 | 1.066 (2/8) | 1.164 (2/8) | 1.116 (2/8) | 0.976 (5/8) | 1.204; 1.268 | 1.163, 1.108, 0.969 | 1.206, 1.344, 1.254 |
| cold_4_v1 | 363.2/797.6/367.2/794.0 | 403.2/864.9/404.6/866.6 | 425.8/898.6/427.3/900.7 | 452.5/1153.4/454.3/1156.2 | 1.167 (2/8) | 1.122 (3/8) | 0.958 (5/8) | 0.933 (5/8) | 1.430; 1.130 | 1.122, 0.961, 0.933 | 1.279, 1.570, 1.099 |
| cold_4_v2 | 359.0/746.9/360.4/748.4 | 449.1/1163.1/451.2/1165.3 | 458.2/894.7/457.1/896.2 | 404.3/1061.6/405.9/1074.7 | 1.233 (1/8) | 1.118 (2/8) | 0.927 (5/8) | 0.986 (4/8) | 1.468; 1.567 | 1.118, 0.927, 0.986 | 1.385, 0.982, 0.873 |
| cold_64_v1 | 4938.1/9397.6/4940.7/9400.6 | 6026.8/11912.1/6029.5/11916.1 | 5477.0/10457.6/5480.2/10460.2 | 4996.9/9637.5/4999.2/9639.6 | 1.137 (2/8) | 1.105 (2/8) | 0.921 (6/8) | 0.919 (5/8) | 1.334; 1.284 | 1.105, 0.921, 0.919 | 0.832, 0.710, 0.948 |
| cold_64_v2 | 4910.5/8264.8/4913.2/8267.5 | 5486.3/9192.3/5488.8/9195.7 | 5611.9/10149.8/5614.7/10154.6 | 4748.2/9866.3/4751.2/9870.5 | 1.106 (2/8) | 1.166 (3/8) | 0.963 (6/8) | 0.906 (6/8) | 1.680; 1.253 | 1.166, 0.963, 0.906 | 1.427, 1.176, 1.121 |
| warm_16_v1 | 1045.4/2214.1/1047.2/2216.4 | 1083.1/2100.8/1084.8/2102.9 | 1304.8/2149.4/1306.6/2151.6 | 1215.6/2108.8/1217.3/2111.2 | 1.103 (3/8) | 1.115 (0/8) | 1.085 (2/8) | 0.934 (6/8) | 1.264; 1.601 | 1.114, 1.081, 0.937 | 0.718, 1.015, 0.997 |
| warm_16_v2 | 980.2/1644.9/981.9/1647.0 | 1259.7/2568.7/1261.8/2570.8 | 1266.0/2182.2/1267.7/2184.4 | 1154.7/1794.4/1156.5/1796.2 | 1.211 (1/8) | 1.119 (3/8) | 0.894 (7/8) | 0.879 (7/8) | 1.229; 1.233 | 1.116, 0.894, 0.879 | 1.214, 0.795, 0.807 |
| warm_1_v1 | 110.3/329.4/111.1/331.3 | 113.0/315.3/114.1/316.7 | 133.3/369.7/134.3/383.3 | 116.1/322.5/117.1/324.0 | 1.080 (3/8) | 1.062 (1/8) | 0.983 (4/8) | 0.936 (7/8) | 1.487; 1.182 | 1.060, 0.981, 0.944 | 0.818, 0.985, 0.728 |
| warm_1_v2 | 110.0/387.7/110.9/389.8 | 118.4/330.7/119.3/332.2 | 114.4/337.5/115.3/339.1 | 114.0/315.7/114.8/317.3 | 1.138 (3/8) | 1.095 (4/8) | 0.958 (5/8) | 0.968 (5/8) | 1.329; 1.193 | 1.095, 0.959, 0.967 | 1.144, 1.051, 1.019 |
| warm_4_v1 | 291.5/978.4/292.7/980.4 | 337.7/722.1/339.1/724.1 | 381.2/773.3/382.7/775.3 | 329.9/800.4/331.2/801.9 | 1.110 (3/8) | 1.105 (1/8) | 1.011 (4/8) | 0.870 (7/8) | 1.729; 1.586 | 1.105, 1.008, 0.870 | 0.936, 1.437, 0.997 |
| warm_4_v2 | 311.4/1198.0/312.7/1200.3 | 374.8/923.2/376.3/925.3 | 349.0/736.7/350.4/738.7 | 326.1/706.3/329.0/687.8 | 1.262 (1/8) | 1.064 (2/8) | 0.847 (7/8) | 0.924 (6/8) | 1.447; 1.557 | 1.064, 0.842, 0.925 | 0.998, 1.088, 0.959 |
| warm_64_v1 | 4045.8/6678.9/4049.4/6682.9 | 4542.7/6197.6/4546.1/6199.9 | 5001.6/7782.2/5003.8/7784.4 | 4557.7/7116.0/4560.0/7118.6 | 1.188 (1/8) | 1.115 (2/8) | 0.989 (5/8) | 0.916 (6/8) | 1.431; 1.190 | 1.114, 0.989, 0.916 | 1.068, 1.047, 0.912 |
| warm_64_v2 | 4006.7/6483.9/4009.3/6486.2 | 4771.9/6841.5/4774.2/6844.3 | 4730.5/8875.1/4750.1/8873.6 | 4414.1/6719.3/4416.1/6721.5 | 1.240 (0/8) | 1.161 (1/8) | 0.953 (5/8) | 0.944 (6/8) | 1.268; 1.261 | 1.163, 0.953, 0.940 | 1.163, 0.920, 0.756 |

Placement 2:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cold_16_v1 | 1050.3/2388.1/1052.4/2390.3 | 1147.9/1682.1/1149.6/1683.9 | 1193.8/2615.2/1195.6/2617.2 | 1237.5/1910.8/1239.5/1849.0 | 1.111 (1/8) | 1.145 (0/8) | 1.077 (3/8) | 1.030 (4/8) | 1.293; 1.588 | 1.145, 1.077, 1.030 | 0.956, 0.998, 0.788 |
| cold_16_v2 | 1172.0/2618.2/1174.3/2620.0 | 1177.5/2303.7/1182.6/2306.4 | 1326.9/2212.4/1329.0/2214.6 | 1271.8/3208.8/1274.0/3203.0 | 1.017 (3/8) | 1.107 (2/8) | 1.056 (2/8) | 0.946 (6/8) | 1.119; 1.165 | 1.107, 1.056, 0.943 | 1.325, 1.181, 1.572 |
| cold_1_v1 | 141.7/338.6/142.9/340.0 | 159.0/401.3/160.2/402.2 | 164.0/313.6/166.3/315.1 | 160.5/327.0/161.7/328.6 | 1.099 (2/8) | 1.127 (3/8) | 1.024 (4/8) | 0.996 (4/8) | 1.565; 1.482 | 1.143, 1.025, 0.997 | 0.975, 1.030, 0.963 |
| cold_1_v2 | 146.2/333.6/147.4/335.1 | 152.2/307.5/153.4/309.0 | 172.0/370.0/173.2/371.5 | 165.5/381.3/167.2/382.9 | 1.035 (2/8) | 1.026 (2/8) | 1.129 (2/8) | 0.962 (5/8) | 1.488; 1.275 | 1.027, 1.129, 0.966 | 0.963, 1.299, 0.991 |
| cold_4_v1 | 362.0/706.1/363.4/725.5 | 384.4/679.3/385.8/680.9 | 418.1/874.6/419.5/878.2 | 380.1/623.4/381.6/625.0 | 1.070 (3/8) | 1.039 (2/8) | 0.995 (4/8) | 0.916 (5/8) | 1.380; 1.423 | 1.038, 0.995, 0.917 | 0.918, 1.053, 0.842 |
| cold_4_v2 | 341.5/833.2/343.0/835.1 | 376.2/608.0/377.6/609.9 | 412.9/793.8/414.5/801.4 | 403.6/743.7/405.2/745.6 | 1.073 (2/8) | 1.152 (0/8) | 1.067 (1/8) | 1.009 (4/8) | 1.175; 1.143 | 1.152, 1.068, 1.008 | 1.003, 1.131, 1.065 |
| cold_64_v1 | 4402.3/7996.1/4405.0/8000.0 | 4494.4/6729.5/4496.6/6732.5 | 5047.6/7391.0/5050.0/7393.9 | 4887.8/9097.4/4891.2/8934.5 | 1.099 (3/8) | 1.176 (2/8) | 1.045 (2/8) | 1.029 (3/8) | 1.259; 1.362 | 1.175, 1.046, 1.028 | 1.201, 1.163, 1.128 |
| cold_64_v2 | 4189.1/7176.1/4191.6/7179.3 | 4499.9/8110.9/4502.4/8113.1 | 4837.4/8837.1/4826.9/8840.9 | 4424.3/6155.4/4426.5/6157.7 | 1.089 (3/8) | 1.103 (1/8) | 0.989 (5/8) | 0.938 (5/8) | 1.270; 1.188 | 1.102, 0.989, 0.940 | 0.883, 0.791, 0.715 |
| warm_16_v1 | 943.1/1846.4/944.8/1802.5 | 1097.3/1496.4/1099.0/1499.1 | 1037.7/1932.3/1039.3/1934.2 | 1147.5/2716.8/1149.4/2718.9 | 1.084 (1/8) | 1.203 (0/8) | 1.081 (0/8) | 1.022 (3/8) | 1.490; 1.173 | 1.203, 1.081, 1.022 | 1.253, 1.157, 1.336 |
| warm_16_v2 | 1006.1/1646.7/1007.9/1648.4 | 1156.5/1816.4/1158.2/1818.1 | 1145.9/2028.9/1147.8/1957.8 | 1079.5/1662.6/1081.2/1664.6 | 1.152 (3/8) | 1.081 (1/8) | 0.883 (5/8) | 0.976 (4/8) | 1.132; 1.325 | 1.081, 0.883, 0.976 | 1.010, 0.893, 1.103 |
| warm_1_v1 | 102.9/276.6/103.7/278.1 | 117.3/279.1/118.3/282.3 | 113.8/224.2/114.9/225.5 | 117.2/310.9/118.2/314.5 | 1.100 (1/8) | 1.101 (1/8) | 0.971 (5/8) | 1.000 (4/8) | 1.215; 1.234 | 1.101, 0.971, 1.000 | 1.061, 1.064, 1.411 |
| warm_1_v2 | 101.4/297.6/102.2/299.1 | 103.3/229.3/104.2/230.8 | 105.1/235.8/105.9/237.2 | 108.6/262.6/109.4/264.0 | 1.000 (4/8) | 1.094 (3/8) | 1.037 (3/8) | 0.975 (5/8) | 1.318; 1.228 | 1.093, 1.037, 0.976 | 1.187, 1.174, 1.180 |
| warm_4_v1 | 301.9/525.7/303.1/527.1 | 319.1/570.6/320.5/572.2 | 310.1/562.2/311.4/564.0 | 305.4/661.9/306.6/663.8 | 1.031 (3/8) | 1.012 (3/8) | 0.964 (5/8) | 1.012 (4/8) | 1.537; 1.156 | 1.012, 0.963, 1.007 | 1.318, 1.317, 1.207 |
| warm_4_v2 | 296.5/536.7/301.4/584.9 | 310.7/565.1/311.9/567.1 | 325.1/719.6/326.7/721.4 | 318.2/660.8/319.6/662.6 | 1.087 (4/8) | 1.060 (3/8) | 1.054 (3/8) | 0.954 (5/8) | 1.122; 1.282 | 1.048, 1.055, 0.955 | 1.104, 1.037, 0.747 |
| warm_64_v1 | 3822.1/6209.7/3824.3/6213.2 | 4190.5/5771.9/4200.5/5774.2 | 4692.3/6435.8/4694.8/6438.4 | 4486.4/6747.5/4489.9/6734.1 | 1.103 (2/8) | 1.194 (2/8) | 1.041 (3/8) | 1.035 (3/8) | 1.355; 1.303 | 1.194, 1.041, 1.035 | 1.071, 1.236, 1.147 |
| warm_64_v2 | 3799.9/5913.9/3782.3/5917.2 | 4320.7/6359.1/4323.0/6362.2 | 4519.4/6327.0/4508.0/6329.9 | 4407.5/5973.0/4410.2/5976.2 | 1.136 (1/8) | 1.152 (0/8) | 1.018 (4/8) | 0.997 (4/8) | 1.093; 1.216 | 1.152, 1.019, 0.997 | 1.014, 1.024, 1.060 |

### Standalone v1/v2c GETs

Placement 1:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| stand_deferred_v1 | 98.4/373.5/99.3/375.6 | 82.3/455.7/83.0/457.2 | 80.6/272.3/81.4/273.8 | 81.2/341.6/82.0/343.2 | 0.895 (6/8) | 0.902 (5/8) | 1.031 (1/8) | 1.043 (2/8) | 1.251; 1.392 | 0.894, 1.031, 1.045 | 0.816, 1.263, 0.893 |
| stand_deferred_v2 | 85.6/363.4/86.4/365.2 | 89.7/429.9/90.7/449.8 | 83.0/334.9/83.9/339.6 | 79.6/368.7/80.5/370.6 | 1.013 (3/8) | 0.998 (4/8) | 0.963 (4/8) | 1.002 (3/8) | 1.466; 1.274 | 0.999, 0.964, 1.005 | 1.173, 1.069, 1.049 |
| stand_sync_v1 | 91.6/405.0/92.6/406.5 | 93.7/403.8/94.6/405.5 | 74.7/299.6/75.4/300.8 | 72.6/322.6/73.3/324.6 | 0.913 (5/8) | 0.881 (5/8) | 0.896 (6/8) | 1.001 (4/8) | 1.215; 1.155 | 0.881, 0.897, 1.000 | 0.667, 0.807, 1.164 |
| stand_sync_v2 | 82.2/321.7/83.1/323.1 | 75.8/413.3/76.6/414.5 | 67.2/289.3/67.9/290.8 | 71.8/361.2/73.4/362.5 | 0.984 (5/8) | 0.885 (7/8) | 0.929 (6/8) | 0.984 (4/8) | 1.512; 1.234 | 0.899, 0.930, 0.983 | 0.874, 0.955, 1.144 |

Placement 2:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| stand_deferred_v1 | 76.0/246.2/76.7/247.8 | 77.1/339.3/77.9/340.8 | 74.0/212.2/74.7/213.5 | 73.7/175.7/74.5/177.2 | 1.024 (4/8) | 0.949 (6/8) | 0.927 (5/8) | 0.980 (5/8) | 1.663; 1.188 | 0.949, 0.927, 0.980 | 0.836, 0.575, 0.762 |
| stand_deferred_v2 | 75.6/182.9/76.3/184.5 | 78.1/373.9/78.8/375.4 | 79.2/280.5/80.0/282.0 | 78.0/224.4/78.9/225.9 | 1.017 (3/8) | 1.021 (4/8) | 0.931 (5/8) | 0.987 (4/8) | 1.113; 1.113 | 1.021, 0.931, 0.989 | 1.396, 0.389, 0.703 |
| stand_sync_v1 | 70.8/216.5/71.4/217.8 | 72.3/227.8/73.1/229.1 | 67.0/164.3/67.6/165.5 | 70.8/207.8/71.6/209.3 | 1.005 (4/8) | 1.026 (4/8) | 0.948 (6/8) | 1.003 (4/8) | 1.400; 1.100 | 1.026, 0.946, 1.004 | 0.919, 0.769, 0.777 |
| stand_sync_v2 | 66.6/176.0/67.3/177.5 | 73.2/331.6/73.9/333.4 | 75.2/252.5/76.3/253.8 | 64.4/182.1/65.1/196.7 | 1.100 (3/8) | 0.971 (6/8) | 0.892 (7/8) | 0.892 (7/8) | 1.332; 1.083 | 0.971, 0.897, 0.897 | 1.012, 0.599, 0.504 |

### Reply builders

Placement 1:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cap12 | 132.0/294.3/132.6/296.2 | 292.8/554.3/294.0/556.8 | 128.3/345.4/129.2/347.1 | 115.6/273.7/116.3/275.6 | 2.172 (0/8) | 0.870 (8/8) | 0.408 (8/8) | 0.905 (7/8) | 1.310; 1.095 | 0.872, 0.409, 0.904 | 0.910, 0.518, 0.758 |
| fit25 | 103.0/249.2/103.7/250.8 | 106.7/283.3/107.5/285.3 | 104.4/215.5/105.1/217.4 | 104.8/259.2/105.5/261.0 | 1.021 (3/8) | 1.025 (2/8) | 0.987 (4/8) | 1.025 (3/8) | 1.164; 1.112 | 1.026, 0.987, 1.025 | 1.204, 1.050, 1.131 |

Placement 2:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cap12 | 139.4/364.6/140.4/366.9 | 277.2/494.5/278.3/496.3 | 126.0/279.3/126.8/282.4 | 117.3/313.0/118.3/315.2 | 2.029 (0/8) | 0.870 (8/8) | 0.435 (8/8) | 0.976 (6/8) | 1.158; 1.030 | 0.870, 0.435, 0.977 | 0.890, 0.639, 1.274 |
| fit25 | 110.0/282.8/111.3/285.2 | 105.9/218.7/106.6/220.1 | 105.5/218.8/106.5/220.5 | 105.8/279.3/106.9/281.0 | 0.974 (5/8) | 0.989 (4/8) | 1.013 (4/8) | 1.002 (3/8) | 1.165; 1.296 | 0.991, 1.013, 1.003 | 1.067, 1.310, 1.280 |

### Lazy MIB

Placement 1:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| first_numeric | 684.2/1305.4/688.8/1308.8 | 669.9/1414.6/673.1/1419.4 | 671.6/1639.6/675.0/1683.1 | 690.6/1186.2/693.6/1190.7 | 1.012 (4/8) | 1.022 (3/8) | 1.009 (4/8) | 1.025 (4/8) | 1.275; 1.251 | 1.023, 1.008, 1.025 | 1.039, 1.268, 0.700 |
| first_prefix | — | — | 5813.8/9026.8/5816.8/9025.1 | 6149.9/9146.4/6153.5/9151.9 | — | — | — | 1.089 (1/8) | —; 1.111 | —, —, 1.089 | —, —, 0.997 |
| open | 3372.4/6063.4/3375.6/6066.8 | 3441.3/5780.9/3444.9/5786.7 | 3220.2/6056.4/3223.1/6062.3 | 3176.9/5456.5/3180.0/5461.4 | 1.055 (2/8) | 0.940 (5/8) | 0.943 (6/8) | 1.018 (4/8) | 1.136; 1.165 | 0.940, 0.943, 1.019 | 0.861, 0.962, 0.917 |
| open_import_enum | 4126.7/6837.2/4125.5/6840.1 | 4265.5/8019.4/4267.5/8022.3 | 4251.3/6651.9/4253.4/6656.1 | 4069.0/6177.9/4071.5/6182.0 | 1.048 (3/8) | 1.001 (4/8) | 0.928 (5/8) | 0.980 (4/8) | 1.166; 1.170 | 1.002, 0.929, 0.980 | 0.844, 0.852, 0.904 |
| open_known_symbol_miss | 3855.5/6461.0/3858.0/6464.3 | 4157.8/6408.7/4160.3/6411.5 | 3969.2/6281.5/3971.0/6284.2 | 3841.2/5638.8/3843.4/5641.7 | 1.074 (2/8) | 0.984 (6/8) | 0.931 (6/8) | 0.974 (5/8) | 1.215; 1.203 | 0.984, 0.931, 0.974 | 0.854, 0.823, 1.009 |
| open_mixed | 4936.2/8914.9/4939.1/8918.5 | 4950.8/7292.4/4953.1/7298.3 | 4888.8/7446.8/4886.3/7284.7 | 5061.3/8306.5/5065.6/8305.9 | 0.991 (4/8) | 0.948 (5/8) | 1.036 (4/8) | 1.035 (3/8) | 1.285; 1.040 | 0.948, 1.035, 1.035 | 0.898, 1.110, 1.044 |
| open_numeric | 4045.1/6524.9/4047.3/6528.0 | 4112.0/6909.8/4114.4/6879.3 | 4221.3/8706.7/4223.7/8710.7 | 3982.1/7389.2/3984.5/7393.8 | 1.022 (3/8) | 0.998 (4/8) | 0.992 (4/8) | 0.971 (5/8) | 1.152; 1.289 | 0.999, 0.992, 0.971 | 1.063, 1.088, 0.898 |
| open_symbol | 4146.1/6692.9/4148.7/6696.1 | 4181.2/6922.7/4183.9/6925.5 | 3770.1/7324.7/3772.8/7325.8 | 4062.0/6823.4/4064.6/6827.9 | 1.025 (4/8) | 0.990 (4/8) | 0.971 (5/8) | 1.060 (3/8) | 1.188; 1.518 | 0.990, 0.971, 1.060 | 1.087, 1.062, 1.033 |
| open_unknown_module | — | — | 9826.0/16965.0/9830.4/16969.3 | 9674.9/14697.8/9678.9/14702.1 | — | — | — | 0.927 (5/8) | —; 1.205 | —, —, 0.927 | —, —, 0.901 |

Placement 2:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| first_numeric | 664.9/1186.7/668.7/1190.6 | 708.1/1438.7/710.7/1442.8 | 658.0/1124.6/660.5/1127.8 | 654.0/1346.8/656.4/1350.0 | 0.962 (5/8) | 0.946 (6/8) | 0.955 (5/8) | 1.016 (3/8) | 1.125; 1.317 | 0.946, 0.955, 1.016 | 1.049, 0.779, 1.238 |
| first_prefix | — | — | 5707.4/8863.9/5711.1/8869.3 | 5647.8/8895.0/5650.5/8897.9 | — | — | — | 1.007 (2/8) | —; 1.237 | —, —, 1.007 | —, —, 0.920 |
| open | 3283.7/5153.6/3286.7/5156.5 | 3143.0/5427.3/3146.0/5432.1 | 3074.8/5601.4/3077.5/5606.0 | 3329.4/5513.5/3332.1/5517.5 | 0.948 (6/8) | 0.992 (4/8) | 1.031 (1/8) | 1.108 (2/8) | 1.127; 1.183 | 0.995, 1.028, 1.111 | 0.967, 0.972, 0.917 |
| open_import_enum | 4035.2/6147.2/4037.2/6149.7 | 4205.1/6685.7/4207.5/6688.1 | 3810.8/5805.2/3816.3/5807.7 | 3976.4/6142.4/3978.3/6144.7 | 1.016 (3/8) | 0.990 (4/8) | 0.943 (5/8) | 1.035 (3/8) | 1.308; 1.309 | 0.990, 0.943, 1.035 | 1.024, 0.931, 1.060 |
| open_known_symbol_miss | 4131.5/6251.1/4133.5/6254.1 | 4353.6/6822.1/4356.2/6827.5 | 3754.9/5754.1/3757.1/5757.5 | 3805.5/5857.1/3807.7/5859.2 | 1.021 (4/8) | 0.943 (5/8) | 0.861 (5/8) | 1.092 (2/8) | 1.178; 1.267 | 0.945, 0.861, 1.095 | 1.009, 0.933, 0.997 |
| open_mixed | 5000.4/7617.7/5002.5/7620.3 | 4514.0/7602.2/4516.3/7604.5 | 4883.0/7501.5/4848.1/7185.7 | 4742.4/7927.0/4744.6/7930.1 | 0.918 (5/8) | 0.966 (5/8) | 1.025 (4/8) | 0.961 (5/8) | 1.114; 1.356 | 0.966, 1.025, 0.961 | 1.053, 1.044, 1.089 |
| open_numeric | 4272.9/7013.0/4276.6/7018.1 | 4233.9/7673.7/4236.5/7677.3 | 3792.8/6365.9/3795.0/6369.6 | 3861.1/6452.4/3863.4/6450.8 | 1.040 (3/8) | 0.899 (6/8) | 0.914 (6/8) | 1.017 (4/8) | 1.200; 1.235 | 0.899, 0.914, 1.017 | 1.127, 0.841, 1.168 |
| open_symbol | 4083.2/7179.8/4085.5/7183.4 | 4207.0/6572.7/4209.4/6575.5 | 3868.3/5739.4/3872.2/5741.6 | 3956.2/6067.2/3958.6/6069.4 | 1.038 (3/8) | 0.939 (6/8) | 0.921 (6/8) | 0.990 (6/8) | 1.115; 1.280 | 0.939, 0.921, 0.992 | 0.880, 0.835, 1.056 |
| open_unknown_module | — | — | 9286.4/16199.2/9287.3/16197.0 | 9319.6/14447.0/9322.1/14450.4 | — | — | — | 0.990 (4/8) | —; 1.266 | —, —, 0.990 | —, —, 0.978 |

### Valid V1 traps

Placement 1:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| v1history-int-decode | 15.1/29.8/15.6/34.4 | 16.1/56.1/16.6/57.1 | 15.8/50.1/16.3/54.4 | 16.3/34.5/16.8/60.2 | 1.073 (1/8) | 1.100 (1/8) | 1.024 (4/8) | 1.028 (2/8) | 1.096; 1.038 | 1.097, 1.024, 1.027 | 1.294, 1.050, 1.057 |
| v1history-int-encode | 8.8/21.9/9.2/22.9 | 12.7/41.7/13.1/42.7 | 12.5/32.4/12.9/33.1 | 12.5/37.3/12.9/38.4 | 1.452 (0/8) | 1.417 (0/8) | 0.968 (6/8) | 1.017 (2/8) | 1.122; 1.102 | 1.399, 0.968, 1.015 | 1.774, 0.649, 1.272 |
| v1history-int-event | 23.2/78.4/23.9/80.3 | 24.5/128.1/25.1/130.9 | 23.4/88.4/23.9/107.8 | 24.3/108.2/24.9/109.5 | 1.047 (1/8) | 1.041 (1/8) | 0.985 (6/8) | 1.027 (4/8) | 1.031; 1.072 | 1.043, 0.985, 1.028 | 1.628, 0.863, 1.085 |
| v1history-int-listen | 44.8/157.2/45.5/158.5 | 45.9/230.0/46.7/232.2 | 43.7/182.6/44.4/184.3 | 48.3/191.3/49.0/193.4 | 0.999 (4/8) | 1.088 (2/8) | 1.042 (2/8) | 1.092 (3/8) | 1.140; 1.141 | 1.088, 1.043, 1.091 | 1.297, 0.957, 0.972 |
| v1history-int-send | 39.6/136.2/40.3/137.7 | 47.9/237.1/48.5/238.7 | 46.6/207.7/47.4/209.2 | 46.8/243.2/47.5/244.5 | 1.213 (0/8) | 1.179 (0/8) | 0.966 (6/8) | 1.015 (2/8) | 1.194; 1.039 | 1.175, 0.967, 1.015 | 1.441, 1.191, 0.946 |
| v1history-intip-decode | 18.9/94.3/19.4/102.5 | 20.7/113.3/21.2/115.0 | 20.5/65.8/21.1/67.1 | 20.8/82.6/21.3/85.6 | 1.077 (0/8) | 1.087 (0/8) | 0.989 (4/8) | 1.024 (3/8) | 1.046; 1.071 | 1.084, 0.989, 1.022 | 0.995, 0.683, 1.011 |
| v1history-intip-encode | 11.7/23.9/12.1/28.8 | 18.3/74.9/18.7/76.0 | 18.5/56.1/18.9/57.0 | 18.9/66.5/19.3/67.2 | 1.561 (0/8) | 1.585 (0/8) | 1.020 (1/8) | 1.029 (3/8) | 1.086; 1.088 | 1.568, 1.020, 1.027 | 2.643, 0.943, 1.484 |
| v1history-intip-event | 29.3/127.5/29.9/130.6 | 29.7/132.9/30.2/136.6 | 30.3/128.5/30.9/130.2 | 30.0/123.9/30.6/125.7 | 0.986 (5/8) | 1.039 (3/8) | 1.016 (3/8) | 0.998 (4/8) | 1.094; 1.062 | 1.036, 1.015, 0.997 | 0.811, 0.831, 0.847 |
| v1history-intip-listen | 51.8/199.4/52.5/201.1 | 56.6/206.8/57.4/208.7 | 51.5/193.6/52.3/195.2 | 53.1/187.8/53.9/189.4 | 1.005 (4/8) | 1.044 (2/8) | 0.964 (5/8) | 1.024 (2/8) | 1.176; 1.114 | 1.043, 0.963, 1.024 | 0.931, 0.877, 0.996 |
| v1history-intip-send | 44.8/166.0/45.4/167.8 | 59.1/247.2/59.8/256.4 | 56.9/237.1/57.6/238.4 | 55.7/220.1/56.6/221.6 | 1.313 (0/8) | 1.241 (0/8) | 0.962 (5/8) | 1.001 (4/8) | 1.052; 1.100 | 1.242, 0.965, 1.003 | 1.377, 0.953, 0.959 |

Placement 2:

| Case | A | B | X (G0) | G (Y) | B/A | G/A | G/B | G/X | A/A; X/X max | G/A, G/B, G/X CPU p50 | G/A, G/B, G/X wall p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| v1history-int-decode | 15.1/56.9/15.6/57.7 | 15.7/62.6/16.2/64.2 | 15.7/33.1/16.3/40.7 | 16.4/63.0/16.9/65.6 | 1.032 (2/8) | 1.065 (0/8) | 1.021 (0/8) | 1.037 (2/8) | 1.089; 1.031 | 1.064, 1.020, 1.034 | 1.057, 1.116, 1.824 |
| v1history-int-encode | 8.4/15.1/8.8/15.8 | 12.2/22.4/12.6/23.0 | 12.2/45.0/12.6/45.9 | 12.4/38.1/12.7/39.3 | 1.459 (0/8) | 1.476 (0/8) | 1.009 (4/8) | 1.026 (3/8) | 1.061; 1.113 | 1.454, 1.008, 1.027 | 2.340, 1.311, 0.844 |
| v1history-int-event | 23.5/118.2/24.0/119.8 | 24.3/114.5/24.9/115.7 | 22.8/62.9/23.3/64.2 | 23.5/74.7/24.1/79.6 | 1.024 (3/8) | 1.001 (4/8) | 0.959 (5/8) | 1.018 (2/8) | 1.064; 1.192 | 1.001, 0.959, 1.019 | 0.874, 0.726, 1.180 |
| v1history-int-listen | 43.5/152.3/44.1/153.7 | 47.3/182.1/48.0/183.9 | 44.5/161.3/45.2/163.1 | 44.8/161.3/45.5/162.8 | 1.006 (3/8) | 1.023 (4/8) | 0.982 (4/8) | 1.008 (4/8) | 1.405; 1.082 | 1.022, 0.981, 1.008 | 1.236, 1.105, 0.973 |
| v1history-int-send | 39.6/169.8/40.2/170.9 | 45.1/167.2/45.9/168.4 | 44.1/167.9/44.7/169.6 | 46.9/206.6/47.6/210.2 | 1.164 (1/8) | 1.195 (0/8) | 1.026 (2/8) | 1.067 (1/8) | 1.373; 1.163 | 1.191, 1.026, 1.066 | 1.283, 1.227, 1.220 |
| v1history-intip-decode | 19.1/56.7/19.6/57.7 | 20.9/96.5/21.5/98.5 | 19.6/43.1/20.1/47.4 | 21.3/98.9/21.8/100.1 | 1.079 (1/8) | 1.094 (0/8) | 1.005 (3/8) | 1.073 (1/8) | 1.030; 1.044 | 1.094, 1.005, 1.071 | 1.393, 0.909, 1.590 |
| v1history-intip-encode | 11.6/19.3/12.0/20.4 | 18.4/71.6/18.8/72.6 | 17.8/43.2/18.2/50.9 | 18.6/48.9/19.0/49.7 | 1.574 (0/8) | 1.615 (0/8) | 0.999 (5/8) | 1.019 (3/8) | 1.095; 1.079 | 1.589, 0.997, 1.020 | 2.834, 0.721, 1.079 |
| v1history-intip-event | 29.2/124.1/29.9/126.9 | 29.5/119.4/30.1/122.4 | 28.3/77.6/28.9/78.6 | 30.6/140.9/31.2/142.3 | 0.983 (5/8) | 1.058 (1/8) | 1.033 (1/8) | 1.107 (1/8) | 1.098; 1.129 | 1.058, 1.032, 1.109 | 1.043, 1.231, 1.709 |
| v1history-intip-listen | 51.7/201.4/52.5/203.1 | 51.9/183.6/52.7/185.6 | 48.8/147.5/49.6/148.7 | 55.9/207.2/56.7/208.4 | 1.005 (3/8) | 1.073 (3/8) | 1.056 (4/8) | 1.075 (1/8) | 1.095; 1.181 | 1.073, 1.050, 1.072 | 1.125, 1.242, 1.410 |
| v1history-intip-send | 46.7/174.6/47.4/176.1 | 54.4/187.9/55.2/195.7 | 53.5/184.2/54.1/185.7 | 59.4/238.1/60.1/239.3 | 1.210 (0/8) | 1.315 (1/8) | 1.055 (2/8) | 1.091 (1/8) | 1.072; 1.178 | 1.312, 1.055, 1.087 | 1.709, 1.358, 1.608 |
