"""Check distributable text artifact bytes plus canonical replay CSV and results doc."""

import csv
import hashlib
import io
import json
from pathlib import Path

from common import HERE, b
from replay import table
from report import write_report
from summarize import summary


def csv_bytes(rows):
    stream = io.StringIO()
    out = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
    out.writeheader()
    out.writerows(rows)
    return stream.getvalue().encode()


def main():
    lock = json.loads((HERE / "evidence.sha256.json").read_text())
    required = {"smoke.json", "full.json", "full.csv", "paired.csv", "RESULTS.md", "workload.json"}
    b.need(required <= set(lock), "incomplete artifact inventory")
    for n, sha in lock.items():
        b.need(
            Path(n).name == n and hashlib.sha256((HERE / n).read_bytes()).hexdigest() == sha,
            "file digest: " + n,
        )
    dat = json.loads((HERE / "full.json").read_text())
    table(json.loads((HERE / "smoke.json").read_text()))
    b.need((HERE / "full.csv").read_bytes() == csv_bytes(table(dat)), "trial CSV mismatch")
    b.need((HERE / "paired.csv").read_bytes() == csv_bytes(summary(dat)), "paired CSV mismatch")
    b.need((HERE / "RESULTS.md").read_text() == write_report(dat), "report mismatch")
    print(f"Verified {len(lock)} file hashes; both matrices, CSVs and Markdown re-created.")


if __name__ == "__main__":
    main()
