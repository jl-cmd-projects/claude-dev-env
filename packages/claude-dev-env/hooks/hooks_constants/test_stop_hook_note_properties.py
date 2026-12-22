"""Property tests: no Stop hook makes the user read anything twice."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from hooks_constants.stop_hook_note import defer_stop_finding
from reply_findings import take_reply_notes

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
        ]
    ),
)


def _stop_hooks() -> list[dict[str, object]]:
    registry = json.loads((HOOKS_DIRECTORY / "hooks.json").read_text(encoding="utf-8"))
    return [
        each_hook
        for each_event in STOP_EVENTS
        for each_group in registry["hooks"].get(each_event, [])
        for each_hook in each_group["hooks"]
    ]


def _script_of(hook: dict[str, object]) -> Path:
    last_word = shlex.split(str(hook["command"]))[-1]
    return HOOKS_DIRECTORY.parent / last_word.replace("${CLAUDE_PLUGIN_ROOT}/", "")


@pytest.mark.parametrize("hook", _stop_hooks(), ids=lambda hook: _script_of(hook).name)
def test_no_stop_registration_can_start_another_reply(hook: dict[str, object]) -> None:
    assert hook["type"] == "command"
    assert not set(FORBIDDEN_REGISTRATION_KEYS) & set(hook)


@pytest.mark.parametrize("hook", _stop_hooks(), ids=lambda hook: _script_of(hook).name)
@settings(max_examples=8, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(reply=REPLY_TEXTS, is_cursor=st.booleans(), is_held=st.booleans())
def test_no_stop_hook_holds_any_reply(
    hook: dict[str, object], reply: str, is_cursor: bool, is_held: bool
) -> None:
    with tempfile.TemporaryDirectory() as home:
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
