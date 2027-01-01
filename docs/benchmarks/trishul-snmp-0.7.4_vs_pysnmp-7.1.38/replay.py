"""Strict offline validator, paired summaries and same-arm drift. No SNMP dependencies."""

import argparse
import csv
import hashlib
import io
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import median

from protocol import (
    ARMS,
    BASE,
    CAP,
    COLD,
    HOT,
    TREE,
    expected_rows,
    need,
    q95,
    schedule,
    stamps,
    wire,
    wire_summary,
)

HERE = Path(__file__).resolve().parent


def positive(x):
    return type(x) is int and x > 0


def guard(o, c):
    need(
        set(o) == {"cpu", "as_bytes", "threads"}
        and o["cpu"] == c
        and o["as_bytes"] == [CAP, CAP]
        and positive(o["threads"]),
        "resource guard",
    )


def usage(x):
    need(
        isinstance(x, list) and len(x) == 2 and all(positive(n) for n in x) and x[1] <= CAP // 1024,
        "CPU/RSS out of range",
    )


def usage_sequence(points):
    """Linux ru_maxrss in KiB and cumulative CPU use cannot decrease within one process."""
    prev = [0, 0]
    for point in points:
        usage(point)
        need(
            all(y >= x for x, y in zip(prev, point, strict=True)),
            "decreasing CPU or high-water RSS",
        )
        prev = point


def client_usage(w):
    need(set(w["phase_usage"]) == {"baseline", *COLD}, "cold phase memory")
    usage_sequence([w["phase_usage"][n] for n in ("baseline", *COLD)] + [w["usage"]])


def validate(d):
    need(
        d["schema"] == 1 and d["mode"] == "full" and d["base"] == BASE and d["tree"] == TREE,
        "not a full study of the measured source",
    )
    need(d["files"] == stamps(), "collection source changed")
    lock = json.loads((HERE / "wheels.lock").read_text())
    need(d["wheels"] == {r["file"]: r["sha256"] for r in lock}, "wheel identity")
    want = {
        a: {
            r["package"]: [r["version"], *r["payload"]]
            for r in lock
            if r["role"] == ("local" if a == "T" else "runtime")
        }
        for a in ARMS
    }
    need(all(len(v) > 0 for v in want.values()), "empty lock")
    need(len(d["placements"]) == 2, "two placements required")
    host = d["host"]
    need(host["system"] == "Linux" and host["cpu_count_available"] >= 3, "host")
    py = [int(i) for i in host["python"].split(".")]
    need(len(py) == 3 and all(type(x) is int for x in py), "Python version")
    need(datetime.fromisoformat(d["begin"]) <= datetime.fromisoformat(d["end"]), "timestamps")
    controller = d["controller"]
    cc = controller["guard"]["cpu"]
    guard(controller["guard"], cc)
    guard(controller["guard_end"], cc)
    usage(controller["usage"])
    need(controller["negative_cap"] == "ENOMEM", "controller cap")
    prev = None
    totals = Counter()
    for i, p in enumerate(d["placements"]):
        cp, fp = p["cpus"]
        need(
            len({cp, fp, cc}) == 3 and all(type(x) is int and x >= 0 for x in (cp, fp, cc)),
            "CPU placement",
        )
        if i:
            need(prev == [fp, cp], "CPUs not swapped")
        prev = p["cpus"]
        fx = p["fixture"]
        guard(fx["guard"], fp)
        need(fx["negative_cap"] == "ENOMEM" and fx["packages"] == want["T"], "fixture identity")
        need(len(p["blocks"]) == len(schedule(i)), "incomplete block count")
        old = [0, 0]
        for k, (block, seq) in enumerate(zip(p["blocks"], schedule(i), strict=True)):
            need("".join(w["arm"] for w in block) == seq, "wrong block order")
            for w in block:
                a = w["arm"]
                need(
                    w["packages"] == want[a]
                    and w["python"] == py
                    and w["negative_cap"] == "ENOMEM",
                    "worker identity",
                )
                guard(w["guard"], cp)
                guard(w["guard_end"], cp)
                guard(w["fixture_guard"], fp)
                client_usage(w)
                usage(w["fixture_usage"])
                need(
                    len(w["cold_total"]) == 2 and all(positive(v) for v in w["cold_total"]),
                    "cold interval",
                )
                for ix in range(2):
                    need(
                        w["cold_total"][ix] >= sum(w["samples"][n][0][ix] for n in COLD),
                        "cold total vs stages",
                    )
                need(
                    all(y >= x for x, y in zip(old, w["fixture_usage"])), "fixture accounting reset"
                )
                old = w["fixture_usage"]
                need(
                    len(w["ticks"]) == 2
                    and all(
                        len(s) == 2
                        and all(type(v) is int for v in s)
                        and 0 <= s[1] <= s[0]
                        and s[0] > 0
                        for s in w["ticks"]
                    ),
                    "steal/elapsed ticks",
                )
                need(positive(w["launch_wall_ns"]), "launch wall time")
                need(set(w["samples"]) == set(COLD) | set(HOT), "missing/unexpected case")
                need(set(w["wire"]) == {"first", *HOT}, "missing wire case")
                for n in [*COLD, *HOT]:
                    xs = w["samples"][n]
                    warm, count = HOT.get(n, (0, 1))
                    need(
                        len(xs) == count
                        and all(
                            type(x) is list and len(x) == 2 and all(positive(v) for v in x)
                            for x in xs
                        ),
                        "invalid timing vector",
                    )
                    if n in w["wire"]:
                        need(w["wire"][n] == wire(n, warm + count), "incorrect request transcript")
                        totals["timed_calls_or_batches"] += count
                        totals["timed_requests"] += wire(n, count)["rx"]
                        totals["timed_rows"] += len(expected_rows(n)) * count
                        totals["warmup_requests"] += wire(n, warm)["rx"]
                    totals["timed_stages"] += count
                totals["workers"] += 1
        end = p["fixture_end"]
        guard(end["guard"], fp)
        usage_sequence([old, end["usage"]])
        need(end["wire"] == wire_summary({}, 0, 0), "trailing fixture traffic")
    return dict(totals)


