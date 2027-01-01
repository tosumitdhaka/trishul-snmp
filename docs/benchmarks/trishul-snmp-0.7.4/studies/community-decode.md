# Community decode: matched release and candidate study (O5)

## Decisions and scope

All three narrow variants passed their preregistered structural and measured
guards. Only the all-seven-bit OID public decode target has repeated latency
evidence beyond study controls. No fleet, real-device, network throughput,
portable release-wide regression magnitude, or general performance
equivalence is claimed. Public pooled/standalone GETs use an in-process
deterministic normal respondent.

- **O5a:** community-only in-flight requests use the same fully validating
  community decoder directly. No peek if no v3/discovery work is pending;
  the mixed router is unchanged. Correlation, version, peer, community,
  PDU and completion checks remain intact. Normal pooled GETs on BOTH published
  0.7.2 and 0.7.3 already used one redundant version peek (two content slices)
  per response, so this is inherited duplicate work, not a diagnosis of the
  0.7.2→0.7.3 slowdown. X→a removes the extra peek, keeping one complete
  decode; standalone is unchanged. Warm p50/p95 repeat guards did not show
  material repeated losses outside controls. Do not infer a pool speedup:
  combined warm pooled p50 ratios were above unity inside drift.
- **O5b:** builtin immutable bytes with exclusively seven-bit OID content
  and valid arc count use native bytes/tuple operations. Remaining paths
  retain the general decoder, including multi-octet subidentifiers, view
  input, count/range/error checks. Eligible Python tail-append counts on
  public short25 / mixed256 decode changed from 200 / 1,360 to 0 / 0;
  multi-octet base128 calls did not change. Short25 isolated wall/CPU
  paired Y/X = 0.802/0.806 primary and 0.791/0.791 repeat, each winning
  7/8 wall and CPU pairs and each beyond both control maxima. Approximately
  20–21% lower latency in this specific 25-VarBind decoder fixture; no
  portable workload speedup. Multi fallback and warm controls had no
  repeated material losses beyond drift.
- **O5c:** immutable bytes VarBindList traversal uses bounded offsets rather
  than copying list and row containers. Parent limit checks, original length
  parser/error precedence, PDU/row trailing checks and public leaf bytes
  remain; bytes subclasses retain the previous slice path and bytearray/view
  callers the previous view path. Primary C and cleaned C2 used the same
  common-path body; C2 factors out the subclass fallback and passes strict
  lint/types. Target is lower transient storage, not latency. With 256 mixed
  rows (24,204 wire bytes), sequence slices fell from 258 to 1
  (71,944→24,200 logical payload bytes); 517 leaf slices and 22,474 leaf
  payload bytes remained identical, as did held traced result bytes
  (83,301). Peak traced bytes in each of three fresh untimed runs:
  158,143→133,944 (15.3% lower), including exact combined candidate.
  One-row container slices 3→1. These are logical slice-payload sizes,
  **not** allocator-wide copied byte counts or RSS. Timed guards remained
  within study controls; no speed claim.

## Method and reproduction

The quartet verifies installed published wheels A=0.7.2 and B=0.7.3 against
tag content, and builds exact local X/Y wheels. The six isolated contrasts
used runtime 6092aec25fec275dfe12d1f9042cef59e71dcabe; combined X includes
the independently reviewed prior child whose package contents are byte-identical
to that runtime. X and Y refer to each contrast, not release versions.
32 samples per case/launch, eight balanced serial quartets and four
same-build bracketing pairs each for A and X; all nine nonempty proof groups
matched across A/B/X/Y in all seven studies. Warm actual request IDs are
verified for correlation before normalizing into a stable full-wire proof.
Decoder proof independently constructs BER and verifies request ID, status,
version, PDU type, community, ordered typed OID/value data, exact leaf types,
and byte-for-byte re-encoding. Cases: 1/25/256 short OIDs, 25 multibyte OIDs,
25/256 mixed OID and integer/string/opaque/OID/Counter64/TimeTicks payloads,
warm v1/v2c pool GET, warm standalone v2c GET. Independent review also
verified concurrent normal v1/v2c/noAuth-v3 discovery/response completion.

