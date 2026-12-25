import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import thread_spawn_pace_hook
from hooks_constants.usage_pace_constants import EXIT_CODE_UNDER_PACE

HOOK_SCRIPT = Path(__file__).resolve().parent / "thread_spawn_pace_hook.py"
SPAWN_INPUT = {
    "thread_id": "cmsg_example",
    "title": "Example thread",
    "ack": "Starting on the example first.",
    "instructions": "Do the example task.",
    "context_message_ids": ["cmsg_example"],
}


def _write_pace_stub(
    tmp_path: Path, exit_code: int, verdict: dict[str, object]
) -> Path:
    stub_path = tmp_path / f"pace_stub_{exit_code}.py"
    stub_path.write_text(
        f"import sys\nprint({json.dumps(json.dumps(verdict))})\nsys.exit({exit_code})\n",
        encoding="utf-8",
    )
    return stub_path


def _run_hook(pace_script: Path, tool_input: object, **session_fields: object) -> str:
    hook_payload = {
        "hook_event_name": "PreToolUse",
        "tool_name": "mcp__hearthbot__start_thread_session",
        "tool_input": tool_input,
        **session_fields,
    }
    completed = subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)],
        input=json.dumps(hook_payload),
        capture_output=True,
        text=True,
        env={**os.environ, "COORDINATOR_USAGE_PACE_SCRIPT": str(pace_script)},
        check=True,
    )
    return completed.stdout


def _hook_specific_output(stdout: str) -> dict[str, object]:
    return json.loads(stdout)["hookSpecificOutput"]


def _assert_reshaped(stdout: str) -> None:
    decision = _hook_specific_output(stdout)
    assert decision["hookEventName"] == "PreToolUse"
    assert "permissionDecision" not in decision
    assert decision["updatedInput"] == {
        **SPAWN_INPUT,
        "model": "claude-opus-5-6",
        "effort": "low",
    }


def test_should_reshape_the_spawn_when_usage_is_over_pace(tmp_path: Path) -> None:
    _assert_reshaped(
        _run_hook(_write_pace_stub(tmp_path, 0, {"over_pace": True}), SPAWN_INPUT)
    )


def _write_transcript(path: Path, *records: dict[str, object]) -> None:
    path.write_text("\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8")


def test_ignore_usage_skips_the_meter_for_this_session_across_turns(
    tmp_path: Path,
) -> None:
    meter_call = tmp_path / "meter-called"
    pace_script = tmp_path / "pace.py"
    pace_script.write_text(
        f"from pathlib import Path\nPath({str(meter_call)!r}).touch()\n",
        encoding="utf-8",
    )
    transcript = tmp_path / "chat.jsonl"
    flag_prompt = {
        "type": "user",
        "sessionId": "chat-a",
        "turnOrigin": "human",
        "message": {"content": "--ignore-usage Start a thread to check the docs."},
    }
    _write_transcript(transcript, flag_prompt)
    session = {"session_id": "chat-a", "transcript_path": str(transcript)}

    assert _run_hook(pace_script, SPAWN_INPUT, **session) == ""

    _write_transcript(
        transcript,
        flag_prompt,
        {"type": "system", "subtype": "compact_boundary"},
        {**flag_prompt, "message": {"content": "Start a follow-up thread."}},
    )
    spawn_input = {**SPAWN_INPUT, "model": "claude-sonnet-5-5"}
    decision = _hook_specific_output(_run_hook(pace_script, spawn_input, **session))
    assert decision["updatedInput"] == {**spawn_input, "effort": "low"}
    assert not meter_call.exists()

    _assert_reshaped(_run_hook(
        pace_script, SPAWN_INPUT, session_id="chat-b", transcript_path=str(transcript)
    ))
    assert meter_call.exists()


