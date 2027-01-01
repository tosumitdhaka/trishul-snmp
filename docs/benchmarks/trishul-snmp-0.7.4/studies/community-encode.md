# Community encoder: body copy and row OID payload allocation (O4)

## Decision

Keep both isolated changes after testing each alone and together. The envelope
change removes exactly one full-body immutable copy per message; the row builder
removes the per-row name-payload immutable copy and uses one private bytearray
for all rows. A zero-row built-in tuple takes the empty fast path. A later
[compatibility correction](varbind-tuple-compatibility.md) keeps tuple subclasses
on their original iteration path. Public outputs remain immutable bytes. Neither change caches OIDs or makes a second OID pass.

The acceptance target registered before timing was removal of an explicit
message-body freeze, and for N nonempty rows removal of N name-payload bytes
constructions and N−1 net Python bytearray objects, with CPU/p95 guards.
Bytearray.clear() may still allocate or release backing storage: these are
explicit Python construction counts, not total allocator events.

At 25 integer rows the combined implementation was 3.6% and 4.2% faster by
within-quartet median wall-p50 ratio in primary and repeat studies, respectively;
CPU-p50 moved similarly. In the repeat, paired wall/CPU p95 ratios were
0.997/0.998. The 20-row paired wall-p50 ratio was 0.965/0.960. The OID-value
sentinel was essentially unchanged, and the 8 KiB OCTET case was 0.977/0.973.
The primary v1-trap and 25-row tail increases did not reproduce. No portable
throughput or improved-tail claim follows from this small in-process study.
V1 trap encoding remains slower than 0.7.2: EO repeat Y/A wall-p50 was 1.317
while Y/B was 0.991 and Y/X was 0.998. That historical difference was already
present in B and X; these changes neither introduced nor resolved it.

All 10 independently specified complete byte fixtures matched in all published
and candidate builds. Empty, short/long/short OID row and OCTET payload BER
length boundaries (127/128, 255/256, 65535/65536) and the existing codec, v1/v2c
notification, and bulk truncation tests passed (141 focused tests separately on
E, O and EO). Public value/OID constraints and validation order are unchanged.
This is not an SNMPv3, crypto, device, transport or network-throughput study.

## Method and measured identities

A=published 0.7.2; B=published 0.7.3; X=exact then-current unreleased 0.7.4
integration; E=envelope only; O=OID scratch only; EO=combined. E/O/EO are the Y
arm of their respective quartet. The X commit includes prior changes; it is not
the original parent-PR candidate. Y commits below were local measurement commits;
if a hosted/rebased child differs by documentation/tests/CI, compare runtime
package digests rather than claiming its commit ID was timed.

The final child was rebased onto package-gate integration
`9c1145022d417266cdc9f15d011a42caf25e2c33` (CI/tooling only).
Its base and final child runtime trees are byte-identical to measured X and EO
(Git tree hashes `744525c116ad672539040b94f3b6a03c09367ae5` and
`5be3bc4f4bc9550f9506ab0a257685f3692184b1`, respectively). Freshly rebuilt
0.7.4 wheels for this rebased base and child were also byte-identical to the
measured X and EO wheels. No timings were attributed to a different runtime
payload or collected concurrently.

The same H1 runner checked published wheel identity, source payload and installed
package identity before measurements, serial counterbalanced quartet launches and
A/A + X/X controls. Every action output was independently compared with its
complete golden bytes outside timing (not merely round-tripped).
Linux x86_64, CPython 3.12.16, AMD EPYC 7763 64-Core Processor; pinned CPU 0,
1,000 samples per case per timed launch, eight quartets and eight paired control blocks. Each study contains 480,000 timed ops (1,920,000 across four). No timing overlapped other benchmark workers.

