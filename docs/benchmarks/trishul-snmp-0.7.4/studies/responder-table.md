# Responder table candidates: measured no-go decisions

This is an experimental disposition of the table-index and successor proposals,
not a new performance claim for the release. **No responder runtime change is
shipped by this study.** The integration runtime remains the I11 runtime; the
existing source sorting, equality-based deletion, prefix heuristic and public
successor lookup all remain unchanged. The version stays unreleased 0.7.4.

## Conclusions

| Idea | Disposition |
|---|---|
| O7a, monotonic warm append | Rejected: large numeric warm-batch savings, but an admitted int-subclass comparison sees different public state. |
| O7b, immediate-parent refcount index | Rejected: high-cardinality memory cost fails the predeclared ceiling; miss frequency is unknown. |
| O7c, bisect deletion | Rejected: large numeric mid/tail search savings, but an equal accepted target can raise on ordering after dictionary removal. |
| O7d, request-local successor cursor | Rejected: numeric benefit does not beat matched controls; ordinary public callback/comparison behavior can differ even after fixing mutation and method-override guards. |

All timings below are **prototype measurements**, not speedups delivered by the
parent PR. Do not combine results from different candidates into a release-wide
ratio.

### A/C: numeric benefits and compatibility take precedence

The original prototype normalizes the complete batch first, tests the arrival
order of actual new keys and sorts only on disorder; duplicate inputs still
return in arrival order and the last value wins. The revised version preserves
ordinary initial bulk sorting and checks monotonic appends only to a preexisting
catalog. The final delete variant keeps the original remove operation at sizes
<=64, removes an exact leading key directly for larger tables, otherwise uses
bisect followed by equality verification with a fallback. Deletion still shifts
list elements; it is not O(log N) total work.

Instrumented warm 100k catalogs on the original numeric prototype skipped the
whole-list sort of 100,002 keys for two ascending additions; disorder still
sorted 100,004. Baseline 100k middle/tail deletion did 50,003/100,003 equality
comparisons, versus 16/17 ordering comparisons for the initial bisect prototype.
Leading deletion needs only one baseline equality comparison. These are
operation counts, not timing estimates.

The original numeric warm study met its append and mid/tail p50 targets in all
eight matched orders at every size, but failed the front guard at 1.5k and 10k:
paired wall p50 1.164x and 1.125x against median X/X drift 1.011x and 1.017x.
Revised warm append and mid/tail retained the large improvement and the front
batch guard passed. One 100k duplicate-only CPU p95 ratio was 1.608x versus
1.298x X/X drift. A single predeclared targeted repeat (64 samples per launch)
did not reproduce that tail: 1.111x vs 1.386x drift; wall p95 1.103x vs 1.434x.
The repeat's duplicate CPU/wall p50 paired ratios were 1.075/1.078x at 100k, not
an improvement. All twelve cold construction guard shapes were within the
specified guard in the revised study. The actual first-delete 16-row p95 wall
guard was just outside the threshold (1.151x vs drift 1.037x), prompting the one
narrow <=64 baseline-remove fallback. The final matched six-case delete study
passed both mid/tail targets and the tiny/large first guards.

The cold/duplicate study measured the **revised** candidate, not the later full
package. Comparing the revised and final-delete source, only the deletion
branch changed; compiled code objects for the constructor and set_objects were
identical (including constants/names; set_objects co_code SHA-256
`f3f6cf0d9ee9e4e41bdb17a4070467ccb9a4df0118ad0151ed6b379b67d608c8`).
These measurements are intentionally attributed separately.

However, public OID normalization admits integer subclasses. Deterministic
functional differentials on the exact baseline and final numeric prototype
override these positive timing results:

- A: an otherwise ordinary int subclass observes the source through public
  lookup_exact while its ordering comparator is invoked during set_objects.
  On the baseline the newly supplied IntegerValue(3) is already visible to the
  comparator; on the monotonic candidate comparison happens before insertion,
  so it sees None. Both end with the same two sorted keys and value, but the
  public observation differs. Skipping the previous full sort can also omit
  comparisons of already stored int subclasses.
- C: an equal, hash-compatible int subclass is admitted as a deletion target
  but raises RuntimeError on ordering. The baseline equality-based deletion
  succeeds, with the value and key absent (99 keys left). The final bisect
  candidate raises after removing the dict entry, leaving a sorted key with
  no value (100 keys left). Equality fallback after successful bisect is
  insufficient. Retain the baseline list.remove behavior.

A builtin-only optimization would need sound provenance for every stored arc
and incoming key, not just the appended boundary, plus verified behavior under
user-defined callbacks, comparison and error paths. Scanning the retained
catalog or tracking provenance through every mutation changes the work/memory
tradeoff, including cold loads. No such redesigned variant was accepted or
measured; the evidence does not establish that all future optimizations are
impossible.

### B: immediate-parent index is not a default-memory win

An isolated refcount dictionary was constructed from the retained OIDs and
compared to the existing unbundled heuristic on exact hit, bare column, missing
sibling, table root, absent sibling column and unrelated subtree. All
classification outputs matched in both shapes. At 100k in the dense ten-column
shape, a true table-root noSuchObject miss required 200,034 sorted-list reads
(two prefix scans), whereas a disjoint subtree miss required 32 and an exact
hit required none. The potential miss benefit is real, but no production miss
frequency was established.

