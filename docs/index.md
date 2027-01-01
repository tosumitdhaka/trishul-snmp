# trishul-snmp — Documentation

> A package-first SNMP runtime toolkit for manager, notification, and simulator-style use.

---

Canonical package and runtime documentation lives in this directory. GitHub-facing
repository and community entrypoints live under [`.github/`](../.github/).

---

## Start Here

| Document | Use it for |
|---|---|
| [Getting Started](getting-started.md) | Install and try an SNMPv2c GET on localhost with no device or MIB file |
| [Python API](python-api.md) | Primary package surface for manager, notifier, listener, responder, and bundle usage |
| [Ecosystem and Compatibility](ecosystem.md) | `tsnmp`/`tsmi` split, tested version pairing, and supported runtime inputs |

---

## Runtime Docs

| Document | Description |
|---|---|
| [Getting Started](getting-started.md) | Install and try an SNMPv2c GET on localhost with no device or MIB file |
| [Python API](python-api.md) | `V2cManager`, `V3Manager`, notification APIs, responder/simulator APIs, offline decode, and public types |
| [CLI Reference](cli.md) | Polling, notification send/listen/decode commands, options, exit codes, and examples |
| [Troubleshooting](troubleshooting.md) | Timeouts, response errors, bundle loading and notification counters |
| [Configuration](configuration.md) | Runtime constructor fields, bundle loading inputs, and CLI/runtime knobs |
| [Architecture](architecture.md) | Package structure, runtime layering, call flows, and bundle boundary |
| [Benchmarks](benchmarks.md) | [Full candidate comparison](benchmarks-0.7.4-corrected.md), [post-merge warm pool64 retest](benchmarks-pool64-merged.md), and historical cross-library results |
| [Bundle Contract](bundles.md) | Supported compiled-JSON inputs, sidecars, validation, and scope limits |
| [Ecosystem and Compatibility](ecosystem.md) | `tsnmp`/`tsmi` split, tested version pairing, supported bundle inputs, ecosystem status |
| [Roadmap](roadmap.md) | Shipped scope, next milestones, and deferred work |

---

## Project Docs

| Document | Description |
|---|---|
| [v0.2.0 Implementation Prep](v0.2.0-implementation-prep.md) | Historical implementation plan and release bar for the `0.2.0` cycle |
| [Contributing](contributing.md) | Dev setup, test/lint/typecheck commands, and conventions |
| [Contributors](../.github/CONTRIBUTORS.md) | Maintainer and contributor listing |
| [Release Checklist](release-checklist.md) | Maintainer checklist for cutting and verifying a release |
| [Changelog](CHANGELOG.md) | Version history and release notes |

---

## Historical Docs

| Document | Description |
|---|---|
| [v0.6.2 remediation audit](audit-v0.6.2-remediation.md) | Historical findings and decisions for that release |
| [Archived v0.1.0 Release Notes](archive/v0.1.0.md) | Detailed notes for the initial v0.1.0 release |
| [Archived v0.1 Design](archive/tsnmp-v0.1-design.md) | Historical v0.1 planning and design document |

---

## Quick links

- **Install:** `pip install trishul-snmp` (add `[v3]` for SNMPv3 privacy/authPriv: `pip install "trishul-snmp[v3]"`)
- **Ecosystem status:** [Ecosystem and Compatibility](ecosystem.md)
- **GitHub overview:** [README](../README.md)
- **Repository:** [github.com/tosumitdhaka/trishul-snmp](https://github.com/tosumitdhaka/trishul-snmp)
- **Issues:** [github.com/tosumitdhaka/trishul-snmp/issues](https://github.com/tosumitdhaka/trishul-snmp/issues)
- **GitHub Contributing Entry:** [`.github/CONTRIBUTING.md`](../.github/CONTRIBUTING.md)
- **Funding:** [`.github/FUNDING.md`](../.github/FUNDING.md)
