"""Behavior tests for the pull request lifecycle PreToolUse gate."""

import json
import subprocess
import sys
from io import BytesIO, StringIO, TextIOWrapper
from pathlib import Path
from unittest.mock import patch

import pytest

HOOKS_DIRECTORY = Path(__file__).resolve().parent.parent
if str(HOOKS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(HOOKS_DIRECTORY))

from blocking import followup_pr_dedupe as gate_dedupe
from blocking import gate_run_reads
from blocking import pr_lifecycle_skill_gate as gate
from hooks_constants.followup_pr_dedupe_constants import (
    ALL_GIT_REMOTE_COMMAND_WORDS,
    UNANSWERED_FOLLOWUP_REASON_TEMPLATE,
    UNREAD_ORIGIN_FOLLOWUP_REASON_TEMPLATE,
)
from hooks_constants.gate_fault import gate_fault_reason

WHAT_THIS_DOES_SECTION = (
    "## What this does\nDraws the flow before and after.\n\n"
    "```mermaid\nflowchart LR\n    before --> after\n```\n\n"
)
PROVEN_FOLLOWUP_BODY = (
    "Follow-up to #1731\n\n" + WHAT_THIS_DOES_SECTION + "## Existing work\nNothing found in open or merged pull requests.\n\n"
    "## Proof in practice\nRan `python probe.py`.\n"
)


def _transcript(tmp_path: Path) -> Path:
    transcript_path = tmp_path / "session.jsonl"
    line = json.dumps({"type": "user", "message": {"content": "Start."}})
    transcript_path.write_text(line + "\n", encoding="utf-8")
    return transcript_path


def _payload(command: str, path: Path, tool_name: str = "Bash") -> dict[str, object]:
    return {"tool_name": tool_name, "tool_input": {"command": command}, "transcript_path": str(path)}


def _run_main(payload: object) -> tuple[int, str]:
    stdin_text = payload if isinstance(payload, str) else json.dumps(payload)
    output = StringIO()
    input_stream = TextIOWrapper(BytesIO(stdin_text.encode("utf-8")), encoding="utf-8")
    with patch("sys.stdin", input_stream), patch("sys.stdout", output):
        exit_code = gate.main()
    return exit_code, output.getvalue()


def _subagent_transcript(tmp_path: Path, agent_id: str) -> Path:
    subagent_directory = tmp_path / "session" / "subagents"
    subagent_directory.mkdir(parents=True)
    subagent_path = subagent_directory / f"agent-{agent_id}.jsonl"
    line = json.dumps({"type": "user", "message": {"content": "Task."}})
    subagent_path.write_text(line + "\n", encoding="utf-8")
    return subagent_path


def test_transcript_paths_should_add_the_subagent_transcript_after_the_session(tmp_path: Path) -> None:
    session_path = _transcript(tmp_path)
    subagent_path = _subagent_transcript(tmp_path, "a8865a3f3c71595ce")
    payload = {"transcript_path": str(session_path), "agent_id": "a8865a3f3c71595ce"}
    assert gate.transcript_paths(payload) == [str(session_path), str(subagent_path)]
    assert gate.transcript_paths({"transcript_path": str(session_path)}) == [str(session_path)]


def test_malformed_payload_exits_zero_silently() -> None:
    assert _run_main("bad json") == (0, "")


def test_hook_has_its_own_pre_tool_use_registration() -> None:
    registration_path = HOOKS_DIRECTORY / "hooks.json"
    all_registration_fields = json.loads(registration_path.read_text(encoding="utf-8"))
    all_groups = all_registration_fields["hooks"]["PreToolUse"]
    matching_groups = [
        each_group
        for each_group in all_groups
        if each_group["matcher"]
        == "mcp__.*__(create_pull_request|merge_pull_request|enable_pr_auto_merge|update_pull_request|actions_run_trigger)"
    ]
    assert matching_groups == [
        {
            "matcher": "mcp__.*__(create_pull_request|merge_pull_request|enable_pr_auto_merge|update_pull_request|actions_run_trigger)",
            "hooks": [
                {
                    "type": "command",
                    "command": "python3 ${CLAUDE_PLUGIN_ROOT}/hooks/blocking/pr_lifecycle_skill_gate.py",
                    "timeout": 30,
                }
            ],
        }
    ]


def _checkout_without_visible_changes(tmp_path: Path, repository: str = "o/r") -> str:
    checkout_path = tmp_path / "checkout"
    subprocess.run(["git", "init", "-q", "-b", "main", str(checkout_path)], check=True)
    (checkout_path / "tool.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(checkout_path), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(checkout_path), "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "base"],
        check=True,
    )
    remote_url = f"https://github.com/{repository}.git"
    subprocess.run(["git", "-C", str(checkout_path), "remote", "add", "origin", remote_url], check=True)
    subprocess.run(["git", "-C", str(checkout_path), "update-ref", "refs/remotes/origin/main", "HEAD"], check=True)
    return str(checkout_path)


