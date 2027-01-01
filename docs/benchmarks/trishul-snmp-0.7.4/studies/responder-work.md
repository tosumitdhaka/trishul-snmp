# Responder work limits and capped bytes (O6)

## Decision

Retain the bytes-only materialization change (O6a) and reachable repeater
state bound (O6b). Do not retain the bounded encoded-prefix buffer (O6c)
or cooperative between-request scheduling change (O6d).

The live byte path previously created a sliced tuple and replacement PDU and
message after fitting a capped response. It now keeps the collected response
and fitted bytes without materializing the retained object prefix. The object
helper still returns a matching truncated object and preserves identity
when the response fits. GET/GETNEXT/SET tooBig, empty envelope, community,
validation, GEN_ERR and public interfaces are unchanged.

Bulk work now prepares only columns reachable under the remaining configured
varbind cap. It performs no repeater preparation when repetitions are zero
or capacity is consumed by non-repeaters. It preserves the fixed-stride
endOfMibView behavior, partial repetitions, per-column progress and original
callback order/errors. No source-callback shortcut was introduced for byte
caps: every original callback is collected before wire encoding, including
any row whose eventual bytes are discarded. Invalid discarded rows still
raise. The existing once-only OID and value encoding and shared OID scratch
buffer from the community encoder study are untouched.

## Exact matched study

A and B are actual published 0.7.2 and 0.7.3 wheels; X is exact then-current
unreleased 0.7.4 after the community decode changes. Three independently
reversible prototypes were measured alone, then the retained A+B work was
measured together (AB). Eight serial studies ran, each with 128 samples per
case per timed launch, eight counterbalanced quartets and eight paired
A/A and X/X control blocks, 466,944 timed actions in total. All strict
replays reproduced their primary summaries byte-for-byte. H1 verified wheel,
source payload, installed package origin and proof; each operation was checked
against exact expected bytes and decoded content outside timing. The normal
wire controls also use independently constructed whole-packet BER oracles.
No concurrent benchmark workers. These are same-host in-process byte-path
measurements, not SNMP network throughput or a portability claim.

The fitting R25 fixture has 25 integer rows / 507 bytes. The equal-output
484-byte cap fixture uses 20-byte strings and returns 12 rows / 476 bytes.
The wider string cap returns four rows / 484 bytes out of 32 original
callbacks. The separate integer cap produces 12 rows / 257 bytes on A and
23 rows / 469 bytes on B/X/Y: this is a correctness/packing observation only,
never a speed comparison. GET1 returns 45 bytes. Other cases include 64
input columns with eight reachable (with/without non-repeaters), zero
repetitions, and mixed non-repeaters. The ordinary encoder control cases
are GET1, RESPONSE25 and a v2c notification. The comparable reproduction
fixture is scripts/probes/responder_work.py; this formatted version preserves
the original fixture IDs and byte proofs (the formatted code is not the frozen measured probe).

| Build | Measured commit | H1 installed payload SHA-256 |
|---|---|---|
| A | `2402b901b3899a38f10c09fd8d7163423e63ee30` | `858b2c8121cdebebb2891a1e5e272f14557760851029f38f23cb9e40b564ead5` |
| B | `6458689a3c2ac7f6f902d695d03af66d651ec919` | `5ae2d5a71983bc47598d5bef3a3daf983af3c5f868b7946ebda2e073f89498ae` |
| X | `364728086c154f6dda7eec93b6ec8860c87c0f54` | `55a8821f60afa45b2e772a1376263dc15edc6a8e60909fb01968c87a698009b5` |
| Y | `d9a015ea2d47f34d3b041e07b8c96426938832e4` | `171408065ab9dc274193f834a0c52cebe1e09619bdc7fa0015b6da523e7dace4` |

Measured X runtime tree `f59ea8fed4cb380e1c2c149a353b5ff69baff6e4` and AB
runtime tree `66d4635a89c91ef47670a6a75e2f1e6e2c25303d` are unchanged
by the documentation/test rebase. AB's freshly rebuilt wheel for the
baseline polling test was byte-identical to its measured wheel
(`2b80895d58f6102c589914cab877737079a8fbe0011ac63c4ee37759821fe039`).
The standalone prototype raw runs and rejected source variants are retained
separately; they are not release artifacts.

## Separate decisions

