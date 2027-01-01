"""Validated, sanitized config. File locations are local inputs, never published in raw evidence."""

import json
import re
from pathlib import Path

from contract import CASES, HERE, VERSION, ident, need, sha
from install import norm


def load_config(path):
    path = Path(path).resolve()
    c = json.loads(path.read_text())
    need(
        set(c) == {"schema", "placements", "samples", "cases", "participants"}
        and c["schema"] == VERSION,
        "config version/keys",
    )
    need(type(c["placements"]) is int and c["placements"] in (1, 2), "placements")
    need(type(c["samples"]) is int and 1 <= c["samples"] <= 100, "warm samples 1..100")
    cases = c["cases"]
    need(
        cases
        and cases[0] == "first-get1"
        and len(set(cases)) == len(cases)
        and set(cases) <= set(CASES),
        "first cold GET and unique known cases",
    )
    arms = c["participants"]
    need(isinstance(arms, list) and 2 <= len(arms) <= 32, "2..32 participants")
    ids = [a["id"] for a in arms]
    need(all(ident(i) for i in ids) and len(set(ids)) == len(ids), "unique arm IDs")
    for a in arms:
        need(
            {"id", "adapter", "variant", "wheels"}
            <= set(a)
            <= {"id", "adapter", "variant", "wheels", "python", "unsupported", "python_sha256"}
            and ident(a["variant"]),
            "participant keys/public API selector",
        )
        need(
            set(a.get("unsupported", {})) <= set(cases)
            and all(
                isinstance(v, str) and re.fullmatch("[a-z0-9-]{1,60}", v)
                for v in a.get("unsupported", {}).values()
            ),
            "unsupported declaration",
        )
        p = Path(a["adapter"])
        a["adapter"] = str((path.parent / p).resolve())
        need(p.suffix == ".py" and Path(a["adapter"]).is_file(), "adapter not found")
        if "python_sha256" in a:
            need(re.fullmatch("[0-9a-f]{64}", a["python_sha256"]), "interpreter SHA-256")
        if "python" in a:
            a["python"] = (
                str((path.parent / a["python"]).absolute()) if "/" in a["python"] else a["python"]
            )
        names = []
        need(a["wheels"], "empty wheel lock")
        for r in a["wheels"]:
            need(
                set(r) - {"payload"} == {"file", "package", "version", "sha256", "source"}
                and r["source"] in ("pypi", "local")
                and re.fullmatch("[0-9a-f]{64}", r["sha256"])
                and ident(r["package"])
                and r["package"] == norm(r["package"])
                and isinstance(r["version"], str)
                and re.fullmatch(r"[a-zA-Z0-9+.!_-]+", r["version"])
                and Path(r["file"]).name == r["file"]
                and r["file"].endswith(".whl"),
                "wheel pin",
            )
            if "payload" in r:
                n, h = r["payload"]
                need(
                    type(n) is int and n > 0 and re.fullmatch("[0-9a-f]{64}", h),
                    "archive payload pin",
                )
            names.append(r["package"])
        need(len(set(names)) == len(names), "duplicate distribution in one environment")
    return c


def public(c):
    return {
        **c,
        "participants": [
            {
                "id": a["id"],
                "variant": a["variant"],
                "adapter_sha256": sha(Path(a["adapter"]).read_bytes()),
                "wheels": a["wheels"],
                "unsupported": a.get("unsupported", {}),
                "python_sha256": a.get("python_sha256"),
            }
            for a in c["participants"]
        ],
    }


def sources():
    return {
        p.name: sha(p.read_bytes())
        for p in sorted(HERE.glob("*.py"))
        if p.name != "test_harness.py"
    }
