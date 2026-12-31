"""The four-wheel schedule, semantic comparability and strict offline replay."""

import hashlib
import itertools
from collections import Counter
from copy import deepcopy

import pytest

from scripts import benchmark_quartet as q


def raw_study():
    h = hashlib.sha256(b"fixture").hexdigest()
    arms = {
        a: {
            "commit": q.TAGS.get(a, ("a" if a == "X" else "b") * 40),
            "version": q.VERSIONS[a],
            "wheel": q.PUBLISHED_WHEELS.get(a, h),
            "package": h,
        }
        for a in q.ARMS
    }
    clock = itertools.count(1, 2)

    def report(arm, n):
        start = next(clock)
        return {
            "arm": arm,
            "identity": dict(arms[arm]),
            "probe": h,
            "affinity": [1],
            "start": start,
            "end": start + 1,
            "cpu_ticks": [0] * 8,
            "sched_delta": [10, 0, 1],
            "cases": {
                "normal": {"fixture": "normal", "proof": h, "wall": [20] * n, "cpu": [10] * n},
                "distinct": "unsupported"
                if arm == "A"
                else {
                    "fixture": "fixed" if arm == "Y" else "previous",
                    "proof": h,
                    "wall": [20] * n,
                    "cpu": [10] * n,
                },
            },
        }

    return {
        "format": q.FORMAT,
        "runner": h,
        "helper": h,
        "probe": h,
        "cpu": 1,
        "hash_seed": 0,
        "python": "3.10.0",
        "os": "Linux",
        "machine": "aarch64",
        "samples": 3,
        "arms": arms,
        "preflight": {a: report(a, 0) for a in q.ARMS},
        "blocks": [[report(a, 3) for a in order] for order in q.ORDERS],
    }


def test_schedule_and_ratios():
    full = [block for block in q.ORDERS if len(block) == 4]
    assert len(set(full)) == 8 and all(block[::-1] in full for block in full)
    assert all(Counter(slot) == dict.fromkeys(q.ARMS, 2) for slot in zip(*full, strict=True))
    assert Counter(x for x in q.ORDERS if len(x) == 2) == {"AA": 4, "XX": 4}
    summary = q.replay(raw_study())
    normal = summary["normal"]
    assert normal["paired_ratios"]["Y/X"]["cpu_p95"] == [1.0] * 8
    assert len(normal["same_build_drift"]["X"]) == 4
    assert normal["median_of_launch_quantiles_ns"]["B"]["wall_p50"] == 20
    mixed = summary["distinct"]["paired_ratios"]
    assert mixed["Y/X"] == mixed["B/A"] == "incomparable"
    assert mixed["X/B"]["wall_p50"] == [1.0] * 8


def test_preflight_rejects_mismatched_proof_before_measurement():
    raw = raw_study()
    raw["preflight"]["Y"]["cases"]["normal"]["proof"] = "1" * 64
    with pytest.raises(ValueError, match="different proof for same fixture"):
        q.preflight(raw)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("arm", "B"),
        ("identity", {}),
        ("probe", "f" * 64),
        ("affinity", [True]),
        ("start", 1),
        ("end", 0),
        ("cpu_ticks", None),
        ("sched_delta", [0, -1, 2]),
        ("cases", {}),
    ],
)
def test_rejects_invalid_or_overlapping_worker(key, value):
    raw = raw_study()
    raw["blocks"][0][0][key] = value
    with pytest.raises(ValueError):
        q.replay(raw)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("cpu", []),
        ("wall", [-1, 100, 100]),
        ("wall", [True] * 3),
        ("proof", "0" * 64),
        ("fixture", "silent-change"),
        ("proof", ""),
        ("cpu", [float("nan")] * 3),
    ],
)
def test_rejects_invalid_or_incomparable_timed_evidence(key, value):
    raw = raw_study()
    raw["blocks"][-1][-1]["cases"]["normal"][key] = value
    with pytest.raises(ValueError):
        q.replay(raw)


@pytest.mark.parametrize(
    ("arm", "key", "value"),
    [
        ("A", "wheel", "f" * 64),
        ("B", "commit", "b" * 40),
        ("X", "version", "0.7.3"),
        ("Y", "commit", "a" * 40),
        ("X", "package", ""),
    ],
)
def test_rejects_wrong_build(arm, key, value):
    raw = raw_study()
    raw["arms"][arm][key] = value
    with pytest.raises(ValueError):
        q.replay(raw)


def test_missing_controls_extra_workers_changed_capability():
    raw = raw_study()
    missing = deepcopy(raw)
    missing["blocks"].pop()
    extra = deepcopy(raw)
    extra["blocks"][0].append(extra["blocks"][0][0])
    raw["blocks"][0][0]["cases"]["normal"] = "unsupported"
    for data in (raw, missing, extra):
        with pytest.raises(ValueError):
            q.replay(data)


@pytest.mark.parametrize("change_at", [1, 2, 3])
def test_warmup_and_every_timed_result_verified(change_at):
    inputs = [b"ok"] * 4
    inputs[change_at] = b"wrong"
    it = iter(inputs)
    with pytest.raises(ValueError, match="changed proof"):
        q.measure(lambda: next(it), bytes, 2)