Preregistered guard: repeated p50 loss beyond max(5%, maximum bracketing
same-build drift), and p95 beyond max(10%, maximum p95 drift), both wall
and process CPU. O5b required repeated ≥7/8 paired wall and CPU wins on a
public multibinding case and median improvement beyond controls. O5c required
eliminating ≥1+n enclosing slices and ≥10% peak reduction on 256 mixed rows
in three fresh untimed runs, with no repeated material timed regression.
The unaffected direct short256 decoder p95 in O5a repeat exceeded its
control (wall 1.937 vs 1.746); primary was 1.052 within 4.526 drift, and A
changes only the pool path. This is not a repeated loss. Combined p50/p95
guards were inside controls on all nine cases.

For a clean rerun, run the quartet with the flags below, substituting the
repository, full commits and actual published wheels:

    python scripts/benchmark_quartet.py run --repo REPO --a-wheel PUBLISHED_A --b-wheel PUBLISHED_B --x FULL_BASE_SHA --y FULL_CANDIDATE_SHA --probe scripts/probes/community_decode.py --samples 32 --out RAW.json
    python scripts/benchmark_quartet.py replay RAW.json --probe scripts/probes/community_decode.py

The published probe is the cleaned/typed equivalent of the retained timed
fixture, not its verbatim bytes. All nine proof digests matched before
publication. Its hash differs, so older private raw files must be replayed
against the original retained fixture, not the published reproducer.
Run scripts/probes/community_decode_census.py in fresh wheel-specific
interpreters for untimed counters and separate traced peaks. The exact
three-repeat peak data and all timing runs are CPython 3.12; additionally the
clean census line-count method was checked separately on CPython 3.13
(short25 baseline 200, combined 0), not timed there. Private raw, rejected
patches, and experimental prototype commits are not included in this
change. Local commit IDs identify the exact measured source trees.

Host/runtime: Linux x86_64, CPython 3.12.16, fixed hash seed 0, pinned logical CPU 0. Original timed probe SHA-256: 12dc746e6d3775dd3628384a54903d85e1bbe3cfc03f08e4339b9bf98ff04c19. Published typed probe SHA-256: a04e484101ff1b4e6a593bf797b66d7cc9f951ca5acd8a2b1d31c46e7eaec57a.

Published A/B wheel SHA-256: A: 333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d, B: ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59.

| Study | X commit | Y commit | Raw SHA-256 (strict replay verified) |
|---|---|---|---|
| O5a community path, primary | 6092aec25fec275dfe12d1f9042cef59e71dcabe | 271a4c4b8cec5ee00b351dcc5f69694ff9f4be53 | ecd3aa72690eeec276e82c77aa7ae01e72cd728f7a49d7a43ea4c64f8d6076af |
| O5a community path, repeat | 6092aec25fec275dfe12d1f9042cef59e71dcabe | 271a4c4b8cec5ee00b351dcc5f69694ff9f4be53 | e5a2401ba1a87ef24ee521815589b01f37d1f230c4369166180e7ca8cbb38f9c |
| O5b seven-bit OID path, primary | 6092aec25fec275dfe12d1f9042cef59e71dcabe | 7ca64e8aae5428e030972d3813b695a2fd4bd8b9 | a7be9c41a3aaba632917eb70991b08836495206876088c9711cf59584c6dd09b |
| O5b seven-bit OID path, repeat | 6092aec25fec275dfe12d1f9042cef59e71dcabe | 7ca64e8aae5428e030972d3813b695a2fd4bd8b9 | f3ae72a4b102ad35ddf30204f7d0965d82c93dad5d975a42a72b3b32a6a4858f |
| O5c bounded list prototype, primary | 6092aec25fec275dfe12d1f9042cef59e71dcabe | bebc75db7c4f010501d589921cdfc97b92c184d3 | 056d02ab804f2f472ea435050484f8ca41123a27a35be35d0618071e87d03cfe |
| O5c cleaned subclass fallback, repeat | 6092aec25fec275dfe12d1f9042cef59e71dcabe | 5bef08072c92c12c91df26ddf5fd1480487f204e | 7bf6bfda5febbd8cd0819ee0a9b534dea576ce11d51169122525e9887253ca62 |
| Combined accepted runtime | ba15a1fed39ecae9b56ecd732b85305148c58ac8 | 364728086c154f6dda7eec93b6ec8860c87c0f54 | 787398af2cbdd393943deaef9772e774a199543b67d40417632ba6b31a4bf49c |