| Arm | Commit | Wheel SHA-256 | Installed package SHA-256 (H1 payload digest) |
|---|---|---|---|
| A | `2402b901b3899a38f10c09fd8d7163423e63ee30` | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` | `858b2c8121cdebebb2891a1e5e272f14557760851029f38f23cb9e40b564ead5` |
| B | `6458689a3c2ac7f6f902d695d03af66d651ec919` | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` | `5ae2d5a71983bc47598d5bef3a3daf983af3c5f868b7946ebda2e073f89498ae` |
| X | `1563f2dca10e0f6682beb1864a44d5e23ff2cbad` | `3230fca9a831dee97be2023d49462108c5a92a3b9c6bbafd4010b67b31a8a851` | `fb3d4c2e1a47b0f89998f96b147e504499cf789792d6c8c452bb432f9eefe608` |
| E | `e113156666dae85460abd702c52725efd143cd8b` | `5b53f1956882bb174ed34bf141028e0d6b61219aa99b16b8c996d64888b8ed48` | `d6284c46bc410544d61cfc9ea579881c124cc0595b3726913df1049fb33d70cf` |
| O | `973bf05faee2aec69e162d4a5092a48f2b635821` | `3d0af29e9b6a9d597de46920007bdde5c7665c4737e7d48bed229da7a7ceed3b` | `1afebd613502c137995f09d4ed73885020866aee79262a986a86e44154a99cd5` |
| EO | `55862fc07f9bc47ccdc342f3237fc862aed6d76e` | `af5d2d17806f3d85569a39f78ef1aacfb9107eb8d31d82f01f211dbc2481761b` | `2d528fda662c2e1e3c039288dd706039c58c463c7d5957542854389ea40cfd4d` |

Probe SHA-256: `582118212500b8644536d4b7d369fda56a26e37a5bfbc56a4512ef3536cecd62`. H1 runner SHA-256: `aca1062c2df721a504292d3730ce8fb8a503f60b54945b37d65dd7835e7c33d4`; helper SHA-256: `01fb726ff0e4ce290a10b55bfbbee1fcbdeeae0e6e09b271c52780bce5b58d58`.

All four replay summaries were byte-identical to their original summaries. Raw launch arrays are retained separately; fingerprints:

| Study | Raw JSON SHA-256 | Summary SHA-256 | Pinned CPU steal / total ticks |
|---|---|---|---:|
| E-main | `7576d39ecffd7b6b4be7cd7b6eb8606467c5943dca18e39344640f7e443291e4` | `7a68e056125f7f1652e0ca39c0cf45098aa110eec0d98c654df5397c493e4807` | 148/1322 |
| O-main | `a568990a4eff679953f0b537ed8d2f95437c4fd1112d83c8bdeec01fdeed798b` | `aaa5dda5779b3d4bf4f5ea9787af4ed1fb72f34d1f5225cc5dbda4797448c7d1` | 115/1246 |
| EO-main | `b84b8a40ff8be80073423e4e02cb79b03b0f6afb857b346f65dd1adfd94b95f9` | `f56f1458278af8a2d479488a5afc96e6069c9d1d3d01c9934e63bd5c44209cde` | 111/1244 |
| EO-repeat | `407d3da27d3b5c5a3abc15ff3a6a6008015639c6fa40196cd01d685ab7ce7cd9` | `6f165be60ff5afae3e8b54935b795df90fd41a07039fb90a24e54a19ddbaf87b` | 90/1217 |

## Untimed allocation census

Three single-action traced peak samples per case, bytes. Instrumented constructor counts
were collected separately with no tracemalloc or timing active. Every instrumented
and traced output also matched the reference. Peak is not total bytes copied.

| Case | Wire bytes | A peak | B peak | X peak | E peak | O peak | EO peak |
|---|---:|---:|---:|---:|---:|---:|---:|
| v1-get-1 | 42 | 561,561,561 | 561,561,561 | 561,561,561 | 561,561,561 | 561,561,561 | 561,561,561 |
| v1-trap-1 | 62 | 923,923,923 | 1020,1020,1020 | 1020,1020,1020 | 1020,1020,1020 | 1020,1020,1020 | 1020,1020,1020 |
| v2c-get-1 | 42 | 561,561,561 | 561,561,561 | 561,561,561 | 561,561,561 | 561,561,561 | 561,561,561 |
| v2c-octet-8192 | 8244 | 25113,25113,25113 | 25088,25088,25088 | 25088,25088,25088 | 25067,25067,25067 | 25092,25092,25092 | 25092,25092,25092 |
| v2c-oid-value-25 | 682 | 2427,2427,2427 | 2402,2402,2402 | 2402,2402,2402 | 1730,1730,1730 | 2402,2402,2402 | 1731,1731,1731 |
| v2c-response-1 | 43 | 561,561,561 | 561,561,561 | 561,561,561 | 561,561,561 | 561,561,561 | 561,561,561 |
| v2c-response-20 | 372 | 1497,1497,1497 | 1472,1472,1472 | 1472,1472,1472 | 1110,1110,1110 | 1472,1472,1472 | 1113,1113,1113 |
| v2c-response-25 | 457 | 1752,1752,1752 | 1727,1727,1727 | 1727,1727,1727 | 1286,1286,1286 | 1727,1727,1727 | 1316,1316,1316 |
| v2c-response-empty | 26 | 373,373,373 | 343,343,343 | 343,343,343 | 343,343,343 | 336,336,336 | 328,328,328 |
| v2c-trap-1 | 43 | 561,561,561 | 561,561,561 | 561,561,561 | 561,561,561 | 561,561,561 | 561,561,561 |

