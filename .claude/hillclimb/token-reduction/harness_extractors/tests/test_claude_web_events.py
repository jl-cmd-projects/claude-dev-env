"""Check the Claude web events reader's ordering, event lookups, session check and effort reading."""

from __future__ import annotations

import json

import pytest

from extract_usage import UsageExtractionRunFatal
from harness_extractors.claude_web_events import (
    main_thread_message_ids,
    only_event,
    ordered_payloads,
    reasoning_efforts,
    require_one_session,
    session_events_stream,
    stream_text,
)
from harness_extractors.tests.telemetry_samples import FIXTURES_DIRECTORY
from token_table_support.config.constants import LINE_TERMINATOR

CLAUDE_WEB_EVENTS_FIXTURE = FIXTURES_DIRECTORY / "claude_web_session_events.json"
FIXTURE_EVENT_COUNT = 30
INIT_SEQUENCE = 10
RESULT_SEQUENCE = 30
FIRST_ASSISTANT_SEQUENCE = 12


def _capture_text() -> str:
    return CLAUDE_WEB_EVENTS_FIXTURE.read_text(encoding="utf-8")


def _payloads() -> list[dict[str, object]]:
    return ordered_payloads(_capture_text())


def test_payloads_come_back_in_sequence_order_from_a_newest_first_page() -> None:
    all_entries = json.loads(_capture_text())["data"]
    assert all_entries[0]["sequence_num"] == str(FIXTURE_EVENT_COUNT)
    all_payloads = _payloads()
    assert len(all_payloads) == FIXTURE_EVENT_COUNT
    payload_by_sequence = {
        int(each_entry["sequence_num"]): each_entry["payload"]
        for each_entry in all_entries
    }
    assert all_payloads == [
        payload_by_sequence[each_number]
        for each_number in range(1, FIXTURE_EVENT_COUNT + 1)
    ]


def test_the_stream_holds_one_payload_per_line_in_sequence_order() -> None:
    all_stream_lines = session_events_stream(_capture_text()).split("\n")
    assert all_stream_lines[-1] == ""
    assert [json.loads(each_line) for each_line in all_stream_lines[:-1]] == _payloads()


def test_stream_text_writes_one_ascii_json_line_per_payload() -> None:
    all_payloads: list[dict[str, object]] = [
        {"type": "user", "text": "café"},
        {"type": "result"},
    ]
    rendered_text = stream_text(all_payloads)
    assert rendered_text.isascii()
    assert rendered_text.endswith(LINE_TERMINATOR)
    assert [
        json.loads(each_line) for each_line in rendered_text.splitlines()
    ] == all_payloads
    assert stream_text([]) == ""


def test_only_event_returns_the_sequence_number_and_payload() -> None:
    all_payloads = _payloads()
    assert only_event(all_payloads, "system", "init")[0] == INIT_SEQUENCE
    assert only_event(all_payloads, "result", None) == (
        RESULT_SEQUENCE,
        all_payloads[RESULT_SEQUENCE - 1],
    )
    with pytest.raises(UsageExtractionRunFatal, match="one assistant event, found 13"):
        only_event(all_payloads, "assistant", None)


def test_require_one_session_skips_events_outside_the_init_assistant_and_result_types() -> (
    None
):
    all_payloads = _payloads()
    require_one_session(all_payloads)
    all_payloads[INIT_SEQUENCE - 1]["session_id"] = "session-fixture-2"
    with pytest.raises(
        UsageExtractionRunFatal,
        match=f"line {FIRST_ASSISTANT_SEQUENCE}: session_id differs",
    ):
        require_one_session(all_payloads)


def test_main_thread_message_ids_leave_out_subagent_requests() -> None:
    all_payloads = _payloads()
    assert main_thread_message_ids(all_payloads) == {
        f"msg_fixture_0{each_number}" for each_number in range(1, 6)
    }
    all_payloads[FIRST_ASSISTANT_SEQUENCE - 1]["parent_tool_use_id"] = (
        "toolu_fixture_parent"
    )
    all_payloads[FIRST_ASSISTANT_SEQUENCE]["parent_tool_use_id"] = (
        "toolu_fixture_parent"
    )
    all_payloads[FIRST_ASSISTANT_SEQUENCE + 1]["parent_tool_use_id"] = (
        "toolu_fixture_parent"
    )
    assert "msg_fixture_01" not in main_thread_message_ids(all_payloads)


def test_reasoning_efforts_list_each_flag_settings_effort_once_in_order() -> None:
    all_payloads = _payloads()
    assert reasoning_efforts(all_payloads) == ("high",)
    all_payloads.append(
        {
            "type": "control_request",
            "request": {
                "subtype": "apply_flag_settings",
                "settings": {"effortLevel": "low"},
            },
        }
    )
    all_payloads.append(
        {
            "type": "control_request",
            "request": {
                "subtype": "apply_flag_settings",
                "settings": {"effortLevel": "high"},
            },
        }
    )
    assert reasoning_efforts(all_payloads) == ("high", "low")


def test_flag_settings_that_are_not_an_object_fail() -> None:
    all_payloads = _payloads()
    all_payloads.append(
        {
            "type": "control_request",
            "request": {"subtype": "apply_flag_settings", "settings": []},
        }
    )
    with pytest.raises(UsageExtractionRunFatal, match="settings must be an object"):
        reasoning_efforts(all_payloads)
