# ruff: noqa: PT009, PT027  # Intentional stdlib-only unittest entry point.
"""Offline design & corruption tests. Frozen demo is optional until collected."""

import copy
import json
import tempfile
import unittest
from pathlib import Path

from configuration import load_config
from contract import CAP, CASES, HERE, ROOT, expected_wire, oracle, schedule
from fixture import decode_oid, number, oidbytes, pieces, respond, tlv
from replay import verify
from run import checked_status


class Design(unittest.TestCase):
    def test_integer_and_oid_roundtrip(self):
        for n in (-129, -128, -1, 0, 127, 128, 256):
            ((tag, v),) = pieces(number(n))
            self.assertEqual((tag, int.from_bytes(v, "big", signed=True)), (2, n))
        ((tag, raw),) = pieces(oidbytes((*ROOT, 49999)))
        self.assertEqual((tag, decode_oid(raw)), (6, (*ROOT, 49999)))

    def test_complete_asymmetric_fixture_against_independent_oracle(self):
        for c in CASES:
            for op, nr, rep, oids, rows in oracle(c):
                req = tlv(
                    {"get": 160, "next": 161, "bulk": 165}[op],
                    number(-17)
                    + number(nr)
                    + number(rep)
                    + tlv(48, b"".join(tlv(48, oidbytes(o) + tlv(5, b"")) for o in oids)),
                )
                raw, event = respond(tlv(48, number(1) + tlv(4, b"fixture") + req))
                self.assertEqual(event, [op, nr, rep, oids, rows])
                ((_, body),) = pieces(raw)
                (_, ver), (_, comm), (tag, p) = pieces(body)
                (it, reqid), (st, status), (ct, idx), (vt, vbs) = pieces(p)
                self.assertEqual(
                    (
                        ver,
                        comm,
                        tag,
                        it,
                        int.from_bytes(reqid, "big", signed=True),
                        st,
                        status,
                        ct,
                        idx,
                        vt,
                    ),
                    (b"\x01", b"fixture", 162, 2, -17, 2, b"\0", 2, b"\0", 48),
                )
                decoded = []
                for vt, b in pieces(vbs):
                    (ot, oid), (valtag, val) = pieces(b)
                    self.assertEqual((vt, ot, valtag), (48, 6, 2))
                    decoded.append(
                        (decode_oid(oid), "INTEGER", int.from_bytes(val, "big", signed=True))
                    )
                self.assertEqual(decoded, rows)

    def test_task_overlap_proof(self):
        from replay import verify_batch

        # Synthetic unit intervals only, not benchmark measurements.
        ss = []
        for t in range(32):
            for i in range(20):
                k = i * 120 + t
                ss.append({"slot": t * 20 + i, "ns": [64, 4], "window_ns": [k, k + 64]})
        meta = {"ns": [3000, 100], "tasks": 32, "per_task": 20, "peak_outstanding": 32}
        verify_batch("async32x20", ss, meta)
        with self.assertRaises(ValueError):
            verify_batch("async32x20", ss, {**meta, "peak_outstanding": 1})
        ss[20]["window_ns"] = ss[21]["window_ns"]
        with self.assertRaises(ValueError):
            verify_batch("async32x20", ss, meta)

    def test_concurrent_interleaving_not_chain_reordering(self):
        from contract import Wire

        seq = oracle("async32x20")
        expected = expected_wire("async32x20", 640)

        def proof(order):
            w = Wire()
            for i in order:
                w.add(seq[i])
            return w.result()

        inter = [t * 20 + i for i in range(20) for t in range(32)]
        self.assertEqual(proof(inter), expected)
        inter[0], inter[32] = inter[32], inter[0]
        self.assertNotEqual(proof(inter), expected)
        self.assertNotEqual(proof(inter[:-1]), expected)

    def test_bounded_concurrent_stderr_and_protocol(self):
        import subprocess
        import sys

        from supervisor import Pipes, valid_diag

        io = Pipes()
        cmd = (
            "import os;os.write(1,b'{\x22ok\x22:');os.write(2,b'private-path-'*100000);"
            "os.write(2,b' unhandled background error');os.write(1,b'true}\\n')"
        )
        p = subprocess.Popen(  # noqa: S603 - fixed offline test producer
            [sys.executable, "-I", "-c", cmd],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
        )
        io.register(p)
        try:
            self.assertEqual(io.read(p), {"ok": True})
            self.assertEqual(io.wait(p, 5), 0)
        finally:
            d = io.finish(p)
        self.assertTrue(valid_diag(d))
        self.assertGreater(d["bytes"], 1 << 20)
        self.assertEqual(d["categories"], {"unhandled": 1})
        self.assertNotIn("private-path", str(d))

    def test_balanced_and_same_build(self):
        ids = ["a", "c", "b", "d"]
        sched = schedule(ids, 2)
        for p in range(2):
            blocks = [
                [a for place, k, x, a in sched if (place, k, x) == (p, "block", i)]
                for i in range(4)
            ]
            self.assertTrue(all(set(col) == set(ids) for col in zip(*blocks, strict=True)))
            for arm in ids:
                self.assertEqual(
                    sum(x[0] == p and x[1] == "control" and x[3] == arm for x in sched), 2
                )

    def test_no_wire_is_not_a_success(self):
        empty = {"fixture_errors": 0, "sources": 0, "wire": expected_wire("warm-get1", 0)}
        ok = {"status": "ok", "case": "warm-get1", "samples": [1]}
        self.assertEqual(checked_status(ok, empty), "mismatch")
        self.assertEqual(
            checked_status({**ok, "status": "unsupported", "samples": []}, empty), "unsupported"
        )
        self.assertEqual(
            checked_status({**ok, "status": "unsupported", "samples": []}, {**empty, "sources": 1}),
            "mismatch",
        )

    def test_ten_singletons_are_not_one_get10(self):
        split = expected_wire("warm-get1", 10)
        self.assertNotEqual(split, expected_wire("warm-get10", 1))
        self.assertEqual(
            checked_status(
                {"status": "ok", "case": "warm-get10", "samples": [1]},
                {"fixture_errors": 0, "sources": 1, "wire": split},
            ),
            "mismatch",
        )

    def test_immutable_config_rejects_ambiguous_or_unpinned(self):
        good = json.loads((HERE / "example.json").read_text())
        for mutation in ("duplicate", "wheel_sha", "path", "cold", "false-exclusion"):
            c = copy.deepcopy(good)
            for a in c["participants"]:
                a["adapter"] = str(HERE / a["adapter"])
            if mutation == "duplicate":
                c["participants"][1]["id"] = c["participants"][0]["id"]
            elif mutation == "wheel_sha":
                c["participants"][0]["wheels"][0]["sha256"] = "latest"
            elif mutation == "path":
                c["participants"][0]["wheels"][0]["file"] = "../x.whl"
            elif mutation == "cold":
                c["cases"].reverse()
            else:
                c["participants"][0]["unsupported"] = {"madeup": "unsupported"}
            with tempfile.TemporaryDirectory() as d:
                p = Path(d) / "bad.json"
                p.write_text(json.dumps(c))
                with self.assertRaises(ValueError, msg=mutation):
                    load_config(p)


