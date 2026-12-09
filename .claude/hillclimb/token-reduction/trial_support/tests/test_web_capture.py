"""Check the reader that turns a saved Claude web events page into one trial's telemetry."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace

import pytest

from harness_suites.config.constants import CLAUDE_WEB_SUITE_PATH
from harness_suites.web_suite import ClaudeWebSuite, WebSuiteArm, load_web_suite
from trial_support.definitions import TrialItemBlocked
from trial_support.tests.web_captures import (
    FIXTURE_SESSION,
    INIT_SEQUENCE,
    PROMPT_SEQUENCE,
    RESULT_SEQUENCE,
    capture_page,
    without_memory_server,
)
from trial_support.web_capture import CaptureRunFatal, prompt_texts, read_web_capture

PROMPT = "Count the retries. End with `ANSWER: <integer>`."


def _suite() -> ClaudeWebSuite:
    return load_web_suite(CLAUDE_WEB_SUITE_PATH, 3)


def _arm(arm_name: str) -> WebSuiteArm:
    return _suite().arm_named(arm_name)


def _payload_at(
    all_page_fields: dict[str, object], sequence_number: int
) -> dict[str, object]:
    (payload,) = [
        each_entry["payload"]
        for each_entry in _entries(all_page_fields)
        if each_entry["sequence_num"] == str(sequence_number)
    ]
    return payload


def _entries(all_page_fields: dict[str, object]) -> list[dict[str, object]]:
    all_entries = all_page_fields["data"]
    assert isinstance(all_entries, list)
    return all_entries


def _with_extra_prompt(all_page_fields: dict[str, object]) -> dict[str, object]:
    all_entries = _entries(all_page_fields)
    top_sequence = max(int(each_entry["sequence_num"]) for each_entry in all_entries)
    all_entries.insert(
        0,
        {
            "event_type": "user",
            "sequence_num": str(top_sequence + 1),
            "payload": {
                "type": "user",
                "session_id": FIXTURE_SESSION,
                "parent_tool_use_id": None,
                "message": {"role": "user", "content": "and one more question"},
            },
        },
    )
    return all_page_fields


def should_read_the_fixture_page_as_one_prompt_chat() -> None:
    capture = read_web_capture(
        json.dumps(capture_page(PROMPT)), _suite(), _arm("baseline")
    )
    assert (capture.event_count, capture.prompt_count, capture.prompt_text) == (
        30,
        1,
        PROMPT,
    )
    assert (
        capture.session_digest
        == hashlib.sha256(FIXTURE_SESSION.encode()).hexdigest()[:12]
    )
    assert capture.all_reasoning_efforts == ("high",)
    assert capture.reduction.final_message_text.endswith("ANSWER: 6")
    assert capture.reduction.request_count > 0


def should_refuse_a_page_with_more_events_than_the_suite_allows() -> None:
    with pytest.raises(CaptureRunFatal) as refusal:
        read_web_capture(
            json.dumps(capture_page(PROMPT)),
            replace(_suite(), max_capture_events=29),
            _arm("baseline"),
        )
    assert refusal.value.label == "capture-too-long"


def should_refuse_a_page_with_a_second_prompt() -> None:
    page_text = json.dumps(_with_extra_prompt(capture_page(PROMPT)))
    with pytest.raises(CaptureRunFatal) as refusal:
        read_web_capture(page_text, _suite(), _arm("baseline"))
    assert refusal.value.label == "capture-turns"


def should_refuse_a_page_with_no_prompt() -> None:
    all_page_fields = capture_page(PROMPT)
    for each_entry in _entries(all_page_fields):
        if each_entry["sequence_num"] == str(PROMPT_SEQUENCE):
            each_entry["payload"]["parent_tool_use_id"] = "toolu_elsewhere"
    with pytest.raises(CaptureRunFatal) as refusal:
        read_web_capture(json.dumps(all_page_fields), _suite(), _arm("baseline"))
    assert refusal.value.label == "capture-turns"


def should_refuse_a_page_that_lost_its_oldest_event() -> None:
    all_page_fields = capture_page(PROMPT)
    all_page_fields["data"] = [
        each_entry
        for each_entry in _entries(all_page_fields)
        if each_entry["sequence_num"] != "1"
    ]
    with pytest.raises(CaptureRunFatal) as refusal:
        read_web_capture(json.dumps(all_page_fields), _suite(), _arm("baseline"))
    assert refusal.value.label == "capture-unusable"


def should_refuse_a_page_with_a_second_session() -> None:
    all_page_fields = capture_page(PROMPT)
    for each_entry in _entries(all_page_fields):
        if each_entry["sequence_num"] == "29":
            each_entry["payload"]["session_id"] = "session-other"
    with pytest.raises(CaptureRunFatal) as refusal:
        read_web_capture(json.dumps(all_page_fields), _suite(), _arm("baseline"))
    assert refusal.value.label == "capture-unusable"


def should_block_a_chat_that_set_another_effort() -> None:
    with pytest.raises(TrialItemBlocked) as blocked:
        read_web_capture(
            json.dumps(capture_page(PROMPT)),
            replace(_suite(), reasoning_effort="medium"),
            _arm("baseline"),
        )
    assert blocked.value.label == "served-model-mismatch"


def _without_effort(value: object) -> object:
    if isinstance(value, dict):
        return {
            each_key: _without_effort(each_value)
            for each_key, each_value in value.items()
            if each_key != "effortLevel"
        }
    if isinstance(value, list):
        return [_without_effort(each_item) for each_item in value]
    return value


def should_block_a_chat_that_sets_no_effort() -> None:
    with pytest.raises(TrialItemBlocked) as blocked:
        read_web_capture(
            json.dumps(_without_effort(capture_page(PROMPT))),
            _suite(),
            _arm("baseline"),
        )
    assert blocked.value.label == "served-model-mismatch"
    assert "set no effort" in blocked.value.detail


def should_accept_a_chat_that_sets_no_effort_at_the_sonnet_medium_step() -> None:
    page_text = json.dumps(_without_effort(capture_page(PROMPT)))
    capture = read_web_capture(
        page_text.replace(_suite().model, "claude-sonnet-5-5"),
        replace(_suite(), model="claude-sonnet-5-5", reasoning_effort="medium"),
        _arm("baseline"),
    )
    assert capture.all_reasoning_efforts == ()


def should_block_a_chat_that_sets_no_effort_at_the_opus_medium_step() -> None:
    page_text = json.dumps(_without_effort(capture_page(PROMPT)))
    with pytest.raises(TrialItemBlocked) as blocked:
        read_web_capture(
            page_text.replace(_suite().model, "claude-opus-5-5"),
            replace(_suite(), model="claude-opus-5-5", reasoning_effort="medium"),
            _arm("baseline"),
        )
    assert "set no effort" in blocked.value.detail


def should_block_a_chat_served_by_another_model() -> None:
    with pytest.raises(TrialItemBlocked) as blocked:
        read_web_capture(
            json.dumps(capture_page(PROMPT)),
            replace(_suite(), model="claude-opus-5-5"),
            _arm("baseline"),
        )
    assert blocked.value.label == "served-model-mismatch"


def should_list_prompts_and_skip_tool_answers_and_subagent_turns() -> None:
    all_payloads = [
        {"type": "user", "message": {"content": "plain prompt"}},
        {
            "type": "user",
            "message": {
                "content": [
                    {"type": "text", "text": "a"},
                    {"type": "image"},
                    {"type": "text", "text": "b"},
                ]
            },
        },
        {
            "type": "user",
            "message": {"content": [{"type": "tool_result", "content": "x"}]},
        },
        {
            "type": "user",
            "parent_tool_use_id": "toolu_1",
            "message": {"content": "subagent"},
        },
        {"type": "assistant", "message": {"content": "reply"}},
    ]
    assert prompt_texts(all_payloads) == ["plain prompt", "a\nb"]


@pytest.mark.parametrize("arm_name", ["all-off", "no-memory"])
def should_refuse_a_page_with_memory_connected_for_an_arm_that_turns_memory_off(
    arm_name: str,
) -> None:
    with pytest.raises(CaptureRunFatal) as refusal:
        read_web_capture(json.dumps(capture_page(PROMPT)), _suite(), _arm(arm_name))
    assert refusal.value.label == "arm-settings-mismatch"
    assert "'memory' server" in str(refusal.value)


@pytest.mark.parametrize("arm_name", ["all-off", "no-memory", "baseline"])
def should_read_a_page_without_the_memory_server_for_any_arm(arm_name: str) -> None:
    page = without_memory_server(capture_page(PROMPT))
    capture = read_web_capture(json.dumps(page), _suite(), _arm(arm_name))
    assert capture.prompt_count == 1


def should_refuse_a_page_with_no_server_list_for_an_arm_that_turns_memory_off() -> None:
    page = capture_page(PROMPT)
    del _payload_at(page, INIT_SEQUENCE)["mcp_servers"]
    with pytest.raises(CaptureRunFatal) as refusal:
        read_web_capture(json.dumps(page), _suite(), _arm("all-off"))
    assert refusal.value.label == "arm-settings-mismatch"
    assert read_web_capture(json.dumps(page), _suite(), _arm("no-web-search"))


@pytest.mark.parametrize("arm_name", ["all-off", "no-web-search"])
def should_refuse_a_page_that_searched_the_web_for_an_arm_that_turns_web_search_off(
    arm_name: str,
) -> None:
    page = without_memory_server(capture_page(PROMPT))
    usage = _payload_at(page, RESULT_SEQUENCE)["usage"]
    assert isinstance(usage, dict)
    usage["server_tool_use"]["web_search_requests"] = 2
    with pytest.raises(CaptureRunFatal) as refusal:
        read_web_capture(json.dumps(page), _suite(), _arm(arm_name))
    assert refusal.value.label == "arm-settings-mismatch"
    assert "2 web searches" in str(refusal.value)
    assert read_web_capture(json.dumps(page), _suite(), _arm("no-memory"))
