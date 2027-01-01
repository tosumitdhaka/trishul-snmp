# Public SNMPv2c notification integration under fixed resource limits

**Clean T/E comparison at the measured public boundaries:** all 41,472 timed offered notifications were observed by the receiving peer or listener, including 3,456 verified INFORM responses. For 26-binding trap bursts of 16 sends, Trishul's public sender completed actual peer receipt in **5.909 / 5.825 ms** versus the PySNMP full engine's **96.615 / 122.397 ms** across swapped placements; receipt times for actual listener bursts were **6.090 / 5.213 ms** versus **61.215 / 55.517 ms**. T/E receipt-batch p50 was lower for T in every paired block for each case. These are fixed localhost offer and callback-completion boundaries, not standalone encode/decode or packet capacity claims.

**Operational exception in D, despite verified delivery:** the PySNMP 7.1.38 public v1arch sender emitted unhandled asynchronous `AttributeError: 'NoneType' object has no attribute 'getComponentByPosition'` diagnostics during its timed workload. At least seven occurrences were observed in available command output; exact total and per-phase attribution were not captured. Every D explicit receipt/ACK gate did complete with all expected typed packets; that does not make the sender operationally clean. All D observations are retained, labeled delivery-valid but operationally failed, and its descriptive ratios are not presented as a clean apples-to-apples operational comparison. See [sanitized diagnostic and exact installed-source investigation](diagnostics.json). No workaround, silent exclusion, modification of installed PySNMP, or extra timed rerun was performed.

<!-- tables:start -->
### Sender profile

30 independent workers, 23,040 offered / 23,040 exact receipts, 1,920 verified INFORM ACKs, 5,040 measured batches; 180 warmup events and 60 warmup ACKs excluded. No explicit receipt/ACK gate failures, gaps, duplicates or reordered events. Collection 2027-01-01T10:44:34+00:00 to 2027-01-01T10:47:13+00:00 UTC.

**D is operationally failed despite verified delivery**: installed public v1arch sender emitted unhandled background errors. D timing columns and D/T ratios are descriptive retained observations, not a clean comparative arm. The independent T/E pairs retain their full reported schedule; no D observations were deleted.

Each cell is placement 1 / 2. Times are milliseconds, medians of independent worker p50 (or p95); serial batch = one actual receipt; burst batch = time from first offer to the last of 16 verified receipts.

| Case | T receipt p50 ms | D receipt p50 ms | E receipt p50 ms | T receipt p95 ms | D receipt p95 ms | E receipt p95 ms |
|---|---|---|---|---|---|---|
| TRAP 3 bindings / serial | 0.261 / 0.398 | 1.351 / 1.554 | 1.529 / 1.995 | 0.621 / 1.373 | 2.745 / 3.838 | 3.884 / 5.236 |
| TRAP 26 bindings / serial | 0.508 / 0.554 | 7.268 / 7.318 | 6.730 / 9.112 | 1.013 / 1.365 | 13.580 / 14.178 | 13.696 / 16.839 |
| TRAP 3 bindings / burst16 | 2.112 / 2.295 | 22.862 / 20.501 | 21.875 / 25.444 | 3.952 / 3.665 | 34.731 / 41.281 | 36.894 / 53.272 |
| TRAP 26 bindings / burst16 | 5.909 / 5.825 | 121.458 / 122.023 | 96.615 / 122.397 | 10.393 / 8.606 | 165.848 / 152.491 | 129.810 / 151.998 |
| INFORM 3 bindings / serial | 0.291 / 0.320 | 1.510 / 1.429 | 1.630 / 2.087 | 1.075 / 0.879 | 3.586 / 4.724 | 5.362 / 4.003 |
| INFORM 26 bindings / serial | 0.577 / 0.620 | 7.309 / 7.128 | 8.599 / 8.472 | 2.019 / 1.317 | 10.289 / 13.478 | 15.615 / 16.618 |

Sender public await cost per call (including notification generation and, for INFORM, its response wait). Trap API return is not a receiver confirmation.

