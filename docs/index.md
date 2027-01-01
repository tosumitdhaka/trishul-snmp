# trishul-snmp — Documentation

Choose a path based on what you want to do. The [README](../README.md) gives
the overview and quickest localhost demo; this index is the full guide directory.

## Start Here

**Try it:** [Getting Started](getting-started.md) — install, first numeric GET,
fleet polling, symbolic enrichment, notifications, simulator and CLI examples.

**Python support:** requires Python 3.10 or later; full Linux tests cover CPython 3.10–3.15. Linux integration and package checks plus targeted Windows tests cover CPython 3.12, 3.14 and 3.15; see [CI coverage](contributing.md#ci).

## Runtime Docs

### Build an application

| Document | Use it for |
|---|---|
| [Python API](python-api.md) | Classes, method signatures, examples, lifecycle, return values and errors |
| [Configuration](configuration.md) | Constructor and pool settings, defaults, validation and runtime knobs |
| [Bundle Contract](bundles.md) | Compiled JSON inputs, sidecars, discovery, validation and scope |
| [Ecosystem and Compatibility](ecosystem.md) | Compiler/runtime roles and tested producer/runtime pairings |

### Operate and diagnose

| Document | Use it for |
|---|---|
| [CLI Reference](cli.md) | Subcommands, flags, output formats and exit codes |
| [Troubleshooting](troubleshooting.md) | Timeouts, agent replies, missing symbols and listener counters |

## Project Docs

### Maintain the package

| Document | Use it for |
|---|---|
| [Architecture](architecture.md) | Package structure, layering and runtime call flows |
| [Contributing](contributing.md) | Dev setup, local checks and CI |
| [Release Checklist](release-checklist.md) | Build, verify, tag and publish workflow |
| [Roadmap](roadmap.md) | Open questions and intentionally deferred scope |

## Evidence

- [Benchmarks](benchmarks/README.md) — measured comparison hub, including historical cross-library and responder studies.
  - [0.7.4 and PySNMP 7.1.38](benchmarks/trishul-snmp-0.7.4/cross-library.md): localhost results and limits, with the [original harness and replay guide](benchmarks/trishul-snmp-0.7.4/evidence-and-replay.md).
  - [Corrected full 0.7.4 comparison](benchmarks/trishul-snmp-0.7.4/corrected-comparison.md) — three-release, two-placement plus quartet evidence.
  - [Post-merge warm pool64 retest](benchmarks/trishul-snmp-0.7.4/warm-pool64.md) — the narrower, later check of one loopback workload.
  - [Three-wheel replay guide](benchmarks/trishul-snmp-0.7.4/three-wheel-replay.md) and [quartet guide](benchmarks/trishul-snmp-0.7.4/quartet-replay.md) — reproduction methods; dates, exact input identities and scope remain separate.

The old candidate measurements and specific optimization studies remain linked from the benchmark hub and full report. They are evidence for their own measured snapshots, not current guarantees.

## Historical Docs

| Document | Use it for |
|---|---|
| [Changelog](CHANGELOG.md) | Changes by version |
| [Archived roadmap notes](archive/roadmap-history.md) | Original milestone tables and deferred-work rationale (historical) |
| [v0.6.2 remediation audit](audit-v0.6.2-remediation.md) | Historical findings and decisions for that release |
| [v0.2.0 implementation prep](v0.2.0-implementation-prep.md) | Historical implementation plan and release bar |
| [Archived v0.1.0 release notes](archive/v0.1.0.md) | Detailed initial release notes |
| [Archived v0.1 design](archive/tsnmp-v0.1-design.md) | Historical planning/design document |

## Quick links

[Repository](https://github.com/tosumitdhaka/trishul-snmp) ·
[Issues](https://github.com/tosumitdhaka/trishul-snmp/issues) ·
[GitHub contributing entry](../.github/CONTRIBUTING.md) ·
[Contributors](../.github/CONTRIBUTORS.md) ·
[Funding](../.github/FUNDING.md)
