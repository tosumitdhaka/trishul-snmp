# Request expiry and pending-record allocations (O2b/c)

**Accept the three narrow resource-use changes, not a latency claim.** Pooled and standalone requests reuse a module-level expiry callback; private pending records omit only unread fields already present in lookup keys. Normal response correlation, source, version, community, PDU and engine validation, timer deadlines, retry and close/cancellation behavior are unchanged.

## Historical context: 0.7.2 to 0.7.3

A separate diagnostic compared published A=0.7.2 and B=0.7.3, X=#98 and Y=#100 (identical wheel and package hashes for X/Y). Eight normal public local GET cases, 64 samples per launch, 48 serial launches, 24,576 timed fixture actions, CPython 3.12.16 on pinned Linux x86-64 CPU 0. Exact normalized wire frames, typed replies and cleanup matched in every arm. Pinned-core steal was 3.7%. These are in-process replies, not external UDP/fleet measurements.

Wall p50 medians of launch medians in microseconds, with medians of paired ratios (not ratios of unpaired medians). Values above 1 mean the numerator was slower. Controls are the worst symmetric p50 drift among four A/A and four X/X pairs. B/A direction counts refer to the eight paired quartet blocks.

| Case | A/B/X/Y p50 µs | B/A (slower pairs) | X/A | Y/A | A/A; X/X max |
|---|---:|---:|---:|---:|---:|
| pool sync v1 | 71.4/80.2/79.0/83.2 | 1.135 (8/8) | 1.122 | 1.157 | 1.077; 1.048 |
| pool deferred v1 | 74.5/84.5/83.9/85.7 | 1.127 (8/8) | 1.122 | 1.152 | 1.092; 1.033 |
| pool sync v2c | 66.1/76.1/74.5/75.2 | 1.143 (7/8) | 1.127 | 1.138 | 1.041; 1.105 |
| pool deferred v2c | 73.3/82.6/81.6/82.7 | 1.131 (8/8) | 1.123 | 1.130 | 1.011; 1.291 |
| stand sync v1 | 64.4/61.9/62.4/63.8 | 0.967 (1/8) | 0.968 | 0.988 | 1.049; 1.073 |
| stand deferred v1 | 71.3/69.5/68.5/70.2 | 0.981 (0/8) | 0.961 | 0.973 | 1.035; 1.047 |
| stand sync v2c | 63.7/61.5/61.8/61.7 | 0.969 (2/8) | 0.975 | 0.975 | 1.118; 1.053 |
| stand deferred v2c | 71.5/68.3/69.8/69.2 | 0.968 (1/8) | 0.982 | 0.962 | 1.114; 1.098 |

Historical pooled B/A is elevated in seven or eight pairs per case and exceeds both control maxima except deferred v2c (broader X/X drift). This repeats the #98 signal. Standalone B/A is 0.967–0.981, within the control envelope; this is not a standalone speedup claim. Process CPU p50 ratios agree with wall within 0.002. Identical X/Y differ by 0.3–3.5% in paired p50, an additional noise control.

On CPython 3.12, measured per-success counts on both dispatchers in A/B/X are one timer, one request future, zero extra tasks, zero request wakeups for an immediate reply and one for a deferred reply. A uses a bound asyncio.Timeout callback through positive-timeout wait_for; B uses direct await with one closure per attempt. Retry-success is two timers/futures, one actual expiry/wake; exhaustion is two timers/futures, two expiries/wakes; cancellation is one timer/future, zero expiry and one wake. The pool acquired two peer normalizations per normal GET in B (one outgoing, one incoming); standalone did not. This evidence excludes increased timer/future/task/wakeup **counts** as the demonstrated cause on this interpreter. It does not decompose callback or normalization cost, and does not establish a single cause for the inherited pool slowdown. Older interpreter scheduling may differ.

## Independent resource gates and measured result