## Measured aggregates

p50 clock ratios are median of eight paired launch ratios (wall / CPU),
not ratios of arm medians. p50 A/B/X/Y gives the four median-of-launch
wall p50 values in microseconds; p95 Y/X gives paired wall / CPU p95;
drift p50/p95 gives maximum same-build control ratio across both A and X
pairs (wall / CPU). Wins = Y faster than X in wall / CPU p50 pairs out of
eight. Below 1 favors newer arm. Control drift is substantial, especially
warm and tail readings. Compare with controls before attributing a change.

### O5a community path, primary

| Scenario | p50 A/B/X/Y (µs) | B/A p50 | X/A p50 | Y/A p50 | Y/X p50 | Y/X p95 | drift p50 | drift p95 | wins |
|---|---|---|---|---|---|---|---|---|---|
| decode_mix_25 | 111.55/107.97/151.30/145.61 | 1.012/1.010 | 1.017/1.017 | 1.022/1.020 | 0.975/0.973 | 0.717/0.717 | 1.306/1.302 | 5.679/5.616 | 5/5 |
| decode_mix_256 | 1174.78/1144.52/1709.19/1481.38 | 0.985/0.984 | 1.066/1.066 | 0.954/0.953 | 0.938/0.932 | 0.985/0.985 | 1.321/1.319 | 3.126/3.124 | 6/6 |
| decode_multi_25 | 89.36/88.12/121.84/123.37 | 1.016/1.017 | 0.995/0.998 | 1.003/1.003 | 1.012/1.012 | 1.008/1.008 | 1.909/1.913 | 2.288/2.288 | 2/2 |
| decode_short_1 | 11.74/12.68/13.69/14.63 | 1.000/1.000 | 0.965/0.959 | 0.974/0.974 | 1.013/1.009 | 1.004/0.962 | 1.511/1.527 | 4.982/4.674 | 3/2 |
| decode_short_25 | 73.64/82.31/112.91/112.51 | 1.036/1.039 | 1.125/1.130 | 1.068/1.075 | 1.031/1.035 | 1.031/1.041 | 1.872/1.887 | 5.348/5.331 | 2/2 |
| decode_short_256 | 845.22/819.56/972.83/1061.47 | 1.002/1.003 | 1.032/1.032 | 1.004/1.004 | 1.001/0.996 | 1.052/1.052 | 1.154/1.153 | 4.526/4.520 | 4/4 |
| warm_pool1 | 83.41/102.46/96.20/96.65 | 1.243/1.245 | 1.196/1.192 | 1.117/1.115 | 0.929/0.929 | 0.867/0.867 | 2.483/2.476 | 2.755/2.739 | 7/7 |
| warm_pool2 | 74.42/104.81/108.99/88.09 | 1.237/1.235 | 1.275/1.258 | 1.121/1.120 | 0.976/0.975 | 0.919/0.918 | 1.690/1.697 | 6.577/6.236 | 4/4 |
| warm_stand2 | 73.80/72.29/88.35/68.51 | 0.900/0.901 | 0.977/0.978 | 0.963/0.961 | 0.997/0.996 | 1.115/1.114 | 1.239/1.240 | 6.276/6.219 | 5/5 |

### O5a community path, repeat

