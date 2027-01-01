"""Offline strict validation and paired p50/p95 summaries for successful completed profiles."""

import argparse
import csv
import hashlib
import io
import json
from collections import Counter
from statistics import median

from spec import CASES, HERE, base, batches, expected_hash, files, schedule


def pos(x):
    return type(x) is int and x > 0


def guard(g, c):
    base.need(
        g["cpu"] == c and g["as_bytes"] == [base.CAP, base.CAP] and pos(g["threads"]),
        "resource cap/CPU affinity",
    )


def usage(u, prior=(0, 0)):
    base.need(
        len(u) == 2
        and all(pos(v) for v in u)
        and u[1] <= base.CAP // 1024
        and all(y >= x for x, y in zip(prior, u, strict=True)),
        "CPU/RSS accounting",
    )


def check(d):
    mode, smoke = d["mode"], d["smoke"]
    base.need(
        mode in ("sender", "listener")
        and type(smoke) is bool
        and d["schema"] == 1
        and d["base"] == base.BASE
        and d["tree"] == base.TREE
        and d["files"] == files(),
        "source identity",
    )
    r = json.loads((HERE.parent / "wheels.lock").read_bytes())
    base.need(d["wheels"] == {x["file"]: x["sha256"] for x in r}, "wheel hashes")
    want = {
        a: {
            x["package"]: [x["version"], *x["payload"]]
            for x in r
            if x["role"] == ("local" if a == "T" else "runtime")
        }
        for a in "TDE"
    }
    ctrl = d["controller"]
    cc = ctrl["guard"]["cpu"]
    guard(ctrl["guard"], cc)
    guard(ctrl["guard_end"], cc)
    base.need(ctrl["negative_cap"] == "ENOMEM", "controller limit")
    usage(ctrl["usage"])
    base.need(
        len(d["placements"]) == (1 if smoke else 2)
        and d["host"]["system"] == "Linux"
        and d["host"]["allowed_cpus"] >= 3,
        "placements/host",
    )
    py = list(map(int, d["host"]["python"].split(".")))
    counts = Counter()
    first = None
    for i, p in enumerate(d["placements"]):
        c, f = p["cpus"]
        base.need(len({c, f, cc}) == 3, "distinct CPUs")
        if first is None:
            first = [c, f]
        base.need([c, f] == (first if i == 0 else first[::-1]), "not CPU-swapped")
        peer = p["peer"]
        guard(peer["guard"], f)
        usage(peer["usage"])
        base.need(peer["packages"] == want["T"] and peer["negative_cap"] == "ENOMEM", "common peer")
        oldp = peer["usage"]
        order = schedule(mode, i, smoke)
        base.need([b["order"] for b in p["blocks"]] == order, "missing/reordered blocks")
        for k, block in enumerate(p["blocks"]):
            base.need("".join(w["arm"] for w in block["workers"]) == order[k], "worker order")
            for w in block["workers"]:
                a = w["arm"]
                h = w["initial"]
                s = w["setup"]
                z = w["final"]
                guard(h["guard"], c)
                guard(s["guard"], c)
                guard(z["guard"], c)
                base.need(
                    h["ready"]
                    and s["setup"]
                    and h["negative_cap"] == "ENOMEM"
                    and z["done"]
                    and z["packages"] == want[a]
                    and z["python"] == py,
                    "worker setup/identity/cap",
                )
                usage(h["usage"])
                usage(s["usage"], h["usage"])
                old = s["usage"]
                ordered = CASES[k % len(CASES) :] + CASES[: k % len(CASES)]
                base.need([q["case"] for q in w["phases"]] == list(ordered), "phase order")
                seq = 1
                for q in w["phases"]:
                    n = q["case"]
                    inform = n.startswith("inform")
                    ns = batches(n, smoke)
                    base.need(len(q["batches"]) == len(ns), "missing batches")
                    for j, (row, count) in enumerate(zip(q["batches"], ns, strict=True)):
                        seqs = list(range(seq, seq + count))
                        seq += count
                        exp = expected_hash(n, seqs)
                        base.need(
                            row["warm"] == (j == 0)
                            and row["seqs"] == row["receipt_seqs"] == seqs
                            and row["wire_hash"] == exp
                            and not row["errors"],
                            "wire delivery identity/count",
                        )
                        base.need(
                            len(row["wire_bytes"]) == count
                            and all(pos(x) and x < 65508 for x in row["wire_bytes"]),
                            "wire byte sizes",
                        )
                        base.need(
                            row["ack_seqs"] == (seqs if inform else [])
                            and len(row["ack_bytes"]) == (count if inform else 0)
                            and all(pos(x) and x < 65508 for x in row["ack_bytes"]),
                            "ACK identity/bytes",
                        )
                        v = row["receipt_ns"]
                        base.need(
                            len(v) == count
                            and all(pos(x) for x in v)
                            and pos(row["batch_receipt_ns"])
                            and row["batch_receipt_ns"] >= max(v),
                            "actual receipt latency",
                        )
                        if mode == "sender":
                            base.need(
                                row["sources"] == 1
                                and row["ack_hash"] == (exp if inform else base.digest([])),
                                "sender ACK/source",
                            )
                            xs = row["api_ns"]
                            bt = row["batch_api_ns"]
                            base.need(
                                len(xs) == count
                                and len(bt) == 2
                                and all(len(x) == 2 and all(pos(y) for y in x) for x in xs)
                                and all(pos(x) for x in bt)
                                and all(bt[i] >= sum(x[i] for x in xs) for i in range(2)),
                                "API interval",
                            )
                        else:
                            base.need(
                                row["sources"] == int(inform)
                                and row["drops"] == ([0, 0] if a == "T" else None),
                                "listener drops/source",
                            )
                            base.need(
                                len(row["ack_ns"]) == (count if inform else 0)
                                and all(pos(x) for x in row["ack_ns"]),
                                "ACK interval",
                            )
                        usage(row["usage"], old)
                        old = row["usage"]
                        ctag = "warm_" if j == 0 else ""
                        counts[ctag + "sent"] += count
                        counts[ctag + "received"] += count
                        counts[ctag + "acks"] += count if inform else 0
                        counts[ctag + "batches"] += 1
                    counts["phases"] += 1
                usage(z["usage"], old)
                bound = w["peer_boundary"]
                guard(bound["guard"], f)
                usage(bound["usage"], oldp)
                oldp = bound["usage"]
                base.need(
                    bound["worker_sources"] == 1 and not bound["late"],
                    "late traffic or socket/source changed",
                )
                base.need(
                    len(w["ticks"]) == 2
                    and all(
                        len(t) == 2 and pos(t[0]) and type(t[1]) is int and 0 <= t[1] <= t[0]
                        for t in w["ticks"]
                    ),
                    "steal ticks",
                )
                counts["workers"] += 1
        end = p["peer_end"]
        guard(end["guard"], f)
        usage(end["usage"], oldp)
        base.need(end["worker_sources"] == 0 and not end["late"], "late peer event")
    return dict(counts)