For 25 integer rows, E removes one 453-byte body copy. O removes 25 name
payload freezes of 10 bytes each and 24 net Python bytearray constructions
(25 ASN.1 buffers become one PDU-level buffer). OID-valued values are still
encoded normally; the independent probe checks them too. At 8 KiB E removes one
8,240-byte copy, but peak barely changes because a different nested buffer
dominates; EO peak is about 4 bytes higher than X. E alone reduces the 25-row
peak substantially and EO retains most of that reduction. No allocation-wide
savings or large-OCTET peak reduction is claimed.

## Full paired measurements

Every tuple below is wall p50 / wall p95 / CPU p50 / CPU p95. Absolute values
are µs, medians of per-launch quantiles. Ratios are medians of **paired**
quartet ratios (not division of independently aggregated medians); lower is
better. Last two columns are maximum same-build higher/lower ratios across
four A/A and X/X pairs. Tail jitter was sizable; repeat controls guard the
combined change.

### E-main

| Case | A (µs) | B (µs) | X (µs) | Y (µs) | Y/A | Y/B | Y/X | A/A max | X/X max |
|---|---|---|---|---|---|---|---|---|---|
| v1-get-1 | 4.538/6.532/4.894/7.208 | 4.484/5.691/4.844/6.096 | 4.491/7.028/4.854/7.694 | 4.479/6.096/4.839/6.497 | 0.986/0.965/0.990/0.972 | 0.998/1.034/0.997/1.038 | 1.001/0.886/1.000/0.871 | 1.02/1.60/1.02/1.63 | 1.05/1.19/1.05/1.19 |
| v1-trap-1 | 7.674/12.513/8.035/13.095 | 10.264/14.578/10.655/15.419 | 10.264/14.062/10.650/14.903 | 10.229/15.048/10.614/15.755 | 1.340/1.547/1.328/1.637 | 1.003/1.061/1.003/1.022 | 1.010/1.140/1.010/1.054 | 1.02/1.48/1.02/1.49 | 1.04/1.37/1.04/1.34 |
| v2c-get-1 | 4.454/5.901/4.819/6.356 | 4.434/5.239/4.799/5.645 | 4.461/5.701/4.829/6.141 | 4.388/6.182/4.749/6.638 | 0.989/0.903/0.990/0.916 | 0.991/1.125/0.990/1.125 | 0.982/0.993/0.981/0.991 | 1.02/1.33/1.03/1.31 | 1.05/1.38/1.05/1.36 |
| v2c-octet-8192 | 6.898/9.784/7.279/10.354 | 6.602/8.035/6.983/8.480 | 6.613/8.922/7.006/9.433 | 6.487/8.640/6.878/9.097 | 0.943/0.918/0.947/0.911 | 0.982/1.032/0.984/1.038 | 0.982/1.060/0.983/1.058 | 1.02/1.49/1.02/1.52 | 1.02/1.62/1.02/1.59 |
| v2c-oid-value-25 | 74.817/174.881/75.225/175.908 | 75.203/153.091/75.602/154.093 | 75.165/157.689/75.573/158.757 | 75.383/175.818/75.799/177.161 | 1.009/1.006/1.009/1.008 | 1.002/1.227/1.002/1.214 | 1.000/1.203/1.000/1.202 | 1.01/1.71/1.01/1.75 | 1.01/1.49/1.01/1.50 |
| v2c-response-1 | 4.739/6.327/5.095/6.798 | 4.744/6.337/5.107/6.742 | 4.719/6.928/5.085/7.384 | 4.668/6.172/5.024/6.593 | 0.988/0.985/0.992/0.987 | 0.990/0.950/0.990/0.955 | 0.977/0.862/0.978/0.868 | 1.02/1.27/1.03/1.26 | 1.04/1.83/1.04/1.85 |
| v2c-response-20 | 39.436/110.126/39.822/111.314 | 39.574/77.620/39.964/78.526 | 39.661/86.302/40.062/87.053 | 39.657/89.757/40.053/91.246 | 1.007/0.921/1.007/0.938 | 0.999/1.129/0.999/1.140 | 0.999/1.122/0.999/1.128 | 1.01/1.53/1.01/1.53 | 1.01/1.36/1.01/1.37 |
| v2c-response-25 | 48.352/130.649/48.734/131.671 | 48.751/101.906/49.142/102.612 | 48.736/123.836/49.137/124.753 | 48.718/108.638/49.116/110.511 | 1.005/0.893/1.006/0.892 | 1.006/1.116/1.006/1.120 | 1.000/0.988/0.999/0.989 | 1.02/1.37/1.02/1.37 | 1.02/1.99/1.02/1.94 |
| v2c-response-empty | 2.811/3.140/3.161/3.551 | 2.795/3.091/3.146/3.471 | 2.795/3.256/3.146/3.688 | 2.760/3.126/3.111/3.582 | 0.982/1.042/0.984/1.046 | 0.986/0.982/0.984/1.016 | 0.972/0.947/0.974/0.963 | 1.04/1.21/1.04/1.24 | 1.03/1.46/1.03/1.31 |
| v2c-trap-1 | 4.724/5.981/5.074/6.382 | 4.724/5.826/5.085/6.237 | 4.723/6.006/5.089/6.441 | 4.699/6.111/5.060/6.567 | 0.994/1.075/0.996/1.080 | 0.996/1.119/0.998/1.116 | 0.992/1.001/0.992/1.006 | 1.01/1.45/1.02/1.45 | 1.01/1.50/1.01/1.51 |