| Scenario | p50 A/B/X/Y (µs) | B/A p50 | X/A p50 | Y/A p50 | Y/X p50 | Y/X p95 | drift p50 | drift p95 | wins |
|---|---|---|---|---|---|---|---|---|---|
| decode_mix_25 | 112.21/106.47/105.25/104.14 | 0.966/0.963 | 0.944/0.941 | 0.949/0.947 | 1.012/1.013 | 1.718/1.719 | 1.082/1.086 | 1.754/1.758 | 3/3 |
| decode_mix_256 | 1137.60/1071.70/1079.02/1023.33 | 0.879/0.879 | 0.982/0.982 | 0.892/0.892 | 0.995/0.995 | 0.878/0.878 | 1.149/1.143 | 2.187/2.183 | 4/4 |
| decode_multi_25 | 83.63/84.18/84.56/84.29 | 1.002/1.001 | 0.996/0.996 | 1.002/1.001 | 1.009/1.010 | 0.914/0.913 | 1.051/1.051 | 2.046/2.040 | 4/4 |
| decode_short_1 | 11.38/11.31/10.95/11.82 | 1.025/1.026 | 0.970/0.976 | 1.047/1.049 | 1.096/1.090 | 1.016/0.945 | 1.407/1.419 | 4.384/4.608 | 2/2 |
| decode_short_25 | 75.85/73.43/73.50/77.54 | 1.007/1.008 | 0.964/0.964 | 1.009/1.012 | 1.063/1.066 | 1.017/1.019 | 1.636/1.642 | 2.166/2.161 | 1/1 |
| decode_short_256 | 791.75/741.08/731.24/733.75 | 0.985/0.986 | 0.930/0.930 | 0.937/0.937 | 1.039/1.039 | 1.937/1.936 | 1.180/1.181 | 1.746/1.745 | 3/3 |
| warm_pool1 | 74.99/89.11/87.35/81.66 | 1.182/1.180 | 1.146/1.146 | 1.083/1.087 | 0.958/0.960 | 0.841/0.844 | 1.251/1.248 | 1.560/1.559 | 7/7 |
| warm_pool2 | 71.81/82.30/80.31/79.01 | 1.152/1.150 | 1.156/1.155 | 1.125/1.124 | 0.964/0.965 | 1.238/1.236 | 1.192/1.193 | 7.892/7.850 | 5/5 |
| warm_stand2 | 68.49/63.83/64.11/64.37 | 0.937/0.937 | 0.984/0.984 | 0.954/0.955 | 0.992/0.991 | 0.731/0.756 | 1.097/1.097 | 5.336/5.268 | 5/5 |

### O5b seven-bit OID path, primary

| Scenario | p50 A/B/X/Y (µs) | B/A p50 | X/A p50 | Y/A p50 | Y/X p50 | Y/X p95 | drift p50 | drift p95 | wins |
|---|---|---|---|---|---|---|---|---|---|
| decode_mix_25 | 110.83/112.49/110.97/100.86 | 1.015/1.016 | 1.005/1.027 | 0.925/0.925 | 0.912/0.907 | 0.818/0.819 | 1.735/1.742 | 11.479/11.276 | 8/8 |
| decode_mix_256 | 1203.03/1188.52/1131.59/1019.08 | 0.991/0.991 | 0.942/0.942 | 0.875/0.875 | 0.908/0.908 | 0.888/0.889 | 1.130/1.130 | 1.698/1.696 | 5/5 |
| decode_multi_25 | 87.30/87.74/84.63/87.61 | 1.022/1.022 | 0.985/0.987 | 1.019/1.019 | 1.045/1.047 | 1.174/1.173 | 1.133/1.133 | 6.713/6.684 | 3/3 |
| decode_short_1 | 11.58/11.56/11.43/10.75 | 0.995/0.996 | 0.993/0.992 | 0.950/0.949 | 0.953/0.955 | 1.474/1.583 | 1.120/1.117 | 6.795/6.599 | 6/6 |
| decode_short_25 | 76.19/76.93/76.63/61.87 | 1.023/1.022 | 1.025/1.026 | 0.831/0.833 | 0.802/0.806 | 0.747/0.748 | 1.199/1.209 | 2.406/2.392 | 7/7 |
| decode_short_256 | 846.79/861.05/791.54/672.95 | 1.011/1.011 | 0.909/0.909 | 0.748/0.748 | 0.861/0.861 | 0.875/0.876 | 1.177/1.187 | 1.847/1.845 | 7/8 |
| warm_pool1 | 77.65/89.27/87.06/89.44 | 1.177/1.177 | 1.117/1.119 | 1.150/1.150 | 1.034/1.035 | 1.112/1.112 | 1.588/1.587 | 2.116/2.110 | 2/2 |
| warm_pool2 | 73.02/82.35/81.86/94.45 | 1.136/1.134 | 1.120/1.119 | 1.269/1.269 | 1.154/1.153 | 1.844/1.839 | 1.218/1.217 | 3.621/3.603 | 3/3 |
| warm_stand2 | 68.61/68.07/64.60/70.45 | 0.998/0.998 | 0.946/0.946 | 1.064/1.064 | 1.095/1.095 | 1.510/1.508 | 1.162/1.162 | 3.017/3.011 | 1/1 |

