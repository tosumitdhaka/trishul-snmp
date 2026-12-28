"""Regression checks for the offline responder microbenchmarks."""

from dataclasses import replace
from unittest.mock import patch

import pytest

from scripts import benchmark_hotpaths as bench
from trishul_snmp.responder.server import V2cResponder
from trishul_snmp.types import NULL_VALUE, IntegerValue
from trishul_snmp.wire.message import SNMP_V2C_VERSION, SnmpMessage, encode_message
from trishul_snmp.wire.pdu import Pdu, PduType, RawVarBind


def test_fit_encodes_reference_only_outside_timing() -> None:
    oid = (1, 3, 6, 1, 2, 1, 1, 7, 0)
    value = IntegerValue(72)
    responder = V2cResponder(objects=[(oid, value)])
    request = SnmpMessage(
        SNMP_V2C_VERSION, "public", Pdu(PduType.GET, 17, 0, 0, (RawVarBind(oid, NULL_VALUE),))
    )
    expected = replace(request, pdu=Pdu(PduType.RESPONSE, 17, 0, 0, (RawVarBind(oid, value),)))
    # The live builder owns serialization. Only the independently constructed
    # reference may pass through the benchmark module's encoder.
    with patch.object(bench, "encode_message", wraps=encode_message) as reference_encode:
        result = bench._bench_reply(responder, request, expected, 4096)
    reference_encode.assert_called_once_with(expected)
    assert result["reply_bytes"] == len(encode_message(expected))
    assert result["reply_varbinds"] == 1
    assert len(result["runs"]) == 5
    for run in result["runs"]:
        assert run["p95_us"] >= run["median_us"]
        assert run["peak_bytes"] > 0


def test_capped_rejects_a_shorter_than_necessary_prefix_before_timing() -> None:
    oid = (1, 3, 6, 1, 4, 1, 99999, 1)
    rows = tuple(RawVarBind((*oid, i), IntegerValue(i)) for i in range(751, 776))
    request = SnmpMessage(
        SNMP_V2C_VERSION, "public", Pdu(PduType.GET_BULK, 1, 0, 25, (RawVarBind(oid, NULL_VALUE),))
    )
    expected = replace(request, pdu=Pdu(PduType.RESPONSE, 1, 0, 0, rows))
    short = encode_message(replace(expected, pdu=replace(expected.pdu, varbinds=rows[:1])))
    responder = V2cResponder(max_response_bytes=484)
    with (
        patch.object(responder, "_build_response_bytes", return_value=short),
        patch.object(bench.time, "perf_counter_ns") as timer,
        pytest.raises(ValueError, match="another varbind fits"),
    ):
        bench._bench_reply(responder, request, expected, 484, capped=True)
    timer.assert_not_called()