### O-main

| Case | A (µs) | B (µs) | X (µs) | Y (µs) | Y/A | Y/B | Y/X | A/A max | X/X max |
|---|---|---|---|---|---|---|---|---|---|
| v1-get-1 | 4.508/7.389/4.884/7.970 | 4.488/5.931/4.848/6.352 | 4.468/5.696/4.830/6.101 | 4.383/5.785/4.749/6.216 | 0.980/0.806/0.983/0.799 | 0.979/0.996/0.982/0.988 | 0.987/0.982/0.988/0.986 | 1.02/1.26/1.02/1.27 | 1.04/1.45/1.03/1.47 |
| v1-trap-1 | 7.629/10.369/7.990/10.960 | 10.184/12.287/10.559/12.864 | 10.084/11.957/10.460/12.704 | 10.302/16.044/10.675/17.037 | 1.343/1.537/1.330/1.585 | 1.003/1.112/1.002/1.128 | 1.015/1.141/1.016/1.164 | 1.02/1.43/1.02/1.42 | 1.06/2.08/1.06/2.59 |
| v2c-get-1 | 4.453/6.282/4.843/6.728 | 4.413/5.601/4.784/5.971 | 4.434/5.120/4.814/5.525 | 4.383/5.530/4.739/5.952 | 0.978/0.830/0.977/0.834 | 0.993/0.988/0.991/0.997 | 0.990/1.015/0.991/1.006 | 1.01/1.43/1.01/1.41 | 1.02/1.52/1.02/1.53 |
| v2c-octet-8192 | 6.848/8.556/7.253/9.152 | 6.603/7.890/6.983/8.315 | 6.562/7.960/6.953/8.426 | 6.632/8.405/7.008/8.857 | 0.971/0.943/0.969/0.941 | 1.008/1.035/1.005/1.047 | 1.007/1.069/1.005/1.070 | 1.01/1.25/1.01/1.25 | 1.01/1.37/1.01/1.38 |
| v2c-oid-value-25 | 74.695/180.507/75.100/182.576 | 74.922/158.416/75.326/159.502 | 75.335/172.792/75.746/173.964 | 74.492/171.655/74.895/173.184 | 1.000/0.938/0.999/0.941 | 0.994/0.991/0.993/0.980 | 0.995/0.897/0.995/0.899 | 1.02/1.41/1.02/1.29 | 1.02/1.38/1.02/1.33 |
| v2c-response-1 | 4.709/7.204/5.069/7.659 | 4.684/5.691/5.054/6.112 | 4.684/6.342/5.054/6.758 | 4.654/6.487/5.009/6.953 | 0.984/0.916/0.983/0.920 | 0.993/1.056/0.990/1.067 | 0.990/1.073/0.989/1.078 | 1.02/1.41/1.02/1.41 | 1.02/1.35/1.02/1.33 |
| v2c-response-20 | 39.393/91.516/39.767/94.762 | 39.734/69.629/40.115/70.145 | 39.493/94.382/39.889/99.726 | 38.136/71.944/38.532/73.162 | 0.971/0.813/0.972/0.799 | 0.967/1.125/0.967/1.135 | 0.969/0.883/0.969/0.889 | 1.01/2.99/1.01/2.92 | 1.02/1.76/1.02/1.77 |
| v2c-response-25 | 48.095/96.174/48.476/97.071 | 48.601/77.454/48.974/78.171 | 48.408/90.594/48.796/91.586 | 46.426/95.894/46.807/95.894 | 0.970/0.874/0.970/0.873 | 0.963/1.182/0.963/1.177 | 0.957/1.096/0.957/1.096 | 1.01/1.61/1.01/1.63 | 1.02/1.49/1.02/1.50 |
| v2c-response-empty | 2.795/3.156/3.140/3.591 | 2.770/3.155/3.126/3.662 | 2.785/3.171/3.140/3.627 | 2.635/3.001/2.981/3.516 | 0.939/0.943/0.944/0.958 | 0.955/0.922/0.957/0.931 | 0.946/0.936/0.949/0.940 | 1.02/1.23/1.02/1.34 | 1.04/1.74/1.03/1.75 |
| v2c-trap-1 | 4.731/5.611/5.090/6.021 | 4.699/5.601/5.064/5.991 | 4.708/5.320/5.075/5.731 | 4.654/5.826/5.005/6.231 | 0.983/1.069/0.983/1.058 | 0.985/1.005/0.985/0.993 | 0.984/1.142/0.985/1.124 | 1.02/1.66/1.03/1.63 | 1.03/1.29/1.02/1.30 |