Preregistered gates: timer variants must remove one closure per attempt and lower traced peak through the 64-live-request barrier in all three fresh processes; slot variant must remove at least 64 pointer widths of aggregate community-record shallow storage and lower the same peak in all three. Preserve exact wire/typed response, retry, timeout, cancellation and cleanup proofs. Reject if a material normal p50 regression (greater than 5% and worst bracketing A/A and X/X drift) repeats. Positive latency claim would require wall and CPU paired p50 improvement beyond controls with at least seven of eight wins in both runs. Inspect p95 and failure guards too. The measurements did not warrant such a latency claim.

Fresh final portable-census results (bytes, through simultaneous 64-request hold, verified replies afterward):

| Case | X peak, three runs | Y peak, three runs | Live record shallow | Decision |
|---|---:|---:|---:|---|
| Pool callback | 253770 / 255820 / 253796 | 238472 / 238492 / 238488 | unchanged | accept |
| Standalone callback | 236972 / 236968 / 236980 | 224692 / 224688 / 224669 | not applicable | accept |
| Pool slots | 253770 / 255820 / 253796 | 252744 / 252748 / 252746 | 5632 → 5120 (64 records) | accept |
| Combined pool | 253770 / 255820 / 253796 | 237468 / 237452 / 237464 | 5632 → 5120 | guard passed |
| Combined standalone | 236972 / 236968 / 236980 | 224688 / 224712 / 224700 | not applicable | guard passed |

Only the duplicate community request_id and v3 msg_id/peer_ip/peer_port value slots were removed. Actual map keys remain; the v3 inner-PDU request_id, all community validation fields, family and future/model remain. V3 private record shallow size is 88→64 bytes on this 64-bit interpreter, measured without crypto or a live v3 exchange. Community shallow is 88→80 bytes per record. Timer variants and combined keep all timer/future/task/wakeup counts unchanged while fresh closure count drops from one to zero per attempt (two to zero on retry/exhaustion). Traced peak is process-local Python allocation, not RSS or fleet memory. Source-counter runs and package-verified timed runs are separate.

## Matched four-build timing guards

All seven studies used the same interpreter and pinned CPU, published A/B wheels, freshly built 0.7.4 wheels for X/Y, verified installed payload, fixed normal fixtures, preflight and post-operation proof equality, eight counterbalanced quartet blocks with four A/A and four X/X controls. Each isolated primary/repeat: 9 cases × 32 samples × 48 launches = 13,824 timed fixture actions, including one 64-request concurrent case. Combined: 16 × 32 × 48 = 24,576. Total 107,520 timed actions in the seven acceptance studies (a 64-request case is counted as one action). Replays were byte-identical to summaries. Pinned-core steal across these studies was 11.6–20.6%; broad controls limit timing inference. Synthetic forced-next-tick expiry measures retry/timeout path cost, not real network timeout delay.

Ordinary target cases below show primary and independent repeat separated by semicolon. Medians in microseconds follow A/B/X/Y order. Ratios remain paired, and the control maximum is the worse bracketing A/A or X/X wall p50. CPU p50 Y/X confirms direction.

