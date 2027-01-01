# Benchmarks

**0.7.4 complete workload and participant matrix:** [Full release benchmark index](trishul-snmp-0.7.4/README.md), including all eight warm comparisons, six-participant × ten-case measured matrix, specialist profiles, frozen reports and replay evidence.

**Python 0.7.4 vs PySNMP 7.1.38:** [Results by workload and exact replay instructions](trishul-snmp-0.7.4/cross-library.md). Includes the slower pooled results against 0.7.2, missed collector deadlines and the failed responder-capacity study alongside the completed comparisons.

**Post-merge, January 1:** [warm 64-endpoint retest](trishul-snmp-0.7.4/warm-pool64.md) compares the merged 0.7.4 wheel with 0.7.2 and 0.7.3. Paired wall p50 versus 0.7.2 was +6.6%/+9.6%, rather than the full study’s +35.9%/+29.8%. Only this reused-pool case was timed.

**Internal version-comparison matrix:** [corrected 0.7.4 installed-wheel audit rerun](trishul-snmp-0.7.4/corrected-comparison.md). After three compatibility corrections, including reverting the measured walk optimization, the same full two-placement and four-wheel matrix was rerun on the corrected pre-release wheel. These timings belong to that wheel, not to a later distribution built from the same runtime. The report gives the cap improvement, MIB verification costs, inherited pooled and V1 signals, adverse timings and measured correction tradeoffs, with exact identities and controls.

**Previous candidate:** [immutable #114 measurement](https://github.com/tosumitdhaka/trishul-snmp/blob/efdf42406215b02e1a5f3b827e9d75e77866c64d/docs/benchmarks-0.7.4-final.md) ([local historic report](trishul-snmp-0.7.4/prior-candidate-comparison.md)) measured the prior candidate before the three corrective changes, including the walk prototype now reverted. Do not treat its timing or its then-current retained-change descriptions as measurements or decisions for the corrected release. The corrected report explains the between-run warm-64 shift without inferring a causal cost from unpaired studies.

The [da9eae3 installed-wheel result and replay](trishul-snmp-0.7.4/three-wheel-replay.md) and [December 29 two-run comparison](trishul-snmp-0.7.4/december-29-comparison.md) retain their original input identities and measurements. The studies below used different snapshots and are not pooled with the corrected study.

Earlier studies include the [three-release benchmark](trishul-snmp-0.7.4/release-comparisons.md#three-release-benchmark),
the [64-endpoint release study](trishul-snmp-0.7.4/release-comparisons.md#extended-64-endpoint-release-study), the
[16-endpoint comparison](trishul-snmp-0.7.4/release-comparisons.md#paired-release-benchmark) and the
[paired responder measurements](trishul-snmp-0.7.4/responder-byte-path.md#paired-073-and-074-candidate-results).
The comparisons with `pysnmp 7.1.32` and Net-SNMP `5.9.3` used 0.7.2.

## Component study and replay navigation

The [quartet replay guide](trishul-snmp-0.7.4/quartet-replay.md) describes matched before/after
studies separately from the [three-wheel full comparison](trishul-snmp-0.7.4/three-wheel-replay.md).
For exact fixture assumptions, rejected alternatives and compatibility corrections,
follow the relocated study paths:

| Area | Study reports |
|---|---|
| Transport and requests | [Pool fan-out](trishul-snmp-0.7.4/studies/pool-fanout.md), [standalone lifecycle](trishul-snmp-0.7.4/studies/standalone-lifecycle.md), [dispatch expiry](trishul-snmp-0.7.4/studies/dispatch-expiry.md) |
| Wire codec | [Community encode](trishul-snmp-0.7.4/studies/community-encode.md), [community decode](trishul-snmp-0.7.4/studies/community-decode.md), [tuple-subclass compatibility](trishul-snmp-0.7.4/studies/varbind-tuple-compatibility.md) |
| Bundle lookups and walks | [Lazy MIB trie](trishul-snmp-0.7.4/studies/lazy-mib-trie.md), [external match display](trishul-snmp-0.7.4/studies/external-match-display.md), [walk bounds and rollback](trishul-snmp-0.7.4/studies/walk-bounds.md) |
| Responder and notifications | [Responder work](trishul-snmp-0.7.4/studies/responder-work.md), [responder table](trishul-snmp-0.7.4/studies/responder-table.md), [notification work](trishul-snmp-0.7.4/studies/notification-work.md) |

Each report keeps its own measured identities, assumptions and decisions; frozen
probes and experimental patches move with their studies without changing bytes. Use a report's
own reproduction instructions, not a different study's input or runner.

---

Older releases:

- [0.7.2 historical cross-library comparisons](trishul-snmp-0.7.2/cross-library.md) and [0.7.1 to 0.7.2 hot-path and lazy MIB study](trishul-snmp-0.7.2/hotpaths.md).
- [0.7.3 issues #56–#65 study](trishul-snmp-0.7.3/issues-56-65.md).

[Path migration and SHA-256 manifest](path-migration.json) identifies each moved file, the source byte ranges of the split hub and its old anchors. The [exact original hub](https://github.com/tosumitdhaka/trishul-snmp/blob/67385a6ce74efe7c5c7117f5ab87c5b5e1e6f040/docs/benchmarks.md) is preserved at the 0.7.4 tag commit; the earlier measured source and archives linked from the reports are unchanged. No benchmark was rerun or reinterpreted during this move.