### EO-main

| Case | A (µs) | B (µs) | X (µs) | Y (µs) | Y/A | Y/B | Y/X | A/A max | X/X max |
|---|---|---|---|---|---|---|---|---|---|
| v1-get-1 | 4.504/5.465/4.869/5.851 | 4.453/6.046/4.814/6.506 | 4.444/5.606/4.811/6.006 | 4.363/5.655/4.719/6.041 | 0.970/1.003/0.970/1.005 | 0.981/0.911/0.983/0.903 | 0.992/0.997/0.990/0.997 | 1.02/1.47/1.03/1.55 | 1.04/1.59/1.04/1.61 |
| v1-trap-1 | 7.665/9.402/8.040/9.813 | 10.234/14.582/10.627/15.469 | 10.143/13.350/10.537/13.986 | 10.231/15.584/10.620/16.115 | 1.333/1.572/1.321/1.569 | 1.003/1.087/1.001/1.090 | 1.013/1.177/1.013/1.147 | 1.02/1.52/1.02/1.51 | 1.05/1.52/1.05/1.71 |
| v2c-get-1 | 4.423/5.375/4.779/5.736 | 4.418/5.290/4.798/5.676 | 4.408/5.195/4.784/5.610 | 4.338/5.721/4.704/6.156 | 0.984/1.125/0.986/1.127 | 0.986/1.092/0.986/1.098 | 0.982/1.075/0.981/1.075 | 1.04/1.49/1.04/1.50 | 1.05/1.35/1.05/1.35 |
| v2c-octet-8192 | 6.843/8.646/7.229/9.113 | 6.633/8.295/7.028/8.957 | 6.567/8.001/6.948/8.476 | 6.422/8.511/6.813/9.187 | 0.935/1.009/0.940/1.039 | 0.967/1.016/0.969/0.990 | 0.977/1.020/0.981/1.018 | 1.03/1.68/1.02/1.66 | 1.01/1.47/1.01/1.45 |
| v2c-oid-value-25 | 74.549/162.157/74.939/163.802 | 75.138/153.721/75.526/154.814 | 74.745/155.200/75.135/156.178 | 74.767/155.670/75.180/156.536 | 1.004/0.992/1.004/0.995 | 0.995/0.989/0.995/0.987 | 1.001/1.019/1.001/1.017 | 1.01/1.04/1.01/1.04 | 1.04/1.61/1.04/1.62 |
| v2c-response-1 | 4.709/6.046/5.064/6.462 | 4.729/5.670/5.094/6.051 | 4.713/5.551/5.089/5.956 | 4.628/5.671/4.979/6.072 | 0.982/0.947/0.981/0.951 | 0.980/1.040/0.981/1.029 | 0.981/1.036/0.981/1.028 | 1.02/1.26/1.02/1.24 | 1.02/1.55/1.02/1.53 |
| v2c-response-20 | 39.215/70.732/39.596/71.338 | 39.674/64.425/40.052/65.897 | 39.408/81.582/39.815/82.745 | 37.923/67.942/38.316/68.849 | 0.965/0.857/0.965/0.861 | 0.960/1.091/0.960/1.081 | 0.965/0.831/0.965/0.830 | 1.03/1.46/1.03/1.48 | 1.03/1.25/1.03/1.23 |
| v2c-response-25 | 48.258/99.986/48.641/101.129 | 48.934/86.506/49.327/87.031 | 48.503/88.725/48.901/90.064 | 46.520/105.752/46.908/106.699 | 0.962/0.947/0.962/0.928 | 0.949/1.326/0.950/1.328 | 0.964/1.231/0.964/1.200 | 1.02/1.16/1.02/1.15 | 1.02/1.91/1.02/1.89 |
| v2c-response-empty | 2.825/3.401/3.176/3.942 | 2.790/2.945/3.142/3.336 | 2.795/3.041/3.151/3.457 | 2.575/2.896/2.921/3.307 | 0.914/0.897/0.921/0.887 | 0.927/0.981/0.933/0.992 | 0.923/0.959/0.930/0.951 | 1.02/1.10/1.03/1.23 | 1.01/1.65/1.02/1.67 |
| v2c-trap-1 | 4.714/5.470/5.070/5.840 | 4.734/5.846/5.089/6.307 | 4.694/5.750/5.064/6.172 | 4.589/5.314/4.944/5.696 | 0.974/1.015/0.976/1.010 | 0.968/0.878/0.968/0.872 | 0.977/1.013/0.977/1.014 | 1.01/1.39/1.01/1.40 | 1.02/1.29/1.02/1.29 |

