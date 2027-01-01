# Lazy MIB trie and complete-catalog contract (O8)

## Decision

**Keep the existing runtime in 0.7.4.** The deferred-trie prototype was
correct on the focused compatibility suite and reduced retained Python heap
substantially, but failed the predeclared latency guard for a large catalog.
Do not trade a faster symbolic-only opening for those first-use regressions.
The runtime in this child is unchanged from its integration base.

**Keep #51 open.** A mutable directory's optional sidecars cannot prove
module absence or identify every canonical reverse-OID winner. The
counterexamples below are independent of the allocation experiment.

## Trial and method

The local trial kept full sidecar parsing and validation at open, held the
normalized hints without expanding trie nodes, registered loaded records in
the exact-OID map, and expanded the prefix trie on the first longest-prefix
query. Exact hints could still load and retire a candidate without building
the trie. It did not introduce persistent caches, a new format or trust
undeclared completeness. Existing retries, module discovery order, canonical
aliases, imported type/enum resolution and errors remained covered.

| Arm | Version | Exact measurement commit | Wheel SHA-256 |
|---|---|---|---|
| A | 0.7.2 (published) | `2402b901b3899a38f10c09fd8d7163423e63ee30` | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` |
| B | 0.7.3 (published) | `6458689a3c2ac7f6f902d695d03af66d651ec919` | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` |
| X | current 0.7.4 base | `e337cc8324eeb25dd815854e6702e128f77e3942` | `af5d2d17806f3d85569a39f78ef1aacfb9107eb8d31d82f01f211dbc2481761b` |
| Y | rejected 0.7.4 trial | `79d90b0501eb8b42678db332b9476a5c7ee53feb` | `d1d315b2be9a769c01e1331094d4c434f9cbaccd8268a2cf5c462fe2c4b0c964` |

A/B are the actual published wheels, X/Y are separately built from the
exact measurement commits, and payload identity was verified against source.
The final evidence-only child is based on `d490316cf34d6187281a59cd3a44fb18860a7ed7`;
its runtime tree is byte-for-byte the same as X, not Y. The rejected
trial is not the released or merged implementation.

The I01 quartet runner used CPython 3.12.16 on Linux, fixed CPU affinity
and hash seed, eight balanced sequential A/B/X/Y launch orders, four A/A
and four X/X controls, and 20 timed samples per supported case per launch.
Synthetic fixtures have eight object modules with either 64 or 512 scalar
objects each (512 or 4,096 indexed OIDs), one type-only module supplying an
imported enum, a named manifest and unique-OID hints. The probe verifies
complete normalized public results (raw OidMatch including class, type and
matched/suffix OIDs, symbolic values, enum map or absent result). The
standalone first-lookup cases open a new lazy bundle off the clock;
combined cases include opening. Fixtures are prepared outside the timer.
The machine showed scheduler contention, including approximately 9% steal
ticks across the pinned-CPU observation; use paired-control bounds, not
isolated medians. This is not a field-corpus or throughput claim.

Predeclared primary memory gate: >=20% lower median retained traced heap
for open and open+symbol on both catalog sizes. Peak measured separately.
Reject a meaningful public CPU p50, CPU p95 or wall p95 penalty when the
median paired Y/X ratio is >1.10, exceeds the worst corresponding X/X
control drift and at least six of eight pairs lose. Include standalone
first-use cost rather than hide it in combined time. Claims of improvement
require at least six paired wins outside median corresponding control
drift. The complete raw study and matching replay were retained privately;
raw SHA-256
`e52dd1b4d6a1cd76d317e9aab9b16c2bc5e334b8768dabbd5342a2dcadd6686a`,
probe SHA-256
`9a265239ade982b423a72471caa6feae5df74d1bb7153d8c9345390ef3fdd551`.
Both strict replay and the original summary matched exactly.

## Matched timing, all supported cases

