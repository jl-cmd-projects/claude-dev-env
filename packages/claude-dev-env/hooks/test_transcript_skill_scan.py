"""Tests for skill invocation state across transcript compactions."""

import json
import sys
from pathlib import Path

HOOKS_DIRECTORY = Path(__file__).resolve().parent
if str(HOOKS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(HOOKS_DIRECTORY))

from transcript_skill_scan import (
    TranscriptToolCall,
    is_skill_loaded_after_last_compaction,
    is_skill_loaded_since_last_prompt,
    skill_invocation_status,
    tool_calls_since_last_prompt,
)


def _skill_entry(name: str, tool_use_id: str = "toolu_skill") -> str:
    return json.dumps(
        {
            "type": "assistant",
            "message": {
                "content": [{"type": "tool_use", "id": tool_use_id, "name": "Skill", "input": {"skill": name}}]
            },
        }
    )


def test_matching_skill_after_compaction_loads() -> None:
    lines = [
        _skill_entry("pr-lifecycle"),
        json.dumps({"type": "system", "subtype": "compact_boundary"}),
        _skill_entry("plugin:pr-lifecycle"),
    ]
    assert is_skill_loaded_after_last_compaction(
        lines, ("pr-lifecycle",), ("<command-name>/pr-lifecycle</command-name>",)
    )


def test_compaction_drops_a_loaded_skill() -> None:
    lines = [_skill_entry("pr-lifecycle"), json.dumps({"subtype": "compact_boundary"})]
    assert not is_skill_loaded_after_last_compaction(lines, ("pr-lifecycle",), ())


def test_user_command_loads_and_quoted_tool_result_does_not() -> None:
    marker = "<command-name>/pr-lifecycle</command-name>"
    user_entry = json.dumps({"type": "user", "message": {"content": marker}})
    quoted_result = json.dumps(
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": marker}]}}
    )
    assert is_skill_loaded_after_last_compaction([user_entry], ("pr-lifecycle",), (marker,))
    assert not is_skill_loaded_after_last_compaction([quoted_result], ("pr-lifecycle",), (marker,))


def test_malformed_entries_do_not_load() -> None:
    assert not is_skill_loaded_after_last_compaction(
        ["pr-lifecycle {", json.dumps({"type": "assistant", "message": {"content": "pr-lifecycle"}})],
        ("pr-lifecycle",),
        (),
    )


def test_invocation_status_separates_ever_invoked_from_loaded_now() -> None:
    compaction = json.dumps({"subtype": "compact_boundary"})
    assert skill_invocation_status([_skill_entry("pr-lifecycle")], ("pr-lifecycle",), ()) == (True, True)
    assert skill_invocation_status([_skill_entry("pr-lifecycle"), compaction], ("pr-lifecycle",), ()) == (True, False)
    assert skill_invocation_status([compaction, _skill_entry("other")], ("pr-lifecycle",), ()) == (False, False)


def _prompt_entry(content: object) -> str:
    return json.dumps({"type": "user", "message": {"content": content}})


def test_skill_since_last_prompt_survives_tool_results_and_skill_bodies() -> None:
    tool_result = _prompt_entry(
        [{"type": "tool_result", "tool_use_id": "toolu_skill", "content": "Launching skill: verify"}]
    )
    skill_body = json.dumps({"type": "user", "isMeta": True, "message": {"content": "Base directory for this skill"}})
    lines = [_prompt_entry("Commit it."), _skill_entry("verify"), tool_result, skill_body]
    assert is_skill_loaded_since_last_prompt(lines, ("verify",), ())


def test_refused_skill_load_leaves_the_skill_unloaded() -> None:
    refused_result = _prompt_entry(
        [
            {
                "type": "tool_result",
                "tool_use_id": "toolu_skill",
                "content": "<tool_use_error>Skill verify cannot be used with Skill tool</tool_use_error>",
                "is_error": True,
            }
        ]
    )
    lines = [_prompt_entry("Commit it."), _skill_entry("verify"), refused_result]
    assert not is_skill_loaded_since_last_prompt(lines, ("verify",), ())


def test_skill_call_with_no_result_yet_leaves_the_skill_unloaded() -> None:
    lines = [_prompt_entry("Commit it."), _skill_entry("verify")]
    assert not is_skill_loaded_since_last_prompt(lines, ("verify",), ())


def test_result_for_another_call_leaves_the_skill_unloaded() -> None:
    other_result = _prompt_entry([{"type": "tool_result", "tool_use_id": "toolu_other", "content": "done"}])
    lines = [_prompt_entry("Commit it."), _skill_entry("verify"), other_result]
    assert not is_skill_loaded_since_last_prompt(lines, ("verify",), ())


def test_next_prompt_drops_a_skill_loaded_in_the_last_turn() -> None:
    lines = [_prompt_entry("First."), _skill_entry("verify"), _prompt_entry([{"type": "text", "text": "Second."}])]
    assert not is_skill_loaded_since_last_prompt(lines, ("verify",), ())