### EO-repeat

| Case | A (µs) | B (µs) | X (µs) | Y (µs) | Y/A | Y/B | Y/X | A/A max | X/X max |
|---|---|---|---|---|---|---|---|---|---|
| v1-get-1 | 4.529/5.666/4.896/6.046 | 4.478/5.997/4.849/6.463 | 4.484/5.750/4.829/6.112 | 4.393/5.911/4.749/6.306 | 0.972/1.034/0.975/1.031 | 0.980/1.005/0.982/0.995 | 0.976/1.055/0.977/1.050 | 1.05/1.09/1.04/1.09 | 1.03/1.12/1.03/1.11 |
| v1-trap-1 | 7.669/9.533/8.035/10.009 | 10.222/15.028/10.600/16.210 | 10.259/13.134/10.649/13.765 | 10.129/12.994/10.500/13.655 | 1.317/1.369/1.301/1.379 | 0.991/0.949/0.989/0.925 | 0.998/1.001/0.997/1.004 | 1.01/1.09/1.01/1.11 | 1.08/1.86/1.08/1.82 |
| v2c-get-1 | 4.446/5.189/4.819/5.596 | 4.448/5.349/4.816/5.740 | 4.434/5.501/4.799/5.902 | 4.348/5.154/4.714/5.585 | 0.972/0.987/0.971/0.993 | 0.977/0.986/0.978/0.994 | 0.981/0.945/0.981/0.944 | 1.04/1.92/1.04/2.01 | 1.03/1.11/1.03/1.11 |
| v2c-octet-8192 | 6.883/9.463/7.263/10.134 | 6.605/7.629/6.984/8.030 | 6.588/7.835/6.978/8.345 | 6.417/7.720/6.803/8.200 | 0.932/0.833/0.939/0.826 | 0.970/0.988/0.971/0.992 | 0.973/0.927/0.973/0.927 | 1.03/1.16/1.04/1.16 | 1.02/1.48/1.02/1.48 |
| v2c-oid-value-25 | 75.371/125.194/75.778/125.379 | 74.840/143.237/75.235/144.720 | 75.268/164.948/75.683/166.957 | 75.198/146.043/75.616/148.382 | 1.000/1.032/1.000/1.033 | 1.004/1.045/1.004/1.045 | 1.000/0.900/1.000/0.898 | 1.03/1.20/1.03/1.21 | 1.02/1.27/1.02/1.26 |
| v2c-response-1 | 4.749/5.345/5.115/5.736 | 4.719/5.710/5.089/6.122 | 4.724/5.956/5.082/6.381 | 4.638/5.480/4.984/5.856 | 0.974/1.011/0.976/1.013 | 0.981/0.961/0.978/0.962 | 0.978/0.878/0.978/0.877 | 1.04/1.66/1.04/1.61 | 1.03/1.27/1.03/1.26 |
| v2c-response-20 | 39.699/68.138/40.080/69.605 | 39.661/68.052/40.050/68.568 | 39.760/87.223/40.177/88.540 | 38.136/73.052/38.520/74.269 | 0.957/1.073/0.957/1.058 | 0.958/0.931/0.958/0.936 | 0.960/0.856/0.960/0.868 | 1.02/1.91/1.02/1.88 | 1.02/1.60/1.02/1.60 |
| v2c-response-25 | 48.636/76.463/49.044/76.978 | 48.468/84.112/48.861/84.883 | 48.643/86.746/49.031/87.153 | 46.587/89.733/46.968/90.814 | 0.954/1.181/0.955/1.186 | 0.959/1.150/0.959/1.152 | 0.958/0.997/0.958/0.998 | 1.03/2.09/1.03/2.07 | 1.02/1.45/1.02/1.45 |
| v2c-response-empty | 2.841/3.065/3.201/3.517 | 2.800/3.066/3.151/3.522 | 2.815/3.186/3.166/3.627 | 2.595/2.901/2.946/3.317 | 0.919/0.929/0.922/0.934 | 0.928/0.932/0.935/0.935 | 0.925/0.892/0.932/0.893 | 1.04/1.54/1.03/1.70 | 1.03/1.10/1.04/1.18 |
| v2c-trap-1 | 4.734/5.801/5.100/6.197 | 4.704/5.806/5.069/6.191 | 4.724/5.686/5.090/6.091 | 4.649/5.345/5.012/5.761 | 0.980/0.933/0.978/0.941 | 0.981/0.952/0.982/0.963 | 0.980/0.879/0.979/0.887 | 1.01/1.08/1.01/1.09 | 1.03/1.23/1.03/1.23 |

