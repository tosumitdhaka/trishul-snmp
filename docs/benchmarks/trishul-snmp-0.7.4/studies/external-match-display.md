# Displaying an external scalar-instance OID match

A match returned by one bundle can be passed directly to another bundle's
`display_match()` or `display_symbolic_from_match()`. The caller need not
warm the receiving registry with a numeric lookup. In the two-module fixture,
the exact match is the structural name `A-MIB::stateInstance`, but the display
policy should render `A-MIB::state.0`. The previous candidate X returned the
raw name cold, or `Z-MIB::state.0` after the later-sorting owner was preloaded.

The correction verifies the remaining modules when the scalar parent is not
indexed, before choosing between the raw match and the canonical parent. A
valid indexed scalar still needs only its owner's module. A single-arc root
`0` has no possible scalar parent and performs no module reads. This does **not**
establish zero reads on a cold catalog miss; #51 stays open.

## What was checked

Both Z-MIB and A-MIB define the structural alias at O.0; Z precedes A in
the manifest. In the empty-index case both define scalar `state` at O; in
the misc-index case a third module has an unrelated unique OID. In the
indexed case only A defines the scalar at O, also indexed. The index lists
every unique OID and omits duplicates. All matches are obtained from a
separate eager registry. The [16 public regression cases](../../../../tests/test_external_match_display.py)
also cover retry after a parse failure, order, a preloaded scalar competing
with an explicit canonical hint, repeated display and a single-arc root.

Untimed module-file reads, collected separately on freshly installed wheels;
counts are **open / first display / repeat**, excluding manifest and index.
Both display methods gave identical names and read counts.

| Cold catalog | A/B (published) | X (before) | Y (corrected) |
|---|---|---|---|
| Indexed scalar | 0/1/0, correct | 0/1/0, correct | 0/1/0, correct |
| Empty index | 2/0/0, correct (eager open) | 0/0/0, **wrong** raw alias | 0/2/0, correct |
| Nonempty index omits parent | 0/0/0, **wrong** raw alias | 0/0/0, **wrong** raw alias | 0/3/0, correct |

After preloading Z, Y reads just the remaining one/two files in the empty/misc
catalogs. On the same misc fixture, A/B/X all display the wrong
`Z-MIB::state.0` after preload; X also does so on the empty fixture. A/B had
already read both empty-index modules at open. With the indexed parent,
preloading Z costs one read and first display costs one additional read on
all four builds. None reread a module on settled repeat.

## Matched timings

CPython 3.12.16 Linux x86-64. Purely local disk catalogs, one isolated,
pinned installed wheel at a time. Logical CPU 4 then 6, eight rotated/reversed
four-arm orders bracketed by four A/A and four X/X control pairs per placement;
12 timed calls per supported case per launch, preflight and warmup excluded.
Cold rows include lazy open plus the named operation; settled rows reuse a
fully loaded receiving registry and time the helper alone. Fixture creation,
external match acquisition, object disposal and answer verification are outside
the timer. The oracle checks the full match record or the exact symbolic string,
not just nonempty output. Incorrect outputs are not timed. An eager open for
an empty index is a different contract even when the name agrees; no ratio
to a lazy arm is reported for that row.

Actual timed calls per placement: A 1,344, B 672, X 960, Y 864; **7,680** across both placements, including controls.

A/B/X/Y are median-of-launch wall p50, in µs. Ratios are medians of paired
block ratios rather than quotients of the displayed aggregates. A/A and X/X
are largest symmetric within-build wall-p50 drift. N/A denotes a wrong answer
(no timing), a different open contract (no comparison), or no control samples.

### Logical CPU 4

| Case | A | B | X | Y | Y/A | Y/B | Y/X | Y/X CPU p50 | Y/X wall p95 | A/A, X/X max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cold indexed positive | 282.70 | 270.04 | 273.46 | 273.34 | 1.043 | 1.023 | 1.025 | 1.025 | 1.062 | 1.237, 1.233 |
| cold indexed match | 281.11 | 270.29 | 284.33 | 257.21 | 0.926 | 0.948 | 0.904 | 0.904 | 0.652 | 1.628, 1.161 |
| cold indexed symbol | 283.37 | 273.74 | 269.53 | 260.07 | 0.887 | 0.945 | 0.975 | 0.975 | 1.400 | 1.122, 1.172 |
| settled match | 2.30 | 2.32 | 2.56 | 2.37 | 1.034 | 1.013 | 0.919 | 0.948 | 0.859 | 1.051, 1.187 |
| settled symbol | 2.59 | 2.59 | 2.58 | 2.62 | 1.015 | 1.006 | 1.008 | 1.031 | 0.984 | 1.047, 1.025 |
| cold empty match | 272.65 | 279.61 | N/A | 265.46 | N/A | N/A | N/A | N/A | N/A | 1.414, N/A |
| cold empty symbol | 276.97 | 265.59 | N/A | 266.63 | N/A | N/A | N/A | N/A | N/A | 1.357, N/A |
| cold misc match | N/A | N/A | N/A | 353.93 | N/A | N/A | N/A | N/A | N/A | N/A, N/A |
| cold misc symbol | N/A | N/A | N/A | 363.44 | N/A | N/A | N/A | N/A | N/A | N/A, N/A |

