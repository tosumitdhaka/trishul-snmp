"""Offline install pinned wheels into NEW envs and extract the pinned Net-SNMP fixture."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from design import LOCK, WHEELS, need, sha
from fixture import check_files


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base_wheels", type=Path, help="parent prepare.py wheel directory")
    p.add_argument("extra_wheels", type=Path)
    p.add_argument("debs", type=Path)
    p.add_argument("work", type=Path, help="new directory, not the original env")
    a = p.parse_args()
    root = a.work.resolve()
    root.mkdir(mode=0o700)
    need(sys.version_info[:2] == (3, 12), "use Python 3.12")

    def check(path, row):
        need(sha(path) == row["sha256"], "artifact SHA256: " + row["file"])
        return path.resolve()

    selected = {}
    for r in WHEELS:
        if r["role"] in ("runtime", "local") or r["package"] == "pip":
            selected[r["package"]] = check(a.base_wheels / r["file"], r)
    ex = [check(a.extra_wheels / r["file"], r) for r in LOCK["extra"]]
    for arm, packages in (("T", ["trishul-snmp"]), ("E", ["pysnmp", "pyasn1"])):
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", root / arm], check=True)
        env = {
            "HOME": str(root),
            "PATH": "/usr/bin:/bin",
            "LC_ALL": "C",
            "PYTHONPATH": str(selected["pip"]),
            "PIP_CONFIG_FILE": os.devnull,
        }
        subprocess.run(
            [
                root / arm / "bin/python",
                "-s",
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-index",
                "--no-deps",
                *[selected[n] for n in packages],
                *ex,
            ],
            env=env,
            cwd=root,
            check=True,
        )
    fixture = root / "fixture"
    fixture.mkdir()
    for r in LOCK["debian"]:
        f = check(a.debs / r["file"], r)
        subprocess.run(["dpkg-deb", "-x", f, fixture], check=True)
    check_files(fixture)
    print("New T/E envs and independent Net-SNMP fixture ready; no host service installed.")


if __name__ == "__main__":
    main()
