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
    session_id: str | None = None,
    transcript_path: Path | None = None,
) -> str:
    stub = folder / "claude"
    stub.write_text(STUB_JUDGE, encoding="utf-8")
    stub.chmod(0o755)
    (folder / "claude.cmd").write_text(f'@"{sys.executable}" "{stub}" %*\n', encoding="utf-8")
    completed = subprocess.run(
        [sys.executable, str(script_path)],
        input=json.dumps(
            {
                "tool_name": tool_name,
                "tool_input": tool_input or {"text": "Done."},
                "session_id": session_id,
                "transcript_path": str(transcript_path or ""),
            }
        ),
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


MERGE_ASK = (
    "1. **Auto mode rule:** the change you approved is ready for you to merge in [the review receipt rule pull"
    " request](https://github.com/acme/tools/pull/240). Both checks are green."
)
READY_ASK = (
    "2. **Old issues:** [this draft](https://github.com/acme/app/pull/15430) closes nine"
    ' of the 16 old review issues. Reply "ready" and I\'ll start its full checks and review.'
)
RELAYED_ASK = "Can I take PR 15430 out of draft to start its full checks and review?"


@pytest.mark.parametrize(
    ("ask_verdict", "signed_in"), [(PASS, "no"), ("usage limit", "yes")], ids=["signed out", "no verdict"]
)
@pytest.mark.parametrize("message_text", [MERGE_ASK, READY_ASK, RELAYED_ASK], ids=["merge", "ready", "relayed"])
def test_a_past_needless_ask_is_denied_before_it_posts_when_no_judge_answers(
    tmp_path: Path, message_text: str, ask_verdict: str, signed_in: str
) -> None:
    message = {"tool_name": "mcp__hearthbot__post_message", "tool_input": {"text": message_text, "update_type": "result"}}
    first = json.loads(_run_hook(tmp_path, ask_verdict, PASS, signed_in, session_id="s1", **message))
    resent = json.loads(_run_hook(tmp_path, ask_verdict, PASS, signed_in, session_id="s1", **message))
    assert first["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "marking that pull request ready" in first["hookSpecificOutput"]["additionalContext"]
    assert "permissionDecision" not in resent["hookSpecificOutput"]


@pytest.mark.parametrize(
    ("tool_name", "tool_input", "is_denied"),
    [
        ("mcp__hearthbot__request_decision", {"question": "Merge it now?"}, True),
        ("mcp__hearthbot__post_message", {"text": "PR 12 waits.", "update_type": "needs_you"}, True),
        ("mcp__hearthbot__post_message", {"text": "PR 12 merged.", "update_type": "result"}, False),
        ("mcp__hearthbot__post_message", {"text": "PR 12 merged.", "update_type": ["ready"]}, False),
        ("mcp__hearthbot__post_message", {"text": "Ready to merge? \ud800"}, True),
        ("mcp__hearthbot__post_message", {"text": "Is it OK to push the fix?"}, True),
        ("mcp__hearthbot__post_message", {"text": "Approve PR 240 and I will merge it."}, True),
        ("mcp__hearthbot__post_message", {"text": "Reply ready and I will start."}, True),
        ("mcp__hearthbot__post_message", {"text": "Let me know if you want more."}, True),
        ("mcp__hearthbot__post_message", {"text": "[Approve the pull request](https://example.com/1) and I will merge it."}, True),
        ("mcp__hearthbot__post_message", {"text": "- [ ] Approve PR 240"}, True),
        ("mcp__hearthbot__post_message", {"text": "Say yes and I'll merge it."}, True),
        ("mcp__hearthbot__post_message", {"text": "PR 240 is open — reply ready and I start."}, True),
        ("mcp__hearthbot__post_message", {"text": "Review PR 240 and merge it."}, True),
        ("mcp__hearthbot__post_message", {"text": "[Merge it now?](https://example.com)"}, True),
        ("mcp__hearthbot__post_message", {"text": "Your pick: \"Merge it?\""}, True),
        ("mcp__hearthbot__post_message", {"text": "Merge it now?!"}, True),
        ("mcp__hearthbot__post_message", {"text": "Which branch is the base?"}, True),
        ("mcp__hearthbot__post_message", {"text": "I merged it after your approval on Monday."}, False),
        ("mcp__hearthbot__post_message", {"text": "The logs tell me the cache was stale."}, False),
        ("mcp__hearthbot__post_message", {"text": "**What changed?** The cache is keyed by head."}, False),
        ("mcp__hearthbot__post_message", {"text": "Why did it fail? The cache was stale."}, False),
        ("mcp__hearthbot__post_message", {"text": "Review found two bugs, both fixed."}, False),
        ("mcp__hearthbot__post_message", {"text": "Merge queue is green."}, False),
        ("mcp__hearthbot__post_message", {"text": "I'll fix the two findings, then merge it."}, False),
        ("mcp__hearthbot__post_message", {"text": "I'll push the fix, confirm the checks pass, and report back."}, False),
        ("mcp__hearthbot__post_message", {"text": "Reply posted on the review thread."}, False),
        ("mcp__hearthbot__post_message", {"text": "Working through it now:\n- Review the diff\n- Push the fix"}, False),
        ("mcp__hearthbot__this_task", {"title": "Review the cache key change"}, False),
        ("mcp__hearthbot__post_message", {"text": "Nothing for you to do."}, False),
        ("mcp__hearthbot__post_message", {"text": "Nothing needs you right now."}, False),
        ("mcp__hearthbot__post_message", {"text": "The label reads `needs you`."}, False),
    ],
)
def test_without_a_judge_only_a_message_that_asks_is_denied(
    tmp_path: Path, tool_name: str, tool_input: dict[str, object], is_denied: bool
) -> None:
    printed = _run_hook(tmp_path, PASS, PASS, "no", tool_name=tool_name, tool_input=tool_input, session_id="s1")
    assert ("permissionDecision" in json.loads(printed)["hookSpecificOutput"]) is is_denied


def _prompt_record(prompt_uuid: str, prompt_text: str) -> str:
    return json.dumps({"type": "user", "uuid": prompt_uuid, "message": {"role": "user", "content": prompt_text}}) + "\n"


def test_without_a_judge_a_reworded_ask_posts_and_the_next_prompt_checks_again(tmp_path: Path) -> None:
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_text(_prompt_record("p1", "Fix it."), encoding="utf-8")

    def is_denied(message_text: str) -> bool:
        printed = _run_hook(
            tmp_path, PASS, PASS, "no", tool_name="mcp__hearthbot__post_message",
            tool_input={"text": message_text}, session_id="s1", transcript_path=transcript,
        )
        return "permissionDecision" in json.loads(printed)["hookSpecificOutput"]

    assert is_denied("Merge it now?")
    assert not is_denied("The ruleset requires your approval. Approve it?")
    with transcript.open("a", encoding="utf-8") as transcript_file:
        transcript_file.write(_prompt_record("p2", "<task-notification>done</task-notification>"))
    assert is_denied("Merge it now?")
