from __future__ import annotations

import json

from trishul_snmp.cli.output import (
    render_notification_event,
    render_request_id,
    render_response,
    render_v1_trap_timestamp,
    render_walk,
)
from trishul_snmp.mib.models import MibMemberRef
from trishul_snmp.notify.events import NotificationEvent, NotificationMemberBinding
from trishul_snmp.types import ErrorStatus, IntegerValue, Response, VarBind


def _varbind(
    oid: tuple[int, ...],
    *,
    display_name: str | None = None,
    display_value: str | None = None,
    enum_label: str | None = None,
    units: str | None = None,
) -> VarBind:
    return VarBind(
        oid=oid,
        value=IntegerValue(7),
        display_name=display_name,
        display_value=display_value,
        enum_label=enum_label,
        units=units,
    )


def test_render_response_includes_error_status_line() -> None:
    response = Response(
        request_id=99,
        error_status=ErrorStatus.GEN_ERR,
        error_index=2,
        varbinds=(_varbind((1, 3, 6, 1, 2, 1, 1, 3, 0), display_name="SNMPv2-MIB::sysUpTime.0"),),
    )

    rendered = render_response(response, json_output=False, numeric=False)

    assert rendered.splitlines() == [
        "error_status=gen_err error_index=2",
        "SNMPv2-MIB::sysUpTime.0 = 7",
    ]


def test_render_walk_json_output() -> None:
    rendered = render_walk(
        (_varbind((1, 3, 6, 1, 2, 1, 2, 2, 1, 1), display_name="IF-MIB::ifIndex.1"),),
        json_output=True,
        numeric=False,
    )

    payload = json.loads(rendered)
    assert payload == {
        "varbinds": [
            {
                "oid": "1.3.6.1.2.1.2.2.1.1",
                "value_type": "integer",
                "value": 7,
                "display_name": "IF-MIB::ifIndex.1",
                "display_value": "7",
            }
        ]
    }


def test_render_walk_json_output_includes_enum_label_and_units_when_present() -> None:
    rendered = render_walk(
        (
            _varbind(
                (1, 3, 6, 1, 2, 1, 2, 2, 1, 8, 1),
                display_name="IF-MIB::ifOperStatus.1",
                display_value="up(1)",
                enum_label="up",
            ),
            _varbind(
                (1, 3, 6, 1, 2, 1, 2, 2, 1, 5, 1),
                display_name="IF-MIB::ifSpeed.1",
                display_value="1000",
                units="bits/second",
            ),
        ),
        json_output=True,
        numeric=False,
    )

    payload = json.loads(rendered)
    assert payload["varbinds"] == [
        {
            "oid": "1.3.6.1.2.1.2.2.1.8.1",
            "value_type": "integer",
            "value": 7,
            "display_name": "IF-MIB::ifOperStatus.1",
            "display_value": "up(1)",
            "enum_label": "up",
        },
        {
            "oid": "1.3.6.1.2.1.2.2.1.5.1",
            "value_type": "integer",
            "value": 7,
            "display_name": "IF-MIB::ifSpeed.1",
            "display_value": "1000",
            "units": "bits/second",
        },
    ]
    assert "enum_label" not in payload["varbinds"][1]
    assert "units" not in payload["varbinds"][0]


def test_render_response_text_output_renders_enum_display_value() -> None:
    response = Response(
        request_id=3,
        error_status=ErrorStatus.NO_ERROR,
        error_index=0,
        varbinds=(
            _varbind(
                (1, 3, 6, 1, 2, 1, 2, 2, 1, 8, 1),
                display_name="IF-MIB::ifOperStatus.1",
                display_value="up(1)",
                enum_label="up",
            ),
        ),
    )

    rendered = render_response(response, json_output=False, numeric=False)

    assert rendered.splitlines() == ["IF-MIB::ifOperStatus.1 = up(1)"]


