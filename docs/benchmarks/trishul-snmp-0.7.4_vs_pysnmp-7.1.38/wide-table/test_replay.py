"""Negative proofs against accepted smoke output; no live socket or product import."""

# ruff: noqa: PT027 -- dependency-free CLI uses stdlib unittest
import copy
import unittest
from pathlib import Path

from replay import replay
from support import load_raw


class Negative(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_raw(Path(__file__).resolve().parent / "smoke.json")

    def fails(self, f):
        data = copy.deepcopy(self.data)
        f(data, data["placements"][0]["trials"][0]["cases"][1])
        with self.assertRaises((ValueError, KeyError, StopIteration, TypeError, IndexError)):
            replay(data)

    def test_extra_datagram(self):
        self.fails(lambda d, c: c["fixture"]["datagrams"].update(rx=2))

    def test_wrong_peer_count(self):
        self.fails(lambda d, c: c["fixture"]["datagrams"].update(sources=2))

    def test_late_packet(self):
        self.fails(lambda d, c: d["placements"][0]["trials"][0]["drain"]["idle"].update(rx=1))

    def test_memory(self):
        self.fails(lambda d, c: c["client"]["end_kib"].update(VmRSS=2**21))

    def test_nonmonotone_peak(self):
        self.fails(lambda d, c: c["client"]["end_usage"].__setitem__(1, 1))

    def test_missing_column(self):
        self.fails(lambda d, c: c["client"]["result"]["column_counts"].__setitem__(2, 0))

    def test_type_mix(self):
        self.fails(lambda d, c: c["client"]["result"]["type_counts"].update(OCTETS=0))

    def test_lex_digest(self):
        self.fails(lambda d, c: c["client"]["result"].update(sha256="0" * 64))

    def test_boundary(self):
        self.fails(lambda d, c: c["fixture"]["wire"].update(terminal_sentinel=None))

    def test_wire(self):
        self.fails(lambda d, c: c["fixture"]["wire"].update(request_cursor_sha256="0" * 64))

    def test_arm(self):
        self.fails(lambda d, c: d["placements"][0]["trials"][0].update(arm="D"))

    def test_missing_trial(self):
        self.fails(lambda d, c: d["placements"][0]["trials"].pop())

    def test_affinity(self):
        self.fails(lambda d, c: c["client"]["guard"].update(cpu=-1))

    def test_package(self):
        self.fails(lambda d, c: d["placements"][0]["fixture"]["header"].update(packages={}))


if __name__ == "__main__":
    unittest.main()
