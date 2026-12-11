"""Exercise transcript polling through each hook's stdin and file interface."""

import io
import json
import os
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest

from advisory import chat_note_reminder
from blocking import question_brief_gate, step_note_gate, verify_before_acting


def supply_call(
    monkeypatch: pytest.MonkeyPatch, transcript: Path, event: str, tool_name: str
) -> None:
    payload = {
        "hook_event_name": event,
        "tool_name": tool_name,
        "tool_use_id": "toolu_target",
        "tool_input": {"file_path": "settings.json", "content": "{}"},
        "transcript_path": str(transcript),
    }
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(json.dumps(payload).encode())))


@pytest.mark.parametrize(
    ("hook", "event", "tool_name", "expected_opens"),
    [
        (verify_before_acting, "PostToolUse", "Write", 2),
        (chat_note_reminder, "PostToolUse", "Edit", 2),
        (step_note_gate, "PreToolUse", "Bash", 2),
        (question_brief_gate, "PreToolUse", "AskUserQuestion", 3),
    ],
)
def test_transcript_poll_reads_an_unchanged_file_only_at_start_and_deadline(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    hook: ModuleType,
    event: str,
    tool_name: str,
    expected_opens: int,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(chat_note_reminder, "STEP_NOTES_ON_FLAG_PATH", tmp_path / "off")
    monkeypatch.setattr(step_note_gate, "STEP_NOTES_ON_FLAG_PATH", tmp_path)
    transcript = tmp_path / "session.jsonl"
    transcript.write_text('{"type":"user","message":{"role":"user","content":"Start"}}\n')
    supply_call(monkeypatch, transcript, event, tool_name)
    clock = Mock()
    clock.monotonic.side_effect = lambda: clock.sleep.call_count * 0.05
    monkeypatch.setattr(hook, "time", clock)

    with patch.object(Path, "open", autospec=True, side_effect=Path.open) as open_file:
        assert hook.main() == 0

    assert capsys.readouterr() == ("", "")
    transcript_opens = sum(
        each_call.args[0] == transcript for each_call in open_file.call_args_list
    )
    assert transcript_opens == expected_opens


def test_transcript_poll_checks_a_same_size_rewrite_with_unchanged_metadata_at_deadline(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(step_note_gate, "STEP_NOTES_ON_FLAG_PATH", tmp_path)
    transcript = tmp_path / "session.jsonl"
    prompt = {"type": "user", "message": {"role": "user", "content": "Start"}}
    call = {"type": "tool_use", "id": "toolu_target", "name": "Bash", "input": {}}
    message = {"type": "assistant", "message": {"role": "assistant", "content": [call]}}
    late_text = json.dumps(prompt) + "\n" + json.dumps(message) + "\n"
    transcript.write_text(late_text.replace("toolu_target", "toolu_absent"))
    supply_call(monkeypatch, transcript, "PreToolUse", "Bash")
    clock = Mock()
    clock.monotonic.side_effect = lambda: clock.sleep.call_count * 0.05
    monkeypatch.setattr(step_note_gate, "time", clock)
    monkeypatch.setattr(step_note_gate, "POLL_LIMIT_SECONDS", 0.25)

    def write_during_first_sleep(seconds: float) -> None:
        if clock.sleep.call_count == 1:
            transcript.write_text(late_text)

    clock.sleep.side_effect = write_during_first_sleep
    original_stat = Path.stat
    first_stamp = transcript.stat()

    def read_metadata(path: Path, *, follow_symlinks: bool = True) -> os.stat_result:
        if path == transcript:
            return first_stamp
        return original_stat(path, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(Path, "stat", read_metadata)
    assert step_note_gate.main() == 2
    assert capsys.readouterr().err == step_note_gate.BLOCK_MESSAGE
    assert clock.sleep.call_count == 5