O6a: 12/476 capped path eliminated both dataclass replacements with unchanged
traced peak. CPU p50 was 0.905x then 0.939x (6/8 paired wins each), against
1.050x and 1.022x maximum X/X drift. The fitting and GET controls did not
show a consistent material regression. No general fitting/latency claim.

O6b: 64 input OID reads dropped to eight when only eight are reachable and
to zero for zero repetitions. Zero-repetition CPU p50 ratios were 0.747x
and 0.764x, 8/8 paired wins in each study. Reachable/wide and non-repeater
cases reduce memory, not a portable speed claim. An isolated cap12 increase
did not reproduce.

O6c: bounded rows preserved all callbacks, OID/value validation and one OID
scratch buffer. Exact BER cutoff oracle passed 54 checks across message,
PDU and list lengths 127/128, 255/256 and 65535/65536. It reduced capped
12-row and wider capped peak allocations, but incurred reproducible
normal-path regression (table below). Untimed call census found three
content-budget inversions even when the original response fits or has
zero rows (X performed none), plus 25 extra row-size encode_length calls
for fitting R25 and seven for the mixed case. Both versions still encoded
exactly the original OIDs and values. For capped cases two envelope splits
were removed; normal-path costs make this prototype inappropriate to ship.
These counts establish actual extra operations, not a decomposition of
the measured time. No retained generic encoder changes.

O6d: an unconditional periodic yield was rejected for compatibility, not
throughput. With five valid locally queued GET requests, a stateful source
scheduled an ordinary call_soon refresh after request four. X and retained
AB completed request five before refresh; the proposal ran refresh before
request five, changing the fifth response despite the same request/callback
order. We did not time the unequal-output candidate. On the exact installed
AB build, three runs of sixteen benign 12-request burst and sparse rounds
(8 R25 GETBULKs and 4 GETs per round, all 204 callbacks verified) yielded
small GET p95 of 2.08–2.23 ms burst and 0.27–0.34 ms sparse. Heartbeat
p95 lag was 0.36–0.62 ms burst, 0.24–0.26 ms sparse and 0.65–0.76 ms idle
(0.5 ms interval; finite small sample counts; host scheduling noise).
These are baseline-only observations, not evidence of scheduling benefit.

## Untimed peak allocations

Five isolated single-action tracemalloc peaks per case; the repeated readings
were identical within a build. Bytes, not cumulative allocation traffic. The
A-only peak matched X; AB retains the B resource reductions. C is not shipped.

| Case | 0.7.2 | 0.7.3 | X | C rejected | AB retained |
|---|---:|---:|---:|---:|---:|
| cap12 | 5733 | 8022 | 5737 | 4005 | 5681 |
| cap4wide | 14163 | 14140 | 10777 | 4392 | 10721 |
| fit25 | 4348 | 4325 | 3845 | 4084 | 3789 |
| get1 | 1274 | 1274 | 1274 | 1274 | 1274 |
| mixed | 2212 | 2212 | 2170 | 2270 | 2114 |
| wide8 | 3480 | 3480 | 3480 | 3480 | 2192 |
| nonrep8 | 3144 | 3144 | 3144 | 3144 | 1968 |
| zero | 2512 | 2512 | 2512 | 2512 | 937 |

## Timing aggregates

Each cell with four slash-separated values is A/B/X/Y, in microseconds.
Paired ratios are the median of the eight within-quartet ratios; no ratio of
aggregated medians is substituted. Ratio groups are Y/A, Y/B, Y/X. X/X
controls provide same-build variability; p95s are often noisy, especially on the
primary joint run. Neither tail-latency improvement nor release-wide speedup
is claimed. Primary/repeat below are distinct launches, not pooled measurements.

Selected standalone decision metrics (CPU p50 and paired CPU p50; wall p50
and CPU p95 paired Y/X and max X/X drift shown for the matching case):