Pinned CPU steal across measured workers: 5/116 ticks (4.3%).

### Logical CPU 6

| Case | A | B | X | Y | Y/A | Y/B | Y/X | Y/X CPU p50 | Y/X wall p95 | A/A, X/X max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cold indexed positive | 306.24 | 274.73 | 259.67 | 286.13 | 1.001 | 1.090 | 1.035 | 1.036 | 1.148 | 1.419, 1.626 |
| cold indexed match | 295.42 | 269.10 | 268.82 | 276.56 | 1.014 | 1.023 | 1.019 | 1.020 | 1.365 | 1.321, 1.324 |
| cold indexed symbol | 264.01 | 265.81 | 244.92 | 266.88 | 1.047 | 0.992 | 1.097 | 1.097 | 1.454 | 1.299, 1.173 |
| settled match | 2.32 | 2.33 | 2.45 | 2.29 | 0.997 | 0.990 | 0.958 | 0.974 | 0.848 | 1.733, 1.854 |
| settled symbol | 2.63 | 2.58 | 2.58 | 2.61 | 0.984 | 1.018 | 1.005 | 1.021 | 0.993 | 1.027, 1.320 |
| cold empty match | 283.40 | 303.83 | N/A | 263.49 | N/A | N/A | N/A | N/A | N/A | 1.488, N/A |
| cold empty symbol | 261.58 | 254.70 | N/A | 267.87 | N/A | N/A | N/A | N/A | N/A | 1.493, N/A |
| cold misc match | N/A | N/A | N/A | 388.20 | N/A | N/A | N/A | N/A | N/A | N/A, N/A |
| cold misc symbol | N/A | N/A | N/A | 360.24 | N/A | N/A | N/A | N/A | N/A | N/A, N/A |

Pinned CPU steal across measured workers: 20/126 ticks (15.9%).

**Interpretation:** all comparable Y/X wall-p50 movements stayed within the
matching X/X variation. Settled-symbol CPU p50 on logical CPU 4 was 1.031× X,
slightly beyond the matching 1.022× X/X control maximum; the excess was not
repeated on CPU 6 (1.021× versus 1.314× control). Indexed external-match wall
p50 changed direction between placements; indexed-symbol wall p95 was higher
on both. These small, shared-VM runs do not establish a throughput improvement,
equivalence or a portable tail regression. The extra cold reads buy verification of the canonical answer;
a wrong answer is not a faster implementation of that operation.

## Identities and reproduction

| Arm | Exact measured commit | Installed wheel SHA-256 |
|---|---|---|
| A (0.7.2) | `2402b901b3899a38f10c09fd8d7163423e63ee30` | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` |
| B (0.7.3) | `6458689a3c2ac7f6f902d695d03af66d651ec919` | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` |
| X (0.7.4) | `112c9fe380252a56cabf99174c6b88dda9886b25` | `0fb1598e664c4e8c7e332012c3a5420cb4586c9367896dca5bb8d46ddac4d36c` |
| Y (0.7.4) | `3a9d5371b6038cf8efcb22ba63f393a46fb3a237` | `9a5c615261640bc7747de27b88be4a0065e745e34fd9c3c6126bd7d4829bef26` |

Use the [quartet runner](../quartet-replay.md) and this
[frozen probe and untimed read census](external-match/probe.py.txt);
no devices, sockets or downloaded MIBs are required. For each placement set
`--samples 12`, `--cpu 4` or `--cpu 6`, and `--probe
docs/benchmarks/trishul-snmp-0.7.4/studies/external-match/probe.py.txt`; supply the A/B published
wheels and the full X/Y **commit IDs** above to `--x` and `--y`.
Replay the saved raw result with the same probe. The read census is a
separate `census()` invocation with each installed package, not part of the timer.

Probe SHA-256: `5be6c33d904f9d81114c94a75f055913badfca1e78fec1d3e3fde095a1aec202`. Both independent replays matched their original summaries byte for byte.