| Source size | Dense (ten columns) extra retained traced bytes | One scalar per parent extra bytes | Scalar shape extra retained fraction |
| ---: | ---: | ---: | ---: |
| 1,500 | 1,616 | 253,872 | 79.7% |
| 10,000 | 1,936 | 1,495,056 | 75.8% |
| 100,000 | 1,936 | 17,243,024 | 78.2% |

These are GC-collected retained **tracemalloc** deltas for the prototype
dictionary and sliced keys, not process RSS. They exclude future mutation
maintenance, and are workload-shape-dependent. The sparse case fails the
predeclared 10% extra retained-memory ceiling; no default refcount index was
added and no speed ratio was claimed for it.

### D: request-local cursor, generation and reentrant rules

A separate numeric candidate on the final numeric A/C prototype used bounded
positions only for reachable repeater lanes, no cross-request cached values,
structural generation reseek (insert/delete/clear, not pure replacement), and
native exact-source dispatch. A new search is necessary after structural
mutation. On an exact-source proxy and then actual public responder pathway,
functional checks covered duplicate/exhausted/partial/zero/capped cases,
callback insertion/deletion/same-cardinality clear-and-repopulate, replacements,
nested reads, rule errors, method reassignment to another table's **bound
original method**, and method restoration within the delegated rule. The
guard checked both bound-source identity or instance override and native
class method identity; subclass and custom sources (including slotted
objects) used the generic public path. A mutant relying on function identity
alone produced different results on the foreign-bound-method cases; another
mutant omitting reseek changed results after structural mutation. The numeric
prototype passed 61 focused tests including 22 differential responder
scenarios. That is not a proof for all admitted key types.

The actual numeric 64-binding PDU census reduced full bisects from 64 to 2; the
two-column partial three-binding case from 3 to 2, with nonrepeating/single
lookup counts unchanged. The 1.5k fitted bulk median traced peak stayed 9,343
bytes, wide byte-capped peak 48,254 bytes in five separately traced runs.
There is no stable end-to-end numeric PDU improvement: fitted 64-binding
wall p50 paired ratios (1.5k/10k/100k) 1.059/0.986/0.991x, wins 1/5/4 of 8,
versus median X/X drift 1.059/1.054/1.042x. Single GETNEXT p95 wall ratio
1.383x exceeds drift 1.103x and p50 lost all eight orders. Counts do not
justify adding the cursor.

A further deterministic public GETBULK differential demonstrates the key-type
compatibility failure. A SimulationRule arms a custom comparison on a valid
int-subclass OID arc after the first value is returned. The baseline's next
bisect invokes the comparison and the public responder returns GEN_ERR
(status 5, one request binding); the cursor bypasses it and returns four
successful bindings (status 0) without the comparison event. It is also not
enough to increment a generation only after a successful public mutation if
a user-defined comparison can fail after partial source updates. Retain
the public lookup_next path. There is no adopted cursor and no candidate
remeasured on an accepted A/C implementation, since A/C were both rejected.

The three new regression tests exercise only baseline public behavior.

## Method and reproducibility

Each numeric study used the frozen four-arm runner, version 0.7.2 and 0.7.3
actual published wheels A and B (verified against the tagged source package),
and isolated locally built 0.7.4 base X and prototype Y wheels. All 21 warm,
15 cold, three duplicate, six final-delete, and 13 cursor case proofs matched
the four arms in their respective studies. The I01 protocol used 48 measured
launches per study (eight balanced ABXY-order quartets and four paired A/A
plus four paired X/X controls); preflight and verified warmup were not timed.
Runs were serial, pinned CPU 0, CPython 3.12.16 on Linux x86_64. Wall and CPU
time were collected separately. This is a synthetic, stable ten-column table
of 1.5k, 10k or 100k entries (even row indices, 8 actual inserts, 8 duplicate
writes, 4 deletions, 64 returned bulk bindings). The single actual first
delete also uses a 16-key table. Cold loads use sorted/reversed/fixed shuffled
and double-replacement input. Public source results/values/order and complete
PDU request and expected response bytes were checked outside timing; mutations
were restored before each next action. The public responder path uses
handle_request with an in-process datagram fixture, no real device or network
throughput measurement.

Preregistered candidate benefit: consistent direction for >=7/8 paired wall
and CPU p50 results at target sizes with median ratio below the reciprocal of
median X/X drift; non-target guard was no material tail regression (ratio
<=1.10 times median X/X drift). No proof mismatch or timing-only approval is
acceptable. Comparator counterexamples override numeric results.

The consolidated, formatted fixture reproducer is
[`scripts/probes/responder_table.py`](../../../../scripts/probes/responder_table.py).
Copy it locally and set STUDY to warm, cold, duplicate, delete, or cursor,
then run the same installed-wheel quartet harness with an exact base and
candidate, the authenticated A/B wheels and the sample counts below.
The original frozen selections had the probe hashes listed here; the
consolidated reproducer selects those same case definitions but is not the
byte-identical frozen probe. Rejected implementation variants are not shipped;
their aggregate results and identity are retained instead.