def unit_record(c):
    """In-memory replay unit fixture only, never written or presented as measured evidence."""
    from configuration import public, sources
    from contract import FAMILIES, VERSION, digest, workload
    from supervisor import Diagnostics

    arms = c["participants"]
    locks = {
        a["id"]: {r["package"]: [r["version"], *r["payload"]] for r in a["wheels"]} for a in arms
    }

    def guard(cpu):
        return {
            "cpu": cpu,
            "threads": 1,
            "thread_masks": [[[cpu], 1]],
            "limits": [CAP, CAP],
            "extra_mapping": "ENOMEM",
        }

    def snap(case, n):
        return {
            "guard": guard(1),
            "wire": expected_wire(case, n),
            "sources": int(n > 0),
            "lifetime_sources": 1,
            "fixture_errors": 0,
        }

    jobs = []
    for k, slot in enumerate(schedule([a["id"] for a in arms], 1)):
        cells = []
        for case in c["cases"]:
            _, rows = workload(case)
            n = 1 if case == "first-get1" else c["samples"] + 1
            samples = [
                {
                    "phase": "warmup" if case != "first-get1" and i == 0 else "timed",
                    "ns": [3, 2],
                    "rows": len(rows),
                    "result_sha256": digest(rows),
                }
                for i in range(n)
            ]
            cells.append(
                {
                    "case": case,
                    "status": "ok",
                    "reason": None,
                    "outcome": "ok",
                    "samples": samples,
                    "maxrss_kib": 10,
                    "batch": None,
                    "fixture": snap(case, n),
                }
            )
        jobs.append(
            {
                "diagnostics": {k: Diagnostics().result() for k in ("worker.py", "fixture.py")},
                "ticks": [[[200, 10], [201, 11]], [[210, 11], [211, 12]]],
                "slot": list(slot),
                "window_ns": [1 + k * 10, 9 + k * 10],
                "cells": cells,
                "fixture_start": guard(1),
                "worker_start": {
                    "guard": guard(0),
                    "installed": locks[slot[-1]],
                    "python": [3, 12, 0],
                    "implementation": "CPython",
                    "interpreter_sha256": "2" * 64,
                },
                "worker_end": {"guard": guard(0), "done": True},
                "fixture_end": snap("first-get1", 0),
            }
        )
    return {
        "schema": VERSION,
        "host": {
            "system": "Linux",
            "machine": "unit",
            "kernel": "unit",
            "cpu_model": "unit",
            "controller_python": "unit",
            "interpreter_sha256": "2" * 64,
        },
        "config": public(c),
        "families": FAMILIES,
        "sources": sources(),
        "cpus": [0, 1, 2],
        "installed_payloads": locks,
        "controller_start": guard(2),
        "controller_end": guard(2),
        "jobs": jobs,
    }