Each timing cell lists wall p50 / wall p95 / CPU p50 / CPU p95, in
microseconds, as medians of the eight launch quantiles. Ratio cells give
the **median of the eight true paired ratios** in the same order, not a
division of aggregated medians. Control cells give the maximum of four
same-build larger/smaller ratios. Lower paired ratios favor Y.
N/A means noncomparable: old releases skipped verification of unknown
modules or unindexed descendants, as demonstrated below. Their quicker
but semantically weaker results were not timed.

| Case | A (µs) | B (µs) | X (µs) | Y (µs) | Y/A | Y/B | Y/X | A/A max | X/X max |
|---|---|---|---|---|---|---|---|---|---|
| first_numeric | 627.40/857.78/629.82/860.43 | 625.00/813.02/627.70/815.85 | 714.70/1086.55/717.58/1090.25 | 596.05/842.50/599.06/845.29 | 0.950/0.993/0.951/0.994 | 0.982/1.040/0.982/1.041 | 0.848/0.816/0.843/0.816 | 1.50/2.70/1.50/2.70 | 1.61/3.30/1.61/3.30 |
| first_numeric_large | 4873.41/6004.61/4877.85/6010.23 | 4890.25/6082.55/4893.46/6087.67 | 5024.14/6400.19/5028.57/6438.26 | 4725.83/10793.24/4727.69/10798.13 | 1.015/1.843/1.014/1.843 | 0.950/1.740/0.950/1.739 | 0.934/1.767/0.934/1.766 | 1.16/1.25/1.16/1.25 | 1.15/1.35/1.15/1.35 |
| first_prefix | N/A | N/A | 5471.95/6500.76/5474.98/6503.67 | 5681.66/6818.12/5684.01/6821.12 | N/A | N/A | 1.038/1.098/1.038/1.098 | N/A | 1.12/1.36/1.12/1.36 |
| first_prefix_large | N/A | N/A | 40030.97/51259.64/40036.68/51264.25 | 45265.25/56038.18/45267.42/56042.74 | N/A | N/A | 1.115/1.135/1.115/1.136 | N/A | 1.08/1.21/1.08/1.21 |
| open | 2894.83/3960.53/2897.45/3963.88 | 3134.27/4022.74/3137.17/4026.14 | 3079.09/4803.09/3081.88/4806.03 | 2577.87/3220.89/2580.66/3223.76 | 0.862/0.926/0.863/0.926 | 0.816/0.722/0.816/0.722 | 0.858/0.706/0.858/0.706 | 1.14/1.62/1.14/1.62 | 1.06/1.30/1.06/1.30 |
| open_import_enum | 3539.79/5429.77/3541.96/5431.62 | 3878.08/4972.91/3879.96/4970.04 | 3645.27/4410.01/3647.16/4412.16 | 3158.56/3692.57/3160.37/3696.02 | 0.889/0.659/0.889/0.659 | 0.810/0.726/0.810/0.727 | 0.849/0.803/0.849/0.803 | 1.48/2.15/1.48/2.15 | 1.08/1.40/1.08/1.40 |
| open_import_enum_large | 26782.17/34751.76/26782.31/34621.75 | 27338.30/36135.65/27342.44/36153.77 | 29702.03/40968.72/29703.31/40309.14 | 24045.31/30575.51/24048.80/30597.58 | 0.896/0.905/0.896/0.906 | 0.861/0.874/0.861/0.875 | 0.820/0.761/0.821/0.765 | 1.20/1.71/1.20/1.71 | 1.31/1.87/1.31/1.87 |
| open_known_symbol_miss | 3647.94/4799.98/3650.39/4802.50 | 3809.60/4695.80/3811.56/4697.87 | 3763.26/4976.06/3765.37/4978.67 | 3118.21/3708.60/3120.49/3711.44 | 0.835/0.789/0.835/0.789 | 0.819/0.835/0.820/0.835 | 0.830/0.713/0.830/0.713 | 1.58/1.91/1.57/1.91 | 1.07/1.36/1.07/1.36 |
| open_large | 21931.13/30112.70/21934.88/30135.12 | 22123.87/32272.71/22125.46/32278.43 | 22128.10/31788.68/22133.70/31794.65 | 18666.27/27041.14/18620.92/27045.81 | 0.876/0.859/0.876/0.859 | 0.859/0.835/0.857/0.835 | 0.812/0.776/0.812/0.776 | 1.13/1.41/1.13/1.41 | 1.21/1.27/1.20/1.27 |
| open_mixed | 4411.43/5093.45/4413.75/5095.95 | 4180.40/4811.79/4179.49/4814.03 | 4234.35/5216.92/4236.26/5219.57 | 3839.75/4404.49/3841.94/4407.02 | 0.861/0.852/0.861/0.852 | 0.899/0.881/0.899/0.881 | 0.923/0.823/0.923/0.823 | 1.03/1.64/1.03/1.64 | 1.42/1.73/1.42/1.73 |
| open_mixed_large | 33157.96/44658.85/33162.93/44665.78 | 32575.22/42237.63/32607.87/42237.27 | 33959.22/45111.80/33960.88/45116.40 | 28533.98/37496.14/28538.42/37500.70 | 0.855/0.799/0.855/0.799 | 0.908/0.862/0.908/0.863 | 0.830/0.817/0.830/0.817 | 1.09/1.18/1.09/1.18 | 1.09/1.12/1.09/1.12 |
| open_numeric | 3932.09/5025.39/3934.39/5028.08 | 3609.08/4544.50/3621.74/4547.33 | 3798.93/4337.89/3760.16/4340.76 | 3200.66/3733.14/3202.57/3735.37 | 0.835/0.744/0.835/0.744 | 0.894/0.845/0.894/0.845 | 0.832/0.837/0.832/0.838 | 1.26/3.21/1.26/2.98 | 1.17/2.88/1.17/2.88 |
| open_prefix | N/A | N/A | 9007.36/13226.17/9005.79/13229.70 | 8317.18/10543.23/8314.23/10545.58 | N/A | N/A | 0.948/0.876/0.949/0.876 | N/A | 1.75/1.30/1.75/1.30 |
| open_prefix_large | N/A | N/A | 64484.80/85142.28/64467.43/85146.93 | 65358.68/76968.41/65356.46/76973.07 | N/A | N/A | 1.011/0.963/1.012/0.963 | N/A | 1.13/1.28/1.13/1.28 |
| open_symbol | 3577.48/3859.30/3579.63/3861.84 | 3627.26/4289.04/3629.25/4291.21 | 3545.49/4574.54/3547.41/4578.78 | 3105.38/4311.93/3107.52/4314.51 | 0.866/1.193/0.866/1.193 | 0.874/1.056/0.874/1.056 | 0.902/1.066/0.902/1.066 | 1.21/1.42/1.21/1.42 | 1.12/1.41/1.12/1.41 |
| open_symbol_large | 26842.95/35518.93/26847.54/35524.42 | 27858.41/36899.05/27862.94/36894.19 | 27482.05/38128.29/27486.81/38133.05 | 23684.04/31603.86/23688.10/31608.43 | 0.873/0.866/0.873/0.866 | 0.851/0.856/0.851/0.857 | 0.846/0.830/0.846/0.830 | 1.24/1.49/1.24/1.49 | 1.06/1.10/1.06/1.10 |
| open_unknown_module | N/A | N/A | 8260.78/12481.60/8263.56/12485.50 | 7426.30/8525.32/7402.45/8527.70 | N/A | N/A | 0.895/0.683/0.895/0.683 | N/A | 1.07/1.45/1.07/1.45 |

