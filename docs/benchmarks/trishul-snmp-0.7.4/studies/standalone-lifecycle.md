# Standalone resolver, route order and session classification (O3)

## Disposition

No runtime change from these three experiments is included in 0.7.4. The
current child restores both `transport/udp.py` and `session.py` byte-for-byte
to its integration base. Its tests protect the existing lifecycle semantics.

| Candidate | Result | Evidence |
|---|---|---|
| O3a: strict, canonical, unscoped numeric-address shortcut | Reject on correctness | Skips the actual resolver contract even if numeric address, socket resolver identity and base event-loop method look ordinary. Four independent public-open counterexamples. |
| O3b: route probe before bind, optionally only on nonfinal candidates | Reject on correctness | Saves a bind in a scripted failed-route fallback, but changes the winning error and can incorrectly turn failure into success. |
| O3c: exact `CommunityModel` early return in recovery-epoch classification | Reject on the performance gate | A small classification-only operation becomes faster; neither normal public first GET nor warm GET demonstrates a benefit. Both full studies instead report larger paired medians. |

Do not cache DNS, route reachability, model epoch, or custom security
classification. These are separate decisions, not interchangeable optimizations.
Only O3c was timed: public results must be equivalent before a timing
comparison is defensible. No device or external DNS target was used.

## O3a: numeric literal resolution

The conservative prototype recognized canonical IPv4/IPv6 spellings with
`inet_pton`/round-trip `inet_ntop`. It left unusual forms, scope identifiers,
hostnames, custom visible resolver methods and route checking alone. In an
untimed local repeated-open census, 0.7.2/0.7.3 submitted exactly two resolver
executor jobs per two opens, and checked the route twice, for each of IPv4 and
IPv6; the prototype submitted zero jobs but still checked the route twice.

However, identity checks based on values captured at package import cannot
establish that the application has not already substituted its resolver.
Matching `BaseEventLoop.getaddrinfo` does not guarantee that the debug resolver
or executor is ordinary. A synthetic synchronous `sys.audit` event likewise
cannot substitute for the actual audit event in the worker thread. The final
case uses an untouched standard socket resolver and default event loop, with
a real audit hook installed in the application.

The following were observed independently on exact original base
`6f0e59bdebe35f13de05bd8677ca0b6484ffb721`, the rejected prototype
`7db92e51102ba175450d7722174be0705adb2e85`, and corrected code that restores
the original resolver. Every scenario used public `V2cManager.open()` with
`127.0.0.1`; close/loop shutdown ran in finally. The policy is deliberately
local and raises `OSError(EADDRNOTAVAIL)`.

| Policy | Original | Prototype | Corrected |
|---|---|---|---|
| Pre-import substitution of socket resolver | TransportError, original cause | Opened; policy not called | TransportError, original cause |
| Debug SelectorEventLoop resolver override | TransportError, original cause | Opened; policy not called | TransportError, original cause |
| Executor override | TransportError, original cause | Opened; policy not called | TransportError, original cause |
| Real audit hook distinguishes thread | TransportError, original cause | Opened; audit ran on loop thread | TransportError, original cause |

Restricting the shortcut to an exact loop type, or checking more captured
method identities, would not fix the final counterexample. Retaining the real
resolver dispatch is the safe decision. Tests additionally preserve local IPv4
and IPv6 routing, resolve-on-reopen, application-supplied resolver errors,
hostname/scoped/unusual fallback, cancellation and descriptor ownership.

## O3b: route probe ordering

For a resolved two-candidate local fixture, an injected first route miss and
second success give the following untimed operation counts:

| Candidate | Socket creations | Binds | Route calls | Open successes | Unclosed descriptors |
|---|---:|---:|---:|---:|---:|
| Original bind first | 2 | 2 | 2 | 1 | 0 |
| Probe before bind | 2 | 1 | 2 | 1 | 0 |

The saved one bind is real, not a timing claim. The negative cases are
more important. On a single final candidate, a bind denied with EACCES and
an unreachable route (ENETUNREACH) give EACCES as the wrapped cause in the
original code. The early-probe mutant changes it to ENETUNREACH. Restricting
early probes to nonfinal candidates avoids that one error but does not preserve
semantics: a first candidate's immediate non-OSError binding-policy rejection
must propagate. With the nonfinal-only mutant a route exception on that
candidate hides the binding exception and the second candidate opens instead.
The two-candidate counterexample uses ordinary scripted resolution and local
socket creation; no actual unavailable network route is required.