| Variant / normal case | A/B/X/Y primary µs | A/B/X/Y repeat µs | Y/X P; R | Y/A P; R | Y/B P; R | Max control P; R | CPU Y/X P; R |
|---|---:|---:|---:|---:|---:|---:|---:|
| Pool callback / sync v1 | 78.8/87.4/91.1/89.1 | 82.9/90.3/100.7/95.6 | 0.988; 0.883 | 1.067; 1.103 | 1.030; 0.998 | 1.296; 1.721 | 0.988; 0.883 |
| Pool callback / deferred v1 | 79.8/91.1/92.0/90.6 | 84.5/93.8/97.3/107.5 | 1.011; 1.120 | 1.135; 1.266 | 1.010; 1.169 | 1.432; 1.376 | 1.011; 1.120 |
| Pool callback / sync v2c | 69.6/83.0/79.9/79.2 | 69.7/79.4/83.3/86.4 | 0.996; 1.043 | 1.161; 1.220 | 0.988; 1.085 | 1.294; 1.652 | 0.998; 1.045 |
| Pool callback / deferred v2c | 85.8/91.3/86.2/87.6 | 77.4/89.3/98.4/93.6 | 0.994; 0.979 | 1.078; 1.246 | 0.975; 1.073 | 1.223; 1.786 | 0.995; 0.977 |
| Pool callback / 64 in-flight v2c | 4017.7/4354.0/4532.6/4555.2 | 4475.5/4754.6/4953.4/5431.1 | 1.010; 1.044 | 1.111; 1.170 | 1.015; 1.095 | 1.645; 1.287 | 1.010; 1.044 |
| Standalone callback / sync v1 | 70.4/74.2/79.2/67.7 | 68.7/68.3/65.6/65.7 | 0.857; 0.991 | 0.949; 0.964 | 0.967; 0.996 | 1.236; 1.663 | 0.857; 0.991 |
| Standalone callback / deferred v1 | 74.4/78.7/76.9/75.0 | 75.1/70.4/72.3/73.5 | 0.954; 1.037 | 0.953; 0.959 | 0.956; 1.033 | 1.184; 1.836 | 0.953; 1.034 |
| Standalone callback / sync v2c | 72.7/69.1/72.6/64.9 | 66.1/64.2/66.1/66.1 | 0.896; 0.979 | 0.944; 0.992 | 0.932; 1.020 | 2.371; 1.193 | 0.895; 0.980 |
| Standalone callback / deferred v2c | 81.9/73.8/81.7/75.4 | 74.1/73.0/73.0/76.0 | 0.955; 1.057 | 0.946; 1.009 | 1.012; 0.980 | 1.208; 1.303 | 0.956; 1.058 |
| Standalone callback / 64 in-flight v2c | 4857.4/4109.6/3933.5/3792.6 | 3782.3/3540.0/3641.6/3509.3 | 0.971; 0.964 | 0.807; 0.948 | 1.020; 0.991 | 1.321; 1.166 | 0.971; 0.964 |
| Slots / sync v1 | 77.9/89.9/88.1/84.8 | 80.4/90.8/92.0/102.2 | 0.979; 1.137 | 1.102; 1.299 | 0.991; 1.135 | 1.409; 1.398 | 0.980; 1.138 |
| Slots / deferred v1 | 79.0/87.5/88.4/87.7 | 86.6/96.4/97.7/104.3 | 0.988; 1.058 | 1.097; 1.162 | 1.008; 1.078 | 1.197; 1.273 | 0.987; 1.058 |
| Slots / sync v2c | 67.9/75.6/81.0/78.9 | 75.8/80.5/82.3/88.1 | 0.962; 1.114 | 1.171; 1.141 | 1.047; 1.054 | 1.086; 1.525 | 0.963; 1.115 |
| Slots / deferred v2c | 79.2/88.6/86.1/92.7 | 89.7/89.7/92.4/103.2 | 1.044; 1.090 | 1.147; 1.124 | 1.070; 1.153 | 1.180; 1.374 | 1.044; 1.091 |
| Slots / 64 in-flight v2c | 4140.7/4861.5/4502.1/4292.0 | 4668.8/5012.3/5223.0/5184.2 | 0.964; 1.050 | 1.103; 1.108 | 0.928; 1.082 | 1.131; 1.368 | 0.964; 1.050 |

Even the slots repeat (normal wall Y/X 1.050–1.137; respective control maxima 1.273–1.525) did not repeat a supported normal regression, and primary normal wall Y/X was 0.962–1.044. Neither accepted timer variant meets a positive latency-gain gate. No paired p50 or p95 lifecycle or opposite-path guard crossed its corresponding maximal control in either independent run.

All-case guard ranges include the ordinary cases, retry, exhaustion, cancellation and the opposite-path control:

| Isolated variant / run | Wall Y/X p50 | CPU Y/X p50 | Wall Y/X p95 | CPU Y/X p95 |
|---|---:|---:|---:|---:|
| Pool callback / primary | 0.961–1.011 | 0.961–1.011 | 0.864–1.254 | 0.865–1.254 |
| Pool callback / repeat | 0.883–1.120 | 0.883–1.120 | 0.703–1.507 | 0.703–1.508 |
| Standalone callback / primary | 0.848–1.023 | 0.848–1.030 | 0.672–1.390 | 0.712–1.393 |
| Standalone callback / repeat | 0.931–1.057 | 0.932–1.058 | 0.562–1.420 | 0.595–1.420 |
| Slots / primary | 0.962–1.044 | 0.963–1.044 | 0.785–1.410 | 0.786–1.411 |
| Slots / repeat | 1.005–1.137 | 1.003–1.138 | 0.878–1.538 | 0.877–1.534 |

