"""Losslessly rebuild original canonical raw JSON from ordered readable JSON-lines evidence."""

import argparse
import hashlib
import json
from pathlib import Path

SCHEMA = "neutral-evidence-lines/1"


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def require(value, why):
    if not value:
        raise ValueError(why)


def unpack(manifest):
    root = manifest.resolve().parent
    meta = json.loads(manifest.read_bytes())
    require(meta["schema"] == SCHEMA and meta["parts"], "manifest")
    raw = None
    job = None
    cell = None
    for i, part in enumerate(meta["parts"], 1):
        name = f"part-{i:04d}.jsonl"
        require(part["file"] == name, "part name/order")
        data = (root / name).read_bytes()
        require(
            len(data) == part["bytes"] <= 240000
            and hashlib.sha256(data).hexdigest() == part["sha256"],
            "part identity",
        )
        lines = data.splitlines()
        require(len(lines) == part["lines"], "line count")
        for line in lines:
            kind, obj = json.loads(line)
            if kind == "header":
                require(raw is None and "jobs" not in obj, "header")
                raw = obj
                raw["jobs"] = []
            elif kind == "job":
                require(raw is not None and "cells" not in obj, "job")
                raw["jobs"].append(obj)
                job = obj
                job["cells"] = []
                cell = None
            elif kind == "cell":
                require(job is not None and "samples" not in obj, "cell")
                job["cells"].append(obj)
                cell = obj
                cell["samples"] = []
            else:
                require(
                    kind == "samples" and cell is not None and isinstance(obj, list) and obj,
                    "samples",
                )
                cell["samples"].extend(obj)
    data = canonical(raw)
    require(
        len(data) == meta["raw_bytes"] and hashlib.sha256(data).hexdigest() == meta["raw_sha256"],
        "original raw identity",
    )
    return data


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("manifest", type=Path)
    ap.add_argument("output", type=Path, help="new output file")
    args = ap.parse_args()
    data = unpack(args.manifest)
    with args.output.open("xb") as out:
        out.write(data)
