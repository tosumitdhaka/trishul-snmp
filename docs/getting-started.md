# Getting Started

`tsnmp` is a package-first SNMP runtime. Start with numeric OIDs and no bundle;
add compiled JSON only when you need symbolic resolution or better display metadata.
The CLI installs as both `tsnmp` and `trishul-snmp` console scripts (same command
surface); usage output reflects whichever name was invoked.

---

## Install

```bash
pip install trishul-snmp
```

For SNMPv3 privacy/authPriv support (AES-128/192/256-CFB and 3DES-EDE encryption), install the `[v3]` extra:

```bash
pip install "trishul-snmp[v3]"
```

The base package always imports correctly without `[v3]` and covers SNMPv1,
SNMPv2c, plus SNMPv3 `noAuthNoPriv` and `authNoPriv`. Install `[v3]` only for
privacy/authPriv flows.

For a development install and quality checks, follow [Contributing](contributing.md#setup).

Requires Python `>=3.10`. Full Linux tests cover CPython 3.10–3.15. On CPython 3.12, 3.14 and 3.15, CI also runs Linux Net-SNMP integration and wheel/sdist installation checks, and targeted Windows junction/UDP tests. The Windows checks are not a full test matrix. See [CI coverage](contributing.md#ci).

To install a source checkout instead of the package from PyPI, run `python -m pip install .` at the repository root and check `python -m trishul_snmp version`. No compiler is required for a numeric GET.

---

## Scope

Use the Python managers or pool for device requests (including SET), notifiers/listeners for traps and informs (v1 has traps only), and the v2c read-only responder for simulation. The CLI covers reads, notifications and offline translation/decode, not SET. Raw MIB input is not supported; compile it separately.

See [operations and types](python-api.md), [configuration](configuration.md), and [supported bundle inputs](bundles.md).

## First request with no equipment

Start with the [copy-and-run localhost demo](../README.md#1-zero-setup-local-loopback-demo-copy--run). It starts a read-only simulated SNMPv2c agent on an OS-assigned port, reads `sysDescr.0`, prints `trishul-sim`, and closes both endpoints. No MIB bundle, community configuration on a device, or privileged port is needed. The remote examples below assume you supply an agent you manage and its credentials.

## First numeric GET

This works with no bundle loaded.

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

---

## Fleet polling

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

## First SNMPv1 request

SNMPv1 is community-based like SNMPv2c. `V1Manager` wraps requests as SNMPv1
messages; SNMPv1 has no GETBULK, so `get_bulk`/`bulkwalk` downgrade to GETNEXT
loops.

```python
import asyncio

from trishul_snmp import V1Manager


async def main() -> None:
    async with V1Manager(host="10.0.0.10", community="public") as manager:
        response = await manager.get("1.3.6.1.2.1.1.3.0")
        for varbind in response.varbinds:
            print(varbind.oid_str, varbind.value_type, varbind.display_value)


asyncio.run(main())
```

---

## First SNMPv3 GET

This authNoPriv example works with the base package. Install
`pip install "trishul-snmp[v3]"` only if you also need SNMPv3 privacy (authPriv).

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

`V3Manager.open()` runs engine discovery automatically before the first request.

---

## SNMPv3 with privacy and symbolic OIDs

Install the `[v3]` extra and supply a valid compiled bundle plus credentials for an agent you manage. The example uses demand loading for a bundle with both sidecars; see the [bundle contract](bundles.md).

```python
import asyncio
from trishul_snmp import AuthProtocol, PrivProtocol, UsmUser, V3Manager, load_bundle

bundle = load_bundle("./bundles/", lazy=True)  # demand-loads when both manifest and oid_index exist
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

## First symbolic GET

If you already have compiled JSON artifacts, load them and use symbolic names.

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

---

## First walk

```python
import asyncio

from trishul_snmp import V2cManager, load_bundle

bundle = load_bundle("./mibs-json")


async def main() -> None:
    async with V2cManager(
        host="10.0.0.10",
        community="public",
        bundle=bundle,
    ) as manager:
        rows = await manager.walk("IF-MIB::ifTable")
        for row in rows:
            print(row.display_name, "=", row.display_value)


asyncio.run(main())
```

---

## First SNMPv2c trap send

```python
import asyncio

from trishul_snmp import IntegerValue, V2cNotifier, load_bundle

bundle = load_bundle("./mibs-json")


async def main() -> None:
    async with V2cNotifier(
        host="10.0.0.20",
        community="public",
        bundle=bundle,
    ) as notifier:
        await notifier.send_trap(
            "IF-MIB::linkDown",
            varbinds=[("IF-MIB::ifIndex.7", IntegerValue(7))],
            uptime=123,
        )


asyncio.run(main())
```

---

## First SNMPv3 inform send

This authNoPriv example works with the base package. Install
`pip install "trishul-snmp[v3]"` only if you also need SNMPv3 privacy (authPriv).

```python
import asyncio

from trishul_snmp import AuthProtocol, IntegerValue, UsmUser, V3Notifier, load_bundle

bundle = load_bundle("./mibs-json")
user = UsmUser(
    username="notify",
    auth_protocol=AuthProtocol.SHA256,
    auth_key=b"authpass123",
)


async def main() -> None:
    async with V3Notifier(
        host="10.0.0.20",
        user=user,
        bundle=bundle,
    ) as notifier:
        response = await notifier.send_inform(
            "IF-MIB::linkDown",
            varbinds=[("IF-MIB::ifIndex.7", IntegerValue(7))],
            uptime=123,
        )
        print(response.error_status)


asyncio.run(main())
```

For SNMPv3 traps, supply explicit sender-authoritative engine state:

```python
import asyncio

from trishul_snmp import (
    IntegerValue,
    UsmLocalEngine,
    UsmUser,
    V3Notifier,
    load_bundle,
)

bundle = load_bundle("./mibs-json")
user = UsmUser(username="notify")
local_engine = UsmLocalEngine(
    engine_id=bytes.fromhex("8000010203"),
    engine_boots=7,
    engine_time=99,
)


async def main() -> None:
    async with V3Notifier(
        host="10.0.0.20",
        user=user,
        bundle=bundle,
        local_engine=local_engine,
    ) as notifier:
        await notifier.send_trap(
            "IF-MIB::linkDown",
            varbinds=[("IF-MIB::ifIndex.7", IntegerValue(7))],
            uptime=123,
        )


asyncio.run(main())
```

`V3Notifier` needs peer engine state for informs. The inform-only example discovers it
on opening; a trap-capable notifier defers the peer lookup until an inform needs it.
Traps use the sender's explicit `UsmLocalEngine` and do not need peer discovery.
For a local inform test, start the listener receive loop before opening the notifier.
See [notifier lifecycle](python-api.md#v3notifier).

---

## First read-only responder

Run this local simulator in its own terminal; it seeds fixed data and dynamic counters, and waits for SNMPv2c GET/GETNEXT/GETBULK requests. Stop it with Ctrl-C. It does not allow remote writes.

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

In another terminal, read the simulator using the Python CLI:

```bash
trishul-snmp get --host 127.0.0.1 --port 1161 --community public 1.3.6.1.2.1.1.1.0
trishul-snmp bulkwalk --host 127.0.0.1 --port 1161 --community public --json 1.3.6.1.2.1.1
```

For symbolic object registration with a bundle, see the [responder API](python-api.md#v2cresponder). For other sources and rule options, see [simulation rules](python-api.md#simulation-rules).

---

## Command-line examples

The [CLI reference](cli.md) documents every subcommand, accepted options and exit codes. The Python console aliases are `tsnmp` and `trishul-snmp`; the latter avoids the Rust CLI name collision.

```bash
# Inspect commands without a device
trishul-snmp --help
trishul-snmp get --help
```

The following examples require a configured agent or notification sender:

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

---

## Offline translation

No SNMP traffic is involved here.

```python
from trishul_snmp import load_bundle

bundle = load_bundle("./mibs-json")

print(bundle.translate("IF-MIB::ifDescr.7"))
print(bundle.translate("1.3.6.1.2.1.2.2.1.2.7"))
```

---

## End-to-end flows

For wiring these examples into an application:

- [Numeric and symbolic GET](architecture.md#4-end-to-end-call-flows): target translation, UDP dispatch and result enrichment.
- [Walks](architecture.md#43-walk--bulkwalk): bulk vs. next traversal and termination.
- [Notification send and receive](architecture.md#45-outbound-trapinform-send): discovery, datagram handling and acknowledgment.
- [Offline notification decode](architecture.md#47-offline-trapinform-decode) and [read-only responder flow](architecture.md#48-read-only-responder-flow).

For exact call signatures and results rather than implementation internals, use the [Python API](python-api.md).

## Where Next

- [Troubleshooting](troubleshooting.md) — narrow down an unexpected result before changing settings
- [Python API](python-api.md) — primary package surface for manager, notifier, listener, responder, and bundle usage
- [CLI Reference](cli.md) — thin wrapper for smoke testing, notifications, and offline decode
- [Ecosystem and Compatibility](ecosystem.md) — `tsnmp`/`tsmi` split and recorded tested pairings
- [Architecture](architecture.md) — package layering and end-to-end runtime call flows
- [Bundle Contract](bundles.md) — compiled JSON expectations, sidecars, and validation rules
