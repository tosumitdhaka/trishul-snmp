"""Ordinary loopback integration: fixed physical work, identities, and replay rules."""

import hashlib
import json
import os
import resource
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(1, str(HERE.parent))
from protocol import BASE, CAP, TREE, digest, need, negative_cap, proof, ticks, usage  # noqa: F401

HOST = "127.0.0.1"
OID = (1, 3, 6, 1, 2, 1, 1, 6, 0)
VALUE = b"local-v3-fixture"
# Public synthetic fixture strings, never read real credentials.
USER, AUTH, PRIV = "v3bench", "fixture-auth-only", "fixture-priv-only"
MODES = ("authNoPriv", "authPriv")
PRIMERS, MEASURED = 2, 20
MARKERS = ("cold", "primers", "warm")
LOCK = json.loads((HERE / "additional.lock.json").read_text())
WHEELS = json.loads((HERE.parent / "wheels.lock").read_text())
FILES = (
    "design.py",
    "worker.py",
    "fixture.py",
    "run.py",
    "prepare.py",
    "manifest.json",
    "additional.lock.json",
    "replay.py",
    "test_replay.py",
    "../wheels.lock",
    "../protocol.py",
)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def runtime():
    return {
        "version": sys.version.split()[0],
        "cache_tag": sys.implementation.cache_tag,
        "python_sha256": sha(Path(sys.executable).resolve()),
    }


def identities():
    return {f: sha(HERE / f) for f in FILES}


def expected_install(arm):
    base = ["trishul-snmp"] if arm == "T" else ["pysnmp", "pyasn1"]
    return {
        r["package"]: [r["version"], *r["payload"]]
        for r in (*WHEELS, *LOCK["extra"])
        if r["package"] in base or r in LOCK["extra"]
    }


def actual_install(arm):
    import importlib.metadata as md

    pkgs = ("trishul_snmp",) if arm == "T" else ("pysnmp", "pyasn1")
    for name in pkgs:
        module = sys.modules[name]
        need(
            Path(module.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()), "API origin"
        )
    observed = {}
    for dist in md.distributions():
        items = []
        for f in dist.files:
            if not f.hash or str(f).startswith("..") or ".dist-info/" in str(f):
                continue
            path = Path(dist.locate_file(f)).resolve()
            need(path.is_relative_to(Path(sys.prefix).resolve()), "installed origin")
            items.append([str(f), sha(path)])
        name = dist.metadata["Name"].lower().replace("_", "-")
        need(name not in observed, "duplicate dist")
        observed[name] = [dist.version, len(items), digest(sorted(items))]
    need(observed == expected_install(arm), "installed payload identity")
    return observed


def schedule(placement, smoke):
    seq = ["TE"] if smoke else ["TE", "TT", "ET", "EE", "TE", "ET", "EE", "TE", "TT", "ET"]
    return seq if placement == 0 else [s[::-1] for s in reversed(seq)]


def order(placement, block):
    return MODES if (placement + block) % 2 == 0 else MODES[::-1]


def inherited_guard(cpu):
    os.sched_setaffinity(0, {cpu})
    resource.setrlimit(resource.RLIMIT_AS, (CAP, CAP))


def count_shape(mode, marker, measured, primers):
    level = 1 if mode == "authNoPriv" else 3
    ds = (
        [0, level] if marker == "cold" else [level] * (primers if marker == "primers" else measured)
    )
    return [[x, x] for x in ds]
