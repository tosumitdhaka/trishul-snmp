# Bundle Contract

`tsnmp` consumes compiled JSON artifacts only. It does not compile raw MIB files
and it does not import `trishul-smi` at runtime.

---

## Purpose

Bundles provide optional symbolic translation and display enrichment.

Core SNMP manager operations work without bundles. Bundles add:

- symbolic target resolution
- reverse OID lookup
- better display names
- better display values when metadata is available

---

## Supported inputs

`load_bundle(path)` accepts:

- a single compiled module JSON file such as `IF-MIB.json`
- a directory containing compiled module JSON files

A single module JSON file is a valid degenerate bundle.

---

## Atomic contract

| Artifact | Required | Role |
|---|---|---|
| Module JSON (`IF-MIB.json`) | yes | Source of truth for module, object, and type metadata |
| `manifest.json` | no | Optional inventory sidecar for deterministic directory discovery |
| `oid_index.json` | no | Optional reverse-OID lookup accelerator |

The runtime must work when only a single compiled module JSON file is provided.
Directory sidecars improve discovery or performance, but they do not define
correctness.

---

## Directory discovery rules

If `manifest.json` is present:

- its module inventory is used
- referenced module files must exist inside the bundle directory
- for lazy module-filtered iteration or search, a manifest that names each
  module lets the filter read at most one module file. In a legacy manifest
  that lists filenames without module names, the loader tries the filename
  stem first and may read other unnamed files to discover the requested name.
  A repeated match uses the already loaded record.

If `manifest.json` is absent:

- `tsnmp` scans `*.json` files in the directory
- `manifest.json` and `oid_index.json` are ignored as module candidates

If `oid_index.json` is present:

- it is validated and used as a lookup accelerator

If `oid_index.json` is absent:

- reverse lookup falls back to the loaded module records

### Duplicate OIDs and lazy lookup

Module records are authoritative. A producer can omit duplicate OIDs from the
index. If it includes one, it must name the canonical record: prefer an
`OBJECT-TYPE` or `NOTIFICATION-TYPE` over a structural node, then break ties by
module name and symbol name in lexicographic order. Qualified names still
resolve their own records.

With `load_bundle(path, lazy=True)`, an unindexed matching record, an invalid
index target, or a hint that names a structural node triggers a scan of
the remaining modules. A proper-prefix match on a table, row, or other
nonterminal also triggers a scan: a deeper duplicate may be absent from the
index. Indexed scalars, columns, and notifications can serve instance suffixes
without loading unrelated modules. This assumes there are no deeper records
beneath those terminal nodes; use eager mode for legacy bundles with
hand-authored descendants of terminals.

A stale entry that names a real, top-ranked record can still omit a
lexicographically earlier alias in an unread module. A single index entry
cannot reveal that omission. Use `load_bundle(path)` (eager mode) for a
definitive lookup if the index may be out of date.

---

## Validation

On load, `tsnmp` validates:

- top-level module JSON shape
- required fields such as `module` and `generated_by`
- object/type collections
- OID shape
- optional sidecar structure when present
- `schema_version` on module payloads and `manifest.json`

`schema_version` is validated against the supported maximum (`1.1`): artifacts
at or below it load normally, while anything newer is rejected with an
actionable error identifying it as coming from a newer, incompatible producer.

Malformed artifacts raise `BundleValidationError`.

---

## Missing dependency modules

Bundles can still load even if referenced dependency modules are missing.

Effect:

- core SNMP operations still work
- translation may still work for local symbols
- enrichment fidelity may be reduced for imported types or cross-module metadata

This is deliberate. Missing compiled dependencies should not break the runtime
core when the caller intentionally loads a narrow subset such as `IF-MIB.json`.

---

## Relationship with `tsmi`

The split is intentional:

- `tsnmp`
  Runtime, transport, manager API, CLI, optional enrichment consumer
- `tsmi`
  Parser/compiler that produces compiled JSON artifacts

`tsnmp` consumes JSON artifacts only. It does not import or invoke `trishul-smi`
at runtime.

---

## Current compatibility window

`tsnmp` accepts bundle artifacts at or below `schema_version` `1.1`; module
payloads and `manifest.json` declaring a newer version are rejected at load
with an actionable error.

Still intentionally limited:

- no raw MIB ingestion
- no public compiler integration
- no public generic third-party JSON normalization layer
- no promise of broad schema compatibility beyond the supported contract window

If support for non-`tsmi` JSON schemas adds clear runtime value later, it should
land as an explicit adapter contract rather than ambiguous best-effort ingestion.

---

## Examples

Single module JSON:

```python
from trishul_snmp import load_bundle

bundle = load_bundle("./IF-MIB.json")
```

Directory bundle:

```python
from trishul_snmp import load_bundle

bundle = load_bundle("./mibs-json")
```

---

## Notes for bundle producers

- Each module JSON should be independently loadable.
- Sidecars should remain additive rather than required for correctness.
- Future schema/version fields should be additive and machine-readable.
