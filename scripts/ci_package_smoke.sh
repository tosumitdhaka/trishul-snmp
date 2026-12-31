#!/usr/bin/env bash
# Linux CI: the caller passes the fresh directory from a single build.
set -euo pipefail
dist="$(cd -- "${1:?usage: ci_package_smoke.sh DIST_DIR VERSION}" && pwd -P)"
version="${2:?expected project version}"
repo="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
wheel="$dist/trishul_snmp-$version-py3-none-any.whl"
sdist="$dist/trishul_snmp-$version.tar.gz"
shopt -s nullglob dotglob
files=("$dist"/*)
if (( ${#files[@]} != 2 )) || [[ ! -f "$wheel" || -L "$wheel" || ! -f "$sdist" || -L "$sdist" ]]; then
  echo "Expected only the fresh wheel and sdist for $version" >&2
  exit 1
fi

work="$(mktemp -d "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/package-smoke.XXXXXXXX")"
trap 'rm -rf -- "$work"' EXIT
cd -- "$work"
# Console launchers cannot accept -I; never run them in or import from the checkout.
unset PYTHONPATH PYTHONHOME
for artifact in "$wheel" "$sdist"; do
  printf '\nVerifying %s\n' "${artifact##*/}"
  bin="$work/${artifact##*/}-venv/bin"
  python -m venv "${bin%/bin}"
  py="$bin/python"
  "$py" -I -m pip install --quiet --upgrade pip
  "$py" -I -m pip install --quiet --no-cache-dir "$artifact"
  "$py" -I "$repo/scripts/run_release_gate.py" --verify-installed-version "$version"
  for launcher in tsnmp trishul-snmp; do
    # Preserve exit status, even if a broken launcher prints the right version.
    actual="$("$bin/$launcher" version)"
    if [[ "$actual" != "$version" ]]; then
      echo "$launcher: expected $version, got $actual" >&2
      exit 1
    fi
    printf '%s version: %s\n' "$launcher" "$actual"
  done
  "$py" -I - <<'PY'
from importlib import metadata, util
from pathlib import Path
import trishul_snmp as package

dist = metadata.distribution("trishul-snmp")
marker = "trishul_snmp/py.typed"
listed = any(p.as_posix() == marker for p in dist.files or ())
if not listed or not Path(dist.locate_file(marker)).is_file():
    raise SystemExit("installed distribution is missing py.typed")
for name in package.__all__:
    getattr(package, name)
if "v3" not in (dist.metadata.get_all("Provides-Extra") or []):
    raise SystemExit("installed distribution does not declare the v3 extra")
if util.find_spec("cryptography") is not None:
    raise SystemExit("cryptography was unexpectedly present in the base install")
print(f"{len(package.__all__)} public exports resolved; py.typed present; base install verified")
PY
  # Apply the optional requirements from the just-installed distribution.
  "$py" -I -m pip install --quiet --no-cache-dir "trishul-snmp[v3]==$version"
  "$py" -I -m pip check
  "$py" -I - "$artifact" <<'PYCODE'
import json
import sys
from importlib import metadata
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher

local = metadata.distribution("trishul-snmp").read_text("direct_url.json")
if json.loads(local or "{}").get("url") != Path(sys.argv[1]).as_uri():
    raise SystemExit("installing the v3 extra replaced the local artifact")
print("v3 dependency imported from the extra; local package retained")
PYCODE
done
