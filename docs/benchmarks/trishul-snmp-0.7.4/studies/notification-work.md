# Notification member matching, UDP overload and V1 trap history (O10)

## Disposition and scope

| Variant | Disposition | Reason |
|---|---|---|
| R: hoist the two reserved notification OIDs into a constant frozenset | Keep (alone and combined) | Removes per-varbind set construction; isolated matcher CPU consistently improves, full event guards do not show material regression. |
| M: first-unused payload cursor and out-of-order consumed positions | Keep (alone and combined) | Preserves earliest unused prefix matching and the unresolved-only positional fallback; ordered-32 scans and peak measured allocations fall substantially. |
| E: R + M | Keep | Combined installed package must also pass full event and reverse/small guards. |
| Q: check queue capacity before allocating ReceivedDatagram | Reject | Substantial saturation benefit, but the normal accepted path is repeatedly ~13% more expensive. UDP runtime remains unchanged. |
| V1 trap historical cost | Preserve validation; measurement only | 0.7.3's canonical IPv4 validation does demonstrably more work than 0.7.2 and rejects malformed spellings that 0.7.2 accepted. No validation is removed, and no isolated elapsed causal share is claimed. |

This child changes notification member binding only (plus evidence and
regression tests). It does not modify SNMPv1 trap, inform acknowledgment,
transport queue, decoder, or error-accounting runtime behavior.

All studies use published-equivalent installed A=0.7.2 and B=0.7.3; X is local
integration 0.7.4 commit `91cedccc2688b259e2d3d6eb3a5a077ff84a1ba6`, package
tree `c611864cd36044088eba36bdd0acb8fb4e451199`, including the earlier
approved walk-bound runtime. Y is independently varied per study. Exact
package and wheel digests are recorded in the tables. A subsequent
documentation-only base advancement is not a new measured runtime.
Linux x86_64, CPython 3.12.16, pinned CPU 0, fixed seed, serial H1 workers.
Each study has eight counterbalanced ABXY quartets and four A/A plus four
X/X controls. Independent repeat uses fresh worker processes. No real device
was contacted; all work is in-process or explicitly IPv4 loopback.

The predeclared gate requires complete functional equivalence and actual
benefit beyond control noise or meaningful measured peak reduction. For
ordinary, small, and reverse cases, no repeatable material p50 penalty
(5% cap) or >20% reproducible p95 degradation beyond observed control drift.
For Q, require at least 10% full-queue and 5% mixed-queue CPU-p50 reduction
and six of eight wins in each run **without** a material accepted-path
penalty. High-noise controls preclude strong latency equivalence claims.

## Member matching

Fixtures decode legitimate trap PDUs with one or 32 distinct declared
integer members, normal order and reverse order. Reserved sysUpTime and
snmpTrapOID varbinds are present, excluded only from payload binding.
Measure both complete public `decode_notification` and isolated binding
with the exact already-decoded event's MIB and varbinds. The reference
verifies full event equality and raw typed values, complete OID matches,
metadata, source address and member identity. Proof serialization is
outside the measured action. There is no timer around MIB fixture creation.

Public matching still scans payload in original order for each resolved
declared member, using the earliest unconsumed OID-prefix match and retaining
exact and instance-suffix matching. The consumed prefix is an invariant:
all positions below `first_unused` have been taken, and `used_ahead`
contains only out-of-order matches. Advancing the first position removes
contiguous already-consumed positions from that set. For unresolved members,
the second pass claims only the member's original payload position if it
was not consumed; it never matches by a guessed OID or takes the next
available payload. Resolved-but-missing members stay unmatched. Thus
shuffled, duplicate and overlapping declarations, missing varbinds and
unresolved MIB references retain the former contract.

Actual untimed trace counts, and median of five separate tracemalloc peak
samples (bytes), on exact local runtime arms:

| Workload | X visits | M/E visits | X temporary reserved sets | R/E sets | X peak | R peak | M/E peak |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 member, public decode | 1 | 1 | 3 | 0 | 4,458 | 4,458 | 4,458 |
| 1 member, matcher | 1 | 1 | 3 | 0 | 1,928 | 1,928 | 1,712 |
| 32 ordered, public decode | 528 | 32 | 34 | 0 | 27,372 | 27,372 | 25,108 |
| 32 ordered, matcher | 528 | 32 | 34 | 0 | 6,224 | 6,224 | 3,960 |
| 32 reverse, public decode | 528 | 528 | 34 | 0 | 27,372 | 27,372 | 27,156 |
| 32 reverse, matcher | 528 | 528 | 34 | 0 | 6,224 | 6,224 | 6,008 |

Set counts reflect actual executed BUILD_SET membership-test instructions
in CPython 3.12 and are not allocator-wide measurements. The constant
frozenset is allocated at import; eliminating per-packet sets does not
in itself reduce the reported peak. Median peak for ordered matcher falls
36.4% and public decode peak falls 8.3%. Reverse-order complexity is not
improved; no general linear-time matching claim.

R primary/repeat paired isolated matcher CPU-p50 Y/X: single member
0.909/0.902, ordered32 0.938/0.934 (8/8 paired wins in each), reverse32
0.970/0.961. Public event p50 ratios stay near 1, within control variability.
M ordered32 matcher CPU-p50 0.737/0.742 (8/8 wins in each), full ordered
public decode 0.947/0.950 (7/8 wins each, inside control drift). One M repeat
X/X p50 drift reached 1.385, so isolated consistent direction plus actual
scan and heap evidence, not a universal latency effect, supports retention.
M small/reverse guarded ratios are not materially worse.

Combined E passed the final guard on both repetitions. Ordered32 isolated
matcher CPU Y/X was 0.672/0.672, wall 0.669/0.669, always 8/8 paired wins;
X/X max p50 drift 1.022 and 1.083. Single-member matcher CPU was
0.888/0.894, reverse32 0.958/0.962 (again 8/8 both). Full public decode
CPU p50 for one member was 1.004/0.986, ordered32 0.976/0.935 and
reverse32 0.985/0.985; corresponding ordered32 controls reached
1.081/1.128. The primary one-member full-decode wall p95 1.231 was inside
X/X p95 control drift 1.725 and did not recur (repeat 1.012). No repeatable
material small/reverse/public guard regression; keep the exact combined
runtime. Do not generalize the isolated matcher improvement to all public
notification decoding or real network latency.

## UDP receive overflow: rejected

The experimented change checks the public bounded queue's capacity before
creating the wrapper. On the event-loop-owned standard asyncio.Queue, the
callback cannot suspend between the check and put_nowait. The latter still
checks capacity, so accepted datagrams perform two checks. Queue fullness
drops still use the original owner callback; invalid source address handling,
FIFO, sendto, close, and queue waiters are not changed in the prototype.

Batches are 64 legitimate fixed trap packets, capacity 64. A prefill of
0, 32, or 64 yields exactly 64, 32, or 0 accepted packets. Prepopulation,
drain/reset and proof checks occur outside the timer. Queue packet bytes and
source tuples match the expected FIFO. Compare `UdpServer.dropped` on all
arms; 0.7.2/0.7.3 lack the listener's new `udp_queue_drops` property, so
only check that it equals the underlying count on X/Y. Filter/decode
`dropped`, `drop_counts` and `on_error` remain separate and unchanged.
No kernel socket I/O is included in these enqueue measurements.

| Initial queued | Wrapper constructions X→Q | full checks X→Q | QueueFull raises X→Q | Peak bytes X→Q |
|---:|---:|---:|---:|---:|
| 0 | 64→64 | 64→128 | 0→0 | 3,544→3,544 |
| 32 | 64→32 | 64→96 | 32→0 | 2,648→2,008 |
| 64 | 64→0 | 64→64 | 64→0 | 1,144→168 |

