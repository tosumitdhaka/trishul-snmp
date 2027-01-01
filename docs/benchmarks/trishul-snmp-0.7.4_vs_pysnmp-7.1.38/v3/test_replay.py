"""Negative controls on actual checked preflight data (no SNMP traffic)."""

import copy
import json
import unittest
from pathlib import Path

from replay import summary


class TestCheckedPreflight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads((Path(__file__).with_name("preflight.json")).read_text())

    def test_clean(self):
        report = summary(self.raw, "smoke")
        self.assertEqual(9, len(report.strip().splitlines()))
        self.assertIn("authNoPriv,cold,E", report)
        self.assertIn("authPriv,warm,T", report)

    def test_bad_evidence(self):
        def first(data):
            return data["rows"][0]

        edits = {
            "missing process": lambda d: d["rows"].pop(),
            "wrong order": lambda d: d["rows"].reverse(),
            "wrong arm": lambda d: first(d).update(arm="E"),
            "method": lambda d: d["ids"].update({"worker.py": "0" * 64}),
            "kind": lambda d: d.update(kind="full"),
            "runtime": lambda d: first(d)["worker"]["runtime"].update(version="0"),
            "CPU pairing": lambda d: d.update(cpus=[0, 0]),
            "address limit": lambda d: first(d)["worker"]["guard"].update(as_bytes=[0, 0]),
            "fixture cap": lambda d: first(d)["fixture_end"].update(as_bytes=[0, 0]),
            "negative guard": lambda d: first(d)["worker"].update(negative="admitted"),
            "RSS": lambda d: first(d)["worker"]["usage_us_kib"].update(warm=[1, 0]),
            "wrong answer": lambda d: first(d)["worker"]["answer"].update(type="INTEGER"),
            "wrong count": lambda d: first(d)["worker"].update(verified=[1, 0, 2]),
            "error": lambda d: first(d)["worker"].update(errors=1),
            "timeout": lambda d: first(d)["worker"].update(timeouts=1),
            "bad wheel": lambda d: first(d)["worker"]["install"].clear(),
            "optional dependency": lambda d: first(d)["worker"]["install"].pop("cffi"),
            "extra warm request": lambda d: first(d)["wire_levels"]["warm"].append([1, 1]),
            "missing discovery barrier": lambda d: first(d)["wire_levels"].pop("cold"),
            "no secure cold reply": lambda d: first(d)["wire_levels"].update(cold=[[0, 0]]),
            "wrong secured class": lambda d: first(d)["wire_levels"].update(warm=[[3, 3], [3, 3]]),
            "missing time": lambda d: first(d)["worker"]["samples"]["warm"].pop(),
            "wrong units or non-finite": lambda d: first(d)["worker"]["samples"]["warm"][
                0
            ].__setitem__(0, float("nan")),
            "cold clock": lambda d: first(d)["worker"]["samples"].update(cold=[[1, 1]]),
            "CPU counters": lambda d: first(d)["ticks"].__setitem__(1, [[0, 0], [0, 0]]),
        }
        for name, f in edits.items():
            with self.subTest(name=name):
                raw = copy.deepcopy(self.raw)
                f(raw)
                with self.assertRaises((KeyError, ValueError, IndexError)):
                    summary(raw, "smoke")

    def test_unequal_discovery_not_compared(self):
        import csv

        raw = copy.deepcopy(self.raw)
        a = raw["rows"][0]
        a["wire_levels"]["cold"] = [[0, 0]] + a["wire_levels"]["cold"]
        rows = list(csv.DictReader(summary(raw, "smoke").splitlines()))
        affected = [r for r in rows if r["mode"] == a["mode"] and r["case"] == "cold"]
        self.assertEqual(["NA", "NA"], [r["paired_T_E_wall_p50"] for r in affected])
        self.assertEqual(["0", "0"], [r["compared_mixed_pairs"] for r in affected])


if __name__ == "__main__":
    unittest.main()