## Exact measured arm identities

A: `2402b901b3899a38f10c09fd8d7163423e63ee30` (0.7.2); B: `6458689a3c2ac7f6f902d695d03af66d651ec919` (0.7.3).

- **Original warm numeric prototype** (32 samples/launch, 21 cases, 32,256 timed actions, median worker CPU steal 11.8%):
  - X commit `d9a015ea2d47f34d3b041e07b8c96426938832e4`, runtime tree `66d4635a89c91ef47670a6a75e2f1e6e2c25303d`.
  - Y commit `f7e613fb58ce1262a91ecc3fa7981c94b9fe2604`, runtime tree `cf9374e27f29219f8a2c43e250c890892099881e`.
  - frozen probe SHA-256 `80d2ca88bedcc8a5ca60b31443bdd98962eac95d3e3adbcca3859d8f2a9f4b60`, consolidated STUDY=warm.
- **Revised warm numeric prototype** (24 samples/launch, 21 cases, 24,192 timed actions, median worker CPU steal 13.0%):
  - X commit `a17a44ec72a03d1baaf7b2837b5180d7a07a0b18`, runtime tree `66d4635a89c91ef47670a6a75e2f1e6e2c25303d`.
  - Y commit `ee148d01ec8cd2864cd0567266969e50c826a3c8`, runtime tree `390b36fd0fbc2292ec248475a309a727dc06fc3f`.
  - frozen probe SHA-256 `80d2ca88bedcc8a5ca60b31443bdd98962eac95d3e3adbcca3859d8f2a9f4b60`, consolidated STUDY=warm.
- **Revised cold construction and actual first delete** (5 samples/launch, 15 cases, 3,600 timed actions, median worker CPU steal 11.9%):
  - X commit `a17a44ec72a03d1baaf7b2837b5180d7a07a0b18`, runtime tree `66d4635a89c91ef47670a6a75e2f1e6e2c25303d`.
  - Y commit `ee148d01ec8cd2864cd0567266969e50c826a3c8`, runtime tree `390b36fd0fbc2292ec248475a309a727dc06fc3f`.
  - frozen probe SHA-256 `c340c008a442b74bdaf5d9b863c009d95d58e3528dcf1f1126f79a6ae51b55cf`, consolidated STUDY=cold.
- **Single duplicate-tail repeat** (64 samples/launch, 3 cases, 9,216 timed actions, median worker CPU steal 8.3%):
  - X commit `a17a44ec72a03d1baaf7b2837b5180d7a07a0b18`, runtime tree `66d4635a89c91ef47670a6a75e2f1e6e2c25303d`.
  - Y commit `ee148d01ec8cd2864cd0567266969e50c826a3c8`, runtime tree `390b36fd0fbc2292ec248475a309a727dc06fc3f`.
  - frozen probe SHA-256 `41f630e4471c8b34ba2336022e32b4eea09879267ce57a8c5691df8478851b4c`, consolidated STUDY=duplicate.
- **Final narrow <=64 baseline-remove deletion variant** (48 samples/launch, 6 cases, 13,824 timed actions, median worker CPU steal 6.4%):
  - X commit `a17a44ec72a03d1baaf7b2837b5180d7a07a0b18`, runtime tree `66d4635a89c91ef47670a6a75e2f1e6e2c25303d`.
  - Y commit `784cb78b435ae5b25ce866c33ef8612e359867a4`, runtime tree `125ab8e4d009ded736580cd9f3eb06ed39ccadf6`.
  - frozen probe SHA-256 `3404231130bccd0f5b6827fca1a7182f6bdc2e03d8e9bd91354ab592ac8d634f`, consolidated STUDY=delete.
- **Request-local cursor on numeric append/delete prototype** (64 samples/launch, 13 cases, 39,936 timed actions, median worker CPU steal 8.3%):
  - X commit `784cb78b435ae5b25ce866c33ef8612e359867a4`, runtime tree `125ab8e4d009ded736580cd9f3eb06ed39ccadf6`.
  - Y commit `f65d300a56b1da2c3429d48a0990c506bd0b7693`, runtime tree `f505ddedb9fc2b4be7b1422915258c55f4543e07`.
  - frozen probe SHA-256 `5b4e668cd5f1b3f631ab57a7db77b1d95bca38b0da965a29a7a453fa08b5527b`, consolidated STUDY=cursor.

Total matched timed actions across six studies: **123,024**. These include separate warm, cold, repeat, final deletion, and cursor studies and must not be summed as throughput.

## Aggregate results

Each p50 cell below is the median of eight launch p50 quantiles, in wall/CPU microseconds.
Ratios are the median of **paired** Y/other launch-quantile ratios, not ratios of marginal medians.
X/X drift is the median over its four symmetric paired controls. No meaningful speed claim is made from a ratio within drift; ratios near 1 are not proof of equivalence.

### Original warm numeric prototype