Both studies show strong partial/full CPU reductions (Y/X median paired
0.662/0.661 for partial and 0.316/0.313 for full; 8/8 wins in each).
However the normal accepted CPU-p50 ratio is **1.128/1.131**, wall
1.129/1.132, zero of eight CPU wins in either study; X/X CPU p50 drift
<=1.038/1.009 and wall <=1.038/1.010. This violates the predeclared 5% cap.
An additional full check per accepted datagram is an observed incremental
operation, not proof of its exact elapsed contribution. Tail controls are
noisy and no portable p95 claim is made. Reject Q despite overload savings;
do not ship the change or assert that normal receive is faster.

## V1 trap history: validation is a changed contract, not a regression to remove

The prior I09 whole-community encoder repeat's one-integer V1 trap was
7.669/10.222/10.259/10.129 µs A/B/X/Y wall p50, paired Y/A 1.317,
Y/B 0.991 and Y/X 0.998. A→B source changed no notify source or message
wrapper. The #61 strict IPv4 fix at
`29cbd0d717bd3883d267d445aef4872fb35d2eac` changes
`wire.asn1._encode_ip_address`. Every ordinary V1 trap encodes its
agent-address through that helper; IpAddress-valued varbinds also invoke it.

Actual single-integer V1 trap encode and public V1Notifier.send_trap
profile counts: input-IP calls 1→1, splits 1→2, any checks 1→2, ASCII
and digit checks 0→8 each, standard-library IPv4Address construction and
packing 0→1 each, stdlib _parse_octet 0→4, int.from_bytes/to_bytes 0→1 each.
Static inspection confirms four additional integer conversions. Int-plus-IP
fixtures double these IP-specific counts. Ordinary bytes V1 decode instead
has 13→13 decode_tlv entry calls (16→16 for two payload varbinds), and
six new PDU helper isinstance checks in B; no decode_tlv_view entry.
With current X/Y bounded PDU decode, there are nine decode_tlv entries and
five isinstance checks; the entry counts are not total TLV parse counts.
X/Y retain B's canonical validation.

Four canonical IPv4 forms encode byte-identically across A/B/X/Y, in both
the v1 header and an IpAddress varbind. Eight noncanonical forms accepted
by A reject in B/X/Y: leading zero (two cases), leading/trailing whitespace,
explicit plus, negative zero, full-width digit, and underscore. Six other
bad forms reject across all arms. These different behavioral contracts
are untimed, not speed comparisons. Keep strict validation. The observed
extra canonical parsing is a plausible contributor to historical encode
cost but not isolated as a percentage of the elapsed difference.

The fresh F study measures independently defined literal 59-B (integer)
and 79-B (integer plus IpAddress) valid traps: wire encode/decode, actual
public V1Notifier.send_trap via fake UDP-send seam, public
decode_notification, actual V2cNotificationListener.receive via a fake
UDP-receive seam (must not reply), and actual localhost public send then
receive. In actual UDP loopback, the dynamic source port is verified
against the actual sending socket; only that ephemeral port is normalized
to make the stable cross-version proof comparable. No remote/network
performance conclusion follows from this local result.

The fresh installed-wheel tests reproduced the older encoder signal in
both fixtures. Single-int encode median wall p50 in primary was
7.710/11.181/10.921/11.018 µs (A/B/X/Y); repeat
7.790/11.083/11.131/10.825 µs. Paired Y/A wall ratios 1.430/1.400,
Y/B 0.985/0.982, Y/X 1.006/0.971; CPU ratios Y/A 1.415/1.386,
Y/B 0.988/0.984, Y/X 1.006/0.971. Two-IP encode wall p50 was
10.938/17.623/17.538/17.457 µs, then
10.926/17.132/17.274/17.302 µs. Paired wall Y/A 1.614/1.561,
Y/B 1.000/1.000, Y/X 0.989/0.992. CPU Y/A 1.594/1.545.
Larger cost for the second IPv4 parse is consistent with the observed
validation work, but inspection and counters do not isolate the full
causal share of elapsed time.

Public V1Notifier send (fake UDP seam) wall Y/A 1.179/1.140 for one IP
and 1.210/1.195 for two, near B and X. Public event decode/listener
have much smaller differences (see all arms and controls below). The
actual local send-and-receive case was faster than A in these runs:
wall Y/A 0.862/0.803 for one IP, 0.862/0.833 for two; Y/B
1.012/0.997 and 1.030/0.999, with X/Y near unity. Do not
generalize the historical encode cost to a full V1 notification slowdown.
All 12 valid cases (including actual loopback) had identical preflight
and timed proof identities. There is no V1 runtime change in this child.

## Functional proof and reproducibility

Focused public notification tests were run on X/R/M/E (46 each), Q (68
including transport hardening), and separately X transport (22). Tests
cover duplicate, overlapping and unmatched member/payload orders;
resolved versus unresolved fallback; reserved OIDs inside payload;
exact public event/metadata; legitimate inform acknowledgment sent before
event enrichment; no trap reply; ordered queue acceptance; invalid
address handling; exact distinct drop counts and callback transcript;
full-queue close discards payload, wakes remaining waiters even after
cancellation, and reopens with cumulative drops. Q's behavior tests remain
useful on unmodified queue code. Ruff and strict mypy on edited runtime
modules passed. A/B and all four variant source arms produced the same
9 case proof hashes, and 27,280 deterministic shape-model checks with
digest `24182d8f994160a3e72310368685813d732366f68133b10f87e3555f5e9b2f87`.
The installed-wheel runner checked proof equivalence across every launch.

The adjacent `notification-work/` snapshots are exact frozen Python probe
inputs (the `.py.txt` suffix marks evidence files, not maintained package
modules; the runner accepts any source filename). Isolated trial variants
were independently applied on the same clean base: R changes only the
reserved-OID membership test to the module-level frozenset; M changes
only the earliest-unused matching algorithm; E combines both; Q adds the
early queue fullness check to the standard queue callback and returns
after its existing overflow hook, leaving the actual put_nowait operation
for accepted data. Exact rejected prototype code and raw trial data are
retained privately, not shipped as runtime. Rebased documentation-only
commit IDs may differ; compare runtime source/package identity, and do
not label a new measurement as the old exact commit.

Run each arm independently, serially, e.g. with the published wheels
verified by the H1 runner and local exact trial commits:

```sh
python scripts/benchmark_quartet.py run \
  --repo REPO --x X_FULL_SHA --y Y_FULL_SHA \
  --a-wheel WHEEL_072 --b-wheel WHEEL_073 --cpu 0 --samples 400 \
  --probe docs/benchmarks/trishul-snmp-0.7.4/studies/notification-work/probe-events.py.txt \
  --out notification-repeat.raw.json > notification-repeat.summary.json
python scripts/benchmark_quartet.py replay notification-repeat.raw.json \
  --probe docs/benchmarks/trishul-snmp-0.7.4/studies/notification-work/probe-events.py.txt
```

Use the queue snapshot with 600 samples/launch for Q and the final V1
snapshot with 400 for F. Run the command twice with a new output path and
never run timed workers concurrently. The queue/member census takes the
installed package parent path and the all-cases probe snapshot as its two
arguments; the V1 history census takes the package parent path and the
original V1 history fixture. Run them separately without timing.
`shapes.py.txt` takes the package parent path. Original controls, proof
hashes, all raw data and strict replay reports are retained privately;
the tables below include identities and the complete quartile summaries.

## Complete paired results

Each arm cell is wall p50 / wall p95 / CPU p50 / CPU p95 (µs).
Ratio/control cells have the same order; ratios are medians of *paired block ratios*,
not ratios of the arm medians. Controls are the largest same-build pair drifts.
CPU wins count the eight Y/X CPU-p50 ratios below one. No general network
latency claim follows from this local study.

### Reserved OID constant: primary

