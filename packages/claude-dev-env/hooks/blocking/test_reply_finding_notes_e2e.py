"""A reply the open tasks Stop gate once held now passes, and its note reaches the agent on the next prompt.

The user reads the closing reply before any Stop hook runs, so a hold there
showed the user two replies. Each case sends a once-held reply through the
Stop hook and then a prompt through the UserPromptSubmit hook
``session/tracking_nudge.py``: the stop is allowed with no output, and the
next prompt's context carries the note once.

The operator route replies are a past session's six answers, reworded with no
names, that sent the work to the user's computer, a token, or a service the
user would run. The inability claims are a past session's answers that said a
step could not be done while a route existed (closed PR #2940). The passed
replies are the same sessions' answers after they took the route, and
sentences that make no claim about the agent's own work.
"""

from __future__ import annotations

import io
import json
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

import pytest

import open_tasks_stop_gate
from session import tracking_nudge
from hooks_constants.open_tasks_stop_gate_constants import (
    INABILITY_CLAIM_NOTE_TEMPLATE,
    OPERATOR_ROUTE_NOTE_TEMPLATE,
    USER_STEP_NOTE_TEMPLATE,
)
from hooks_constants.reply_findings_constants import REPLY_NOTES_LEAD

SESSION_ID = "s-route"
WORK_PROMPT = "Fix the five rejected packages"
NEXT_PROMPT = "ok"

LOCAL_WORKER_OFFER = (
    "The fix needs one step on your PC. The file connector won't hand over files over 10 MB, and this"
    " environment has no secrets manager token, so the agent can't get the 10 production packages.\n\n"
    "There are two ways to unblock it:\n"
    "Local worker: it uploads those 10 originals as assets on a private fixtures release and prints each SHA-256.\n"
    "Token: you give this environment the secrets CLI and its SECRETS_ACCESS_TOKEN, and the agent pulls them itself.\n\n"
    "I suggest the first one, since it's quickest."
)
ENVIRONMENT_SETTING_OFFER = (
    "Don't paste it in this chat. Anything typed here stays in the conversation record.\n\n"
    "The catch is that this workspace's agents can't take a secret at all. The secure place for it is the"
    " environment variables of a separate cloud environment, set in its settings.\n\n"
    "Given that, I suggest the local worker route. The token never leaves your PC, and the agent here only gets the files."
)
NEW_SERVICE_OFFER = (
    "Not with the token inside it. A plugin's files sit in its marketplace repository, so the token would end up"
    " stored in git.\n\n"
    "What would work is a plugin that holds no secret and calls a small service you run that keeps the token on"
    " its own side. That's secure, but it's a build of its own."
)
PLUGIN_QUESTION_ANSWER = (
    "Yes, the password manager plugin. It won't solve this one, though: it only fills a login into a web page.\n\n"
    "So for the token, the safe options are still an environment variable in a separate environment or the local worker."
)
DIRECTORY_SEARCH_ANSWER = (
    "The straight answer is no. I searched the connector directory, and no secrets manager connector would hand"
    " a token to an agent.\n\n"
    "Local worker: it uploads those 10 originals as assets on a private fixtures release and prints each SHA-256."
)
LOCAL_SESSION_PICK = (
    "Agreed, so I'd skip moving the files at all.\n\n"
    "My pick: do the package work on your PC. The packages are already there on a mapped drive, and a session"
    " there pulls the code and runs it against working copies.\n\n"
    "Should I set it up that way?"
)
ONE_SETTING_PATH = (
    "Got it: the cloud workspace only, nothing on your PC. Here's the one path I see that fits both rules.\n\n"
    "The file connector refuses anything over 10 MB, and every package is 51 to 93 MB, so the files can't come"
    " through the connector. They can come over the network, in two steps:\n"
    "You allow two hosts in Network access. Right now this environment blocks both. I just checked.\n"
    "I briefly turn on link sharing for the 10 files. The agent downloads them, checks the sizes against the"
    " file store, then I turn the links off again.\n\n"
    "Sharing them still needs your yes."
)
ONE_YES_ASK = (
    "The hosts work now, and I've found all 10 files. Their sizes match the submitted files.\n\n"
    "Can I turn on link sharing for those 10 files just long enough for the agent to download them, and then"
    " turn it off?"
)


NO_ACCOUNT_INPUT = (
    "I couldn't fire that account's own routine yet. Its address and token are repository secrets that only the"
    " fire workflow can read, and that workflow has no input to choose an account."
)
READ_ONLY_BROWSER = (
    "The sign-in works, and I read the routines page. The browser on that site is read-only for me, so I can"
    " read pages but not click."
)
UNABLE_TO_START = "I'm unable to start the timing session from here, so the hook timings wait for the next run."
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
STEP_REPLY = "Three items need you. The list is below."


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


def _run_hook(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], hook_main: Callable[[], int], hook_input: dict[str, object]
) -> tuple[int, dict[str, object]]:
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(json.dumps(hook_input).encode("utf-8"))))
    exit_code = hook_main()
    captured_output = capsys.readouterr().out
    return exit_code, json.loads(captured_output) if captured_output else {}


