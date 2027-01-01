<div align="center">

# trishul-snmp

**Async Python SNMPv1/v2c/v3 runtime, fleet poller, and simulator. Zero core runtime dependencies.**

[![PyPI version](https://img.shields.io/pypi/v/trishul-snmp?style=flat&color=E8792A)](https://pypi.org/project/trishul-snmp/)
[![Python versions](https://img.shields.io/pypi/pyversions/trishul-snmp?style=flat&color=2563EB)](https://pypi.org/project/trishul-snmp/)
[![CI](https://img.shields.io/github/actions/workflow/status/tosumitdhaka/trishul-snmp/ci.yml?branch=main&style=flat&label=CI)](https://github.com/tosumitdhaka/trishul-snmp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/pypi/l/trishul-snmp?style=flat&color=16A34A)](LICENSE)
<br>
[![Monthly Downloads](https://img.shields.io/pypi/dm/trishul-snmp?style=flat&label=monthly%20downloads&color=0EA5E9)](https://pypistats.org/packages/trishul-snmp)
[![Total Downloads](https://img.shields.io/pepy/dt/trishul-snmp?style=flat&label=total%20downloads&color=0EA5E9)](https://pepy.tech/projects/trishul-snmp)
[![GitHub Stars](https://img.shields.io/github/stars/tosumitdhaka/trishul-snmp?style=flat&logo=github&color=F59E0B)](https://github.com/tosumitdhaka/trishul-snmp/stargazers)
<br>
[![XERJ Corpus Hub contributor](https://hub.xerj.org/contributors/tosumitdhaka/badge.svg)](https://hub.xerj.org/contributors/tosumitdhaka)

[Quick Start](#quick-start) · [Capabilities](#capabilities-at-a-glance) · [Benchmarks](#performance--benchmarks) · [Docs](#documentation)

<sub>Part of the <a href="https://www.trishul-dev.com">Trishul Ecosystem</a> · Live stats: <a href="https://pypistats.org/packages/trishul-snmp">PyPI Stats</a> · <a href="https://pepy.tech/projects/trishul-snmp">PePy</a></sub>

</div>

## Python SNMP library quickstart

Poll devices, send or receive notifications, or simulate an SNMPv2c agent without a native SNMP library. Use numeric OIDs without a MIB compiler.

## Installation

With Python 3.10+ in a virtual environment:

```bash
python -m pip install trishul-snmp
python -m trishul_snmp version
```

The published version covered by this guide is 0.7.3. The [merged 0.7.4 checkout is unreleased](docs/CHANGELOG.md); to test it instead, install that checkout with `python -m pip install .` and verify version 0.7.4. Add the `[v3]` extra only for SNMPv3 privacy (authPriv). See [installation choices](docs/getting-started.md#install).

## Quick Start

### 1. Zero-Setup Local Loopback Demo (Copy & Run)

Run both a simulated agent and an async manager in one process on localhost — no external device, running daemon, or MIB files needed:

```python
import asyncio
from trishul_snmp import OctetStringValue, V2cManager, V2cResponder


async def main() -> None:
    oid = "1.3.6.1.2.1.1.1.0"  # sysDescr.0
    async with V2cResponder(
        host="127.0.0.1",
        port=0,
        communities=["demo"],
        objects=[(oid, OctetStringValue(b"trishul-sim"))],
    ) as sim:
        assert sim.local_address is not None
        serving = asyncio.create_task(sim.serve(count=1))
        async with V2cManager(
            host="127.0.0.1", port=sim.local_address[1], community="demo"
        ) as manager:
            response = await manager.get(oid)
            print(response.varbinds[0].display_value)  # trishul-sim
        await serving


asyncio.run(main())
```

Next, run a [walk](docs/getting-started.md#first-walk) or try one of these patterns:

### 2. Fleet Polling with Shared Sockets (`SnmpClientPool`)

[Poll multiple targets](docs/getting-started.md#fleet-polling) in one async pool with one shared IPv4 socket and an optional IPv6 socket.

### 3. SNMPv3 USM (`authPriv`) & Lazy Compiled-JSON MIB Enrichment

[Use v3 privacy with a compiled bundle](docs/getting-started.md#snmpv3-with-privacy-and-symbolic-oids). Numeric queries do not require a bundle.

### 4. Dynamic Agent Simulator (`V2cResponder`)

[Run a local simulator with dynamic counters](docs/getting-started.md#first-read-only-responder); it accepts only SNMPv2c and is read-only over SNMP.

### 5. Built-In CLI (`tsnmp` / `trishul-snmp`)

Use [the CLI examples](docs/getting-started.md#command-line-examples) or run `trishul-snmp --help` for available commands.

<p align="center">
  <img src="docs/media/trishul-snmp-python-port-traffic.gif" alt="Python SNMP demo: identify a simulated switch, read its port counters twice, and find the busiest port." width="896">
</p>

<p align="center">
  <a href="docs/media/trishul-snmp-python-local-lab.mp4?raw=true">Download the full Python SNMP demo (MP4, 60 seconds)</a>
</p>

## Why `trishul-snmp`?

The Python package uses an in-tree BER/ASN.1 codec and native `asyncio`. It does not require Net-SNMP, native extensions or a bundled MIB compiler. It ships [PEP 561 typing metadata](trishul_snmp/py.typed).

## Capabilities at a Glance

| Use case | Supported surface |
|---|---|
| Read or write managed devices | Standalone Python managers and `SnmpClientPool`: SNMPv1, v2c, and v3 GET/NEXT/BULK, SET, batch and streaming walks. SNMPv1 bulk uses GETNEXT. |
| Notifications | SNMPv1 traps; v2c/v3 traps and informs; community listener (v1/v2c), single-user USM listener (v3), offline decode. |
| SNMPv3 | USM discovery and recovery; noAuthNoPriv/authNoPriv in base package; authPriv with `[v3]`. |
| Simulator | Read-only v2c responder with dynamic rules and bundle auto-population. |
| MIBs | Optional compiled JSON from `trishul-smi`; symbolic OIDs, lazy loading and display metadata. |
| CLI | Reads and walks, notifications and offline translation/decode; no CLI SET. |

See [Python API](docs/python-api.md), [configuration](docs/configuration.md), and [deferred scope](docs/roadmap.md#explicitly-deferred).

## Performance & Benchmarks

The [corrected 0.7.4 comparison](docs/benchmarks-0.7.4-corrected.md) used installed wheels for 0.7.2, 0.7.3 and the unreleased candidate. On the same host, with client and responder CPUs swapped between runs:

- Building the same 476-byte capped GETBULK reply took **59% less median wall time than 0.7.3** in both runs. Replies that already fit showed no consistent improvement.
- The corrected full study found a 64-endpoint warm-pool batch took **35.9% and 29.8% longer than 0.7.2** across the two placements. A separate [January 1 post-merge retest](docs/benchmarks-pool64-merged.md) found **6.6% and 9.6% longer**, and 1.1% and 4.9% less time than 0.7.3. These are paired wall medians for the entire loopback batch. The direction versus 0.7.2 recurred; the size and tail latency did not transfer reliably between runs.
- A filtered MIB hit read one of ten files. To verify a qualified miss or an unindexed scalar instance, the candidate read all ten; repeating the lookup read no more files.

### Historical cross-library comparison

The older v0.7.2 loopback runs reported 4.4×–6.3× faster hot v2c operations than `pysnmp 7.1.32`, including one 16-endpoint comparison of **4.6×** (8,144 vs 1,783 req/s). The 9.19× result belongs to a different historical run. Neither is a real-device fleet claim. See the [benchmark hub](docs/benchmarks.md), [historical fleet comparisons](docs/benchmarks.md#historical-fleet-comparisons), and [original README tables](https://github.com/tosumitdhaka/trishul-snmp/blob/fedcf83afed976cf80379afeb160986eb4b8f92f/README.md#historical-cross-library-comparison) for the original versions, conditions and numbers.

## Need GIL-Releasing PyO3 or Native Rust? (`trishul-snmp-rust`)

This repository is pure Python. The [Rust crate and native CLI](https://github.com/tosumitdhaka/trishul-snmp-rust) and [GIL-releasing PyO3 package](https://pypi.org/project/trishul-snmp-rust/) are separate distributions. If both tools are installed, use `trishul-snmp` for the Python CLI to avoid a name collision with Rust's `tsnmp`. For the older measured/version-specific comparison, see the [historical Rust/PyO3 table](https://github.com/tosumitdhaka/trishul-snmp/blob/fedcf83afed976cf80379afeb160986eb4b8f92f/README.md#need-gil-releasing-pyo3-or-native-rust-trishul-snmp-rust).

## Architecture & Trishul Ecosystem

- [trishul-smi](https://github.com/tosumitdhaka/trishul-smi) compiles raw MIBs into JSON separately; see [ecosystem compatibility](docs/ecosystem.md) and [bundle contract](docs/bundles.md).
- [trishul-snmp-suite](https://github.com/tosumitdhaka/trishul-snmp-suite) is a self-hosted SNMP and MIB workbench.
- [Architecture](docs/architecture.md) describes the Python package, protocol layers and call flows.

## Documentation

The [documentation index](docs/index.md) is the full directory of usage guides, operating references, benchmarks, and contributor resources.

## Development

Use the [contributing guide](docs/contributing.md) for setup, tests, lint and type checks. Follow the [release checklist](docs/release-checklist.md) to verify package artifacts.

## Commercial Support & Consulting

- **High-throughput async polling & `pysnmp` migrations:** Fleet-scale `SnmpClientPool` integration, SNMPv3 USM hardening, and latency/memory optimization for telemetry collectors and NMS backends.
- **Custom MIB & notification pipelines:** End-to-end `tsmi` compiled-bundle workflows, RFC 2579 `DISPLAY-HINT` / vendor-specific enrichment, and SNMPv1/v2c/v3 trap & inform ingestion services.
- **SNMP simulators & CI test harnesses:** Custom `V2cResponder` device profiles, deterministic simulation rules, and automated interoperability testing against live vendor equipment.

For fixed-scope engineering sprints, architecture reviews, or 48-hour fixes, visit **[trishul-dev.com/hire](https://www.trishul-dev.com/hire)** or email **[sumit.dhaka@trishul-dev.com](mailto:sumit.dhaka@trishul-dev.com)**.

## License

MIT — see [LICENSE](LICENSE).

<div align="center">
<sub>Built with care as part of the <a href="https://www.trishul-dev.com">Trishul Ecosystem</a> by <a href="https://github.com/tosumitdhaka">Sumit Dhaka</a></sub>
</div>
