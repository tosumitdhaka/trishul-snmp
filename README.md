<div align="center">

# trishul-snmp

**Async Python SNMPv1/v2c/v3 runtime, fleet poller, and simulator. Zero core runtime dependencies.**

[![PyPI version](https://img.shields.io/pypi/v/trishul-snmp?style=flat&color=E8792A)](https://pypi.org/project/trishul-snmp/)
[![CI-tested CPython 3.10–3.15](https://img.shields.io/badge/CI%20tested%20CPython-3.10%E2%80%933.15-2563EB?style=flat)](https://github.com/tosumitdhaka/trishul-snmp/blob/main/.github/workflows/quality.yml)
[![CI](https://img.shields.io/github/actions/workflow/status/tosumitdhaka/trishul-snmp/ci.yml?branch=main&style=flat&label=CI)](https://github.com/tosumitdhaka/trishul-snmp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/pypi/l/trishul-snmp?style=flat&color=16A34A)](https://github.com/tosumitdhaka/trishul-snmp/blob/main/LICENSE)
<br>
[![Monthly Downloads](https://img.shields.io/pypi/dm/trishul-snmp?style=flat&label=monthly%20downloads&color=0EA5E9)](https://pypistats.org/packages/trishul-snmp)
[![Total Downloads](https://img.shields.io/pepy/dt/trishul-snmp?style=flat&label=total%20downloads&color=0EA5E9)](https://pepy.tech/projects/trishul-snmp)
[![GitHub Stars](https://img.shields.io/github/stars/tosumitdhaka/trishul-snmp?style=flat&logo=github&color=F59E0B)](https://github.com/tosumitdhaka/trishul-snmp)
<br>
[![XERJ Corpus Hub contributor](https://hub.xerj.org/contributors/tosumitdhaka/badge.svg)](https://hub.xerj.org/contributors/tosumitdhaka)

[Quick Start](#quick-start) · [Capabilities](#capabilities-at-a-glance) · [Benchmarks](#performance--benchmarks) · [Docs](#documentation) · [Changelog](https://github.com/tosumitdhaka/trishul-snmp/blob/main/docs/CHANGELOG.md)

<sub>Part of the <a href="https://www.trishul-dev.com">Trishul Ecosystem</a> · Live stats: <a href="https://pypistats.org/packages/trishul-snmp">PyPI Stats</a> · <a href="https://pepy.tech/projects/trishul-snmp">PePy</a></sub>

</div>

## Python SNMP library quickstart

Poll devices, send or receive notifications, or simulate an SNMPv2c agent without a native SNMP library. Use numeric OIDs without a MIB compiler.

## Installation

Requires Python 3.10 or later. In a virtual environment:

```bash
python -m pip install trishul-snmp
python -m trishul_snmp version
```

The command above installs from PyPI. The PyPI version badge tracks the published package; the CPython badge reflects the tested source matrix. For 0.7.4, full Linux tests cover CPython 3.10–3.15. Linux Net-SNMP integration and wheel/sdist installation, and targeted Windows junction/UDP checks, cover CPython 3.12, 3.14 and 3.15. Windows coverage is focused, not the full suite. See [CI coverage](https://github.com/tosumitdhaka/trishul-snmp/blob/main/docs/contributing.md#ci).

To test a source checkout instead, run `python -m pip install .` from its root and verify the installed version with the same version command. For SNMPv3 privacy (authPriv), install with `python -m pip install "trishul-snmp[v3]"` (or `python -m pip install ".[v3]"` from a checkout). See [installation choices](https://github.com/tosumitdhaka/trishul-snmp/blob/main/docs/getting-started.md#install) and the [Changelog](https://github.com/tosumitdhaka/trishul-snmp/blob/main/docs/CHANGELOG.md) for release status.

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

Next, run a [walk](https://github.com/tosumitdhaka/trishul-snmp/blob/main/docs/getting-started.md#first-walk) or try one of these patterns:

### 2. Fleet Polling with Shared Sockets (`SnmpClientPool`)

[Poll multiple targets](https://github.com/tosumitdhaka/trishul-snmp/blob/29e1d5ba7f358d71d3726ad1cd4a951faaacb93b/docs/getting-started.md#fleet-polling) in one async pool with one shared IPv4 socket and an optional IPv6 socket.

### 3. SNMPv3 USM (`authPriv`) & Lazy Compiled-JSON MIB Enrichment

[Use v3 privacy with a compiled bundle](https://github.com/tosumitdhaka/trishul-snmp/blob/29e1d5ba7f358d71d3726ad1cd4a951faaacb93b/docs/getting-started.md#snmpv3-with-privacy-and-symbolic-oids). Numeric queries do not require a bundle.

### 4. Dynamic Agent Simulator (`V2cResponder`)

[Run a local simulator with dynamic counters](https://github.com/tosumitdhaka/trishul-snmp/blob/29e1d5ba7f358d71d3726ad1cd4a951faaacb93b/docs/getting-started.md#first-read-only-responder); it accepts only SNMPv2c and is read-only over SNMP.

### 5. Built-In CLI (`tsnmp` / `trishul-snmp`)

Use [the CLI examples](https://github.com/tosumitdhaka/trishul-snmp/blob/29e1d5ba7f358d71d3726ad1cd4a951faaacb93b/docs/getting-started.md#command-line-examples) or run `trishul-snmp --help` for available commands.

<p align="center">
  <img src="https://raw.githubusercontent.com/tosumitdhaka/trishul-snmp/main/docs/media/trishul-snmp-python-port-traffic.gif" alt="Python SNMP demo: identify a simulated switch, read its port counters twice, and find the busiest port." width="896">
</p>

<p align="center">
  <a href="https://raw.githubusercontent.com/tosumitdhaka/trishul-snmp/main/docs/media/trishul-snmp-python-local-lab.mp4">Download the full Python SNMP demo (MP4, 60 seconds)</a>
</p>

## Why `trishul-snmp`?

The Python package uses an in-tree BER/ASN.1 codec and native `asyncio`. It does not require Net-SNMP, native extensions or a bundled MIB compiler. It ships [PEP 561 typing metadata](https://github.com/tosumitdhaka/trishul-snmp/blob/main/trishul_snmp/py.typed).

## Capabilities at a Glance

| Use case | Supported surface |
|---|---|
| Read or write managed devices | Standalone Python managers and `SnmpClientPool`: SNMPv1, v2c, and v3 GET/NEXT/BULK, SET, batch and streaming walks. SNMPv1 bulk uses GETNEXT. |
| Notifications | SNMPv1 traps; v2c/v3 traps and informs; community listener (v1/v2c), single-user USM listener (v3), offline decode. |
| SNMPv3 | USM discovery and recovery; noAuthNoPriv/authNoPriv in base package; authPriv with `[v3]`. |
| Simulator | Read-only v2c responder with dynamic rules and bundle auto-population. |
| MIBs | Optional compiled JSON from `trishul-smi`; symbolic OIDs, lazy loading and display metadata. |
| CLI | Reads and walks, notifications and offline translation/decode; no CLI SET. |

See [Python API](https://github.com/tosumitdhaka/trishul-snmp/blob/main/docs/python-api.md), [configuration](https://github.com/tosumitdhaka/trishul-snmp/blob/main/docs/configuration.md), and [deferred scope](https://github.com/tosumitdhaka/trishul-snmp/blob/main/docs/roadmap.md#explicitly-deferred).

## Performance & Benchmarks

See the [Trishul 0.7.4 / PySNMP 7.1.38 comparison](https://github.com/tosumitdhaka/trishul-snmp/blob/d240791f9f1136e990e2fbe6af499caff98c410d/docs/benchmarks-0.7.4-pysnmp.md) and [original harness and replay instructions](https://github.com/tosumitdhaka/trishul-snmp/blob/d240791f9f1136e990e2fbe6af499caff98c410d/docs/benchmarks-0.7.4-evidence.md). Eight warm SNMPv2c manager workloads favored Trishul on median wall time on both CPU placements; not every cold start or tail did.

**Compared with Trishul 0.7.2:** these local studies measured pre-release 0.7.4 wheels. The runtime code is unchanged; these are not timings of the final distribution.

| Workload | 0.7.2 | 0.7.4 | Change |
|---|---:|---:|---|
| [Build the same size-limited 476-byte GETBULK reply](https://github.com/tosumitdhaka/trishul-snmp/blob/4d426fc99d573c1148f201db19785652a7331dea/docs/benchmarks-0.7.4-corrected.md) | 122.6 / 126.7 µs | 104.2 / 107.1 µs | About **15% less time** |
| Filtered lazy MIB lookup for a known module | 10 module files | 1 module file | 9 fewer files |
| [64 concurrent loopback GETs, one reused IPv4 socket](https://github.com/tosumitdhaka/trishul-snmp/blob/fedcf83afed976cf80379afeb160986eb4b8f92f/docs/benchmarks-pool64-merged.md) | 7.794 / 7.532 ms | 8.181 / 8.240 ms | 6.6% / 9.6% longer |

GETBULK and MIB use the corrected full study; polling uses the separate post-merge retest. Time cells show median wall time in each study's two CPU placements (Run 1 / Run 2); polling is per whole batch. Percent changes use the median of paired ratios, not divisions of the displayed medians. MIB file counts exclude sidecars.

The 0.7.4 responder encodes complete bindings once and reuses the bytes to fit size-limited replies. Replies that already fit showed no clear improvement beyond run-to-run variation. Lazy lookup checks remaining modules when needed to verify the result; repeating a resolved lookup in the fixture read no more module files.

**Extra work in pooled polling.** [Profiling](https://github.com/tosumitdhaka/trishul-snmp/blob/4d426fc99d573c1148f201db19785652a7331dea/docs/benchmark-studies/pool-fanout.md#historical-072-to-073-shift) found two additional peer-address normalizations per successful pooled community GET compared with 0.7.2: one outgoing and one incoming (128 per 64 requests). Version 0.7.4 retains this work to match replies to expected peers. Tests did not isolate its elapsed-time cost. The [gap versus 0.7.2 was larger in the earlier full study](https://github.com/tosumitdhaka/trishul-snmp/blob/4d426fc99d573c1148f201db19785652a7331dea/docs/benchmarks-0.7.4-corrected.md#why-the-apparent-warm-64-slowdown-changed-versus-114); scheduling and control variation differed on the shared VM. Local timings do not predict your device fleet.

### Historical cross-library comparison

[Original Python comparison](https://github.com/tosumitdhaka/trishul-snmp/blob/fedcf83afed976cf80379afeb160986eb4b8f92f/README.md#historical-cross-library-comparison): hot SNMPv2c workloads on CPython 3.11.2, using the same separate-process 16-port UDP loopback fixture. Exact OID/value outputs were checked before timing; PySNMP reused its engine with `lookupMib=False`.

| Workload (median wall time) | trishul-snmp 0.7.2 | pysnmp 7.1.32 |
|---|---:|---:|
| GET (1 OID) | 0.14 ms | 0.60 ms |
| GET (10 OIDs per PDU) | 0.24 ms | 1.24 ms |
| Pool, 16 endpoints | 1.97 ms | 8.98 ms |
| BULKWALK (200 OIDs) | 2.81 ms | 17.6 ms |

These are historical results, not 0.7.4 measurements. The checked-in scripts do not reproduce that paired 16-endpoint run. See the [benchmark hub](https://github.com/tosumitdhaka/trishul-snmp/blob/main/docs/benchmarks.md) and [historical fleet comparison notes](https://github.com/tosumitdhaka/trishul-snmp/blob/d240791f9f1136e990e2fbe6af499caff98c410d/docs/benchmarks.md#historical-fleet-comparisons).

## Need GIL-Releasing PyO3 or Native Rust? (`trishul-snmp-rust`)

This repository is pure Python. The [Rust crate and native CLI](https://github.com/tosumitdhaka/trishul-snmp-rust) and [GIL-releasing PyO3 package](https://pypi.org/project/trishul-snmp-rust/) are separate distributions. If both tools are installed, use `trishul-snmp` for the Python CLI to avoid a name collision with Rust's `tsnmp`. For the older measured/version-specific comparison, see the [historical Rust/PyO3 table](https://github.com/tosumitdhaka/trishul-snmp/blob/fedcf83afed976cf80379afeb160986eb4b8f92f/README.md#need-gil-releasing-pyo3-or-native-rust-trishul-snmp-rust).

## Architecture & Trishul Ecosystem

- [trishul-smi](https://github.com/tosumitdhaka/trishul-smi) compiles raw MIBs into JSON separately; see [ecosystem compatibility](https://github.com/tosumitdhaka/trishul-snmp/blob/main/docs/ecosystem.md) and [bundle contract](https://github.com/tosumitdhaka/trishul-snmp/blob/main/docs/bundles.md).
- [trishul-snmp-suite](https://github.com/tosumitdhaka/trishul-snmp-suite) is a self-hosted SNMP and MIB workbench.
- [Architecture](https://github.com/tosumitdhaka/trishul-snmp/blob/main/docs/architecture.md) describes the Python package, protocol layers and call flows.

## Documentation

The [documentation index](https://github.com/tosumitdhaka/trishul-snmp/blob/main/docs/index.md) is the full directory of usage guides, operating references, benchmarks, and contributor resources. See the separate [Changelog](https://github.com/tosumitdhaka/trishul-snmp/blob/main/docs/CHANGELOG.md) for release history.

## Development

Use the [contributing guide](https://github.com/tosumitdhaka/trishul-snmp/blob/main/docs/contributing.md) for setup, tests, lint and type checks. Follow the [release checklist](https://github.com/tosumitdhaka/trishul-snmp/blob/main/docs/release-checklist.md) to verify package artifacts.

## Commercial Support & Consulting

- **High-throughput async polling & `pysnmp` migrations:** Fleet-scale `SnmpClientPool` integration, SNMPv3 USM hardening, and latency/memory optimization for telemetry collectors and NMS backends.
- **Custom MIB & notification pipelines:** End-to-end `tsmi` compiled-bundle workflows, RFC 2579 `DISPLAY-HINT` / vendor-specific enrichment, and SNMPv1 trap and SNMPv2c/v3 trap/inform ingestion services.
- **SNMP simulators & CI test harnesses:** Custom `V2cResponder` device profiles, deterministic simulation rules, and automated interoperability testing against live vendor equipment.

For fixed-scope engineering sprints, architecture reviews, or 48-hour fixes, visit **[trishul-dev.com/hire](https://www.trishul-dev.com/hire)** or email **[sumit.dhaka@trishul-dev.com](mailto:sumit.dhaka@trishul-dev.com)**.

## License

MIT — see [LICENSE](https://github.com/tosumitdhaka/trishul-snmp/blob/main/LICENSE).

<div align="center">
<sub>Built with care as part of the <a href="https://www.trishul-dev.com">Trishul Ecosystem</a> by <a href="https://github.com/tosumitdhaka">Sumit Dhaka</a></sub>
</div>