def values(w, case, metric):
    row = next(q for q in w["phases"] if q["case"] == case)
    bs = row["batches"][1:]
    if metric == "receipt_batch":
        return [b["batch_receipt_ns"] for b in bs]
    if metric == "receipt_event":
        return [v for b in bs for v in b["receipt_ns"]]
    if metric == "api_wall":
        return [v[0] for b in bs for v in b["api_ns"]]
    if metric == "api_cpu":
        return [v[1] for b in bs for v in b["api_ns"]]
    if metric == "api_batch":
        return [b["batch_api_ns"][0] for b in bs]
    if metric == "ack":
        return [v for b in bs for v in b["ack_ns"]]
    raise ValueError(metric)


def summary(d):
    out = []
    arms = "TDE" if d["mode"] == "sender" else "TE"
    mode = d["mode"]
    for i, p in enumerate(d["placements"], 1):
        comparisons = [
            b
            for b in p["blocks"]
            if len(b["workers"]) == len(arms) and len(set(b["order"])) == len(arms)
        ]
        controls = [b for b in p["blocks"] if len(set(b["order"])) == 1]
        for case in CASES:
            metrics = ["receipt_batch", "receipt_event"]
            if mode == "sender":
                metrics += ["api_wall", "api_cpu", "api_batch"]
            elif case.startswith("inform"):
                metrics += ["ack"]
            for metric in metrics:
                for stat, fn in (("p50", median), ("p95", base.q95)):
                    m = [
                        {w["arm"]: fn(values(w, case, metric)) for w in b["workers"]}
                        for b in comparisons
                    ]
                    for a in arms:
                        rr = [z[a] / z["T"] for z in m]
                        drift = max(
                            max(v[0] / v[1], v[1] / v[0])
                            for v in (
                                [fn(values(w, case, metric)) for w in b["workers"]]
                                for b in controls
                                if b["order"] == a * 2
                            )
                        )
                        out.append(
                            dict(
                                mode=mode,
                                placement=i,
                                case=case,
                                metric=metric,
                                stat=stat,
                                arm=a,
                                median_ns=round(median(z[a] for z in m), 1),
                                ratio_over_T=round(median(rr), 5),
                                min_ratio=round(min(rr), 5),
                                max_ratio=round(max(rr), 5),
                                slower=sum(v > 1 for v in rr),
                                pairs=len(rr),
                                same_build_max=round(drift, 5),
                            )
                        )
    return out


