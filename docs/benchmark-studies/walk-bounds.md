# Ordered subtree walk bounds (O9)

## Decision and compatibility contract

Retain the precomputed exclusive subtree bound and advancing cursor check in
the shared manager walk iterator. With a nonempty tuple of ordinary Python
integer arcs, the comparison key is the next sibling tuple. A forward OID
below that key is necessarily a descendant of the root. This eliminates the
per-row prefix slice/length check and a separate equality comparison on the
advancing path. The check is performed once at setup to ensure the root is
an exact built-in tuple of exact built-in integers. The key is local only and
is never encoded or sent (so the maximum 32-bit arc can have a comparison
successor beyond the wire arc limit). The empty-root helper and roots with
integer subclasses retain original prefix and ordering checks.

This fallback matters because numeric-target normalization retains int
subclasses. An initial prototype gave an empty walk on both public manager
APIs when a valid final maximum arc used fixed-width addition. The regression
was reproduced over loopback and the original base and corrected change
both return the expected two rows. No validation rules or public signatures
changed. A sentinel stops traversal before further rows; backwards OIDs
stop the walk, duplicates are skipped, and zero progress, an empty response,
and leaving the subtree terminate it. SNMPv1 noSuchName remains clean
termination, other PDU errors (including tooBig) keep their status and index.

The 200-row tests verify actual public standalone and pooled loopback walks:
with max_repetitions 25, exactly nine GETBULK requests; in GETNEXT mode
exactly 201 requests, including the boundary request. All returned OIDs
and typed values, request cursor sequence, operation and repetitions are
asserted. Both implementations also pass early aclose and cancellation
tests with bounded request seams. Empty-root verification is helper-only
(public numeric normalization rejects the empty OID). Wrapping int root,
ordinary maximum arc and out-of-order/terminal/error/timeout behavior are
covered. On the exact X/Y source trees, the same 92 focused tests and
33 subtests passed in each arm, including real UDP GET, GETNEXT, GETBULK,
walk, pooled lifecycle, PDU correlation and v1 parity. Lint, formatting
and strict mypy passed for the modified runtime file.

## Matched installed-wheel study

The selected two-case workload uses the public standalone
V2cManager.walk entry point over fixed, preconstructed decoded Responses
at its private request seam; there is no wire encoding, transport, agent
work or network latency in timing. Both modes return the same 200 integer
rows beneath an eleven-arc root; the final response contains an OID outside
the subtree. The complete typed row sequence **and** full request
transcript (PDU type, cursor, non-repeaters, repetitions) are compared
against independent expected lists outside timing, with a request ceiling
and whole-walk timeout. BULK25 and NEXT therefore have precisely nine and
201 request-seam calls respectively. Fixture ID and proof match all four
arms in both studies; the harness rejects any mismatch rather than reporting
a ratio.

A/B are actual published 0.7.2/0.7.3 wheels; X/Y are exact unreleased 0.7.4
base/candidate. Both runs used the same frozen probe, helper and runner,
same host (Linux x86_64, Python 3.12.16, CPU 0 affinity, fixed hash seed),
eight counterbalanced four-build blocks and eight A/A + X/X paired-control
blocks. Each run comprises 48 serial timed launches, 50 timed samples per
case per launch, 4,800 timed walks (9,600 across both runs), with distinct
preflight and warmup; each result was verified. A fresh repeat used the
same identities and workload, with no changed parameters or extra trials.
Strict replay reproduced both summaries byte-for-byte.

The typed and formatted same-workload reproduction is
`scripts/probes/walk_bounds.py`; the measured frozen probe is identified
below (not the formatted file). Both use the same fixture IDs and row/
request proof bytes. The source runtime trees measured are
`66d4635a89c91ef47670a6a75e2f1e6e2c25303d` (X) and
`c611864cd36044088eba36bdd0acb8fb4e451199` (Y).
Subsequent evidence-only commits do not change those runtime trees.

