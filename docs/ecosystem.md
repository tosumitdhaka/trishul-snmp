# Ecosystem and Compatibility

This guide identifies the producer/runtime boundary and the **tested version
pairings**. For accepted artifacts, schema and loader behavior, see the
[Bundle Contract](bundles.md).

## Roles

- [`trishul-snmp`](https://github.com/tosumitdhaka/trishul-snmp) (`tsnmp`): Python SNMP runtime; polling, notifications, simulator and thin CLI.
- [`trishul-smi`](https://github.com/tosumitdhaka/trishul-smi) (`tsmi`): standalone MIB parser/compiler producing JSON for optional symbolic enrichment.

Numeric runtime use has no compiler dependency. Compile raw MIBs separately
when you need named targets or rendered metadata. For compiler-specific usage,
see the [producer’s Python guide](https://github.com/tosumitdhaka/trishul-smi/blob/v0.6.1/docs/python-api.md#basic-usage).

## Recorded end-to-end pairing

Historical release notes record these validations:

| Runtime | Compiler | Recorded evidence |
|---|---|---|
| [0.6.2](CHANGELOG.md#062--2026-09-29) | 0.5.2 | Ecosystem validated; live-agent matrix reported green |
| [0.6.1](CHANGELOG.md#061--2026-09-28) | 0.5.2 | 13/13 validation steps passed |
| [0.5.2](CHANGELOG.md#052--2026-09-28) | 0.5.2 | 13/13 validation steps passed |
| [0.4.3](CHANGELOG.md#043--2026-09-24) | 0.5.0 | End-to-end ecosystem validation passed |

These are records for the named releases, not a claim that a newer compiler and the 0.7.4 checkout have passed the same full suite. The merged runtime still accepts the [compiled JSON contract](bundles.md) independently of the compiler package.

What the recorded 0.6.1 / 0.5.2 pairing established:

- the full ecosystem validation suite (`scripts/validate_ecosystem.py`:
  compile, bundle contract, runtime load, CLI translate, live agent,
  notification, responder) passed end-to-end
- `tsnmp` now enforces the documented consumer-side bundle policy at load
  time: `schema_version` at or below the supported maximum (`1.1`) is
  accepted, and anything newer is rejected with an actionable error rather
  than being interpreted as a supported format
- `trishul-smi 0.5.0` removed the pysnmp `.py` output format; `tsnmp` never
  consumed that format, so the removal has no runtime impact

The recorded compiler CLI and Python API could both emit standalone module JSON and optional sidecars. The runtime's schema gate is described by the [bundle contract](bundles.md#current-compatibility-window), not by a promise that every compiler version has been tested.

## Supported runtime inputs

The [bundle contract](bundles.md#supported-inputs) owns the exact file/directory
formats; see its [atomic artifact rules](bundles.md#atomic-contract) and
[missing dependency behavior](bundles.md#missing-dependency-modules).

## Recommended user flows

### 1. Numeric-only runtime

Install just the runtime and follow the [first numeric GET](getting-started.md#first-numeric-get).

### 2. Single-module enrichment

Compile a module using the external compiler, then use the
[first symbolic GET](getting-started.md#first-symbolic-get).

### 3. Directory bundle enrichment

For broader cross-module names, lookup and rendering metadata, use the
[directory bundle examples](bundles.md#examples).

## What `tsnmp` does not do

Compiler workflows, raw MIB ingestion and arbitrary third-party schemas are
outside the consumer contract. See [scope limits](bundles.md#current-compatibility-window).

## Checking another pairing

A new runtime or compiler version does not invalidate the older result, but it is a different pair. To validate one, pin the exact runtime distribution and compiler version, compile representative modules, then test translation, notifications and local responder/manager behavior. The [release checklist](release-checklist.md) gives the command and its prerequisites. A successful fixture lookup alone does not certify a compiler release or a vendor's full MIB collection.

For inputs and release-independent limits, see the [bundle contract](bundles.md) and [Python API](python-api.md#bundle-helpers).