def test_slash_command_prompt_loads_the_skill_for_its_own_turn() -> None:
    marker = "<command-name>/verify</command-name>"
    assert is_skill_loaded_since_last_prompt([_prompt_entry("First."), _prompt_entry(marker)], ("verify",), (marker,))
    compaction = json.dumps({"subtype": "compact_boundary"})
    assert not is_skill_loaded_since_last_prompt([_prompt_entry(marker), compaction], ("verify",), (marker,))


def should_list_each_tool_call_since_the_last_prompt_with_its_outcome() -> None:
    def _call(tool_use_id: str, name: str) -> str:
        return json.dumps(
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tool_use_id, "name": name, "input": {}}]}}
        )

    def _result(tool_use_id: str, is_error: bool) -> str:
        tool_result = {"type": "tool_result", "tool_use_id": tool_use_id, "is_error": is_error, "content": "x"}
        return json.dumps({"type": "user", "message": {"content": [tool_result]}})

    lines = [
        json.dumps({"type": "user", "message": {"content": "First."}}),
        _call("old", "Read"),
        _result("old", False),
        json.dumps({"type": "user", "message": {"content": "Second."}}),
        _call("ok", "Bash"),
        _result("ok", False),
        _call("denied", "Edit"),
        _result("denied", True),
        _call("pending", "Write"),
    ]
    assert tool_calls_since_last_prompt(lines) == [
        TranscriptToolCall("Bash", {}, True),
        TranscriptToolCall("Edit", {}, False),
        TranscriptToolCall("Write", {}, False),
    ]


def should_count_a_background_call_only_after_its_notice_reports_exit_code_zero() -> None:
    background_input: dict[str, object] = {"command": "sleep 1", "run_in_background": True}

    def _call(tool_use_id: str) -> str:
        tool_use = {"type": "tool_use", "id": tool_use_id, "name": "Bash", "input": background_input}
        return json.dumps({"type": "assistant", "message": {"content": [tool_use]}})

    def _started(tool_use_id: str) -> str:
        tool_result = {"type": "tool_result", "tool_use_id": tool_use_id, "is_error": False, "content": "started"}
        return json.dumps({"type": "user", "message": {"content": [tool_result]}})

    def _notice(tool_use_id: str, status: str, exit_code: int) -> str:
        text = (
            f"<task-notification><tool-use-id>{tool_use_id}</tool-use-id><status>{status}</status>"
            f"<summary>Background command {status} (exit code {exit_code})</summary></task-notification>"
        )
        return json.dumps({"type": "user", "origin": {"kind": "task-notification"}, "message": {"content": text}})

    lines = [
        json.dumps({"type": "user", "message": {"content": "First."}}),
        _call("done"),
        _started("done"),
        _call("failed"),
        _started("failed"),
        _call("running"),
        _started("running"),
        _notice("done", "completed", 0),
        _notice("failed", "failed", 3),
    ]
    assert tool_calls_since_last_prompt(lines) == [
        TranscriptToolCall("Bash", background_input, True),
        TranscriptToolCall("Bash", background_input, False),
        TranscriptToolCall("Bash", background_input, False),
    ]


def should_read_queued_command_attachments_and_calls_moved_to_the_background() -> None:
    def _call(tool_use_id: str, tool_input: dict[str, object]) -> str:
        tool_use = {"type": "tool_use", "id": tool_use_id, "name": "Bash", "input": tool_input}
        return json.dumps({"type": "assistant", "message": {"content": [tool_use]}})

    def _result(tool_use_id: str, text: str) -> str:
        tool_result = {"type": "tool_result", "tool_use_id": tool_use_id, "is_error": False, "content": text}
        return json.dumps({"type": "user", "message": {"content": [tool_result]}})

    def _queued(text: str, origin_kind: str) -> str:
        attachment = {"type": "queued_command", "prompt": text, "origin": {"kind": origin_kind}}
        return json.dumps({"type": "attachment", "attachment": attachment})

    def _notice(tool_use_id: str) -> str:
        return (
            f"<task-notification><tool-use-id>{tool_use_id}</tool-use-id><status>completed</status>"
            '<summary>Background command "x" completed (exit code 0)</summary></task-notification>'
        )

    all_turn_lines = [
        json.dumps({"type": "user", "message": {"content": "First."}}),
        _call("flag-text", {"run_in_background": "true"}),
        _result("flag-text", "Command running in background with ID: b1"),
        _call("moved", {}),
        _result("moved", "Command did not complete within its 120s timeout and was moved to the background."),
        _call("waiting", {"run_in_background": 1}),
        _result("waiting", "Command running in background with ID: b3"),
        _call("plain", {}),
        _result("plain", "done"),
        _queued(_notice("flag-text"), "task-notification"),
        _queued(_notice("moved"), "task-notification"),
    ]
    assert [each_call.succeeded for each_call in tool_calls_since_last_prompt(all_turn_lines)] == [True, True, False, True]
    assert tool_calls_since_last_prompt([*all_turn_lines, _queued("Stop.", "human")]) == []


