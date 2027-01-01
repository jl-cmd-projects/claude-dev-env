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
QUOTED_FOLDER = FOLDER.replace("0001", "0002")
QUESTION = "Red or blue?"
CARD = {"questions": [{"question": QUESTION, "header": "Colour", "options": [], "multiSelect": False}]}


def _transcript(
    folder: Path, origin: str, text: str, session_id: str | None = SESSION_ID, all_later_records: tuple[object, ...] = ()
) -> str:
    path = folder / "session.jsonl"
    all_records = [
        {"type": "agent-setting"},
        [],
        {
            "type": "user",
            "sessionId": session_id,
            "turnOrigin": origin,
            "message": {"role": "user", "content": text},
        },
        *all_later_records,
    ]
    path.write_text("\n".join(map(json.dumps, all_records)) + "\n", encoding="utf-8")
    return str(path)


def _printed(folder: Path, script: str, hook_input: str) -> dict[str, object]:
    completed = subprocess.run(
        [sys.executable, str(HOOKS_ROOT / "blocking" / script)],
        input=hook_input,
        capture_output=True,
        text=True,
        check=True,
        env={
            **os.environ,
            "PATH": sys.base_prefix,
            **dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP", "TMPDIR"), str(folder)),
        },
    )
    return json.loads(completed.stdout)["hookSpecificOutput"] if completed.stdout else {}


def _ask(folder: Path, transcript: str, **extra: object) -> dict[str, object]:
    call = {"session_id": SESSION_ID, "tool_name": "AskUserQuestion", "tool_input": CARD, "transcript_path": transcript}
    return _printed(folder, "ask_judge.py", json.dumps({**call, **extra}))


def _stop(folder: Path, transcript: str, reply: str, is_active: bool = False) -> dict[str, object]:
    stop = {"transcript_path": transcript, "last_assistant_message": reply, "stop_hook_active": is_active}
    return _printed(folder, "final_reply_gate.py", json.dumps({"session_id": SESSION_ID, **stop}))


@pytest.mark.parametrize(
    ("text", "extra", "route"),
    [
        (OPENING + FOLDER, {}, f"SendMessage to `{STARTER}`"),
        (OPENING + QUOTED_FOLDER + "\n" + FOLDER, {}, f"SendMessage to `{STARTER}`"),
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
    ("origin", "text"), [("human", OPENING + FOLDER), ("host_synthetic", "Pick a colour.")]
)
def test_a_session_a_person_opened_keeps_its_question(tmp_path: Path, origin: str, text: str) -> None:
    transcript = _transcript(tmp_path, origin, text)
    assert "updatedInput" not in _ask(tmp_path, transcript)
    assert _stop(tmp_path, transcript, QUESTION) == {}


@pytest.mark.parametrize("content", [None, "", "not json"])
def test_a_transcript_with_no_opening_record_keeps_the_question(tmp_path: Path, content: str | None) -> None:
    transcript = tmp_path / "session.jsonl"
    if content is not None:
        transcript.write_text(content, encoding="utf-8")
    assert "updatedInput" not in _ask(tmp_path, str(transcript))


@pytest.mark.parametrize("call", [{"tool_name": "request_user_input"}, {"tool_input": {}}, {"tool_input": None}])
def test_another_call_in_a_started_session_goes_to_the_judge(tmp_path: Path, call: dict[str, object]) -> None:
    transcript = _transcript(tmp_path, "host_synthetic", OPENING + FOLDER)
    output = _ask(tmp_path, transcript, **call)
    assert output
    assert "updatedInput" not in output


@pytest.mark.parametrize("hook_input", ["not json", "[" * 200_000], ids=["not json", "too deep"])
def test_an_unreadable_payload_goes_to_the_judge(tmp_path: Path, hook_input: str) -> None:
    assert "additionalContext" in _printed(tmp_path, "ask_judge.py", hook_input)


def test_a_fork_a_person_opened_from_a_started_session_keeps_its_question(tmp_path: Path) -> None:
    transcript = _transcript(tmp_path, "host_synthetic", OPENING + FOLDER, session_id="the-forked-session")
    assert "updatedInput" not in _ask(tmp_path, transcript)
    assert _stop(tmp_path, transcript, QUESTION) == {}


def test_a_person_typing_in_a_started_session_keeps_the_question_for_that_turn(tmp_path: Path) -> None:
    all_turns = [{"type": "user", "turnOrigin": each, "message": {}} for each in ("human", "peer")]
    answer = {"type": "user", "message": {"content": [{"type": "tool_result"}]}}
    typed = _transcript(tmp_path, "host_synthetic", OPENING + FOLDER, all_later_records=(all_turns[0], answer))
    assert "updatedInput" not in _ask(tmp_path, typed)
    assert _stop(tmp_path, typed, QUESTION) == {}
    later = _transcript(tmp_path, "host_synthetic", OPENING + FOLDER, all_later_records=(*all_turns, answer))
    assert "updatedInput" in _ask(tmp_path, later)


@pytest.mark.parametrize(("kind", "is_routed"), [("human", False), ("peer", True)])
def test_a_message_queued_while_a_started_session_works_keeps_the_question_when_a_person_typed_it(
    tmp_path: Path, kind: str, is_routed: bool
) -> None:
    queued = {"type": "attachment", "attachment": {"type": "queued_command", "origin": {"kind": kind}}}
    transcript = _transcript(tmp_path, "host_synthetic", OPENING + FOLDER, all_later_records=(queued,))
    assert ("updatedInput" in _ask(tmp_path, transcript)) is is_routed
    assert bool(_stop(tmp_path, transcript, QUESTION)) is is_routed


def test_a_session_with_no_id_keeps_its_question(tmp_path: Path) -> None:
    transcript = _transcript(tmp_path, "host_synthetic", OPENING + FOLDER, session_id=None)
    assert "updatedInput" not in _ask(tmp_path, transcript, session_id=None)


def test_a_started_session_that_ends_on_a_question_carries_on_once(tmp_path: Path) -> None:
    transcript = _transcript(tmp_path, "host_synthetic", OPENING + FOLDER)
    assert STARTER in str(_stop(tmp_path, transcript, QUESTION)["additionalContext"])
    assert _stop(tmp_path, transcript, QUESTION, is_active=True) == {}
    assert _stop(tmp_path, transcript, "The label is red.") == {}
    assert _stop(tmp_path, transcript, f"Question for the starting session: {QUESTION}") == {}


def test_a_started_session_that_asks_in_its_wrap_up_carries_on(tmp_path: Path) -> None:
    wrap_up = {"type": "tool_use", "id": "t1", "name": "mcp__ccd_turn__wrap_up", "input": {"ask": QUESTION}}
    record = {"type": "assistant", "message": {"role": "assistant", "content": [wrap_up]}}
    transcript = _transcript(tmp_path, "host_synthetic", OPENING + FOLDER, all_later_records=(record,))
    assert STARTER in str(_stop(tmp_path, transcript, "The label is done.")["additionalContext"])