Samples/case/launch: 400; 48 serial measured launches; 115,200 timed actions.
Exact X commit: `91cedccc2688b259e2d3d6eb3a5a077ff84a1ba6`. Exact measured Y: `bca0acca5b54e27fa7b26d988269ca2713ead9b1`.
Probe SHA-256: `5ed708be5503700efa0dfc4340dc4d6d699fdd26aa911e0db41303ca3c5ed15f`; raw SHA-256: `caf806cb8699a3a13ab4863c274153b37c8a876ef8a482814f897566f34f8891` (retained privately).

| Arm | Wheel SHA-256 | Installed package SHA-256 |
|---|---|---|
| A | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` | `858b2c8121cdebebb2891a1e5e272f14557760851029f38f23cb9e40b564ead5` |
| B | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` | `5ae2d5a71983bc47598d5bef3a3daf983af3c5f868b7946ebda2e073f89498ae` |
| X | `b5328ed987b9b974e476caeddc8105de2e75282b1dbdd74f1ebbbd6f3fea54c9` | `7bc3955bb9107f88d9e4b5a34c29291b899e87b0e2db15102346f49c7a58b3eb` |
| Y | `ef4ae3fe2d15bf3777d9b74aeb5708470d03e371ee0b0409befd8bf94d001adb` | `a67b380a4267303c0a9a1267f15cc393dadf565e9da7d48f4f6939501a1ca740` |

| Case | A | B | X | Y | Y/A | Y/B | Y/X | AA max | XX max | CPU wins |
|---|---|---|---|---|---|---|---|---|---|---:|
| decode1ordered | 55.794/121.587/56.305/123.034 | 55.486/104.355/55.987/105.903 | 57.139/158.571/57.653/159.944 | 55.922/116.222/56.453/117.084 | 0.991/0.959/0.991/0.958 | 1.010/1.077/1.011/1.077 | 1.004/1.060/1.005/1.058 | 1.029/1.705/1.028/1.709 | 1.012/1.589/1.011/1.593 | 4/8 |
| decode32ordered | 422.626/668.743/423.979/670.582 | 417.524/681.888/418.614/684.001 | 435.144/733.259/435.891/736.269 | 411.711/639.037/412.858/648.640 | 0.997/0.894/0.998/0.893 | 0.990/0.943/0.991/0.948 | 0.978/0.893/0.977/0.893 | 1.054/1.058/1.054/1.068 | 1.160/1.553/1.160/1.551 | 6/8 |
| decode32reverse | 464.081/727.132/465.116/729.496 | 461.990/698.573/462.561/700.788 | 464.918/772.085/466.423/774.159 | 445.925/644.322/446.952/648.792 | 0.986/0.938/0.986/0.938 | 1.010/1.084/1.010/1.086 | 0.979/0.942/0.979/0.945 | 1.049/1.234/1.051/1.237 | 1.081/1.629/1.081/1.631 | 6/8 |
| match1ordered | 3.160/3.723/3.517/4.614 | 3.151/3.762/3.511/4.558 | 3.121/4.008/3.489/4.949 | 2.825/3.252/3.181/3.817 | 0.895/0.883/0.907/0.854 | 0.895/0.868/0.906/0.873 | 0.902/0.824/0.909/0.813 | 1.066/2.336/1.065/2.541 | 1.026/1.594/1.024/1.496 | 8/8 |
| match32ordered | 48.037/99.775/48.435/100.558 | 48.157/94.391/48.561/93.039 | 48.135/87.458/48.535/90.369 | 45.014/72.331/45.420/72.972 | 0.935/0.801/0.936/0.799 | 0.936/0.960/0.937/0.962 | 0.938/0.857/0.938/0.859 | 1.017/1.896/1.018/1.894 | 1.020/1.719/1.020/1.722 | 8/8 |
| match32reverse | 82.614/170.958/83.035/175.202 | 83.085/163.175/83.496/164.311 | 82.844/166.857/83.243/168.198 | 80.611/139.200/81.121/140.317 | 0.978/0.794/0.978/0.776 | 0.970/1.015/0.972/1.006 | 0.970/0.971/0.970/0.977 | 1.028/1.354/1.029/1.362 | 1.024/2.471/1.025/2.543 | 8/8 |

Summed pinned-CPU steal share during measured launches: 8.2% (from /proc/stat; scheduling and tail noise remain).
All preflight and timed fixture/proof hashes matched. A/B older release metrics are only compared for identical observable results.

### Reserved OID constant: repeat

Samples/case/launch: 400; 48 serial measured launches; 115,200 timed actions.
Exact X commit: `91cedccc2688b259e2d3d6eb3a5a077ff84a1ba6`. Exact measured Y: `bca0acca5b54e27fa7b26d988269ca2713ead9b1`.
Probe SHA-256: `5ed708be5503700efa0dfc4340dc4d6d699fdd26aa911e0db41303ca3c5ed15f`; raw SHA-256: `b63fb8153b5774b5ef6b744ecd585d9dbc305be99bf272c74ec57fee327ac043` (retained privately).

| Arm | Wheel SHA-256 | Installed package SHA-256 |
|---|---|---|
| A | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` | `858b2c8121cdebebb2891a1e5e272f14557760851029f38f23cb9e40b564ead5` |
| B | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` | `5ae2d5a71983bc47598d5bef3a3daf983af3c5f868b7946ebda2e073f89498ae` |
| X | `b5328ed987b9b974e476caeddc8105de2e75282b1dbdd74f1ebbbd6f3fea54c9` | `7bc3955bb9107f88d9e4b5a34c29291b899e87b0e2db15102346f49c7a58b3eb` |
| Y | `ef4ae3fe2d15bf3777d9b74aeb5708470d03e371ee0b0409befd8bf94d001adb` | `a67b380a4267303c0a9a1267f15cc393dadf565e9da7d48f4f6939501a1ca740` |

| Case | A | B | X | Y | Y/A | Y/B | Y/X | AA max | XX max | CPU wins |
|---|---|---|---|---|---|---|---|---|---|---:|
| decode1ordered | 55.438/90.243/55.969/91.025 | 56.120/105.037/56.648/106.118 | 55.862/100.287/56.401/101.674 | 55.559/134.486/56.062/135.874 | 1.002/1.446/1.002/1.438 | 0.995/1.216/0.995/1.202 | 0.992/1.091/0.991/1.086 | 1.051/1.321/1.050/1.375 | 1.074/1.903/1.074/1.886 | 5/8 |
| decode32ordered | 405.043/588.433/406.381/590.542 | 406.949/553.668/407.901/555.612 | 410.019/599.403/411.092/606.788 | 406.558/591.629/407.613/593.994 | 1.004/1.019/1.003/1.018 | 1.005/1.100/1.006/1.101 | 0.989/0.983/0.989/0.984 | 1.132/1.396/1.132/1.396 | 1.086/1.510/1.087/1.510 | 5/8 |
| decode32reverse | 444.995/639.188/446.018/641.247 | 443.613/596.573/444.625/598.317 | 447.069/643.030/448.246/644.598 | 442.084/632.439/443.017/639.980 | 0.988/1.006/0.988/1.005 | 0.996/1.006/0.996/1.002 | 0.985/1.004/0.984/1.003 | 1.176/1.174/1.177/1.198 | 1.091/1.460/1.091/1.471 | 6/8 |
| match1ordered | 3.176/3.582/3.534/4.312 | 3.141/3.953/3.501/4.904 | 3.131/3.632/3.502/4.113 | 2.805/3.345/3.171/4.022 | 0.884/0.931/0.898/0.924 | 0.893/0.887/0.904/0.881 | 0.892/0.886/0.902/0.956 | 1.022/1.953/1.021/1.786 | 1.029/1.221/1.029/1.279 | 8/8 |
| match32ordered | 48.368/91.616/48.781/92.222 | 48.266/76.358/48.663/77.049 | 47.982/75.221/48.381/75.921 | 44.716/75.441/45.124/78.356 | 0.926/0.858/0.927/0.868 | 0.929/0.950/0.930/0.951 | 0.933/0.979/0.934/0.985 | 1.025/1.784/1.025/1.781 | 1.010/1.805/1.009/1.803 | 8/8 |
| match32reverse | 82.517/142.049/82.960/143.118 | 82.832/157.619/83.246/159.057 | 83.175/136.666/83.587/137.547 | 79.699/125.624/80.112/126.365 | 0.968/0.963/0.968/0.963 | 0.961/0.870/0.962/0.883 | 0.961/0.863/0.961/0.862 | 1.252/1.828/1.257/1.830 | 1.011/1.273/1.011/1.271 | 8/8 |