### O5b seven-bit OID path, repeat

| Scenario | p50 A/B/X/Y (µs) | B/A p50 | X/A p50 | Y/A p50 | Y/X p50 | Y/X p95 | drift p50 | drift p95 | wins |
|---|---|---|---|---|---|---|---|---|---|
| decode_mix_25 | 107.36/108.47/112.83/100.58 | 1.013/1.014 | 1.061/1.062 | 0.958/0.961 | 0.872/0.872 | 0.978/0.977 | 1.585/1.584 | 4.573/4.561 | 7/7 |
| decode_mix_256 | 1089.95/1103.10/1146.46/1044.96 | 1.107/1.108 | 1.107/1.107 | 0.927/0.927 | 0.895/0.895 | 0.609/0.609 | 1.219/1.219 | 1.725/1.725 | 8/8 |
| decode_multi_25 | 86.28/84.55/87.25/87.11 | 0.992/0.992 | 1.011/1.011 | 1.025/1.026 | 1.029/1.029 | 1.036/1.037 | 1.313/1.312 | 2.796/2.793 | 3/3 |
| decode_short_1 | 11.26/11.73/11.06/10.50 | 1.030/1.027 | 0.997/0.993 | 0.930/0.927 | 0.928/0.934 | 0.887/0.972 | 1.104/1.112 | 6.173/6.091 | 7/7 |
| decode_short_25 | 74.06/74.59/78.21/61.18 | 1.015/1.014 | 1.049/1.048 | 0.832/0.833 | 0.791/0.791 | 0.755/0.754 | 1.132/1.143 | 4.322/4.498 | 7/7 |
| decode_short_256 | 781.44/759.18/814.60/602.75 | 0.967/0.967 | 1.037/1.032 | 0.758/0.758 | 0.743/0.744 | 0.550/0.585 | 1.504/1.502 | 5.237/5.227 | 8/8 |
| warm_pool1 | 77.31/92.68/88.92/91.32 | 1.119/1.117 | 1.161/1.161 | 1.120/1.119 | 1.007/1.008 | 1.126/1.269 | 1.288/1.306 | 2.533/2.522 | 3/3 |
| warm_pool2 | 75.22/81.12/81.47/86.96 | 1.101/1.100 | 1.125/1.123 | 1.106/1.106 | 1.025/1.026 | 0.682/0.685 | 1.252/1.256 | 3.217/3.192 | 3/3 |
| warm_stand2 | 71.16/70.82/69.24/66.78 | 1.027/1.026 | 0.939/0.938 | 0.944/0.945 | 0.984/0.981 | 1.325/1.499 | 1.720/1.718 | 16.275/16.153 | 6/6 |

### O5c bounded list prototype, primary