| Case | A p50 | B p50 | X p50 | Y p50 | Y/A p50 | Y/B p50 | Y/X p50 | X/X p50 drift | Y/X p95 | X/X p95 drift |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| append8_10000 | 250.5/252.0 | 248.2/251.1 | 248.3/250.7 | 16.6/17.3 | 0.066/0.069 | 0.067/0.069 | 0.068/0.070 | 1.009/1.027 | 0.044/0.047 | 1.115/1.158 |
| append8_100000 | 2,938.6/2,948.5 | 2,998.0/3,016.2 | 3,128.6/3,138.4 | 21.5/23.7 | 0.007/0.008 | 0.007/0.008 | 0.007/0.007 | 1.071/1.072 | 0.010/0.013 | 1.255/1.254 |
| append8_1500 | 46.4/47.0 | 46.1/47.0 | 46.2/47.2 | 15.4/15.9 | 0.332/0.335 | 0.334/0.338 | 0.334/0.337 | 1.032/1.041 | 0.239/0.345 | 1.352/1.328 |
| bulk64_10000 | 274.8/275.6 | 297.2/298.1 | 285.3/287.7 | 256.5/257.7 | 0.940/0.940 | 0.898/0.898 | 0.933/0.933 | 1.179/1.179 | 0.795/0.796 | 1.428/1.427 |
| bulk64_100000 | 282.3/283.1 | 294.8/295.7 | 287.3/288.3 | 274.7/275.6 | 0.984/0.984 | 1.000/1.001 | 0.966/0.965 | 1.043/1.043 | 0.942/0.954 | 1.236/1.235 |
| bulk64_1500 | 289.1/290.0 | 284.0/285.6 | 264.0/264.7 | 250.8/251.5 | 0.868/0.867 | 0.884/0.884 | 0.952/0.952 | 1.059/1.063 | 0.849/0.851 | 1.386/1.385 |
| delete_front_10000 | 14.2/14.8 | 14.1/14.8 | 14.2/14.8 | 15.8/16.5 | 1.115/1.105 | 1.128/1.118 | 1.125/1.116 | 1.017/1.021 | 0.601/0.603 | 2.313/2.281 |
| delete_front_100000 | 79.4/81.7 | 81.9/84.4 | 83.7/87.2 | 87.4/90.2 | 1.071/1.068 | 1.037/1.033 | 1.044/1.031 | 1.049/1.048 | 0.753/0.754 | 1.427/1.351 |
| delete_front_1500 | 8.5/9.0 | 8.5/8.9 | 8.4/8.9 | 9.8/10.3 | 1.154/1.143 | 1.157/1.147 | 1.164/1.155 | 1.011/1.009 | 1.322/1.261 | 3.214/3.144 |
| delete_midtail_10000 | 708.9/710.5 | 703.4/705.0 | 734.8/736.4 | 12.4/13.0 | 0.017/0.018 | 0.018/0.018 | 0.017/0.018 | 1.057/1.054 | 0.016/0.022 | 1.296/1.295 |
| delete_midtail_100000 | 7,701.0/7,698.6 | 7,878.8/7,885.7 | 8,249.9/8,273.4 | 33.2/35.7 | 0.004/0.005 | 0.004/0.005 | 0.004/0.004 | 1.095/1.095 | 0.007/0.008 | 1.187/1.188 |
| delete_midtail_1500 | 99.7/100.2 | 100.1/100.7 | 99.5/100.0 | 9.5/10.0 | 0.095/0.099 | 0.095/0.098 | 0.095/0.099 | 1.006/1.007 | 0.075/0.080 | 2.113/2.115 |
| dups8_10000 | 15.3/15.9 | 15.2/15.8 | 15.4/16.0 | 15.2/15.8 | 0.993/0.996 | 0.989/0.990 | 0.991/0.994 | 1.013/1.015 | 0.859/0.846 | 2.178/2.098 |
| dups8_100000 | 21.5/24.1 | 20.5/22.8 | 21.3/23.7 | 19.7/21.7 | 0.939/0.931 | 0.946/0.950 | 0.951/0.930 | 1.077/1.088 | 0.791/0.787 | 1.992/1.311 |
| dups8_1500 | 14.2/14.6 | 14.1/14.5 | 14.5/14.9 | 14.4/14.8 | 1.013/1.015 | 1.016/1.011 | 0.993/0.991 | 1.005/1.002 | 0.685/0.682 | 1.880/1.889 |
| get_rootmix_10000 | 3,612.0/3,613.7 | 3,684.5/3,686.1 | 3,691.9/3,693.4 | 3,489.8/3,491.6 | 0.979/0.979 | 0.958/0.956 | 0.965/0.959 | 1.060/1.060 | 0.899/0.855 | 1.240/1.240 |
| get_rootmix_100000 | 33,307.7/33,311.7 | 33,390.5/33,391.6 | 35,677.0/35,680.3 | 32,281.9/32,283.1 | 0.971/0.971 | 0.975/0.975 | 0.943/0.943 | 1.017/1.018 | 0.973/0.973 | 1.153/1.153 |
| get_rootmix_1500 | 967.3/968.6 | 933.7/934.9 | 944.2/945.5 | 855.4/856.4 | 0.938/0.938 | 0.918/0.918 | 0.903/0.903 | 1.121/1.121 | 0.838/0.838 | 1.378/1.379 |
| random8_10000 | 249.2/250.6 | 264.8/266.0 | 255.3/260.3 | 240.3/241.2 | 0.972/0.970 | 0.911/0.916 | 0.924/0.924 | 1.088/1.088 | 0.804/0.804 | 1.474/1.472 |
| random8_100000 | 2,875.0/2,883.3 | 2,773.7/2,780.0 | 3,079.2/3,093.4 | 2,724.5/2,728.9 | 0.951/0.952 | 0.980/0.979 | 0.927/0.926 | 1.057/1.057 | 0.894/0.894 | 1.220/1.224 |
| random8_1500 | 49.9/51.0 | 49.2/49.8 | 49.1/49.8 | 49.0/49.4 | 0.989/0.978 | 0.995/0.993 | 0.994/0.991 | 1.017/1.021 | 0.962/0.963 | 2.393/2.401 |