A safe absent-route test cannot establish before binding that the original
bind (including application behavior, failure, and ownership) would have
succeeded. Therefore no route-reorder candidate advances to timing.

## O3c: classification-only variant

The candidate bypassed the repeated lazy import and dynamic `isinstance` check
only for an exact built-in community model; custom models retained the dynamic
path and USM always read the live epoch. Tests include a custom model whose
classification changes at runtime, direct mutable USM epoch observations,
and existing engine-recovery/lifecycle coverage. No epoch was cached.

Before timing, the registered performance gate required a repeatable public
warm-GET CPU-p50 improvement beyond X/X median drift, at least seven of
eight paired wins, and no reproducible p95 regression. Separate open, first
GET and close guard cases prevent trading slower lifecycle operations for a
classification microbenchmark win. The 512-property-read case is diagnostic
only; its isolated gain is not acceptance evidence.

In both serial matched studies, the diagnostic classification CPU-p50 ratio
Y/X was about 0.40 (8/8 wins). The first-GET paired CPU-p50 ratios instead
were 1.328 and 1.347 (0/8 wins in both); warm GET ratios were 1.472 and 1.461
(1/8, then 0/8 wins). Repeat X/X median CPU-p50 drift was 1.031 for first
GET and 1.061 for warm GET. The primary and repeat point in the wrong direction
for public requests. These observations do not establish a causal explanation
or a portable slowdown magnitude; host contention and tail variability remain.
They firmly fail the predeclared benefit gate and do not justify shipping the
shortcut. Removed source changes rather than retain a microbenchmark-only win.

## Matched public comparison

A=published 0.7.2; B=published 0.7.3; X=exact current integration 0.7.4;
Y=classification-only experimental 0.7.4. UDP is byte-identical between X/Y.
The independent local v2c fixture receives exact normal GET bytes for a fixed
OID, echoes the actual valid request ID and returns integer 42. Every public
result verifies zero status/index, request ID, OID, type and value. There is no
SNMPv3 or credential-specific benchmark. The open case verifies a public GET
after opening and closes outside the timer; first GET follows an explicit
open, with close/reopen outside the timer; the warm manager remains open;
the close case verifies closure and public GET after an untimed reopen.
Identical fixture/proof SHA-256 values across arms were enforced by H1. The
verifier checks proof on every action. Timing is per action including event
loop driving and shared local fixture processing; not remote/network throughput.

Linux x86_64, CPython 3.12.16, AMD EPYC 7763; same pinned CPU 0, fixed hash
seed, serial installed-wheel workers, eight counterbalanced quartets and
four A/A + four X/X controls per study. Primary had 41 samples per case
per timed launch; the repeat used 121. Across 48 timed launches per study,
9,840 and 29,040 timed actions, respectively (including the 512-read diagnostic
as a single action each time); untimed preflight/warmups and verification are
excluded. No other benchmark worker was intentionally run concurrently.
Latency and CPU measurements include host scheduling effects and no statistical
equivalence is inferred from noisy tails.

| Arm | Commit | Wheel SHA-256 | Installed package SHA-256 (H1) |
|---|---|---|---|
| A | `2402b901b3899a38f10c09fd8d7163423e63ee30` | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` | `858b2c8121cdebebb2891a1e5e272f14557760851029f38f23cb9e40b564ead5` |
| B | `6458689a3c2ac7f6f902d695d03af66d651ec919` | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` | `5ae2d5a71983bc47598d5bef3a3daf983af3c5f868b7946ebda2e073f89498ae` |
| X | `7ca9dc96ca785bca2d606ac1b24229c3d865dca7` | `af5d2d17806f3d85569a39f78ef1aacfb9107eb8d31d82f01f211dbc2481761b` | `2d528fda662c2e1e3c039288dd706039c58c463c7d5957542854389ea40cfd4d` |
| Y | `aaa0c34232eeefeec125d1504203341e9d6b6d7f` | `0a86b98f3d628b2fa869e5b482ea682cf57bf6a4240366d545ada3a135521813` | `5e40bd8d962f63a668b6d3d373dba1591871966a0efcb89408032cc1e1153dc8` |

Runner SHA-256: `aca1062c2df721a504292d3730ce8fb8a503f60b54945b37d65dd7835e7c33d4`;
helper SHA-256: `01fb726ff0e4ce290a10b55bfbbee1fcbdeeae0e6e09b271c52780bce5b58d58`;
probe SHA-256: `4f05e615e8f2f4a2d842c3aef9b23bcb7e984a7a32fccba9fa35808840043d3f`.

