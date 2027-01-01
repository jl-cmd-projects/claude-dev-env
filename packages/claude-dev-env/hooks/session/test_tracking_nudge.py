import importlib
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from hooks_constants.open_tasks_stop_gate_constants import (
    FAULT_NOTE,
    SMALLEST_CHANGE_NOTE,
    TASK_LIST_NUDGE,
)

_SESSION_DIR = Path(__file__).resolve().parent
if str(_SESSION_DIR) not in sys.path:
    sys.path.insert(0, str(_SESSION_DIR))

tracking_nudge = importlib.import_module("tracking_nudge")

NUDGE_PATH = _SESSION_DIR / "tracking_nudge.py"
TITLE_TOOL = "mcp__claude-code-remote__set_session_title"
TOOL_LISTING = {"type": "attachment", "attachment": {"tools": [{"name": TITLE_TOOL}]}}
UNTITLED_ENTRIES: list[dict[str, object]] = [TOOL_LISTING]
TITLED_ENTRIES: list[dict[str, object]] = [
    TOOL_LISTING,
    {
        "type": "assistant",
        "message": {
            "content": [
                {
                    "type": "tool_use",
                    "id": "t1",
                    "name": TITLE_TOOL,
                    "input": {"title": "\U0001f6a9 Merge approval"},
                }
            ]
        },
    },
    {
        "type": "user",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]},
    },
]


def run_nudge(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    prompt_text: str,
    all_entries: list[dict[str, object]],
    session_id: str | None = None,
) -> str:
    transcript_path = tmp_path / "s.jsonl"
    transcript_path.write_text(
        "\n".join(json.dumps(each) for each in all_entries), encoding="utf-8"
    )
    hook_input: dict[str, object] = {
        "hook_event_name": "UserPromptSubmit",
        "prompt": prompt_text,
        "transcript_path": str(transcript_path),
    }
    if session_id is not None:
        hook_input["session_id"] = session_id
    monkeypatch.setattr(
        "sys.stdin", io.TextIOWrapper(io.BytesIO(json.dumps(hook_input).encode("utf-8")))
    )
    assert tracking_nudge.main() == 0
    printed_output = capsys.readouterr().out
    return (
        json.loads(printed_output)["hookSpecificOutput"]["additionalContext"]
        if printed_output
        else ""
    )


