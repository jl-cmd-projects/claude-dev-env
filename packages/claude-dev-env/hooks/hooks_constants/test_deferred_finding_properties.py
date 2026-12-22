"""Property tests: no Stop hook makes the user read anything twice.

The one prompt Stop hook, the needless-ask judge, holds a turn once by design and is covered by
test_stop_judge_ask_definition.py.
"""

from __future__ import annotations

import importlib
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from hooks_constants.reply_findings_constants import FINDINGS_FILE_TEMPLATE, NOTE_KEY
from hooks_constants.deferred_finding import defer_stop_finding
from hooks_constants.stop_judge_constants import REPLY_ASK_JUDGE_STATUS_MESSAGE
from reply_findings import ReplyFinding, record_reply_findings, take_reply_notes

HOOKS_DIRECTORY = Path(__file__).resolve().parents[1]
STOP_EVENTS = ("Stop", "SubagentStop")
FORBIDDEN_REGISTRATION_KEYS = ("asyncRewake", "rewakeMessage", "rewakeSummary")
FORBIDDEN_OUTPUT_KEYS = ("decision", "followup_message", "continue", "hookSpecificOutput")
REPLY_TEXTS = st.one_of(
    st.text(max_size=200),
    st.sampled_from(
        [
            "Keep it, or revert it?",
            "The report is at D:\\Reports\\.claude now.",
            "Once #12 merges, I'll open two more small PRs.",
            "Run this on your computer and paste the token here.",
            "I will post the table when you get back.",
            "See C:\\Reports\\.claude now. " + "The build passed on every runner today. " * 14 + "Keep it?",
        ]
    ),
)
PAST_REPLY_REWORK_PATTERN = re.compile(
    r"\brewrit|\bresend|\bre-send"
    r"|\bsend (?:it|that reply|the reply|the same reply|your reply) again"
    r"|\bcorrected (?:lines|reply|version)"
    r"|\bcorrect (?:the|that|your) (?:last |earlier )?reply"
    r"|\bend the reply without|\bdrop the promise|\btake (?:out the|the ask out)"
    r"|\b(?:edit|fix|revise|redo|repeat) (?:the|that|your) (?:last |earlier |closing )?reply",
    re.IGNORECASE,
)
EXTRA_NOTE_MODULES = ("stop_judge_constants", "closing_reply_judge_constants", "closing_question_round_gate_constants")


def _stop_hooks() -> list[dict[str, object]]:
    registry = json.loads((HOOKS_DIRECTORY / "hooks.json").read_text(encoding="utf-8"))
    return [
        each_hook
        for each_event in STOP_EVENTS
        for each_group in registry["hooks"].get(each_event, [])
        for each_hook in each_group["hooks"]
        if each_hook.get("statusMessage") != REPLY_ASK_JUDGE_STATUS_MESSAGE
    ]


def _script_of(hook: dict[str, object]) -> Path:
    last_word = shlex.split(str(hook["command"]))[-1]
    return HOOKS_DIRECTORY.parent / last_word.replace("${CLAUDE_PLUGIN_ROOT}/", "")


def _note_text_modules() -> list[str]:
    all_gate_modules = [f"{_script_of(each_hook).stem}_constants" for each_hook in _stop_hooks()]
    return sorted(
        each_name
        for each_name in {*all_gate_modules, *EXTRA_NOTE_MODULES}
        if (HOOKS_DIRECTORY / "hooks_constants" / f"{each_name}.py").is_file()
    )


