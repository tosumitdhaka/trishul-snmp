# Contributing

---

## Setup

Use Python 3.10 or later in a virtual environment. The project tests CPython 3.10–3.15 on Linux; see the [CI matrix](#ci) for the narrower Windows, integration and package checks.

```bash
git clone https://github.com/tosumitdhaka/trishul-snmp
cd trishul-snmp
pip install -e ".[dev,v3]"
```

---

## Common commands

```bash
# Run the full test suite
pytest -q

# Run with coverage
pytest --cov=trishul_snmp --cov-report=term-missing:skip-covered --cov-fail-under=95 -q

# Type checking
mypy

# Lint
ruff check trishul_snmp tests scripts

# Format check
ruff format --check trishul_snmp tests scripts
```

---

## Project conventions

- **Package-first runtime** — the importable Python API is the primary product; the CLI stays thin.
- **No runtime `trishul-smi` dependency** — `tsnmp` consumes compiled JSON artifacts only.
- **Numeric core, optional enrichment** — translation happens before send, enrichment after receive.
- **Async transport, sync helpers** — manager and transport are async; codec and bundle helpers stay simple and synchronous.
- **Keep layer boundaries clean** — `wire` handles protocol, `transport` handles UDP lifecycle, `manager` handles runtime behavior, `mib` handles optional enrichment.
- **Typed public APIs** — keep signatures explicit and maintain strict typing.
- **Tests with behavior changes** — runtime, bundle, CLI, and rendering changes should come with tests.
- **Docs move with the surface** — update docs when API, CLI, or bundle contract behavior changes.

---

## Running the CLI locally

```bash
# After pip install -e ".[dev,v3]"
tsnmp version
tsnmp translate --bundle ./IF-MIB.json IF-MIB::ifDescr.1
tsnmp get --host 127.0.0.1 1.3.6.1.2.1.1.3.0
```

---

## Scope guardrails

Please do not introduce these without explicit design discussion:

- raw MIB file or raw MIB directory ingestion
- direct runtime dependency on `trishul-smi`
- public generic JSON normalization for foreign schemas
- `pysnmp` compatibility shims
- a CLI SET command (the Python managers and pool already support SET)
- full agent framework or writable responder functionality
- single-DES privacy (unsupported; retaining the enum does not enable the cipher)

Those are not rejected forever, but they are outside the current baseline.

---

## CI

PRs into `main` or `release/**` run [11 shared Linux checks](../.github/workflows/quality.yml): Ruff lint/format, strict mypy, six full test jobs on CPython 3.10–3.15 (each enforces 95% coverage), and three loopback Net-SNMP integration jobs on 3.12, 3.14 and 3.15. Each integration job starts its own agents; local development does not require a device.

Four more jobs run on PRs: [targeted Windows junction/UDP tests](../.github/workflows/ci.yml) on 3.12, 3.14 and 3.15, and a [package check](../.github/workflows/packages.yml) that installs the same wheel and sdist on Linux under all three CPython versions. Windows coverage is focused, not the full suite. These 15 PR jobs do not publish anything. Main pushes run only the 11 shared Linux checks; the [release checklist](release-checklist.md) explains the tag gates.