class Corruptions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_config(HERE / "example.json")
        if (HERE / "demo.json").is_file():
            cls.raw = json.loads((HERE / "demo.json").read_text())
        else:
            cls.c["cases"] = ["first-get1", "warm-get1"]
            cls.c["participants"] = cls.c["participants"][:2]
            cls.raw = unit_record(cls.c)

    def test_reference(self):
        self.assertEqual(verify(self.c, self.raw)["unexpected"], 0)

    def test_mutations(self):  # noqa: C901 - independent corruption cases
        for change in (
            "participant",
            "rank",
            "resource",
            "hash",
            "typed",
            "warmup",
            "truncated",
            "source",
            "wire",
            "source-count",
            "lost",
            "fake-unsupported",
            "status",
            "interpreter",
            "wire-boundary",
            "overlap",
            "all-wheel-identities",
            "diagnostic",
            "rss-cap",
            "rss-decrease",
            "host",
            "steal",
        ):
            r = copy.deepcopy(self.raw)
            j = r["jobs"][0]
            x = j["cells"][1]
            if change == "participant":
                r["config"]["participants"][0]["wheels"][0]["version"] = "x"
            elif change == "diagnostic":
                from supervisor import Diagnostics

                d = Diagnostics()
                d.feed(b"synthetic warning")
                j["diagnostics"]["worker.py"] = d.result()
            elif change == "rss-cap":
                x["maxrss_kib"] = 1 + (1 << 20)
            elif change == "rss-decrease":
                x["maxrss_kib"] = 1
            elif change == "steal":
                j["ticks"][1][0][1] = j["ticks"][0][0][1] + (1 << 60)
            elif change == "host":
                r["host"]["cpu_model"] = ""
            elif change == "rank":
                j["slot"][2] += 1
            elif change == "resource":
                j["worker_end"]["guard"]["limits"] = [CAP, 2 * CAP]
            elif change == "hash":
                j["worker_start"]["installed"] = {}
            elif change == "typed":
                x["samples"][0]["result_sha256"] = "0" * 64
            elif change == "warmup":
                x["samples"][0]["phase"] = "timed"
            elif change == "truncated":
                x["samples"].pop()
            elif change == "source":
                r["sources"].pop("fixture.py")
            elif change == "wire":
                x["fixture"]["wire"]["exchanges"] += 1
            elif change == "source-count":
                x["fixture"]["sources"] = 2
            elif change == "lost":
                r["jobs"].pop()
            elif change == "fake-unsupported":
                x.update(
                    status="unsupported", reason="unavailable", outcome="unsupported", samples=[]
                )
                x["fixture"].update(sources=0, wire=expected_wire(x["case"], 0))
            elif change == "status":
                x["outcome"] = "unsupported"
            elif change == "overlap":
                r["jobs"][1]["window_ns"] = list(j["window_ns"])
            elif change == "all-wheel-identities":
                aid = j["slot"][-1]
                name = next(iter(r["installed_payloads"][aid]))
                r["installed_payloads"][aid][name][2] = "f" * 64
                for job in r["jobs"]:
                    if job["slot"][-1] == aid:
                        job["worker_start"]["installed"][name][2] = "f" * 64
            elif change == "interpreter":
                j["worker_start"]["interpreter_sha256"] = "1" * 64
            else:
                j["fixture_end"]["sources"] = 1
            try:
                report = verify(self.c, r)
            except ValueError:
                continue
            self.assertGreater(report["unexpected"], 0, change)


if __name__ == "__main__":
    unittest.main()
