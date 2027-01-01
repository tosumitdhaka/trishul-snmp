# Tuple-subclass varbind encoding: corrective compatibility study

An empty **built-in tuple** can skip allocation in the community encoder. A tuple
subclass does not have to agree with its truth value or length about the rows it
yields. The previous 0.7.4 candidate tested the truth value for every tuple: it
could silently discard a nonempty row or raise a subclass exception that the
0.7.2 and 0.7.3 encoders never called. The correction restricts the shortcut to
an exact built-in tuple. Subclass instances are iterated; empty and nonempty
ordinary tuples keep their existing encoding paths. No public API changes.

## Functional proof

The regression test compares the complete public PDU and message encodings against
an ordinary tuple and decodes them to the intended fields, including all rows.
Its 18 combinations cover zero/one row, three tuple types (plain, false-valued,
and raising on both truth and length), and v1/v2c responses and direct v1 traps.
Main and corrected Y passed 18/18; X failed 9/18. In an independent nonempty
test that exercises each entry point separately, X lost the row in all six
false-valued cases and raised in all six cases with a raising truth hook.
All 18 nonempty outputs including ordinary controls agreed byte for byte across
the A/B release sources, main and Y.

## Normal-tuple cost (not a speedup claim)

In two placements, paired Y/X wall-p50 for 0/1/25 integer rows was
**1.015/1.017/0.989** and **1.011/1.010/1.002**, respectively. Empty and
single-row messages were 1.0–1.7% slower in both; 25-row direction reversed.
The fixed guard adds an exact-type check, but those p50 differences were smaller
than observed same-build drift. That does not prove no cost. Direct v1 trap p50
was 1.015×/1.025× X, still 1.412×/1.400× A; most of the historical difference
was already present in B. The 20-row p95 moved adversely, 1.365×/1.093×,
while the matching same-build p95 maxima were 2.491×/3.028× across A and X.
Keep the fix for correctness, without a throughput or tail-latency claim.

## Method and identities

One Linux x86-64 host, CPython 3.12.16; fresh isolated processes pinned first to
logical CPU 4, then CPU 6. Each placement ran the unchanged ten-case
[public encoder probe](../../../../scripts/probes/wire_encode.py) on four actual
installed wheels using the [quartet driver](../quartet-replay.md).
Eight counterbalanced quartet blocks and four same-build pairs each for A and X:
48 measured launches per placement, each with 100 samples per case, totaling
96,000 checked encodes. Ten independent complete-wire-byte oracles were identical
across builds. Setup, verification, and subclass correctness checks are outside
the timed operations. Both strict replays matched the original summary bytes.
No network operation or subclass fast-path comparison was timed.

A/B are the pinned published releases. X is the local source tree corresponding
to the previous draft parent (hosted `efdf42406215b02e1a5f3b827e9d75e77866c64d`,
tree `9734c71b585564a34725ebbce3d72ca920e922db`); Y is the exact local
corrective source measured before this report. For a hosted reproduction use
the corresponding commits bearing the same package trees, and verify wheel and
installed payload digests rather than assuming that commit IDs are identical.
The measured X/Y package Git trees are `97e445713df9e25442bba0036274a4b16f6dd995`
and `89b784064b29efc3cdb3e89619a32b003986b44a`.
Run the linked driver twice with `--samples 100`, `--cpu 4` then `--cpu 6`
(or document an alternative placement) and replay with the unchanged probe.
Probe SHA-256: `582118212500b8644536d4b7d369fda56a26e37a5bfbc56a4512ef3536cecd62`;
driver SHA-256: `aca1062c2df721a504292d3730ce8fb8a503f60b54945b37d65dd7835e7c33d4`;
helper SHA-256: `01fb726ff0e4ce290a10b55bfbbee1fcbdeeae0e6e09b271c52780bce5b58d58`.

For each fixture, A/B/X/Y columns are median launch wall p50 in microseconds.
Y/X columns are medians of the eight within-block ratios (below 1 is faster);
wins count blocks with lower Y wall p50. The last column is the largest
symmetric wall-p50 drift among the four A/A and four X/X pairs, respectively,
not a statistical confidence bound.

| Arm | Source commit | Wheel SHA-256 | Installed package SHA-256 |
|---|---|---|---|
| A | `2402b901b3899a38f10c09fd8d7163423e63ee30` | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` | `858b2c8121cdebebb2891a1e5e272f14557760851029f38f23cb9e40b564ead5` |
| B | `6458689a3c2ac7f6f902d695d03af66d651ec919` | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` | `5ae2d5a71983bc47598d5bef3a3daf983af3c5f868b7946ebda2e073f89498ae` |
| X | `333346b88b0fd0d9fe3d4b163edef8de153ce7d1` | `aa7e1fe0d1a0ab839ba0b4c7a00daa03867f791fcf416eccf3d280599db58b95` | `c89b2ca33b81c86fbebba7adb6013583cc78e16add2c21c84a1eeedc974e4056` |
| Y | `774302894e1e4b3f7f83e0a59211a0c49b6ff879` | `0fb1598e664c4e8c7e332012c3a5420cb4586c9367896dca5bb8d46ddac4d36c` | `202ef9c1c0031ae3dd75fea4f2d4657d01c3df527494a86c969654d9172f3c3b` |