def test_gate_should_deny_a_second_followup_for_one_parent(tmp_path: Path) -> None:
    payload = {
        "tool_name": "mcp__github__create_pull_request",
        "tool_input": {"owner": "jl-cmd", "repo": "claude-dev-env", "head": "main", "body": PROVEN_FOLLOWUP_BODY},
        "transcript_path": str(_transcript(tmp_path)),
        "cwd": _checkout_without_visible_changes(tmp_path, "jl-cmd/claude-dev-env"),
    }
    open_followup = {"number": 1769, "html_url": "https://github.com/jl-cmd/claude-dev-env/pull/1769", "body": "Follow-up to #1731"}
    with patch.object(gate_dedupe, "read_open_pull_requests", return_value=[open_followup]):
        decision = gate.decision_for(payload)
    assert decision is not None
    assert decision["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "open follow-up pull request #1769" in decision["hookSpecificOutput"]["permissionDecisionReason"]


def test_gate_should_allow_a_followup_when_the_read_fails(tmp_path: Path) -> None:
    payload = {
        "tool_name": "mcp__github__create_pull_request",
        "tool_input": {"owner": "jl-cmd", "repo": "claude-dev-env", "head": "main", "body": PROVEN_FOLLOWUP_BODY},
        "transcript_path": str(_transcript(tmp_path)),
        "cwd": _checkout_without_visible_changes(tmp_path, "jl-cmd/claude-dev-env"),
    }
    with patch.object(gate_dedupe, "read_open_pull_requests", side_effect=OSError("offline")):
        assert gate.decision_for(payload) is None


def test_gate_should_deny_a_followup_when_the_read_gives_no_answer(tmp_path: Path) -> None:
    payload = {
        "tool_name": "mcp__github__create_pull_request",
        "tool_input": {"owner": "jl-cmd", "repo": "claude-dev-env", "head": "main", "body": PROVEN_FOLLOWUP_BODY},
        "transcript_path": str(_transcript(tmp_path)),
        "cwd": _checkout_without_visible_changes(tmp_path, "jl-cmd/claude-dev-env"),
    }
    with patch.object(gate_dedupe, "read_open_pull_requests", side_effect=TimeoutError("no answer")):
        decision = gate.decision_for(payload)
    assert decision is not None
    assert decision["hookSpecificOutput"]["permissionDecisionReason"] == (
        UNANSWERED_FOLLOWUP_REASON_TEMPLATE.format(owner="jl-cmd", repo="claude-dev-env", parent_number=1731)
    )


CREATE_WORDS = " ".join(("gh", "pr", "create"))


def _unstarted_children(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    all_asked_commands: list[list[str]] = []

    def refuse_to_start(all_command_words: list[str], **all_options: object) -> None:
        all_asked_commands.append(list(all_command_words))
        raise OSError("this test starts no child")

    monkeypatch.setattr(gate_run_reads.subprocess, "Popen", refuse_to_start)
    return all_asked_commands


def _origin_reads(all_asked_commands: list[list[str]]) -> int:
    return sum(each_command == list(ALL_GIT_REMOTE_COMMAND_WORDS) for each_command in all_asked_commands)


def _quoted_shell_create_without_repository(tmp_path: Path, body: str) -> dict[str, object]:
    (tmp_path / "body.md").write_text(body, encoding="utf-8")
    return {
        "tool_name": "Bash",
        "tool_input": {"command": CREATE_WORDS + ' --title "fix: quoted title" --body-file body.md'},
        "cwd": str(tmp_path),
    }


def test_one_gate_run_should_read_the_origin_once_for_a_followup_body(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    all_asked_commands = _unstarted_children(monkeypatch)
    payload = _quoted_shell_create_without_repository(tmp_path, PROVEN_FOLLOWUP_BODY)
    decision = gate.decision_for(payload)
    assert decision is not None
    assert decision["hookSpecificOutput"]["permissionDecisionReason"] == (
        UNREAD_ORIGIN_FOLLOWUP_REASON_TEMPLATE.format(parent_number=1731)
    )
    assert _origin_reads(all_asked_commands) == 1


def test_gate_should_not_read_the_origin_when_no_body_names_a_parent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    all_asked_commands = _unstarted_children(monkeypatch)
    body = PROVEN_FOLLOWUP_BODY.replace("Follow-up to #1731", "Adds a guard. Over 400 lines because it is one guard.")
    payload = _quoted_shell_create_without_repository(tmp_path, body)
    assert gate.decision_for(payload) is None
    assert _origin_reads(all_asked_commands) == 0


EVALUATED_BODY = (
    WHAT_THIS_DOES_SECTION + "## Existing work\nNothing found in open or merged pull requests.\n\n"
    "## Proof in practice\nRan `python probe.py`.\n\n"
    "## Eval\nTen labeled cases, exact-match grader. Ran `python eval.py`: 10/10.\n"
)
def _create_payload(tmp_path: Path, title: str, transcript_path: Path) -> dict[str, object]:
    return {
        "tool_name": "mcp__github__create_pull_request",
        "tool_input": {"owner": "o", "repo": "r", "head": "main", "title": title, "body": EVALUATED_BODY},
        "transcript_path": str(transcript_path),
        "cwd": _checkout_without_visible_changes(tmp_path),
    }


def test_feature_pull_request_with_an_eval_section_should_pass_with_no_skill_call_for_the_eval(
    tmp_path: Path,
) -> None:
    transcript_path = _transcript(tmp_path)
    assert gate.decision_for(_create_payload(tmp_path, "feat: add a gate", transcript_path)) is None


def test_non_feature_pull_request_should_pass(tmp_path: Path) -> None:
    transcript_path = _transcript(tmp_path)
    assert gate.decision_for(_create_payload(tmp_path, "fix: repair a gate", transcript_path)) is None


def _dispatch_payload(tmp_path: Path, all_inputs: dict[str, object], transcript_path: Path) -> dict[str, object]:
    checkout_path = _checkout_without_visible_changes(tmp_path)
    return {
        "tool_name": "mcp__github__actions_run_trigger",
        "tool_input": {
            "method": "run_workflow",
            "owner": "o",
            "repo": "r",
            "workflow_id": "open.yml",
            "ref": "main",
            "inputs": all_inputs,
        },
        "transcript_path": str(transcript_path),
        "cwd": checkout_path,
    }


def test_feature_dispatch_with_an_eval_section_should_pass_with_no_skill_call_for_the_eval(
    tmp_path: Path,
) -> None:
    transcript_path = _transcript(tmp_path)
    all_inputs = {"head": "main", "title": "feat: add a gate", "body": EVALUATED_BODY}
    assert gate.decision_for(_dispatch_payload(tmp_path, all_inputs, transcript_path)) is None


def test_dispatch_that_opens_no_pull_request_should_pass_without_the_skill(tmp_path: Path) -> None:
    transcript_path = _transcript(tmp_path)
    assert gate.decision_for(_dispatch_payload(tmp_path, {"work_order": "wo-1"}, transcript_path)) is None


def test_deny_decision_should_carry_the_reason_as_a_deny() -> None:
    output = gate.deny_decision("Load the skill first.")["hookSpecificOutput"]
    assert output["permissionDecision"] == "deny"
    assert output["permissionDecisionReason"] == "Load the skill first."


def test_check_that_raises_should_deny_with_a_reason_that_names_the_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def check_that_raises(all_fields: dict[str, object]) -> str | None:
        raise KeyError("head")

    monkeypatch.setattr(gate, "duplicate_followup_reason", check_that_raises)
    exit_code, output = _run_main(_payload("gh pr create --body 'Adds a gate.'", _transcript(tmp_path)))
    assert exit_code == 0
    reason = json.loads(output)["hookSpecificOutput"]["permissionDecisionReason"]
    assert reason == gate_fault_reason("pull request lifecycle", KeyError("head"))
    assert "KeyError" in reason


def test_fault_before_the_call_is_known_governed_should_not_become_a_deny(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def matcher_that_raises(command: str, folder: str | None) -> bool:
        raise RuntimeError("matcher fault")

    monkeypatch.setattr(gate, "_matches_shell_command", matcher_that_raises)
    with pytest.raises(RuntimeError, match="matcher fault"):
        gate.decision_for(_payload("ls", _transcript(tmp_path)))


ALL_COMMANDS_THAT_OPEN_NO_PULL_REQUEST = (
    "git commit -m x",
    "git push origin HEAD",
    "bash -c 'git commit -m x && git push'",
    "gh pr edit 7 --body-file body.md",
    "gh pr merge 7 --squash",
    "gh api -X PUT repos/o/r/pulls/7/merge",
    "gh pr view 7",
)


@pytest.mark.parametrize("command", ALL_COMMANDS_THAT_OPEN_NO_PULL_REQUEST)
def test_action_in_a_session_that_loaded_no_skill_should_pass_silently(tmp_path: Path, command: str) -> None:
    assert _run_main(_payload(command, _transcript(tmp_path))) == (0, "")


@pytest.mark.parametrize("tool_suffix", ["merge_pull_request", "enable_pr_auto_merge", "update_pull_request"])
def test_github_tool_in_a_session_that_loaded_no_skill_should_pass(tmp_path: Path, tool_suffix: str) -> None:
    payload = _payload("", _transcript(tmp_path), "mcp__github__" + tool_suffix)
    assert _run_main(payload) == (0, "")


ALL_OPENING_COMMANDS = (
    "gh pr create --fill",
    "gh pr new --fill",
    "gh -R o/r pr create --fill",
    "GH_REPO=o/r gh pr create --fill",
    "bash -c 'gh pr create --fill'",
    "python3 -u pull_request.py create",
    "uv run pull_request.py create",
    "gh workflow run open.yml -f head=h -f title=t",
    "gh pr ready 7",
)


@pytest.mark.parametrize("command", ALL_OPENING_COMMANDS)
def test_every_opening_spelling_should_reach_the_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    monkeypatch.setattr(gate, "duplicate_followup_reason", lambda all_fields: "second follow-up")
    decision = gate.decision_for(_payload(command, _transcript(tmp_path)))
    assert decision == gate.deny_decision("second follow-up")
