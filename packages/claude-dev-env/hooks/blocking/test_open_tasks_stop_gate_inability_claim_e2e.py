"""The open tasks Stop gate holds a closing reply that says the agent cannot do a step.

The held replies are a past session's answers, reworded with no names. Each one
told the user a step could not be done while a route existed: a repository
variable plus a dispatchable workflow fired the run on one account, and a second
browser could click where the first could only read. The passed replies are the
same session's answers after it took those routes, sentences that make no claim
about the agent's own work, and a failure the agent could not reproduce.
"""

from __future__ import annotations

import io
import json
import shutil
import tempfile
from pathlib import Path

import pytest

import open_tasks_stop_gate
from hooks_constants.open_tasks_stop_gate_constants import INABILITY_CLAIM_REASON_TEMPLATE

SESSION_ID = "s-inability"
WORK_PROMPT = "Fire a cloud run on the second account to test it"
REASON_OPENING = "The closing reply says something cannot be done"

NO_ACCOUNT_INPUT = (
    "I couldn't fire that account's own routine yet. Its address and token are repository secrets that only the"
    " fire workflow can read, and that workflow has no input to choose an account."
)
READ_ONLY_BROWSER = (
    "The sign-in works, and I read the routines page. The browser on that site is read-only for me, so I can"
    " read pages but not click."
)
UNABLE_TO_START = (
    "I'm unable to start the timing session from here, so the hook timings wait for the next run."
)
CANNOT_PROVE_HERE = (
    "Those changes touch bash and workflow files that I can't prove here without pushing, so they stay parked."
)
FIRED_ON_ACCOUNT = (
    "The second account works again: its routine accepted a fire at 9:20 (HTTP 200). I turned off every other"
    " account for 30 seconds, ran the fire workflow, and turned them back on."
)
SECOND_BROWSER = "The second browser works: it opened the routines page while signed in and can click there."
TEST_THAT_CANNOT_FAIL = "A test that can't fail proves nothing, so the slice adds one that fails on the old code."
NO_WAY_TO_KNOW = "There is no way to know which run cached it, so the slice reads the run log."
NO_ROUTE_TO_HOST = "The fetch failed with No route to host, and the retry on the second runner passed."
COULD_NOT_REPRODUCE = "I couldn't reproduce the failure on main, so the flake is new in this branch."


def _which_without_claude(command_name: str, *all_arguments: object, **all_options: object) -> str | None:
    return None if command_name == "claude" else UNPINNED_WHICH(command_name, *all_arguments, **all_options)


UNPINNED_WHICH = shutil.which


@pytest.fixture(autouse=True)
def isolated_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    marker_directory = tmp_path / "markers"
    marker_directory.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(marker_directory))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ATTENDED", "1")
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_TASK_LIST_ID", raising=False)
    monkeypatch.delenv("CLAUDE_TURN_REVIEW_CHILD", raising=False)
    monkeypatch.setattr(shutil, "which", _which_without_claude)


def _held_reason(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    reply_text: str,
    all_extra_fields: dict[str, object],
) -> str | None:
    all_records = [
        {"type": "user", "uuid": "prompt-1", "message": {"role": "user", "content": WORK_PROMPT}},
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "id-1", "name": "TaskCreate", "input": {"subject": "Fire"}}
        ]}},
    ]
    transcript_path = tmp_path / "s.jsonl"
    transcript_path.write_text("\n".join(json.dumps(each_record) for each_record in all_records), encoding="utf-8")
    hook_input = {
        "hook_event_name": "Stop",
        "session_id": SESSION_ID,
        "stop_hook_active": False,
        "last_assistant_message": reply_text,
        "transcript_path": str(transcript_path),
        **all_extra_fields,
    }
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(json.dumps(hook_input).encode("utf-8"))))
    open_tasks_stop_gate.main()
    captured_output = capsys.readouterr().out
    return json.loads(captured_output)["reason"] if captured_output else None


@pytest.mark.parametrize(
    ("reply_text", "expected_phrase"),
    [
        (NO_ACCOUNT_INPUT, "I couldn't"),
        (READ_ONLY_BROWSER, "is read-only for me"),
        (UNABLE_TO_START, "I'm unable to"),
        (CANNOT_PROVE_HERE, "I can't"),
    ],
)
def test_should_hold_a_reply_that_says_the_agent_cannot_do_the_step(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    reply_text: str,
    expected_phrase: str,
) -> None:
    held_reason = _held_reason(monkeypatch, capsys, tmp_path, reply_text, {})
    assert held_reason is not None
    assert INABILITY_CLAIM_REASON_TEMPLATE.format(phrase=expected_phrase) in held_reason


@pytest.mark.parametrize("reply_text", [FIRED_ON_ACCOUNT, SECOND_BROWSER, TEST_THAT_CANNOT_FAIL, NO_WAY_TO_KNOW, NO_ROUTE_TO_HOST, COULD_NOT_REPRODUCE])
def test_should_pass_a_reply_that_makes_no_claim_about_the_agents_work(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path, reply_text: str
) -> None:
    held_reason = _held_reason(monkeypatch, capsys, tmp_path, reply_text, {})
    assert held_reason is None or REASON_OPENING not in held_reason


def test_should_hold_the_claim_once_per_turn(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    held_stop = {"stop_hook_active": True}
    held_reason = _held_reason(monkeypatch, capsys, tmp_path, NO_ACCOUNT_INPUT, held_stop)
    assert held_reason is None or REASON_OPENING not in held_reason


def test_should_pass_the_claim_inside_a_review_child(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv("CLAUDE_TURN_REVIEW_CHILD", "1")
    held_reason = _held_reason(monkeypatch, capsys, tmp_path, NO_ACCOUNT_INPUT, {})
    assert held_reason is None or REASON_OPENING not in held_reason
