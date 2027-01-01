# Local SNMPv3 polling: cold session and warm GET

**Question:** How long does it take for a new public SNMPv3 manager to complete its first authenticated GET, and how long does each GET take once that same session is warm? Two separate security levels: **authNoPriv** (SHA-256) and **authPriv** (SHA-256/AES-128). This is an ordinary public-manager interoperability and latency study, not a test of cryptographic primitives or a security evaluation.

Compare the installed Python **trishul-snmp 0.7.4 V3Manager** (T) and **PySNMP 7.1.38 v3arch asyncio SnmpEngine/get_cmd** (E); the PySNMP v1arch dispatcher does not offer this v3 comparison. One fresh, independent Debian **Net-SNMP 5.9.4** authority and a fixture-side counting relay per client process, both restricted to 127.0.0.1 on unprivileged ports. No previously running host agent is used. The empty context, numeric sysLocation.0 OID, read-only synthetic data and common test-only passphrases are fixed. No user-supplied secrets or hosts. A successful call must return exactly one OCTET STRING with the agreed OID and value, status 0, index 0. The public target timeout is two seconds; retries are set to zero. Untimed verification checks every warmup as well as every measured call.

## Result on this host

Both clients returned the same typed value with identical wire work in all 80 fresh processes: one unauthenticated discovery exchange followed by one secured GET for each cold sample; exactly one secured exchange per warm GET. Counting 160 discarded but verified primers, **1,840 validated calls, 1,920 request/reply exchanges, zero errors and zero timeouts**. No full-run attempts were repeated. The earlier **untimed** optional-dependency setup with cryptography 46.0.3 failed to provide PySNMP's privacy backend; it contributed no measured rows. Both arms were newly provisioned at 50.0.1 and passed the four-worker [preflight](preflight.json) before freezing and running.

Wall p50 per call, milliseconds; each cell shows **T / E**. Placement 1 used client CPU 2, fixture CPU 4; placement 2 swapped them.

| Mode and phase | Placement 1, T / E (ms) | Placement 2, T / E (ms) | Paired T/E wall p50, P1 / P2 | Paired T/E CPU p50, P1 / P2 |
|---|---:|---:|---:|---:|
| authNoPriv, cold setup + first GET | 10.332 / 170.208 | 10.274 / 195.138 | 0.068 / 0.052 | 0.062 / 0.048 |
| authNoPriv, warm GET | 0.545 / 2.054 | 0.532 / 1.969 | 0.263 / 0.289 | 0.176 / 0.192 |
| authPriv, cold setup + first GET | 22.231 / 185.904 | 24.595 / 203.707 | 0.129 / 0.121 | 0.125 / 0.115 |
| authPriv, warm GET | 0.587 / 2.612 | 0.662 / 2.326 | 0.269 / 0.253 | 0.187 / 0.171 |

On these two placements, T had lower median wall and client CPU time for these specific public GETs. Warm wall p95 was 1.052–2.079 ms (T) versus 5.353–7.858 ms (E) for authNoPriv and 1.927–2.226 ms (T) versus 5.774–6.049 ms (E) for authPriv. The ranges span placements, not confidence intervals. Whole-client warm high-water RSS medians were 20,608 KiB versus 37,240–37,288 KiB for authNoPriv and 30,394–30,440 KiB versus 37,826–37,830 KiB for authPriv; not allocations per GET. Client-core steal varied from 6.2% to 44.1% over complete launches; same-build adjacent ratios also varied (for example, placement 2 E/E warm authNoPriv wall-p50, 0.427–1.773). The direction was consistent here; don't extrapolate a fixed speed factor, algorithm cost, tail guarantee or fleet result.

[Full CSV](summary.csv) includes all per-placement wall and CPU p50/p95, RSS, packet/error counts, CPU steal and controls; [raw JSON](results.json) carries the sample pairs and process proofs; [file checksums](evidence.sha256) identify the bundle. CSV paired ratios need not equal division of the displayed pooled medians. No multiplier is inferred for a workload not measured here.

## Boundaries

