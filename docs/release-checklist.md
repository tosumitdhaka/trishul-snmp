# Release Checklist

Follow this checklist for every release. Steps should be completed in order.

---

## 1. Pre-release verification

- [ ] On the release PR, all 11 shared Linux checks pass: Ruff lint/format,
  strict mypy, six full test jobs on CPython 3.10–3.15 (each with >=95%
  coverage), and three loopback Net-SNMP integration jobs on 3.12, 3.14
  and 3.15.
- [ ] All four additional PR jobs pass: three native Windows junction/UDP
  checks on 3.12, 3.14 and 3.15, and one nonpublishing wheel + sdist gate
  that installs the same pair on Linux on those three CPython versions.
  Windows coverage is targeted, not the full suite. All 15 jobs run on
  PRs into `main` or `release/**`; a push to `main` runs only the shared
  Linux checks and does not publish.
- [ ] All 11 shared Linux checks also pass on the final `main` commit
  before tagging.
- [ ] Lint passes with zero errors:
  ```bash
  ruff check trishul_snmp tests scripts
  ```
- [ ] Formatting is clean:
  ```bash
  ruff format trishul_snmp tests scripts --check
  ```
- [ ] Type checking passes with zero errors:
  ```bash
  mypy trishul_snmp scripts
  ```
- [ ] Full test suite passes:
  ```bash
  pytest -q
  ```
- [ ] Coverage meets the project threshold (>= 95%):
  ```bash
  pytest --cov=trishul_snmp --cov-report=term-missing:skip-covered --cov-fail-under=95 -q
  ```
- [ ] No release-blocking issues or milestone items remain unresolved

---

## 2. Version bump

If the candidate version is already prepared, verify it rather than bumping
again. A successful PR build verifies a distribution, not a publication.
A dated changelog is not proof of publication: verify the tag workflow and the files on PyPI.