Summed pinned-CPU steal share during measured launches: 6.9% (from /proc/stat; scheduling and tail noise remain).
All preflight and timed fixture/proof hashes matched. A/B older release metrics are only compared for identical observable results.

### Earliest-unused cursor: primary

Samples/case/launch: 400; 48 serial measured launches; 115,200 timed actions.
Exact X commit: `91cedccc2688b259e2d3d6eb3a5a077ff84a1ba6`. Exact measured Y: `d58861f9018485d2c2cf14c3895726212bf5a8b8`.
Probe SHA-256: `5ed708be5503700efa0dfc4340dc4d6d699fdd26aa911e0db41303ca3c5ed15f`; raw SHA-256: `a55cebe075e923bcff76069c68b529264742774630c973d4ee1feec8a5505b7a` (retained privately).

| Arm | Wheel SHA-256 | Installed package SHA-256 |
|---|---|---|
| A | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` | `858b2c8121cdebebb2891a1e5e272f14557760851029f38f23cb9e40b564ead5` |
| B | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` | `5ae2d5a71983bc47598d5bef3a3daf983af3c5f868b7946ebda2e073f89498ae` |
| X | `b5328ed987b9b974e476caeddc8105de2e75282b1dbdd74f1ebbbd6f3fea54c9` | `7bc3955bb9107f88d9e4b5a34c29291b899e87b0e2db15102346f49c7a58b3eb` |
| Y | `7341fa0f6424b72d849b4993140a53ac247cc36cc4ecf1c1039528d988f3c7d9` | `fb01a1794bd93ad5e1eb2ea4d139425d45999b08a557c9abf1cdbaf7f5ccb956` |

| Case | A | B | X | Y | Y/A | Y/B | Y/X | AA max | XX max | CPU wins |
|---|---|---|---|---|---|---|---|---|---|---:|
| decode1ordered | 55.584/110.320/56.085/112.130 | 56.746/132.061/57.259/133.619 | 56.769/154.553/57.292/156.272 | 57.107/157.990/57.645/159.458 | 1.001/1.177/1.001/1.176 | 1.009/1.245/1.008/1.235 | 0.988/1.029/0.987/1.019 | 1.033/1.436/1.032/1.470 | 1.061/2.221/1.062/2.217 | 4/8 |
| decode32ordered | 412.657/644.938/413.705/647.143 | 420.820/670.567/422.113/672.887 | 429.454/700.212/431.415/702.562 | 401.166/689.386/402.396/691.621 | 0.975/1.076/0.975/1.075 | 0.954/1.056/0.954/1.055 | 0.947/0.981/0.947/0.938 | 1.067/1.443/1.068/1.440 | 1.086/1.253/1.088/1.253 | 7/8 |
| decode32reverse | 446.233/622.196/447.485/624.516 | 451.087/716.517/452.036/719.222 | 458.678/687.327/459.918/689.893 | 464.421/716.983/465.584/719.082 | 1.025/1.151/1.024/1.150 | 1.012/0.872/1.013/0.875 | 0.992/0.989/0.991/0.988 | 1.107/5.006/1.108/4.995 | 1.069/1.131/1.070/1.131 | 5/8 |
| match1ordered | 3.191/3.862/3.562/4.919 | 3.136/4.298/3.506/4.969 | 3.153/4.082/3.537/5.034 | 3.031/3.762/3.402/4.839 | 0.953/1.021/0.958/1.092 | 0.973/0.993/0.981/1.064 | 0.965/0.929/0.969/0.956 | 1.022/2.073/1.020/1.955 | 1.019/2.000/1.020/1.744 | 7/8 |
| match32ordered | 47.992/76.347/48.400/76.889 | 47.964/97.302/48.378/98.474 | 48.160/87.698/48.568/89.237 | 35.544/66.564/35.937/71.228 | 0.738/0.863/0.740/0.863 | 0.740/0.687/0.741/0.712 | 0.735/0.767/0.737/0.816 | 1.029/3.984/1.029/3.980 | 1.022/1.995/1.021/1.996 | 8/8 |
| match32reverse | 82.544/154.924/82.998/158.256 | 82.988/164.677/83.451/165.800 | 82.998/159.783/83.428/160.865 | 82.484/162.684/82.905/163.971 | 0.995/1.017/0.995/1.016 | 0.996/0.974/0.996/0.975 | 0.990/1.057/0.990/1.058 | 1.967/1.434/1.974/1.427 | 1.032/1.517/1.032/1.518 | 6/8 |

Summed pinned-CPU steal share during measured launches: 8.9% (from /proc/stat; scheduling and tail noise remain).
All preflight and timed fixture/proof hashes matched. A/B older release metrics are only compared for identical observable results.

### Earliest-unused cursor: repeat

Samples/case/launch: 400; 48 serial measured launches; 115,200 timed actions.
Exact X commit: `91cedccc2688b259e2d3d6eb3a5a077ff84a1ba6`. Exact measured Y: `d58861f9018485d2c2cf14c3895726212bf5a8b8`.
Probe SHA-256: `5ed708be5503700efa0dfc4340dc4d6d699fdd26aa911e0db41303ca3c5ed15f`; raw SHA-256: `10be765b654f61f3f679ad61dfc9e5894fbe98e913805ee4f3f22299c2f45370` (retained privately).

| Arm | Wheel SHA-256 | Installed package SHA-256 |
|---|---|---|
| A | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` | `858b2c8121cdebebb2891a1e5e272f14557760851029f38f23cb9e40b564ead5` |
| B | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` | `5ae2d5a71983bc47598d5bef3a3daf983af3c5f868b7946ebda2e073f89498ae` |
| X | `b5328ed987b9b974e476caeddc8105de2e75282b1dbdd74f1ebbbd6f3fea54c9` | `7bc3955bb9107f88d9e4b5a34c29291b899e87b0e2db15102346f49c7a58b3eb` |
| Y | `7341fa0f6424b72d849b4993140a53ac247cc36cc4ecf1c1039528d988f3c7d9` | `fb01a1794bd93ad5e1eb2ea4d139425d45999b08a557c9abf1cdbaf7f5ccb956` |

