# Ecosystem and Compatibility

`tsnmp` is the runtime package in the Trishul SNMP split.
`tsmi` is the optional compiler/enrichment producer.

This page is the canonical summary of how those two packages fit together,
what compatibility is expected today, and what the current producer/runtime
contract looks like.

---

## Roles

The intended split is deliberate:

- `tsnmp`
  Protocol runtime, transport, manager API, thin CLI, optional enrichment consumer
- `tsmi`
  MIB parser/compiler that produces compiled JSON artifacts

`tsnmp` is designed to work without importing `trishul-smi` at runtime.
Core manager operations must still work when no bundle is loaded and when only
numeric OIDs are used.

---

## Recorded end-to-end pairing

The documented end-to-end run tested these two published Python packages:

| Package | Version |
|---|---|
| `trishul-snmp` | `0.6.1` |
| `trishul-smi` | `0.5.2` |

This is historical evidence for that pair, not a claim that a newer compiler and the 0.7.4 checkout have passed the same full suite. The merged runtime still accepts the [compiled JSON contract](bundles.md) independently of the compiler package.

What that run established:

- the full ecosystem validation suite (`scripts/validate_ecosystem.py`:
  compile, bundle contract, runtime load, CLI translate, live agent,
  notification, responder) passed end-to-end
- `tsnmp` now enforces the documented consumer-side bundle policy at load
  time: `schema_version` at or below the supported maximum (`1.1`) is
  accepted, and anything newer is rejected with an actionable error rather
  than being interpreted as a supported format
- `trishul-smi 0.5.0` removed the pysnmp `.py` output format; `tsnmp` never
  consumed that format, so the removal has no runtime impact

What remains true of the consumer:

- `tsnmp` runtime operations work with no `tsmi` package present
- compiled JSON enrichment works when you explicitly load artifacts with `load_bundle(...)`
- a single compiled module JSON file is valid runtime input
- directory sidecars are optional for correctness
- in the recorded pair, both producer entry points could emit optional bundle sidecars

This is a compatibility window, not a forever-implicit promise for every future
JSON shape. Future JSON IR versioning is now handled through the explicit
`schema_version` load-time gate described above rather than by guesswork.

---

## Supported runtime inputs

Today `tsnmp` accepts:

- a single compiled module JSON file such as `IF-MIB.json`
- a directory of compiled module JSON files
- a directory of compiled module JSON files plus `manifest.json`
- a directory of compiled module JSON files plus `manifest.json` and `oid_index.json`

Important rule:

- module JSON is the atomic usable artifact
- `manifest.json` is optional bundle metadata
- `oid_index.json` is optional reverse-lookup acceleration

That means this is a valid and supported runtime flow:

```python
from trishul_snmp import load_bundle

bundle = load_bundle("./IF-MIB.json")
```

and so is this:

```python
from trishul_snmp import load_bundle

bundle = load_bundle("./compiled-mibs")
```

If dependency modules are missing, the expected failure mode is reduced
enrichment fidelity, not runtime breakage of core manager operations.

---

## Recommended user flows

### 1. Numeric-only runtime

Use `tsnmp` alone.

- no compiler required
- no bundle required
- numeric OIDs only

This is the lightest path and the default operational baseline.

### 2. Single-module enrichment

Compile one module and pass the resulting JSON file directly to `tsnmp`.

This is appropriate when you only care about a narrow subtree such as
`IF-MIB::ifTable`.

Example:

```python
from trishul_snmp import V2cManager, load_bundle

bundle = load_bundle("./IF-MIB.json")
```

### 3. Directory bundle enrichment

Compile a broader module set and load the directory.

This is the better fit when you want:

- broader symbolic translation coverage
- better cross-module display names
- better reverse OID lookup behavior at runtime

---

## What `tsnmp` does not do

To keep the boundary clear, `tsnmp` currently does not do any of the following:

- ingest raw MIB files directly
- ingest raw MIB directories directly
- import `trishul-smi` at runtime
- run compiler workflows internally
- promise broad best-effort support for arbitrary third-party JSON schemas

If non-`tsmi` JSON support becomes important later, it should land as an
explicit adapter contract or normalization layer, not as undocumented
best-effort ingestion.

---

## Checking another pairing

A new runtime or compiler version does not invalidate the older result, but it is a different pair. To validate one, pin the exact runtime distribution and compiler version, compile representative modules, then test translation, notifications and local responder/manager behavior. The [release checklist](release-checklist.md) gives the command and its prerequisites. A successful fixture lookup alone does not certify a compiler release or a vendor's full MIB collection.

For inputs and release-independent limits, see the [bundle contract](bundles.md) and [Python API](python-api.md#bundle-helpers).