| Study | Fixture | CPU p50 A/B/X/Y μs | CPU paired Y/A,B,X | CPU p50 max X/X | Wall p50 Y/X, drift | CPU p95 Y/X, drift |
|---|---|---|---|---:|---|---|
| O6a primary | cap12 | 138.34/309.85/131.73/119.54 | 0.887/0.385/0.905 | 1.050 | 0.908, 1.050 | 0.948, 1.412 |
| O6a primary | fit25 | 107.86/109.38/111.94/108.31 | 1.000/0.993/1.017 | 1.091 | 1.017, 1.085 | 0.909, 1.752 |
| O6a primary | get1 | 11.74/11.72/11.67/11.63 | 0.986/1.027/1.031 | 1.093 | 1.031, 1.094 | 1.013, 1.824 |
| O6a repeat | cap12 | 140.79/304.25/118.82/114.16 | 0.797/0.406/0.939 | 1.022 | 0.939, 1.022 | 0.945, 1.318 |
| O6a repeat | fit25 | 105.90/105.06/102.24/102.84 | 0.988/0.975/1.001 | 1.045 | 1.002, 1.044 | 1.251, 1.512 |
| O6a repeat | get1 | 11.57/11.42/11.38/11.43 | 0.995/0.998/0.997 | 1.020 | 0.997, 1.023 | 1.172, 3.205 |
| O6b primary | zero | 8.47/8.57/8.34/6.28 | 0.741/0.747/0.747 | 1.068 | 0.740, 1.061 | 0.615, 1.514 |
| O6b primary | wide8 | 41.46/42.01/40.60/39.64 | 0.962/0.949/0.969 | 1.036 | 0.970, 1.035 | 1.079, 1.793 |
| O6b primary | nonrep8 | 39.47/40.39/39.31/37.28 | 0.947/0.912/0.954 | 1.052 | 0.952, 1.050 | 0.925, 1.992 |
| O6b primary | cap12 | 131.44/283.18/122.00/123.21 | 0.926/0.443/1.044 | 1.031 | 1.045, 1.030 | 1.040, 1.195 |
| O6b repeat | zero | 8.50/8.42/7.99/6.17 | 0.725/0.735/0.764 | 1.084 | 0.753, 1.087 | 0.672, 1.988 |
| O6b repeat | wide8 | 41.79/41.21/40.75/39.18 | 0.950/0.967/0.966 | 1.770 | 0.965, 1.758 | 0.858, 2.364 |
| O6b repeat | nonrep8 | 40.05/39.72/40.00/36.24 | 0.916/0.915/0.930 | 1.782 | 0.929, 1.770 | 0.703, 2.007 |
| O6b repeat | cap12 | 137.01/276.81/119.49/119.04 | 0.894/0.440/0.998 | 1.181 | 0.999, 1.179 | 1.112, 1.748 |
| O6c primary | cap12 | 134.27/285.83/121.10/108.88 | 0.798/0.382/0.890 | 1.061 | 0.890, 1.059 | 0.947, 1.671 |
| O6c primary | cap4wide | 231.36/281.74/142.97/121.34 | 0.530/0.444/0.877 | 1.040 | 0.876, 1.041 | 0.930, 1.696 |
| O6c primary | fit25 | 105.79/103.91/103.16/113.92 | 1.087/1.098/1.103 | 1.096 | 1.102, 1.094 | 1.124, 1.241 |
| O6c primary | mixed | 36.92/36.73/37.21/41.63 | 1.118/1.121/1.141 | 1.038 | 1.145, 1.040 | 1.024, 3.123 |
| O6c primary | nonrep8 | 40.63/39.77/39.58/45.21 | 1.112/1.138/1.147 | 1.072 | 1.150, 1.070 | 1.050, 2.104 |
| O6c primary | wide8 | 41.84/41.36/40.66/47.37 | 1.116/1.137/1.147 | 1.046 | 1.147, 1.045 | 1.025, 1.882 |
| O6c primary | zero | 8.50/8.38/8.11/11.93 | 1.403/1.432/1.475 | 1.061 | 1.500, 1.065 | 1.705, 2.087 |
| O6c primary | wire-get1 | 6.41/6.21/6.32/6.50 | 1.021/1.041/1.034 | 1.023 | 1.036, 1.024 | 1.096, 7.212 |
| O6c primary | wire-trap1 | 6.68/6.63/6.41/6.72 | 0.998/1.014/1.049 | 1.051 | 1.056, 1.048 | 0.989, 1.275 |
| O6c repeat | cap12 | 141.18/289.69/120.23/107.26 | 0.750/0.371/0.885 | 1.092 | 0.885, 1.092 | 0.769, 15.306 |
| O6c repeat | cap4wide | 228.70/274.44/142.58/119.60 | 0.543/0.450/0.847 | 1.022 | 0.846, 1.023 | 0.795, 1.597 |
| O6c repeat | fit25 | 104.14/102.91/102.37/114.40 | 1.087/1.085/1.097 | 1.042 | 1.096, 1.041 | 1.190, 1.200 |
| O6c repeat | mixed | 37.35/36.33/35.91/42.23 | 1.129/1.166/1.187 | 1.089 | 1.189, 1.089 | 1.519, 2.189 |
| O6c repeat | nonrep8 | 39.86/39.65/39.41/45.05 | 1.143/1.142/1.165 | 1.064 | 1.167, 1.064 | 1.554, 1.571 |
| O6c repeat | wide8 | 42.14/41.35/40.78/46.25 | 1.136/1.138/1.128 | 1.052 | 1.130, 1.051 | 1.116, 4.378 |
| O6c repeat | zero | 8.82/8.40/7.95/11.78 | 1.325/1.394/1.489 | 1.093 | 1.514, 1.099 | 1.596, 3.973 |
| O6c repeat | wire-get1 | 6.35/6.24/6.15/6.54 | 1.015/1.013/1.053 | 1.050 | 1.054, 1.052 | 1.485, 1.829 |
| O6c repeat | wire-trap1 | 6.69/6.64/6.47/6.75 | 1.023/1.035/1.048 | 1.019 | 1.051, 1.015 | 0.948, 1.529 |