| Case | A | B | X | Y | Y/A | Y/B | Y/X | AA max | XX max | CPU wins |
|---|---|---|---|---|---|---|---|---|---|---:|
| decode1ordered | 56.605/118.897/57.121/120.361 | 56.693/142.530/57.210/148.076 | 55.729/128.835/56.230/129.923 | 55.616/123.034/56.117/125.500 | 0.978/0.963/0.978/0.977 | 0.986/0.885/0.986/0.848 | 0.991/1.035/0.991/1.047 | 1.034/1.811/1.035/1.813 | 1.249/1.580/1.255/1.582 | 5/8 |
| decode32ordered | 423.588/702.130/424.582/704.365 | 418.153/683.851/418.819/685.965 | 422.063/658.303/423.020/661.600 | 400.372/671.317/401.622/673.192 | 0.933/0.927/0.933/0.927 | 0.963/0.960/0.963/0.960 | 0.950/0.978/0.950/0.977 | 1.048/1.147/1.049/1.174 | 1.198/1.712/1.200/1.710 | 7/8 |
| decode32reverse | 453.454/710.922/454.561/708.257 | 455.170/684.391/456.299/686.686 | 458.344/724.842/459.330/726.696 | 456.236/701.128/457.479/702.952 | 1.008/1.047/1.008/1.052 | 1.013/1.008/1.013/1.007 | 0.998/0.985/0.999/0.986 | 1.056/2.212/1.056/2.223 | 1.203/1.694/1.203/1.691 | 4/8 |
| match1ordered | 3.196/4.634/3.557/5.315 | 3.146/4.498/3.506/5.370 | 3.151/3.967/3.532/5.024 | 3.033/3.712/3.401/4.534 | 0.952/0.964/0.956/0.979 | 0.966/0.900/0.973/0.894 | 0.970/0.959/0.972/0.936 | 1.019/1.761/1.020/1.679 | 1.016/1.560/1.009/1.585 | 8/8 |
| match32ordered | 48.340/86.907/48.753/87.773 | 48.052/73.673/48.438/75.300 | 47.995/87.568/48.410/88.331 | 35.511/70.998/35.904/71.218 | 0.734/0.706/0.736/0.705 | 0.737/0.859/0.739/0.855 | 0.740/0.774/0.742/0.769 | 1.041/1.766/1.042/1.770 | 1.369/1.584/1.385/1.594 | 8/8 |
| match32reverse | 83.476/156.808/83.914/157.780 | 83.228/148.452/83.652/152.415 | 83.443/141.619/83.901/142.852 | 82.451/165.884/82.885/167.473 | 0.985/0.921/0.985/0.927 | 0.987/1.096/0.987/1.104 | 0.989/1.023/0.989/1.074 | 1.026/1.544/1.027/1.545 | 1.011/1.189/1.010/1.190 | 8/8 |

Summed pinned-CPU steal share during measured launches: 8.9% (from /proc/stat; scheduling and tail noise remain).
All preflight and timed fixture/proof hashes matched. A/B older release metrics are only compared for identical observable results.

### Both event changes: primary

Samples/case/launch: 400; 48 serial measured launches; 115,200 timed actions.
Exact X commit: `91cedccc2688b259e2d3d6eb3a5a077ff84a1ba6`. Exact measured Y: `d67e1b88cf6e0367035e6650886c406d116a1ef4`.
Probe SHA-256: `5ed708be5503700efa0dfc4340dc4d6d699fdd26aa911e0db41303ca3c5ed15f`; raw SHA-256: `139c0befb7cbd15490513f4c36503bd5b4f18833377c35267879dc17135e55e1` (retained privately).

| Arm | Wheel SHA-256 | Installed package SHA-256 |
|---|---|---|
| A | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` | `858b2c8121cdebebb2891a1e5e272f14557760851029f38f23cb9e40b564ead5` |
| B | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` | `5ae2d5a71983bc47598d5bef3a3daf983af3c5f868b7946ebda2e073f89498ae` |
| X | `b5328ed987b9b974e476caeddc8105de2e75282b1dbdd74f1ebbbd6f3fea54c9` | `7bc3955bb9107f88d9e4b5a34c29291b899e87b0e2db15102346f49c7a58b3eb` |
| Y | `45c1398798c47175276796f041b118f6ce515705d7f0e935d118d99166984861` | `c89b2ca33b81c86fbebba7adb6013583cc78e16add2c21c84a1eeedc974e4056` |

| Case | A | B | X | Y | Y/A | Y/B | Y/X | AA max | XX max | CPU wins |
|---|---|---|---|---|---|---|---|---|---|---:|
| decode1ordered | 55.704/126.025/56.215/127.168 | 56.308/119.248/56.828/120.564 | 55.498/106.825/56.023/107.876 | 55.501/141.173/56.017/144.986 | 0.987/1.042/0.987/1.059 | 0.992/1.284/0.992/1.269 | 1.004/1.231/1.004/1.225 | 1.057/1.773/1.057/1.777 | 1.079/1.725/1.080/1.725 | 3/8 |
| decode32ordered | 420.074/716.738/421.043/719.273 | 413.239/612.443/414.356/615.348 | 413.452/753.245/414.692/755.225 | 402.553/641.612/403.721/643.581 | 0.958/0.888/0.958/0.892 | 0.958/0.968/0.958/0.967 | 0.976/0.916/0.976/0.916 | 1.105/1.978/1.107/1.978 | 1.080/1.196/1.081/1.197 | 6/8 |
| decode32reverse | 476.061/808.158/477.250/811.199 | 455.092/693.359/456.682/695.389 | 460.359/714.814/461.504/718.015 | 454.052/718.702/454.990/720.661 | 0.981/0.914/0.981/0.908 | 0.991/0.985/0.991/0.980 | 0.985/0.970/0.985/0.969 | 1.261/1.905/1.265/1.846 | 1.082/1.129/1.083/1.128 | 4/8 |
| match1ordered | 3.196/3.808/3.557/4.649 | 3.151/3.893/3.522/4.800 | 3.111/3.722/3.482/4.549 | 2.720/3.972/3.086/4.744 | 0.846/0.946/0.865/0.993 | 0.857/1.094/0.872/1.053 | 0.874/1.011/0.888/1.030 | 1.026/1.801/1.034/1.764 | 1.029/1.344/1.035/1.389 | 8/8 |
| match32ordered | 48.275/95.123/48.684/96.450 | 48.255/103.999/48.651/105.001 | 48.010/74.364/48.401/75.270 | 32.125/66.259/32.545/70.892 | 0.665/0.626/0.668/0.622 | 0.669/0.656/0.672/0.659 | 0.669/0.899/0.672/0.954 | 1.047/2.298/1.047/2.236 | 1.022/1.218/1.022/1.220 | 8/8 |
| match32reverse | 83.266/166.566/83.704/173.655 | 82.814/157.154/83.236/158.310 | 82.681/164.442/83.130/168.960 | 79.198/156.517/79.649/157.644 | 0.947/0.938/0.947/0.909 | 0.958/1.027/0.958/1.027 | 0.958/0.977/0.958/0.961 | 1.027/1.388/1.027/1.374 | 1.022/1.290/1.022/1.291 | 8/8 |

Summed pinned-CPU steal share during measured launches: 9.2% (from /proc/stat; scheduling and tail noise remain).
All preflight and timed fixture/proof hashes matched. A/B older release metrics are only compared for identical observable results.

### Both event changes: repeat

Samples/case/launch: 400; 48 serial measured launches; 115,200 timed actions.
Exact X commit: `91cedccc2688b259e2d3d6eb3a5a077ff84a1ba6`. Exact measured Y: `d67e1b88cf6e0367035e6650886c406d116a1ef4`.
Probe SHA-256: `5ed708be5503700efa0dfc4340dc4d6d699fdd26aa911e0db41303ca3c5ed15f`; raw SHA-256: `c5dffd2e9316827c92180bef33e90928c23c8646e102cb337228515404e0024c` (retained privately).

| Arm | Wheel SHA-256 | Installed package SHA-256 |
|---|---|---|
| A | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` | `858b2c8121cdebebb2891a1e5e272f14557760851029f38f23cb9e40b564ead5` |
| B | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` | `5ae2d5a71983bc47598d5bef3a3daf983af3c5f868b7946ebda2e073f89498ae` |
| X | `b5328ed987b9b974e476caeddc8105de2e75282b1dbdd74f1ebbbd6f3fea54c9` | `7bc3955bb9107f88d9e4b5a34c29291b899e87b0e2db15102346f49c7a58b3eb` |
| Y | `45c1398798c47175276796f041b118f6ce515705d7f0e935d118d99166984861` | `c89b2ca33b81c86fbebba7adb6013583cc78e16add2c21c84a1eeedc974e4056` |