def test_render_notification_event_json_includes_enum_label_and_units() -> None:
    event = NotificationEvent(
        request_id=9,
        community="public",
        source_address=("127.0.0.1", 40162),
        pdu_type="snmpv2-trap",
        varbinds=(
            _varbind(
                (1, 3, 6, 1, 4, 1, 99999, 1, 0),
                display_name="APP-MIB::status.0",
                display_value="up(1)",
                enum_label="up",
            ),
        ),
        notification_oid=(1, 3, 6, 1, 4, 1, 99999, 10),
        notification_name="APP-MIB::statusNotice",
        member_bindings=(
            NotificationMemberBinding(
                member=MibMemberRef(module="APP-MIB", object="status"),
                varbind=_varbind(
                    (1, 3, 6, 1, 4, 1, 99999, 1, 0),
                    display_name="APP-MIB::status.0",
                    display_value="up(1)",
                    enum_label="up",
                ),
            ),
        ),
    )

    rendered_json = render_notification_event(event, json_output=True, numeric=False)

    payload = json.loads(rendered_json)
    assert payload["varbinds"][0]["enum_label"] == "up"
    assert payload["member_bindings"][0]["varbind"]["enum_label"] == "up"


def test_render_request_id_json_output() -> None:
    rendered = render_request_id(17, json_output=True)

    assert json.loads(rendered) == {"request_id": 17}


def test_render_v1_trap_timestamp_text_and_json() -> None:
    assert render_v1_trap_timestamp(654321, json_output=False) == "timestamp=654321"
    assert json.loads(render_v1_trap_timestamp(654321, json_output=True)) == {"timestamp": 654321}


def test_render_notification_event_text_and_json() -> None:
    event = NotificationEvent(
        request_id=9,
        community="public",
        source_address=("127.0.0.1", 40162),
        pdu_type="snmpv2-trap",
        varbinds=(
            _varbind(
                (1, 3, 6, 1, 4, 1, 99999, 1, 0),
                display_name="APP-MIB::status.0",
                display_value="7",
            ),
        ),
        notification_oid=(1, 3, 6, 1, 4, 1, 99999, 10),
        notification_name="APP-MIB::statusNotice",
        notification_description="Status changed.",
        uptime=55,
        member_bindings=(
            NotificationMemberBinding(
                member=MibMemberRef(module="APP-MIB", object="status"),
                varbind=_varbind(
                    (1, 3, 6, 1, 4, 1, 99999, 1, 0),
                    display_name="APP-MIB::status.0",
                    display_value="7",
                ),
            ),
        ),
    )

    rendered_text = render_notification_event(event, json_output=False, numeric=False)
    rendered_json = render_notification_event(event, json_output=True, numeric=False)

    assert rendered_text.splitlines() == [
        "type=snmpv2-trap request_id=9 community=public source=127.0.0.1:40162",
        "notification=APP-MIB::statusNotice uptime=55",
        "Status changed.",
        "APP-MIB::status.0 = 7",
    ]

    assert json.loads(rendered_json) == {
        "request_id": 9,
        "community": "public",
        "pdu_type": "snmpv2-trap",
        "source_address": {"host": "127.0.0.1", "port": 40162},
        "notification_oid": "1.3.6.1.4.1.99999.10",
        "notification_name": "APP-MIB::statusNotice",
        "notification_description": "Status changed.",
        "uptime": 55,
        "member_bindings": [
            {
                "member": "APP-MIB::status",
                "varbind": {
                    "oid": "1.3.6.1.4.1.99999.1.0",
                    "value_type": "integer",
                    "value": 7,
                    "display_name": "APP-MIB::status.0",
                    "display_value": "7",
                },
            }
        ],
        "varbinds": [
            {
                "oid": "1.3.6.1.4.1.99999.1.0",
                "value_type": "integer",
                "value": 7,
                "display_name": "APP-MIB::status.0",
                "display_value": "7",
            }
        ],
    }


def test_render_notification_event_v1_text_and_json() -> None:
    event = NotificationEvent(
        request_id=0,
        community="public",
        source_address=("192.0.2.10", 40162),
        pdu_type="trap",
        varbinds=(
            _varbind(
                (1, 3, 6, 1, 4, 1, 999, 0, 1),
                display_name="APP-MIB::alarm.0",
                display_value="7",
            ),
        ),
        uptime=654321,
        enterprise=(1, 3, 6, 1, 4, 1, 999),
        agent_addr="192.0.2.10",
        generic_trap=6,
        specific_trap=0,
        timestamp=654321,
    )

    rendered_text = render_notification_event(event, json_output=False, numeric=False)
    rendered_json = render_notification_event(event, json_output=True, numeric=False)

    assert rendered_text.splitlines() == [
        "type=trap request_id=0 community=public source=192.0.2.10:40162",
        "enterprise=1.3.6.1.4.1.999 agent-addr=192.0.2.10 generic-trap=6 specific-trap=0 "
        "timestamp=654321",
        "uptime=654321",
        "APP-MIB::alarm.0 = 7",
    ]

    assert json.loads(rendered_json) == {
        "request_id": 0,
        "community": "public",
        "pdu_type": "trap",
        "source_address": {"host": "192.0.2.10", "port": 40162},
        "member_bindings": [],
        "varbinds": [
            {
                "oid": "1.3.6.1.4.1.999.0.1",
                "value_type": "integer",
                "value": 7,
                "display_name": "APP-MIB::alarm.0",
                "display_value": "7",
            }
        ],
        "uptime": 654321,
        "enterprise": "1.3.6.1.4.1.999",
        "agent_addr": "192.0.2.10",
        "generic_trap": 6,
        "specific_trap": 0,
        "timestamp": 654321,
    }


