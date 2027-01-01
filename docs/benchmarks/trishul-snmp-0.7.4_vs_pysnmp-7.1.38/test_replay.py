"""Negative tests against a fresh copy of the real evidence; no network or SNMP imports."""

import copy
import json
import tempfile
import unittest
from pathlib import Path

from replay import HERE, validate, verify_frozen


class RefusesIncompleteOrUnequalData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference = json.loads((HERE / "results.json").read_bytes())

    def bad(self, mutate):
        d = copy.deepcopy(self.reference)
        mutate(d, d["placements"][0]["blocks"][0][0])
        with self.assertRaises((ValueError, KeyError)):
            validate(d)

    def test_omitted_block(self):
        self.bad(lambda d, w: d["placements"][1]["blocks"].pop())

    def test_broken_order(self):
        self.bad(lambda d, w: w.update(arm="E"))

    def test_missing_latency_sample(self):
        self.bad(lambda d, w: w["samples"]["fleet64"].pop())

    def test_missing_cpu_sample(self):
        self.bad(lambda d, w: w["samples"]["get1"][0].pop())

    def test_invalid_latency(self):
        self.bad(lambda d, w: w["samples"]["bulk25"][0].__setitem__(0, -1))

    def test_wrong_affinity(self):
        self.bad(lambda d, w: w["guard_end"].update(cpu=99))

    def test_relaxed_cap(self):
        self.bad(lambda d, w: w["guard"]["as_bytes"].__setitem__(1, 2**31))

    def test_no_cap_guard(self):
        self.bad(lambda d, w: w.update(negative_cap=None))

    def test_payload_drift(self):
        self.bad(lambda d, w: w["packages"]["trishul-snmp"].__setitem__(2, "oops"))

    def test_wrong_wire_shape(self):
        self.bad(lambda d, w: w["wire"]["get10"].update(shapes_sha256="bad"))

    def test_lost_terminator(self):
        self.bad(lambda d, w: w["wire"]["walk200"].update(tx=200))

    def test_many_sockets(self):
        self.bad(lambda d, w: w["wire"]["fleet64"].update(distinct_sources=64))

    def test_extra_packet(self):
        self.bad(lambda d, w: d["placements"][0]["fixture_end"]["wire"].update(rx=1))

    def test_missing_cpu_time(self):
        self.bad(lambda d, w: w.update(usage=[0, 1]))

    def test_harness_drift(self):
        self.bad(lambda d, w: d["files"].update({"run.py": "wrong"}))

    def test_wrong_wheel(self):
        self.bad(lambda d, w: d["wheels"].clear())

    def test_smoke_not_full(self):
        self.bad(lambda d, w: d.update(mode="smoke"))

    def test_plausible_timing_change_breaks_frozen_reference(self):
        d = copy.deepcopy(self.reference)
        d["placements"][0]["blocks"][0][0]["samples"]["get1"][0][0] += 1
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "altered.json"
            raw.write_text(json.dumps(d))
            with self.assertRaisesRegex(ValueError, "frozen evidence checksum"):
                verify_frozen(raw, (HERE / "summary.csv").read_text())

    def test_impossible_client_peak(self):
        self.bad(lambda d, w: w["usage"].__setitem__(1, 1048577))

    def test_impossible_phase_peak(self):
        self.bad(lambda d, w: w["phase_usage"]["first"].__setitem__(1, 1048577))

    def test_decreasing_phase_high_water(self):
        self.bad(
            lambda d, w: w["phase_usage"]["construct"].__setitem__(
                1, w["phase_usage"]["import"][1] - 1
            )
        )

    def test_decreasing_active_high_water(self):
        self.bad(lambda d, w: w["usage"].__setitem__(1, w["phase_usage"]["first"][1] - 1))

    def test_impossible_fixture_peak(self):
        self.bad(lambda d, w: w["fixture_usage"].__setitem__(1, 1048577))

    def test_decreasing_final_fixture_peak(self):
        self.bad(lambda d, w: d["placements"][0]["fixture_end"]["usage"].__setitem__(1, 1))

    def test_impossible_controller_peak(self):
        self.bad(lambda d, w: d["controller"]["usage"].__setitem__(1, 1048577))

    def test_decreasing_process_cpu(self):
        self.bad(
            lambda d, w: w["phase_usage"]["ready"].__setitem__(
                0, w["phase_usage"]["construct"][0] - 1
            )
        )

    def test_unchanged(self):
        self.assertEqual(validate(self.reference)["workers"], 60)


if __name__ == "__main__":
    unittest.main()