Combined accepted AB: repeat p50 capped path (12/476) 0.943x wall and
0.944x CPU (7/8 paired wins, X/X drift 1.044/1.046x); zero
repetitions 0.771x wall and 0.784x CPU (8/8, drift 1.027/1.032x).
Fitting R25 and small GET controls repeat within observed drift. The
primary run had 1.6–1.9x X/X p50 variation in several responder cases,
so these numbers do not justify a general timing claim.

| AB run | Fixture | Wall p50 A/B/X/Y μs | CPU p50 A/B/X/Y μs | Paired wall p50 Y/A,B,X | Paired CPU p50 Y/A,B,X | Max X/X wall/CPU p50 |
|---|---|---|---|---|---|---|
| primary | cap12 | 134.43/281.50/125.15/114.11 | 135.12/282.75/125.86/114.83 | 0.855/0.405/0.935 | 0.856/0.406/0.934 | 1.666/1.668 |
| primary | cap4wide | 212.59/279.40/142.42/130.47 | 213.48/280.78/143.09/131.11 | 0.614/0.481/0.916 | 0.614/0.481/0.916 | 1.654/1.654 |
| primary | fit25 | 104.32/102.22/104.04/101.99 | 104.95/102.93/104.95/102.86 | 0.980/0.995/0.979 | 0.982/0.997/0.979 | 1.839/1.855 |
| primary | get1 | 10.98/10.94/10.84/10.88 | 11.43/11.37/11.28/11.31 | 0.986/1.000/1.001 | 0.987/0.998/1.002 | 1.084/1.082 |
| primary | mixed | 36.24/35.68/35.47/35.80 | 36.72/36.22/35.97/36.32 | 0.989/0.982/1.002 | 0.990/0.983/1.003 | 1.659/1.662 |
| primary | nonrep8 | 39.04/38.94/38.61/36.28 | 39.59/39.47/39.14/36.79 | 0.930/0.930/0.944 | 0.931/0.930/0.945 | 1.649/1.653 |
| primary | wide8 | 40.62/40.21/40.65/39.10 | 41.17/40.77/41.17/39.62 | 0.961/0.966/0.956 | 0.961/0.966/0.956 | 1.616/1.620 |
| primary | wire-get1 | 5.90/5.85/5.78/5.74 | 6.34/6.28/6.20/6.18 | 0.991/0.991/0.991 | 0.990/0.991/0.993 | 1.051/1.057 |
| primary | wire-response25 | 54.72/53.28/52.47/51.12 | 55.27/53.82/53.07/51.65 | 0.944/0.969/0.978 | 0.945/0.969/0.976 | 1.026/1.028 |
| primary | wire-trap1 | 6.28/6.24/5.90/6.08 | 6.70/6.66/6.32/6.49 | 0.991/0.977/1.028 | 0.994/0.976/1.023 | 1.053/1.052 |
| primary | zero | 8.04/8.08/7.62/6.01 | 8.44/8.53/8.04/6.43 | 0.750/0.733/0.768 | 0.765/0.744/0.777 | 1.684/1.692 |
| repeat | cap12 | 131.31/259.66/118.87/110.36 | 132.00/260.47/119.54/111.00 | 0.846/0.421/0.943 | 0.847/0.421/0.944 | 1.044/1.046 |
| repeat | cap4wide | 205.49/262.18/140.11/130.35 | 206.22/263.31/140.72/130.94 | 0.632/0.492/0.935 | 0.633/0.493/0.936 | 1.041/1.042 |
| repeat | fit25 | 101.94/102.09/101.04/99.85 | 102.57/102.69/101.72/100.60 | 0.976/0.984/0.982 | 0.977/0.985/0.982 | 1.045/1.046 |
| repeat | get1 | 10.99/10.87/11.16/10.97 | 11.45/11.35/11.58/11.41 | 1.003/1.004/0.989 | 1.000/1.004/0.992 | 1.027/1.028 |
| repeat | mixed | 35.70/35.32/36.05/35.95 | 36.22/35.82/36.60/36.48 | 0.997/1.007/0.990 | 0.999/1.007/0.991 | 1.047/1.048 |
| repeat | nonrep8 | 39.19/39.19/38.71/36.26 | 39.72/39.72/39.19/36.81 | 0.923/0.917/0.919 | 0.923/0.918/0.920 | 1.028/1.026 |
| repeat | wide8 | 41.21/40.15/40.04/38.70 | 41.80/40.69/40.57/39.25 | 0.956/0.957/0.974 | 0.959/0.958/0.975 | 1.067/1.069 |
| repeat | wire-get1 | 5.88/5.87/5.90/5.73 | 6.33/6.30/6.34/6.16 | 0.974/1.014/0.992 | 0.976/1.009/0.997 | 1.045/1.043 |
| repeat | wire-response25 | 54.07/53.46/52.45/51.58 | 54.55/54.07/53.01/52.13 | 0.954/0.964/0.986 | 0.956/0.965/0.985 | 1.065/1.067 |
| repeat | wire-trap1 | 6.17/6.04/6.03/5.97 | 6.61/6.49/6.48/6.40 | 0.969/0.991/1.005 | 0.976/0.987/1.007 | 1.097/1.097 |
| repeat | zero | 7.97/7.91/7.61/5.87 | 8.38/8.38/8.03/6.27 | 0.744/0.741/0.771 | 0.755/0.748/0.784 | 1.027/1.032 |