def test_render_notification_event_omits_v1_fields_when_absent() -> None:
    event = NotificationEvent(
        request_id=8,
        community="public",
        source_address=None,
        pdu_type="snmpv2-trap",
        varbinds=(),
    )

    rendered_text = render_notification_event(event, json_output=False, numeric=False)
    rendered_json = render_notification_event(event, json_output=True, numeric=False)

    assert rendered_text == "type=snmpv2-trap request_id=8 community=public"
    payload = json.loads(rendered_json)
    for key in ("enterprise", "agent_addr", "generic_trap", "specific_trap", "timestamp"):
        assert key not in payload


def test_render_notification_event_handles_compact_json_and_fallback_labels() -> None:
    event = NotificationEvent(
        request_id=4,
        community="public",
        source_address=None,
        pdu_type="inform-request",
        varbinds=(),
        notification_oid=(1, 3, 6, 1, 4, 1, 99999, 10),
        notification_name=None,
        notification_description=None,
        uptime=None,
        member_bindings=(
            NotificationMemberBinding(
                member=MibMemberRef(module="APP-MIB", object="status"),
                varbind=None,
            ),
        ),
    )

    rendered_text = render_notification_event(event, json_output=False, numeric=False)
    rendered_compact = render_notification_event(
        event,
        json_output=True,
        numeric=False,
        compact=True,
    )

    assert rendered_text.splitlines() == [
        "type=inform-request request_id=4 community=public",
        "notification=1.3.6.1.4.1.99999.10",
    ]
    assert "\n" not in rendered_compact
    assert json.loads(rendered_compact)["member_bindings"] == [
        {"member": "APP-MIB::status", "varbind": None}
    ]


def test_render_notification_event_omits_detail_line_when_no_notification_or_uptime() -> None:
    event = NotificationEvent(
        request_id=5,
        community="public",
        source_address=None,
        pdu_type="snmpv2-trap",
        varbinds=(),
    )

    rendered_numeric = render_notification_event(event, json_output=False, numeric=True)
    rendered_symbolic = render_notification_event(event, json_output=False, numeric=False)

    assert rendered_numeric == "type=snmpv2-trap request_id=5 community=public"
    assert rendered_symbolic == "type=snmpv2-trap request_id=5 community=public"


def test_render_notification_event_v3_text_and_json() -> None:
    event = NotificationEvent(
        request_id=7,
        community=None,
        source_address=("127.0.0.1", 40162),
        pdu_type="inform-request",
        varbinds=(),
        snmp_version="3",
        username="alice",
        security_level="authPriv",
        context_engine_id=bytes.fromhex("8000010203"),
        context_name=b"alerts",
        authoritative_engine_id=bytes.fromhex("8000aabbcc"),
        authoritative_engine_boots=9,
        authoritative_engine_time=123,
    )

    rendered_text = render_notification_event(event, json_output=False, numeric=False)
    rendered_json = render_notification_event(event, json_output=True, numeric=False)

    assert rendered_text == (
        "type=inform-request request_id=7 user=alice level=authPriv source=127.0.0.1:40162"
    )
    assert json.loads(rendered_json) == {
        "request_id": 7,
        "community": None,
        "pdu_type": "inform-request",
        "source_address": {"host": "127.0.0.1", "port": 40162},
        "member_bindings": [],
        "varbinds": [],
        "snmp_version": "3",
        "username": "alice",
        "security_level": "authPriv",
        "context_engine_id": "8000010203",
        "context_name": "616c65727473",
        "context_name_text": "alerts",
        "authoritative_engine_id": "8000aabbcc",
        "authoritative_engine_boots": 9,
        "authoritative_engine_time": 123,
    }