### Revised warm numeric prototype

| Case | A p50 | B p50 | X p50 | Y p50 | Y/A p50 | Y/B p50 | Y/X p50 | X/X p50 drift | Y/X p95 | X/X p95 drift |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| append8_10000 | 257.9/260.0 | 243.3/245.6 | 249.3/251.3 | 17.1/17.8 | 0.066/0.069 | 0.071/0.073 | 0.067/0.070 | 1.063/1.074 | 0.064/0.068 | 1.204/1.187 |
| append8_100000 | 3,076.6/3,084.0 | 3,060.7/3,066.3 | 2,922.6/2,930.4 | 24.6/27.0 | 0.008/0.009 | 0.008/0.009 | 0.008/0.009 | 1.101/1.100 | 0.008/0.009 | 1.305/1.304 |
| append8_1500 | 46.3/46.9 | 45.7/46.4 | 45.8/46.5 | 15.6/16.1 | 0.337/0.342 | 0.342/0.347 | 0.342/0.347 | 1.020/1.021 | 0.383/0.394 | 1.609/1.614 |
| bulk64_10000 | 282.5/283.4 | 302.4/303.6 | 271.2/272.0 | 264.4/265.2 | 0.913/0.913 | 0.891/0.890 | 0.990/0.990 | 1.117/1.105 | 1.046/1.044 | 1.171/1.171 |
| bulk64_100000 | 301.3/302.2 | 312.5/313.3 | 288.6/289.5 | 291.7/292.5 | 0.997/0.997 | 0.962/0.962 | 1.029/1.029 | 1.143/1.144 | 1.072/1.072 | 1.942/1.939 |
| bulk64_1500 | 306.0/308.7 | 273.5/274.3 | 258.7/259.5 | 287.7/291.2 | 0.932/0.932 | 1.032/1.032 | 1.110/1.113 | 1.388/1.389 | 1.208/1.208 | 2.729/2.726 |
| delete_front_10000 | 14.1/14.8 | 14.0/14.6 | 14.1/14.8 | 14.4/14.9 | 1.022/1.014 | 1.028/1.030 | 1.014/1.015 | 1.024/1.023 | 1.231/1.261 | 1.341/1.362 |
| delete_front_100000 | 86.4/90.1 | 84.1/86.9 | 82.6/85.2 | 80.2/82.2 | 0.917/0.900 | 0.974/0.963 | 0.970/0.967 | 1.089/1.090 | 0.997/0.999 | 1.471/1.441 |
| delete_front_1500 | 8.5/9.0 | 8.5/9.0 | 8.5/8.9 | 8.8/9.2 | 1.023/1.018 | 1.038/1.027 | 1.028/1.029 | 1.016/1.014 | 1.106/1.143 | 1.177/1.277 |
| delete_midtail_10000 | 771.9/774.1 | 680.1/681.8 | 668.3/669.6 | 13.5/14.1 | 0.018/0.018 | 0.019/0.020 | 0.020/0.021 | 1.130/1.131 | 0.019/0.021 | 1.528/1.529 |
| delete_midtail_100000 | 8,495.4/8,503.4 | 7,683.8/7,691.5 | 7,448.7/7,455.1 | 36.2/38.7 | 0.004/0.004 | 0.005/0.005 | 0.005/0.005 | 1.047/1.047 | 0.007/0.008 | 1.331/1.331 |
| delete_midtail_1500 | 99.9/100.4 | 99.7/100.3 | 99.9/100.4 | 10.3/10.7 | 0.102/0.106 | 0.103/0.107 | 0.103/0.106 | 1.002/1.002 | 0.079/0.093 | 1.428/1.428 |
| dups8_10000 | 15.5/16.2 | 15.2/15.8 | 15.2/15.9 | 15.6/16.2 | 1.009/1.014 | 1.026/1.029 | 1.020/1.026 | 1.012/1.010 | 1.069/1.068 | 2.117/2.057 |
| dups8_100000 | 21.8/24.4 | 22.6/25.9 | 20.8/22.9 | 22.0/24.7 | 1.003/1.001 | 0.964/0.945 | 1.061/1.089 | 1.133/1.161 | 1.663/1.608 | 2.728/1.298 |
| dups8_1500 | 14.3/14.7 | 14.4/14.8 | 14.3/14.8 | 14.5/14.9 | 1.019/1.020 | 1.015/1.015 | 1.008/1.007 | 1.014/1.013 | 1.099/1.132 | 1.381/1.376 |
| get_rootmix_10000 | 3,847.4/3,849.1 | 3,694.1/3,697.6 | 3,578.1/3,579.6 | 3,629.4/3,630.9 | 0.989/0.989 | 0.963/0.963 | 0.989/0.989 | 1.087/1.087 | 1.012/1.012 | 1.170/1.170 |
| get_rootmix_100000 | 36,495.9/36,499.7 | 35,202.2/35,202.6 | 31,806.7/31,802.1 | 34,266.0/34,266.6 | 0.925/0.926 | 0.934/0.934 | 1.032/1.032 | 1.082/1.082 | 1.063/1.067 | 1.112/1.099 |
| get_rootmix_1500 | 970.2/971.5 | 935.3/936.5 | 906.7/903.9 | 917.4/918.5 | 0.923/0.923 | 0.984/0.984 | 1.002/1.002 | 1.189/1.189 | 1.114/1.114 | 1.523/1.522 |
| random8_10000 | 257.8/259.9 | 253.3/254.6 | 246.9/248.4 | 246.0/247.0 | 1.003/1.000 | 1.013/1.010 | 1.018/1.017 | 1.055/1.053 | 0.958/0.956 | 1.185/1.183 |
| random8_100000 | 3,153.3/3,162.5 | 3,075.7/3,092.9 | 2,812.7/2,848.3 | 3,036.8/3,053.4 | 1.004/1.004 | 0.974/0.974 | 1.084/1.074 | 1.089/1.089 | 0.918/0.918 | 1.187/1.187 |
| random8_1500 | 48.9/49.5 | 48.9/49.6 | 48.7/49.4 | 49.0/49.6 | 1.007/1.004 | 0.999/0.997 | 1.002/1.002 | 1.013/1.016 | 1.269/1.270 | 1.395/1.395 |