The raw launch arrays and summaries are retained separately; offline replay
of both raw reports was byte-identical to each original summary. Hashes and
scheduler diagnostics:

| Study | Raw JSON SHA-256 | Summary SHA-256 | Pinned CPU steal / total ticks |
|---|---|---|---:|
| classification | `f95726a5a070f3da6bddf3825a9087f5c787121dd51fbcad6fb5abcacbac5f02` | `5e1e0ff304c674dab544dd77a104e945d09f72da6d1cff4b5d5cd07e917e14b9` | 59/396 |
| classification-repeat | `12cec471ee504748c1c0cf01f5ebdd2159a427c21462388ee0d90963aa5e00d4` | `0d33ce724ced191c6a15d5b57a9ab4b9feb2d6eb4f83a974e20045a705d9b15f` | 132/1050 |

Public result proof SHA-256 (identical on all four arms):

| Case | Digest |
|---|---|
| standalone-open | `1c8af62f10e4547b0ff3f0a1702e55818a282ea24a04302c1466ada90c09a586` |
| standalone-first-get | `406097fccd4d528ac68f8cbffa395ed269b96d9ba9ea53694703dce94432db58` |
| standalone-warm-get | `406097fccd4d528ac68f8cbffa395ed269b96d9ba9ea53694703dce94432db58` |
| standalone-close | `76770aba047a9716d3cdf1b33ae7985e7c6644928433b70dd09e02e57685b7a4` |
| session-classify | `7c7c9cb13f2b334bc5bc0181f0f86afc7270c75d925acbda696840e987bda669` |

## Results

All ordered quadruples below are **wall p50 / wall p95 / process CPU p50 /
process CPU p95**. A/B/X/Y numbers are the medians of per-launch quantiles in
microseconds; Y/A, Y/B and Y/X are medians of eight paired ratios (not ratios of
the displayed arm medians). Controls report maxima of four same-build
slower/faster ratios. A value greater than 1 denotes higher latency/cost in
the numerator. Full raw reports retain each individual ratio and quantile.

### classification

| Case | A (µs) | B (µs) | X (µs) | Y (µs) | Y/A | Y/B | Y/X | A/A max | X/X max |
|---|---|---|---|---|---|---|---|---|---|
| session-classify | 114.413/213.733/114.850/214.851 | 112.861/194.177/113.236/184.880 | 114.894/220.712/115.295/222.310 | 45.080/84.357/45.470/84.919 | 0.395/0.397/0.397/0.406 | 0.398/0.442/0.400/0.468 | 0.394/0.398/0.396/0.399 | 1.18/1.89/1.18/1.78 | 1.06/1.81/1.06/1.81 |
| standalone-close | 49.307/111.824/51.111/113.623 | 49.153/129.055/50.904/131.079 | 56.766/138.263/58.410/140.212 | 62.046/159.101/63.774/161.466 | 1.295/1.418/1.286/1.401 | 1.260/1.232/1.250/1.232 | 1.094/1.243/1.093/1.243 | 1.30/3.09/1.29/2.16 | 1.12/2.68/1.12/2.66 |
| standalone-first-get | 132.562/266.893/134.506/269.077 | 127.934/251.203/129.922/253.268 | 132.132/283.950/133.930/285.974 | 172.191/334.680/174.310/336.899 | 1.344/1.390/1.339/1.388 | 1.379/1.243/1.373/1.242 | 1.347/1.371/1.328/1.368 | 1.14/1.79/1.14/1.79 | 1.07/1.88/1.07/2.17 |
| standalone-open | 180.877/404.069/183.061/406.399 | 181.649/420.450/183.697/422.950 | 178.954/378.676/180.863/380.736 | 182.430/391.124/184.990/393.264 | 1.054/1.082/1.054/1.082 | 0.988/0.940/0.989/0.940 | 1.026/1.092/1.026/1.092 | 1.43/1.26/1.43/1.26 | 1.29/1.70/1.30/1.69 |
| standalone-warm-get | 104.049/290.632/105.177/292.375 | 97.197/246.730/98.238/248.279 | 95.633/209.291/96.575/210.793 | 141.569/273.029/142.846/289.550 | 1.379/1.263/1.375/1.261 | 1.443/1.474/1.445/1.470 | 1.474/1.298/1.472/1.296 | 1.17/3.00/1.18/2.99 | 1.57/1.94/1.57/1.93 |

### classification-repeat

