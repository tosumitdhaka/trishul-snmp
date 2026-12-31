"""Untimed operation census and peak heap for a wheel installed in a clean venv.

Pass the trusted wire_encode.py probe and the exact wheel used by this interpreter.
Explicit constructor counts are not allocator-wide measurements.
"""

from __future__ import annotations

import contextlib
import gc
import hashlib
import importlib.metadata
import json
import platform
import runpy
import sys
import tracemalloc
import zipfile
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any, cast
from unittest.mock import patch

import trishul_snmp
from trishul_snmp.wire import asn1, message, pdu

Case = tuple[str, Callable[[], object], Callable[[object], bytes]]


def census(action: Callable[[], object]) -> tuple[object, dict[str, int]]:
    counts: dict[str, int] = {}

    def intercept(module: ModuleType, kind: type[bytes] | type[bytearray]) -> Callable[..., Any]:
        key = f"{module.__name__}.{kind.__name__}"
        counts[key + ".calls"] = 0
        counts[key + ".input_bytes"] = 0

        def traced(*args: Any) -> bytes | bytearray:
            counts[key + ".calls"] += 1
            if args and isinstance(args[0], (bytes, bytearray)):
                counts[key + ".input_bytes"] += len(args[0])
            return kind(*args)

        return traced

    with contextlib.ExitStack() as stack:
        for module, kind in ((asn1, bytes), (asn1, bytearray), (message, bytes), (pdu, bytearray)):
            stack.enter_context(
                patch.object(module, kind.__name__, intercept(module, kind), create=True)
            )
        out = action()
    return out, counts


def verify_install(wheel: Path) -> int:
    lib = Path(trishul_snmp.__file__).parent
    if not lib.is_relative_to(sys.prefix) or "site-packages" not in lib.parts:
        raise ValueError("not running the installed wheel")
    with zipfile.ZipFile(wheel) as archive:
        wanted = {n: archive.read(n) for n in archive.namelist() if n.startswith("trishul_snmp/")}
    actual = {
        p.relative_to(lib.parent).as_posix(): p.read_bytes()
        for p in lib.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }
    if wanted != actual:
        raise ValueError("installed package differs from wheel")
    return len(actual)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("usage: wire_encode_allocations.py TRUSTED_PROBE EXACT_WHEEL")
    probe, wheel = map(Path, sys.argv[1:])
    members = verify_install(wheel)
    rows: dict[str, Any] = {}
    cases = cast(dict[str, Case], runpy.run_path(str(probe))["prepare"]())
    for name, (fixture, action, verify) in cases.items():
        golden = verify(action())
        out, counts = census(action)
        if verify(out) != golden:
            raise ValueError("instrumented wire differs")
        peaks = []
        for _ in range(3):
            gc.collect()
            tracemalloc.start()
            try:
                result = action()
                peaks.append(tracemalloc.get_traced_memory()[1])
            finally:
                tracemalloc.stop()
            if verify(result) != golden:
                raise ValueError("traced wire differs")
            del result
        rows[name] = {
            "fixture": fixture,
            "bytes": len(golden),
            "sha256": hashlib.sha256(golden).hexdigest(),
            "explicit": counts,
            "tracemalloc_peak_bytes": peaks,
        }
    print(
        json.dumps(
            {
                "python": platform.python_version(),
                "version": importlib.metadata.version("trishul-snmp"),
                "wheel": wheel.name,
                "wheel_sha256": sha(wheel),
                "probe_sha256": sha(probe),
                "installed_payload_members_verified": members,
                "cases": rows,
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