### Revised cold construction and actual first delete

| Case | A p50 | B p50 | X p50 | Y p50 | Y/A p50 | Y/B p50 | Y/X p50 | X/X p50 drift | Y/X p95 | X/X p95 drift |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| cold_mixed_replace_10000 | 39,135.5/39,141.7 | 44,774.2/44,782.7 | 42,548.5/42,624.8 | 42,840.6/42,909.9 | 1.046/1.046 | 0.915/0.915 | 0.863/0.863 | 1.240/1.239 | 0.941/0.941 | 1.174/1.174 |
| cold_mixed_replace_100000 | 622,553.6/622,530.3 | 665,837.5/665,826.2 | 628,624.9/628,533.8 | 625,995.1/625,975.9 | 1.029/1.029 | 0.970/0.970 | 1.016/1.016 | 1.050/1.050 | 1.018/1.018 | 1.074/1.074 |
| cold_mixed_replace_1500 | 4,725.0/4,727.6 | 5,994.3/5,998.7 | 4,600.0/4,603.5 | 5,017.0/5,020.5 | 1.015/1.015 | 0.844/0.844 | 1.069/1.069 | 1.118/1.118 | 1.199/1.199 | 1.553/1.553 |
| cold_reverse_10000 | 20,896.5/20,902.1 | 21,272.2/21,279.8 | 20,961.0/20,969.5 | 21,014.5/21,037.3 | 1.006/1.006 | 0.996/0.996 | 0.999/0.999 | 1.155/1.155 | 0.900/0.900 | 1.364/1.345 |
| cold_reverse_100000 | 290,244.7/290,229.9 | 295,368.7/295,362.9 | 317,565.9/317,569.4 | 282,577.5/282,571.4 | 0.983/0.983 | 0.949/0.949 | 0.902/0.902 | 1.106/1.109 | 0.940/0.939 | 1.122/1.122 |
| cold_reverse_1500 | 2,954.6/2,958.0 | 3,166.2/3,169.0 | 3,206.5/3,209.8 | 2,975.6/2,978.5 | 0.984/0.984 | 0.961/0.961 | 0.951/0.951 | 1.047/1.047 | 0.878/0.881 | 1.310/1.310 |
| cold_shuffled_10000 | 29,907.4/29,335.8 | 28,939.5/28,947.5 | 28,433.8/28,439.5 | 27,845.4/27,847.6 | 0.903/0.921 | 0.984/0.984 | 0.990/0.990 | 1.115/1.114 | 1.013/1.013 | 1.173/1.172 |
| cold_shuffled_100000 | 496,569.4/496,530.8 | 518,492.3/518,485.4 | 502,145.2/501,732.4 | 516,731.1/516,724.7 | 1.051/1.052 | 1.026/1.026 | 1.051/1.051 | 1.134/1.134 | 0.997/0.997 | 1.108/1.108 |
| cold_shuffled_1500 | 3,222.1/3,224.3 | 3,625.3/3,629.2 | 3,399.5/3,402.4 | 3,591.8/3,594.8 | 1.086/1.086 | 0.969/0.969 | 1.038/1.037 | 1.032/1.033 | 1.168/1.168 | 1.137/1.137 |
| cold_sorted_10000 | 21,930.9/21,936.5 | 22,939.1/22,945.0 | 22,685.1/22,691.8 | 23,110.6/23,117.3 | 1.045/1.045 | 0.973/0.973 | 1.032/1.032 | 1.115/1.116 | 0.964/0.973 | 1.081/1.081 |
| cold_sorted_100000 | 285,354.0/284,512.7 | 308,565.3/308,534.8 | 287,963.3/287,959.0 | 280,340.1/280,329.6 | 0.955/0.956 | 0.927/0.927 | 1.008/1.008 | 1.092/1.092 | 0.995/0.995 | 1.070/1.068 |
| cold_sorted_1500 | 2,954.5/2,957.1 | 3,099.7/3,102.1 | 3,352.5/3,356.1 | 2,950.3/2,952.7 | 1.005/1.005 | 0.927/0.927 | 0.876/0.876 | 1.073/1.073 | 0.836/0.835 | 1.069/1.071 |
| first_delete_100000 | 25.9/28.6 | 30.5/33.5 | 26.7/28.8 | 28.3/31.5 | 1.104/1.107 | 0.950/0.960 | 1.042/1.072 | 1.204/1.173 | 1.173/0.956 | 1.566/1.531 |
| first_delete_1500 | 2.4/2.9 | 2.5/3.0 | 2.5/3.0 | 2.5/3.0 | 1.060/1.059 | 1.033/0.981 | 1.028/1.043 | 1.031/1.049 | 0.896/1.020 | 1.140/1.156 |
| first_delete_16 | 2.1/2.5 | 2.2/2.6 | 2.1/2.5 | 2.3/2.7 | 1.096/1.088 | 1.024/1.024 | 1.074/1.080 | 1.035/1.026 | 1.151/1.115 | 1.037/1.032 |

