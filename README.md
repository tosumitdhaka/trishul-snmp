<div align="center">

# trishul-snmp

**Fast, async-first, zero-dependency Python SNMPv1/v2c/v3 runtime, fleet poller, and simulator.**

[![PyPI](https://img.shields.io/pypi/v/trishul-snmp.svg)](https://pypi.org/project/trishul-snmp/)
[![CI](https://github.com/tosumitdhaka/trishul-snmp/actions/workflows/ci.yml/badge.svg)](https://github.com/tosumitdhaka/trishul-snmp/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-blue)](#development)
[![Typed](https://img.shields.io/badge/typing-PEP%20561%20typed-3776AB.svg)](trishul_snmp/py.typed)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![GitHub Stars](https://img.shields.io/github/stars/tosumitdhaka/trishul-snmp?style=flat)](https://github.com/tosumitdhaka/trishul-snmp/stargazers)
[![GitHub Forks](https://img.shields.io/github/forks/tosumitdhaka/trishul-snmp?style=flat)](https://github.com/tosumitdhaka/trishul-snmp/forks)
[![GitHub Issues](https://img.shields.io/github/issues/tosumitdhaka/trishul-snmp)](https://github.com/tosumitdhaka/trishul-snmp/issues)

**5.3×–9.2× faster** hot SNMPv2c API than `pysnmp` · **18,321 req/s** across 16 hosts on **1 UDP socket** (`SnmpClientPool`) · **17 ms** lazy import · **0** core runtime dependencies

[Quick Start](#quick-start) · [Benchmarks](#performance--benchmarks) · [Python API](docs/python-api.md) · [CLI Reference](docs/cli.md) · [Docs](docs/index.md)

</div>

> **Need custom integration, MIB/telemetry workflows, or production deployment support?** I offer fixed-scope engineering sprints and 48-hour fixes: [trishul-dev.com/hire](https://www.trishul-dev.com/hire)

---

## Why `trishul-snmp`?

Most Python SNMP stacks force a trade-off between slow, heavy pure-Python abstractions (`pysnmp` + `pyasn1` + runtime MIB compilation) or brittle C bindings (`easysnmp` / Net-SNMP system libraries). `trishul-snmp` (`tsnmp`) gives you an in-tree BER/ASN.1 + SNMPv1/v2c/v3 async runtime with zero core dependencies and optional compiled-JSON MIB enrichment.

| Capability | `trishul-snmp` (`0.7.2`) | `pysnmp` (`7.1.32`) | C Bindings (`easysnmp` / Net-SNMP) |
| :--- | :--- | :--- | :--- |
| **Core dependencies** | **None** (optional `cryptography` for v3 priv) | `pyasn1`, `pysmi`, `cryptography` | System `libsnmp` + C compiler |
| **Async fleet polling** | **1 shared UDP socket** (`SnmpClientPool`, `O(1)` FDs) | Shared `SnmpEngine` (`pyasn1` overhead) | Sync / thread-pool only |
| **Hot v2c `GET` / `bulkwalk` (200 OIDs)** | **0.11 ms** / **2.38 ms** | 0.59 ms / 18.62 ms | Fast, but blocking |
| **16-host concurrent fleet** | **18,321 req/s** (**9.2× faster**) | 1,995 req/s | Requires threading |
| **Cold `import` / heap** | **17.0 ms** (`0.66 MiB`, PEP 562 lazy) | 92.9 ms (`10.16 MiB`) | Fast, platform-specific wheels |
| **Typing & static analysis** | **PEP 561 `py.typed`**, `mypy --strict` clean | Partial | Minimal |
| **MIB enrichment** | Optional pre-compiled JSON (`tsmi`), lazy load | Runtime SMI compiler | System Net-SNMP MIB dirs |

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

### 1. Single-Host Async GET (Numeric, Zero MIBs Required)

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

### 2. Fleet-Scale Polling Over One Socket (`SnmpClientPool`)

```python
import asyncio
from trishul_snmp import SnmpClientPool


async def main() -> None:
    hosts = ["10.0.0.10", "10.0.0.11", "10.0.0.12", "10.0.0.13"]
    async with SnmpClientPool(community="public", timeout=1.5) as pool:
        results = await asyncio.gather(
            *(pool.get(host, "1.3.6.1.2.1.1.1.0", "1.3.6.1.2.1.1.3.0") for host in hosts)
        )
        for host, resp in zip(hosts, results, strict=True):
            print(host, "->", resp.varbinds[0].display_value)


asyncio.run(main())
```

### 3. SNMPv3 USM (`authNoPriv` / `authPriv`) & Symbolic Enrichment

```python
import asyncio
from trishul_snmp import AuthProtocol, PrivProtocol, UsmUser, V3Manager, load_bundle

bundle = load_bundle("./bundles/", lazy=True)  # demand-loads modules via manifest + oid_index
user = UsmUser(
    username="monitor",
    auth_protocol=AuthProtocol.SHA256,
    auth_key=b"authpass123",
    priv_protocol=PrivProtocol.AES256,
    priv_key=b"privpass123",
)


async def main() -> None:
    async with V3Manager(host="10.0.0.10", user=user, bundle=bundle) as manager:
        response = await manager.get("IF-MIB::ifDescr.1")
        for varbind in response.varbinds:
            print(varbind.display_name, "=", varbind.display_value)


asyncio.run(main())
```

### 4. Built-In CLI (`tsnmp` / `trishul-snmp`)

```bash
# Bulk-walk a device with JSON output
tsnmp walk --host 10.0.0.10 --community public --json 1.3.6.1.2.1.1

# SNMPv3 GET reading secrets safely from env/files
tsnmp get --host 10.0.0.10 --snmp-version 3 --username monitor \
  --auth-protocol sha256 --auth-key-file /run/secrets/snmp_auth \
  --priv-protocol aes256 --priv-key-file /run/secrets/snmp_priv \
  1.3.6.1.2.1.1.3.0

# Stream incoming traps & informs as NDJSON
tsnmp listen --port 1162 --community-env SNMP_COMM --json
```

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

## Capabilities at a Glance

| Pillar | Included in `trishul-snmp` |
| :--- | :--- |
| **Managers & Pooling** | Async `V1Manager`, `V2cManager`, `V3Manager`, and shared-socket `SnmpClientPool` (`O(1)` FDs); `get`, `get_next`, `get_bulk`, `set`, `walk`/`iter_walk`, `bulkwalk`/`iter_bulkwalk`. |
| **SNMPv3 USM Security** | `noAuthNoPriv`, `authNoPriv` (HMAC-MD5, SHA-1, RFC 7860 SHA-224/256/384/512), `authPriv` (AES-128/192/256 Blumenthal `draft-blumenthal-aes-usm-04` / RFC 8963 & 3DES-EDE), RFC 3414 engine discovery, timeliness/replay protection, and epoch-based clock recovery. |
| **Notifications** | Outbound `V1Notifier`, `V2cNotifier`, `V3Notifier` (traps & informs); inbound `V2cNotificationListener`, `V3NotificationListener` (drop counters, rate-limited warnings, `on_error` hooks); offline strict decode & JSON-safe event serialization. |
| **Simulator & MIB Engine** | Read-only `V2cResponder` with dynamic simulation rules (counters, gauges, uptime, timestamps) and bundle auto-population; arc-trie MIB lookup, RFC 2579 `DISPLAY-HINT`, `BITS`/enum rendering, lazy `load_bundle(..., lazy=True)`, and thin `tsnmp` / `trishul-snmp` CLI. |

## Architecture & Trishul Ecosystem

`trishul-snmp` intentionally separates protocol runtime from MIB compilation—consuming compiled JSON artifacts from [`trishul-smi`](https://github.com/tosumitdhaka/trishul-smi) (`tsmi`) only when symbolic enrichment is desired, with zero runtime dependency on `trishul-smi`.

```mermaid
flowchart LR
    MIB["Vendor SMIv1/SMIv2 MIBs"] --> TSMI["trishul-smi (tsmi)"]
    TSMI --> JSON["Compiled JSON Bundle + oid_index"]
    JSON -. "optional lazy load" .-> TSNMP["trishul-snmp (tsnmp) Runtime"]
    NET["Network Devices / Agents"] <--> TSNMP
    TSNMP --> APP["Your Async Poller / CLI / trishul-snmp-suite"]
```

For the canonical `tsnmp`/`tsmi` split, tested version pairing, and ecosystem status, see [Ecosystem and Compatibility](docs/ecosystem.md).

<details>
<summary><strong>Scope & Deliberately Deferred Features</strong></summary>

**Current main-branch baseline:**
- Manager read + `set()` operations, notification send/listen/decode, and narrow read-only responder/simulator support.
- SNMPv1 (community), SNMPv2c, and SNMPv3 USM (`noAuthNoPriv`, `authNoPriv` HMAC-MD5/SHA-1/SHA-2, `authPriv` AES-128/192/256 Blumenthal & 3DES-EDE).
- Async-first Python API first, thin CLI second (`tsnmp` / `trishul-snmp`), PEP 561 typed (`py.typed`).
- Optional compiled-JSON enrichment via `tsmi` artifacts with no runtime dependency on `trishul-smi`.

**Deliberately deferred:**
- Raw MIB file or raw MIB directory ingestion / compiler workflows inside `tsnmp`.
- `pysnmp` API compatibility shims and direct runtime dependency on `trishul-smi`.
- Sync wrapper, full agent framework, and writable responder support.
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

For fixed-scope engineering sprints or 48-hour fixes, visit [trishul-dev.com/hire](https://www.trishul-dev.com/hire) or email [sumit.dhaka@trishul-dev.com](mailto:sumit.dhaka@trishul-dev.com).

## License

MIT — see [LICENSE](LICENSE).
