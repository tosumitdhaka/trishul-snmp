<div align="center">

# trishul-snmp

**Poll devices, handle SNMP notifications and test your collector locally with Python’s `asyncio`.**

[![PyPI version](https://img.shields.io/pypi/v/trishul-snmp?style=flat&color=E8792A)](https://pypi.org/project/trishul-snmp/)
[![Python versions](https://img.shields.io/pypi/pyversions/trishul-snmp?style=flat&color=2563EB)](https://pypi.org/project/trishul-snmp/)
[![CI](https://img.shields.io/github/actions/workflow/status/tosumitdhaka/trishul-snmp/ci.yml?branch=main&style=flat&label=CI)](https://github.com/tosumitdhaka/trishul-snmp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/github/license/tosumitdhaka/trishul-snmp?style=flat&color=16A34A)](LICENSE)

[![PyPI monthly downloads](https://img.shields.io/pypi/dm/trishul-snmp?style=flat&label=monthly%20downloads&color=0EA5E9)](https://pypistats.org/packages/trishul-snmp)
[![GitHub Stars](https://img.shields.io/github/stars/tosumitdhaka/trishul-snmp?style=flat&logo=github&color=F59E0B)](https://github.com/tosumitdhaka/trishul-snmp/stargazers)

**[18,321 requests/s](docs/benchmarks.md)** · **16 loopback ports** · **1 UDP socket** (SNMPv2c, v0.7.2)

[Quick start](#quick-start) · [Python API](docs/python-api.md) · [Benchmarks](#performance--benchmarks) · [Docs](docs/index.md)

<sub>Part of the <a href="https://www.trishul-dev.com/">Trishul Ecosystem</a></sub>

</div>

`trishul-snmp` gives you SNMPv1, v2c and v3 managers, a shared-socket pool for polling many devices, and a CLI. Start with numeric OIDs or load a [compiled JSON bundle](docs/bundles.md) to display MIB names.

The Python managers can read values and send `SET` requests. The built-in simulator is **read-only and SNMPv2c only**.

## Installation

Requires Python 3.10 or newer. CI tests Python 3.10–3.13.

```bash
python -m pip install trishul-snmp
trishul-snmp version
```

The base package has **no runtime dependencies**. It supports SNMPv1, v2c and the SNMPv3 security levels `noAuthNoPriv` and `authNoPriv`. For encrypted SNMPv3 traffic (`authPriv`), install the `v3` extra, which adds `cryptography>=40`:

```bash
python -m pip install "trishul-snmp[v3]"
```

## Quick Start

Read a simulated device description with one GET. This example runs both ends on localhost, uses a free UDP port and exits after the response. You don't need a device, a running agent or any MIB files.

Save as `demo.py` and run `python demo.py`:

```python
import asyncio
from trishul_snmp import OctetStringValue, V2cManager, V2cResponder


async def main():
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
            print(response.varbinds[0].display_value)
        await serving


asyncio.run(main())
```

Expected output:

```text
trishul-sim
```

### Next steps

- **Poll one device:** [read a numeric OID](docs/getting-started.md#first-numeric-get) or [use SNMPv3](docs/getting-started.md#first-snmpv3-get).
- **Poll a fleet:** [`SnmpClientPool`](docs/python-api.md#snmpclientpool) shares a UDP socket across concurrent requests.
- **Simulate changing values:** add [counter and uptime rules](docs/python-api.md#simulation-rules) to a responder.
- **Handle notifications:** [listen for traps and informs](docs/cli.md#tsnmp-listen) or [decode a saved notification](docs/python-api.md#offline-notification-decode).

The Python package installs two equivalent CLI names, `trishul-snmp` and `tsnmp`. Use `trishul-snmp` if you also have the Rust `tsnmp` binary on your path.

## Performance & Benchmarks

In a warm SNMPv2c test, `SnmpClientPool` handled **18,321 requests/s** on one UDP socket, compared with **1,995 requests/s** for a shared `pysnmp` engine. These were **16 ports on localhost**, not 16 physical devices. The test measures client overhead rather than network latency or device response time.

The [benchmark suite](docs/benchmarks.md) ran on CPython 3.11.2 with responders in separate processes. It checked OIDs and values for equivalence before timing and used `lookupMib=False` for `pysnmp`.

| Workload | `trishul-snmp 0.7.2` | `pysnmp 7.1.32` | Speedup |
| :--- | ---: | ---: | ---: |
| Cold `import trishul_snmp` (PEP 562 lazy) | **16.96 ms** (`0.66 MiB` heap) | 92.92 ms (`10.16 MiB` heap) | **5.5×** |
| v2c `GET` 1 OID (hot / cold) | **0.111 ms** / **0.295 ms** | 0.593 ms / 50.321 ms | **5.3×** / **170.6×** |
| v2c `GET` 10 OIDs in 1 PDU (hot) | **0.219 ms** *(4,573 ops/s)* | 1.961 ms *(510 ops/s)* | **9.0×** |
| v2c `GET` 16 concurrent (`asyncio.gather`) | **0.925 ms** *(17,300 req/s)* | 7.948 ms *(2,013 req/s)* | **8.6×** |
| v2c **16 loopback endpoints (`SnmpClientPool`, 1 socket)** | **0.873 ms** *(18,321 req/s)* | 8.022 ms *(1,995 req/s)* | **9.2×** |
| v2c `bulkwalk` 200 OIDs (`max_rep=25`) | **2.384 ms** *(419 walks/s)* | 18.618 ms *(54 walks/s)* | **7.8×** |
| v3 `authPriv` `GET` (cold / warm) | **3.304 ms** / **0.997 ms** | 62.063 ms / 1.921 ms | **18.8×** / **1.9×** |
| CLI `tsnmp bulkwalk` 200 OIDs | **94.22 ms** | 182.05 ms | **1.9×** |
| Lazy 50-module MIB load + 1st lookup | **18.76 ms** *(vs 60.52 ms eager)* | — | **3.2×** |

For full tables (including Net-SNMP C baselines, `p95` latencies, OS RSS / `tracemalloc` profiles, methodology, and where Net-SNMP/`pysnmp` win), see [Benchmarks](docs/benchmarks.md).

## Capabilities at a Glance

| Pillar | Included in `trishul-snmp` |
| :--- | :--- |
| **Managers & Pooling** | Async `V1Manager`, `V2cManager`, `V3Manager`, and shared-socket `SnmpClientPool` (`O(1)` FDs); `get`, `get_next`, `get_bulk`, `set`, `walk`/`iter_walk`, `bulkwalk`/`iter_bulkwalk`. |
| **SNMPv3 USM Security** | `noAuthNoPriv`, `authNoPriv` (HMAC-MD5, SHA-1, RFC 7860 SHA-224/256/384/512), `authPriv` (AES-128/192/256 Blumenthal `draft-blumenthal-aes-usm-04` & 3DES-EDE), RFC 3414 engine discovery, timeliness/replay protection, and epoch-based clock recovery. |
| **Notifications** | Outbound `V1Notifier`, `V2cNotifier`, `V3Notifier` (traps & informs); inbound `V2cNotificationListener`, `V3NotificationListener` (drop counters, rate-limited warnings, `on_error` hooks); offline strict decode & JSON-safe event serialization. |
| **Simulator & MIB Engine** | Read-only `V2cResponder` with dynamic `SimulationRule`s (`CounterRule`, `UptimeRule`, `RandomNumericRule`, `TimestampRule`) and bundle auto-population; arc-trie MIB lookup, RFC 2579 `DISPLAY-HINT`, `BITS`/enum rendering, lazy `load_bundle(..., lazy=True)`, and thin `tsnmp` / `trishul-snmp` CLI. |

## Need Native Rust Speed? (`trishul-snmp-rust`)

Choose this package for native Python `asyncio` integration, the read-only simulator or a dependency-free base install. For a native Rust CLI, Rust crate or Python bindings that release the GIL, see [`trishul-snmp-rust`](https://github.com/tosumitdhaka/trishul-snmp-rust) and its [Python package](https://pypi.org/project/trishul-snmp-rust/).

## Architecture & Trishul Ecosystem

`trishul-snmp` intentionally separates protocol runtime from MIB compilation — consuming compiled JSON artifacts from [`trishul-smi`](https://github.com/tosumitdhaka/trishul-smi) (`tsmi`) only when symbolic enrichment is desired, with zero runtime dependency on `trishul-smi`.

```mermaid
flowchart LR
    MIB["Vendor SMIv1/SMIv2 MIBs"] --> TSMI["trishul-smi (tsmi)"]
    TSMI --> JSON["Compiled JSON Bundle + oid_index"]
    JSON -. "optional lazy load" .-> TSNMP["trishul-snmp (Pure Python)"]
    NET["Network Devices / Agents"] <--> TSNMP
    NET <--> RUST["trishul-snmp-rust (Rust + PyO3)"]
    TSNMP --> APP["Async Poller / CLI / Simulator"]
    RUST --> FAST["High-Throughput Rust / PyO3 Poller"]
```

- **[`trishul-snmp`](https://github.com/tosumitdhaka/trishul-snmp)** — Pure-Python async SNMPv1/v2c/v3 runtime, fleet poller, notifications, and `V2cResponder` simulator.
- **[`trishul-snmp-rust`](https://github.com/tosumitdhaka/trishul-snmp-rust)** — Rust SNMPv1/v2c/v3 crate, native CLI (`tsnmp`), and GIL-releasing PyO3 Python bindings (`trishul-snmp-rust`).
- **[`trishul-smi`](https://github.com/tosumitdhaka/trishul-smi)** — Standalone SMIv1/SMIv2 MIB compiler producing JSON bundles and `oid_index` sidecars.

For the canonical `tsnmp`/`tsmi` split, tested version pairing, and bundle contract, see [Ecosystem and Compatibility](docs/ecosystem.md).

<details>
<summary><strong>Scope & Deliberately Deferred Features</strong></summary>

**Current `main` baseline (`v0.7.2`):**
- Manager read + `set()` operations, notification send/listen/decode, and narrow read-only responder/simulator support.
- SNMPv1 (community), SNMPv2c, and SNMPv3 USM (`noAuthNoPriv`, `authNoPriv` HMAC-MD5/SHA-1/SHA-2, `authPriv` AES-128/192/256 Blumenthal & 3DES-EDE).
- Async-first Python API first, thin CLI second (`tsnmp` / `trishul-snmp`), PEP 561 typed (`py.typed`).
- Optional compiled-JSON enrichment via `tsmi` artifacts with no runtime dependency on `trishul-smi`.

**Deliberately deferred:**
- Raw MIB file or raw MIB directory ingestion / compiler workflows inside `tsnmp`.
- `pysnmp` API compatibility shims and direct runtime dependency on `trishul-smi`.
- Sync wrapper (use [`trishul-snmp-rust`](https://github.com/tosumitdhaka/trishul-snmp-rust) for sync GIL-releasing polling), full agent framework, and writable responder support.
- Single-DES (`PrivProtocol.DES` fails fast — removed in `cryptography >= 42`).

</details>

<details>
<summary><strong>Repository Layout</strong></summary>

- `trishul_snmp/` — Package source (`wire/`, `security/`, `transport/`, `manager/`, `notify/`, `responder/`, `mib/`, `cli/`)
- `tests/` — Unit, Hypothesis fuzz, concurrency, and live `snmpd` integration test suite
- `docs/` — Application, API, CLI, benchmark, and architecture documentation
- `docs/archive/` — Archived planning and historical release notes
- `scripts/` — Release gate, ecosystem validation, and hot-path benchmark scripts

</details>

## Documentation

| Guide | Description |
| :--- | :--- |
| [Documentation Index](docs/index.md) | Entry point for package documentation |
| [Getting Started](docs/getting-started.md) | Install, first requests, and runtime flows |
| [Ecosystem and Compatibility](docs/ecosystem.md) | `tsnmp`/`tsmi` split, tested pairing, bundle inputs, ecosystem status |
| [Python API](docs/python-api.md) | Manager, notify, responder, and public runtime types |
| [CLI Reference](docs/cli.md) | Polling, notification, and offline decode commands |
| [Configuration](docs/configuration.md) | Manager, notify, responder, and bundle/runtime knobs |
| [Architecture](docs/architecture.md) | Layering, package structure, and call flows |
| [Benchmarks](docs/benchmarks.md) | Verified startup, memory, Python API, and CLI benchmarks |
| [Bundle Contract](docs/bundles.md) | Compiled JSON inputs, sidecars, validation, scope |
| [Roadmap](docs/roadmap.md) | Shipped scope and deferred work |
| [Contributing](docs/contributing.md) | Dev setup and quality gates |
| [Changelog](docs/CHANGELOG.md) | Version history |
| [Archive](docs/archive/v0.1.0.md) · [v0.1 Design](docs/archive/tsnmp-v0.1-design.md) | Archived initial release notes and historical design plan |

**Community:** [Trishul ecosystem](https://www.trishul-dev.com) · [Contributing Guide](.github/CONTRIBUTING.md) · [Contributors](.github/CONTRIBUTORS.md) · [Funding](.github/FUNDING.md)

## Development

```bash
python -m pip install -e ".[dev,v3]"
python -m pytest -q
python -m ruff check trishul_snmp tests scripts
python -m ruff format --check trishul_snmp tests scripts
python -m mypy trishul_snmp scripts
```

## Commercial Support & Custom Work

- **High-throughput async polling & `pysnmp` migrations:** Fleet-scale `SnmpClientPool` integration, SNMPv3 USM hardening, and latency/memory optimization for telemetry collectors and NMS backends.
- **Custom MIB & notification pipelines:** End-to-end `tsmi` compiled-bundle workflows, RFC 2579 `DISPLAY-HINT` / vendor-specific enrichment, and SNMPv1/v2c/v3 trap & inform ingestion services.
- **SNMP simulators & CI test harnesses:** Custom `V2cResponder` device profiles, deterministic simulation rules, and automated interoperability testing against live vendor equipment.

For fixed-scope engineering sprints or 48-hour fixes, visit [trishul-dev.com/hire](https://www.trishul-dev.com/hire) or email [sumit.dhaka@trishul-dev.com](mailto:sumit.dhaka@trishul-dev.com).

## License

MIT — see [LICENSE](LICENSE).