### Single duplicate-tail repeat

| Case | A p50 | B p50 | X p50 | Y p50 | Y/A p50 | Y/B p50 | Y/X p50 | X/X p50 drift | Y/X p95 | X/X p95 drift |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| dups8_10000 | 15.3/15.9 | 15.3/15.9 | 15.1/15.7 | 15.4/16.0 | 1.003/1.002 | 1.007/1.009 | 1.019/1.016 | 1.015/1.016 | 1.034/1.025 | 1.164/1.173 |
| dups8_100000 | 19.6/21.6 | 20.2/22.1 | 19.3/21.1 | 20.9/23.0 | 1.047/1.054 | 1.042/1.042 | 1.078/1.075 | 1.040/1.046 | 1.103/1.111 | 1.434/1.386 |
| dups8_1500 | 14.3/14.7 | 14.4/14.8 | 14.2/14.7 | 14.5/14.9 | 1.005/1.007 | 1.012/1.011 | 1.018/1.018 | 1.013/1.014 | 0.970/0.960 | 2.356/2.275 |

### Final narrow <=64 baseline-remove deletion variant

| Case | A p50 | B p50 | X p50 | Y p50 | Y/A p50 | Y/B p50 | Y/X p50 | X/X p50 drift | Y/X p95 | X/X p95 drift |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| delete_midtail_10000 | 667.0/668.2 | 673.0/674.1 | 678.4/679.7 | 13.5/14.2 | 0.020/0.021 | 0.020/0.021 | 0.020/0.021 | 1.039/1.042 | 0.022/0.023 | 1.129/1.129 |
| delete_midtail_100000 | 7,059.0/7,064.4 | 6,997.8/7,003.9 | 7,036.4/7,043.5 | 35.3/37.7 | 0.005/0.005 | 0.005/0.005 | 0.005/0.005 | 1.021/1.021 | 0.010/0.010 | 1.145/1.145 |
| delete_midtail_1500 | 100.6/101.1 | 100.5/101.1 | 99.5/100.0 | 10.4/10.9 | 0.104/0.108 | 0.104/0.109 | 0.105/0.109 | 1.013/1.013 | 0.080/0.085 | 1.128/1.127 |
| first_delete_100000 | 25.4/28.1 | 23.7/26.2 | 25.0/27.5 | 25.4/28.0 | 1.027/1.010 | 1.067/1.078 | 1.040/1.065 | 1.075/1.089 | 1.359/1.471 | 1.487/1.427 |
| first_delete_1500 | 2.3/2.7 | 2.3/2.7 | 2.3/2.7 | 2.4/2.9 | 1.072/1.069 | 1.053/1.054 | 1.067/1.060 | 1.018/1.028 | 1.035/0.977 | 1.149/1.525 |
| first_delete_16 | 2.0/2.3 | 2.0/2.3 | 2.0/2.4 | 2.0/2.4 | 1.018/1.028 | 1.014/1.023 | 1.006/1.017 | 1.017/1.017 | 0.982/1.040 | 1.018/1.052 |

### Request-local cursor on numeric append/delete prototype

