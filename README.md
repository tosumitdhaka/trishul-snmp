# trishul-snmp

[![CI](https://github.com/tosumitdhaka/trishul-snmp/actions/workflows/ci.yml/badge.svg)](https://github.com/tosumitdhaka/trishul-snmp/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-blue)](#development)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![GitHub Stars](https://img.shields.io/github/stars/tosumitdhaka/trishul-snmp?style=flat)](https://github.com/tosumitdhaka/trishul-snmp/stargazers)
[![GitHub Forks](https://img.shields.io/github/forks/tosumitdhaka/trishul-snmp?style=flat)](https://github.com/tosumitdhaka/trishul-snmp/forks)
[![GitHub Issues](https://img.shields.io/github/issues/tosumitdhaka/trishul-snmp)](https://github.com/tosumitdhaka/trishul-snmp/issues)

> A modern SNMP runtime, manager, and simulator toolkit written in Python.
>
> **Performance Highlights (`v0.7.2` vs. `pysnmp 7.1.32`):** **5.3×–9.2× faster** hot SNMPv2c API (**18,321 req/s** across 16 hosts on 1 socket via `SnmpClientPool`) · **18.8× faster** cold / **1.9× faster** warm SNMPv3 `authPriv` · **5.5× faster** lazy import (`17.0 ms`, `0.66 MiB` heap) · **zero** core runtime dependencies · [See full benchmarks →](#performance--benchmarks)

> **Need custom integration, MIB/telemetry workflows, or production deployment support?** I offer fixed-scope engineering sprints and 48-hour fixes: [trishul-dev.com/hire](https://www.trishul-dev.com/hire)

`trishul-snmp` (`tsnmp`) is a package-first SNMP runtime for manager-side use,
notification handling, and narrow simulator-style responder flows. It keeps the
protocol runtime independent from MIB compilation and uses compiled JSON
artifacts only when symbolic enrichment is desired.

For the canonical `tsnmp`/`tsmi` split, tested version pairing, and current
ecosystem status, see [Ecosystem and Compatibility](docs/ecosystem.md).

The split with `trishul-smi` (`tsmi`) is intentional:

- `tsnmp`
  Runtime, transport, manager API, thin CLI, optional enrichment consumer
- `tsmi`
  Parser/compiler that produces compiled JSON artifacts

The primary product is the importable Python package. The CLI is intentionally
thin and secondary. It installs as both `tsnmp` and `trishul-snmp` console
scripts (same command surface); usage output reflects whichever name was invoked.

## Features

- async-first Python API
- SNMPv1 manager runtime (`V1Manager`; GETBULK downgrades to GETNEXT loops)
- SNMPv2c manager runtime
- SNMPv3 USM manager runtime (`V3Manager`; noAuthNoPriv, authNoPriv HMAC-MD5/SHA-1/SHA-224/SHA-256/SHA-384/SHA-512, authPriv AES-128/192/256 via Blumenthal (`draft-blumenthal-aes-usm-04` / RFC 8963) and 3DES-EDE)
- shared-socket `SnmpClientPool` (`O(1)` UDP FDs across arbitrary v1/v2c/v3 fleets)
- lazy MIB bundle loading (`load_bundle(path, lazy=True)`) with string interning
- manager operations:
  - `get`
  - `get_next`
  - `get_bulk`
  - `set`
  - `walk` / `iter_walk` (streaming async generator)
  - `bulkwalk` / `iter_bulkwalk` (streaming async generator)
- outbound SNMPv1 trap send (`V1Notifier`; enterprise/generic/specific fields)
- outbound SNMPv2c trap and inform send
- outbound SNMPv3 USM trap and inform send (`V3Notifier`; traps require `UsmLocalEngine`)
- inbound SNMPv1, SNMPv2c, and SNMPv3 USM trap and inform listen (`V3NotificationListener` handles one configured user) with drop counters, rate-limited warnings, and `on_error` hooks
- offline SNMPv1, SNMPv2c, and strict SNMPv3 USM notification decode
- narrow read-only SNMPv2c responder / simulator
- simulation rules for dynamic OID values (counters, gauges, uptime, timestamps)
- bundle-backed auto-population of simulator object sets
- in-memory MIB bundle iteration and substring search
- JSON-safe notification event serialization
- in-tree BER / ASN.1 / SNMPv2c + SNMPv3 wire/security codec
- UDP transport and request dispatcher
- optional symbolic translation, RFC 2579 `DISPLAY-HINT` formatting, and display enrichment from compiled JSON MIB artifacts
- PEP 561 typed package (`py.typed`, strict `mypy` clean)
- works with numeric OIDs and no MIB bundle loaded
- live CLI commands cover SNMPv1, SNMPv2c, plus SNMPv3 manager, notification send, notification listen, and offline decode

## Scope

Current main-branch baseline:

- manager operations plus notification send/listen/decode
- narrow read-only responder / simulator support
- SNMPv1 (community), SNMPv2c, and SNMPv3 USM (noAuthNoPriv, authNoPriv HMAC-MD5/SHA-1/SHA-224/SHA-256/SHA-384/SHA-512, authPriv AES-128/192/256 Blumenthal (`draft-blumenthal-aes-usm-04` / RFC 8963) and 3DES-EDE)
- manager read and `set()` operations plus read-only simulator responder
- async-first Python API first, CLI second
- optional compiled-JSON enrichment via `tsmi` artifacts
- no runtime dependency on `trishul-smi`

Deliberately deferred:

- raw MIB file or raw MIB directory ingestion
- `pysnmp` API compatibility shims
- direct runtime dependency on the `trishul-smi` Python package
- sync wrapper
- DES-CBC privacy (no single-DES primitive in the `cryptography` backend; `PrivProtocol.DES` fails fast with an accurate error)
- full agent framework
- writable responder support
- compiler workflows inside `tsnmp`

## Installation

```bash
pip install trishul-snmp
```

For SNMPv3 privacy/authPriv support (AES-128/192/256-CFB and 3DES-EDE encryption):

```bash
pip install "trishul-snmp[v3]"
```

The base package covers SNMPv1, SNMPv2c, plus SNMPv3 `noAuthNoPriv` and
`authNoPriv`. Install `[v3]` only for privacy/authPriv flows.

For local development:

```bash
pip install -e ".[dev,v3]"
```

Requires Python `>=3.10`.

## Quick Start

Numeric GET with no bundle:

```python
import asyncio

from trishul_snmp import V2cManager


async def main() -> None:
    async with V2cManager(host="10.0.0.10", community="public") as manager:
        response = await manager.get("1.3.6.1.2.1.1.3.0")
        for varbind in response.varbinds:
            print(varbind.oid_str, varbind.value_type, varbind.display_value)


asyncio.run(main())
```

Symbolic GET with a compiled JSON bundle:

```python
import asyncio

from trishul_snmp import V2cManager, load_bundle

bundle = load_bundle("./IF-MIB.json")


async def main() -> None:
    async with V2cManager(
        host="10.0.0.10",
        community="public",
        bundle=bundle,
    ) as manager:
        response = await manager.get("IF-MIB::ifDescr.1")
        for varbind in response.varbinds:
            print(varbind.display_name, "=", varbind.display_value)


asyncio.run(main())
```

SNMPv3 USM GET:

```python
import asyncio

from trishul_snmp import AuthProtocol, UsmUser, V3Manager

user = UsmUser(
    username="monitor",
    auth_protocol=AuthProtocol.SHA256,
    auth_key=b"authpass123",
)


async def main() -> None:
    async with V3Manager(host="10.0.0.10", user=user) as manager:
        response = await manager.get("1.3.6.1.2.1.1.3.0")
        for varbind in response.varbinds:
            print(varbind.oid_str, varbind.value_type, varbind.display_value)


asyncio.run(main())
```

Current CLI coverage includes SNMPv1, SNMPv2c, plus SNMPv3 `get`, `getnext`,
`getbulk`, `walk`, `bulkwalk`, `trap`, `inform`, `listen`, and
`decode-notification` via explicit `--snmp-version {1,2c,3}` selection. SNMPv3
`listen` requires explicit `--local-engine-id`, `--local-engine-boots`, and
`--local-engine-time`. SNMPv3 `decode-notification` requires explicit
user/auth/priv inputs.

## Performance & Benchmarks

Verified against `pysnmp 7.1.32` and Net-SNMP `5.9.3` on CPython 3.11 (separate-process UDP loopback responders, exact OID/value equivalence verified before timing, `lookupMib=False` for `pysnmp`):

| Workload | `trishul-snmp 0.7.2` | `pysnmp 7.1.32` | Speedup |
|---|---:|---:|---:|
| Cold `import trishul_snmp` (PEP 562 lazy) | **17.0 ms** (`0.66 MiB` heap) | 92.9 ms (`10.16 MiB` heap) | **5.5×** |
| v2c `GET` 1 OID (hot / cold) | **0.111 ms** / **0.295 ms** | 0.593 ms / 50.3 ms | **5.3×** / **171×** |
| v2c `GET` 10 OIDs in 1 PDU (hot) | **0.219 ms** *(4,573 ops/s)* | 1.961 ms *(510 ops/s)* | **9.0×** |
| v2c `GET` 16 concurrent (`asyncio.gather`) | **0.925 ms** *(17,300 req/s)* | 7.948 ms *(2,013 req/s)* | **8.6×** |
| v2c **16-host fleet (`SnmpClientPool`, 1 sock)** | **0.873 ms** *(18,321 req/s)* | 8.022 ms *(1,995 req/s)* | **9.2×** |
| v2c `bulkwalk` 200 OIDs (`max_rep=25`) | **2.384 ms** *(419 walks/s)* | 18.618 ms *(54 walks/s)* | **7.8×** |
| v3 `authPriv` `GET` (cold / warm) | **3.30 ms** / **1.00 ms** | 62.06 ms / 1.92 ms | **18.8×** / **1.9×** |
| CLI `tsnmp bulkwalk` 200 OIDs | **94.2 ms** | 182.1 ms | **1.9×** |
| Lazy 50-module MIB load + 1st lookup | **18.8 ms** *(vs 60.5 ms eager)* | — | **3.2×** |

For full tables (including Net-SNMP C baselines, `p95` latencies, OS RSS / `tracemalloc` profiles, methodology, and where Net-SNMP/`pysnmp` win), see [Benchmarks](docs/benchmarks.md).

## Documentation

- [Documentation Index](docs/index.md) — entry point for package docs
- [Getting Started](docs/getting-started.md) — install, first requests, and runtime flows
- [Ecosystem and Compatibility](docs/ecosystem.md) — `tsnmp`/`tsmi` split, tested pairing, bundle inputs, ecosystem status
- [Python API](docs/python-api.md) — manager, notify, responder, and public runtime types
- [CLI Reference](docs/cli.md) — polling, notification, and offline decode commands
- [Configuration](docs/configuration.md) — manager, notify, responder, and bundle/runtime knobs
- [Architecture](docs/architecture.md) — layering, package structure, and call flows
- [Benchmarks](docs/benchmarks.md) — verified startup, memory, Python API, and CLI benchmarks
- [Bundle Contract](docs/bundles.md) — compiled JSON inputs, sidecars, validation, scope
- [Roadmap](docs/roadmap.md) — shipped scope and deferred work
- [Contributing](docs/contributing.md) — dev setup and quality gates
- [Changelog](docs/CHANGELOG.md) — version history
- [v0.1.0 Release Notes](docs/archive/v0.1.0.md) — archived initial release notes
- [v0.1 Design Plan](docs/archive/tsnmp-v0.1-design.md) — historical planning and design doc

## Repository Layout

- `trishul_snmp/`
  Package source
- `tests/`
  Test suite
- `docs/`
  Application and design documentation
- `docs/archive/`
  Archived planning and historical release notes
- `README.md`
  Repository/GitHub landing page

## Community

Canonical package docs live under [`docs/`](docs/). GitHub/community entry
points live under [`.github/`](.github/).

- [Contributing Guide](.github/CONTRIBUTING.md)
- [Contributors](.github/CONTRIBUTORS.md)
- [Funding](.github/FUNDING.md)

## Development

Checks used in this repo:

```bash
python3 -m pytest -q
python3 -m ruff check trishul_snmp tests scripts
python3 -m ruff format --check trishul_snmp tests scripts
python3 -m mypy trishul_snmp scripts
```

## Commercial Support & Custom Work

- **High-throughput async polling & `pysnmp` migrations:** Fleet-scale `SnmpClientPool` integration, SNMPv3 USM hardening, and latency/memory optimization for telemetry collectors and NMS backends.
- **Custom MIB & notification pipelines:** End-to-end `tsmi` compiled-bundle workflows, RFC 2579 `DISPLAY-HINT` / vendor-specific enrichment, and SNMPv1/v2c/v3 trap & inform ingestion services.
- **SNMP simulators & CI test harnesses:** Custom `V2cResponder` device profiles, deterministic simulation rules, and automated interoperability testing against live vendor equipment.

For fixed-scope engineering sprints or 48-hour fixes, visit [trishul-dev.com/hire](https://www.trishul-dev.com/hire) or email [sumitdhaka@trishul-dev.com](mailto:sumitdhaka@trishul-dev.com).

## License

MIT — see [LICENSE](LICENSE).