| Arm | Measured commit | Installed payload SHA-256 | Wheel SHA-256 |
|---|---|---|---|
| A | `2402b901b3899a38f10c09fd8d7163423e63ee30` | `858b2c8121cdebebb2891a1e5e272f14557760851029f38f23cb9e40b564ead5` | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` |
| B | `6458689a3c2ac7f6f902d695d03af66d651ec919` | `5ae2d5a71983bc47598d5bef3a3daf983af3c5f868b7946ebda2e073f89498ae` | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` |
| X | `a17a44ec72a03d1baaf7b2837b5180d7a07a0b18` | `171408065ab9dc274193f834a0c52cebe1e09619bdc7fa0015b6da523e7dace4` | `2b80895d58f6102c589914cab877737079a8fbe0011ac63c4ee37759821fe039` |
| Y | `91cedccc2688b259e2d3d6eb3a5a077ff84a1ba6` | `7bc3955bb9107f88d9e4b5a34c29291b899e87b0e2db15102346f49c7a58b3eb` | `b5328ed987b9b974e476caeddc8105de2e75282b1dbdd74f1ebbbd6f3fea54c9` |

Runner SHA-256: `aca1062c2df721a504292d3730ce8fb8a503f60b54945b37d65dd7835e7c33d4`.
Helper SHA-256: `01fb726ff0e4ce290a10b55bfbbee1fcbdeeae0e6e09b271c52780bce5b58d58`.
Frozen probe SHA-256: `b9648c45a1e5a9c363f14cf712feea834e25c1a332c5cd98f304bfab5d3b28a1`.

| Case | Exact fixture ID | Result + request transcript SHA-256 |
|---|---|---|
| bulk25 | `walk-bulk25-int200` | `8f7a87ef2c24376a94332ebe4913d46bc2550434e3edad058436b43a4055a990` |
| next | `walk-next-int200` | `dde6d413f40d8c6850e34dec451b7b7d7c8353bec012c92a6040470c33937f02` |

| Study | Private raw SHA-256 | Strict summary/replay SHA-256 |
|---|---|---|
| primary | `7b31372ba429dfc76a3c7dcd0a1b8b4d785e485c291655ca11e2bbb8d63122e6` | `ba29f38e81e8dd563712d9161ae43a8740d64fe5157065691674ba221d1c98ab` |
| repeat | `ace4f5adf86bf4e6bf33e844fddb01d2426b68ba96b42860256b57403e2b1bd6` | `3df10c748e437f3bd31cad10a48c3c862da591e1cac3bedbcac935099b9726b0` |

## Timing and acceptance

Each A/B/X/Y number is the median of eight timed launches' quantiles,
in microseconds. Each Y/A, Y/B, Y/X is the median of eight **paired**
within-block ratios, not a ratio of aggregate medians; parentheses count
how many of eight pairs had Y lower than its comparator. A/A and X/X
controls show median and maximum symmetric drift (higher divided by lower)
across four paired control blocks for each build.