| Case | A p50 | B p50 | X p50 | Y p50 | Y/A p50 | Y/B p50 | Y/X p50 | X/X p50 drift | Y/X p95 | X/X p95 drift |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| append8_10000 | 232.4/234.8 | 234.6/237.0 | 16.9/17.5 | 17.0/17.7 | 0.073/0.075 | 0.073/0.075 | 1.017/1.017 | 1.025/1.028 | 1.038/1.052 | 1.662/1.662 |
| bulk64_10000 | 266.1/266.9 | 262.2/263.1 | 251.2/252.0 | 255.5/256.3 | 0.972/0.972 | 0.971/0.971 | 0.986/0.986 | 1.054/1.053 | 1.228/1.228 | 1.150/1.151 |
| bulk64_100000 | 271.5/272.3 | 273.6/274.3 | 276.3/277.1 | 271.5/272.3 | 0.980/0.980 | 0.968/0.968 | 0.991/0.990 | 1.042/1.042 | 1.184/1.184 | 1.148/1.147 |
| bulk64_1500 | 259.3/260.0 | 263.6/264.3 | 256.5/257.3 | 268.4/269.3 | 1.020/1.020 | 1.020/1.021 | 1.059/1.055 | 1.059/1.055 | 1.091/1.092 | 1.860/1.858 |
| byte_cap_1500 | 478.5/479.5 | 477.0/477.7 | 269.5/270.5 | 281.4/282.2 | 0.615/0.615 | 0.591/0.591 | 1.081/1.080 | 1.062/1.061 | 1.209/1.209 | 1.275/1.274 |
| delete_midtail_10000 | 664.5/665.8 | 663.0/664.4 | 13.2/13.9 | 13.3/13.9 | 0.020/0.021 | 0.020/0.021 | 1.009/1.011 | 1.006/1.008 | 0.929/0.926 | 1.250/1.702 |
| dups8_10000 | 15.1/15.7 | 15.0/15.6 | 15.3/15.9 | 15.4/16.0 | 1.023/1.020 | 1.030/1.034 | 1.014/1.015 | 1.027/1.030 | 1.115/1.118 | 2.809/2.672 |
| first_delete_16 | 2.0/2.4 | 2.0/2.4 | 2.0/2.4 | 2.1/2.5 | 1.048/1.041 | 1.043/1.036 | 1.020/1.024 | 1.005/1.009 | 1.032/1.017 | 1.044/1.032 |
| get1_1500 | 35.3/35.8 | 35.8/36.3 | 35.0/35.5 | 35.6/36.1 | 1.020/1.020 | 1.009/1.009 | 1.035/1.035 | 1.017/1.016 | 1.110/1.108 | 1.229/1.227 |
| next1_1500 | 36.2/36.7 | 36.2/36.7 | 35.3/35.8 | 37.1/37.6 | 0.997/0.997 | 1.020/1.020 | 1.046/1.045 | 1.009/1.009 | 1.383/1.381 | 1.103/1.103 |
| one_rep_1500 | 45.3/45.9 | 45.4/46.0 | 43.6/44.2 | 45.7/46.2 | 1.006/1.006 | 1.016/1.016 | 1.053/1.052 | 1.024/1.025 | 1.021/1.018 | 2.120/2.115 |
| random8_10000 | 236.9/238.4 | 239.4/241.1 | 236.1/237.4 | 237.9/238.9 | 1.007/1.006 | 1.016/1.014 | 1.002/1.003 | 1.104/1.106 | 1.226/1.223 | 1.352/1.344 |
| work_cap_1500 | 48.7/49.3 | 50.7/51.3 | 48.2/48.7 | 51.5/52.1 | 1.065/1.066 | 1.034/1.034 | 1.079/1.078 | 1.021/1.021 | 0.894/0.897 | 1.350/1.348 |


### Representative absolute tail quantiles

Wall/CPU microseconds (A/B/X/Y median launch p95) and true paired p95 ratios.

| Study / case | A p95 | B p95 | X p95 | Y p95 | Y/A p95 | Y/B p95 | Y/X p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| revised-warm: append8_100000 | 4,636.2/4,644.9 | 5,007.6/5,017.3 | 4,124.8/4,137.8 | 31.5/34.1 | 0.008/0.009 | 0.006/0.006 | 0.008/0.009 |
| revised-warm: delete_midtail_100000 | 12,359.8/12,370.4 | 9,923.1/9,975.8 | 9,185.9/9,193.9 | 73.0/77.8 | 0.006/0.006 | 0.007/0.008 | 0.007/0.008 |
| revised-cold: cold_sorted_100000 | 341,313.6/341,312.8 | 333,802.2/333,795.6 | 337,678.4/337,649.4 | 326,437.1/326,421.6 | 0.964/0.964 | 0.958/0.960 | 0.995/0.995 |
| revised-duplicate: dups8_100000 | 40.9/43.3 | 41.1/43.0 | 34.9/39.9 | 37.6/46.0 | 0.883/0.975 | 1.000/1.053 | 1.103/1.111 |
| final-delete: delete_midtail_100000 | 8,779.4/8,786.8 | 8,398.5/8,407.8 | 8,358.4/8,370.6 | 77.4/81.6 | 0.007/0.008 | 0.008/0.008 | 0.010/0.010 |
| final-delete: first_delete_16 | 2.3/2.9 | 2.3/2.8 | 2.3/2.9 | 2.4/3.2 | 1.109/1.150 | 1.080/1.148 | 0.982/1.040 |
| cursor: bulk64_100000 | 406.3/407.5 | 417.7/418.9 | 451.8/453.2 | 538.0/539.4 | 1.142/1.142 | 1.211/1.210 | 1.184/1.184 |
| cursor: next1_1500 | 92.0/92.9 | 85.4/86.3 | 73.1/73.8 | 120.0/121.3 | 1.140/1.141 | 0.810/0.811 | 1.383/1.381 |