| Case | A | B | X | Y | Y/A | Y/B | Y/X | AA max | XX max | CPU wins |
|---|---|---|---|---|---|---|---|---|---|---:|
| decode1ordered | 55.939/143.182/56.463/144.575 | 56.498/113.692/57.016/115.650 | 56.833/142.871/57.382/144.350 | 55.782/151.848/56.316/153.356 | 1.009/1.158/1.009/1.156 | 1.003/1.282/1.004/1.299 | 0.986/1.012/0.986/1.013 | 1.045/3.842/1.044/3.829 | 1.038/1.321/1.039/1.318 | 6/8 |
| decode32ordered | 416.805/673.036/417.833/675.332 | 413.880/666.013/415.197/667.716 | 429.789/662.751/430.939/665.743 | 400.051/641.721/401.116/643.982 | 0.977/0.988/0.978/0.989 | 0.971/1.039/0.971/1.039 | 0.935/0.947/0.935/0.942 | 1.038/1.279/1.038/1.280 | 1.127/1.216/1.128/1.214 | 7/8 |
| decode32reverse | 449.005/695.803/449.992/702.737 | 453.939/658.518/455.142/660.639 | 483.224/716.447/485.662/727.262 | 465.859/754.723/466.909/754.618 | 1.005/0.998/1.004/0.989 | 1.016/1.137/1.016/1.137 | 0.984/1.062/0.985/1.058 | 1.021/1.258/1.022/1.259 | 1.138/1.234/1.139/1.234 | 4/8 |
| match1ordered | 3.209/4.463/3.576/5.055 | 3.141/4.473/3.494/5.055 | 3.131/3.912/3.491/4.950 | 2.735/4.103/3.111/4.709 | 0.852/1.039/0.872/0.937 | 0.871/0.945/0.888/0.954 | 0.875/1.105/0.894/1.027 | 1.029/1.569/1.026/1.717 | 1.055/1.079/1.051/1.100 | 8/8 |
| match32ordered | 48.403/108.638/48.821/113.192 | 48.050/99.626/48.458/100.216 | 48.107/124.588/48.515/124.567 | 32.305/75.125/32.721/75.896 | 0.667/0.656/0.670/0.632 | 0.669/0.845/0.671/0.845 | 0.669/0.723/0.672/0.724 | 1.030/2.243/1.030/2.235 | 1.083/1.344/1.082/1.351 | 8/8 |
| match32reverse | 82.998/181.655/83.423/186.438 | 83.130/159.969/83.578/161.301 | 82.722/168.339/83.183/169.827 | 79.175/165.784/79.599/167.277 | 0.957/0.801/0.957/0.799 | 0.951/1.131/0.951/1.115 | 0.961/0.950/0.962/0.949 | 1.073/1.889/1.072/1.955 | 1.042/1.320/1.042/1.314 | 8/8 |

Summed pinned-CPU steal share during measured launches: 7.2% (from /proc/stat; scheduling and tail noise remain).
All preflight and timed fixture/proof hashes matched. A/B older release metrics are only compared for identical observable results.

### Early queue full check (rejected): primary

Samples/case/launch: 600; 48 serial measured launches; 86,400 timed actions.
Exact X commit: `91cedccc2688b259e2d3d6eb3a5a077ff84a1ba6`. Exact measured Y: `a203765ad7d6b6bc626c9f9e41c4eb9f7da7ea18`.
Probe SHA-256: `218090d1cf5fd52c583e60378808d4f259f0bd893462264dcbe9a368952c635c`; raw SHA-256: `e8ac86701fc45f10575c9283b6d959c396034d917f144a554b5e8c295de9140c` (retained privately).

| Arm | Wheel SHA-256 | Installed package SHA-256 |
|---|---|---|
| A | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` | `858b2c8121cdebebb2891a1e5e272f14557760851029f38f23cb9e40b564ead5` |
| B | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` | `5ae2d5a71983bc47598d5bef3a3daf983af3c5f868b7946ebda2e073f89498ae` |
| X | `b5328ed987b9b974e476caeddc8105de2e75282b1dbdd74f1ebbbd6f3fea54c9` | `7bc3955bb9107f88d9e4b5a34c29291b899e87b0e2db15102346f49c7a58b3eb` |
| Y | `ebf0d5bbe586eaa747b2e4931651cb43de106a5fbcf6e674f27a1feafcef8cc0` | `9321cded05b718f07a3c88ce9776fab62c047123cb8fd84874f34ceccd21d912` |

| Case | A | B | X | Y | Y/A | Y/B | Y/X | AA max | XX max | CPU wins |
|---|---|---|---|---|---|---|---|---|---|---:|
| enqueue64-prefill0 | 55.228/129.803/55.677/130.979 | 55.701/122.644/56.147/124.787 | 55.047/123.751/55.486/131.109 | 62.429/143.693/62.858/145.617 | 1.130/1.190/1.129/1.192 | 1.117/1.175/1.116/1.165 | 1.129/1.122/1.128/1.130 | 1.752/1.417/1.761/1.419 | 1.038/1.838/1.038/1.863 | 0/8 |
| enqueue64-prefill32 | 65.384/149.850/65.838/152.264 | 66.086/147.476/66.544/148.733 | 65.134/140.507/65.600/141.389 | 42.955/99.916/43.384/103.864 | 0.657/0.635/0.659/0.634 | 0.649/0.690/0.651/0.706 | 0.660/0.615/0.662/0.625 | 1.018/1.551/1.020/1.544 | 1.039/2.002/1.038/1.982 | 8/8 |
| enqueue64-prefill64 | 74.748/158.541/75.253/162.894 | 75.293/166.356/75.758/168.670 | 74.241/155.244/74.712/156.252 | 23.218/42.138/23.652/42.925 | 0.309/0.224/0.313/0.228 | 0.307/0.239/0.311/0.237 | 0.312/0.272/0.316/0.279 | 1.012/1.373/1.012/1.378 | 1.032/1.628/1.032/1.621 | 8/8 |

Summed pinned-CPU steal share during measured launches: 9.3% (from /proc/stat; scheduling and tail noise remain).
All preflight and timed fixture/proof hashes matched. A/B older release metrics are only compared for identical observable results.

### Early queue full check (rejected): repeat

Samples/case/launch: 600; 48 serial measured launches; 86,400 timed actions.
Exact X commit: `91cedccc2688b259e2d3d6eb3a5a077ff84a1ba6`. Exact measured Y: `a203765ad7d6b6bc626c9f9e41c4eb9f7da7ea18`.
Probe SHA-256: `218090d1cf5fd52c583e60378808d4f259f0bd893462264dcbe9a368952c635c`; raw SHA-256: `2d0250ad6d441c68339f30307fcf9f1a51ac7e49e381e446388369c0e6575431` (retained privately).

| Arm | Wheel SHA-256 | Installed package SHA-256 |
|---|---|---|
| A | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` | `858b2c8121cdebebb2891a1e5e272f14557760851029f38f23cb9e40b564ead5` |
| B | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` | `5ae2d5a71983bc47598d5bef3a3daf983af3c5f868b7946ebda2e073f89498ae` |
| X | `b5328ed987b9b974e476caeddc8105de2e75282b1dbdd74f1ebbbd6f3fea54c9` | `7bc3955bb9107f88d9e4b5a34c29291b899e87b0e2db15102346f49c7a58b3eb` |
| Y | `ebf0d5bbe586eaa747b2e4931651cb43de106a5fbcf6e674f27a1feafcef8cc0` | `9321cded05b718f07a3c88ce9776fab62c047123cb8fd84874f34ceccd21d912` |

