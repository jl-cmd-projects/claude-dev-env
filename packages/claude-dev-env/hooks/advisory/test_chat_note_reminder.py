"""Behavior tests for the chat note reminder.

The hook is a PostToolUse observer on every tool. It never blocks. These tests
pin which chat text before a tool call gets the reminder, which calls it
leaves alone, and that its labels match the session prompt.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

try:
    advisory_directory = str(Path(__file__).resolve().parent)
    if advisory_directory not in sys.path:
        sys.path.insert(0, advisory_directory)
    import chat_note_reminder
except ImportError as import_error:
    raise ImportError(
        "test_chat_note_reminder: cannot import its sibling modules; "
        "ensure the advisory directory is importable."
    ) from import_error

from hooks_constants.chat_note_reminder_constants import ALL_ALLOWED_LABELS

MESSAGE_ID = "msg_calling"
OTHER_MESSAGE_ID = "msg_other"
TOOL_USE_ID = "toolu_target"
SECOND_TOOL_USE_ID = "toolu_second"
WORKING_NOTE = "Red as expected. Now the fix:"
SESSION_PROMPT_PATH = (
    Path(__file__).resolve().parents[2] / ".agents" / "agents" / "dev-env-session.md"
)


@pytest.fixture(autouse=True)
def step_notes_flag(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    flag_path = tmp_path / "flags" / ".step-notes-on"
    monkeypatch.setattr(chat_note_reminder, "STEP_NOTES_ON_FLAG_PATH", flag_path)
    return flag_path


def text_block(text: str) -> dict[str, object]:
    return {"type": "text", "text": text}


def tool_use_block(tool_use_id: str, tool_name: str) -> dict[str, object]:
    return {"type": "tool_use", "id": tool_use_id, "name": tool_name, "input": {}}


def assistant_record(message_id: str, all_blocks: list[dict[str, object]]) -> dict[str, object]:
    return {
        "type": "assistant",
        "message": {"id": message_id, "role": "assistant", "content": all_blocks},
    }


def write_transcript(directory: Path, all_records: list[dict[str, object]]) -> Path:
    transcript_path = directory / "transcript.jsonl"
    transcript_path.write_text(
        "\n".join(json.dumps(each_record) for each_record in all_records) + "\n",
        encoding="utf-8",
    )
    return transcript_path


def run_hook(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    transcript_path: Path,
    tool_name: str = "Edit",
    tool_use_id: str = TOOL_USE_ID,
    **extra_fields: object,
) -> str:
    hook_input = {
        "hook_event_name": "PostToolUse",
        "tool_name": tool_name,
        "tool_use_id": tool_use_id,
        "transcript_path": str(transcript_path),
        **extra_fields,
    }
    monkeypatch.setattr(
        "sys.stdin", io.TextIOWrapper(io.BytesIO(json.dumps(hook_input).encode("utf-8")))
    )
    assert chat_note_reminder.main() == 0
    return capsys.readouterr().out


def reminder_text(hook_stdout: str) -> str:
    return json.loads(hook_stdout)["hookSpecificOutput"]["additionalContext"]


def note_then_call(directory: Path, note: str, tool_name: str = "Edit") -> Path:
    return write_transcript(
        directory,
        [assistant_record(MESSAGE_ID, [text_block(note), tool_use_block(TOOL_USE_ID, tool_name)])],
    )


def test_working_note_before_a_tool_call_gets_the_reminder(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    hook_stdout = run_hook(monkeypatch, capsys, note_then_call(tmp_path, WORKING_NOTE))

    reminder = reminder_text(hook_stdout)
    assert f'"{WORKING_NOTE}"' in reminder
    assert all(f"`{each_label}:`" in reminder for each_label in ALL_ALLOWED_LABELS)
    assert json.loads(hook_stdout)["hookSpecificOutput"]["hookEventName"] == "PostToolUse"


@pytest.mark.parametrize("label", ALL_ALLOWED_LABELS)
def test_labeled_message_passes(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    label: str,
) -> None:
    transcript_path = note_then_call(tmp_path, f"{label}: the clone is ready.")

    assert run_hook(monkeypatch, capsys, transcript_path) == ""


def test_bold_label_passes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = note_then_call(tmp_path, "**Milestone:** step 2 is finished.")

    assert run_hook(monkeypatch, capsys, transcript_path) == ""


def test_label_word_inside_a_sentence_still_gets_the_reminder(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = note_then_call(tmp_path, "The next milestone is the fix.")

    assert '"The next milestone is the fix."' in reminder_text(
        run_hook(monkeypatch, capsys, transcript_path)
    )


def test_label_word_with_no_colon_still_gets_the_reminder(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = note_then_call(tmp_path, "Blocked by the linter, retrying.")

    assert '"Blocked by the linter, retrying."' in reminder_text(
        run_hook(monkeypatch, capsys, transcript_path)
    )


def test_call_with_no_chat_text_passes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = write_transcript(
        tmp_path, [assistant_record(MESSAGE_ID, [tool_use_block(TOOL_USE_ID, "Edit")])]
    )

    assert run_hook(monkeypatch, capsys, transcript_path) == ""


@pytest.mark.parametrize(
    "tool_name",
    [
        "AskUserQuestion",
        "request_user_input_async",
        "mcp__hearthbot__ask_decision",
        "ExitPlanMode",
        "mcp__ccd_session__start_session",
    ],
)
def test_text_before_a_tool_that_shows_it_as_a_brief_passes(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    tool_name: str,
) -> None:
    transcript_path = note_then_call(tmp_path, WORKING_NOTE, tool_name)

    assert run_hook(monkeypatch, capsys, transcript_path, tool_name=tool_name) == ""


def test_brief_before_a_question_later_in_the_message_passes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = write_transcript(
        tmp_path,
        [
            assistant_record(MESSAGE_ID, [text_block("Here is the choice, A or B.")]),
            assistant_record(MESSAGE_ID, [tool_use_block(TOOL_USE_ID, "Bash")]),
            assistant_record(
                MESSAGE_ID, [tool_use_block(SECOND_TOOL_USE_ID, "AskUserQuestion")]
            ),
        ],
    )

    assert run_hook(monkeypatch, capsys, transcript_path, tool_name="Bash") == ""


def test_only_the_first_call_of_a_message_gets_the_reminder(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = write_transcript(
        tmp_path,
        [
            assistant_record(
                MESSAGE_ID,
                [
                    text_block(WORKING_NOTE),
                    tool_use_block(TOOL_USE_ID, "Edit"),
                    tool_use_block(SECOND_TOOL_USE_ID, "Bash"),
                ],
            )
        ],
    )

    assert run_hook(monkeypatch, capsys, transcript_path) != ""
    assert (
        run_hook(
            monkeypatch, capsys, transcript_path, tool_name="Bash", tool_use_id=SECOND_TOOL_USE_ID
        )
        == ""
    )


def test_note_in_an_earlier_record_of_the_same_message_gets_the_reminder(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = write_transcript(
        tmp_path,
        [
            assistant_record(OTHER_MESSAGE_ID, [text_block("An older note.")]),
            assistant_record(MESSAGE_ID, [text_block(WORKING_NOTE)]),
            assistant_record(MESSAGE_ID, [tool_use_block(TOOL_USE_ID, "Edit")]),
        ],
    )

    reminder = reminder_text(run_hook(monkeypatch, capsys, transcript_path))

    assert WORKING_NOTE in reminder
    assert "An older note." not in reminder


def test_subagent_call_passes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = note_then_call(tmp_path, WORKING_NOTE)

    assert run_hook(monkeypatch, capsys, transcript_path, agent_id="agent-1") == ""


def test_step_notes_flag_keeps_the_reminder_quiet(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    step_notes_flag: Path,
) -> None:
    step_notes_flag.parent.mkdir()
    step_notes_flag.write_text("", encoding="utf-8")
    transcript_path = note_then_call(tmp_path, WORKING_NOTE)

    assert run_hook(monkeypatch, capsys, transcript_path) == ""


def test_main_thread_under_a_session_agent_gets_the_reminder(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = note_then_call(tmp_path, WORKING_NOTE)

    hook_stdout = run_hook(monkeypatch, capsys, transcript_path, agent_type="dev-env-session")

    assert WORKING_NOTE in reminder_text(hook_stdout)


def test_long_note_is_cut_in_the_quote(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    long_note = "The dispatcher timing is noisy on this host. " * 20
    transcript_path = note_then_call(tmp_path, long_note)

    reminder = reminder_text(run_hook(monkeypatch, capsys, transcript_path))

    assert long_note.strip() not in reminder
    assert long_note[:40] in reminder


def test_note_is_found_in_the_tail_of_a_long_transcript(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_older_records = [
        assistant_record(f"msg_old_{each_number}", [text_block("An older note. " * 20)])
        for each_number in range(40)
    ]
    transcript_path = write_transcript(
        tmp_path,
        [
            *all_older_records,
            assistant_record(
                MESSAGE_ID, [text_block(WORKING_NOTE), tool_use_block(TOOL_USE_ID, "Edit")]
            ),
        ],
    )
    monkeypatch.setattr(chat_note_reminder, "TRANSCRIPT_TAIL_WINDOW_BYTES", 600)

    reminder = reminder_text(run_hook(monkeypatch, capsys, transcript_path))

    assert f'"{WORKING_NOTE}"' in reminder


def test_note_is_found_when_the_tail_window_starts_on_its_record(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = write_transcript(
        tmp_path,
        [
            assistant_record(OTHER_MESSAGE_ID, [text_block("An older note.")]),
            assistant_record(
                MESSAGE_ID, [text_block(WORKING_NOTE), tool_use_block(TOOL_USE_ID, "Edit")]
            ),
        ],
    )
    transcript_bytes = transcript_path.read_bytes()
    call_record_start = transcript_bytes.index(b"\n") + 1
    monkeypatch.setattr(
        chat_note_reminder,
        "TRANSCRIPT_TAIL_WINDOW_BYTES",
        len(transcript_bytes) - call_record_start,
    )

    reminder = reminder_text(run_hook(monkeypatch, capsys, transcript_path))

    assert f'"{WORKING_NOTE}"' in reminder


def test_call_record_larger_than_the_tail_window_passes_without_a_poll(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = note_then_call(tmp_path, WORKING_NOTE + " padding" * 200)
    monkeypatch.setattr(chat_note_reminder, "TRANSCRIPT_TAIL_WINDOW_BYTES", 300)
    all_sleeps: list[float] = []
    monkeypatch.setattr(chat_note_reminder.time, "sleep", all_sleeps.append)

    assert run_hook(monkeypatch, capsys, transcript_path) == ""
    assert all_sleeps == []


def test_missing_transcript_passes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(chat_note_reminder, "TRANSCRIPT_POLL_LIMIT_SECONDS", 0.0)

    assert run_hook(monkeypatch, capsys, tmp_path / "absent.jsonl") == ""


def test_call_absent_from_the_transcript_passes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(chat_note_reminder, "TRANSCRIPT_POLL_LIMIT_SECONDS", 0.0)
    transcript_path = note_then_call(tmp_path, WORKING_NOTE)

    assert run_hook(monkeypatch, capsys, transcript_path, tool_use_id="toolu_unwritten") == ""


def test_every_label_the_hook_accepts_is_in_the_session_prompt() -> None:
    session_prompt = SESSION_PROMPT_PATH.read_text(encoding="utf-8")

    assert all(f"`{each_label}:`" in session_prompt for each_label in ALL_ALLOWED_LABELS)
