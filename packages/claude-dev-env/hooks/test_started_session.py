"""A question in a session that another session started goes to that session, and Jon's own sessions stay as they are."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS_ROOT = Path(__file__).resolve().parent
STARTER = "local_00000000-0000-4000-8000-000000000001"
SESSION_ID = "started-session-test"
OPENING = "Background (from the session that started this one):\nJon wants a label.\n\n"
FOLDER = f"Shared notes folder: C:\\Users\\a\\AppData\\Roaming\\Claude\\side-session-notes\\{STARTER}"
QUESTION = "Red or blue?"
CARD = {"questions": [{"question": QUESTION, "header": "Colour", "options": [], "multiSelect": False}]}


def _transcript(folder: Path, origin: str, text: str, session_id: str | None = SESSION_ID) -> str:
    path = folder / "session.jsonl"
    all_records = [
        {"type": "agent-setting"},
        {
            "type": "user",
            "sessionId": session_id,
            "turnOrigin": origin,
            "message": {"role": "user", "content": text},
        },
    ]
    path.write_text("\n".join(map(json.dumps, all_records)) + "\n", encoding="utf-8")
    return str(path)


def _printed(folder: Path, script: str, payload: dict[str, object]) -> dict[str, object]:
    completed = subprocess.run(
        [sys.executable, str(HOOKS_ROOT / "blocking" / script)],
        input=json.dumps({"session_id": SESSION_ID, **payload}),
        capture_output=True,
        text=True,
        check=True,
        env={
            **os.environ,
            "PATH": sys.base_prefix,
            "HOME": str(folder),
            "USERPROFILE": str(folder),
            "TEMP": str(folder),
            "TMP": str(folder),
            "TMPDIR": str(folder),
        },
    )
    return json.loads(completed.stdout)["hookSpecificOutput"] if completed.stdout else {}


def _ask(folder: Path, transcript: str, **extra: object) -> dict[str, object]:
    call = {"tool_name": "AskUserQuestion", "tool_input": CARD, "transcript_path": transcript}
    return _printed(folder, "ask_judge.py", {**call, **extra})


def _stop(folder: Path, transcript: str, reply: str, is_active: bool = False) -> dict[str, object]:
    stop = {"transcript_path": transcript, "last_assistant_message": reply, "stop_hook_active": is_active}
    return _printed(folder, "final_reply_gate.py", {"hook_event_name": "Stop", **stop})


@pytest.mark.parametrize(
    ("text", "extra", "route"),
    [
        (OPENING + FOLDER, {}, f"SendMessage to `{STARTER}`"),
        (OPENING, {}, "Question for the starting session:"),
        ("Pick a colour.", {"agent_id": "a1"}, "SendMessage to `main`"),
    ],
)
def test_a_started_session_gets_the_route_as_its_answer(
    tmp_path: Path, text: str, extra: dict[str, object], route: str
) -> None:
    output = _ask(tmp_path, _transcript(tmp_path, "host_synthetic", text), **extra)
    assert output["permissionDecision"] == "allow"
    assert output["updatedInput"]["questions"] == CARD["questions"]
    answer = output["updatedInput"]["answers"][QUESTION]
    assert route in answer
    assert "nobody's approval" in answer


@pytest.mark.parametrize(
    ("origin", "text"), [("human", OPENING + FOLDER), ("human", "Pick a colour."), ("sdk", "Pick a colour.")]
)
def test_a_session_a_person_opened_keeps_its_question(tmp_path: Path, origin: str, text: str) -> None:
    transcript = _transcript(tmp_path, origin, text)
    assert "updatedInput" not in _ask(tmp_path, transcript)
    assert _stop(tmp_path, transcript, QUESTION) == {}


def test_a_fork_a_person_opened_from_a_started_session_keeps_its_question(tmp_path: Path) -> None:
    transcript = _transcript(tmp_path, "host_synthetic", OPENING + FOLDER, session_id="the-forked-session")
    assert "updatedInput" not in _ask(tmp_path, transcript)
    assert _stop(tmp_path, transcript, QUESTION) == {}


def test_a_session_with_no_id_keeps_its_question(tmp_path: Path) -> None:
    transcript = _transcript(tmp_path, "host_synthetic", OPENING + FOLDER, session_id=None)
    assert "updatedInput" not in _ask(tmp_path, transcript, session_id=None)


def test_a_started_session_that_ends_on_a_question_carries_on_once(tmp_path: Path) -> None:
    transcript = _transcript(tmp_path, "host_synthetic", OPENING + FOLDER)
    assert STARTER in str(_stop(tmp_path, transcript, QUESTION)["additionalContext"])
    assert _stop(tmp_path, transcript, QUESTION, is_active=True) == {}
    assert _stop(tmp_path, transcript, "The label is red.") == {}
    assert _stop(tmp_path, transcript, f"Question for the starting session: {QUESTION}") == {}