| AB run | Fixture | Wall p95 A/B/X/Y μs | CPU p95 A/B/X/Y μs | Paired wall p95 Y/X | Paired CPU p95 Y/X | Max X/X wall/CPU p95 |
|---|---|---|---|---:|---:|---|
| primary | cap12 | 354.74/838.10/322.40/325.91 | 356.91/841.29/324.18/327.96 | 1.122 | 1.119 | 3.071/3.698 |
| primary | cap4wide | 466.54/624.67/355.57/296.74 | 468.94/627.04/357.95/298.45 | 0.795 | 0.797 | 1.593/1.591 |
| primary | fit25 | 269.03/212.32/257.05/240.85 | 271.04/217.15/258.69/242.43 | 0.871 | 0.871 | 2.499/2.498 |
| primary | get1 | 21.49/22.69/24.84/17.00 | 22.64/23.99/27.14/18.15 | 0.773 | 0.755 | 1.569/1.558 |
| primary | mixed | 100.09/78.82/119.82/77.86 | 101.64/79.80/121.33/81.72 | 0.694 | 0.694 | 1.656/1.667 |
| primary | nonrep8 | 86.71/70.30/101.97/91.47 | 88.39/71.00/104.69/92.77 | 0.961 | 0.931 | 2.076/2.072 |
| primary | wide8 | 83.87/93.01/115.45/86.58 | 85.42/93.88/117.49/87.81 | 0.914 | 0.901 | 4.085/4.384 |
| primary | wire-get1 | 7.91/8.69/9.36/9.63 | 8.86/9.19/10.40/10.50 | 0.918 | 0.905 | 1.167/1.153 |
| primary | wire-response25 | 148.64/118.06/166.65/118.80 | 149.96/120.04/169.51/119.80 | 0.759 | 0.746 | 1.362/1.345 |
| primary | wire-trap1 | 8.12/9.35/8.04/9.04 | 8.90/10.04/8.62/9.67 | 1.170 | 1.174 | 1.944/1.903 |
| primary | zero | 12.33/11.95/14.94/9.95 | 13.56/14.63/15.94/11.89 | 0.576 | 0.600 | 1.631/1.616 |
| repeat | cap12 | 254.18/531.44/248.36/259.09 | 256.18/533.12/250.12/261.93 | 1.033 | 1.034 | 1.199/1.339 |
| repeat | cap4wide | 361.41/465.27/309.56/250.43 | 363.55/467.83/311.54/252.25 | 0.814 | 0.813 | 1.314/1.311 |
| repeat | fit25 | 183.23/203.09/222.53/202.34 | 184.51/204.54/229.14/203.80 | 0.881 | 0.878 | 1.349/1.503 |
| repeat | get1 | 16.35/20.86/21.59/16.64 | 17.26/21.91/23.33/17.72 | 0.833 | 0.813 | 1.183/1.182 |
| repeat | mixed | 63.57/79.13/106.88/81.71 | 64.33/80.00/110.62/83.17 | 0.647 | 0.633 | 2.890/2.883 |
| repeat | nonrep8 | 96.00/121.19/95.87/109.92 | 97.30/122.55/97.20/111.22 | 0.814 | 0.821 | 2.563/2.363 |
| repeat | wide8 | 99.80/106.96/92.57/104.90 | 102.93/113.40/95.69/106.34 | 1.346 | 1.330 | 1.412/1.412 |
| repeat | wire-get1 | 8.14/9.50/9.35/8.23 | 9.48/10.44/10.27/8.94 | 1.033 | 1.033 | 2.056/2.050 |
| repeat | wire-response25 | 117.92/129.99/126.85/91.50 | 119.27/132.01/128.13/92.43 | 0.729 | 0.724 | 4.874/4.423 |
| repeat | wire-trap1 | 9.65/7.74/7.85/9.01 | 10.14/8.26/8.36/9.71 | 1.213 | 1.219 | 1.731/1.744 |
| repeat | zero | 11.46/11.29/12.38/7.73 | 12.45/13.24/13.88/8.42 | 0.702 | 0.651 | 1.596/1.697 |

