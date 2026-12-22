"""Behavior tests for the deferred pull request gate, run through the hook script."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from stop_note_test_support import take_stop_finding

pytestmark = pytest.mark.usefixtures("isolated_notes")

_BLOCKING_DIR = Path(__file__).resolve().parent
_HOOKS_ROOT = _BLOCKING_DIR.parent
HOOK_SCRIPT = _BLOCKING_DIR / "deferred_pull_request_gate.py"
HOOKS_CONFIG = _HOOKS_ROOT / "hooks.json"
SCRIPT_COMMAND = "python3 ${CLAUDE_PLUGIN_ROOT}/hooks/blocking/deferred_pull_request_gate.py"
SESSION_ID = "deferred-pull-request-session"
GATE_RULE = "deferred_pull_request_gate"

ALL_DEFERRING_MESSAGES = [
    "Once #12639 merges, I'll open two more small PRs. The first sends a test run to your PC.",
    "Two more small PRs come after #12639 merges: one for the PC fallback and one for the proof record.",
    "The two still to come, after #12639 merges, are sending a test run to Jon's PC and making the proof record.",
    "Both are up.\n\n- PR C waits until #12639 merges.",
    "I'm holding the docs slice until the first pull request lands.",
    "Once [#12639](https://github.com/o/r/pull/12639) merges, I'll open two more small PRs.",
    "Both slices are ready.\nI'll open the proof record PR\nafter #12639 merges.",
    "We'll file the fallback PR once #12639 merges.",
    "The next slice goes up once #12 lands.",
    "Next up: PR C, after #12 merges.",
    "The follow-up PR will be opened after #12 merges.",
    "PR B is waiting on #12 to merge.",
    "After #12 is merged I will open the follow-up.",
    "I'll push the follow-up once #12 is merged.",
    "As soon as #12 merges, I'll open the next PR.",
    "I'll hold off on the docs PR until #12 merges.",
    "The docs PR is blocked until #12 merges.",
    "PR D is opened once #12 merges.",
    "The follow-up PR is filed after #12 merges.",
    "PR D is parked in the queue until #12 merges.",
    "PR E is to come, once #12 merges.",
    "PR E is created only after #12 lands.",
    "I'll open the rest of the PRs after #12 lands.",
    "I'm holding PR #13 now until #12 merges.",
    "Parking #13 for now until #12 merges.",
    "Slice B is blocked by slice A until #12 lands.",
]
ALL_PASSING_MESSAGES = [
    "Both PRs are open: [#12639](https://github.com/o/r/pull/12639) and [#12641](https://github.com/o/r/pull/12641).",
    "PR C waits until #12639 merges, since it calls `run_proof`, which only #12639 adds.",
    "Your listener picks this up within 15 minutes, once #12616 merges.",
    "The fix is merged into main as #12616. You don't need to do anything.",
    "Auto-merge is on, so it merges once its checks pass.",
    "> Once #12639 merges, I'll open two more PRs.\n\nThat plan was wrong, so all four are open now.",
    "```\nOnce #12639 merges, open PR C.\n```\nAll slices are open.",
    "When #12 merges, the deploy starts.",
    "Once #12 merges, the job starts on your PC.",
    "CI will start once the PR merges.",
    "Release Please opens a release PR when #12 merges.",
    "Nothing waits on #12 when it merges.",
    "After #12 merged, I opened #13.",
    "I opened #13 after #12 merged.",
    "~~~\nI'll open PR C once #12 merges.\n~~~\nAll slices are open.",
    "I'll post a comment on the PR once #12 merges.",
    "When #12 merges, I'll post the result in this thread with the PR link.",
    "I'll send you the PR link when it merges.",
    "I'll push a follow-up commit to the PR once the review lands.",
    "We'll know the PR works once it merges and the deploy goes green.",
    "I'm waiting for both PRs until they merge, then I'll close this out.",
    "The release PR opens automatically when #12 merges.",
    "I'll open the PR when my last commit lands.",
    "Merge #12 after review, and I'll open the PR when it merges.",
    "Both PRs are open, and #13's diff shrinks once #12 merges.",
    "#13 is open and goes green once #12 merges.",
    "I'll hold off on merging PR #13 until #12 merges.",
    "PR #14 is waiting for review and will merge once #12 merges.",
    "PR #13 is queued for merge once #12 merges.",
    "PR #13 was opened and will rebase once #12 merges.",
    "PR #13 is opened and ready for review; I'll rebase it once #12 lands.",
    "PR #13 is created, CI runs once #12 merges.",
    "PR #13 is opened, and I'll rebase it after #12 lands.",
    "PR #13 stays open until #12 merges.",
    "PR #13 is open, waiting on #12 to merge before it can rebase.",
    "PR #13 goes into the merge queue after #12 merges.",
    "PR #13 will wait in the merge queue until #12 merges.",
    "PR #13 is blocked from merging until #12 lands.",
    "I'll push PR #13 into the merge queue once #12 merges.",
    "I'll start reviewing PR #13 once #12 merges.",
    "The next PR review starts once #12 merges.",
    "Once #12 merges, I'll open a follow-up issue for the fourth review.",
    "PR #13 is blocked by a flaky check that clears once #12 merges.",
    "I'm opening PR #13 now, and it will go green once #12 lands.",
]


def _run_hook(payload: dict[str, object]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )


def _reply_payload(message_text: str, tool_name: str = "mcp__hearthbot__reply") -> dict[str, object]:
    return {"hook_event_name": "PreToolUse", "tool_name": tool_name, "tool_input": {"text": message_text}}


def _stop_payload(message_text: str) -> dict[str, object]:
    return {"hook_event_name": "Stop", "session_id": SESSION_ID, "last_assistant_message": message_text}


def _deny_reason(completed: subprocess.CompletedProcess[str]) -> str:
    assert completed.returncode == 0
    specific_output = json.loads(completed.stdout)["hookSpecificOutput"]
    assert specific_output["hookEventName"] == "PreToolUse"
    assert specific_output["permissionDecision"] == "deny"
    return specific_output["permissionDecisionReason"]


def _assert_silent_pass(completed: subprocess.CompletedProcess[str]) -> None:
    assert completed.returncode == 0
    assert completed.stdout == ""
    assert completed.stderr == ""


@pytest.mark.parametrize("message_text", ALL_DEFERRING_MESSAGES)
def test_should_deny_a_reply_that_holds_a_pull_request_until_another_merges(message_text: str) -> None:
    reason = _deny_reason(_run_hook(_reply_payload(message_text)))

    assert "open every ready slice now" in reason
    assert "in backticks" in reason
    assert "direct-to-main.md" in reason


@pytest.mark.parametrize("message_text", ALL_PASSING_MESSAGES)
def test_should_pass_a_reply_that_holds_nothing_back(message_text: str) -> None:
    _assert_silent_pass(_run_hook(_reply_payload(message_text)))


@pytest.mark.parametrize("tool_name", ["mcp__hearthbot__post_message", "mcp__hearthbot__update_message"])
def test_should_deny_the_same_promise_on_every_message_tool(tool_name: str) -> None:
    reason = _deny_reason(_run_hook(_reply_payload(ALL_DEFERRING_MESSAGES[0], tool_name)))

    assert "Once #12639 merges, I'll open two more small PRs." in reason


def test_should_hold_a_turn_that_ends_on_the_promise() -> None:
    _assert_silent_pass(_run_hook(_stop_payload(ALL_DEFERRING_MESSAGES[1])))

    assert "come after #12639 merges" in str(take_stop_finding(SESSION_ID, GATE_RULE))


def test_should_let_a_turn_end_when_every_slice_is_open() -> None:
    _assert_silent_pass(_run_hook(_stop_payload(ALL_PASSING_MESSAGES[0])))
    assert take_stop_finding(SESSION_ID, GATE_RULE) is None


def test_should_let_a_turn_end_once_a_stop_hook_already_held_it() -> None:
    held_again_payload = {**_stop_payload(ALL_DEFERRING_MESSAGES[1]), "stop_hook_active": True}

    _assert_silent_pass(_run_hook(held_again_payload))
    assert take_stop_finding(SESSION_ID, GATE_RULE) is None


def test_should_pass_another_tool_and_unreadable_input() -> None:
    _assert_silent_pass(_run_hook({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"text": ALL_DEFERRING_MESSAGES[0]}}))
    _assert_silent_pass(_run_hook({"hook_event_name": "PreToolUse", "tool_name": "mcp__hearthbot__reply", "tool_input": "x"}))
    completed = subprocess.run([sys.executable, str(HOOK_SCRIPT)], input="not json", capture_output=True, text=True, check=False)
    _assert_silent_pass(completed)


def test_should_register_on_the_message_tools_and_on_stop() -> None:
    registrations = json.loads(HOOKS_CONFIG.read_text(encoding="utf-8"))["hooks"]
    all_matchers = [
        each_group.get("matcher", "")
        for each_group in registrations["PreToolUse"]
        if any(each_hook.get("command") == SCRIPT_COMMAND for each_hook in each_group["hooks"])
    ]
    assert all_matchers == [
        "AskUserQuestion|mcp__hearthbot__ask_decision|mcp__hearthbot__post_message|mcp__hearthbot__reply|mcp__hearthbot__request_decision|mcp__hearthbot__this_task|mcp__hearthbot__update_message|request_user_input|request_user_input_async"
    ]
    all_stop_commands = [each_hook.get("command") for each_group in registrations["Stop"] for each_hook in each_group["hooks"]]
    assert SCRIPT_COMMAND in all_stop_commands
