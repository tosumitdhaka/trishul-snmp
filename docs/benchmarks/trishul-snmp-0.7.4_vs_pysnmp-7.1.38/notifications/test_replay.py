"""Negative replay and raw-reassembly checks; no network or SNMP dependencies."""

import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from replay import check, load_raw, shard_names
from spec import HERE


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = json.loads((HERE / "sender-smoke.json").read_bytes())
        cls.listener = json.loads((HERE / "listener-smoke.json").read_bytes())

    def bad(self, fn, listener=False):
        d = copy.deepcopy(self.listener if listener else self.base)
        w = d["placements"][0]["blocks"][0]["workers"][0]
        b = w["phases"][0]["batches"][0]
        with self.assertRaises((ValueError, KeyError)):
            fn(d, w, b)
            check(d)

    def test_smoke(self):
        self.assertEqual(check(self.base)["received"], 84)
        self.assertEqual(check(self.listener)["received"], 56)

    def test_wrong_receipt(self):
        self.bad(lambda d, w, b: b["receipt_seqs"].__setitem__(0, 99))

    def test_wrong_hash(self):
        self.bad(lambda d, w, b: b.update(wire_hash="bad"))

    def test_bad_ack(self):
        self.bad(lambda d, w, b: b.update(ack_seqs=[1]))

    def test_wrong_source(self):
        self.bad(lambda d, w, b: b.update(sources=2))

    def test_drops(self):
        self.bad(lambda d, w, b: b.update(drops=[1, 0]), listener=True)

    def test_decreasing_usage(self):
        self.bad(lambda d, w, b: b.update(usage=[1, 1]))

    def test_over_rss(self):
        self.bad(lambda d, w, b: b["usage"].__setitem__(1, 2**20 + 1))

    def test_wrong_affinity(self):
        self.bad(lambda d, w, b: w["final"]["guard"].update(cpu=99))

    def test_relaxed_cap(self):
        self.bad(lambda d, w, b: w["initial"]["guard"].update(as_bytes=[2**31, 2**31]))

    def test_missing_phase(self):
        self.bad(lambda d, w, b: w["phases"].pop())

    def test_missing_batch(self):
        self.bad(lambda d, w, b: w["phases"][0]["batches"].pop())

    def test_zero_latency(self):
        self.bad(lambda d, w, b: b["receipt_ns"].__setitem__(0, 0))

    def test_invalid_batch_latency(self):
        self.bad(lambda d, w, b: b.update(batch_receipt_ns=1))

    def test_bad_wire_bytes(self):
        self.bad(lambda d, w, b: b.update(wire_bytes=[0]))

    def test_bad_api_clock(self):
        self.bad(lambda d, w, b: b["api_ns"][0].__setitem__(0, 0))

    def test_worker_socket_changed(self):
        self.bad(lambda d, w, b: w["peer_boundary"].update(worker_sources=2))

    def test_late(self):
        self.bad(lambda d, w, b: d["placements"][0]["peer_end"].update(late=["late"]))

    def test_wrong_wheels(self):
        self.bad(lambda d, w, b: d["wheels"].clear())

    def test_bad_source_hash(self):
        self.bad(lambda d, w, b: d["files"].update({"run.py": "bad"}))

    def test_complete_original_raw(self):
        self.assertEqual(check(load_raw("sender"))["received"], 23040)
        self.assertEqual(check(load_raw("listener"))["received"], 18432)

    def test_shard_tamper(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            shutil.copyfile(HERE / "raw-index.json", p / "raw-index.json")
            shutil.copytree(HERE / "raw", p / "raw")
            first = p / next(n for n in shard_names(p) if n.startswith("raw/sender-"))
            data = json.loads(first.read_bytes())
            data[0]["phases"][0]["batches"][1]["receipt_ns"][0] += 1
            first.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "original raw SHA/length"):
                load_raw("sender", p)

    def test_path_tamper(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            data = json.loads((HERE / "raw-index.json").read_bytes())
            data["profiles"]["sender"]["metadata"]["placements"][0]["blocks"][0]["parts"][0] = (
                "../oops"
            )
            (p / "raw-index.json").write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "raw shard schedule"):
                shard_names(p)


if __name__ == "__main__":
    unittest.main()