Combined run covers all 16 cases, including both dispatchers' normal, concurrent, retry, timeout and cancellation paths. All normal wall-p50 Y/X ratios were 0.957–1.043; all p50 and p95 metrics were within the matching controls. Combined runtime acceptance is on the counted allocation benefit and lack of a **supported** regression, not proof of timing equivalence.

| Combined case | A/B/X/Y p50 µs | B/A | Y/X (slower pairs) | Y/A | Y/B | Control max | CPU Y/X |
|---|---:|---:|---:|---:|---:|---:|---:|
| pool sync v1 | 78.1/92.9/90.8/90.2 | 1.221 | 0.961 (4/8) | 1.126 | 0.923 | 2.345 | 0.959 |
| pool deferred v1 | 81.8/90.8/89.6/89.8 | 1.174 | 0.993 (4/8) | 1.096 | 0.996 | 1.215 | 0.991 |
| pool sync v2c | 70.0/78.6/81.4/78.4 | 1.147 | 0.989 (4/8) | 1.161 | 1.011 | 1.537 | 0.989 |
| pool deferred v2c | 79.5/88.0/88.6/93.5 | 1.116 | 0.975 (3/8) | 1.169 | 0.954 | 1.247 | 0.975 |
| pool 64 in-flight v2c | 4155.7/4508.0/4693.9/4506.0 | 1.141 | 1.043 (5/8) | 1.069 | 0.955 | 1.250 | 1.043 |
| pool retry v2c | 96.2/107.1/109.5/105.7 | 1.139 | 1.012 (4/8) | 1.060 | 1.014 | 1.357 | 1.012 |
| pool exhausted v2c | 78.3/81.6/78.4/76.9 | 0.977 | 0.968 (3/8) | 0.979 | 0.979 | 1.348 | 0.967 |
| pool cancel v2c | 57.5/63.3/63.9/62.7 | 1.065 | 0.992 (3/8) | 1.057 | 1.013 | 1.118 | 0.992 |
| stand sync v1 | 68.0/64.6/65.9/64.5 | 0.949 | 0.972 (2/8) | 0.950 | 1.007 | 1.179 | 0.973 |
| stand deferred v1 | 74.9/72.3/72.5/72.0 | 0.981 | 0.972 (3/8) | 0.943 | 0.991 | 1.162 | 0.971 |
| stand sync v2c | 65.1/64.9/65.2/64.1 | 0.982 | 0.957 (3/8) | 0.972 | 0.990 | 1.394 | 0.958 |
| stand deferred v2c | 73.2/71.8/74.8/73.9 | 0.989 | 0.972 (3/8) | 1.005 | 1.077 | 1.234 | 0.974 |
| stand 64 in-flight v2c | 3871.7/3564.4/3569.0/3467.6 | 0.974 | 1.024 (5/8) | 0.968 | 0.941 | 1.235 | 1.022 |
| stand retry v2c | 114.1/105.7/100.1/93.8 | 0.889 | 0.974 (2/8) | 0.843 | 0.945 | 1.559 | 0.975 |
| stand exhausted v2c | 98.4/87.6/79.1/80.2 | 0.883 | 1.006 (4/8) | 0.854 | 0.998 | 1.350 | 1.007 |
| stand cancel v2c | 59.0/53.7/52.3/52.9 | 0.914 | 1.001 (4/8) | 0.918 | 0.972 | 2.282 | 1.001 |

## Provenance and reproduction

Installed wheel identities below are the timing inputs. Every arm passed the quartet install/package payload proof; repeated isolated runs used the same wheel and package hashes. X package source tree is identical to the earlier e337cc8 integration and the evidence-only I13 base 4d077234. The combined measured runtime tree is unchanged in the final child, so documentation/probe additions do not change the measured package source.