| Scenario | p50 A/B/X/Y (µs) | B/A p50 | X/A p50 | Y/A p50 | Y/X p50 | Y/X p95 | drift p50 | drift p95 | wins |
|---|---|---|---|---|---|---|---|---|---|
| decode_mix_25 | 113.98/104.83/115.53/104.34 | 0.939/0.936 | 1.024/1.026 | 0.956/0.954 | 0.912/0.910 | 0.583/0.584 | 1.344/1.343 | 5.120/5.104 | 6/6 |
| decode_mix_256 | 1184.78/1128.51/1114.39/1176.05 | 0.980/0.980 | 0.946/0.948 | 0.974/0.974 | 1.030/1.031 | 0.956/0.956 | 1.337/1.338 | 3.109/3.101 | 4/4 |
| decode_multi_25 | 87.37/86.16/84.57/84.07 | 0.980/0.980 | 0.998/0.998 | 0.962/0.961 | 0.977/0.978 | 0.915/0.914 | 1.047/1.047 | 4.268/4.250 | 4/4 |
| decode_short_1 | 11.32/11.57/11.07/11.30 | 1.022/1.021 | 0.956/0.959 | 0.998/0.989 | 1.034/1.032 | 1.186/1.417 | 1.055/1.055 | 2.527/4.149 | 1/1 |
| decode_short_25 | 77.63/76.57/74.60/74.47 | 0.949/0.946 | 0.963/0.962 | 0.950/0.948 | 0.999/1.000 | 1.150/1.149 | 1.074/1.074 | 4.034/4.012 | 4/4 |
| decode_short_256 | 859.31/811.99/846.07/738.06 | 0.985/0.986 | 1.028/1.029 | 0.840/0.839 | 0.898/0.898 | 1.064/1.064 | 1.360/1.360 | 3.698/3.693 | 5/5 |
| warm_pool1 | 82.43/90.65/84.90/94.81 | 1.112/1.110 | 1.046/1.048 | 1.062/1.059 | 1.133/1.133 | 1.210/1.245 | 1.371/1.371 | 2.191/2.263 | 2/2 |
| warm_pool2 | 74.76/81.76/81.42/84.63 | 1.107/1.104 | 1.089/1.089 | 1.121/1.120 | 0.993/0.993 | 0.931/0.899 | 1.539/1.535 | 3.958/3.944 | 4/4 |
| warm_stand2 | 72.96/66.21/67.18/68.22 | 0.938/0.939 | 0.963/0.963 | 0.928/0.928 | 1.062/1.060 | 1.548/1.540 | 1.253/1.254 | 1.827/1.820 | 3/3 |

### O5c cleaned subclass fallback, repeat

