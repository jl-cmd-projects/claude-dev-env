"""Run the registered UserPromptSubmit command over a transcript in Claude Code's shape."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK_PATH = Path(__file__).resolve().parent / "child_session_logs_prompt.py"
FIRST_CHILD = "session_013Y7N5FLYFVV5QKdNJi6qii"
SECOND_CHILD = "session_013Y7N5DnwgnoMNaJzWdBt8d"


def tool_turn(
    tool_name: str,
    tool_use_id: str,
    all_input_fields: dict[str, object],
    result_text: str,
    is_error: bool = False,
) -> list[dict[str, object]]:
    tool_use = {
        "type": "tool_use",
        "id": tool_use_id,
        "name": f"mcp__claude-code-remote__{tool_name}",
        "input": all_input_fields,
    }
    tool_result: dict[str, object] = {
        "type": "tool_result",
        "tool_use_id": tool_use_id,
        "content": [{"type": "text", "text": result_text}],
    }
    if is_error:
        tool_result["is_error"] = True
    return [
        {"type": "assistant", "message": {"role": "assistant", "content": [tool_use]}},
        {"type": "user", "message": {"role": "user", "content": [tool_result]}},
    ]


def created(tool_use_id: str, session_id: str) -> list[dict[str, object]]:
    result_text = json.dumps(
        {"ccr": {"id": session_id, "title": "Child", "parent_session_id": "session_parent"}}
    )
    return tool_turn("create_session", tool_use_id, {"title": "Child"}, result_text)


def run_hook(tmp_path: Path, prompt_text: str, all_entries: list[dict[str, object]]) -> str:
    transcript_path = tmp_path / "session.jsonl"
    transcript_path.write_text(
        "\n".join(json.dumps(each_entry) for each_entry in all_entries), encoding="utf-8"
    )
    hook_input = {
        "hook_event_name": "UserPromptSubmit",
        "prompt": prompt_text,
        "transcript_path": str(transcript_path),
    }
    completed = subprocess.run(
        [sys.executable, str(HOOK_PATH)],
        input=json.dumps(hook_input),
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    if not completed.stdout:
        return ""
    return json.loads(completed.stdout)["hookSpecificOutput"]["additionalContext"]


def test_a_status_ask_names_every_open_child(tmp_path: Path) -> None:
    all_entries = created("t1", FIRST_CHILD) + created("t2", SECOND_CHILD)

    note = run_hook(tmp_path, "Where are we?", all_entries)

    assert f"{FIRST_CHILD}, {SECOND_CHILD}" in note
    assert "list_events" in note


def test_a_child_read_on_an_earlier_turn_is_still_named(tmp_path: Path) -> None:
    read_turn = tool_turn("list_events", "t2", {"session_id": FIRST_CHILD}, "{}")

    note = run_hook(tmp_path, "And now?", created("t1", FIRST_CHILD) + read_turn)

    assert FIRST_CHILD in note


def test_an_archived_child_is_dropped(tmp_path: Path) -> None:
    archive = tool_turn("archive_session", "t3", {"session_id": FIRST_CHILD}, "{}")
    all_entries = created("t1", FIRST_CHILD) + created("t2", SECOND_CHILD) + archive

    note = run_hook(tmp_path, "Where are we?", all_entries)

    assert FIRST_CHILD not in note
    assert SECOND_CHILD in note


def test_a_failed_archive_and_an_unarchive_keep_the_child(tmp_path: Path) -> None:
    failed = tool_turn("archive_session", "t2", {"session_id": FIRST_CHILD}, "no", is_error=True)
    archive = tool_turn("archive_session", "t3", {"session_id": SECOND_CHILD}, "{}")
    revive = tool_turn("unarchive_session", "t4", {"session_id": SECOND_CHILD}, "{}")
    all_entries = (
        created("t0", SECOND_CHILD) + created("t1", FIRST_CHILD) + failed + archive + revive
    )

    note = run_hook(tmp_path, "Where are we?", all_entries)

    assert FIRST_CHILD in note
    assert SECOND_CHILD in note


def test_a_denied_create_adds_nothing(tmp_path: Path) -> None:
    denied = tool_turn("create_session", "t1", {}, "Permission was denied", is_error=True)

    assert run_hook(tmp_path, "Where are we?", denied) == ""


def test_reading_another_sessions_record_adds_no_child(tmp_path: Path) -> None:
    looked = tool_turn("get_session", "t1", {}, json.dumps({"ccr": {"id": FIRST_CHILD}}))

    assert run_hook(tmp_path, "Where are we?", looked) == ""


@pytest.mark.parametrize(
    "wake",
    [
        "<task-notification>\n<task-id>a1</task-id>\n</task-notification>",
        '<agent-message from="a1">Report</agent-message>',
        "[SYSTEM NOTIFICATION - NOT USER INPUT]\nA task finished.",
        "<system-reminder>[SYSTEM NOTIFICATION - NOT USER INPUT]</system-reminder>"
        "<task-notification><task-id>a1</task-id></task-notification>",
    ],
)
def test_a_background_event_gets_no_note(tmp_path: Path, wake: str) -> None:
    assert run_hook(tmp_path, wake, created("t1", FIRST_CHILD)) == ""


def test_unarchiving_a_session_this_one_never_started_adds_no_child(tmp_path: Path) -> None:
    revive = tool_turn("unarchive_session", "t1", {"session_id": FIRST_CHILD}, "{}")

    assert run_hook(tmp_path, "Where are we?", revive) == ""
