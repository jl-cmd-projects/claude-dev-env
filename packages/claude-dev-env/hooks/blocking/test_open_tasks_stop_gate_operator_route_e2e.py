"""The open tasks Stop gate holds a closing reply that routes work to the user's computer, a secret, or a new service.

The held replies are a past session's six answers, reworded with no names. Each
one told the user the work was blocked and sent it to the user's computer,
a token the user would hand over, or a service the user would run. A route
inside the agent's own environment existed the whole time. The passed replies
are the same session's two answers that found that route and asked the user
for one setting and one yes.
"""

from __future__ import annotations

import io
import json
import shutil
import tempfile
from pathlib import Path

import pytest

import open_tasks_stop_gate
from hooks_constants.open_tasks_stop_gate_constants import OPERATOR_ROUTE_REASON_TEMPLATE

SESSION_ID = "s-route"
WORK_PROMPT = "Fix the five rejected packages"
REASON_OPENING = "The closing reply sends work outside your environment"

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
            {"type": "tool_use", "id": "id-1", "name": "TaskCreate", "input": {"subject": "Fix"}}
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
        (LOCAL_WORKER_OFFER, "your PC"),
        (ENVIRONMENT_SETTING_OFFER, "local worker"),
        (NEW_SERVICE_OFFER, "service you run"),
        (PLUGIN_QUESTION_ANSWER, "local worker"),
        (DIRECTORY_SEARCH_ANSWER, "Local worker"),
        (LOCAL_SESSION_PICK, "your PC"),
    ],
)
def test_should_hold_a_reply_that_routes_the_work_to_the_user(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    reply_text: str,
    expected_phrase: str,
) -> None:
    held_reason = _held_reason(monkeypatch, capsys, tmp_path, reply_text, {})
    assert held_reason == OPERATOR_ROUTE_REASON_TEMPLATE.format(phrase=expected_phrase)
    assert held_reason.startswith(REASON_OPENING)


@pytest.mark.parametrize("reply_text", [ONE_SETTING_PATH, ONE_YES_ASK, "Both builds passed."])
def test_should_pass_a_reply_that_asks_only_for_one_setting_or_one_yes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path, reply_text: str
) -> None:
    assert _held_reason(monkeypatch, capsys, tmp_path, reply_text, {}) is None


def test_should_hold_the_reply_once_per_turn(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    held_stop = {"stop_hook_active": True}
    assert _held_reason(monkeypatch, capsys, tmp_path, LOCAL_SESSION_PICK, held_stop) is None


def test_should_hold_the_reply_on_a_codex_stop(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    held_reason = _held_reason(monkeypatch, capsys, tmp_path, NEW_SERVICE_OFFER, {"turn_id": "turn-1"})
    assert held_reason is not None
    assert REASON_OPENING in held_reason