### Logical CPU 4

| Public message fixture | A | B | X | Y | Y/X wall p50 (wins) | Y/X CPU p50 | Y/X wall p95 | Y/X CPU p95 | A/A, X/X max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| v1-get-1 | 4.74 | 4.77 | 4.71 | 4.68 | 0.995 (5/8) | 0.998 | 1.037 | 1.034 | 1.021, 1.064 |
| v1-trap-1 | 7.70 | 10.90 | 10.76 | 10.94 | 1.015 (3/8) | 1.016 | 0.981 | 0.983 | 1.047, 1.102 |
| v2c-get-1 | 4.62 | 4.62 | 4.40 | 4.46 | 1.014 (2/8) | 1.011 | 0.966 | 0.978 | 1.031, 1.087 |
| v2c-octet-8192 | 6.83 | 6.67 | 6.50 | 6.52 | 0.999 (4/8) | 1.003 | 1.131 | 1.139 | 1.080, 1.042 |
| v2c-oid-value-25 | 75.49 | 75.87 | 75.78 | 75.54 | 1.000 (4/8) | 1.000 | 0.989 | 0.990 | 1.028, 1.037 |
| v2c-response-1 | 4.83 | 4.82 | 4.72 | 4.79 | 1.017 (1/8) | 1.019 | 0.997 | 0.988 | 1.069, 1.073 |
| v2c-response-20 | 39.67 | 40.01 | 38.07 | 38.30 | 1.008 (2/8) | 1.009 | 1.365 | 1.365 | 1.038, 1.037 |
| v2c-response-25 | 48.79 | 49.33 | 46.78 | 46.76 | 0.989 (5/8) | 0.989 | 0.936 | 1.018 | 1.015, 1.032 |
| v2c-response-empty | 2.87 | 2.82 | 2.59 | 2.63 | 1.015 (2/8) | 1.014 | 1.100 | 1.069 | 1.023, 1.065 |
| v2c-trap-1 | 4.79 | 4.80 | 4.66 | 4.72 | 1.016 (3/8) | 1.013 | 0.959 | 0.967 | 1.036, 1.066 |

Across the measured launches on CPU 4: 13/124 pinned CPU ticks were steal (10.5%). Raw SHA-256 `7f63970eeed70f0e40d8a45d6373d43caac7ffabf85322374a36d8ad54459554`; replay-verified summary SHA-256 `554a8f70c5306c5b33e2c433c2faa78b06734202c20450b8782659393a8effa9`.

### Logical CPU 6

| Public message fixture | A | B | X | Y | Y/X wall p50 (wins) | Y/X CPU p50 | Y/X wall p95 | Y/X CPU p95 | A/A, X/X max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| v1-get-1 | 4.79 | 4.87 | 4.62 | 4.69 | 1.019 (1/8) | 1.018 | 0.993 | 1.006 | 1.072, 1.034 |
| v1-trap-1 | 7.82 | 10.66 | 10.95 | 11.13 | 1.025 (3/8) | 1.027 | 1.159 | 1.159 | 1.028, 1.081 |
| v2c-get-1 | 4.71 | 4.54 | 4.47 | 4.47 | 0.998 (4/8) | 0.997 | 1.003 | 0.989 | 1.054, 1.083 |
| v2c-octet-8192 | 6.83 | 6.71 | 6.53 | 6.45 | 0.995 (4/8) | 0.995 | 0.973 | 0.977 | 1.006, 1.034 |
| v2c-oid-value-25 | 76.14 | 75.82 | 75.91 | 76.04 | 1.008 (2/8) | 1.008 | 1.033 | 1.030 | 1.032, 1.017 |
| v2c-response-1 | 4.87 | 4.77 | 4.72 | 4.77 | 1.010 (2/8) | 1.007 | 0.952 | 0.943 | 1.054, 1.029 |
| v2c-response-20 | 39.82 | 40.07 | 38.37 | 38.27 | 1.006 (2/8) | 1.005 | 1.093 | 1.094 | 1.023, 1.009 |
| v2c-response-25 | 49.03 | 48.78 | 46.63 | 46.72 | 1.002 (4/8) | 1.001 | 0.651 | 0.651 | 1.031, 1.013 |
| v2c-response-empty | 2.89 | 2.81 | 2.61 | 2.63 | 1.011 (3/8) | 1.006 | 0.955 | 0.971 | 1.028, 1.023 |
| v2c-trap-1 | 4.87 | 4.78 | 4.71 | 4.67 | 0.999 (4/8) | 0.998 | 0.735 | 0.748 | 1.040, 1.016 |

Across the measured launches on CPU 6: 9/124 pinned CPU ticks were steal (7.3%). Raw SHA-256 `9f398bf44848609c751d88321f6c794bf5c5c4be525eb8dd4b6befdbe9727c10`; replay-verified summary SHA-256 `469f24fe17a66492e5c49ae7411d3ccf28d690b2c1f8c996a0f7e4971c016ab7`.