| Case | A (µs) | B (µs) | X (µs) | Y (µs) | Y/A | Y/B | Y/X | A/A max | X/X max |
|---|---|---|---|---|---|---|---|---|---|
| session-classify | 113.482/224.982/113.897/227.942 | 112.976/205.629/113.362/206.505 | 113.462/222.109/113.873/222.756 | 45.135/95.709/45.525/97.166 | 0.397/0.478/0.399/0.478 | 0.400/0.408/0.402/0.421 | 0.400/0.410/0.402/0.414 | 1.06/1.30/1.06/1.32 | 1.65/9.31/1.57/6.78 |
| standalone-close | 48.740/111.412/50.429/112.185 | 50.284/133.580/52.002/141.233 | 56.745/141.143/58.564/147.911 | 62.086/144.013/64.010/149.575 | 1.289/1.408/1.284/1.275 | 1.213/1.283/1.208/1.138 | 1.084/1.022/1.080/1.028 | 1.24/2.31/1.24/2.29 | 1.11/1.64/1.11/1.66 |
| standalone-first-get | 130.819/264.779/132.733/266.998 | 129.236/324.846/131.054/320.754 | 127.278/314.196/129.172/317.272 | 176.219/423.435/178.398/417.675 | 1.363/1.394/1.359/1.370 | 1.425/1.434/1.420/1.401 | 1.349/1.245/1.347/1.247 | 1.10/1.63/1.10/1.62 | 1.11/1.68/1.11/1.67 |
| standalone-open | 178.227/388.730/180.251/391.236 | 175.438/397.201/177.561/399.501 | 171.990/369.680/175.248/371.969 | 188.061/447.575/190.490/450.115 | 1.040/1.193/1.037/1.193 | 1.051/1.089/1.050/1.089 | 1.075/1.131/1.077/1.131 | 1.08/1.84/1.11/1.85 | 1.05/1.23/1.06/1.22 |
| standalone-warm-get | 99.776/247.812/100.799/249.275 | 98.098/263.302/99.096/264.819 | 93.891/229.333/94.882/222.581 | 137.212/283.259/138.663/286.295 | 1.405/1.249/1.407/1.254 | 1.444/1.114/1.443/1.122 | 1.463/1.257/1.461/1.239 | 1.07/1.58/1.07/1.57 | 1.23/2.02/1.23/2.00 |

## Reproduce the rejected variants

Retained experimental patches are in `docs/benchmarks/trishul-snmp-0.7.4/studies/standalone-lifecycle/`
and are **not** runtime changes. In a fresh detached worktree at the measured
X commit, apply only the intended patch. The accompanying tests and probes can
be copied from the final evidence-only child to that worktree. Do not apply the
patches to an active release branch.

* `literal-resolution.patch`: `pytest -q tests/test_standalone_lifecycle.py -k numeric_literal_respects_resolution_policy` passes on X and fails the four cases on this patch. It exercises fresh subprocesses for pre-import and irreversible audit-hook setup.
* `route-all.patch` or `route-nonfinal.patch`: test `-k route_reordering`
  passes both on X, fails both with route-all, and fails the nonfinal case
  with route-nonfinal. For untimed route counts run
  `python -m scripts.probes.standalone_route_counts` on each worktree.
* `session-classification.patch`: on X, apply this patch and commit in a
  detached worktree. Use that new commit as Y; its runtime payload hash should
  match measured Y even if its new commit hash differs. H1 reconstructs wheels
  and validates all payload hashes. Re-run serially only.

```sh
python scripts/benchmark_quartet.py run --repo . \
  --a-wheel "$A_WHEEL" --b-wheel "$B_WHEEL" --x "$X_COMMIT" --y "$Y_COMMIT" \
  --probe scripts/probes/standalone_lifecycle.py --cpu 0 --samples 41 --out study.json
python scripts/benchmark_quartet.py replay study.json \
  --probe scripts/probes/standalone_lifecycle.py
```

Repeat with `--samples 121` and a different output path. The patch is retained
for reproducibility, not offered as an optimization recommendation.

Retained patch SHA-256:

* `literal-resolution.patch`: `a01563c772a05ca69b93d0da8f15664775cd0f1cb97aa9120d2d8405a7946ff6`
* `route-all.patch`: `276db34b85b7c1320b13394aeca539e77ed3f45e03b3ff694ef0f73644ce9601`
* `route-nonfinal.patch`: `9847f0558251912257bc45f7c738d865e59a74c54ff80e454acadafc7d5fa64f`
* `session-classification.patch`: `ee0c13d5a9d4d4f89ed8fe2c76199578cec09d385b5b38903ef485640783ddc7`