- **Cold:** start after importing the respective public API and before constructing a manager/engine, target, credentials and request. Stop when the first successful GET returns, including ordinary discovery/synchronization. Both managers start without a remote engine cache; the daemon is already ready. Import, interpreter/OS launch, fixture setup, result checks and shutdown are excluded. Per-arm import, construction/readiness and first-public-GET time pairs are raw **diagnostics only**: T can discover during open, E during get_cmd. Do not equate either isolated call to discovery or divide these diagnostics across arms.
- **Warm:** same authority, manager, UDP source, identity, level and value, two checked/untimed primer GETs, then 20 sequential one-varbind GETs (concurrency 1). Timing includes normal client dispatch/response and fixture latency, excludes output validation, barriers and teardown. No batching, key prelocalization, preseeded authoritative engine ID, packet retransmission or fairness-damaging change in application work.
- **Wire checks:** the relay reads only the unencrypted outer header's version and auth/privacy level (0, 1 or 3). Its output is one request/reply level pair per completed exchange per phase; no packet bytes, engine IDs, IPs, transient ports or messages are saved. A level-0 discovery exchange is **not** itself an authenticated GET. A warm poll must have exactly one matching secured exchange. The independent read-only daemon plus typed client result proves a normal successful operation. The relay adds two short localhost forwarding steps to both arms; timings are not direct device latency. Cold pairs are compared only if *all* recorded cold level sequences agree within the mode and placement. This does not make undocumented client internals equivalent.
- **Bounds:** Linux CPython 3.12/x86-64; hard and soft per-process RLIMIT_AS both 1 GiB, singleton logical CPU affinity inherited before client and fixture execution. Separate client and fixture/relay CPUs; swapped on the second placement. Every Python worker rechecks each thread's mask plus the address-space limits, and confirms an extra 1-GiB mapping fails with ENOMEM. The controller checks the foreground daemon's thread masks, limits, high-water RSS, exact binary/shared libraries and socket ownership. This is per-process address space, not an aggregate cgroup RAM limit.
- **Sampling:** 10 adjacent arm pairs per mode/placement (3 T/E, 3 E/T, 2 T/T, 2 E/E) in the fixed manifest schedule. Order and orientation reverse on placement 2. One client at a time, 80 complete fresh processes, 80 cold and 1,600 measured warm calls total if the full run passes. Same-build controls are adjacent first/second ratios and measure drift; they do not establish equivalence. Host steal tick deltas are per physical placement during the whole launch, not process CPU time. Report client wall and process CPU microseconds (median and nearest-rank p95 across that arm's raw operations), stage high-water RSS KiB, and errors. Paired ratios take the median of within-adjacent-block T/E per-process statistics; below 1 favors T. Cold has one observation per launch; its group p95 is descriptive (10 processes per mode/placement/arm). Do not use warm observation count as independent host replications.

## Reproduce from the published locks

Run on an isolated Linux/x86-64 host with two **allowed distinct logical CPUs** (the example uses 0 and 1), CPython 3.12 and Debian-compatible Net-SNMP runtime libraries. No root/sudo, system installation, external SNMP traffic, packet capture, service startup or device configuration required. Debian's process/socket accounting under /proc must be readable. Do not overlap any other local benchmark. The [parent prepare script](../prepare.py) reconstructs the common wheels from the clean exact merged source commit listed in the [parent methodology](../README.md). Use its wheel directory; do not add anything to the common envs.

```sh
# From the benchmark root (the directory containing v3/ and the parent wheels.lock).
# BASEW points to the resulting common wheelhouse. For an offline rerun use verified copies.
WORK=$(mktemp -d)
# Set BASEW to the absolute path to the parent prepare.py wheel directory.
mkdir -p "$WORK/wheels" "$WORK/debs"
python3.12 -m pip download --only-binary=:all: --dest "$WORK/wheels" \
  cryptography==50.0.1 cffi==2.0.0 pycparser==2.23
# Signed Debian trixie amd64 package repository (or fetch the exact retained snapshot).
(cd "$WORK/debs" && apt-get download 'snmpd=5.9.4+dfsg-2+deb13u1' \
  'libsnmp40t64=5.9.4+dfsg-2+deb13u1' 'libsnmp-base=5.9.4+dfsg-2+deb13u1' 'libpci3=1:3.13.0-2')
python3.12 -B v3/prepare.py "$BASEW" "$WORK/wheels" "$WORK/debs" "$WORK/new-v3"
python3.12 -B v3/run.py "$WORK/new-v3" "$WORK/new-v3/fixture" "$WORK/smoke.json" --cpus 0 1 --smoke
python3.12 -B v3/replay.py "$WORK/smoke.json" --smoke
python3.12 -B v3/run.py "$WORK/new-v3" "$WORK/new-v3/fixture" "$WORK/measured.json" --cpus 0 1
python3.12 -B v3/replay.py "$WORK/measured.json" > "$WORK/measured.csv"
# Revalidate committed evidence and compare exact reconstructed CSV bytes:
python3.12 -B v3/replay.py v3/results.json --check v3/summary.csv
python3.12 -B v3/test_replay.py
```

`additional.lock.json` pins the optional wheel, Debian archive and extracted fixture identities. Preparation is offline after download and makes new virtual environments without pip. The parent wheel locks cover the target package bytes and pyasn1. Both arms have exactly the same three optional Python distributions. Installed file payload hashes and import origins are checked against wheel payload identities in the measured process after timing. The common host OS and unbundled shared libs are not a hermetic image. Only aggregate wire classes are retained; this is not an attempt to measure algorithm throughput, validate cryptography, assess resynchronization or compare security. No field-device, throughput, multiengine or production fleet claim.