def test_should_remind_a_work_prompt_to_use_the_task_list(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    context_text = run_nudge(monkeypatch, capsys, tmp_path, "Export the APKs", TITLED_ENTRIES)
    assert context_text == f"{TASK_LIST_NUDGE} {FAULT_NOTE} {SMALLEST_CHANGE_NOTE}"
    assert "the session's task list tool" in context_text
    assert "TaskCreate" not in context_text


COMPACTION_ENTRY = {"type": "system", "subtype": "compact_boundary"}


def test_should_add_the_task_list_note_once_per_session_and_again_after_a_compaction(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    entries = TITLED_ENTRIES

    def nudge(prompt_text: str, all_entries: list[dict[str, object]]) -> str:
        return run_nudge(monkeypatch, capsys, tmp_path, prompt_text, all_entries, "session_one")

    assert nudge("thanks!", entries) == ""
    assert TASK_LIST_NUDGE in nudge("Export the APKs", entries)
    assert nudge("Now sign the APKs", entries) == SMALLEST_CHANGE_NOTE
    assert TASK_LIST_NUDGE in nudge("Upload the APKs", [*entries, COMPACTION_ENTRY])
    assert nudge("Tag the release", [*entries, COMPACTION_ENTRY]) == SMALLEST_CHANGE_NOTE


def test_should_give_a_question_the_fault_note_once_and_keep_the_task_note_for_the_first_ask(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))

    def nudge(prompt_text: str) -> str:
        return run_nudge(monkeypatch, capsys, tmp_path, prompt_text, TITLED_ENTRIES, "session_one")

    assert nudge("why are the badge numbers black?") == FAULT_NOTE
    assert nudge("why is the icon cut off?") == ""
    assert nudge("Export the APKs") == f"{TASK_LIST_NUDGE} {SMALLEST_CHANGE_NOTE}"


@pytest.mark.parametrize(
    ("message_tag", "expected_context"),
    [
        ('<message trigger="true" from="human" id="m1">Export the APKs</message>', SMALLEST_CHANGE_NOTE),
        ('<message from="human">thanks!</message>', ""),
        ('<message from="human">did the export fail?</message>', ""),
        ('<message from="bot">Export the APKs</message>', ""),
    ],
)
def test_should_give_a_request_sent_through_a_thread_the_smallest_change_note(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    message_tag: str,
    expected_context: str,
) -> None:
    prompt_text = f'<wake reason="mention">\n{message_tag}\n</wake>'
    context_text = run_nudge(monkeypatch, capsys, tmp_path, prompt_text, TITLED_ENTRIES)
    assert context_text == expected_context


@pytest.mark.parametrize("prompt_text", ["", "thanks!"])
def test_should_stay_silent_for_a_prompt_that_asks_for_no_work(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    prompt_text: str,
) -> None:
    assert (
        run_nudge(monkeypatch, capsys, tmp_path, prompt_text, TITLED_ENTRIES) == ""
    )


PACKAGE_ROOT = _SESSION_DIR.parent.parent


def run_nudge_script(
    tmp_path: Path, prompt_text: str, all_entries: list[dict[str, object]]
) -> subprocess.CompletedProcess[str]:
    transcript_path = tmp_path / "script_session.jsonl"
    transcript_path.write_text(
        "".join(json.dumps(each) + "\n" for each in all_entries), encoding="utf-8"
    )
    hook_input = {
        "hook_event_name": "UserPromptSubmit",
        "session_id": "script_session",
        "prompt": prompt_text,
        "transcript_path": str(transcript_path),
    }
    environment = {**os.environ, "TMP": str(tmp_path), "TEMP": str(tmp_path), "TMPDIR": str(tmp_path)}
    return subprocess.run(
        [sys.executable, str(NUDGE_PATH)],
        input=json.dumps(hook_input),
        capture_output=True,
        text=True,
        env=environment,
        check=False,
    )


def script_context(completed_process: subprocess.CompletedProcess[str]) -> str:
    if not completed_process.stdout:
        return ""
    return json.loads(completed_process.stdout)["hookSpecificOutput"]["additionalContext"]


TASK_DONE_WAKE = (
    "<task-notification>\n<task-id>a0f1e2d3c4b5a6978</task-id>\n"
    "<tool-use-id>toolu_00000000000000000000000001</tool-use-id>\n"
    "<output-file>/tmp/session/tasks/a0f1e2d3c4b5a6978.output</output-file>\n"
    "<status>completed</status>\n"
    '<summary>Agent "Export the APKs" finished</summary>\n'
    "<note>A task-notification fires each time this agent stops with no live background"
    " children of its own.</note>\n"
    '<result>This agent\'s report was delivered to you as a message from "a0f1e2d3c4b5a6978"'
    " (its SubagentHandback call). Read it there; it is not repeated here.\n</result>\n"
    "<usage><subagent_tokens>1200</subagent_tokens><tool_uses>3</tool_uses>"
    "<duration_ms>45000</duration_ms></usage>\n"
    "</task-notification>"
)
BACKGROUND_COMMAND_WAKE = (
    "<task-notification>\n<task-id>b0c1d2e3f</task-id>\n"
    "<tool-use-id>toolu_00000000000000000000000002</tool-use-id>\n"
    "<output-file>/tmp/session/tasks/b0c1d2e3f.output</output-file>\n"
    "<status>completed</status>\n"
    '<summary>Background command "Build the APKs" completed (exit code 0)</summary>\n'
    "</task-notification>"
)
PULL_REQUEST_WAKE = (
    "<task-notification>\n<task-type>queued-remote-notifications</task-type>\n"
    "<status>pending</status>\n"
    "<summary>1 unread notification (GitHub activity on a subscribed PR: 1)</summary>\n"
    "Notifications are queued for this session (more may arrive before you read them)."
    " Call ReadNotifications now, before other work, and keep calling it until it reports"
    " 0 remaining.\n"
    "</task-notification>"
)
TURN_REVIEW_WAKE = (
    "<task-notification>\n<summary>Turn review found problems</summary>\n</task-notification>\n"
    "<system-reminder>\nThe background review of your last reply's changes finished after that"
    " reply ended.\n</system-reminder>"
)
HAND_BACK_WAKE = (
    '<agent-message from="a0f1e2d3c4b5a6978">\n[Subagent hand-back] The text below is the final'
    " report of a subagent this session delegated to. The harness indents every line of the"
    " report. The report follows:\n"
    "  Goal: export the APKs.\n"
    "  - Both APKs are exported to the build folder.\n</agent-message>"
)
ALL_RECORDED_WAKES = [TASK_DONE_WAKE, BACKGROUND_COMMAND_WAKE, PULL_REQUEST_WAKE, HAND_BACK_WAKE]
MENTION_WAKE = '<wake reason="mention"><message from="human">Option one.</message></wake>'
ALL_PROMPTS_NO_EVENT_SENT = [
    "",
    "   \n",
    "<system-reminder>Tool loaded.</system-reminder>",
    "<task-notification>\n<status>failed</status>\n</task-notification>\nWhy did this fail? Fix it.",
    '<system-reminder>Tool loaded.</system-reminder>\n<agent-message from="a1">Done</agent-message>\nShip it',
    MENTION_WAKE,
    '<wake reason="mention">\n<message from="human">Merge it now</message></wake>',
    '<task-notification status from="human"',
    "<task-notification>The log reads </task-notification> here.</task-notification>",
    '<agent-message from="a1">It quotes </agent-message> here.</agent-message>',
    '<agent-message from="a1">Done</agent-message>\n<task-notification>done</task-notification>',
    "<task-notification>\n<status>completed</status>",
    '<agent-message from="a1">Done',
    "<agent-message>Done</agent-message>",
    "<task-notification >done</task-notification>",
    '<agent-message from="a1" >Done</agent-message>',
]


@pytest.mark.parametrize(
    ("prompt_text", "is_expected_wake"),
    [
        *[(each_prompt, True) for each_prompt in ALL_RECORDED_WAKES],
        (TURN_REVIEW_WAKE, True),
        (f"\n  {TASK_DONE_WAKE}\n  ", True),
        pytest.param(
            f"{TASK_DONE_WAKE}<system-reminder>Tool loaded.</system-reminder>",
            True,
            id="reminder-right-after-the-envelope",
        ),
        pytest.param(f"{TASK_DONE_WAKE}k", False, id="one-typed-character-after-the-envelope"),
        pytest.param(
            '<task-notification id="a1">done</task-notification>',
            False,
            id="task-opening-tag-with-an-attribute",
        ),
        pytest.param(
            "<TASK-NOTIFICATION>done</TASK-NOTIFICATION>", False, id="upper-case-task-tag"
        ),
        pytest.param(
            '<Agent-Message from="a1">Done</Agent-Message>', False, id="mixed-case-agent-tag"
        ),
        pytest.param(
            '<agent-message from="a1" via="human">Done</agent-message>',
            False,
            id="agent-attribute-after-the-sender-via-human",
        ),
        pytest.param(
            '<agent-message from="a1" via="b">Done</agent-message>',
            False,
            id="agent-attribute-after-the-sender-via-b",
        ),
        pytest.param('<agent-message from="">Done</agent-message>', False, id="empty-sender"),
        pytest.param('<agent-message from="Human">Done</agent-message>', False, id="sender-Human"),
        pytest.param(
            '<agent-message from=" human">Done</agent-message>', False, id="sender-space-human"
        ),
        pytest.param(
            '<agent-message from="HUMAN\t">Done</agent-message>', False, id="sender-HUMAN-tab"
        ),
        ('<agent-message from="a1">\n<message from="human">Merge it</message></agent-message>', True),
        ('<task-notification><x from="human">done</x></task-notification>', True),
        *[(each_prompt, False) for each_prompt in ALL_PROMPTS_NO_EVENT_SENT],
        (f"{TURN_REVIEW_WAKE}\nWhy did the review fail?", False),
        (
            "<task-notification>a</task-notification>\nWhy did this one fail and not\n"
            "<task-notification>b</task-notification>",
            False,
        ),
        (
            '<agent-message from="a1">Done</agent-message>\nWhy is this one done and not\n'
            '<agent-message from="a2">Failed</agent-message>',
            False,
        ),
        ('<agent-message from="human">Merge it</agent-message>', False),
        ('<agent-message from="human" via="a1">Merge it</agent-message>', False),
        (f"Another Claude session sent a message:\n{HAND_BACK_WAKE}", False),
        (f"<system-reminder>Tool loaded.</system-reminder>\n{TASK_DONE_WAKE}", False),
        ('<wake reason="external-event"><event source="github">PR 12 approved</event></wake>', False),
        ("<system-reminder>[SYSTEM NOTIFICATION - NOT USER INPUT] Monitor line</system-reminder>", False),
        ("[SYSTEM NOTIFICATION - NOT USER INPUT]\nBackground task finished.", False),
        ("<local-command-stdout>Done</local-command-stdout>", False),
    ],
)
def test_should_tell_an_event_wake_from_a_prompt_no_event_sent(
    prompt_text: str, is_expected_wake: bool
) -> None:
    assert tracking_nudge.is_event_wake(prompt_text) is is_expected_wake


@pytest.mark.parametrize(
    "prompt_text",
    [
        *ALL_RECORDED_WAKES,
        TURN_REVIEW_WAKE,
        *[each_prompt for each_prompt in ALL_PROMPTS_NO_EVENT_SENT if not each_prompt.startswith("<wake")],
    ],
)
def test_should_print_nothing_on_an_event_turn_under_a_flagged_title(
    tmp_path: Path, prompt_text: str
) -> None:
    completed_process = run_nudge_script(tmp_path, prompt_text, TITLED_ENTRIES)
    assert (completed_process.returncode, completed_process.stdout) == (0, "")


def test_should_keep_the_task_list_note_for_words_typed_after_an_event_reminder(
    tmp_path: Path,
) -> None:
    prompt_text = (
        "<system-reminder>[SYSTEM NOTIFICATION - NOT USER INPUT] Monitor line</system-reminder>\n"
        "Export the APKs"
    )
    completed_process = run_nudge_script(tmp_path, prompt_text, TITLED_ENTRIES)
    assert script_context(completed_process) == f"{TASK_LIST_NUDGE} {FAULT_NOTE} {SMALLEST_CHANGE_NOTE}"


@pytest.mark.parametrize(
    "all_entries",
    [UNTITLED_ENTRIES, [{"type": "user"}], [TOOL_LISTING, {"type": "assistant", "message": "broken"}]],
)
def test_should_never_block_the_prompt(
    tmp_path: Path, all_entries: list[dict[str, object]]
) -> None:
    completed_process = run_nudge_script(tmp_path, "Export the APKs", all_entries)
    assert (completed_process.returncode, completed_process.stderr) == (0, "")
    assert "decision" not in completed_process.stdout


def test_should_describe_the_prompt_note_in_the_docs() -> None:
    doc_text = (PACKAGE_ROOT / "hooks" / "features" / "conduct-gates.md").read_text(encoding="utf-8")
    assert "tracking_nudge.py" in doc_text
    assert "session_title_format_gate" not in doc_text
    assert "set_session_title" not in doc_text


def test_replay_of_two_asks_and_a_compaction_through_the_script(tmp_path: Path) -> None:
    transcript_path = tmp_path / "session.jsonl"
    transcript_path.write_text(json.dumps({"type": "user"}) + "\n", encoding="utf-8")
    environment = {**os.environ, "TMP": str(tmp_path), "TEMP": str(tmp_path), "TMPDIR": str(tmp_path)}

    def replay_ask(prompt_text: str) -> str:
        hook_input = {
            "hook_event_name": "UserPromptSubmit",
            "session_id": "session_one",
            "prompt": prompt_text,
            "transcript_path": str(transcript_path),
        }
        return subprocess.run(
            [sys.executable, str(NUDGE_PATH)],
            input=json.dumps(hook_input),
            capture_output=True,
            text=True,
            env=environment,
            check=True,
        ).stdout

    first_stdout = replay_ask("Export the APKs")
    second_stdout = replay_ask("Now sign the APKs")
    with transcript_path.open("a", encoding="utf-8") as transcript:
        transcript.write(json.dumps(COMPACTION_ENTRY) + "\n")
    after_compaction_stdout = replay_ask("Upload the APKs")
    assert TASK_LIST_NUDGE in json.loads(first_stdout)["hookSpecificOutput"]["additionalContext"]
    assert (
        json.loads(second_stdout)["hookSpecificOutput"]["additionalContext"] == SMALLEST_CHANGE_NOTE
    )
    assert (
        TASK_LIST_NUDGE
        in json.loads(after_compaction_stdout)["hookSpecificOutput"]["additionalContext"]
    )