| Scenario | p50 A/B/X/Y (µs) | B/A p50 | X/A p50 | Y/A p50 | Y/X p50 | Y/X p95 | drift p50 | drift p95 | wins |
|---|---|---|---|---|---|---|---|---|---|
| decode_mix_25 | 109.24/107.67/106.29/104.12 | 0.978/0.975 | 0.987/0.985 | 0.940/0.939 | 0.966/0.966 | 0.988/0.991 | 1.307/1.308 | 5.371/5.356 | 5/5 |
| decode_mix_256 | 1069.38/1077.86/1093.21/1041.18 | 0.930/0.930 | 1.020/1.019 | 0.913/0.913 | 0.974/0.973 | 1.019/1.022 | 1.703/1.703 | 2.791/2.749 | 5/5 |
| decode_multi_25 | 85.25/87.23/86.75/82.22 | 1.005/1.005 | 1.008/1.010 | 0.962/0.962 | 0.988/0.988 | 1.029/1.031 | 1.376/1.384 | 4.999/4.980 | 5/4 |
| decode_short_1 | 11.31/11.36/11.11/11.09 | 0.980/0.978 | 0.975/0.978 | 0.975/0.977 | 0.986/0.988 | 1.352/1.824 | 1.477/1.497 | 8.082/8.029 | 5/5 |
| decode_short_25 | 75.67/75.57/75.97/72.34 | 0.989/0.989 | 0.971/0.969 | 0.949/0.949 | 0.959/0.961 | 1.178/1.180 | 1.148/1.161 | 5.469/5.447 | 7/7 |
| decode_short_256 | 789.20/754.12/798.99/762.23 | 1.001/0.987 | 0.949/0.951 | 0.982/0.999 | 1.044/1.045 | 1.246/1.283 | 2.043/2.044 | 10.645/10.608 | 3/3 |
| warm_pool1 | 76.11/91.52/89.19/82.31 | 1.199/1.199 | 1.108/1.108 | 1.136/1.137 | 0.944/0.943 | 0.831/0.833 | 1.167/1.170 | 7.336/7.289 | 5/5 |
| warm_pool2 | 72.39/83.05/82.69/80.15 | 1.181/1.175 | 1.129/1.128 | 1.103/1.092 | 0.941/0.941 | 0.827/0.827 | 1.293/1.287 | 2.004/2.001 | 6/6 |
| warm_stand2 | 74.71/68.28/66.31/63.46 | 0.858/0.860 | 0.880/0.879 | 0.847/0.846 | 0.970/0.970 | 0.862/0.864 | 2.420/2.415 | 6.560/6.533 | 6/7 |

### Combined accepted runtime

| Scenario | p50 A/B/X/Y (µs) | B/A p50 | X/A p50 | Y/A p50 | Y/X p50 | Y/X p95 | drift p50 | drift p95 | wins |
|---|---|---|---|---|---|---|---|---|---|
| decode_mix_25 | 105.15/113.75/105.38/98.32 | 1.069/1.072 | 0.996/0.999 | 0.940/0.943 | 0.931/0.932 | 1.329/1.326 | 1.130/1.135 | 6.985/6.927 | 6/6 |
| decode_mix_256 | 1139.57/1090.89/1053.25/1040.40 | 1.050/1.045 | 0.945/0.945 | 0.922/0.922 | 0.995/0.995 | 1.000/1.000 | 1.526/1.523 | 1.688/1.686 | 4/4 |
| decode_multi_25 | 83.95/86.29/85.94/87.71 | 1.023/1.026 | 1.019/1.021 | 1.043/1.051 | 1.019/1.019 | 1.212/1.317 | 1.072/1.076 | 11.894/11.774 | 3/3 |
| decode_short_1 | 11.10/11.52/10.91/10.68 | 1.023/1.024 | 0.979/0.979 | 0.960/0.963 | 0.933/0.934 | 0.883/0.890 | 1.223/1.233 | 6.053/5.867 | 7/7 |
| decode_short_25 | 77.45/74.51/74.54/60.50 | 0.984/0.980 | 0.998/0.998 | 0.796/0.798 | 0.814/0.819 | 1.092/1.094 | 2.552/2.678 | 11.800/11.496 | 8/8 |
| decode_short_256 | 732.77/771.48/822.17/625.35 | 1.057/1.057 | 1.091/1.090 | 0.805/0.803 | 0.784/0.785 | 0.678/0.678 | 1.251/1.253 | 1.884/1.882 | 8/8 |
| warm_pool1 | 77.98/87.64/85.94/91.38 | 1.118/1.118 | 1.114/1.116 | 1.148/1.134 | 1.069/1.069 | 1.226/1.225 | 1.352/1.358 | 3.229/3.213 | 2/2 |
| warm_pool2 | 74.62/80.45/79.01/82.49 | 1.099/1.099 | 1.095/1.094 | 1.099/1.100 | 1.060/1.061 | 0.969/0.969 | 1.135/1.134 | 1.485/1.483 | 2/2 |
| warm_stand2 | 72.17/66.30/66.98/65.70 | 0.949/0.949 | 0.913/0.913 | 0.968/0.969 | 1.034/1.034 | 0.947/0.948 | 1.088/1.087 | 2.322/2.314 | 3/3 |
