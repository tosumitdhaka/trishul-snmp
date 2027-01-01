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

Modules must identify `generated_by` as `trishul-smi` and contain a nonempty `module` name; a filename or a schema number alone does not establish the expected shape. A missing `schema_version` is allowed for legacy artifacts; if present, it must be a dotted numeric string no newer than `1.1`. Do not rename raw ASN.1 files or relabel unrelated JSON as compiler output.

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
- lazy searches, filtered iteration, qualified names and type imports use the
  same discovery rules. An accurate name directs the reader to one file.
  The reader first tries the name hint (a filename stem for a legacy unnamed
  entry), then searches pending unnamed files. If necessary, it checks unread
  named files in manifest order until it finds the actual module. This also
  finds type-only modules that have no OID index entries.
- a cold lookup for an absent module can read every file because a label may
  be stale or omit the actual name of a module. A missing local symbol in an
  already loaded module costs no extra reads.
  Repeating a resolved lookup or an exhaustive miss needs no further file I/O.
  If a read fails, fix the file and retry on the same bundle. The failed file
  stays pending and a failed type import leaves the enum cache unpopulated.
  Issue #51 remains open for cold negative lookups: the sidecars do not attest
  to a complete catalog of actual module names. See the
  [complete-catalog analysis](benchmarks/trishul-snmp-0.7.4/studies/lazy-mib-trie.md).

If `manifest.json` is absent:

- `tsnmp` scans `*.json` files in the directory
- `manifest.json` and `oid_index.json` are ignored as module candidates

The loader validates `oid_index.json` when present. With a manifest and
`lazy=True`, even an empty index enables demand loading. For instance,
a producer may omit all OIDs because every OID is a duplicate. If either
sidecar is missing, the loader reads the modules eagerly.

### Duplicate OIDs and lazy lookup

Module records are authoritative. A producer can omit duplicate OIDs from the
index. If it includes one, it must name the canonical record: prefer an
`OBJECT-TYPE` or `NOTIFICATION-TYPE` over a structural node, then break ties by
module name and symbol name in lexicographic order. Qualified names still
resolve their own records.

With `load_bundle(path, lazy=True)`, an unindexed matching record, an invalid
index target, or a hint that names a structural node triggers a scan of
the remaining modules. A proper-prefix match on a table, row, or other
nonterminal also triggers a scan, as does a proper prefix on a scalar, column,
or notification: any deeper duplicate may be absent from the index. For
example, RFC 2981 and RFC 2982 both define `sysUpTimeInstance` at
`sysUpTime.0`. Raw `lookup()` returns the exact DISMAN-EVENT-MIB alias;
`translate()` displays the scalar instance as `SNMPv2-MIB::sysUpTime.0`.
An exact indexed object or notification can still need only its own module.
Once all modules have been read, further lookups need no module I/O.

When using `display_match()` or `display_symbolic_from_match()` with a match
from a different bundle, you do not need to warm the receiving bundle. A
structural instance such as `stateInstance` at `state.0` uses the receiver's
canonical scalar parent. If the parent was omitted from the index, even an
already loaded scalar may have a better-ranked duplicate. The first display
may read the remaining modules; repeats perform no additional reads. See the
[external-match compatibility study](benchmarks/trishul-snmp-0.7.4/studies/external-match-display.md).

A stale entry that names a real, top-ranked record can still omit a
lexicographically earlier alias in an unread module. A single index entry
cannot reveal that omission. Use `load_bundle(path)` (eager mode) for a
definitive lookup if the index may be out of date.

---

## Validation

Directory discovery checks the manifest (including its schema version and referenced
paths) and the OID index when present. It does not certify unread module contents.
Each module is checked when read: JSON structure, required fields, objects, types,
OIDs and schema version. Invalid artifacts raise `BundleValidationError`.

Use the default `load_bundle(path)` to read and validate all modules at startup.
With both sidecars and `lazy=True`, an invalid module can instead raise on a later
lookup. Access `bundle.modules` to read and validate every pending module explicitly.
Unfiltered object or notification iteration and unfiltered searches with a positive
limit also materialize the remaining catalog before yielding results.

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
payloads and `manifest.json` declaring a newer version are rejected when read.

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
