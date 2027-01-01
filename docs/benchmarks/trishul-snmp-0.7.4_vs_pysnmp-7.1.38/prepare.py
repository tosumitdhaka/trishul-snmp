"""Provision new isolated venvs from exact public wheel hashes (Linux CPython 3.12)."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

from protocol import BASE, TREE, need


def run(argv, **kw):
    subprocess.run(list(map(str, argv)), check=True, **kw)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path, help="clean git checkout of measured merged main")
    p.add_argument("work", type=Path, help="new, nonexistent build directory")
    p.add_argument(
        "--wheelhouse", type=Path, help="optional offline directory containing all public wheels"
    )
    a = p.parse_args()
    src = a.source.resolve()

    def git(*args):
        return subprocess.check_output(["git", "-C", src, *args], text=True).strip()

    need(
        git("rev-parse", "HEAD") == BASE
        and git("rev-parse", "HEAD:trishul_snmp") == TREE
        and not git("status", "--porcelain", "--untracked-files=all"),
        "source must be clean exact measured tree",
    )
    root = a.work.resolve()
    root.mkdir(parents=True)
    wheel = root / "wheels"
    wheel.mkdir()
    lock = json.loads(Path(__file__).with_name("wheels.lock").read_text())
    for r in lock:
        if r["role"] == "local":
            continue
        if a.wheelhouse:
            raw = (a.wheelhouse / r["file"]).read_bytes()
        else:
            url = f"https://pypi.org/pypi/{r['package']}/{r['version']}/json"
            with urllib.request.urlopen(url, timeout=60) as f:
                manifest = json.load(f)
            matches = [
                x["url"]
                for x in manifest["urls"]
                if x["filename"] == r["file"]
                and x["digests"]["sha256"] == r["sha256"]
                and not x["yanked"]
            ]
            need(len(matches) == 1, "PyPI identity")
            with urllib.request.urlopen(matches[0], timeout=90) as f:
                raw = f.read()
        need(hashlib.sha256(raw).hexdigest() == r["sha256"], r["file"])
        (wheel / r["file"]).write_bytes(raw)
    for name in ("build", "T", "P"):
        run([sys.executable, "-m", "venv", "--without-pip", root / name])
    py = root / "build/bin/python"
    installer = next(r for r in lock if r["package"] == "pip")

    def pip(target, items):
        # Bootstrap only the already hash-verified pip wheel via PYTHONPATH.
        env = {
            **os.environ,
            "PYTHONPATH": str(wheel / installer["file"]),
            "PIP_CONFIG_FILE": os.devnull,
        }
        run(
            [target, "-s", "-m", "pip", "install", "--no-index", "--no-deps", *items],
            env=env,
            cwd=root,
        )

    pip(py, [wheel / r["file"] for r in lock if r["role"] == "build"])
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("PYTHONPATH", "SOURCE_DATE_EPOCH", "PYTHONHOME")
    }
    run([py, "-I", "-m", "hatchling", "build", "-t", "wheel", "-d", wheel], cwd=src, env=env)
    for r in lock:
        need(sha(wheel / r["file"]) == r["sha256"], r["file"])
    for name, role in (("T", "local"), ("P", "runtime")):
        pip(root / name / "bin/python", [wheel / r["file"] for r in lock if r["role"] == role])
    print("Verified wheels installed. Supply T/bin/python and P/bin/python to run.py.")


if __name__ == "__main__":
    main()