## Reproduce

With the H1 development environment, verified published A/B wheels, and X/Y
commits available locally:

```sh
python scripts/benchmark_quartet.py run --repo .   --a-wheel "$A_WHEEL" --b-wheel "$B_WHEEL" --x "$X_COMMIT" --y "$Y_COMMIT"   --probe scripts/probes/wire_encode.py --cpu 0 --samples 1000 --out wire-study.json
python scripts/benchmark_quartet.py replay wire-study.json   --probe scripts/probes/wire_encode.py
```

If the local ablation refs are unavailable, reconstruct E and O by applying only
the `wire/message.py` or only the `wire/{asn1,pdu}.py` part of the combined
runtime diff to a fresh detached X checkout and committing the result. The exact
measurement commit IDs may differ; verify the runtime payload digests above.
To repeat the untimed count/peak pass, install each exact wheel into its own
environment and invoke:

```sh
"$WHEEL_VENV/bin/python" -I scripts/probes/wire_encode_allocations.py   scripts/probes/wire_encode.py "$EXACT_WHEEL"
```

The census verifies installed wheel payload members before probing. It reports
explicit Python-level bytes/bytearray constructor calls and bytes passed to
those calls, and individual peak traced samples separately. Both probes are
trusted local Python; never run an untrusted arbitrary probe.
