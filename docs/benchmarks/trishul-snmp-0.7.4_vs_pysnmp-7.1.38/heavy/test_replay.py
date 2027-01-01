"""Adversarial replay and mathematical dataset checks, no network or SNMP imports."""

import copy
import json
import sys
import unittest

from design import HERE, PER_TABLE, PREFIX, REP, SENTROOT, TABLES, TOTAL, Hist, operations, row

sys.path.insert(0, str(HERE))  # select heavy replay, not the immutable baseline module
from replay import hist, validate  # noqa: E402


class NumericalProofs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.smoke = json.loads((HERE / "smoke.json").read_bytes())

    def bad(self, mutation):
        d = copy.deepcopy(self.smoke)
        w = d["blocks"][0]["workers"][0]
        mutation(d, w)
        with self.assertRaises((ValueError, KeyError)):
            validate(d)

    def test_smoke(self):
        self.assertEqual(validate(self.smoke)["exchanges"], 21633)

    def test_order(self):
        self.bad(lambda d, w: w.update(arm="E"))

    def test_bad_hash(self):
        self.bad(lambda d, w: w["phases"][1]["fixture"].update(sha256="bad"))

    def test_missing_bulk_reply(self):
        self.bad(lambda d, w: w["phases"][-1]["fixture"].update(tx=201))

    def test_missing_returned(self):
        self.bad(lambda d, w: w["phases"][-1]["client"]["returned"].update(rows=9999))

    def test_socket_reuse(self):
        self.bad(lambda d, w: w["worker_boundary"].update(worker_sources=2))

    def test_wrong_cap(self):
        self.bad(lambda d, w: w["initial"]["guard"].update(as_bytes=[2**31, 2**31]))

    def test_rss(self):
        self.bad(lambda d, w: w["phases"][-1]["client"]["after"]["usage"].__setitem__(1, 2**20 + 1))

    def test_decreasing_peak(self):
        self.bad(lambda d, w: w["final"]["final_memory"]["usage"].__setitem__(1, 1))

    def test_hist_samples(self):
        self.bad(lambda d, w: w["phases"][1]["client"]["wall_hist"]["bins"].pop())

    def test_hist_sum(self):
        self.bad(lambda d, w: w["phases"][-1]["client"]["wall_hist"].update(ns_sum=1))

    def test_empty_phase(self):
        self.bad(lambda d, w: w["phases"].pop())

    def test_late_packet(self):
        self.bad(lambda d, w: d["blocks"][0]["fixture_end"].update(rx=1))

    def test_wrong_wheel(self):
        self.bad(lambda d, w: d["baseline_wheels"].clear())

    def test_dependency_hash(self):
        self.bad(lambda d, w: d["files"].update({"../protocol.py": "wrong"}))

    def test_aborted(self):
        self.bad(lambda d, w: w["phases"][1]["client"].update(complete=False))

    def test_wrong_fixture_cpu(self):
        self.bad(lambda d, w: w["phases"][1]["fixture"]["guard"].update(cpu=99))

    def test_table_coverage(self):
        groups = list(operations("full", 0, "bulkwalk"))
        self.assertEqual(len(groups), TABLES)
        self.assertEqual(
            sorted((r.start, r.stop) for _, _, r in groups),
            [(i, i + PER_TABLE) for i in range(0, TOTAL, PER_TABLE)],
        )
        self.assertEqual(row(0)[0], PREFIX + (1, 1, 1))
        self.assertEqual(row(TOTAL - 1)[0], PREFIX + (200, 5, 1000))
        self.assertEqual(row(TOTAL + REP - 1), (SENTROOT + (REP,), -REP))

    def test_heavy_get_distinct(self):
        g = [i for _, _, rr in operations("full", 0, "get1") for i in rr]
        h = [i for _, _, rr in operations("full", 0, "get10") for i in rr]
        self.assertEqual(len(set(g)), 10000)
        self.assertEqual(g, h)
        self.assertEqual(len({i // PER_TABLE for i in g}), TABLES)

    def test_hist_bounds(self):
        h = Hist()
        for v in [103, 104, 105, 1000, 20000]:
            h.add(v)
        hist(h.result(), 5)
        for v in [103, 104, 105, 1000, 20000]:
            lo = Hist.bucket(v)
            self.assertLessEqual(lo, v)
            self.assertLessEqual(v, Hist.upper(lo))


if __name__ == "__main__":
    unittest.main()
