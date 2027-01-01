"""Behavioral tests that the ask judge hook shows the user nothing but a short refusal of a needless ask."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOK_PATH = Path(__file__).resolve().parent / "ask_judge.py"
PACKAGE_ROOT = HOOK_PATH.parent.parent.parent
CHAT_TOOL_NAME = "mcp__hearthbot__reply"
STUB_JUDGE = """#!/usr/bin/env python3
import json, os, sys
if sys.argv[1:3] == ["auth", "status"]:
    print(json.dumps({"loggedIn": os.environ["SIGNED_IN"] == "yes"}))
    sys.exit(0)
prompt = sys.stdin.read()
if "--json-schema" not in sys.argv:
    sys.exit(1)
name = "ASK_VERDICT" if "Needless asks include" in prompt else "CLAIM_VERDICT"
if os.environ[name] == "usage limit":
    print(json.dumps({"is_error": True, "api_error_status": 429, "result": "You've hit your weekly limit"}))
    sys.exit(1)
try:
    verdict = json.loads(os.environ[name])
except ValueError:
    print(json.dumps({"result": os.environ[name]}))
else:
    print(json.dumps({"result": "Verdict given.", "structured_output": verdict}))
"""
PASS = '{"ok": true}'
QUESTION_CARD = {
    "questions": [
        {
            "header": "Where to run",
            "question": "Where should the labeler run?",
            "multiSelect": False,
            "options": [
                {"label": "Move it to the PC", "description": "Labels appear only while the PC is on."},
                {"label": "Keep it on the NAS", "description": "You sign each account in yourself."},
            ],
        }
    ]
}


def _run_hook(
    folder: Path, ask_verdict: str, claim_verdict: str, signed_in: str = "yes",
    script_path: Path = HOOK_PATH,
    tool_name: str = "AskUserQuestion",
    tool_input: dict[str, object] | None = None,
) -> str:
    stub = folder / "claude"
    stub.write_text(STUB_JUDGE, encoding="utf-8")
    stub.chmod(0o755)
    (folder / "claude.cmd").write_text(f'@"{sys.executable}" "{stub}" %*\n', encoding="utf-8")
    completed = subprocess.run(
        [sys.executable, str(script_path)],
        input=json.dumps({"tool_name": tool_name, "tool_input": tool_input or {"text": "Done."}}),
        capture_output=True,
        text=True,
        check=True,
        env={
            **os.environ,
            "PATH": f"{folder}{os.pathsep}{os.environ['PATH']}",
            "SIGNED_IN": signed_in,
            "TMPDIR": str(folder),
            "TEMP": str(folder),
            "ASK_VERDICT": ask_verdict,
            "CLAIM_VERDICT": claim_verdict,
        },
    )
    return completed.stdout


@pytest.mark.parametrize("ask_verdict", [PASS, PASS + ' No "ok": false case applies.'])
def test_a_passing_message_prints_nothing(tmp_path: Path, ask_verdict: str) -> None:
    assert _run_hook(tmp_path, ask_verdict, PASS) == ""


def test_an_unsourced_claim_reaches_only_the_agent(tmp_path: Path) -> None:
    answer = json.loads(_run_hook(tmp_path, PASS, '{"ok": false, "reason": "Facts: 1."}'))
    specific = answer["hookSpecificOutput"]
    assert "permissionDecision" not in specific
    assert specific["additionalContext"] == "Facts: 1."


@pytest.mark.parametrize("remark", ["", " The ask fits none of 1 to 5."])
def test_a_needless_ask_is_denied_with_the_reason_alone(tmp_path: Path, remark: str) -> None:
    answer = json.loads(_run_hook(tmp_path, '{"ok": false, "reason": "Needless ask: x"}' + remark, PASS))
    specific = answer["hookSpecificOutput"]
    assert specific["permissionDecision"] == "deny"
    assert specific["permissionDecisionReason"] == "Needless ask: x"
    assert "additionalContext" not in specific


def _registered_script_path() -> Path:
    settings = json.loads((PACKAGE_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8-sig"))
    all_commands = [
        each_hook["command"]
        for each_group in settings["hooks"]["PreToolUse"]
        if CHAT_TOOL_NAME in each_group.get("matcher", "").split("|")
        for each_hook in each_group["hooks"]
        if each_hook["type"] == "command" and HOOK_PATH.name in each_hook["command"]
    ]
    assert len(all_commands) == 1
    return Path(all_commands[0].split(" ", 1)[1].replace("${CLAUDE_PLUGIN_ROOT}", str(PACKAGE_ROOT)))


def test_the_registered_chat_hook_refuses_an_ask_and_lets_a_claim_post_e2e(tmp_path: Path) -> None:
    refusal = '{"ok": false, "reason": "Needless ask: x"}'
    registered = {"script_path": _registered_script_path(), "tool_name": CHAT_TOOL_NAME}
    denied = json.loads(_run_hook(tmp_path, refusal, PASS, **registered))["hookSpecificOutput"]
    claim = '{"ok": false, "reason": "Facts: 1."}'
    posted = json.loads(_run_hook(tmp_path, PASS, claim, **registered))["hookSpecificOutput"]
    assert denied["permissionDecision"] == "deny"
    assert "permissionDecision" not in posted
    assert posted["additionalContext"] == "Facts: 1."


def test_a_failing_verdict_without_a_reason_still_denies(tmp_path: Path) -> None:
    answer = json.loads(_run_hook(tmp_path, '{"ok": false}', PASS))
    assert answer["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize(
    ("ask_verdict", "signed_in"),
    [
        (PASS, "no"),
        ("usage limit", "yes"),
        ("I could not decide.", "yes"),
        ('No verdict. The failure format is {"ok": false}.', "yes"),
        ('{"ok": null}', "yes"),
        (PASS + ' On a second look: {"ok": false, "reason": "Needless ask: x"}', "yes"),
        (PASS + ' On a second look: { "reason": "Needless ask: x', "yes"),
    ],
)
def test_without_a_verdict_a_question_posts_and_the_agent_is_told_to_check(
    tmp_path: Path, ask_verdict: str, signed_in: str
) -> None:
    printed = _run_hook(tmp_path, ask_verdict, PASS, signed_in=signed_in, tool_input=QUESTION_CARD)
    answer = json.loads(printed)
    assert "permissionDecision" not in answer["hookSpecificOutput"]
    assert "check it yourself" in answer["hookSpecificOutput"]["additionalContext"]
    assert answer["suppressOutput"] is True


CREDIT_CARD = {
    "question": "Spend up to 290 Flow credits on testing the new prompt template?",
    "options": [
        {"label": "Yes, up to 290 credits", "consequence": "36 clips of 6 s at 360p, then 3 full 720p clips."},
        {"label": "No credits for now", "consequence": "I improve the template from past clips only."},
    ],
    "recommended": 0,
    "reason": "It leaves room to fix the template once.",
}


@pytest.mark.parametrize(
    "tool_input",
    [
        CREDIT_CARD,
        {"question": "How large should the test be?", "options": CREDIT_CARD["options"]},
        {"questions": [{"question": "How large?", "options": CREDIT_CARD["options"]}]},
        {"text": "Flow credits, merging and the full portfolio still wait for your yes."},
        {"text": "The template is ready. Should I use 36 credits to test it?"},
        {"text": "Is it OK to spend Flow credits on this?"},
        {"text": "Want me to run it? It costs 36 credits."},
        {"text": "The test takes 36 credits. Shall I go ahead?"},
        {"text": "Shall I go ahead with the 36-credit test?"},
    ],
)
@pytest.mark.parametrize("signed_in", ["yes", "no"])
def test_an_ask_to_spend_held_credits_is_denied_with_or_without_a_judge(
    tmp_path: Path, tool_input: dict[str, object], signed_in: str
) -> None:
    answer = json.loads(
        _run_hook(tmp_path, PASS, PASS, signed_in=signed_in, tool_name=CHAT_TOOL_NAME, tool_input=tool_input)
    )
    assert answer["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "yours to spend" in answer["hookSpecificOutput"]["permissionDecisionReason"]


@pytest.mark.parametrize(
    "text",
    [
        "Flow is out of credits. Should I buy 500 credits for $10?",
        "I used 36 credits. Should the sky be darker?",
        "I used 36 credits, and the pull request needs your approval.",
        "The test clips cost 36 credits and 254 are left.",
        "Which name should the film credits show?",
        'The card that asked "Spend up to 290 Flow credits on testing?" is now refused.',
        "Did the run use the credits of the wrong account? I am checking.",
        "Should I use the credit card picker skill?",
    ],
)
def test_a_new_charge_a_count_or_another_ask_posts(tmp_path: Path, text: str) -> None:
    assert _run_hook(tmp_path, PASS, PASS, tool_name=CHAT_TOOL_NAME, tool_input={"text": text}) == ""