The H1 raw and replay summaries were retained separately; these digests
identify the exact private artifacts without publishing raw launch traces or
rejected prototype code.

| Study | Raw SHA-256 | Summary and replay SHA-256 |
|---|---|---|
| a-primary | `1efc9f2ec8dba73f4e2bdbaed6f626eddf4cc0d7a5d77c2e097a5c6ca5dc1344` | `8c47b5ec98f88ea0e33dfec6ae7d98bf4580005aa3c5f70543454a52d2b60f8a` |
| a-repeat | `08c854df9b86365528574faf7c1d5582d0cd85c15b5e9493fdea89b41ae7f387` | `6b66475c3141875b9e5a4637ed436698098b924c04d55286f95e667f4ef052b1` |
| b-primary | `221b91891a6904be5a0e71b867b036535dedcf7c391e57ad4cb948d4bbdf392f` | `6922dac7ffc05839e699e5ce92f1c12669045072fc974f9d5c48d07004ed4e1f` |
| b-repeat | `af6f4cd2086f9d39ad9b13ab8e57ecbb16cb5c8d18cc320df5b97aa58a45243a` | `9cfa7581f976b198017d8db8181a330511bbcf01fc9545a3cdd796853acdd781` |
| c-primary | `9d1135406fc290ad992670c0ddc92ada305bbd1a1d1bfd15eef0c1030091f600` | `6a65f961dad8ec2877d7a7550de895f0b738c2285a1ccbf900af7e320848746d` |
| c-repeat | `d437ff3515ce1fe5ca4ff0eb60adade3942b39c5b0d5d8ab137f752498719387` | `e132869d50b2cc7230c6533fc6efbde27178f2d2c5787b72187c0b4ece674bf8` |
| ab-primary | `93c8446244bae77015d31ea5bdaaa6a147a310d9f4eb83146d7e08e8b01634f8` | `712eeafdf97a10f2f947f7dca110a795c2486c625d85fa16d34179c9ae42c07e` |
| ab-repeat | `439bbb77b5190c95820b9de2f3e6e0c363bd746a36c4ba792e5684bd8093ee8c` | `f782403f336adc056bac645d02c28c430eabc2af07e644fdfe6ac41fe8d7d2fd` |

Focused tests exercised ordinary public loopback responder/manager,
identity of the fitting object, exact byte caps, discarded invalid tail,
nonbulk tooBig and empty envelope, zero/one/partial repetitions, callbacks
and error order. No release version, public API or device tests were changed.