def csvtext(d):
    rows = summary(d)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def shard_names(root=HERE):
    index = json.loads((root / "raw-index.json").read_bytes())
    base.need(
        index["schema"] == 1 and set(index["profiles"]) == {"sender", "listener"}, "raw index"
    )
    names = []
    for m, p in index["profiles"].items():
        for i, place in enumerate(p["metadata"]["placements"]):
            for j, b in enumerate(place["blocks"]):
                expected = [
                    f"raw/{m}-p{i + 1}-b{j + 1}-part{k + 1}.json"
                    for k in range((len(b["order"]) + 1) // 2)
                ]
                base.need(b["parts"] == expected, "raw shard schedule/paths")
                names.extend(expected)
    base.need(len(names) == len(set(names)), "duplicate shard")
    return names


def load_raw(mode, root=HERE):
    shard_names(root)
    index = json.loads((root / "raw-index.json").read_bytes())["profiles"][mode]
    doc = index["metadata"]
    for place in doc["placements"]:
        for block in place["blocks"]:
            block["workers"] = []
            for n in block.pop("parts"):
                part = json.loads((root / n).read_bytes())
                base.need(type(part) is list and 1 <= len(part) <= 2, "invalid shard")
                block["workers"].extend(part)
    raw = (base.pack(doc).replace('{"arm":', '\n{"arm":') + "\n").encode()
    base.need(
        len(raw) == index["raw_bytes"] and hashlib.sha256(raw).hexdigest() == index["raw_sha256"],
        "original raw SHA/length mismatch",
    )
    return doc


def evidence_names():
    return {
        "raw-index.json",
        "workloads.json",
        "diagnostics.json",
        "sender-smoke.json",
        "listener-smoke.json",
        "sender.csv",
        "listener.csv",
        *shard_names(),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference", action="store_true")
    p.add_argument("--write-csv", action="store_true")
    a = p.parse_args()
    names = evidence_names()
    if a.reference:
        hashes = json.loads((HERE / "evidence.sha256.json").read_bytes())
        base.need(set(hashes) == names, "evidence completeness")
        for n, h in hashes.items():
            base.need(hashlib.sha256((HERE / n).read_bytes()).hexdigest() == h, "SHA mismatch " + n)
    for mode in ("sender", "listener"):
        for smoke in (True, False):
            n = mode + ("-smoke" if smoke else "")
            d = json.loads((HERE / f"{n}.json").read_bytes()) if smoke else load_raw(mode)
            base.need(d["mode"] == mode and d["smoke"] == smoke, "wrong evidence")
            print(n, json.dumps(check(d), sort_keys=True))
            if not smoke:
                csv = csvtext(d)
                f = HERE / f"{mode}.csv"
                if a.write_csv:
                    with f.open("x", newline="") as out:
                        out.write(csv)
                if a.reference:
                    base.need(f.read_bytes() == csv.encode(), "CSV replay mismatch")


if __name__ == "__main__":
    main()