The two clear gate failures were:

- **4,096-OID first exact numeric lookup:** CPU p95 6,438→10,798 µs;
  paired Y/X 1.766 (8/8 losses; X/X maximum 1.353). Wall p95
  likewise 1.767 (8/8 losses; X/X maximum 1.353). CPU p50 was
  actually lower (paired 0.934); the tail penalty, not a median
  penalty, triggers the guard. The trial avoids the trie for this
  exact path; the study does not isolate the cause of its tail cost.
- **4,096-OID first prefix lookup:** CPU p50 40,037→45,267 µs;
  paired Y/X 1.115 (7/8 losses; X/X maximum 1.077). That standalone
  lookup pays trie construction moved out of open. Combined open+prefix
  CPU p50 ratio 1.012 did not establish an end-to-end penalty.
  That does not erase the first-use regression.

Large open alone CPU median paired ratio 0.812 (8/8 wins), large
open+symbol 0.846 (7/8 wins), and large open+mixed exact traffic
0.830 (6/8 wins). These startup benefits and reduced retained bytes
below are genuine reasons the experiment was considered, not grounds
for ignoring the rejection guards. There is no release speedup claim.

## Untimed read and memory census

Three independently traced samples per operation/arm after garbage
collection; below are the median live/peak traced bytes, with the opened
bundle still retained after discarding the result. The peak includes
opening and the operation (except the open-only row). The separate census
used the identical wheels, whose installed package bytes were independently
checked, and the same fixtures. Every opening read two sidecars;
the following counts are additional module JSON reads on first operation.
Every repeated operation read zero more files.

