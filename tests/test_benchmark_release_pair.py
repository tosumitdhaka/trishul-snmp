"""Check the common release comparison driver without running network workloads."""

import pytest

from scripts import benchmark_release_pair as bench


def test_mib_proofs_and_module_reads() -> None:
    results = bench.mib_cases(measure=False)
    assert results["mib_import"]["proof"] == (["BENCH-8-MIB::mode"], "ready")
    assert results["mib_scalar"]["proof"] == "BENCH-8-MIB::mode.0"
    assert {name: row["module_reads"] for name, row in results.items()} == {
        "mib_filtered": 1,
        "mib_import": 6,
        "mib_filter_miss": 10,
        "mib_qualified_miss": 10,
        "mib_scalar": 10,
    }
    assert all(row["repeat_reads"] == 0 and not row["ns"] for row in results.values())


def test_sync_sample_mismatch_aborts_run() -> None:
    replies = iter([b"ok", b"wrong", b"ok"])
    with pytest.raises(ValueError, match="changed at sample 1"):
        bench.time_sync(lambda: next(replies), b"ok", 2, warmups=0)


@pytest.mark.asyncio
async def test_network_sample_mismatch_aborts_run() -> None:
    replies = iter([1, 1, 2, 1])

    async def action() -> int:
        return next(replies)

    with pytest.raises(ValueError, match="changed at sample 2"):
        await bench.time_action(action, lambda n: n, 3, warmups=0)