- [ ] Update `__version__` in `trishul_snmp/__init__.py` and the package-version assertion. Hatch reads this module via `[tool.hatch.version]`; do not add a second version in `pyproject.toml`.
- [ ] Add a new section to `docs/CHANGELOG.md` following the [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format:
  - Mark development entries unreleased. In the final release PR, enter the intended UTC tag date (`YYYY-MM-DD`). If the date changes, update and review the entry and recheck the actual `main` commit before tagging.
  - `### Added` / `### Changed` / `### Fixed` / `### Removed` as applicable
  - `### Known limitations` if deferred issues remain relevant
- [ ] Update the source baseline and call flows in `docs/architecture.md` if the architecture changed
- [ ] Update `docs/roadmap.md` to mark shipped items as `done` and note newly deferred work if needed
- [ ] Check `requires-python` (currently `>=3.10`) and classifiers against the tested matrix. Keep the CI-tested CPython badge and installation/CI docs aligned with the source matrix; keep the PyPI version badge tied to actual publication.
- [ ] Update `README.md` if install instructions, public API examples, or docs links changed

---

## 3. Final checks

- [ ] Run the full quality gate on a clean editable install:
  ```bash
  python3 -m pip install --upgrade pip
  python3 -m pip install -e ".[dev,v3]"
  ruff check trishul_snmp tests scripts
  ruff format trishul_snmp tests scripts --check
  mypy trishul_snmp scripts
  pytest -q
  pytest --cov=trishul_snmp --cov-report=term-missing:skip-covered --cov-fail-under=95 -q
  ```
  To run the local gate with its build tool installed, use
  ```bash
  python3 -m pip install hatch
  python3 scripts/run_release_gate.py
  ```
  The local gate deliberately runs pytest twice: an uninstrumented pass covers
  async deadlines and cancellation without coverage overhead; a second,
  instrumented pass also enforces the 95% floor. They are not duplicate checks.
  The shared CI test matrix uses the coverage pass.
  Each build goes in a fresh subdirectory under `--dist-dir`. The gate upgrades
  pip in separate wheel and sdist environments before installation. The pip
  25.0.1 bundled with some Python builds can fail on the package extras with
  `InvalidVersion: 'dev'`. For offline checks, make a recent pip wheel and
  Hatchling with its dependencies available via an absolute `PIP_FIND_LINKS`
  path and set `PIP_NO_INDEX=1`.

  Both installations must pass isolated imports and report the expected version
  through both CLI names. These checks run outside the checkout with
  `PYTHONPATH` and `PYTHONHOME` unset. Supply a new or empty directory for
  `--wheel-test-venv`. The gate refuses populated directories.
  It also checks that the base wheel exposes the public SNMPv3 symbols and CLI help
  surface without requiring `[v3]`. Use `--smoke-host 127.0.0.1` to add a live
  post-install `tsnmp get` smoke test against a reachable local agent. The explicit
  clean-venv `[v3]` install step below is still required.

- [ ] Build source and wheel distributions:
  ```bash
  pip install hatch
  hatch build
  ls -lh dist/
  ```

- [ ] Smoke-test the built wheel from a clean venv:
  ```bash
  unset PYTHONPATH PYTHONHOME
  smoke=$(mktemp -d)
  version="$(hatch version)"
  wheel="$PWD/dist/trishul_snmp-${version}-py3-none-any.whl"
  python -m venv "$smoke"
  "$smoke/bin/python" -I -m pip install --upgrade pip
  "$smoke/bin/python" -I -m pip install "${wheel}[v3]"
  "$smoke/bin/tsnmp" version
  "$smoke/bin/trishul-snmp" version
  "$smoke/bin/python" -I -c "from trishul_snmp import UsmLocalEngine, V2cManager, V3Manager, V3Notifier, load_bundle"
  "$smoke/bin/tsnmp" get --help >/dev/null
  "$smoke/bin/tsnmp" get --snmp-version 3 --help >/dev/null
  "$smoke/bin/tsnmp" trap --snmp-version 3 --help >/dev/null
  ```
  Keep this shell open for the following checks so `$smoke` and `$wheel` still
  refer to this run.

- [ ] Verify the wheel has no duplicate entries:
  ```bash
  python - "$wheel" <<'PY'
  from collections import Counter
  import sys
  from zipfile import ZipFile

  with ZipFile(sys.argv[1]) as archive:
      duplicates = [n for n, count in Counter(archive.namelist()).items() if count > 1]
  if duplicates:
      raise SystemExit(f"Duplicate wheel entries: {duplicates}")
  print("No duplicate entries")
  PY
  ```

- [ ] Run ecosystem validation against the intended `tsmi` pairing:
  ```bash
  python3 scripts/validate_ecosystem.py \
    --no-editable-tsnmp --tsnmp-spec "$wheel" \
    --tsmi-version 0.6.3 \
    --mib-dir /var/lib/mibs/ietf \
    --mib-dir /var/lib/mibs/iana \
    --host 127.0.0.1 \
    --keep-work-dir
  ```
  The compiler version above is an example from the [recorded pairing](ecosystem.md#recorded-end-to-end-pairing); select the producer version you intend to validate. Supply readable MIB directories and a configured loopback agent for the live checks.

  This validates `tsmi` CLI output shapes, standalone module JSON loading, directory sidecar loading, live manager calls against a real agent, local trap/inform send/listen/decode, and local responder behavior.

  When choosing `--work-dir`, leave `worker-config.json`, `compile-plain`,
  `compile-manifest` and `compile-full` unused. The validator refuses
  collisions and keeps existing data intact. Place any explicit `--venv-dir`
  outside these four paths.

- [ ] If a reachable test SNMP agent is available, do one live smoke test from the clean venv:
  ```bash
  "$smoke/bin/tsnmp" get --host 127.0.0.1 1.3.6.1.2.1.1.3.0
  ```
  This is optional but useful for catching packaging or runtime issues that unit tests may miss.

- [ ] If a reachable SNMPv3 test agent/receiver is available, do one CLI v3 smoke test as well:
  ```bash
  "$smoke/bin/tsnmp" get --host 127.0.0.1 --snmp-version 3 --username testuser 1.3.6.1.2.1.1.3.0
  "$smoke/bin/tsnmp" trap --host 127.0.0.1 --snmp-version 3 --username testuser \
    --local-engine-id 8000010203 --local-engine-boots 1 --local-engine-time 1 1.3.6.1.6.3.1.1.5.3
  ```
  For `v0.4.2+`, add one inbound/offline v3 smoke as well when a local receiver is available:
  ```bash
  "$smoke/bin/tsnmp" listen --snmp-version 3 --username testuser \
    --local-engine-id 8000010203 --local-engine-boots 1 --local-engine-time 1 --count 1
  "$smoke/bin/tsnmp" decode-notification --snmp-version 3 --username testuser \
    --file ./capture-v3-notification.ber
  ```

---

## 4. Tag and publish

- [ ] Commit the version bump and changelog: `git commit -m "chore: release vx.y.z"`
- [ ] Tag the commit: `git tag vx.y.z`
- [ ] Push the tag: `git push origin vx.y.z`

Pushing a matching `v*.*.*` tag triggers the [release workflow](../.github/workflows/release.yml). Its order is:

1. **Quality:** the same 11 [Linux checks](../.github/workflows/quality.yml) as on PRs and `main`.
2. **Packages:** the same nonpublishing [wheel and sdist gate](../.github/workflows/packages.yml) used on PRs. It builds both distributions in a fresh directory, installs the same pair on Python 3.12, 3.14 and 3.15 (each format in its own clean venv outside the checkout), and runs `twine check --strict` on both. Checks include installed module/distribution origins and versions, both CLI versions, all public exports, `py.typed`, the base install without the optional dependency, and adding `[v3]` without replacing the local artifact. On a tag it also requires the tag to equal `v` plus the Hatch version. This blocks a recurrence of the v0.6.0 tag/package mismatch.
3. **Publish to PyPI:** only the tag workflow can publish. It requires both **Quality** and **Packages**, downloads the two verified files from the **same tag run**, and uses OIDC with the repository’s configured PyPI trusted publisher in the `pypi` environment. Only this job gets `id-token: write`.
4. **Create GitHub Release:** only after PyPI publication succeeds, attach the same two files and generate release notes. Only this job gets `contents: write`.

The Windows regression jobs run only on PRs, not on tags; they do not replace any Linux check. A PR's package job checks the PR **head SHA** and never uploads a distribution artifact or gets a publish token. On a tag, the package job uploads the verified `dist` pair with **seven-day retention** for approval and downstream retries. If that artifact expires, rerun the tag's build/verification before publishing; never substitute bytes from a PR or another run.

- [ ] Confirm the tag workflow completed: Quality → Packages (including tag/version match) → Publish to PyPI → Create GitHub Release.
- [ ] Verify the package is live:
  ```bash
  pip install trishul-snmp==x.y.z
  tsnmp version
  ```

What remains **manual** on the tag path: nothing about the gates — they are
fully automated. After the workflow finishes, the remaining manual steps are
reviewing the auto-generated GitHub Release notes (add any known limitations or
notable changes the changelog does not capture), closing the milestone, updating
resolved issues, and archiving release notes under `docs/archive/` if
warranted.

---

## 5. Post-release

- [ ] Close the milestone on GitHub if one was used
- [ ] Update any open issues resolved by the release
- [ ] Add or archive any standalone release notes under `docs/archive/` if the release warrants them
- [ ] Note any known limitations in the GitHub Release description if they are not already covered in the changelog