| Case | T API wall p50 | D API wall p50 | E API wall p50 | T API wall p95 | D API wall p95 | E API wall p95 | T API CPU p50 | D API CPU p50 | E API CPU p50 |
|---|---|---|---|---|---|---|---|---|---|
| TRAP 3 bindings / serial | 0.172 / 0.204 | 1.285 / 1.343 | 1.474 / 1.731 | 0.475 / 1.240 | 2.224 / 3.770 | 3.345 / 5.119 | 0.172 / 0.219 | 1.287 / 1.344 | 1.475 / 1.732 |
| TRAP 26 bindings / serial | 0.389 / 0.446 | 7.226 / 7.320 | 6.654 / 8.724 | 0.739 / 1.490 | 12.152 / 14.114 | 13.663 / 16.633 | 0.390 / 0.447 | 7.227 / 7.321 | 6.655 / 8.726 |
| TRAP 3 bindings / burst16 | 0.057 / 0.062 | 1.224 / 1.225 | 1.112 / 1.356 | 0.176 / 0.340 | 3.099 / 2.883 | 3.375 / 4.692 | 0.057 / 0.063 | 1.225 / 1.222 | 1.113 / 1.357 |
| TRAP 26 bindings / burst16 | 0.297 / 0.275 | 7.196 / 6.705 | 5.850 / 7.012 | 0.719 / 0.771 | 12.546 / 11.764 | 9.415 / 12.559 | 0.298 / 0.276 | 7.188 / 6.707 | 5.852 / 7.014 |
| INFORM 3 bindings / serial | 0.847 / 0.933 | 3.392 / 3.461 | 3.866 / 4.810 | 2.160 / 2.403 | 5.909 / 9.578 | 8.978 / 8.589 | 0.458 / 0.548 | 3.032 / 2.895 | 3.389 / 4.019 |
| INFORM 26 bindings / serial | 1.985 / 1.939 | 16.113 / 15.857 | 18.637 / 20.555 | 5.557 / 3.242 | 29.557 / 23.980 | 33.296 / 34.935 | 0.961 / 1.031 | 14.639 / 14.791 | 16.814 / 19.345 |

Receipt-batch p50 paired competitor/T ratios; above 1 means T lower. Direction counts and same-build max symmetric variation accompany ratios (not confidence intervals).

| Case | D/T | D slower | E/T | E slower | T/T control | D/D control | E/E control |
|---|---|---|---|---|---|---|---|
| TRAP 3 bindings / serial | 5.17 / 3.49 | 3/3 / 3/3 | 5.85 / 6.76 | 3/3 / 3/3 | 1.02 / 1.29 | 1.63 / 1.06 | 1.11 / 1.07 |
| TRAP 26 bindings / serial | 13.60 / 13.20 | 3/3 / 3/3 | 14.73 / 16.44 | 3/3 / 3/3 | 1.06 / 1.30 | 1.22 / 1.04 | 1.32 / 1.27 |
| TRAP 3 bindings / burst16 | 10.83 / 8.93 | 3/3 / 3/3 | 9.11 / 10.74 | 3/3 / 3/3 | 1.20 / 1.41 | 1.18 / 1.19 | 1.60 / 1.06 |
| TRAP 26 bindings / burst16 | 20.56 / 20.67 | 3/3 / 3/3 | 16.35 / 20.74 | 3/3 / 3/3 | 1.36 / 1.00 | 1.17 / 1.09 | 2.05 / 1.02 |
| INFORM 3 bindings / serial | 5.19 / 4.46 | 3/3 / 3/3 | 5.26 / 6.76 | 3/3 / 3/3 | 1.04 / 1.16 | 1.23 / 1.32 | 1.00 / 1.35 |
| INFORM 26 bindings / serial | 15.86 / 12.83 | 3/3 / 3/3 | 15.03 / 13.90 | 3/3 / 3/3 | 1.16 / 1.56 | 1.19 / 1.37 | 1.01 / 1.21 |

Peak RSS (MiB) before and after active workloads; process CPU seconds up to final measured usage (includes harness/validation and warmups).

| Arm | Initial RSS | Active RSS | Process CPU s |
|---|---|---|---|
| T | 18.00 / 24.56 | 20.88 / 24.56 | 0.62 / 0.59 |
| D | 18.00 / 26.49 | 29.55 / 29.55 | 4.34 / 4.25 |
| E | 19.11 / 23.08 | 29.43 / 29.43 | 4.22 / 4.78 |

sender, placement 1 client/peer CPUs [0, 1]; client steal 3.6–27.3%, peer steal 3.0–15.2%; peer peak RSS 21.11 MiB.

sender, placement 2 client/peer CPUs [1, 0]; client steal 6.9–32.7%, peer steal 2.9–10.4%; peer peak RSS 21.59 MiB.

### Listener profile

24 independent workers, 18,432 offered / 18,432 exact receipts, 1,536 verified INFORM ACKs, 4,032 measured batches; 144 warmup events and 48 warmup ACKs excluded. No explicit receipt/ACK gate failures, gaps, duplicates or reordered events. Collection 2027-01-01T10:47:13+00:00 to 2027-01-01T10:48:38+00:00 UTC.

