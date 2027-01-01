<div align="center">

# trishul-snmp

**Fast, async-first, zero-dependency Python SNMPv1/v2c/v3 runtime, fleet poller, and simulator.**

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

[Historical v0.7.2 benchmarks](#performance--benchmarks): **4.4×–6.3× faster** hot SNMPv2c API than `pysnmp` · **1.3×–4.9× faster** than pre-sprint `v0.6.2` · **18.9 ms** lazy import (0.66 MiB heap) · **0** core dependencies

[Why trishul-snmp](#why-trishul-snmp) · [Quick Start](#quick-start) · [Benchmarks](#performance--benchmarks) · [Capabilities](#capabilities-at-a-glance) · [Rust / PyO3 Alternative](#need-gil-releasing-pyo3-or-native-rust-trishul-snmp-rust) · [Docs](#documentation)

<sub>Part of the <a href="https://www.trishul-dev.com">Trishul Ecosystem</a> · Live stats: <a href="https://pypistats.org/packages/trishul-snmp">PyPI Stats</a> · <a href="https://pepy.tech/projects/trishul-snmp">PePy</a></sub>

</div>

<p align="center">
  <img src="docs/media/trishul-snmp-python-port-traffic.gif" alt="Python SNMP demo: identify a simulated switch, read its port counters twice, and find the busiest port." width="896">
</p>

<p align="center">
  <a href="docs/media/trishul-snmp-python-local-lab.mp4?raw=true">Download the full Python SNMP demo (MP4, 60 seconds)</a>
</p>

## Python SNMP library quickstart

Use `trishul-snmp` to poll devices asynchronously or handle traps and informs. In a Python 3.10+ virtual environment:

```sh
python -m pip install --upgrade pip
python -m pip install trishul-snmp==0.7.3
trishul-snmp version
```

Expected for this published version: `0.7.3`. To test the [unreleased 0.7.4 changes](docs/CHANGELOG.md) instead, run `python -m pip install .` from this checkout and confirm `trishul-snmp version` prints `0.7.4`.

Then [try a localhost GET](#quick-start) with the read-only SNMPv2c simulator. No device or MIB file is needed.

Numeric OIDs work without a MIB. For named OIDs, [compile a raw MIB to JSON with `trishul-smi`](https://github.com/tosumitdhaka/trishul-smi/blob/v0.6.1/docs/python-api.md#basic-usage).

`trishul-snmp` is the pure-Python package. The [Rust-backed Python extension](https://pypi.org/project/trishul-snmp-rust/) and [native Rust crate and `tsnmp` CLI](https://github.com/tosumitdhaka/trishul-snmp-rust) are separate distributions.

> [!TIP]
> **Need GIL-releasing Python bindings or a standalone Rust CLI?** Check out [**`trishul-snmp-rust`**](https://github.com/tosumitdhaka/trishul-snmp-rust) — offering **PyO3 Python bindings** (`pip install trishul-snmp-rust`) for multi-threaded Python polling alongside a safe Rust crate and native `tsnmp` CLI (`#![forbid(unsafe_code)]`). See the [side-by-side comparison](#need-gil-releasing-pyo3-or-native-rust-trishul-snmp-rust) below.

## Why `trishul-snmp`?

Most Python SNMP stacks force a trade-off between slow, heavy pure-Python abstractions (`pysnmp` + `pyasn1` + runtime MIB compilation) or brittle C bindings (`easysnmp` / Net-SNMP system libraries). `trishul-snmp` delivers an in-tree BER/ASN.1 + SNMPv1/v2c/v3 `asyncio` runtime with zero core dependencies, a shared-socket fleet poller (`SnmpClientPool`), outbound/inbound notifications, a built-in read-only SNMPv2c simulator (`V2cResponder`), and optional compiled-JSON MIB enrichment.

The standalone Python managers and `SnmpClientPool` support reads and `set()` for SNMPv1, v2c and v3. The CLI has no SET command. The built-in simulator is **read-only and SNMPv2c only**.

| Capability | `trishul-snmp` (`v0.7.2`) | `pysnmp` (`7.1.32`) | C Bindings (`easysnmp` / Net-SNMP) |
| :--- | :--- | :--- | :--- |
| **Core dependencies** | **None** (optional `cryptography>=40` for v3 `authPriv`) | `pyasn1`, `pysmi`, `cryptography` | System `libsnmp` + C compiler |
| **Async fleet polling** | **1 shared IPv4 socket**, plus 1 for IPv6 if needed (`SnmpClientPool`) | Shared `SnmpEngine` (`pyasn1` overhead) | Sync / thread-pool only |
| **Hot v2c `GET` / `bulkwalk` (200 OIDs)** | **0.14 ms** / **2.81 ms** | 0.60 ms / 17.6 ms | Fast, but blocking |
| **16 loopback endpoints ([historical](docs/benchmarks.md#historical-fleet-comparisons))** | **8,144 req/s** (**4.6× faster**) | 1,783 req/s | Requires threading |
| **Cold `import` / heap** | **18.9 ms** (0.66 MiB, PEP 562 lazy) | 191.2 ms (18.3 MiB) | Fast, platform-specific wheels |
| **Typing & static analysis** | **PEP 561 [`py.typed`](trishul_snmp/py.typed)**, `mypy --strict` clean | Partial | Minimal |
| **MIB enrichment** | Optional pre-compiled JSON (`trishul-smi`), lazy load | Runtime SMI compiler | System Net-SNMP MIB dirs |

## Installation

Requires Python `>=3.10` (CI tests `3.10`, `3.11`, `3.12`, `3.13`). Ships PEP 561 type markers ([`trishul_snmp/py.typed`](trishul_snmp/py.typed)).

```bash
python -m pip install trishul-snmp
trishul-snmp version
```

The base package has **zero runtime dependencies** and supports SNMPv1, SNMPv2c, plus SNMPv3 `noAuthNoPriv` and `authNoPriv`. For encrypted SNMPv3 traffic (`authPriv` — AES-128/192/256-CFB and 3DES-EDE), install the `v3` extra (`cryptography>=40`):

```bash
python -m pip install "trishul-snmp[v3]"
```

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

### 2. Fleet Polling with Shared Sockets (`SnmpClientPool`)

The pool opens one IPv4 UDP socket and adds one IPv6 socket on the first IPv6 target. Devices share the socket for their address family; adding devices does not add sockets:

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

### 3. SNMPv3 USM (`authPriv`) & Lazy Compiled-JSON MIB Enrichment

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

### 4. Dynamic Agent Simulator (`V2cResponder`)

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

Ships 11 subcommands: `translate`, `get`, `getnext`, `getbulk`, `walk`, `bulkwalk`, `trap`, `inform`, `listen`, `decode-notification`, and `version`. Use `trishul-snmp` if you also have the Rust `tsnmp` binary on your `PATH`.

```bash
# Bulk-walk a device with JSON output
trishul-snmp bulkwalk --host 10.0.0.10 --community public --json 1.3.6.1.2.1.1

# SNMPv3 GET reading secrets safely from files
trishul-snmp get --host 10.0.0.10 --snmp-version 3 --username monitor \
  --auth-protocol sha256 --auth-key-file /run/secrets/snmp_auth \
  --priv-protocol aes256 --priv-key-file /run/secrets/snmp_priv \
  1.3.6.1.2.1.1.3.0

# Stream incoming traps & informs as NDJSON
trishul-snmp listen --port 1162 --community-env SNMP_COMM --json
```

## Performance & Benchmarks

The [corrected 0.7.4 comparison](docs/benchmarks-0.7.4-corrected.md) used installed wheels for 0.7.2, 0.7.3 and the unreleased candidate. On the same host, with client and responder CPUs swapped between runs:

- Building the same 476-byte capped GETBULK reply took **59% less median wall time than 0.7.3** in both runs. Replies that already fit showed no consistent improvement.
- The corrected full study found a 64-endpoint warm-pool batch took **35.9% and 29.8% longer than 0.7.2** across the two placements. A separate [January 1 post-merge retest](docs/benchmarks-pool64-merged.md) found **6.6% and 9.6% longer**, and 1.1% and 4.9% less time than 0.7.3. These are paired wall medians for the entire loopback batch. The direction versus 0.7.2 recurred; the size and tail latency did not transfer reliably between runs.
- A filtered MIB hit read one of ten files. To verify a qualified miss or an unindexed scalar instance, the candidate read all ten; repeating the lookup read no more files.

### Historical cross-library comparison

Apples-to-apples Python comparison across **pre-sprint `trishul-snmp v0.6.2`** (`2026-09-29`), **`trishul-snmp v0.7.2`**, and **`pysnmp 7.1.32`** on the same host (`CPython 3.11.2`, `Linux 6.12.105+` `x86_64`, Intel Xeon 6985P-C 2 vCPUs). Each implementation ran in an isolated subprocess against the same separate-process 16-port UDP loopback responder (`127.0.0.1`, 1,000 OIDs), verifying exact OID/value equivalence before timing (`lookupMib=False` and reused `SnmpEngine` for `pysnmp`). The 16-endpoint pool test uses **16 loopback ports** to isolate client/codec overhead rather than network latency.

| Workload | v0.6.2 (Pre-Sprint) | v0.7.2 (measured) | pysnmp 7.1.32 | vs v0.6.2 | vs pysnmp |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Cold `import` (median latency) | 86.8 ms | **18.9 ms** | 191.2 ms | **4.6×** | **10.1×** |
| SNMPv2c GET (1 OID, hot) | 0.18 ms | **0.14 ms** | 0.60 ms | **1.3×** | **4.4×** |
| SNMPv2c GET (10 OIDs / PDU, hot) | 0.39 ms | **0.24 ms** | 1.24 ms | **1.6×** | **5.1×** |
| SNMPv2c GET (16 concurrent) | 6.65 ms | **2.00 ms** | 8.73 ms | **3.3×** | **4.4×** |
| Historical 16-endpoint pool (`SnmpClientPool`, 1 socket) | — | **1.97 ms** | 8.98 ms | New | **4.6×** |
| SNMPv2c `bulkwalk` (200 OIDs, hot) | 8.48 ms | **2.81 ms** | 17.6 ms | **3.0×** | **6.3×** |

The **4.6× fleet speedup** in this table and the **9.19×** in [Benchmarks](docs/benchmarks.md#historical-fleet-comparisons) come from separate historical runs. The checked-in scripts do not reproduce either paired 16-host comparison.

*Notes:* Peak `tracemalloc` heap on cold import is **0.66 MiB** in `v0.7.2` vs 7.57 MiB in `v0.6.2` (11.5× lower) and 18.31 MiB in `pysnmp` (27.7× lower). Measured `v0.7.2` throughputs: 7,282 ops/s (1-OID GET), 4,145 ops/s (10-OID GET), 7,987 req/s (16 concurrent `asyncio.gather`), 8,144 req/s (16-endpoint `SnmpClientPool`), and 356 walks/s (`bulkwalk`, `max_rep=25`).

**In-tree BER wire codec hot paths (`v0.6.2` pre-sprint vs `v0.7.2`, CPython `3.11.2`, Intel Xeon 6985P-C):**

| Wire Codec Hot Path | v0.6.2 (Pre-Sprint) | v0.7.2 (measured) | v0.7.2 Throughput | Speedup |
| :--- | ---: | ---: | ---: | ---: |
| SNMPv2c BER encode (1 varbind) | 11.0 µs | **2.66 µs** | 375.6k ops/s | **4.1×** |
| SNMPv2c BER decode (1 varbind) | 9.13 µs | **5.30 µs** | 188.8k ops/s | **1.7×** |
| SNMPv2c BER encode (20 varbinds) | 109.5 µs | **22.4 µs** | 44.6k ops/s | **4.9×** |
| SNMPv2c BER decode (20 varbinds) | 87.3 µs | **37.0 µs** | 27.0k ops/s | **2.4×** |

For extended baselines (including SNMPv3 `authPriv`, CLI comparisons against Net-SNMP `5.9.3` C tools, `p95` latencies, OS RSS profiles, and where Net-SNMP or `pysnmp` win), see [Benchmarks](docs/benchmarks.md).

## Capabilities at a Glance

| Pillar | Included in `trishul-snmp` |
| :--- | :--- |
| **Managers & Pooling** | Async `V1Manager`, `V2cManager`, `V3Manager`, and shared-socket `SnmpClientPool` (`O(1)` FDs); `get`, `get_next`, `get_bulk`, `set`, `walk`/`iter_walk`, `bulkwalk`/`iter_bulkwalk`. |
| **SNMPv3 USM Security** | `noAuthNoPriv`, `authNoPriv` (HMAC-MD5, SHA-1, RFC 7860 SHA-224/256/384/512), `authPriv` (AES-128 RFC 3826, AES-192/256 Blumenthal `draft-blumenthal-aes-usm-04`, 3DES-EDE), RFC 3414 engine discovery, timeliness/replay protection, and epoch-based clock recovery. |
| **Notifications** | SNMPv1 traps (`V1Notifier`); SNMPv2c/v3 traps and acknowledged informs (`V2cNotifier`, `V3Notifier`); community listener for v1 traps and v2c notifications, or single-user USM listener for v3 (drop counters, rate-limited warnings, `on_error` hooks); offline strict decode (`decode_notification`) & JSON-safe event serialization. |
| **Simulator & MIB Engine** | Read-only `V2cResponder` with dynamic `SimulationRule`s (`CounterRule`, `UptimeRule`, `RandomNumericRule`, `TimestampRule`) and bundle auto-population; arc-trie MIB lookup, RFC 2579 `DISPLAY-HINT`, `BITS`/enum rendering, lazy `load_bundle(..., lazy=True)`, and thin `tsnmp` / `trishul-snmp` CLI. |

## Need GIL-Releasing PyO3 or Native Rust? (`trishul-snmp-rust`)

Choose **`trishul-snmp`** when you want zero-dependency pure Python, native `asyncio`, SNMP `SET`, or the dynamic `V2cResponder` simulator. Choose [**`trishul-snmp-rust`**](https://github.com/tosumitdhaka/trishul-snmp-rust) when you want **GIL-releasing PyO3 Python bindings** (`pip install trishul-snmp-rust`) for multi-threaded Python polling, or a standalone Rust crate / `~1 ms` native CLI.

*In Python, `trishul-snmp` and `trishul-snmp-rust` are compared strictly through their Python APIs (`trishul-snmp` pure Python vs. `trishul-snmp-rust` PyO3 bindings vs. `pysnmp`), not raw native Rust against Python:*

| Dimension | `trishul-snmp` (Pure Python `v0.7.2`) | `trishul-snmp-rust` PyO3 Bindings (`PyPI v0.2.1`) |
| :--- | :--- | :--- |
| **Python install** | `pip install trishul-snmp` | `pip install trishul-snmp-rust` *(also ships Rust crate `v0.2.3` & `tsnmp` CLI)* |
| **Runtime & safety** | Pure Python (3.10–3.13), **0** core deps | Pre-built PyO3 wheel backed by safe Rust (`#![forbid(unsafe_code)]`) |
| **Python throughput vs `pysnmp 7.1.32`** | **4.4×–6.3× faster** hot v2c (`asyncio`) | **13×–49× faster** via PyO3 bindings (89.4k req/s GIL-releasing) |
| **Python concurrency model** | Native `asyncio` (`V1Manager`, `V2cManager`, `V3Manager`, `SnmpClientPool`) | Sync GIL-releasing Python API (`V2cClient`, `V3Client`, `SharedPoller`) |
| **SNMP `SET`** | **Included** (`manager.set` / `pool.set`) | Planned for `v0.3.0` |
| **Built-in simulator** | **Included** (`V2cResponder` with dynamic simulation rules) | Read-only `SnmpResponder` (v1/v2c/v3; dynamic rules planned) |

**Explore `trishul-snmp-rust`:** [GitHub](https://github.com/tosumitdhaka/trishul-snmp-rust) · [PyPI (PyO3)](https://pypi.org/project/trishul-snmp-rust/) · [crates.io](https://crates.io/crates/trishul-snmp) · [tsnmp CLI](https://crates.io/crates/tsnmp) · [docs.rs](https://docs.rs/trishul-snmp)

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
- **[`trishul-snmp-suite`](https://github.com/tosumitdhaka/trishul-snmp-suite)** — Self-hosted Docker/FastAPI SNMP & MIB workbench.

For the canonical `tsnmp`/`tsmi` split, tested version pairing, and bundle contract, see [Ecosystem and Compatibility](docs/ecosystem.md).

<details>
<summary><strong>Scope & Deliberately Deferred Features</strong></summary>

**Supported scope:**
- Manager read + `set()` operations, notification send/listen/decode, and narrow read-only SNMPv2c responder/simulator support.
- SNMPv1 (community), SNMPv2c, and SNMPv3 USM (`noAuthNoPriv`, `authNoPriv` HMAC-MD5/SHA-1/SHA-2, `authPriv` AES-128/192/256 & 3DES-EDE).
- Async-first Python API first, thin CLI second (`tsnmp` / `trishul-snmp`), PEP 561 typed (`py.typed`).
- Optional compiled-JSON enrichment via `tsmi` artifacts with no runtime dependency on `trishul-smi`.

**Deliberately deferred:**
- Raw MIB file or raw MIB directory ingestion / compiler workflows inside `tsnmp`.
- `pysnmp` API compatibility shims and direct runtime dependency on `trishul-smi`.
- Sync wrapper (use [`trishul-snmp-rust`](https://github.com/tosumitdhaka/trishul-snmp-rust) PyO3 bindings for sync GIL-releasing polling), full agent framework, and writable responder support.
- Single-DES privacy (`PrivProtocol.DES` is recognized but unsupported).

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
| [Troubleshooting](docs/troubleshooting.md) | Distinguish timeouts, agent errors, missing symbols, and notification drops |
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

**Community:** [Trishul Ecosystem](https://www.trishul-dev.com) · [Contributing Guide](.github/CONTRIBUTING.md) · [Contributors](.github/CONTRIBUTORS.md) · [Funding](.github/FUNDING.md)

## Development

```bash
python -m pip install -e ".[dev,v3]"
python -m pytest -q
python -m ruff check trishul_snmp tests scripts
python -m ruff format --check trishul_snmp tests scripts
python -m mypy trishul_snmp scripts
```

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
