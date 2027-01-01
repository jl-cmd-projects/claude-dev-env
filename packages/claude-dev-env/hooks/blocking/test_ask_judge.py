"""Behavioral tests that the ask judge hook shows the user nothing but a short refusal of a needless ask."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ask_judge import unjudged_ask_reason
from hooks_constants.ask_judge_constants import UNJUDGED_ASK_CONTEXT, UNJUDGED_ASK_REASON
from hooks_constants.stop_judge_constants import NEEDED_ASK_CRITERIA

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
@pytest.mark.parametrize(
    ("tool_name", "tool_input"),
    [
        ("mcp__hearthbot__post_message", {"text": MERGE_ASK, "update_type": "result"}),
        ("mcp__hearthbot__post_message", {"text": READY_ASK, "update_type": "result"}),
        ("mcp__hearthbot__post_message", {"text": RELAYED_ASK}),
        ("mcp__hearthbot__request_decision", {"question": "Base branch"}),
    ],
    ids=["merge", "ready", "relayed", "card"],
)
def test_a_past_needless_ask_is_denied_before_it_posts_when_no_judge_answers(
    tmp_path: Path, tool_name: str, tool_input: dict[str, object], ask_verdict: str, signed_in: str
) -> None:
    message = {"tool_name": tool_name, "tool_input": tool_input}
    first = json.loads(_run_hook(tmp_path, ask_verdict, PASS, signed_in, session_id="s1", **message))
    resent = json.loads(_run_hook(tmp_path, ask_verdict, PASS, signed_in, session_id="s1", **message))
    assert first["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "marking that pull request ready" in first["hookSpecificOutput"]["additionalContext"]
    assert "permissionDecision" not in resent["hookSpecificOutput"]


@pytest.mark.parametrize(
    ("tool_input", "is_denied"),
    [
        ({"text": "PR 12 waits.", "update_type": "needs_you"}, True),
        ({"text": "PR 12 merged.", "update_type": "result"}, False),
        ({"text": "PR 12 merged.", "update_type": ["ready"]}, False),
        ({"title": "Review the cache key change"}, False),
        *(
            ({"text": each_ask}, True)
            for each_ask in (
                "Ready to merge? \ud800",
                "Is it OK to push the fix?",
                "Approve PR 240 and I will merge it.",
                "Reply ready and I will start.",
                "Let me know if you want more.",
                "[Approve the pull request](https://example.com/1) and I will merge it.",
                "- [ ] Approve PR 240",
                "Say yes and I'll merge it.",
                "PR 240 is open — reply ready and I start.",
                "Review PR 240 and merge it.",
                "The fix is in version 2. Merge it.",
                "[Merge it now?](https://example.com)",
                'Your pick: "Merge it?"',
                "Merge it now?!",
                "Which branch is the base?",
                "Which branch is the base?\n\nBoth checks are green.",
                "Two are open.\n\n**Which branch should be the base?**",
                "Which base, main or dev? I lean to main.",
                "Ready for your review.",
                "Your approval is needed.",
                "You can merge it now.",
            )
        ),
        *(
            ({"text": each_report}, False)
            for each_report in (
                "I merged it after your approval on Monday.",
                "The logs tell me the cache was stale.",
                "**What changed?** The cache is keyed by head.",
                "**What changed?**\n\nThe cache is keyed by head.",
                "Why did it fail? The cache was stale.",
                "Review found two bugs, both fixed.",
                "Merge queue is green.",
                "I'll fix the two findings, then merge it.",
                "I'll push the fix, confirm the checks pass, and report back.",
                "Reply posted on the review thread.",
                "Working through it now:\n- Review the diff\n- Push the fix",
                "Plan:\n1. Review the diff\n2. Push the fix",
                "Next: review the diff, then push.",
                "Nothing for you to do.",
                "Nothing needs you right now.",
                "The label reads `needs you`.",
            )
        ),
    ],
)
def test_without_a_judge_only_a_message_that_asks_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tool_input: dict[str, object], is_denied: bool
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    hook_fields = {"tool_name": "mcp__hearthbot__post_message", "tool_input": tool_input, "session_id": "s1"}
    assert (unjudged_ask_reason(json.dumps(hook_fields)) is not None) is is_denied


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


CREDIT_OPTIONS = [{"label": "Yes, up to 290 credits"}, {"label": "No credits for now"}]


@pytest.mark.parametrize(
    ("message", "is_denied"),
    [
        ({"question": "Spend up to 290 Flow credits on testing the new prompt template?"}, True),
        ({"question": "How large should the test be?", "options": CREDIT_OPTIONS}, True),
        ({"questions": [{"question": "How large?", "options": CREDIT_OPTIONS}]}, True),
        ("Flow credits, merging and the full portfolio still wait for your yes.", True),
        ("The template is ready. Should I use 36 credits to test it?", True),
        ("Is it OK to spend Flow credits on this?", True),
        ("Want me to run it? It costs 36 credits.", True),
        ("The test takes 36 credits. Shall I go ahead?", True),
        ("Shall I go ahead with the 36-credit test?", True),
        ("Flow is out of credits. Should I buy 500 credits for $10?", False),
        ("I used 36 credits. Should the sky be darker?", False),
        ("I used 36 credits, and the pull request needs your approval.", False),
        ("The test clips cost 36 credits and 254 are left.", False),
        ("Which name should the film credits show?", False),
        ('The card that asked "Spend up to 290 Flow credits on testing?" is now refused.', False),
        ("Did the run use the credits of the wrong account? I am checking.", False),
        ("Should I use the credit card picker skill?", False),
        ({"question": "Spend up to 290 credits?", "options": ["Yes", "No"]}, True),
        ("Let me know if I can spend 36 credits on the test.", True),
        ("Each API call costs 2 credits. Should I force-push main?", False),
        ("The render takes 36 credits. Should I delete the old production folder?", False),
        ("Deploying will use 3 credits. Should I go ahead?", False),
        ("Should I pay 20 dollars for 500 credits?", False),
        ("Should I renew the plan to get 500 credits?", False),
        ("Flow shows 0 credits. Can I get 500 more credits?", False),
        ("Should I spend 36 credits? The balance is empty.", False),
        ("Should I use 36 credits? This account is billed per use.", False),
        ("Should the app cap credits per user at 50?", False),
        ("Should the pricing page list 500 credits or 1000 credits?", False),
        ("How many credits does each render cost?", False),
        ("Let me know which name the film credits should show.", False),
        ("Please confirm the closing credits spelling.", False),
        ("Please approve the credits page design.", False),
        ({"question": "Which pack do you want?", "options": [{"label": "500 credits"}]}, False),
        ({"question": "What should the button say?", "options": [{"label": '"Use 5 credits"'}]}, False),
        ("You told me to ask before using credits. Should I use 36 credits on the test?", False),
        ("The film credits wait for your approval.", False),
        ("Can I use the closing credits from the old theme?", False),
        ("The render takes 36 credits. Should I rename the file?", False),
        ("36 credits were used, and two pull requests wait for your approval.", False),
        ("May I spend about 100 Flow credits on three more clips?", True),
        ("OK to use 200 credits?", True),
        ("How many Flow credits may I spend?", True),
        ("Can I spend more Flow credits tonight?", True),
        ("Is it okay to spend credits on this?", True),
        ("Use 36 Flow credits for the lantern test?", True),
        ("It will cost 36 credits. OK to go ahead?", True),
    ],
)
def test_only_an_ask_to_spend_held_credits_is_denied_with_no_judge_signed_in(
    tmp_path: Path, message: str | dict[str, object], is_denied: bool
) -> None:
    tool_input = {"text": message} if isinstance(message, str) else message
    printed = _run_hook(tmp_path, PASS, PASS, signed_in="no", tool_name=CHAT_TOOL_NAME, tool_input=tool_input)
    assert ('"deny"' in printed) is is_denied


def test_the_refusal_leaves_the_needed_asks_to_the_one_list() -> None:
    assert "the list of needed asks added beside this refusal" in UNJUDGED_ASK_REASON
    assert "cannot be undone" in NEEDED_ASK_CRITERIA
    assert "cannot be undone" not in UNJUDGED_ASK_REASON
    assert NEEDED_ASK_CRITERIA in UNJUDGED_ASK_CONTEXT