| Study | Case | Metric | A/B/X/Y µs | Y/A (wins) | Y/B (wins) | Y/X (wins) | A/A median/max | X/X median/max |
|---|---|---|---|---|---|---|---|---|
| primary | bulk25 | wall_p50 | 158.348/158.257/161.571/132.447 | 0.828x (8/8) | 0.817x (8/8) | 0.809x (8/8) | 1.032/1.144 | 1.038/1.158 |
| primary | bulk25 | cpu_p50 | 159.510/159.483/162.814/133.990 | 0.829x (8/8) | 0.819x (8/8) | 0.812x (8/8) | 1.035/1.147 | 1.040/1.154 |
| primary | bulk25 | wall_p95 | 272.928/267.318/304.993/278.039 | 1.034x (3/8) | 0.985x (4/8) | 0.887x (5/8) | 1.137/2.722 | 1.186/1.412 |
| primary | bulk25 | cpu_p95 | 274.688/268.922/308.086/279.967 | 1.035x (3/8) | 0.987x (4/8) | 0.885x (5/8) | 1.135/2.710 | 1.184/1.413 |
| primary | next | wall_p50 | 297.452/298.995/309.711/258.913 | 0.861x (8/8) | 0.860x (8/8) | 0.844x (8/8) | 1.008/1.125 | 1.068/1.289 |
| primary | next | cpu_p50 | 298.853/300.275/310.976/260.486 | 0.863x (8/8) | 0.861x (8/8) | 0.852x (8/8) | 1.009/1.123 | 1.072/1.287 |
| primary | next | wall_p95 | 445.897/535.705/538.539/462.332 | 0.970x (5/8) | 0.918x (6/8) | 0.877x (6/8) | 1.072/1.280 | 1.162/1.410 |
| primary | next | cpu_p95 | 447.460/537.879/540.924/463.976 | 0.971x (5/8) | 0.917x (6/8) | 0.876x (5/8) | 1.072/1.279 | 1.161/1.410 |
| repeat | bulk25 | wall_p50 | 158.954/158.235/164.337/130.854 | 0.815x (8/8) | 0.814x (8/8) | 0.796x (8/8) | 1.061/1.114 | 1.050/1.094 |
| repeat | bulk25 | cpu_p50 | 160.282/159.260/165.664/132.056 | 0.815x (8/8) | 0.817x (8/8) | 0.798x (8/8) | 1.064/1.108 | 1.051/1.097 |
| repeat | bulk25 | wall_p95 | 277.688/274.322/337.540/267.604 | 0.972x (6/8) | 1.008x (4/8) | 0.754x (7/8) | 1.201/1.582 | 1.212/6.200 |
| repeat | bulk25 | cpu_p95 | 279.291/270.050/339.028/269.123 | 0.958x (5/8) | 1.029x (4/8) | 0.750x (7/8) | 1.202/1.581 | 1.274/6.166 |
| repeat | next | wall_p50 | 311.827/296.779/328.147/262.152 | 0.800x (8/8) | 0.851x (8/8) | 0.796x (8/8) | 1.046/1.084 | 1.074/1.182 |
| repeat | next | cpu_p50 | 316.185/298.309/329.941/263.783 | 0.800x (8/8) | 0.852x (8/8) | 0.794x (8/8) | 1.057/1.085 | 1.074/1.183 |
| repeat | next | wall_p95 | 528.345/434.335/611.435/475.898 | 1.072x (4/8) | 1.188x (3/8) | 0.739x (6/8) | 1.166/1.217 | 1.626/12.491 |
| repeat | next | cpu_p95 | 506.175/436.274/613.250/478.067 | 1.073x (4/8) | 1.189x (3/8) | 0.740x (6/8) | 1.164/1.213 | 1.625/12.433 |

The predeclared positive gate was CPU p50 Y/X <= 0.95 in at least one
fixture, at least six of eight paired wins, and improvement exceeding
median X/X control drift (symmetric factor). Neither fixture may show
a material regression at CPU p50 or wall p95: over 5% and beyond median
X/X control drift in six or more pairs. Both fixtures passed the positive gate
in both runs, with eight of eight CPU p50 paired wins each. The primary
BULK25/NEXT CPU p50 ratios are 0.812x/0.852x; the repeat ratios
are 0.798x/0.794x. The primary CPU p50 control median/max for NEXT
was 1.072x/1.287x, so the primary 0.852x result by itself does not
exceed maximum observed drift; the repeat confirms a material effect
under a lower maximum control excursion. The adverse CPU p50 gate had
zero qualifying pairs in both cases and both runs. Wall p95 had two
qualifying pairs per case in the primary and zero in the repeat: neither
triggers the regression gate.

Host contention remains visible: primary/repeat median measured per-launch
CPU steal fraction was 12.5%/12.5%, maximum 36.4%/64.7%; repeat X/X wall
p95 drift reached 6.200x (BULK25) and 12.491x (NEXT). Do not interpret
the tail numbers as a p95 improvement guarantee or a universal latency
claim. The setup exact-type scan is incurred once per walk, and performance
of short/empty/subclass walks has not been measured. This is a scoped
in-process 200-row CPU/traversal improvement, not a standalone-vs-pool speed
comparison, real-device performance, fleet throughput, or a release-wide
speedup. Raw samples are retained privately; no live credentials, host
addresses or production data were used.