def obs(w, n, metric):
    if n == "launch":
        return [w["launch_wall_ns"]]
    if n == "cold_total":
        return [w["cold_total"][0 if metric == "wall" else 1]]
    i = 0 if metric == "wall" else 1
    return [x[i] for x in w["samples"][n]]


def rows(d):
    result = []
    for placement, p in enumerate(d["placements"], 1):
        comparisons = [x for x in p["blocks"] if len(x) == 3]
        controls = [x for x in p["blocks"] if len(x) == 2]
        for n in ["launch", *COLD, "cold_total", *HOT]:
            for metric in ("wall",) if n == "launch" else ("wall", "cpu"):
                for stat, fn in (("p50", median), ("p95", q95)):
                    if stat == "p95" and HOT.get(n, (0, 1))[1] < 20:
                        continue
                    m = [{w["arm"]: fn(obs(w, n, metric)) for w in b} for b in comparisons]
                    for arm in ARMS:
                        other = [z for z in controls if z[0]["arm"] == arm]
                        ctr = [fn(obs(x[0], n, metric)) / fn(obs(x[1], n, metric)) for x in other]
                        drift = max(max(v, 1 / v) for v in ctr)
                        v = median(z[arm] for z in m)
                        ratios = [z[arm] / z["T"] for z in m]
                        result.append(
                            dict(
                                placement=placement,
                                case=n,
                                metric=metric,
                                stat=stat,
                                arm=arm,
                                median_ns=round(v, 1),
                                paired_over_T=round(median(ratios), 5),
                                paired_min=round(min(ratios), 5),
                                paired_max=round(max(ratios), 5),
                                arm_slower_than_T=sum(r > 1 for r in ratios),
                                pairs=len(m),
                                max_same_build_symmetric=round(drift, 5),
                                control_pairs=len(ctr),
                                typical_rows_per_second=(
                                    round(1e9 * len(expected_rows(n)) / v, 2)
                                    if stat == "p50" and metric == "wall" and n in HOT
                                    else ""
                                ),
                            )
                        )
    return result


def render(d):
    rr = rows(d)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rr[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rr)
    return buf.getvalue()


def contents(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_frozen(raw, output):
    hashes = json.loads((HERE / "evidence.sha256.json").read_text())
    need(
        set(hashes) == {"results.json", "summary.csv", "preflight.json"}
        and contents(raw) == hashes["results.json"]
        and all(contents(HERE / n) == hashes[n] for n in ("summary.csv", "preflight.json")),
        "frozen evidence checksum",
    )
    need(output.encode() == (HERE / "summary.csv").read_bytes(), "CSV replay mismatch")
    audit = json.loads((HERE / "preflight.json").read_bytes())
    need(audit["mode"] == "smoke" and audit["files"] == stamps(), "wrong parity preflight")
    (place,) = audit["placements"]
    (group,) = place["blocks"]
    need([w["arm"] for w in group] == list(ARMS), "expected three smoke arms")
    usage(audit["controller"]["usage"])
    usage_sequence([w["fixture_usage"] for w in group] + [place["fixture_end"]["usage"]])
    for w in group:
        client_usage(w)
        need(w["wire"] == {n: wire(n, 1) for n in ["first", *HOT]}, "preflight transcript")
        guard(w["guard"], place["cpus"][0])
        guard(w["guard_end"], place["cpus"][0])
        need(w["negative_cap"] == "ENOMEM", "smoke cap")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("raw", nargs="?", type=Path, default=HERE / "results.json")
    p.add_argument("--write-csv", type=Path, help="new file; refuses overwrite")
    p.add_argument(
        "--reference",
        action="store_true",
        help="verify checked-in checksums and byte-identical CSV",
    )
    a = p.parse_args()
    d = json.loads(a.raw.read_bytes())
    t = validate(d)
    out = render(d)
    if a.reference:
        verify_frozen(a.raw, out)
    if a.write_csv:
        with a.write_csv.open("x", newline="") as f:
            f.write(out)
    print(json.dumps(t, sort_keys=True))


if __name__ == "__main__":
    main()