| OIDs | Operation | Module reads A/B/X/Y | A live/peak (bytes) | B live/peak (bytes) | X live/peak (bytes) | Y live/peak (bytes) |
|---:|---|---|---|---|---|---|
| 512 | open | 0/0/0/0 | 228699/311300 | 228707/311308 | 229227/311324 | 147047/311328 |
| 512 | open_symbol | 1/1/1/1 | 261485/311249 | 261493/311257 | 262013/311273 | 179833/311277 |
| 512 | open_import_enum | 2/2/2/2 | 263469/311198 | 263477/311206 | 263997/311222 | 181817/311226 |
| 512 | open_known_symbol_miss | 1/1/1/1 | 261290/311198 | 261298/311206 | 261826/311222 | 179654/311226 |
| 512 | open_numeric | 1/1/1/1 | 261186/311198 | 261194/311206 | 261301/310865 | 179129/310869 |
| 512 | open_mixed | 3/3/3/3 | 296215/322515 | 296223/322523 | 296381/322729 | 214209/310869 |
| 512 | open_unknown_module | 0/0/9/9 | N/A | N/A | 492875/521927 | 410703/439755 |
| 512 | open_prefix | 1/1/9/9 | N/A | N/A | 492707/521879 | 492719/521891 |
| 4096 | open | 0/0/0/0 | 1823789/2490869 | 1823781/2490861 | 1824047/2490583 | 1181811/2490587 |
| 4096 | open_symbol | 1/1/1/1 | 2089231/2490869 | 2089223/2490861 | 2089489/2490583 | 1447253/2490587 |
| 4096 | open_import_enum | 2/2/2/2 | 2091346/2490869 | 2091338/2490861 | 2091604/2490583 | 1449368/2490587 |
| 4096 | open_known_symbol_miss | 1/1/1/1 | 2089231/2490869 | 2089223/2490861 | 2089489/2490583 | 1447253/2490587 |
| 4096 | open_numeric | 1/1/1/1 | 2089231/2490869 | 2089223/2490861 | 2089393/2490583 | 1447157/2490587 |
| 4096 | open_mixed | 3/3/3/3 | 2356428/2535117 | 2356420/2535109 | 2356590/2535327 | 1714354/2490587 |
| 4096 | open_unknown_module | 0/0/9/9 | N/A | N/A | 3946818/4160531 | 3304582/3518295 |
| 4096 | open_prefix | 1/1/9/9 | N/A | N/A | 3946722/4160555 | 3946734/4160567 |