| Case | A | B | X | Y | Y/A | Y/B | Y/X | AA max | XX max | CPU wins |
|---|---|---|---|---|---|---|---|---|---|---:|
| enqueue64-prefill0 | 55.148/136.911/55.594/140.673 | 55.411/100.197/55.834/100.678 | 54.988/110.341/55.438/111.313 | 62.099/153.185/62.580/155.137 | 1.121/1.104/1.120/1.103 | 1.120/1.516/1.119/1.529 | 1.132/1.448/1.131/1.443 | 1.034/1.731/1.034/1.759 | 1.010/1.716/1.009/1.775 | 0/8 |
| enqueue64-prefill32 | 65.254/127.338/65.686/129.392 | 65.785/140.572/66.227/141.975 | 65.450/131.204/65.898/132.332 | 43.043/100.703/43.466/104.430 | 0.657/0.803/0.659/0.807 | 0.655/0.687/0.657/0.695 | 0.658/0.767/0.661/0.769 | 1.010/1.832/1.011/1.838 | 1.020/1.836/1.020/1.844 | 8/8 |
| enqueue64-prefill64 | 74.684/152.048/75.140/155.630 | 75.303/157.048/75.764/158.737 | 74.293/144.650/74.759/145.582 | 22.991/40.962/23.396/42.980 | 0.308/0.275/0.311/0.276 | 0.304/0.268/0.308/0.267 | 0.310/0.251/0.313/0.259 | 1.012/1.330/1.012/1.290 | 1.019/1.402/1.019/1.415 | 8/8 |

Summed pinned-CPU steal share during measured launches: 9.9% (from /proc/stat; scheduling and tail noise remain).
All preflight and timed fixture/proof hashes matched. A/B older release metrics are only compared for identical observable results.

### Final V1 historical fixture: primary

Samples/case/launch: 400; 48 serial measured launches; 230,400 timed actions.
Exact X commit: `91cedccc2688b259e2d3d6eb3a5a077ff84a1ba6`. Exact measured Y: `d67e1b88cf6e0367035e6650886c406d116a1ef4`.
Probe SHA-256: `c1955699ccd12ba4716566496689037a965ed85a6bd2da9a2e86051a8ecb0bce`; raw SHA-256: `db60abb2f0f90f6dfb53d50e7538f1d14a7c3ac159886dbc99d385739c701491` (retained privately).

| Arm | Wheel SHA-256 | Installed package SHA-256 |
|---|---|---|
| A | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` | `858b2c8121cdebebb2891a1e5e272f14557760851029f38f23cb9e40b564ead5` |
| B | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` | `5ae2d5a71983bc47598d5bef3a3daf983af3c5f868b7946ebda2e073f89498ae` |
| X | `b5328ed987b9b974e476caeddc8105de2e75282b1dbdd74f1ebbbd6f3fea54c9` | `7bc3955bb9107f88d9e4b5a34c29291b899e87b0e2db15102346f49c7a58b3eb` |
| Y | `45c1398798c47175276796f041b118f6ce515705d7f0e935d118d99166984861` | `c89b2ca33b81c86fbebba7adb6013583cc78e16add2c21c84a1eeedc974e4056` |

| Case | A | B | X | Y | Y/A | Y/B | Y/X | AA max | XX max | CPU wins |
|---|---|---|---|---|---|---|---|---|---|---:|
| v1history-int-decode | 12.331/16.666/12.754/17.186 | 12.613/20.168/13.045/20.825 | 12.636/20.228/13.057/20.934 | 12.726/21.329/13.165/22.276 | 1.025/1.210/1.026/1.270 | 1.016/1.079/1.016/1.121 | 1.004/1.035/1.005/1.035 | 1.026/1.188/1.028/1.191 | 1.023/2.418/1.022/2.628 | 4/8 |
| v1history-int-encode | 7.710/10.189/8.090/10.640 | 11.181/18.018/11.582/18.675 | 10.921/18.720/11.364/19.465 | 11.018/19.061/11.415/19.922 | 1.430/1.849/1.415/1.836 | 0.985/1.016/0.988/0.999 | 1.006/1.011/1.006/1.023 | 1.060/1.566/1.059/1.583 | 1.086/3.628/1.084/3.421 | 3/8 |
| v1history-int-event | 18.991/28.774/19.444/29.470 | 19.384/39.785/19.840/40.806 | 19.739/45.229/20.180/48.651 | 19.702/35.276/20.170/40.711 | 1.040/1.589/1.040/1.596 | 1.013/0.850/1.013/0.940 | 0.999/0.828/1.000/0.889 | 1.033/3.408/1.033/3.315 | 1.023/1.391/1.023/1.496 | 4/8 |
| v1history-int-listen | 36.012/73.647/36.578/74.444 | 37.092/112.330/37.650/108.882 | 37.790/101.480/38.371/102.602 | 38.116/109.124/38.667/110.135 | 1.052/1.270/1.051/1.271 | 1.020/1.105/1.020/1.092 | 1.003/0.812/1.003/0.816 | 1.084/2.536/1.083/2.530 | 1.016/1.786/1.017/1.588 | 4/8 |
| v1history-int-loopback | 136.454/285.553/137.645/287.116 | 116.402/252.406/117.509/254.135 | 118.990/276.276/120.062/277.909 | 118.143/258.498/119.248/260.120 | 0.862/0.961/0.863/0.961 | 1.012/1.011/1.011/1.011 | 1.004/1.019/1.005/1.018 | 1.019/1.224/1.018/1.223 | 1.049/1.518/1.049/1.516 | 3/8 |
| v1history-int-send | 34.011/85.966/34.545/86.938 | 39.468/97.777/40.042/99.766 | 39.483/99.761/40.083/101.114 | 39.997/124.853/40.586/130.154 | 1.179/1.524/1.180/1.541 | 1.024/1.064/1.024/1.073 | 1.017/1.223/1.017/1.285 | 1.042/2.546/1.043/2.538 | 1.036/1.567/1.037/1.565 | 2/8 |
| v1history-intip-decode | 15.749/24.405/16.165/25.111 | 15.839/24.922/16.260/26.384 | 16.213/23.008/16.648/23.569 | 16.245/24.856/16.679/26.299 | 1.029/1.070/1.029/1.068 | 1.021/1.009/1.021/1.009 | 1.004/1.137/1.003/1.141 | 1.049/3.027/1.051/3.436 | 1.031/1.274/1.029/1.284 | 3/8 |
| v1history-intip-encode | 10.938/15.970/11.341/16.520 | 17.623/26.319/18.049/26.895 | 17.538/28.854/17.976/30.322 | 17.457/28.247/17.871/28.748 | 1.614/1.752/1.594/1.876 | 1.000/0.867/1.000/0.879 | 0.989/0.943/0.988/0.927 | 1.053/1.077/1.052/1.072 | 1.065/2.332/1.064/2.310 | 5/8 |
| v1history-intip-event | 24.027/38.212/24.515/39.133 | 24.588/62.060/25.064/64.124 | 25.340/58.234/25.821/61.154 | 24.944/62.647/25.412/65.132 | 1.038/1.469/1.037/1.479 | 1.023/1.033/1.023/1.046 | 0.988/1.222/0.988/1.232 | 1.045/3.054/1.045/3.007 | 1.062/3.232/1.061/3.203 | 5/8 |
| v1history-intip-listen | 41.926/106.269/42.500/108.197 | 42.369/101.329/42.920/102.376 | 42.738/105.117/43.341/106.163 | 42.717/103.513/43.274/104.435 | 1.011/1.009/1.011/0.988 | 1.015/1.105/1.015/1.102 | 1.002/0.967/1.002/0.925 | 1.040/1.911/1.040/1.910 | 1.057/4.359/1.056/4.244 | 4/8 |
| v1history-intip-loopback | 157.982/362.056/159.638/366.368 | 134.133/284.155/135.520/289.476 | 138.897/306.262/140.078/307.875 | 134.619/284.606/135.690/286.344 | 0.862/0.895/0.862/0.887 | 1.030/1.098/1.029/1.062 | 0.972/0.975/0.971/0.975 | 1.112/1.249/1.118/1.227 | 1.057/1.297/1.056/1.296 | 6/8 |
| v1history-intip-send | 40.691/107.185/41.262/108.347 | 48.718/104.059/49.264/104.981 | 49.825/151.263/50.407/152.440 | 49.054/133.234/49.630/134.912 | 1.210/1.324/1.207/1.321 | 1.008/1.140/1.008/1.138 | 0.990/0.921/0.990/0.925 | 1.020/1.231/1.018/1.279 | 1.049/1.962/1.049/1.908 | 6/8 |