Each cell is placement 1 / 2. Times are milliseconds, medians of independent worker p50 (or p95); serial batch = one actual receipt; burst batch = time from first offer to the last of 16 verified receipts.

| Case | T receipt p50 ms | E receipt p50 ms | T receipt p95 ms | E receipt p95 ms |
|---|---|---|---|---|
| TRAP 3 bindings / serial | 0.291 / 0.302 | 1.035 / 0.996 | 1.424 / 0.704 | 4.062 / 2.630 |
| TRAP 26 bindings / serial | 0.482 / 0.478 | 4.248 / 3.541 | 1.030 / 1.658 | 8.653 / 7.065 |
| TRAP 3 bindings / burst16 | 2.060 / 1.979 | 12.881 / 12.384 | 4.156 / 3.160 | 21.459 / 19.348 |
| TRAP 26 bindings / burst16 | 6.090 / 5.213 | 61.215 / 55.517 | 10.486 / 8.012 | 87.147 / 75.938 |
| INFORM 3 bindings / serial | 0.454 / 0.389 | 1.896 / 1.551 | 1.158 / 1.109 | 3.738 / 2.583 |
| INFORM 26 bindings / serial | 0.731 / 0.697 | 6.756 / 5.929 | 2.500 / 1.762 | 16.014 / 9.677 |

INFORM ACK round trip at the fixed raw source, with request ID and typed echoed payload verified. This is distinct from event/callback receipt.

| Case | T ACK p50 ms | E ACK p50 ms | T ACK p95 ms | E ACK p95 ms |
|---|---|---|---|---|
| INFORM 3 bindings / serial | 0.498 / 0.412 | 1.989 / 1.632 | 1.800 / 1.193 | 3.968 / 2.813 |
| INFORM 26 bindings / serial | 0.696 / 0.730 | 6.857 / 6.055 | 2.473 / 1.832 | 17.992 / 9.800 |

Receipt-batch p50 paired competitor/T ratios; above 1 means T lower. Direction counts and same-build max symmetric variation accompany ratios (not confidence intervals).

| Case | E/T | E slower | T/T control | E/E control |
|---|---|---|---|---|
| TRAP 3 bindings / serial | 3.87 / 3.71 | 4/4 / 4/4 | 1.40 / 1.06 | 1.13 / 1.12 |
| TRAP 26 bindings / serial | 8.11 / 7.20 | 4/4 / 4/4 | 1.16 / 1.05 | 1.12 / 1.07 |
| TRAP 3 bindings / burst16 | 6.13 / 6.64 | 4/4 / 4/4 | 1.01 / 1.26 | 1.38 / 1.34 |
| TRAP 26 bindings / burst16 | 10.12 / 9.48 | 4/4 / 4/4 | 1.18 / 1.36 | 1.06 / 1.04 |
| INFORM 3 bindings / serial | 4.82 / 3.95 | 4/4 / 4/4 | 1.18 / 1.40 | 1.29 / 1.15 |
| INFORM 26 bindings / serial | 10.18 / 8.17 | 4/4 / 4/4 | 1.26 / 1.08 | 1.10 / 1.11 |

Peak RSS (MiB) before and after active workloads; process CPU seconds up to final measured usage (includes harness/validation and warmups).

| Arm | Initial RSS | Active RSS | Process CPU s |
|---|---|---|---|
| T | 18.00 / 20.47 | 19.88 / 20.47 | 0.60 / 0.53 |
| E | 18.00 / 19.44 | 27.49 / 27.49 | 2.53 / 2.22 |

listener, placement 1 client/peer CPUs [0, 1]; client steal 7.6–19.5%, peer steal 3.2–13.0%; peer peak RSS 21.24 MiB.

listener, placement 2 client/peer CPUs [1, 0]; client steal 5.6–21.4%, peer steal 2.0–7.9%; peer peak RSS 21.24 MiB.
<!-- tables:end -->

## Scope and exact builds

