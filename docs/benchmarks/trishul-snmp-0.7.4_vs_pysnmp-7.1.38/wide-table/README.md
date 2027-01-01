# Sparse wide mixed-type table walks

[Measured results](RESULTS.md) · [All observations](summary.csv) · [Validated readable raw](full.json)

One fixed preloaded public Trishul V2cResponder, three public streaming SNMPv2c client APIs: Trishul V2cManager.iter_walk, PySNMP v1arch async dispatcher and PySNMP v3arch async engine. Both PySNMP arms use v2c on the wire, retries 0, timeout 2 s, numeric OIDs, lookupMib=False and lexicographicMode=False. Fixed max-repetitions are 25. No whole-result list is materialized in a client.

[manifest.json](manifest.json) fixes every table dimension, missing-cell formula, per-column/type count, typed SHA, cursor digest and boundary sentinel before the timed runs. A smaller 32-column × 32-index table is completely traversed by both one-step GETNEXT WALK and BULKWALK. A 32-column × 1,000-index table is completely traversed by BULKWALK; there is no timed large-table GETNEXT result. One subtree cursor follows numeric **column-major (column, row-index)** order over missing cells. This is not parallel multi-root/row-zipped retrieval and not an actual device IF-MIB.

The six-type cycle includes signed integers, binary octets including NUL and 0xff, Counter32 above the signed range, Gauge32, OIDs and TimeTicks. On each yielded binding, the caller checks OID/type/value and sparse row index against an independent lazy consumer oracle, updates a printable canonical typed SHA-256 and column/type totals, and drops the binding. Validation is inside same-scope timing for all arms. The common fixture also checks each request's PDU/parameters, hashes its numeric cursor, and decodes the final reply to verify an actual typed outside-subtree sentinel crossed the wire and was not yielded. Thus measured throughput includes the checked consumer and the common instrumented responder, not just manager decode or uninstrumented network capacity.

After a common verified warm GET, each trial measures the three complete operations in rotated order. Three fresh workers per arm per placement, all three order positions, then CPU-swapped reverse permutations, provide interleaved repeated same-build controls (not a tail estimate or a confidence interval). The fixed fixture remains live within a placement. The controller limits itself before launching any peers. Every manager and responder starts Python with one logical CPU in its kernel affinity mask and hard+soft 1 GiB RLIMIT_AS; verification includes all live threads and an ENOMEM mapping proof. CPU separation uses the guest's reported (package, core), not an unverifiable physical-host isolation claim. RSS/HWM are KiB for the whole process. Fixed-peer CPU, steal ticks, returned bindings, request count and operation wall/CPU are in the raw data and summary.

## Reproduce

Use the parent [prepare.py](../prepare.py) and pinned [wheels.lock](../wheels.lock) for the two installed environments. Run from this directory on Linux with three allowed distinct cores. The harness imports process-enclosure helpers from its sibling responder-capacity directory. Output files are created exclusively; the optional --journal directory must already exist and be empty.

```sh
python3 run.py --trishul "$T_PYTHON" --pysnmp "$P_PYTHON" --smoke --output new-smoke.json
python3 replay.py new-smoke.json --csv new-smoke.csv
python3 run.py --trishul "$T_PYTHON" --pysnmp "$P_PYTHON" --output new-full.json
python3 replay.py new-full.json --csv new-full.csv
python3 report.py new-full.json --output new-results.md
python3 test_replay.py
```

Smoke checks every case, including the wide complete BULKWALK, on one placement only and is not performance evidence. Raw data stores one checked observation per traversal plus stamped receipt, guards/identities, fixture transcript and termination proof; no per-binding result collection or interpolation. Public evidence is readable JSON. The portable manifest gives the canonical results independently of the timing host.

Replay independently bounds each RSS, virtual size and process high-water observation against 1 GiB, and checks monotonic cumulative CPU and both peak series per process. It does not assume values from separate kernel reads are atomic.
The fixture counts every asyncio datagram callback before queue/parse and every successful transport send call. Each phase must have exactly one source socket and matched RX/TX/expected PDU counts, with no receive-queue drops or traffic outside the phase, including 25 ms post-phase and 50 ms post-worker quiet windows. This is a local transport/receiver proof, not a packet capture at the network interface.