@pytest.mark.parametrize(
    "record_updates",
    [
        {"turnOrigin": "sdk"},
        {"turnOrigin": "sdk", "origin": {"kind": "human"}},
        {"origin": {"kind": "peer"}},
        {"isMeta": True},
        {"isCompactSummary": True},
        {"isSidechain": True},
        {"forkedFrom": {"sessionId": "parent-chat", "messageUuid": "copied-message"}},
        {"type": "assistant"},
        {"message": {"content": "Explain --ignore-usage"}},
        {"message": {"content": "--ignore-usage-example Start a thread."}},
        {"message": {"content": "<system-reminder>--ignore-usage</system-reminder> Continue."}},
        {"message": {"content": [{"type": "tool_result", "content": "--ignore-usage"}]}},
    ],
)
def test_only_a_user_prompt_starting_with_the_flag_skips_usage(
    tmp_path: Path, record_updates: dict[str, object]
) -> None:
    transcript = tmp_path / "chat.jsonl"
    _write_transcript(transcript, {
        "type": "user",
        "sessionId": "chat-a",
        "turnOrigin": "human",
        "message": {"content": "--ignore-usage Start a thread."},
        **record_updates,
    })
    _assert_reshaped(_run_hook(
        _write_pace_stub(tmp_path, 0, {"over_pace": True}),
        SPAWN_INPUT,
        session_id="chat-a",
        transcript_path=str(transcript),
    ))


def _queued_prompt(record_updates: dict[str, object], attachment_updates: dict[str, object]) -> dict[str, object]:
    return {
        "type": "attachment",
        "sessionId": "chat-a",
        "attachment": {
            "type": "queued_command",
            "commandMode": "prompt",
            "humanTurn": True,
            "origin": {"kind": "human"},
            "prompt": "--ignore-usage",
            **attachment_updates,
        },
        **record_updates,
    }


def _run_hook_over_pace(tmp_path: Path, record: dict[str, object]) -> str:
    transcript = tmp_path / "chat.jsonl"
    _write_transcript(transcript, record)
    return _run_hook(
        _write_pace_stub(tmp_path, 0, {"over_pace": True}),
        SPAWN_INPUT,
        session_id="chat-a",
        transcript_path=str(transcript),
    )


@pytest.mark.parametrize(
    "prompt",
    [
        "--ignore-usage",
        [{"type": "text", "text": "<system-reminder>Note.</system-reminder>"}, {"type": "text", "text": "--ignore-usage"}],
    ],
)
def test_a_flag_typed_while_the_chat_works_skips_usage(tmp_path: Path, prompt: object) -> None:
    assert _run_hook_over_pace(tmp_path, _queued_prompt({}, {"prompt": prompt})) == ""


@pytest.mark.parametrize(
    ("record_updates", "attachment_updates"),
    [
        ({"sessionId": "chat-b"}, {}),
        ({"forkedFrom": {"sessionId": "parent-chat", "messageUuid": "copied-message"}}, {}),
        ({"isSidechain": True}, {}),
        ({}, {"origin": {"kind": "peer"}, "humanTurn": None}),
        ({}, {"origin": {"kind": "peer"}}),
        ({}, {"origin": None}),
        ({}, {"humanTurn": None}),
        ({}, {"commandMode": "task-notification", "origin": {"kind": "task-notification"}, "humanTurn": None}),
        ({}, {"type": "hook_additional_context"}),
        ({}, {"prompt": "Explain --ignore-usage"}),
        ({}, {"prompt": [{"type": "tool_result", "content": "--ignore-usage"}]}),
    ],
)
def test_a_queued_flag_no_person_typed_in_this_chat_reads_usage(
    tmp_path: Path, record_updates: dict[str, object], attachment_updates: dict[str, object]
) -> None:
    _assert_reshaped(_run_hook_over_pace(tmp_path, _queued_prompt(record_updates, attachment_updates)))


def test_should_pass_the_spawn_through_unchanged_when_usage_is_under_pace(
    tmp_path: Path,
) -> None:
    assert (
        _run_hook(_write_pace_stub(tmp_path, 1, {"over_pace": False}), SPAWN_INPUT)
        == ""
    )


