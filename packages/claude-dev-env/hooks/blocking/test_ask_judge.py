"""Behavioral tests that the ask judge hook shows the user nothing but a short refusal of a needless ask."""

import json
import os
import subprocess
import sys
from pathlib import Path

HOOK_PATH = Path(__file__).resolve().parent / "ask_judge.py"
STUB_JUDGE = """#!/usr/bin/env python3
import json, os, sys
if sys.argv[1:3] == ["auth", "status"]:
    print(json.dumps({"loggedIn": os.environ["SIGNED_IN"] == "yes"}))
    sys.exit(0)
prompt = sys.stdin.read()
name = "ASK_VERDICT" if "Needless asks include" in prompt else "CLAIM_VERDICT"
print(json.dumps({"result": os.environ[name]}))
"""
PASS = '{"ok": true}'


def _run_hook(
    folder: Path, ask_verdict: str, claim_verdict: str, signed_in: str = "yes", message: str = ""
) -> str:
    stub = folder / "claude"
    stub.write_text(STUB_JUDGE, encoding="utf-8")
    stub.chmod(0o755)
    (folder / "claude.cmd").write_text(f'@"{sys.executable}" "{stub}" %*\n', encoding="utf-8")
    completed = subprocess.run(
        [sys.executable, str(HOOK_PATH)],
        input=json.dumps({"tool_name": "AskUserQuestion", "tool_input": {"text": message}}),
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


def test_a_passing_message_prints_nothing(tmp_path: Path) -> None:
    assert _run_hook(tmp_path, PASS, PASS) == ""


def test_an_unsourced_claim_reaches_only_the_agent(tmp_path: Path) -> None:
    answer = json.loads(_run_hook(tmp_path, PASS, '{"ok": false, "reason": "Facts: 1."}'))
    specific = answer["hookSpecificOutput"]
    assert "permissionDecision" not in specific
    assert specific["additionalContext"] == "Facts: 1."


def test_a_needless_ask_is_denied_with_the_reason_alone(tmp_path: Path) -> None:
    answer = json.loads(_run_hook(tmp_path, '{"ok": false, "reason": "Needless ask: x"}', PASS))
    specific = answer["hookSpecificOutput"]
    assert specific["permissionDecision"] == "deny"
    assert specific["permissionDecisionReason"] == "Needless ask: x"


def test_a_failing_verdict_amid_prose_and_without_a_reason_still_denies(tmp_path: Path) -> None:
    answer = json.loads(_run_hook(tmp_path, 'Checked {a}. {"ok": false}', PASS))
    assert answer["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_a_quoted_failing_verdict_before_a_passing_answer_passes(tmp_path: Path) -> None:
    assert _run_hook(tmp_path, 'It quotes {"ok": false} only. {"ok": true}', PASS) == ""


def test_a_failing_answer_with_broken_quoting_still_denies(tmp_path: Path) -> None:
    broken = '{"ok": false, "reason": "Needless ask: "Should I push?""}'
    answer = json.loads(_run_hook(tmp_path, broken, PASS))
    assert answer["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_a_broken_answer_keeps_its_reason_in_either_key_order(tmp_path: Path) -> None:
    broken = '{"reason": "Needless ask: "Should I push?"", "ok": false}'
    answer = json.loads(_run_hook(tmp_path, broken, PASS))
    reason = answer["hookSpecificOutput"]["permissionDecisionReason"]
    assert reason == 'Needless ask: "Should I push?"'


def test_without_a_signed_in_judge_the_agent_is_told_to_check(tmp_path: Path) -> None:
    answer = json.loads(_run_hook(tmp_path, PASS, PASS, signed_in="no"))
    specific = answer["hookSpecificOutput"]
    assert "permissionDecision" not in specific
    assert "check it yourself" in specific["additionalContext"]
    assert answer["suppressOutput"] is True


def test_a_quoted_pass_before_a_broken_refusal_still_denies(tmp_path: Path) -> None:
    broken = 'Like {"ok": true}. {"ok": false, "reason": "Needless ask: "Should I push?""}'
    answer = json.loads(_run_hook(tmp_path, broken, PASS))
    assert answer["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_a_passing_answer_after_a_broken_example_passes(tmp_path: Path) -> None:
    quoted = 'Not {"ok": false, "reason": "say "this""}. {"ok": true}'
    assert _run_hook(tmp_path, quoted, PASS) == ""


def test_a_failing_example_with_no_verdict_after_it_passes(tmp_path: Path) -> None:
    quoted = 'The example verdict is {"ok": false}. I could not decide.'
    assert _run_hook(tmp_path, quoted, PASS) == ""


def test_a_single_quoted_reason_is_still_read(tmp_path: Path) -> None:
    broken = """{"ok": false, "reason": 'Needless ask: push it'}"""
    answer = json.loads(_run_hook(tmp_path, broken, PASS))
    reason = answer["hookSpecificOutput"]["permissionDecisionReason"]
    assert reason == "Needless ask: push it"


def test_without_a_judge_an_ask_is_held_once_then_posts(tmp_path: Path) -> None:
    message = "Should I push the fix?"
    first = json.loads(_run_hook(tmp_path, PASS, PASS, signed_in="no", message=message))
    second = json.loads(_run_hook(tmp_path, PASS, PASS, signed_in="no", message=message))
    assert first["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "permissionDecision" not in second["hookSpecificOutput"]


def test_without_a_judge_a_question_mark_in_a_link_or_code_is_no_ask(tmp_path: Path) -> None:
    message = "Passed: https://example.org/runs?status=passed and `grep -c 'a?' log`."
    printed = _run_hook(tmp_path, PASS, PASS, signed_in="no", message=message)
    assert "permissionDecision" not in json.loads(printed)["hookSpecificOutput"]


def test_a_refusal_that_opens_the_answer_stands_when_prose_follows_it(tmp_path: Path) -> None:
    refusal = '{"ok": false, "reason": "Needless ask: x"}'
    for each_answer in (f"{refusal}\nThe agent can push.", f"```json\n{refusal}\n```\nIt can push."):
        answer = json.loads(_run_hook(tmp_path, each_answer, PASS))
        assert answer["hookSpecificOutput"]["permissionDecision"] == "deny"