def _stop_then_next_prompt(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    reply_text: str,
    all_extra_fields: dict[str, object],
) -> tuple[int, dict[str, object], str]:
    all_records = [
        {"type": "user", "uuid": "prompt-1", "message": {"role": "user", "content": WORK_PROMPT}},
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "id-1", "name": "TaskCreate", "input": {"subject": "Fix"}}
        ]}},
    ]
    transcript_path = tmp_path / "s.jsonl"
    transcript_path.write_text("\n".join(json.dumps(each_record) for each_record in all_records), encoding="utf-8")
    stop_input = {
        "hook_event_name": "Stop",
        "session_id": SESSION_ID,
        "stop_hook_active": False,
        "last_assistant_message": reply_text,
        "transcript_path": str(transcript_path),
        **all_extra_fields,
    }
    stop_exit_code, stop_output = _run_hook(monkeypatch, capsys, open_tasks_stop_gate.main, stop_input)
    prompt_input = {
        "hook_event_name": "UserPromptSubmit",
        "session_id": SESSION_ID,
        "prompt": NEXT_PROMPT,
        "transcript_path": str(transcript_path),
    }
    _, prompt_output = _run_hook(monkeypatch, capsys, tracking_nudge.main, prompt_input)
    next_context = str(prompt_output.get("hookSpecificOutput", {}).get("additionalContext", ""))
    return stop_exit_code, stop_output, next_context


@pytest.mark.parametrize(
    ("reply_text", "expected_note", "all_extra_fields"),
    [
        (LOCAL_WORKER_OFFER, OPERATOR_ROUTE_NOTE_TEMPLATE.format(phrase="your PC"), {}),
        (ENVIRONMENT_SETTING_OFFER, OPERATOR_ROUTE_NOTE_TEMPLATE.format(phrase="local worker"), {}),
        (NEW_SERVICE_OFFER, OPERATOR_ROUTE_NOTE_TEMPLATE.format(phrase="service you run"), {}),
        (PLUGIN_QUESTION_ANSWER, OPERATOR_ROUTE_NOTE_TEMPLATE.format(phrase="local worker"), {}),
        (DIRECTORY_SEARCH_ANSWER, OPERATOR_ROUTE_NOTE_TEMPLATE.format(phrase="Local worker"), {}),
        (LOCAL_SESSION_PICK, OPERATOR_ROUTE_NOTE_TEMPLATE.format(phrase="your PC"), {}),
        (NEW_SERVICE_OFFER, OPERATOR_ROUTE_NOTE_TEMPLATE.format(phrase="service you run"), {"turn_id": "turn-1"}),
        (LOCAL_SESSION_PICK, OPERATOR_ROUTE_NOTE_TEMPLATE.format(phrase="your PC"), {"stop_hook_active": True}),
        (NO_ACCOUNT_INPUT, INABILITY_CLAIM_NOTE_TEMPLATE.format(phrase="I couldn't"), {}),
        (READ_ONLY_BROWSER, INABILITY_CLAIM_NOTE_TEMPLATE.format(phrase="is read-only for me"), {}),
        (UNABLE_TO_START, INABILITY_CLAIM_NOTE_TEMPLATE.format(phrase="I'm unable to"), {}),
        (CANNOT_PROVE_HERE, INABILITY_CLAIM_NOTE_TEMPLATE.format(phrase="I can't"), {}),
        (STEP_REPLY, USER_STEP_NOTE_TEMPLATE.format(phrase="need you"), {"turn_id": "turn-1"}),
    ],
)
def test_should_allow_the_once_held_reply_and_carry_its_note_to_the_next_prompt(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    reply_text: str,
    expected_note: str,
    all_extra_fields: dict[str, object],
) -> None:
    stop_exit_code, stop_output, next_context = _stop_then_next_prompt(
        monkeypatch, capsys, tmp_path, reply_text, all_extra_fields
    )
    assert stop_exit_code == 0
    assert stop_output == {}
    assert next_context.startswith(REPLY_NOTES_LEAD)
    assert expected_note in next_context
    _, after_output = _run_hook(
        monkeypatch, capsys, tracking_nudge.main, {"session_id": SESSION_ID, "prompt": NEXT_PROMPT}
    )
    assert REPLY_NOTES_LEAD not in json.dumps(after_output)


@pytest.mark.parametrize(
    "reply_text",
    [
        ONE_SETTING_PATH,
        ONE_YES_ASK,
        "Both builds passed.",
        FIRED_ON_ACCOUNT,
        SECOND_BROWSER,
        TEST_THAT_CANNOT_FAIL,
        NO_WAY_TO_KNOW,
        NO_ROUTE_TO_HOST,
        COULD_NOT_REPRODUCE,
    ],
)
def test_should_allow_a_reply_that_took_the_route_and_carry_no_note(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path, reply_text: str
) -> None:
    assert _stop_then_next_prompt(monkeypatch, capsys, tmp_path, reply_text, {}) == (0, {}, "")


def test_should_record_no_note_inside_a_review_child(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv("CLAUDE_TURN_REVIEW_CHILD", "1")
    assert _stop_then_next_prompt(monkeypatch, capsys, tmp_path, NO_ACCOUNT_INPUT, {}) == (0, {}, "")


def test_should_write_no_note_through_a_symbolic_link_at_the_findings_path(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    linked_file = tmp_path / "linked.txt"
    linked_file.write_text("kept\n", encoding="utf-8")
    (tmp_path / "markers" / f"claude-reply-findings-{SESSION_ID}.jsonl").symlink_to(linked_file)
    assert _stop_then_next_prompt(monkeypatch, capsys, tmp_path, NO_ACCOUNT_INPUT, {}) == (0, {}, "")
    assert linked_file.read_text(encoding="utf-8") == "kept\n"
