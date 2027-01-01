# Bounded collector: polling during trap bursts

[Measured results](RESULTS.md) · [Per-trial CSV](full.csv) · [Paired/control CSV](paired.csv) · [Raw evidence](full.json)

A steady, **offered-load**, single-process collector test. It is not a maximum-throughput, WAN, device, saturation, or endurance test. See [the portable workload](workload.json). `isolated` means the same listener is open but idle; `mixed` adds real incoming v2 traps. D (PySNMP's v1arch command dispatcher alone) has no corresponding public `NotificationReceiver` integration and is not scored, even for the idle-listener control.

### What the applications actually do

* **T**: one `V2cManager` and one `SnmpNotificationListener` bound to localhost in the same event loop. Separate UDP sockets; application task awaits `receive()`.
* **E**: one `SnmpEngine` with one bound UDP transport, `v3arch.asyncio.get_cmd` (`mpModel=1`, `lookupMib=False`) and an RFC 3413 `NotificationReceiver` callback on that engine. The callback is the first public delivery boundary. A shared source port on E and distinct source/listener ports on T are checked by the peer. E's architecture name does **not** change the tested wire protocol (v2c).
* One fresh instance of the same fixed peer from the locked T wheel serves each application trial. It checks every GET's version/community/PDU/NULL/OID/sequence, generates the INTEGER response with its matching request ID, and sends pre-generated, self-checked traps from the **same** peer socket. No private API inside either measured application; no stand-alone codec timing. An exact typed sequence digest is calculated from observed public application rows after verification, not inferred from send returns.
* Both applications and the peer arm before a future shared Linux monotonic start. One readiness/warm phase uses 10 GETs and 4 traps outside results. For each measured phase, prepare fresh numeric input wrappers outside timing, preserving the same already-open session for both modes. A serialized task dispatches concrete GETs at 100 ms slots; independently, the peer emits four valid three-binding traps in succession at 200 ms of each second. There are no retries, backpressure-driven repetitions, random targets, or arbitrary destinations. If the poller falls behind it records schedule lateness, not a reduction in prescribed work. A short drain is outside the timed window; actual receipt counts are mandatory.
* Time per full window: **30 s** (300 requests; 120 traps when mixed). Six fresh processes per placement: TEETTE, then ETTEET on swapped worker/peer CPUs, with opposite phase order on placement 2. Adjacent cross-build comparisons at trial pairs 1/2, 3/4, 5/6; adjacent same-build ranges at 2/3 and 4/5. Phase order and CPU placement are confounded: the experiment cannot isolate an order effect from a core effect. These comparisons overlap; they are not independent sample populations. Same-build observations quantify drift on this host, not confidence intervals. Both phase orders are counterbalanced across placements, not independently randomized within one placement. Each role is pinned to a distinct logical CPU; distinct physical cores are enforced when Linux exposes package/core IDs. Null means sibling topology is not exposed. No cgroup or packet bandwidth isolation is claimed.
* The 30-second window is long relative to a single request and short relative to production operation. RSS includes the interpreter, asynchronous application, and observation buffers retained for checking. Positive RSS drift here is **not** evidence of a leak. Equal completed GETs per second under a fixed ceiling is not equal maximum capacity.

### What is timed

`poll_wall` and `poll_process_cpu` measure the wait on each public GET. Per-GET CPU is **process** CPU during that interval, including concurrent notification work, not exclusively request CPU. `process_cpu_ms` is total worker CPU for the scheduled window, including validation, application-side callback/queue consumption, and RSS sampling. `trap_delivery` is peer send-start to actual public callback entry / `receive()` return, before row normalization (common monotonic clock; no network clock synchronization). `trap_offer_late` captures peer scheduling independently. The overlap count measures intersecting delivery and poll-in-flight intervals, not proof of contention. `poll_offered` is the prescribed count, `poll_wire` is peer receipt and response count, and `poll_completed` means typed public success. A strict completion miss occurs after the next slot; dispatch lag is also measured separately. The nearest-rank p95 and median summarize samples **within each trial**.

`rss` is sampled at seconds 0..30 inclusive (`/proc/self/statm` pages converted to KiB). Its sampled maximum is distinct from lifetime `getrusage` peak; sampling may miss transients. The RSS sources can report different values in a guest. Each is checked against the AS cap independently; lifetime peak and cumulative CPU must never decrease in the process. No artificial ordering is imposed between current statm RSS and separately sampled getrusage HWM. `ticks` contains [total, stolen] jiffies for worker, peer, controller around each phase, including synchronization/quiet margins. Public drop counters are T-only; E is null (not zero). Both paths are checked for externally observed missing, duplicate and reordered traps. The journal retains partial phase results on failure; do not silently average a failed or incomplete run.

### Run and replay

Linux, Python 3.12, three allowed distinct logical CPUs (on separate cores where physical topology is exposed), and the exact runtime wheels from [the parent study preparation](../README.md) are required to collect. Do not run another benchmark concurrently. From the parent study directory with the locked wheels and clean venvs:

```sh
python collector/run.py --trishul "$ENV/T/bin/python" --pysnmp "$ENV/P/bin/python" \
  --wheels "$ENV/wheels" --profile smoke --output /tmp/collector-smoke.json
python collector/replay.py /tmp/collector-smoke.json
COLLECTOR_TEST_EVIDENCE=/tmp/collector-smoke.json python -m unittest discover -s collector -p test_replay.py
python collector/run.py --trishul "$ENV/T/bin/python" --pysnmp "$ENV/P/bin/python" \
  --wheels "$ENV/wheels" --profile full --output /tmp/collector-full.json
python collector/replay.py /tmp/collector-full.json --csv /tmp/collector-full.csv
```

Use new output paths (no overwrites). `--cpus WORKER,PEER,CONTROLLER` selects the placement before the automatic swap. The shared peer and controller also enforce soft/hard RLIMIT_AS=1,073,741,824 and per-thread singleton affinity. Ledger and outputs contain synthetic data only: no hostnames, ports, filesystem paths or credentials. A standalone replay of checked-in JSON needs no network or candidate packages. From the parent study directory, run `python collector/check_payload.py` to verify the artifact checksums and regenerate both CSVs and the measured-results Markdown in memory.
