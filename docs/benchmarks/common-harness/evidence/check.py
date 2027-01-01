"""Check both shard sets, semantic replay, exact regenerated tables and negative tests offline."""

import hashlib
import io
import json
import sys
import unittest
from pathlib import Path

from unpack import require, unpack

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from configuration import load_config  # noqa: E402
from replay import verify  # noqa: E402
from report import write  # noqa: E402
from test_harness import Corruptions, Design  # noqa: E402


def checks(filename):
    for line in (ROOT / filename).read_text().splitlines():
        h, rel = line.split("  ", 1)
        f = (ROOT / rel).resolve()
        require(f.is_relative_to(ROOT) and hashlib.sha256(f.read_bytes()).hexdigest() == h, rel)


def main():
    checks("design-freeze.sha256")
    checks("evidence.sha256")
    for key, config, csv, wanted in (
        ("six-arm", "example.json", "demo.csv", (48, 50224, 77424, 59752, 424, 56)),
        ("two-arm", "pair.json", "pair-demo.csv", (8, 20, 56, 32, 20, 4)),
    ):
        c = load_config(ROOT / config)
        raw = json.loads(unpack(HERE / key / "manifest.json"))
        stats = verify(c, raw)
        require(
            not stats["unexpected"]
            and (
                stats["jobs"],
                stats["verified_timed_operations"],
                stats["verified_timed_bindings"],
                stats["all_exchanges_including_warmups"],
                stats["cells"]["ok"],
                stats["cells"]["unsupported"],
            )
            == wanted,
            "regenerated totals",
        )
        out = io.StringIO(newline="")
        write(c, raw, out)
        require(out.getvalue().encode() == (ROOT / csv).read_bytes(), "regenerated CSV")
        print(key, json.dumps(stats, sort_keys=True), flush=True)

    # Mutate the genuine compact run (not the full 9 MB transcript repeatedly).
    # Check both complete raw recordings above; the concurrent event/overlap corruptions
    # in Design use deterministic explicit fixtures.
    class PairCorruptions(Corruptions):
        @classmethod
        def setUpClass(cls):
            cls.c = c
            cls.raw = raw

    suite = unittest.TestSuite(
        unittest.defaultTestLoader.loadTestsFromTestCase(x) for x in (Design, PairCorruptions)
    )
    require(unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful(), "negative tests")


if __name__ == "__main__":
    main()
