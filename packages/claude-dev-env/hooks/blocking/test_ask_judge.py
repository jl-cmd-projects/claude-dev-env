"""Behavioral tests that the ask judge hook shows the user nothing but a short refusal of a needless ask."""

import json
import os
import subprocess
import sys
from pathlib import Path

HOOK_PATH = Path(__file__).resolve().parent / "ask_judge.py"
PACKAGE_ROOT = HOOK_PATH.parent.parent.parent
CHAT_TOOL_NAME = "mcp__hearthbot__reply"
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
    folder: Path, ask_verdict: str, claim_verdict: str, signed_in: str = "yes",
    message: str = "",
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
        input=json.dumps({"tool_name": tool_name, "tool_input": tool_input or {"text": message}}),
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
    answer = json.loads(_run_hook(tmp_path, 'Checked {a}.\n{"ok": false}', PASS))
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


def test_without_a_judge_an_ask_on_a_new_line_or_ending_in_a_link_is_held(tmp_path: Path) -> None:
    for each_message in ("Done.\n\nLet me know which one.", "Can you approve https://example.org/pull/5?"):
        printed = _run_hook(tmp_path, PASS, PASS, signed_in="no", message=each_message)
        assert json.loads(printed)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_a_broken_example_before_a_passing_answer_with_a_quote_passes(tmp_path: Path) -> None:
    quoted = 'Not {"ok": false, "reason": "say "this""}. {"ok": true} The "push" line is a statement.'
    assert _run_hook(tmp_path, quoted, PASS) == ""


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


def test_a_quoted_failure_with_a_quoted_word_after_it_passes(tmp_path: Path) -> None:
    quoted = 'The example verdict is {"ok": false}. The "push" line is unclear.'
    assert _run_hook(tmp_path, quoted, PASS) == ""


def test_a_broken_reason_with_a_brace_is_kept_whole(tmp_path: Path) -> None:
    broken = '{"ok": false, "reason": "Needless ask: "Push ${BRANCH} now?""}'
    answer = json.loads(_run_hook(tmp_path, broken, PASS))
    reason = answer["hookSpecificOutput"]["permissionDecisionReason"]
    assert reason == 'Needless ask: "Push ${BRANCH} now?"'


def test_a_refusal_on_its_own_line_stands_between_prose(tmp_path: Path) -> None:
    for each_refusal in ('{"ok": false, "reason": "x"}', '{"ok": false, "reason": "say "x""}'):
        answer_text = f"I checked the ask.\n{each_refusal}\nThe agent can push."
        answer = json.loads(_run_hook(tmp_path, answer_text, PASS))
        assert answer["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_a_broken_example_inside_a_sentence_with_no_verdict_passes(tmp_path: Path) -> None:
    quoted = 'The shape is {"ok": false, "reason": "say "this""}. I could not decide.'
    assert _run_hook(tmp_path, quoted, PASS) == ""


def test_without_a_judge_a_polite_request_is_held(tmp_path: Path) -> None:
    for each_message in ("Please rerun the checks.", "Could you merge it."):
        printed = _run_hook(tmp_path, PASS, PASS, signed_in="no", message=each_message)
        assert json.loads(printed)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_without_a_judge_a_file_name_is_no_ask(tmp_path: Path) -> None:
    attachment = {"text": "Report attached.", "attached_outputs": [{"path": "should I push.txt"}]}
    printed = _run_hook(tmp_path, PASS, PASS, signed_in="no", tool_input=attachment)
    assert "permissionDecision" not in json.loads(printed)["hookSpecificOutput"]


def test_a_signed_in_judge_with_no_verdict_holds_the_ask_once(tmp_path: Path) -> None:
    printed = _run_hook(tmp_path, "I could not decide.", PASS, message="Should I push?")
    assert json.loads(printed)["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert _run_hook(tmp_path, "I could not decide.", PASS, message="Should I push?") == ""


def test_without_a_judge_a_direct_request_is_held(tmp_path: Path) -> None:
    message = "Run the checks and tell me what failed."
    printed = _run_hook(tmp_path, PASS, PASS, signed_in="no", message=message)
    assert json.loads(printed)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_a_verdict_that_is_not_true_or_false_holds_the_ask(tmp_path: Path) -> None:
    printed = _run_hook(tmp_path, '{"ok": null}', PASS, message="Should I push?")
    assert json.loads(printed)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_without_a_judge_a_question_card_with_no_question_mark_is_held(tmp_path: Path) -> None:
    card = {"questions": [{"question": "Pick a merge method", "options": [{"label": "Squash"}]}]}
    printed = _run_hook(tmp_path, PASS, PASS, signed_in="no", tool_input=card)
    assert json.loads(printed)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_a_verdict_example_ending_a_sentence_is_no_refusal(tmp_path: Path) -> None:
    quoted = 'No verdict. The failure format is {"ok": false}.'
    assert _run_hook(tmp_path, quoted, PASS, message="Done.") == ""


def test_a_broken_example_ending_a_sentence_is_no_refusal(tmp_path: Path) -> None:
    quoted = 'No verdict. The format is {"ok": false, "reason": "say "x""}.'
    assert _run_hook(tmp_path, quoted, PASS, message="Done.") == ""