def _strings_in(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [each_text for each_item in value.values() for each_text in _strings_in(each_item)]
    if isinstance(value, (list, tuple, frozenset, set)):
        return [each_text for each_item in value for each_text in _strings_in(each_item)]
    return []


def _saved_notes(notes_directory: str) -> list[str]:
    return [
        json.loads(each_line)[NOTE_KEY]
        for each_file in Path(notes_directory).glob(FINDINGS_FILE_TEMPLATE.format(session="*"))
        for each_line in each_file.read_text(encoding="utf-8").splitlines()
    ]


@pytest.mark.parametrize("module_name", _note_text_modules())
def test_no_note_text_asks_to_rework_a_reply_the_user_read(module_name: str) -> None:
    module = importlib.import_module(f"hooks_constants.{module_name}")
    all_offending = [
        each_text
        for each_value in vars(module).values()
        for each_text in _strings_in(each_value)
        if PAST_REPLY_REWORK_PATTERN.search(each_text)
    ]
    assert all_offending == []


@pytest.mark.parametrize("hook", _stop_hooks(), ids=lambda hook: _script_of(hook).name)
def test_no_stop_registration_can_start_another_reply(hook: dict[str, object]) -> None:
    assert hook["type"] == "command"
    assert not set(FORBIDDEN_REGISTRATION_KEYS) & set(hook)


@pytest.mark.parametrize("hook", _stop_hooks(), ids=lambda hook: _script_of(hook).name)
@settings(max_examples=8, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(reply=REPLY_TEXTS, is_cursor=st.booleans(), is_held=st.booleans())
def test_no_stop_hook_holds_any_reply(
    hook: dict[str, object], reply: str, is_cursor: bool, is_held: bool, tmp_path_factory: pytest.TempPathFactory
) -> None:
    home = str(tmp_path_factory.mktemp("home"))
    transcript = Path(home) / "transcript.jsonl"
    records = [
        {"type": "user", "turnOrigin": "human", "promptSource": "typed", "message": {"role": "user", "content": "Fix the retry."}},
        {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}}]}},
        {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": reply}]}},
    ]
    transcript.write_text("\n".join(json.dumps(each) for each in records), encoding="utf-8")
    payload = {
        "hook_event_name": "Stop",
        "session_id": "property-session",
        "transcript_path": str(transcript),
        "cwd": home,
        "stop_hook_active": is_held,
        "last_assistant_message": reply,
        **({"conversation_id": "c-1"} if is_cursor else {}),
    }
    environment = {**os.environ, "HOME": home, "USERPROFILE": home, "TMP": home, "TEMP": home, "TMPDIR": home, "PATH": str(Path(sys.executable).parent)}
    completed = subprocess.run(
        [sys.executable, str(_script_of(hook))],
        input=json.dumps(payload),
        capture_output=True,
        encoding="utf-8",
        env=environment,
        cwd=home,
        timeout=60,
        check=False,
    )
    all_notes = _saved_notes(home)
    assert [each_note for each_note in all_notes if PAST_REPLY_REWORK_PATTERN.search(each_note)] == []
    assert completed.returncode == 0
    if completed.stdout.strip():
        assert not set(FORBIDDEN_OUTPUT_KEYS) & set(json.loads(completed.stdout))


@given(payload=st.dictionaries(st.sampled_from(["conversation_id", "stop_hook_active", "cwd"]), st.text(max_size=20)), reply=st.text(), finding=st.text(min_size=1), repeats=st.integers(1, 5))
@settings(max_examples=60, deadline=None)
def test_a_finding_never_holds_and_reaches_the_next_prompt_once(
    payload: dict[str, str], reply: str, finding: str, repeats: int
) -> None:
    session_id = f"note-property-{os.getpid()}"
    take_reply_notes(session_id)
    stop_fields = {**payload, "session_id": session_id, "last_assistant_message": reply}
    all_codes = [defer_stop_finding(stop_fields, "gate", finding) for _ in range(repeats)]
    assert all_codes == [0] * repeats
    assert take_reply_notes(session_id) == [finding]
    assert take_reply_notes(session_id) == []


@given(all_notes=st.lists(st.text(min_size=1), min_size=1, max_size=5, unique=True), reply=st.text())
@settings(max_examples=60, deadline=None)
def test_every_different_note_on_one_reply_text_reaches_the_next_prompt(all_notes: list[str], reply: str) -> None:
    session_id = f"note-dedupe-property-{os.getpid()}"
    take_reply_notes(session_id)
    for each_note in all_notes:
        record_reply_findings(session_id, reply, [ReplyFinding("gate", "", each_note)])
        record_reply_findings(session_id, reply, [ReplyFinding("gate", "", each_note)])
    assert take_reply_notes(session_id) == all_notes