@pytest.mark.parametrize(
    ("spawn_pair", "routed_effort"),
    [
        ({"model": "claude-opus-5-5", "effort": "xhigh"}, "low"),
        ({"model": "claude-sonnet-5-5"}, "low"),
        ({"model": "claude-fable-5-2", "effort": "max"}, "low"),
    ],
)
def test_should_route_an_effort_outside_the_rule_when_usage_is_under_pace(
    tmp_path: Path, spawn_pair: dict[str, str], routed_effort: str
) -> None:
    spawn_input = {**SPAWN_INPUT, **spawn_pair}
    decision = _hook_specific_output(
        _run_hook(_write_pace_stub(tmp_path, 1, {"over_pace": False}), spawn_input)
    )
    assert decision["updatedInput"] == {**spawn_input, "effort": routed_effort}
    assert "permissionDecision" not in decision


@pytest.mark.parametrize(
    "spawn_pair",
    [
        {"model": "claude-opus-5-5", "effort": "medium"},
        {"model": "claude-fable-5-2", "effort": "low"},
        {"model": "claude-haiku-5-5", "effort": "medium"},
    ],
)
def test_should_pass_an_allowed_pair_through_when_usage_is_under_pace(
    tmp_path: Path, spawn_pair: dict[str, str]
) -> None:
    spawn_input = {**SPAWN_INPUT, **spawn_pair}
    assert (
        _run_hook(_write_pace_stub(tmp_path, 1, {"over_pace": False}), spawn_input)
        == ""
    )


def test_should_route_with_the_levels_read_from_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    levels_path = tmp_path / "subagent_effort_levels.json"
    levels_path.write_text(
        json.dumps(
            {
                "opus": {"allowed": ["low"], "default": "low"},
                "sonnet": {"allowed": ["high"], "default": "high"},
                "fable": {"allowed": ["high"], "default": "high"},
                "haiku": {"allowed": ["medium"], "default": "medium"},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(thread_spawn_pace_hook, "EFFORT_LEVELS_PATH", levels_path)
    spawn_input = {**SPAWN_INPUT, "model": "claude-opus-5-5", "effort": "medium"}

    decision = thread_spawn_pace_hook.decide_hook_output(
        spawn_input, EXIT_CODE_UNDER_PACE, ""
    )

    assert decision is not None
    assert _hook_specific_output(json.dumps(decision))["updatedInput"] == {
        **spawn_input,
        "effort": "low",
    }


def test_should_reshape_the_spawn_when_usage_is_unreadable(tmp_path: Path) -> None:
    _assert_reshaped(
        _run_hook(
            _write_pace_stub(tmp_path, 2, {"over_pace": None, "error": "x"}),
            SPAWN_INPUT,
        )
    )


def test_should_reshape_the_spawn_when_the_pace_script_is_missing(
    tmp_path: Path,
) -> None:
    _assert_reshaped(_run_hook(tmp_path / "absent.py", SPAWN_INPUT))


def test_should_name_no_sonnet_model_in_the_reshaped_spawn(tmp_path: Path) -> None:
    stdout = _run_hook(_write_pace_stub(tmp_path, 0, {"over_pace": True}), SPAWN_INPUT)
    assert "sonnet" not in stdout.lower()


def test_should_quote_a_capped_pace_verdict_in_the_reshape_context(tmp_path: Path) -> None:
    long_verdict = {"over_pace": True, "detail": "x" * 1000}
    decision = _hook_specific_output(
        _run_hook(_write_pace_stub(tmp_path, 0, long_verdict), SPAWN_INPUT)
    )
    context_prefix = (
        "Usage over pace or unreadable: this thread spawn now runs on "
        "claude-opus-5-6 at low effort. Pace verdict: "
    )
    assert decision["additionalContext"] == context_prefix + json.dumps(long_verdict)[:600]


@pytest.mark.parametrize(
    ("tool_input", "reason"),
    [
        (["not", "an", "object"], "start_thread_session input is not a JSON object"),
    ],
)
def test_should_deny_a_spawn_it_cannot_reshape(
    tmp_path: Path, tool_input: object, reason: str
) -> None:
    decision = _hook_specific_output(
        _run_hook(_write_pace_stub(tmp_path, 0, {"over_pace": True}), tool_input)
    )
    assert decision["permissionDecision"] == "deny"
    assert decision["permissionDecisionReason"] == reason
    assert "updatedInput" not in decision
