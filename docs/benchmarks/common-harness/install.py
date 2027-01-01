"""Only the untimed preparation step may retrieve wheels."""

# ruff: noqa: S603 - explicit local interpreters and wheels; no shell.
import importlib.metadata as md
import json
import re
import subprocess
import sys
import urllib.request
import zipfile
from email.parser import BytesParser
from pathlib import Path

from contract import digest, need, sha


def norm(s):
    return re.sub(r"[-_.]+", "-", s).lower()


def audit_wheel(path, r):
    need(path.is_file() and sha(path.read_bytes()) == r["sha256"], "wheel hash")
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        need(len(names) == len(set(names)), "duplicate wheel entries")
        meta = [x for x in names if x.endswith(".dist-info/METADATA")]
        need(len(meta) == 1, "one wheel distribution")
        m = BytesParser().parsebytes(z.read(meta[0]))
        need(norm(m["Name"]) == r["package"] and m["Version"] == r["version"], "wheel identity")
        payload = {}
        for n in sorted(names):
            if n.endswith("/") or n.endswith(".dist-info/RECORD"):
                continue
            parts = Path(n).parts
            need(not Path(n).is_absolute() and ".." not in parts, "invalid archive path")
            if parts[0].endswith(".data"):
                need(parts[1] in ("purelib", "platlib"), "unsupported relocated wheel payload")
                n2 = str(Path(*parts[2:]))
            else:
                n2 = n
            need(n2 not in payload, "duplicate installed path")
            payload[n2] = sha(z.read(n))
        need(
            r.get("payload", [len(payload), digest(payload)]) == [len(payload), digest(payload)],
            "payload lock",
        )
        return payload


def get_or_fetch(r, cache, allow):
    path = cache / r["file"]
    if not path.exists() and allow and r["source"] == "pypi":
        with urllib.request.urlopen(
            "https://pypi.org/pypi/" + r["package"] + "/" + r["version"] + "/json", timeout=30
        ) as f:
            manifest = json.load(f)
        matches = [
            w["url"]
            for w in manifest["urls"]
            if not w["yanked"]
            and w["filename"] == r["file"]
            and w["digests"]["sha256"] == r["sha256"]
            and w["url"].startswith("https://files.pythonhosted.org/")
        ]
        need(len(matches) == 1, "official artifact identity")
        with urllib.request.urlopen(matches[0], timeout=60) as f:  # noqa: S310 - checked HTTPS origin
            b = f.read()
        need(sha(b) == r["sha256"], "download hash")
        with path.open("xb") as f:
            f.write(b)
    return path, audit_wheel(path, r)


def prepare(config, work, cache, allow):
    inventory = {}
    for a in config["participants"]:
        d = work / a["id"]
        exe = a.get("python", sys.executable)
        wheels = []
        payload = {}
        for r in a["wheels"]:
            path, files = get_or_fetch(r, cache, allow)
            wheels.append(path)
            payload[r["package"]] = files
        subprocess.run([exe, "-I", "-m", "venv", "--without-pip", d], check=True)
        py = d / "bin/python"
        if "python_sha256" in a:
            need(sha(py.read_bytes()) == a["python_sha256"], "interpreter hash")
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "pip",
                "--isolated",
                "--python",
                py,
                "install",
                "--no-index",
                "--no-deps",
                "--no-compile",
                *wheels,
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        inventory[a["id"]] = (py, payload)
    return inventory


def installed(a, payload):
    """Verify installed payload and metadata against the exact wheel."""
    want = {r["package"]: r["version"] for r in a["wheels"]}
    dists = list(md.distributions())
    need(
        sorted(norm(d.metadata["Name"]) for d in dists) == sorted(want),
        "undeclared/absent packages",
    )
    out = {}
    for d in dists:
        name = norm(d.metadata["Name"])
        need(d.version == want[name], "wrong installed version")
        for n, h in payload[name].items():
            p = Path(d.locate_file(n)).resolve()
            need(
                p.is_relative_to(Path(sys.prefix).resolve()) and sha(p.read_bytes()) == h,
                "installed payload/origin mismatch",
            )
        out[name] = [d.version, len(payload[name]), digest(payload[name])]
    return out