The trial passed the memory gate: live bytes X→Y fell by 35.9% (open)
and 31.4% (open+symbol) at 512 OIDs, and 35.2%/30.7% at 4,096 OIDs.
Open peak was essentially unchanged: JSON parsing and normalization
still happen immediately. After first prefix lookup and full verification,
live and peak bytes were essentially unchanged. Those observations
explain the optimization's limits. Tracemalloc is not whole-process RSS.

## Why a complete immutable catalog is required for #51

Two pairs of fresh local directories demonstrate different correct
answers for identical sidecar observations, without elapsed-time
measurements.

1. Keep a correct nonempty index naming an ANCHOR object and a manifest
   whose other entry declares WEST. Rewrite its type-only file to
   declare EAST instead of WEST, preserving the file's byte length,
   timestamp and sidecar bytes. The truth of
   `resolve_type("EAST", "State")` changes from absent to present.
   Both published versions returned absent in both generations with
   zero module reads; X and Y matched eager in both, each verifying
   two module files, with no further reads on a repeat. A/B's false
   negatives are not performance comparisons.
2. Keep a truthful named inventory ANCHOR/A/B/C and a correct
   unique-only index containing the parent ANCHOR. A duplicate child
   OID exists in A+C in one generation and B+C in the other.
   No duplicate is indexed. The eager raw canonical owner changes
   from A to B. On a cold public lookup both published releases
   incorrectly chose ANCHOR, and after qualified preload of C chose C
   in both generations. X/Y return A or B correctly, verifying four
   module files once and reading none on subsequent lookup/preload.
   Qualified aliases remain independently accessible.

The focused tests include the equal-size/mtime type-only case and
identical unique-only (empty) index duplicate case. The exact four-wheel
census independently uses the nonempty anchor index above. Any algorithm
that observes only identical sidecars must return the same answer in the
two worlds, so at least one answer would be wrong.

A future producer/store contract would need all of:

- A versioned authoritative catalog of validated *actual* module names
  and paths, including type-only and zero-OID modules; canonical exact
  owners for **every** OID including duplicate groups; prefix behavior
  and iteration order identical to the module records.
- A trusted immutable generation handle that binds the catalog to the
  exact underlying files, with atomic generation publication and the
  opened generation kept alive across later lookups. Self-declared
  completeness, equal name sets, timestamps and manifest-only digests do
  not establish this. Validating every constituent on each open incurs
  those module reads up front, not zero. Producer creation/validation
  also reads its inputs and must be accounted for separately.
- Stale, torn, untrusted, partially described or unsupported generations
  fall back to source-of-truth verification or reject the invalid
  declared format. Do not record unverified absences. Failed reads stay
  retryable and a new generation requires a fresh opened bundle.
  Independently test replacement, malformed records, stale names,
  imports and canonical aliases before claiming a zero-read negative.

Current externally compiled JSON directories do not provide that
generation protocol. No new trust flag, producer format or caching
contract is added; issue #51 remains open.

## Reproduce

Use the retained trusted `scripts/probes/mib_trie.py` with the existing
`scripts/benchmark_quartet.py` and verified published wheels. X/Y
commit identities and measured wheel hashes are above. Y was an unmerged
local trial; the measured prototype is retained privately for audit,
not included in this evidence-only child.

```sh
python scripts/benchmark_quartet.py run --repo . \
  --a-wheel "$A_WHEEL" --b-wheel "$B_WHEEL" \
  --x "$X_COMMIT" --y "$Y_COMMIT" --probe scripts/probes/mib_trie.py \
  --samples 20 --out mib-study.json
python scripts/benchmark_quartet.py replay mib-study.json --probe scripts/probes/mib_trie.py
```

For the untimed census, run each exact wheel in its own clean environment
with `"$WHEEL_PYTHON" -I scripts/probes/mib_trie_census.py "$EXACT_WHEEL"`.
The census checks installed payload members, emits reads, three heap
samples and the indistinguishable-sidecar witnesses. Use only trusted
local probes. The rejected runtime must not be inferred from final child
performance.
