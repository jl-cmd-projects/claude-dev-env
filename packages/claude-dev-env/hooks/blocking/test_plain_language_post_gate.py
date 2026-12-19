import io
import json
import re
from pathlib import Path

import pytest

import plain_language_post_gate
from hooks_constants.plain_language_post_gate_constants import (
    ALL_CHAT_POST_TOOL_NAMES,
    GATE_SCRIPT_RELATIVE_PATH,
)

HOOKS_JSON_PATH = Path(__file__).resolve().parent.parent / "hooks.json"
SCRIPT_PATTERN = re.compile(r"/hooks/([\w/]+\.py)")
ALL_MATCH_EVERY_TOOL_MATCHERS = ("", "*")
TASK_CARD_TOOL_NAME = "mcp__hearthbot__this_task"


def run_gate(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tool_name: str,
    tool_input: dict[str, object],
) -> str:
    hook_input = {"hook_event_name": "PreToolUse", "tool_name": tool_name, "tool_input": tool_input}
    monkeypatch.setattr(
        "sys.stdin", io.TextIOWrapper(io.BytesIO(json.dumps(hook_input).encode("utf-8")))
    )
    assert plain_language_post_gate.main() == 0
    output = capsys.readouterr().out.strip()
    if not output:
        return ""
    return json.loads(output)["hookSpecificOutput"]["permissionDecisionReason"]


def scripts_reaching(tool_name: str) -> list[str]:
    all_groups = json.loads(HOOKS_JSON_PATH.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    return [
        each_script
        for each_group in all_groups
        if each_group.get("matcher", "") in ALL_MATCH_EVERY_TOOL_MATCHERS
        or re.fullmatch(each_group["matcher"], tool_name)
        for each_hook in each_group["hooks"]
        for each_script in SCRIPT_PATTERN.findall(each_hook.get("command", ""))
    ]


@pytest.mark.parametrize("tool_name", sorted(ALL_CHAT_POST_TOOL_NAMES))
def test_every_chat_posting_route_reaches_the_gate_once(tool_name: str) -> None:
    assert scripts_reaching(tool_name).count(GATE_SCRIPT_RELATIVE_PATH) == 1


def test_every_hearthbot_tool_that_posts_text_is_covered() -> None:
    all_gate_matchers = [
        each_group["matcher"]
        for each_group in json.loads(HOOKS_JSON_PATH.read_text(encoding="utf-8"))["hooks"][
            "PreToolUse"
        ]
        for each_hook in each_group["hooks"]
        if GATE_SCRIPT_RELATIVE_PATH in each_hook.get("command", "")
    ]
    all_matched_names = {
        each_name
        for each_matcher in all_gate_matchers
        for each_name in ALL_CHAT_POST_TOOL_NAMES
        if re.fullmatch(each_matcher, each_name)
    }
    assert all_matched_names == ALL_CHAT_POST_TOOL_NAMES


@pytest.mark.parametrize("tool_name", sorted(ALL_CHAT_POST_TOOL_NAMES))
def test_should_deny_a_chat_post_with_a_short_form(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tool_name: str
) -> None:
    posted_field = "question" if tool_name == TASK_CARD_TOOL_NAME else "text"
    reason = run_gate(monkeypatch, capsys, tool_name, {posted_field: "the PR took 943s"})
    assert "Line 1, column 5: short-form: PR" in reason
    assert "time-unit: 943s" in reason


def test_should_allow_clean_chat_post(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    clean_text = "The pull request took 943 seconds."
    assert run_gate(monkeypatch, capsys, "mcp__hearthbot__reply", {"text": clean_text}) == ""


def test_should_allow_fenced_code_and_closed_folds(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folded_text = (
        "The run finished.\n\n```text\nPR took 943s\n```\n\n"
        "<details>\n<summary>Log</summary>\n\nPR took 943s\n\n</details>\n"
    )
    assert run_gate(monkeypatch, capsys, "mcp__hearthbot__reply", {"text": folded_text}) == ""


def test_should_ignore_other_tools(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_gate(monkeypatch, capsys, "mcp__hearthbot__react", {"text": "PR"}) == ""


def test_should_warn_the_user_when_the_checker_cannot_load(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def failing_loader() -> None:
        raise ImportError("checker missing")

    monkeypatch.setattr(plain_language_post_gate, "load_findings_finder", failing_loader)
    hook_input = {
        "hook_event_name": "PreToolUse",
        "tool_name": "mcp__hearthbot__reply",
        "tool_input": {"text": "the PR took 943s"},
    }
    monkeypatch.setattr(
        "sys.stdin", io.TextIOWrapper(io.BytesIO(json.dumps(hook_input).encode("utf-8")))
    )
    assert plain_language_post_gate.main() == 0
    decision = json.loads(capsys.readouterr().out.strip())
    assert "hookSpecificOutput" not in decision
    assert "checker missing" in decision["systemMessage"]


def test_should_check_every_text_field_of_a_task_update(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    task_update = {
        "question": "Which plan should we pick?",
        "facts": "The run took 943s.",
        "steps": "\u2731 Open the PR",
    }
    reason = run_gate(monkeypatch, capsys, TASK_CARD_TOOL_NAME, task_update)
    assert "time-unit: 943s" in reason
    assert "short-form: PR" in reason
    assert "Which plan" not in reason


def test_should_quote_the_line_the_finding_is_on(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    text = "Intro line\u2028second line with PR in it\nthird line"
    reason = run_gate(monkeypatch, capsys, "mcp__hearthbot__reply", {"text": text})
    assert "second line with PR in it" in reason
