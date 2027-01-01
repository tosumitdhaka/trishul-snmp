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

[Poll multiple targets](https://github.com/tosumitdhaka/trishul-snmp/blob/v0.7.4/docs/getting-started.md#fleet-polling) in one async pool with one shared IPv4 socket and an optional IPv6 socket.

### 3. SNMPv3 USM (`authPriv`) & Lazy Compiled-JSON MIB Enrichment

[Use v3 privacy with a compiled bundle](https://github.com/tosumitdhaka/trishul-snmp/blob/v0.7.4/docs/getting-started.md#snmpv3-with-privacy-and-symbolic-oids). Numeric queries do not require a bundle.

### 4. Dynamic Agent Simulator (`V2cResponder`)

[Run a local simulator with dynamic counters](https://github.com/tosumitdhaka/trishul-snmp/blob/v0.7.4/docs/getting-started.md#first-read-only-responder); it accepts only SNMPv2c and is read-only over SNMP.

### 5. Built-In CLI (`tsnmp` / `trishul-snmp`)

Use [the CLI examples](https://github.com/tosumitdhaka/trishul-snmp/blob/v0.7.4/docs/getting-started.md#command-line-examples) or run `trishul-snmp --help` for available commands.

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

### Trishul 0.7.4 vs. PySNMP 7.1.38

Trishul 0.7.4 had lower median wall time than both PySNMP asyncio backends in all eight warm SNMPv2c workloads on loopback. Four are shown below. Times are **Run 1 / Run 2**, in milliseconds per complete operation or batch, with CPU placement swapped between runs.

| Warm workload | Trishul 0.7.4 | PySNMP dispatcher | PySNMP full engine | × vs dispatcher |
|---|---:|---:|---:|---:|
| Numeric GET, 1 OID | 0.405 / 0.683 | 1.279 / 1.530 | 1.409 / 1.476 | **2.92× / 2.22×** |
| GETBULK, 25 bindings | 0.770 / 0.866 | 5.002 / 4.789 | 5.357 / 5.093 | **6.54× / 4.86×** |
| Reused pool, 64 endpoints | 11.236 / 14.044 | 58.940 / 62.635 | 89.002 / 73.375 | **5.32× / 4.77×** |
| GETNEXT walk, 200 OIDs | 61.958 / 80.105 | 307.630 / 357.227 | 438.564 / 394.359 | **4.80× / 3.54×** |

Speedups are **Run 1 / Run 2**, using the median of matched-block dispatcher ÷ Trishul wall-time ratios, not division of the displayed medians or a throughput claim.

**Detailed benchmarking:** [Full benchmark results](https://github.com/tosumitdhaka/trishul-snmp/blob/e42d980eab268d8cd41769c93f6da878331e8b22/docs/benchmarks/trishul-snmp-0.7.4/cross-library.md) · [Artifacts & replay](https://github.com/tosumitdhaka/trishul-snmp/blob/e42d980eab268d8cd41769c93f6da878331e8b22/docs/benchmarks/trishul-snmp-0.7.4/evidence-and-replay.md). Reports cover million-binding walks, sparse tables, traps/INFORMs, SNMPv3, codec, startup/MIB, CPU/RSS, responder capacity and collector tests, including adverse outcomes and limitations.

The benchmark build used the same runtime code as the published 0.7.4 release. Measurements used a shared Linux VM, with one logical CPU and a 1 GiB address-space limit per measured process. Trishul’s single-GET p95 was lower in 9 of 12 paired blocks against each backend. From a cold import through the first GET, it beat the dispatcher in only 4 of 6 and 3 of 6 blocks. [All eight workloads and methodology](https://github.com/tosumitdhaka/trishul-snmp/blob/c89f9cc40ef54fe3f3d9c95abeb665b0b4b88713/docs/benchmarks/trishul-snmp-0.7.4_vs_pysnmp-7.1.38/README.md) · [Archived benchmark summary](https://github.com/tosumitdhaka/trishul-snmp/blob/d240791f9f1136e990e2fbe6af499caff98c410d/docs/benchmarks-0.7.4-pysnmp.md)

### Upgrading from Trishul 0.7.2

| Workload | 0.7.2 | 0.7.4 | Change |
|---|---:|---:|---|
| Same 476-byte, size-limited GETBULK reply | 122.6 / 126.7 µs | 104.2 / 107.1 µs | About 15% less time |
| Known-module MIB lookup | 10 module files | 1 module file | 9 fewer files |
| Reused pool, 64 loopback GETs | 7.794 / 7.532 ms | 8.181 / 8.240 ms | 6.6% / 9.6% longer |

The [GETBULK and MIB study](https://github.com/tosumitdhaka/trishul-snmp/blob/4d426fc99d573c1148f201db19785652a7331dea/docs/benchmarks-0.7.4-corrected.md) and [64-GET retest](https://github.com/tosumitdhaka/trishul-snmp/blob/fedcf83afed976cf80379afeb160986eb4b8f92f/docs/benchmarks-pool64-merged.md) used separate fixtures. Compare versions **within** a row, not timings across studies. Percentages use paired timings; file counts exclude sidecars.

The pool does two extra peer-address normalizations per successful pooled community GET to match replies to the expected peer. Their timing cost was not isolated; the [earlier study found a larger slowdown](https://github.com/tosumitdhaka/trishul-snmp/blob/4d426fc99d573c1148f201db19785652a7331dea/docs/benchmarks-0.7.4-corrected.md#why-the-apparent-warm-64-slowdown-changed-versus-114).

[Historical comparison: Trishul 0.7.2 vs. PySNMP 7.1.32](https://github.com/tosumitdhaka/trishul-snmp/blob/main/docs/benchmarks/trishul-snmp-0.7.2/cross-library.md#historical-readme-comparison) · [Benchmark index](https://github.com/tosumitdhaka/trishul-snmp/blob/main/docs/benchmarks/README.md)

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