This is an independent public-notification profile of the [capped baseline](../README.md) and [heavy-table study](../heavy/README.md), not an isolated codec benchmark. **T** = Trishul Python 0.7.4 from merged main [fedcf83](https://github.com/tosumitdhaka/trishul-snmp/commit/fedcf83afed976cf80379afeb160986eb4b8f92f); **D** = PySNMP 7.1.38 public v1arch asyncio sender (SnmpDispatcher); **E** = PySNMP 7.1.38 public v3arch asyncio sender and full-engine NotificationReceiver. All measured packets are SNMPv2c, despite the PySNMP architecture names. The exact [wheel/build hash closure](../wheels.lock) and [production wheel preparation](../README.md#reproduce-or-audit) are unchanged; the environment was reconstructed from those hashes after the earlier study. Each worker and fixed peer verifies its installed package payload digest and Python version. Machine details and contention are in these new raw records; do not pool earlier timings.

Linux restricts every client, peer and controller to one logical guest CPU and **both hard and soft RLIMIT_AS of 1,073,741,824 bytes before exec**. Each child proves the limit, singleton affinity including observed threads, and rejection of an additional inaccessible 1 GiB anonymous mapping (ENOMEM). Controller uses a third CPU. Two placements swap client and peer CPUs. This is an address-space limit, not a cgroup physical-RSS ceiling or reserved physical core; shared VM steal remains possible. Reported process RSS is Linux high-water ru_maxrss; process CPU clocks sampled separately from wall clocks are not utilization fractions. CPU accounting may differ on short intervals. No absolute monotonic timestamps, host identifiers or private paths are published.

## Notification work

One valid synthetic notification OID in the documentation enterprise number 32473, fixed sysUpTime.0 = 123456, mandatory snmpTrapOID.0, and unique INTEGER sequence binding identifying each notification. Small payload = 3 total varbinds (mandatory two and sequence), large = 26 total (mandatory two, sequence and 23 mixed typed OctetString/ObjectIdentifier/Counter32/Gauge32/TimeTicks/IpAddress/INTEGERs). OIDs, values, integer tags, order and exact number of returned bindings are checked. The IP-valued field is documentation data, not a traffic destination. All traffic is UDP IPv4 localhost, one reused sender socket/target or listening socket. Timeout 2 s and zero protocol retries for public senders. No invalid/fault-injection traffic.

| Case | Timed batches per worker | Events per batch | Actual expected receipts / ACKs |
|---|---:|---:|---:|
| TRAP small / serial | 32 | 1 | 32 / 0 |
| TRAP large / serial | 32 | 1 | 32 / 0 |
| TRAP small / burst | 20 | 16 | 320 / 0 |
| TRAP large / burst | 20 | 16 | 320 / 0 |
| INFORM small / serial | 32 | 1 | 32 / 32 |
| INFORM large / serial | 32 | 1 | 32 / 32 |

Every case starts with an excluded one-event warmup. Serial means the controller verifies the one preceding receipt/ACK and quiet drain before permitting the next operation. Burst means 16 valid notification sends in immediate succession, without calls deliberately spaced by sleep. The source sends all 16 raw packets together for listener bursts; public sender bursts perform 16 sequential public async awaits without pacing, not a 16-way concurrent API workload. Each batch is followed by an explicit 8 ms quiet drain outside timed intervals, with a 3 s receipt watchdog; any missing/extra, duplicate, out-of-order or malformed event, failed ACK or unexpected source socket aborts collection. No dropped or slow samples are silently deleted.

**Sender direction:** T, D and E each use the public notification send API. The same separately constrained low-level loopback peer verifies every actual datagram including SNMP version, community, PDU type, request ID for ACK and exact typed bindings. Its timestamp is the peer's UDP receipt callback entry. It echoes INFORM request ID and ordered bindings, zero error status/index, and verifies the constructed ACK before transmission. The public API result is checked including error indication/status/index and echoed bindings; T also exposes request ID, matched to the peer's actual ID. PySNMP public trap APIs expose an empty successful result rather than the wire ID, not an ACK. D uses supported numeric ObjectType inputs with lookupMib=True: on 7.1.38 the raw lookupMib=False notification path does not initialize its input varbinds; we do not modify installed code or route around its public API. E uses the same numeric ObjectType path. T accepts numeric OIDs and typed values. Native input construction happens before each batch; public library work, including its own MIB resolution/notification generation, is included.

**Listener direction:** a common fixed raw peer constructs and validates benign numeric notifications before timing their sends. T uses public SnmpNotificationListener.receive(), verifies exposed community/version-related event semantics, trap/inform classification, uptime, notification OID and source socket in addition to all typed bindings. E uses the public full-engine NotificationReceiver callback and verifies every typed binding; unlike T's event model, this callback does not surface the same wire metadata/queue metrics. The common source sends known exact PDU headers and verifies every INFORM ACK's request ID, response status and exact echoed binding payload. PySNMP's v1arch is a lower-level dispatcher, not the same actual notification-receiver API, so there is no D listener row. The measured T listener's library-drop and UDP-queue drop counts must remain zero; E does not expose equivalent metrics through this callback, but its exact offered/received sequences verify no missing events in this completed workload.

**Timing boundaries:** sender per-call wall and CPU cover the public await only; checking its return occurs outside that timer. Send-to-receipt wall is from immediately before each public send await to the common peer's arrival callback. It is not network RTT or sender-await duration. The whole sender batch API duration includes the public calls, per-call clocks and their return checks; the burst receipt batch duration covers first public call start to last actual datagram receipt. For listeners, per-event delay is fixed peer sendto start → actual candidate receive/callback entry; T uses a structured event, E a callback with typed varbinds. For listener burst batch delay, timing spans the first offered raw packet to last callback, not a fabricated average single-event timing. INFORM listener ACK latency is independently source sendto start → receipt of the valid ACK. Both loops share the host Linux monotonic clock. Retained event-level burst observations are correlated within batches; the report's primary burst comparison is **whole-batch time**. Peer payload checks/digest bookkeeping and all explicit drain periods are outside receipt endpoint timestamps (ACK construction/checking is included in the actual ACK path). This is a benign fixed bounded offer experiment, not a sustained saturation or server capacity test.

Both profiles run strictly serial fresh workers over CPU-swapped placements. Sender: three balanced T/D/E blocks and one duplicate pair per arm per placement, 30 workers. Listener: four balanced T/E comparison pairs and one duplicate pair per arm per placement, 24 workers. The same case rotation is shared within each comparison block; control variation is reported independently, not used as a confidence interval. Each table aggregates within-worker p50 or nearest-rank p95 across independent comparison workers, with paired competitor/T ratios based on matching block values. Raw data also include event-level and batch timings, return/receipt/ACK identities and counts, wire packet lengths, phase CPU/RSS and worker-level steal deltas.

No SNMPv1/v3, remote devices, WAN latency, notification flood/saturation, deliberate loss, symbolic MIB resolution workload, cryptography, CLI or standalone encode/decode timing is included. The small and large valid notifications and the fixed serial/burst offer sizes are in the versioned [workload contract](workloads.json).

## Reproduce and validate

Use the existing [baseline preparation](../README.md#reproduce-or-audit) and Linux with at least three allowed logical CPUs. After setup no network other than IPv4 loopback is used.

```bash
bench="$PWD/docs/benchmarks/trishul-snmp-0.7.4_vs_pysnmp-7.1.38"
notify="$bench/notifications"
work="$(mktemp -d)"
git worktree add --detach "$work/source" fedcf83afed976cf80379afeb160986eb4b8f92f
python3 "$bench/prepare.py" "$work/source" "$work/env"
# Run in this order, never simultaneously.
for mode in sender listener; do
  python3 "$notify/run.py" --mode "$mode" --smoke --trishul "$work/env/T/bin/python" \
    --pysnmp "$work/env/P/bin/python" --output "$work/$mode-smoke.json"
  python3 "$notify/run.py" --mode "$mode" --trishul "$work/env/T/bin/python" \
    --pysnmp "$work/env/P/bin/python" --output "$work/$mode.json"
done
```

Evidence files: [raw index and original SHA-256](raw-index.json) and [lossless plain-JSON block shards](raw/), [sender CSV](sender.csv), [listener CSV](listener.csv), and separate [sender preflight](sender-smoke.json) and [listener preflight](listener-smoke.json). A failed collection preserves an attempt ledger with phase/batch counts locally; outputs are never overwritten. The checked-in complete delivery-valid raw JSON includes relative durations rather than absolute monotonic timestamps. Preflight timing arrays are only incidental to functional parity checks and excluded from comparison. From a standalone extracted parent benchmark directory, offline:

```bash
python3 notifications/replay.py --reference
python3 notifications/report_tables.py --check
python3 notifications/test_replay.py
```

Each raw profile is split into plain JSON worker groups of at most two workers. Replay reconstructs the byte-identical original collector JSON, including canonical serialization, checks its exact original SHA-256 and byte count, and then validates all observations. Strict replay validates resource bounds, wheel/source identities, schedule, all expected sequence/typed digest/receipt/ACK counts and regenerated CSV against the frozen [SHA-256 manifest](evidence.sha256.json). The offline verifier uses only Python stdlib. A new run should satisfy the same semantic and resource contract, not reproduce identical wall-clock measurements.