| Arm (version) | Measured commit | Wheel SHA-256 | Installed package SHA-256 |
|---|---|---|---|
| A (0.7.2) | 2402b901b3899a38f10c09fd8d7163423e63ee30 | 333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d | 858b2c8121cdebebb2891a1e5e272f14557760851029f38f23cb9e40b564ead5 |
| B (0.7.3) | 6458689a3c2ac7f6f902d695d03af66d651ec919 | ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59 | 5ae2d5a71983bc47598d5bef3a3daf983af3c5f868b7946ebda2e073f89498ae |
| X (0.7.4) | d490316cf34d6187281a59cd3a44fb18860a7ed7 | af5d2d17806f3d85569a39f78ef1aacfb9107eb8d31d82f01f211dbc2481761b | 2d528fda662c2e1e3c039288dd706039c58c463c7d5957542854389ea40cfd4d |
| Pool Y (0.7.4) | 3f49f25018ac8b780696edbdc838c9f77c5a4ae6 | a5423f3f0b714fc47b563ffa2adfcb866633e5e45b3e518d924922c0c1456c83 | 08748b3438b925a8c878ce295deda77d1665f8b806638b16457bcff42af1cf7b |
| Stand Y (0.7.4) | d83a94b5ca4af2344009b9a7632cfaae75deca25 | c44e634715309a22bdc8ecbf7890153e3574f1c3e143fe138e1aa28837110439 | 7db29300ae91061f38438d3b2064e9bb006b5e88c7643f6eb2ae60274abcd9eb |
| Slots Y (0.7.4) | adda6c7d40be8bb227ba91440924a669aa24b958 | 9f509b1b6150fe24e3b5a8f6a5e9e65fb4e1a53acd94a76147d66cbb4fd63eba | 8bb19e11b4cc6f0fc670e4c7ee135e4799ff871810c212353635f7150b3144f7 |
| Combined Y (0.7.4) | 6092aec25fec275dfe12d1f9042cef59e71dcabe | c38d48ab0577a74c89846ee56625c04ed40500e76ae755c5bb355741b36043f8 | 4055441e24b59f8967b543c3bf3e59efa6cd95fdddb5dee0a1dcec2700c38612 |

Original timed probe SHA-256 (combined): 82ff193b407452f229553f4e12a591722dfbc5d4f190cefaf938900ca1df5512. Isolated pool/slots probe changed only TARGET from both to pool (15c9783beac50627f6f34fe23e1bd1b02f0d2cdf3b9a8ea35e0948b59e54d5c1); standalone used TARGET=stand (05ad6c752dedeef8d07c97a7003dccb759ba70c6283f97cf43b4891bf48b98b0). Checked-in probe SHA-256 is 6449a74050738a2fffb2b822d234c04df15ccbc0794545b54aaf68b2d0519f26; only two static typing-ignore comments changed after timing, with identical functional proof. Historical diagnostic used a separately frozen same-work fixture, SHA-256 71347a928c1bcf46f9667f1944118f45533ee4cc16be46a252c6d6a1da8ed130. No raw sample arrays or private archives are included.

To rerun the accepted combined shape, use the standard installed-wheel quartet harness with the exact source base and accepted head, actual published wheels and scripts/probes/dispatch_expiry.py at TARGET=both. For an isolated local variant, copy the probe and change only TARGET as above. Run the untimed census against the desired installed package with scripts/probes/dispatch_expiry_census.py scripts/probes/dispatch_expiry.py; add --standalone 2 for standalone v2c or --standalone 1 for v1, and --heap for one fresh 64-live-request snapshot. Three independent processes per measured arm avoid reusing a traced allocator. The detailed raw timing, count and replay evidence remains in the private study archive.

Verified on the exact rebased source: focused Ruff formatting/lint, strict mypy (5 sources), 36 scoped tests, and the complete 16-case wire/public proof. This includes local pool timeout/cancellation, dispatcher timeout/cleanup, UDP lifecycle, correlation and family close. No real-device, network-throughput, cross-platform latency or cryptographic performance claim.
