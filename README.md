<div align="center">

# trishul-snmp

**Fast, async-first, zero-dependency Python SNMPv1/v2c/v3 runtime, fleet poller, and simulator.**

[![PyPI version](https://img.shields.io/pypi/v/trishul-snmp?style=flat&color=E8792A)](https://pypi.org/project/trishul-snmp/)
[![Python versions](https://img.shields.io/pypi/pyversions/trishul-snmp?style=flat&color=2563EB)](https://pypi.org/project/trishul-snmp/)
[![CI](https://img.shields.io/github/actions/workflow/status/tosumitdhaka/trishul-snmp/ci.yml?branch=main&style=flat)](https://github.com/tosumitdhaka/trishul-snmp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/pypi/l/trishul-snmp?style=flat&color=16A34A)](LICENSE)
<br>
[![Monthly Downloads](https://img.shields.io/pypi/dm/trishul-snmp?style=flat&label=monthly%20downloads&color=0EA5E9)](https://pypistats.org/packages/trishul-snmp)
[![Total Downloads](https://img.shields.io/pepy/dt/trishul-snmp?style=flat&label=total%20downloads&color=0EA5E9)](https://pepy.tech/projects/trishul-snmp)
[![GitHub Stars](https://img.shields.io/github/stars/tosumitdhaka/trishul-snmp?style=flat&logo=github&color=F59E0B)](https://github.com/tosumitdhaka/trishul-snmp/stargazers)

**5.3×–9.2× faster** hot SNMPv2c API than `pysnmp` · **18,321 req/s** across 16 hosts on **1 UDP socket** (`SnmpClientPool`) · **17.0 ms** lazy import · **0** core runtime dependencies

[Quick Start](#quick-start) · [Rust Alternative](#need-native-rust-speed-trishul-snmp-rust) · [Benchmarks](#performance--benchmarks) · [Python API](docs/python-api.md) · [CLI Reference](docs/cli.md) · [Docs](docs/index.md)

<sub>Part of the <a href="https://www.trishul-dev.com">Trishul Ecosystem</a> · Live stats: <a href="https://pypistats.org/packages/trishul-snmp">PyPI Stats</a> · <a href="https://pepy.tech/projects/trishul-snmp">PePy</a></sub>

</div>

> [!TIP]
> **Want native Rust performance or `~1 ms` CLI cold starts?** Check out [**`trishul-snmp-rust`**](https://github.com/tosumitdhaka/trishul-snmp-rust) — our safe Rust implementation (`#![forbid(unsafe_code)]`) with a native crate/CLI (`157.6k req/s`) and GIL-releasing PyO3 Python bindings (`89.4k req/s`). See the [side-by-side comparison](#need-native-rust-speed-trishul-snmp-rust) below.

## Why `trishul-snmp`?

Most Python SNMP stacks force a trade-off between slow, heavy pure-Python abstractions (`pysnmp` + `pyasn1` + runtime MIB compilation) or brittle C bindings (`easysnmp` / Net-SNMP system libraries). `trishul-snmp` (`tsnmp`) gives you an in-tree BER/ASN.1 + SNMPv1/v2c/v3 async runtime with zero core dependencies and optional compiled-JSON MIB enrichment.

| Capability | `trishul-snmp` (`v0.7.2`) | `pysnmp` (`7.1.32`) | C Bindings (`easysnmp` / Net-SNMP) |
| :--- | :--- | :--- | :--- |
| **Core dependencies** | **None** (optional `cryptography>=40` for v3 priv) | `pyasn1`, `pysmi`, `cryptography` | System `libsnmp` + C compiler |
| **Async fleet polling** | **1 shared UDP socket** (`SnmpClientPool`, `O(1)` FDs) | Shared `SnmpEngine` (`pyasn1` overhead) | Sync / thread-pool only |
| **Hot v2c `GET` / `bulkwalk` (200 OIDs)** | **0.111 ms** / **2.384 ms** | 0.593 ms / 18.618 ms | Fast, but blocking |
| **16-host concurrent fleet** | **18,321 req/s** (**9.2× faster**) | 1,995 req/s | Requires threading |
| **Cold `import` / heap** | **17.0 ms** (`0.66 MiB`, PEP 562 lazy) | 92.9 ms (`10.16 MiB`) | Fast, platform-specific wheels |
| **Typing & static analysis** | **PEP 561 [`py.typed`](trishul_snmp/py.typed)**, `mypy --strict` clean | Partial | Minimal |
| **MIB enrichment** | Optional pre-compiled JSON (`trishul-smi`), lazy load | Runtime SMI compiler | System Net-SNMP MIB dirs |

## Installation

```bash
pip install trishul-snmp
```

For SNMPv3 privacy (`authPriv`) support — AES-128/192/256-CFB and 3DES-EDE encryption (`cryptography>=40`):

```bash
pip install "trishul-snmp[v3]"
```

The base package has **zero runtime dependencies** and covers SNMPv1, SNMPv2c, plus SNMPv3 `noAuthNoPriv` and `authNoPriv`. Install `[v3]` only for `authPriv` encryption.

For local development:

```bash
pip install -e ".[dev,v3]"
```

Requires Python `>=3.10` (`3.10`, `3.11`, `3.12`, `3.13`). Ships PEP 561 type markers ([`trishul_snmp/py.typed`](trishul_snmp/py.typed)).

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
    async with SnmpClientPool(timeout=1.5) as pool:
        results = await asyncio.gather(
            *(
                pool.get(host, "1.3.6.1.2.1.1.1.0", "1.3.6.1.2.1.1.3.0", community="public")
                for host in hosts
            )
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

### 4. Built-In Simulator (`V2cResponder`)

```python
import asyncio
from trishul_snmp import CounterRule, OctetStringValue, UptimeRule, V2cResponder


async def main() -> None:
    responder = V2cResponder(
        host="127.0.0.1",
        port=1161,
        communities=["public"],
        objects=[
            ("1.3.6.1.2.1.1.1.0", OctetStringValue(b"trishul-sim")),
            ("1.3.6.1.2.1.1.3.0", UptimeRule()),
            ("1.3.6.1.2.1.2.2.1.10.1", CounterRule(start=1000, increment=64)),
        ],
    )
    async with responder:
        await responder.serve_forever()


asyncio.run(main())
```

### 5. Built-In CLI (`tsnmp` / `trishul-snmp`)

Ships 11 subcommands: `translate`, `get`, `getnext`, `getbulk`, `walk`, `bulkwalk`, `trap`, `inform`, `listen`, `decode-notification`, and `version`.

```bash
# Bulk-walk a device with JSON output
tsnmp walk --host 10.0.0.10 --community public --json 1.3.6.1.2.1.1

# SNMPv3 GET reading secrets safely from files
tsnmp get --host 10.0.0.10 --snmp-version 3 --username monitor \
  --auth-protocol sha256 --auth-key-file /run/secrets/snmp_auth \
  --priv-protocol aes256 --priv-key-file /run/secrets/snmp_priv \
  1.3.6.1.2.1.1.3.0

# Stream incoming traps & informs as NDJSON
tsnmp listen --port 1162 --community-env SNMP_COMM --json
```

## Need Native Rust Speed? (`trishul-snmp-rust`)

Choose **`trishul-snmp`** when you want zero-dependency pure Python, native `asyncio`, SNMP `SET`, or the built-in `V2cResponder` simulator. Choose [**`trishul-snmp-rust`**](https://github.com/tosumitdhaka/trishul-snmp-rust) when you want maximum throughput, sub-millisecond CLI execution, or GIL-releasing multi-threaded Python polling backed by safe Rust.

| Dimension | `trishul-snmp` (Pure Python `v0.7.2`) | `trishul-snmp-rust` (Rust `v0.2.3` / PyPI `v0.2.1`) |
| :--- | :--- | :--- |
| **Install** | `pip install trishul-snmp` | `cargo add trishul-snmp` / `cargo install tsnmp` / `pip install trishul-snmp-rust` |
| **Runtime & safety** | Pure Python (`>=3.10`, `3.10–3.13`), **0** core deps | Native Rust (`#![forbid(unsafe_code)]`) + PyO3 Python bindings |
| **Throughput vs `pysnmp 7.1.32`** | **5.3×–9.2× faster** (18.3k req/s fleet) | **19×–77× faster** native Rust (**157.6k req/s**); **13×–49×** via PyO3 (**89.4k req/s**) |
| **CLI cold start** | `17.6–94.2 ms` (CPython startup) | **`~1 ms`** native binary |
| **Concurrency model** | Native `asyncio` (`V1Manager`, `V2cManager`, `V3Manager`, `SnmpClientPool`) | Sync GIL-releasing Python API (`V2cClient`, `V3Client`, `SharedPoller`) & async/sync Rust |
| **SNMP `SET`** | **Included** (`manager.set` / `pool.set`) | Planned for `v0.3.0` |
| **Built-in simulator** | **Included** (`V2cResponder` with dynamic simulation rules) | Read-only `SnmpResponder` (v1/v2c/v3; dynamic rules planned) |

**Explore `trishul-snmp-rust`:** [GitHub](https://github.com/tosumitdhaka/trishul-snmp-rust) · [crates.io](https://crates.io/crates/trishul-snmp) · [tsnmp CLI](https://crates.io/crates/tsnmp) · [docs.rs](https://docs.rs/trishul-snmp) · [PyPI (PyO3)](https://pypi.org/project/trishul-snmp-rust/)

## Performance & Benchmarks

Verified against `pysnmp 7.1.32` and Net-SNMP `5.9.3` on CPython 3.11 (separate-process UDP loopback responders, exact OID/value equivalence verified before timing, `lookupMib=False` for `pysnmp`):

| Workload | `trishul-snmp 0.7.2` | `pysnmp 7.1.32` | Speedup |
| :--- | ---: | ---: | ---: |
| Cold `import trishul_snmp` (PEP 562 lazy) | **16.96 ms** (`0.66 MiB` heap) | 92.92 ms (`10.16 MiB` heap) | **5.5×** |
| v2c `GET` 1 OID (hot / cold) | **0.111 ms** / **0.295 ms** | 0.593 ms / 50.321 ms | **5.3×** / **170.6×** |
| v2c `GET` 10 OIDs in 1 PDU (hot) | **0.219 ms** *(4,573 ops/s)* | 1.961 ms *(510 ops/s)* | **9.0×** |
| v2c `GET` 16 concurrent (`asyncio.gather`) | **0.925 ms** *(17,300 req/s)* | 7.948 ms *(2,013 req/s)* | **8.6×** |
| v2c **16-host fleet (`SnmpClientPool`, 1 sock)** | **0.873 ms** *(18,321 req/s)* | 8.022 ms *(1,995 req/s)* | **9.2×** |
| v2c `bulkwalk` 200 OIDs (`max_rep=25`) | **2.384 ms** *(419 walks/s)* | 18.618 ms *(54 walks/s)* | **7.8×** |
| v3 `authPriv` `GET` (cold / warm) | **3.304 ms** / **0.997 ms** | 62.063 ms / 1.921 ms | **18.8×** / **1.9×** |
| CLI `tsnmp bulkwalk` 200 OIDs | **94.22 ms** | 182.05 ms | **1.9×** |
| Lazy 50-module MIB load + 1st lookup | **18.76 ms** *(vs 60.52 ms eager)* | — | **3.2×** |

For full tables (including Net-SNMP C baselines, `p95` latencies, OS RSS / `tracemalloc` profiles, methodology, and where Net-SNMP/`pysnmp` win), see [Benchmarks](docs/benchmarks.md).

## Capabilities at a Glance

| Pillar | Included in `trishul-snmp` |
| :--- | :--- |
| **Managers & Pooling** | Async `V1Manager`, `V2cManager`, `V3Manager`, and shared-socket `SnmpClientPool` (`O(1)` FDs); `get`, `get_next`, `get_bulk`, `set`, `walk`/`iter_walk`, `bulkwalk`/`iter_bulkwalk`. |
| **SNMPv3 USM Security** | `noAuthNoPriv`, `authNoPriv` (HMAC-MD5, SHA-1, RFC 7860 SHA-224/256/384/512), `authPriv` (AES-128/192/256 Blumenthal `draft-blumenthal-aes-usm-04` / RFC 8963 & 3DES-EDE), RFC 3414 engine discovery, timeliness/replay protection, and epoch-based clock recovery. |
| **Notifications** | Outbound `V1Notifier`, `V2cNotifier`, `V3Notifier` (traps & informs); inbound `V2cNotificationListener`, `V3NotificationListener` (drop counters, rate-limited warnings, `on_error` hooks); offline strict decode & JSON-safe event serialization. |
| **Simulator & MIB Engine** | Read-only `V2cResponder` with dynamic `SimulationRule`s (`CounterRule`, `UptimeRule`, `RandomNumericRule`, `TimestampRule`) and bundle auto-population; arc-trie MIB lookup, RFC 2579 `DISPLAY-HINT`, `BITS`/enum rendering, lazy `load_bundle(..., lazy=True)`, and thin `tsnmp` / `trishul-snmp` CLI. |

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
- **[`trishul-snmp-rust`](https://github.com/tosumitdhaka/trishul-snmp-rust)** — Safe Rust SNMPv1/v2c/v3 crate, `~1 ms` CLI (`tsnmp`), and GIL-releasing PyO3 Python bindings (`trishul-snmp-rust`).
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

**Community:** [Contributing Guide](.github/CONTRIBUTING.md) · [Contributors](.github/CONTRIBUTORS.md) · [Funding](.github/FUNDING.md)

## Development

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
