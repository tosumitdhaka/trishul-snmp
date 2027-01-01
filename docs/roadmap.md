# Roadmap

Current direction, unresolved work and intentionally deferred features. See
the [changelog](CHANGELOG.md) for released changes and the
[archived milestone tables](archive/roadmap-history.md) for older decisions.

## 0.7.x: released features vs. merged work

- **0.7.3 published:** the current published baseline covered by this source history.
- **0.7.4 merged, unreleased:** pooled v1 bulk parity, UDP lifecycle fixes, lazy
  MIB correctness and demand-loading changes, listener queue-overflow
  telemetry and bounded responder work. See the [unreleased changelog](CHANGELOG.md).
  The benchmark reports describe exact measured candidates; they are not a
  release announcement.

## Near-term hardening

- **Open [#51](https://github.com/tosumitdhaka/trishul-snmp/issues/51):** qualified
  negative MIB lookups may scan all pending files to prove a module absent.
  Do not promise zero cold reads without a complete, verifiable producer catalog.
  See [discovery rules](bundles.md#directory-discovery-rules).
- **Performance evidence:** investigate the adverse loopback pool64 direction
  without sacrificing reply matching or other compatibility. The [full corrected
  study](benchmarks-0.7.4-corrected.md) and [post-merge retest](benchmarks-pool64-merged.md)
  establish different magnitudes, not a universal regression size or a causal
  attribution. Future optimization decisions require exact checked outputs and
  matched measurements.
- **Release readiness:** use the [release checklist](release-checklist.md) for
  the prepared version and package checks. Nothing here authorizes a tag or publication.

## Explicitly deferred

| Area | Current boundary |
|---|---|
| MIB compile workflows, foreign schema adapters | Compile raw MIBs externally; consume supported JSON only. No runtime compiler dependency or general-purpose third-party normalization. |
| Compatibility and sync APIs | No `pysnmp` compatibility shim or synchronous wrapper; keep the Python runtime async-first. |
| Full agent and server extensions | No writable responder, v3 responder/agent, multi-user v3 listener or service/daemon packaging. |
| CLI SET | Python managers and pool already support SET against writable agents; there is no CLI SET command. |
| Native codec experiment | Rejected on earlier end-to-end evidence and maintenance costs. Revisit only with measured justification. |
| Single-DES privacy | Unsupported; no plan to add it. |

See the [original rationale and recorded decisions](archive/roadmap-history.md#explicitly-deferred).
The roadmap does not specify delivery dates or reserve a release version for
these items.

## Historical milestone links

The original release sections have moved to the archive. Their old headings
remain here so existing links still lead to the corresponding historical
context; the [changelog](CHANGELOG.md) remains the version history.

### v0.6.2 — shipped 2026-09-29

[Original milestone table](archive/roadmap-history.md#v062--shipped-2026-09-29).

### v0.6.1 — shipped 2026-09-28

[Original milestone table](archive/roadmap-history.md#v061--shipped-2026-09-28).

### v0.5.2 — shipped 2026-09-28

[Original milestone table](archive/roadmap-history.md#v052--shipped-2026-09-28).

### v0.5.1 — shipped 2026-09-24

[Original milestone table](archive/roadmap-history.md#v051--shipped-2026-09-24).

### v0.5.0 — shipped 2026-09-24

[Original milestone table](archive/roadmap-history.md#v050--shipped-2026-09-24).

### v0.4.3 — shipped 2026-09-24

[Original milestone table](archive/roadmap-history.md#v043--shipped-2026-09-24).

### v0.4.2 — shipped 2026-06-05

[Original milestone table](archive/roadmap-history.md#v042--shipped-2026-06-05).

### v0.4.1 — shipped 2026-06-01

[Original milestone table](archive/roadmap-history.md#v041--shipped-2026-06-01).

### v0.4.0 — shipped 2026-05-28

[Original milestone table](archive/roadmap-history.md#v040--shipped-2026-05-28).

### v0.3.0 — shipped 2026-05-15

[Original milestone table](archive/roadmap-history.md#v030--shipped-2026-05-15).

### v0.2.0 — shipped 2026-05-08

[Original milestone table](archive/roadmap-history.md#v020--shipped-2026-05-08).

### v0.1.1 — shipped 2026-05-07

[Original milestone table](archive/roadmap-history.md#v011--shipped-2026-05-07).

### v0.1.0 — shipped 2026-05-07

[Original milestone table](archive/roadmap-history.md#v010--shipped-2026-05-07).
