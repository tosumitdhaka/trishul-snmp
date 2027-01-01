"""Run with: python -m unittest discover -s collector -p test_replay.py"""

# ruff: noqa: PT009, PT027 - the offline suite has no pytest dependency
import copy
import json
import os
import unittest
from pathlib import Path

from replay import table, validate


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(
            os.environ.get("COLLECTOR_TEST_EVIDENCE", Path(__file__).with_name("smoke.json"))
        )
        cls.data = json.loads(path.read_text())

    def rejected(self, mutate):
        d = copy.deepcopy(self.data)
        mutate(d)
        with self.assertRaises((ValueError, KeyError, TypeError)):
            validate(d)

    def test_complete(self):
        self.assertEqual(len(table(self.data)), 2 * len(self.data["runs"]))

    def test_missing_phase(self):
        self.rejected(lambda d: d["runs"][0]["phases"].pop())

    def test_wrong_wheel(self):
        self.rejected(lambda d: d["wheels"].popitem())

    def test_wrong_role(self):
        self.rejected(lambda d: d["runs"][0].update(arm="D"))

    def test_uncapped_peer(self):
        self.rejected(lambda d: d["runs"][0]["peer"]["guard"]["limits"].update(as_bytes=[1, 2]))

    def test_external_affinity(self):
        self.rejected(lambda d: d["runs"][0]["os_after"][0].update(thread_cpu_sets=[[0, 1]]))

    def test_equal_counts_wrong_order(self):
        self.rejected(lambda d: d["runs"][0]["phases"][0]["worker"]["received"].reverse())

    def test_lost_notice(self):
        self.rejected(lambda d: d["runs"][0]["phases"][0]["worker"]["received"].pop())

    def test_false_typed_notice(self):
        self.rejected(lambda d: d["runs"][0]["phases"][0]["worker"].update(trap_digest="0" * 64))

    def test_false_typed_poll(self):
        self.rejected(lambda d: d["runs"][0]["phases"][0]["worker"].update(poll_digest="0" * 64))

    def test_missing_wire(self):
        self.rejected(lambda d: d["runs"][0]["phases"][0]["peer"]["polls"].pop())

    def test_receipt_before_send(self):
        self.rejected(
            lambda d: d["runs"][0]["phases"][0]["worker"]["received"][0].__setitem__(1, 0)
        )

    def test_stale_rss(self):
        self.rejected(lambda d: d["runs"][0]["phases"][0]["worker"]["rss"][1].__setitem__(0, 0))

    def test_missing_late_drop(self):
        self.rejected(
            lambda d: d["runs"][0]["phases"][0]["worker"]["public_drops"].__setitem__(1, 1)
        )

    def test_sample_above_cap(self):
        self.rejected(
            lambda d: d["runs"][0]["phases"][0]["worker"]["rss"][0].__setitem__(1, 1048577)
        )

    def test_peak_above_cap(self):
        self.rejected(
            lambda d: d["runs"][0]["phases"][0]["worker"]["usage"].__setitem__(1, 1048577)
        )

    def test_worker_cumulative_cpu_decrease(self):
        self.rejected(lambda d: d["runs"][0]["worker_end"]["usage"].__setitem__(0, 0))

    def test_peer_cumulative_rss_decrease(self):
        self.rejected(lambda d: d["runs"][0]["peer_end"]["usage"].__setitem__(1, 1))

    def test_phase_peak_disagrees_with_getrusage(self):
        self.rejected(lambda d: d["runs"][0]["phases"][0]["worker"].update(peak_rss_kib=1))

    def test_duplicate_on_wire(self):
        self.rejected(
            lambda d: d["runs"][0]["phases"][0]["peer"]["polls"].append(
                d["runs"][0]["phases"][0]["peer"]["polls"][0]
            )
        )


if __name__ == "__main__":
    unittest.main()
