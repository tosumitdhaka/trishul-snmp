"""Untimed public decoder operation census; run in fresh processes.

Container/leaf slice counts report logical returned payload bytes, not allocator
events; some small bytes are reused by CPython. Traced peak is measured separately.
"""

from __future__ import annotations

import dis
import gc
import hashlib
import json
import runpy
import sys
import tracemalloc
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from types import FrameType
from typing import Any, cast

from trishul_snmp.wire.asn1 import _decode_oid

Case = tuple[str, Callable[[], Any], Callable[[Any], bytes]]


def census(action: Callable[[], Any]) -> tuple[Any, Counter[str]]:  # noqa: C901
    counts: Counter[str] = Counter()
    oid_code = _decode_oid.__code__
    # Line events, not instruction tracing: CPython may specialize opcodes.
    targets = set()
    current_line = oid_code.co_firstlineno
    starts = dict(dis.findlinestarts(oid_code))
    for ins in dis.get_instructions(oid_code):
        line = starts.get(ins.offset)
        if line is not None:
            current_line = line
        if ins.opname == "LOAD_FAST" and ins.argval == "append":
            targets.add(current_line)
    if not targets:
        raise ValueError("OID append loop not found")

    def local(frame: FrameType, event: str, arg: Any) -> Any:
        if event == "line" and frame.f_lineno in targets:
            counts["eligible_python_append_lines"] += 1
        return local

    def trace(frame: FrameType, event: str, arg: Any) -> Any:
        if event == "call" and frame.f_code is oid_code:
            data = frame.f_locals["content"]
            if type(data) is bytes and data.isascii():
                return local
        return None

    def profile(frame: FrameType, event: str, arg: Any) -> None:
        if not frame.f_globals.get("__name__", "").startswith("trishul_snmp."):
            return
        name = frame.f_code.co_name
        if event == "call" and name in {
            "_peek_snmp_version",
            "_decode_message_python",
            "_decode_oid",
            "_decode_base128",
            "_dispatch_community_datagram",
            "_decode_tlv_bounds",
        }:
            counts[name] += 1
        caller = frame.f_back
        if (
            event == "call"
            and name in {"_decode_oid", "decode_value_from"}
            and caller is not None
            and caller.f_code.co_name == "_decode_varbind_list"
            and "oid_start" in caller.f_locals
        ):
            counts["leaf_slice_calls"] += 1
            counts["leaf_slice_payload"] += len(frame.f_locals["content"])
        if event == "return" and name == "decode_tlv" and arg is not None:
            tag, content, _ = arg
            kind = "sequence" if tag == 0x30 else "pdu" if tag == 0xA2 else "leaf"
            counts[kind + "_slice_calls"] += 1
            counts[kind + "_slice_payload"] += len(content)
            if caller is not None and caller.f_code.co_name == "_peek_snmp_version":
                counts["peek_slice_calls"] += 1
                counts["peek_slice_payload"] += len(content)
        if event == "return" and name == "_decode_oid":
            data = frame.f_locals["content"]
            if type(data) is bytes and data.isascii():
                counts["eligible_oids"] += 1
                counts["eligible_tail_arcs"] += len(data) - 1

    sys.setprofile(profile)
    sys.settrace(trace)
    try:
        return action(), counts
    finally:
        sys.settrace(None)
        sys.setprofile(None)


def main() -> None:
    probe = (
        Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("community_decode.py")
    )
    cases = cast(dict[str, Case], runpy.run_path(str(probe))["prepare"]())
    rows: dict[str, Any] = {}
    for name, (_, action, verify) in cases.items():
        proof = verify(action())
        answer, counts = census(action)
        if verify(answer) != proof:
            raise ValueError("instrumented wire differs")
        row: dict[str, Any] = {
            "proof": hashlib.sha256(proof).hexdigest(),
            "proof_bytes": len(proof),
            "events": counts,
        }
        if name.startswith("decode_"):
            del answer
            gc.collect()
            tracemalloc.start()
            try:
                answer = action()
                held, peak = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
            if verify(answer) != proof:
                raise ValueError("traced wire differs")
            row.update(held_bytes=held, peak_bytes=peak)
        rows[name] = row
    print(json.dumps(rows, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