Summed pinned-CPU steal share during measured launches: 10.2% (from /proc/stat; scheduling and tail noise remain).
All preflight and timed fixture/proof hashes matched. A/B older release metrics are only compared for identical observable results.

### Final V1 historical fixture: repeat

Samples/case/launch: 400; 48 serial measured launches; 230,400 timed actions.
Exact X commit: `91cedccc2688b259e2d3d6eb3a5a077ff84a1ba6`. Exact measured Y: `d67e1b88cf6e0367035e6650886c406d116a1ef4`.
Probe SHA-256: `c1955699ccd12ba4716566496689037a965ed85a6bd2da9a2e86051a8ecb0bce`; raw SHA-256: `94a738020c81b7d4bfadd927c01effe15a5eb2c35e71a0013c1c9c3f5e7bd000` (retained privately).

| Arm | Wheel SHA-256 | Installed package SHA-256 |
|---|---|---|
| A | `333b8225691d1babfa5dde6aefc46d80781052b9978177e85c7eac7587dedd6d` | `858b2c8121cdebebb2891a1e5e272f14557760851029f38f23cb9e40b564ead5` |
| B | `ce15bc0fc00640e5ae559915ebdf7679368c0600bbab16e3413ccf62f7a15c59` | `5ae2d5a71983bc47598d5bef3a3daf983af3c5f868b7946ebda2e073f89498ae` |
| X | `b5328ed987b9b974e476caeddc8105de2e75282b1dbdd74f1ebbbd6f3fea54c9` | `7bc3955bb9107f88d9e4b5a34c29291b899e87b0e2db15102346f49c7a58b3eb` |
| Y | `45c1398798c47175276796f041b118f6ce515705d7f0e935d118d99166984861` | `c89b2ca33b81c86fbebba7adb6013583cc78e16add2c21c84a1eeedc974e4056` |

| Case | A | B | X | Y | Y/A | Y/B | Y/X | AA max | XX max | CPU wins |
|---|---|---|---|---|---|---|---|---|---|---:|
| v1history-int-decode | 12.262/17.087/12.676/17.578 | 12.478/21.730/12.932/22.538 | 12.784/19.230/13.229/20.122 | 12.556/19.181/12.997/19.978 | 1.035/1.198/1.036/1.218 | 1.015/0.983/1.017/1.008 | 0.984/1.207/0.984/1.207 | 1.039/2.143/1.041/2.107 | 1.060/1.509/1.059/1.506 | 6/8 |
| v1history-int-encode | 7.790/11.316/8.180/11.838 | 11.083/18.976/11.479/19.602 | 11.131/16.370/11.536/17.863 | 10.825/16.180/11.239/17.017 | 1.400/1.345/1.386/1.340 | 0.982/0.803/0.984/0.808 | 0.971/1.032/0.971/1.030 | 1.060/1.180/1.060/1.126 | 1.032/1.265/1.031/1.316 | 7/8 |
| v1history-int-event | 19.013/37.445/19.451/38.302 | 19.331/29.555/19.774/30.432 | 19.654/37.655/20.090/39.208 | 19.421/32.767/19.892/33.483 | 1.024/0.980/1.023/0.964 | 1.005/0.957/1.004/0.958 | 0.988/0.893/0.988/0.892 | 1.015/1.224/1.016/1.220 | 1.052/2.770/1.053/2.735 | 5/8 |
| v1history-int-listen | 36.075/77.019/36.630/78.787 | 37.260/109.334/37.808/122.694 | 37.457/83.691/38.031/84.463 | 37.828/100.543/38.422/101.790 | 1.040/1.294/1.040/1.281 | 1.018/0.879/1.017/0.843 | 1.004/1.240/1.003/1.252 | 1.034/1.415/1.034/1.423 | 1.062/1.775/1.062/1.776 | 2/8 |
| v1history-int-loopback | 142.240/295.511/143.666/296.954 | 115.806/251.358/116.941/252.752 | 115.142/253.483/116.171/255.041 | 117.224/275.911/118.331/277.569 | 0.803/0.846/0.803/0.847 | 0.997/1.063/0.997/1.063 | 0.993/1.024/0.992/1.018 | 1.112/1.310/1.111/1.312 | 1.073/1.559/1.073/1.558 | 4/8 |
| v1history-int-send | 34.281/89.823/34.818/90.745 | 39.859/118.096/40.450/119.713 | 39.468/97.226/40.040/102.791 | 39.251/94.817/39.814/95.788 | 1.140/1.030/1.139/1.029 | 0.992/0.901/0.991/0.874 | 1.004/0.982/1.004/0.980 | 1.022/1.367/1.021/1.365 | 1.031/1.667/1.033/1.723 | 3/8 |
| v1history-intip-decode | 15.597/23.218/16.003/23.729 | 15.770/19.872/16.185/20.439 | 16.203/25.508/16.636/26.965 | 16.170/23.985/16.608/24.596 | 1.041/0.916/1.042/0.929 | 1.022/1.178/1.023/1.196 | 1.001/0.957/1.003/0.885 | 1.027/1.335/1.026/1.342 | 1.042/2.347/1.043/2.320 | 4/8 |
| v1history-intip-encode | 10.926/14.742/11.314/15.243 | 17.132/24.096/17.553/24.646 | 17.274/27.506/17.693/28.247 | 17.302/25.082/17.733/26.038 | 1.561/1.585/1.545/1.590 | 1.000/1.168/1.002/1.169 | 0.992/0.926/0.992/0.936 | 1.044/2.023/1.045/1.992 | 1.063/1.602/1.063/1.579 | 5/8 |
| v1history-intip-event | 24.418/71.047/24.902/72.265 | 24.295/37.455/24.764/38.346 | 24.754/43.000/25.232/46.170 | 24.698/51.185/25.177/53.394 | 1.013/0.712/1.012/0.716 | 1.020/1.422/1.019/1.468 | 0.998/1.170/0.998/1.190 | 1.023/1.620/1.023/1.609 | 1.029/1.855/1.029/1.843 | 5/8 |
| v1history-intip-listen | 41.821/97.587/42.397/99.190 | 42.239/110.912/42.825/116.232 | 42.424/90.094/42.980/91.246 | 42.364/95.368/42.973/97.197 | 1.018/0.925/1.018/0.927 | 1.003/0.995/1.004/0.996 | 0.992/0.966/0.992/0.982 | 1.044/1.756/1.044/1.809 | 1.056/4.314/1.057/4.294 | 6/8 |
| v1history-intip-loopback | 163.262/342.599/164.549/348.170 | 130.829/270.375/131.858/271.762 | 134.759/290.852/135.954/292.500 | 132.440/286.450/133.506/288.082 | 0.833/0.809/0.833/0.810 | 0.999/0.961/1.000/0.962 | 0.991/0.946/0.990/0.946 | 1.133/1.182/1.131/1.182 | 1.079/1.242/1.081/1.243 | 4/8 |
| v1history-intip-send | 40.400/118.431/40.944/119.453 | 48.773/102.902/49.329/104.079 | 48.989/106.138/49.580/107.150 | 49.029/109.099/49.623/109.996 | 1.195/0.892/1.192/0.922 | 1.006/1.059/1.006/1.058 | 1.002/0.944/1.002/0.944 | 1.040/1.186/1.040/1.186 | 1.030/1.515/1.029/1.515 | 4/8 |

Summed pinned-CPU steal share during measured launches: 7.6% (from /proc/stat; scheduling and tail noise remain).
All preflight and timed fixture/proof hashes matched. A/B older release metrics are only compared for identical observable results.
