"""Behavior tests for the pull request lifecycle PreToolUse gate."""

import json
import subprocess
import sys
import tempfile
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
from blocking.gate_run_reads import read_deadlines_started
from hooks_constants.followup_pr_dedupe_constants import (
    ALL_GIT_REMOTE_COMMAND_WORDS,
    UNANSWERED_FOLLOWUP_REASON_TEMPLATE,
    UNREAD_ORIGIN_FOLLOWUP_REASON_TEMPLATE,
)
from hooks_constants.gate_fault import gate_fault_reason
from hooks_constants.pr_lifecycle_skill_gate_constants import DENY_REASON, SCAN_RAN_OUT_SENTENCE

WHAT_THIS_DOES_SECTION = (
    "## What this does\nDraws the flow before and after.\n\n"
    "```mermaid\nflowchart LR\n    before --> after\n```\n\n"
)
PROVEN_FOLLOWUP_BODY = (
    "Follow-up to #1731\n\n" + WHAT_THIS_DOES_SECTION + "## Existing work\nNothing found in open or merged pull requests.\n\n"
    "## Proof in practice\nRan `python probe.py`.\n"
)


def _skill_load_text(skill_name: str) -> str:
    call = {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "toolu_skill", "name": "Skill", "input": {"skill": skill_name}}]}}
    result = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_skill", "content": f"Launching skill: {skill_name}"}]}}
    return json.dumps(call) + "\n" + json.dumps(result)


def _transcript(tmp_path: Path, skill_name: str | None = None, compact: bool = False) -> Path:
    lines = [json.dumps({"type": "user", "message": {"content": "Start."}})]
    if skill_name:
        lines.append(_skill_load_text(skill_name))
    if compact:
        lines.append(json.dumps({"subtype": "compact_boundary"}))
    transcript_path = tmp_path / "session.jsonl"
    transcript_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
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


def _assert_denied(payload: dict[str, object]) -> None:
    assert gate.decision_for(payload) == {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": DENY_REASON,
        }
    }


def test_unloaded_pull_request_command_is_denied(tmp_path: Path) -> None:
    exit_code, output = _run_main(_payload("gh pr create", _transcript(tmp_path)))
    assert exit_code == 0
    decision = json.loads(output)["hookSpecificOutput"]
    assert decision["hookEventName"] == "PreToolUse"
    assert decision["permissionDecision"] == "deny"
    assert "Skill tool" in decision["permissionDecisionReason"]
    assert "same command again" in decision["permissionDecisionReason"]


def test_executable_word_lists_reads_chains_prefixes_and_shell_wrappers() -> None:
    assert gate.executable_word_lists("cd repo && env A=1 git commit -m x") == [
        ["cd", "repo"],
        ["git", "commit", "-m", "x"],
    ]
    assert gate.executable_word_lists("bash -c 'git add x; git commit'")[-2:] == [["git", "add", "x"], ["git", "commit"]]


def test_executable_word_lists_keeps_an_empty_quoted_argument() -> None:
    assert gate.executable_word_lists('git commit -m ""') == [["git", "commit", "-m", ""]]


def test_executable_word_lists_keeps_a_quoted_argument_that_starts_with_a_separator() -> None:
    assert gate.executable_word_lists('git -C "(dir)" commit -m x') == [["git", "-C", "(dir)", "commit", "-m", "x"]]


def test_executable_word_lists_keeps_a_quoted_separator_argument_in_its_command() -> None:
    assert gate.executable_word_lists('git commit -m "&" -a') == [["git", "commit", "-m", "&", "-a"]]
    assert gate.executable_word_lists("git commit -m ';' -a && git push") == [
        ["git", "commit", "-m", ";", "-a"],
        ["git", "push"],
    ]
    assert gate.executable_word_lists("git commit -m x\\; -a") == [["git", "commit", "-m", "x;", "-a"]]


def test_executable_word_lists_skips_a_comment_and_resumes_on_the_next_line() -> None:
    assert gate.executable_word_lists("git status #note; more\ngit push") == [
        ["git", "status"],
        ["git", "push"],
    ]
    assert gate.executable_word_lists("echo 'a#b' c#d") == [["echo", "a#b", "c#d"]]
    assert gate.executable_word_lists("git status x\\ #y; git push") == [["git", "status", "x #y"], ["git", "push"]]


def test_executable_word_lists_joins_a_line_continuation() -> None:
    assert gate.executable_word_lists("git \\\npush origin") == [["git", "push", "origin"]]
    assert gate.executable_word_lists("git\\\n#note; git push") == [["git#note"], ["git", "push"]]
    assert gate.executable_word_lists("echo a\\\\\n#; git push") == [["echo", "a\\"]]
    assert gate.executable_word_lists('"gi\\\nt" push origin') == [["git", "push", "origin"]]
    assert gate.executable_word_lists('echo "a\\\\\nb"') == [["echo", "a\\\nb"]]
    assert gate.executable_word_lists('g"i\\\nt" push origin') == [["git", "push", "origin"]]
    assert gate.executable_word_lists("echo 'a\\\nb'") == [["echo", "a\\\nb"]]


def test_executable_word_lists_keeps_the_other_segments_beside_a_trailing_backslash() -> None:
    assert gate.executable_word_lists("git push; echo a\\") == [["git", "push"], ["echo", "a\\"]]


def test_loaded_skill_allows_action_silently(tmp_path: Path) -> None:
    path = _transcript(tmp_path, "plugin:pr-lifecycle")
    assert _run_main(_payload("gh pr view", path)) == (0, "")


def test_user_slash_command_loads_skill(tmp_path: Path) -> None:
    path = tmp_path / "slash.jsonl"
    path.write_text(json.dumps({"type": "user", "message": {"content": "<command-name>/pr-lifecycle</command-name>"}}) + "\n", encoding="utf-8")
    assert _run_main(_payload("git commit", path)) == (0, "")


def test_load_before_compaction_still_allows_action(tmp_path: Path) -> None:
    assert _run_main(_payload("git commit -m fix", _transcript(tmp_path, "pr-lifecycle", compact=True))) == (0, "")


def test_skill_call_whose_result_failed_stays_denied(tmp_path: Path) -> None:
    path = tmp_path / "failed.jsonl"
    all_lines = [
        json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "toolu_1", "name": "Skill", "input": {"skill": "pr-lifecycle"}}]}}),
        json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_1", "is_error": True, "content": "Unknown skill"}]}}),
    ]
    path.write_text("\n".join(all_lines) + "\n", encoding="utf-8")
    _assert_denied(_payload("git commit -m fix", path))


def test_skill_call_with_no_result_before_compaction_stays_denied(tmp_path: Path) -> None:
    path = tmp_path / "unfinished.jsonl"
    all_lines = [
        json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "toolu_1", "name": "Skill", "input": {"skill": "pr-lifecycle"}}]}}),
        json.dumps({"subtype": "compact_boundary"}),
    ]
    path.write_text("\n".join(all_lines) + "\n", encoding="utf-8")
    _assert_denied(_payload("git commit -m fix", path))


def test_skill_result_without_the_skill_name_still_counts_after_compaction(tmp_path: Path) -> None:
    path = tmp_path / "unnamed_result.jsonl"
    all_lines = [
        json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "toolu_1", "name": "Skill", "input": {"skill": "pr-lifecycle"}}]}}),
        json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "Skill loaded"}]}}),
        json.dumps({"subtype": "compact_boundary"}),
    ]
    path.write_text("\n".join(all_lines) + "\n", encoding="utf-8")
    assert gate.decision_for(_payload("git commit -m fix", path)) is None


def test_compaction_with_no_load_in_the_session_stays_denied(tmp_path: Path) -> None:
    _assert_denied(_payload("git commit -m fix", _transcript(tmp_path, compact=True)))


def test_agent_transcript_can_supply_invocation(tmp_path: Path) -> None:
    session_path = _transcript(tmp_path)
    agent_path = tmp_path / "agent.jsonl"
    agent_path.write_text(_skill_load_text("pr-lifecycle") + "\n", encoding="utf-8")
    payload = _payload("git push", session_path)
    payload["agent_transcript_path"] = str(agent_path)
    assert gate.decision_for(payload) is None


def _subagent_transcript(tmp_path: Path, agent_id: str, skill_name: str | None) -> Path:
    subagent_directory = tmp_path / "session" / "subagents"
    subagent_directory.mkdir(parents=True)
    subagent_path = subagent_directory / f"agent-{agent_id}.jsonl"
    lines = [json.dumps({"type": "user", "message": {"content": "Task."}})]
    if skill_name:
        lines.append(_skill_load_text(skill_name))
    subagent_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return subagent_path


def test_subagent_transcript_located_by_agent_id_can_supply_invocation(tmp_path: Path) -> None:
    session_path = _transcript(tmp_path)
    _subagent_transcript(tmp_path, "a8865a3f3c71595ce", "pr-lifecycle")
    payload = _payload("git commit", session_path)
    payload["agent_id"] = "a8865a3f3c71595ce"
    assert _run_main(payload) == (0, "")


def test_subagent_without_invocation_is_denied(tmp_path: Path) -> None:
    session_path = _transcript(tmp_path)
    _subagent_transcript(tmp_path, "a8865a3f3c71595ce", None)
    payload = _payload("git push", session_path)
    payload["agent_id"] = "a8865a3f3c71595ce"
    _assert_denied(payload)


def test_transcript_paths_should_add_the_subagent_transcript_after_the_session(tmp_path: Path) -> None:
    session_path = _transcript(tmp_path)
    subagent_path = _subagent_transcript(tmp_path, "a8865a3f3c71595ce", None)
    payload = {"transcript_path": str(session_path), "agent_id": "a8865a3f3c71595ce"}
    assert gate.transcript_paths(payload) == [str(session_path), str(subagent_path)]
    assert gate.transcript_paths({"transcript_path": str(session_path)}) == [str(session_path)]


def test_missing_subagent_transcript_keeps_session_deny(tmp_path: Path) -> None:
    payload = _payload("git push", _transcript(tmp_path))
    payload["agent_id"] = "a8865a3f3c71595ce"
    _assert_denied(payload)


def test_agent_id_with_path_separator_is_not_followed(tmp_path: Path) -> None:
    session_path = _transcript(tmp_path)
    escaped_path = tmp_path / "session" / "agent-x.jsonl"
    escaped_path.parent.mkdir(parents=True)
    escaped_path.write_text(_skill_load_text("pr-lifecycle") + "\n", encoding="utf-8")
    payload = _payload("git push", session_path)
    payload["agent_id"] = "../agent-x"
    _assert_denied(payload)


WINDOWS_SKILL_FILE_PATH = "C:\\Users\\dev\\.agents\\skills\\pr-lifecycle\\SKILL.md"
POSIX_SKILL_FILE_PATH = "/home/dev/.claude/skills/pr-lifecycle/SKILL.md"
SKILL_FILE_TEXT = "---\nname: pr-lifecycle\ndescription: Use for commits.\n---\n# Pull request lifecycle\n"


def _skill_file_read_lines(
    file_path: str,
    all_extra_input_fields: dict[str, object] | None = None,
    result_fields: dict[str, object] | None = None,
) -> list[str]:
    read_call = {
        "type": "tool_use",
        "id": "toolu_read_skill",
        "name": "Read",
        "input": {"file_path": file_path, **(all_extra_input_fields or {})},
    }
    all_lines = [json.dumps({"type": "assistant", "message": {"content": [read_call]}})]
    if result_fields is not None:
        read_result = {"type": "tool_result", "tool_use_id": "toolu_read_skill", **result_fields}
        all_lines.append(json.dumps({"type": "user", "message": {"content": [read_result]}}))
    return all_lines


def _subagent_payload_after_lines(tmp_path: Path, all_subagent_lines: list[str]) -> dict[str, object]:
    session_path = _transcript(tmp_path)
    subagent_path = _subagent_transcript(tmp_path, "a8865a3f3c71595ce", None)
    with subagent_path.open("a", encoding="utf-8") as subagent_file:
        subagent_file.write("\n".join(all_subagent_lines) + "\n")
    payload = _payload("git push", session_path)
    payload["agent_id"] = "a8865a3f3c71595ce"
    return payload


@pytest.mark.parametrize("skill_file_path", [WINDOWS_SKILL_FILE_PATH, POSIX_SKILL_FILE_PATH])
def test_subagent_read_of_the_whole_skill_file_should_satisfy_the_gate(
    tmp_path: Path, skill_file_path: str
) -> None:
    all_lines = _skill_file_read_lines(skill_file_path, None, {"content": SKILL_FILE_TEXT})
    assert _run_main(_subagent_payload_after_lines(tmp_path, all_lines)) == (0, "")


def test_session_read_of_the_whole_skill_file_should_satisfy_the_gate(tmp_path: Path) -> None:
    session_path = _transcript(tmp_path)
    with session_path.open("a", encoding="utf-8") as session_file:
        session_file.write(
            "\n".join(_skill_file_read_lines(POSIX_SKILL_FILE_PATH, {"offset": 1}, {"content": SKILL_FILE_TEXT}))
            + "\n"
        )
    payload = _payload("gh pr create", session_path) | {"cwd": _checkout_without_visible_changes(tmp_path)}
    assert gate.decision_for(payload) is None


@pytest.mark.parametrize(
    ("skill_file_path", "all_extra_input_fields", "result_fields"),
    [
        (WINDOWS_SKILL_FILE_PATH, None, {"content": "pr-lifecycle: file not found", "is_error": True}),
        (WINDOWS_SKILL_FILE_PATH, None, None),
        (WINDOWS_SKILL_FILE_PATH, {"limit": 20}, {"content": SKILL_FILE_TEXT}),
        (WINDOWS_SKILL_FILE_PATH, {"offset": 200}, {"content": SKILL_FILE_TEXT}),
        ("C:\\Users\\dev\\.agents\\skills\\pr-lifecycle\\reference\\split-a-pull-request.md", None, {"content": "pr-lifecycle"}),
        ("C:\\Users\\dev\\.agents\\skills\\not-pr-lifecycle\\SKILL.md", None, {"content": "pr-lifecycle"}),
    ],
)
def test_subagent_read_that_failed_was_partial_or_named_another_file_should_stay_denied(
    tmp_path: Path,
    skill_file_path: str,
    all_extra_input_fields: dict[str, object] | None,
    result_fields: dict[str, object] | None,
) -> None:
    all_lines = _skill_file_read_lines(skill_file_path, all_extra_input_fields, result_fields)
    _assert_denied(_subagent_payload_after_lines(tmp_path, all_lines))


def test_subagent_read_of_the_skill_file_before_a_compaction_should_allow(tmp_path: Path) -> None:
    all_lines = [
        *_skill_file_read_lines(WINDOWS_SKILL_FILE_PATH, None, {"content": SKILL_FILE_TEXT}),
        json.dumps({"subtype": "compact_boundary"}),
    ]
    assert gate.decision_for(_subagent_payload_after_lines(tmp_path, all_lines)) is None


def _antigravity_read_lines(
    tool_name: str,
    path_key: str,
    file_path: str,
    all_extra_args: dict[str, object] | None = None,
    result_status: str | None = "DONE",
) -> list[str]:
    all_args: dict[str, object] = {path_key: json.dumps(file_path)}
    for each_key, each_value in (all_extra_args or {}).items():
        all_args[each_key] = json.dumps(each_value)
    all_lines = [
        json.dumps(
            {
                "step_index": 10,
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "status": "DONE",
                "tool_calls": [{"name": tool_name, "args": all_args}],
            }
        )
    ]
    if result_status is not None:
        all_lines.append(
            json.dumps(
                {
                    "step_index": 11,
                    "source": "MODEL",
                    "type": "GENERIC",
                    "status": result_status,
                    "content": "Showing lines 1-470 of 470",
                }
            )
        )
    return all_lines


@pytest.mark.parametrize(
    ("tool_name", "path_key", "skill_file_path"),
    [
        ("read_file", "Path", WINDOWS_SKILL_FILE_PATH),
        ("read_file", "Path", POSIX_SKILL_FILE_PATH),
        ("view_file", "AbsolutePath", WINDOWS_SKILL_FILE_PATH),
    ],
)
def test_antigravity_whole_skill_file_read_should_satisfy_the_gate(
    tmp_path: Path, tool_name: str, path_key: str, skill_file_path: str
) -> None:
    session_path = tmp_path / "antigravity-transcript.jsonl"
    session_path.write_text(
        "\n".join(_antigravity_read_lines(tool_name, path_key, skill_file_path)) + "\n",
        encoding="utf-8",
    )
    assert gate.decision_for(_payload("git commit -m test", session_path)) is None


@pytest.mark.parametrize(
    ("skill_file_path", "all_extra_args", "result_status"),
    [
        (WINDOWS_SKILL_FILE_PATH, None, "ERROR"),
        (WINDOWS_SKILL_FILE_PATH, None, None),
        (WINDOWS_SKILL_FILE_PATH, {"EndLine": 50}, "DONE"),
        (WINDOWS_SKILL_FILE_PATH, {"StartLine": 10}, "DONE"),
        (WINDOWS_SKILL_FILE_PATH, {"ByteOffset": 128}, "DONE"),
        ("C:\\Users\\dev\\.agents\\skills\\not-pr-lifecycle\\SKILL.md", None, "DONE"),
    ],
)
def test_antigravity_read_that_failed_was_partial_or_named_another_file_should_stay_denied(
    tmp_path: Path,
    skill_file_path: str,
    all_extra_args: dict[str, object] | None,
    result_status: str | None,
) -> None:
    session_path = tmp_path / "antigravity-transcript.jsonl"
    session_path.write_text(
        "\n".join(_antigravity_read_lines("read_file", "Path", skill_file_path, all_extra_args, result_status)) + "\n",
        encoding="utf-8",
    )
    _assert_denied(_payload("git commit -m test", session_path))


def test_antigravity_read_before_a_checkpoint_should_allow(tmp_path: Path) -> None:
    session_path = tmp_path / "antigravity-transcript.jsonl"
    all_lines = [
        *_antigravity_read_lines("read_file", "Path", WINDOWS_SKILL_FILE_PATH),
        json.dumps({"step_index": 12, "source": "SYSTEM", "type": "CHECKPOINT", "status": "DONE"}),
    ]
    session_path.write_text("\n".join(all_lines) + "\n", encoding="utf-8")
    assert gate.decision_for(_payload("git commit -m test", session_path)) is None


def test_deny_reason_should_name_the_read_route_for_a_subagent_with_no_skill_tool() -> None:
    assert "Skill tool" in DENY_REASON
    assert "same command again" in DENY_REASON
    assert "Read tool" in DENY_REASON
    assert "pr-lifecycle/SKILL.md" in DENY_REASON


def test_unreadable_or_missing_transcript_allows_silently(tmp_path: Path) -> None:
    payload = _payload("gh pr view", tmp_path / "missing.jsonl")
    assert _run_main(payload) == (0, "")
    payload.pop("transcript_path")
    assert _run_main(payload) == (0, "")


def test_unreadable_agent_transcript_beside_an_unloaded_session_allows_silently(
    tmp_path: Path,
) -> None:
    payload = _payload("git push", _transcript(tmp_path))
    payload["agent_transcript_path"] = str(tmp_path / "missing-agent.jsonl")
    assert _run_main(payload) == (0, "")


def test_action_command_shapes(tmp_path: Path) -> None:
    path = _transcript(tmp_path)
    commands = (
        "git commit",
        "git -C some/path commit -F message.txt",
        "git --git-dir=.git push origin head",
        "gh pr create",
        "gh -R owner/repo pr --repo owner/repo merge",
        "gh -R owner/repo api -X PUT repos/owner/repo/pulls/1/merge",
        "gh api -X PUT repos/owner/repo/pulls/1/merge",
        "gh api graphql -f query='mutation { enablePullRequestAutoMerge }'",
        "gh api graphql -f name=auto-merge",
        "echo done; gh pr edit",
        "GIT_TRACE=1 git push",
        "GIT_TRACE+=1 git push",
        "GH_REPO+=owner/repo gh pr create",
        "env -u GH_TOKEN gh pr merge 1",
        "env --unset=GH_TOKEN GH_HOST=github.com gh pr create",
        "sudo git push",
        "(git push)",
    )
    for command in commands:
        _assert_denied(_payload(command, path, "PowerShell"))


def test_non_action_command_shapes(tmp_path: Path) -> None:
    path = _transcript(tmp_path)
    commands = (
        "git status",
        "git commit-tree 123",
        "git log --grep push",
        "echo 'gh pr create'",
        "gh api repos/owner/repo/pulls/1/mergeability",
        "gh issue create --body-file message.txt",
        "gh pr",
        "gh pr --repo owner/repo",
        "gh api -H 'Accept: x' repos/owner/repo/pulls/1/mergeability",
        "GH_TOKEN=x gh issue list",
        "env -u GH_TOKEN git status",
    )
    for command in commands:
        assert gate.decision_for(_payload(command, path)) is None, command


def test_wrapped_and_scripted_action_shapes_are_denied(tmp_path: Path) -> None:
    path = _transcript(tmp_path)
    commands = (
        'bash -c "git push"',
        "sh -lc 'gh pr create'",
        'pwsh -NoProfile -Command "git commit -F message.txt"',
        "echo `git push`",
        "python ~/.agents/skills/pr-lifecycle/scripts/pull_request.py create --title-file t.txt",
        "python3 -X utf8 'C:\\repo\\scripts\\pull_request.py' edit",
    )
    for command in commands:
        _assert_denied(_payload(command, path))


def test_every_create_spelling_the_shared_recognizer_reads_should_be_denied(tmp_path: Path) -> None:
    path = _transcript(tmp_path)
    commands = (
        "gh pr new --fill",
        "gh -R o/r pr create --fill",
        "gh --repo=o/r pr create --fill",
        "GH_REPO=o/r gh pr create --fill",
        "python3.11 pull_request.py create",
        "python3.13 pull_request.py create",
        "python3 -u pull_request.py create",
        "python -X dev pull_request.py create",
        "py -3 pull_request.py create",
        "uv run python pull_request.py create",
        "uv run pull_request.py create",
    )
    for command in commands:
        _assert_denied(_payload(command, path))


def test_wrapped_and_scripted_non_action_shapes_are_allowed(tmp_path: Path) -> None:
    path = _transcript(tmp_path)
    commands = (
        'bash -c "git status"',
        "bash script.sh",
        "cat scripts/pull_request.py",
        "python -m pytest scripts/test_pull_request.py",
        "echo `git log`",
    )
    for command in commands:
        assert gate.decision_for(_payload(command, path)) is None, command


def test_matching_github_mcp_tools_are_denied(tmp_path: Path) -> None:
    path = _transcript(tmp_path)
    for suffix in ("create_pull_request", "merge_pull_request", "enable_pr_auto_merge", "update_pull_request"):
        payload = _payload("", path, "mcp__github__" + suffix)
        _assert_denied(payload)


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


def test_loaded_skill_still_denies_a_second_followup_for_one_parent(tmp_path: Path) -> None:
    payload = {
        "tool_name": "mcp__github__create_pull_request",
        "tool_input": {"owner": "jl-cmd", "repo": "claude-dev-env", "head": "main", "body": PROVEN_FOLLOWUP_BODY},
        "transcript_path": str(_transcript(tmp_path, "pr-lifecycle")),
        "cwd": _checkout_without_visible_changes(tmp_path, "jl-cmd/claude-dev-env"),
    }
    open_followup = {"number": 1769, "html_url": "https://github.com/jl-cmd/claude-dev-env/pull/1769", "body": "Follow-up to #1731"}
    with patch.object(gate_dedupe, "read_open_pull_requests", return_value=[open_followup]):
        decision = gate.decision_for(payload)
    assert decision is not None
    assert decision["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "open follow-up pull request #1769" in decision["hookSpecificOutput"]["permissionDecisionReason"]


def test_loaded_skill_allows_a_followup_when_the_read_fails(tmp_path: Path) -> None:
    payload = {
        "tool_name": "mcp__github__create_pull_request",
        "tool_input": {"owner": "jl-cmd", "repo": "claude-dev-env", "head": "main", "body": PROVEN_FOLLOWUP_BODY},
        "transcript_path": str(_transcript(tmp_path, "pr-lifecycle")),
        "cwd": _checkout_without_visible_changes(tmp_path, "jl-cmd/claude-dev-env"),
    }
    with patch.object(gate_dedupe, "read_open_pull_requests", side_effect=OSError("offline")):
        assert gate.decision_for(payload) is None


def test_loaded_skill_denies_a_followup_when_the_read_gives_no_answer(tmp_path: Path) -> None:
    payload = {
        "tool_name": "mcp__github__create_pull_request",
        "tool_input": {"owner": "jl-cmd", "repo": "claude-dev-env", "head": "main", "body": PROVEN_FOLLOWUP_BODY},
        "transcript_path": str(_transcript(tmp_path, "pr-lifecycle")),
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
SKILL_LOAD_LINE = _skill_load_text("pr-lifecycle")
def _transcript_with_lines(tmp_path: Path, file_name: str, all_lines: list[str]) -> Path:
    transcript_path = tmp_path / file_name
    transcript_path.write_text("\n".join(all_lines) + "\n", encoding="utf-8")
    return transcript_path


def _create_payload(tmp_path: Path, title: str, transcript_path: Path) -> dict[str, object]:
    return {
        "tool_name": "mcp__github__create_pull_request",
        "tool_input": {"owner": "o", "repo": "r", "head": "main", "title": title, "body": EVALUATED_BODY},
        "transcript_path": str(transcript_path),
        "cwd": _checkout_without_visible_changes(tmp_path),
    }


def _assert_denied_with(payload: dict[str, object], reason: str) -> None:
    decision = gate.decision_for(payload)
    assert decision is not None
    assert decision["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert decision["hookSpecificOutput"]["permissionDecisionReason"] == reason


def test_feature_pull_request_with_an_eval_section_should_pass_with_no_skill_call_for_the_eval(
    tmp_path: Path,
) -> None:
    transcript_path = _transcript_with_lines(tmp_path, "session.jsonl", [SKILL_LOAD_LINE])
    assert gate.decision_for(_create_payload(tmp_path, "feat: add a gate", transcript_path)) is None


def test_non_feature_pull_request_should_pass(tmp_path: Path) -> None:
    transcript_path = _transcript_with_lines(tmp_path, "session.jsonl", [SKILL_LOAD_LINE])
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
    transcript_path = _transcript_with_lines(tmp_path, "session.jsonl", [SKILL_LOAD_LINE])
    all_inputs = {"head": "main", "title": "feat: add a gate", "body": EVALUATED_BODY}
    assert gate.decision_for(_dispatch_payload(tmp_path, all_inputs, transcript_path)) is None


def test_pull_request_dispatch_without_the_skill_loaded_should_be_denied(tmp_path: Path) -> None:
    transcript_path = _transcript_with_lines(tmp_path, "session.jsonl", [UNRELATED_LINE])
    all_inputs = {"head": "main", "title": "fix: repair a gate", "body": EVALUATED_BODY}
    _assert_denied_with(_dispatch_payload(tmp_path, all_inputs, transcript_path), DENY_REASON)


def test_dispatch_that_opens_no_pull_request_should_pass_without_the_skill(tmp_path: Path) -> None:
    transcript_path = _transcript_with_lines(tmp_path, "session.jsonl", [UNRELATED_LINE])
    assert gate.decision_for(_dispatch_payload(tmp_path, {"work_order": "wo-1"}, transcript_path)) is None


def test_deny_decision_should_carry_the_reason_as_a_deny() -> None:
    output = gate.deny_decision("Load the skill first.")["hookSpecificOutput"]
    assert output["permissionDecision"] == "deny"
    assert output["permissionDecisionReason"] == "Load the skill first."


READ_ONLY_PULL_REQUEST_COMMANDS = (
    "gh pr list",
    "gh pr list --state all",
    "gh pr view 12",
    "gh pr view 12 --web",
    "gh pr checks 12",
    "gh pr diff 12",
    "gh pr status",
    "gh -R jl-cmd-projects/claude-dev-env pr view 12",
)
WRITE_PULL_REQUEST_COMMANDS = (
    "gh pr create --title t --body b",
    "gh pr merge 12 --squash",
    "gh pr edit 12 --body b",
    "gh pr comment 12 --body b",
    "gh pr review 12 --approve",
    "gh pr close 12",
    "gh pr ready 12",
    "gh pr frobnicate 12",
)


def test_read_only_pull_request_commands_should_pass_without_the_skill(tmp_path: Path) -> None:
    path = _transcript(tmp_path)
    for each_command in READ_ONLY_PULL_REQUEST_COMMANDS:
        assert gate.decision_for(_payload(each_command, path)) is None, each_command


def test_read_only_pull_request_command_should_run_silently_without_the_skill(tmp_path: Path) -> None:
    assert _run_main(_payload("gh pr list", _transcript(tmp_path))) == (0, "")


def test_write_pull_request_commands_should_be_denied_without_the_skill(tmp_path: Path) -> None:
    path = _transcript(tmp_path)
    for each_command in WRITE_PULL_REQUEST_COMMANDS:
        _assert_denied(_payload(each_command, path))


OPTION_SHIFTED_WRITE_COMMANDS = (
    "gh pr --subject view merge 12 --squash",
    "gh pr --subject view 12 merge",
)


def test_write_behind_an_unlisted_option_should_be_denied_without_the_skill(tmp_path: Path) -> None:
    path = _transcript(tmp_path)
    for each_command in OPTION_SHIFTED_WRITE_COMMANDS:
        _assert_denied(_payload(each_command, path))


XARGS_WRITE_COMMANDS = (
    "gh pr view 12 | xargs gh pr merge",
    "echo 12 | xargs -I {} gh pr merge {}",
    "echo 12 | xargs -n 1 -P 4 gh pr merge",
    "echo 12 | xargs -- gh pr merge",
    "echo https://example.test | xargs git push origin HEAD",
)
XARGS_READ_COMMANDS = (
    "echo 12 | xargs gh pr view",
    "echo 12 | xargs -I {} gh pr checks {}",
)


def test_write_run_through_xargs_should_be_denied_without_the_skill(tmp_path: Path) -> None:
    path = _transcript(tmp_path)
    for each_command in XARGS_WRITE_COMMANDS:
        _assert_denied(_payload(each_command, path))


def test_read_only_run_through_xargs_should_pass_without_the_skill(tmp_path: Path) -> None:
    path = _transcript(tmp_path)
    for each_command in XARGS_READ_COMMANDS:
        assert gate.decision_for(_payload(each_command, path)) is None, each_command


WRAPPED_WRITE_COMMANDS = (
    "timeout 10 gh pr merge 12",
    "nice -n 5 gh pr merge 12",
    "find . -maxdepth 1 -exec gh pr merge 12 {} ;",
    "parallel gh pr merge 12 ::: 12",
    'eval "gh pr merge 12"',
    "eval gh pr merge 12",
    'eval "gh pr" "merge 12"',
)
SUBSTITUTED_AND_GRAPHQL_WRITE_COMMANDS = (
    'echo "$(gh pr merge 12 --squash)"',
    "echo `gh pr merge 12`",
    "/usr/bin/env gh pr merge 12",
    "gh api graphql -f query='mutation { mergePullRequest(input: {pullRequestId: \"PR_x\"}) { clientMutationId } }'",
)


def test_substituted_or_graphql_pull_request_write_should_be_denied_without_the_skill(tmp_path: Path) -> None:
    path = _transcript(tmp_path)
    for each_command in SUBSTITUTED_AND_GRAPHQL_WRITE_COMMANDS:
        _assert_denied(_payload(each_command, path))


def test_write_run_through_a_wrapper_should_be_denied_without_the_skill(tmp_path: Path) -> None:
    path = _transcript(tmp_path)
    for each_command in WRAPPED_WRITE_COMMANDS:
        _assert_denied(_payload(each_command, path))


UNRELATED_LINE = json.dumps({"type": "user", "message": {"content": "Unrelated."}})
UNRELATED_LINE_COUNT = 30


class TickingClock:
    """Moves one second forward on every read, starting at zero."""

    def __init__(self) -> None:
        self.seconds = -1.0

    def __call__(self) -> float:
        self.seconds += 1.0
        return self.seconds


def test_skill_scan_cut_by_the_deadline_should_deny_with_the_scan_sentence(tmp_path: Path) -> None:
    transcript_path = _transcript_with_lines(
        tmp_path, "session.jsonl", [SKILL_LOAD_LINE, *[UNRELATED_LINE] * UNRELATED_LINE_COUNT]
    )
    with read_deadlines_started(TickingClock()):
        decision = gate.decision_for(_payload("git push", transcript_path))
    assert decision is not None
    assert decision["hookSpecificOutput"]["permissionDecisionReason"] == DENY_REASON + SCAN_RAN_OUT_SENTENCE


def test_skill_scan_should_find_a_recent_load_before_the_deadline(tmp_path: Path) -> None:
    transcript_path = _transcript_with_lines(
        tmp_path, "session.jsonl", [*[UNRELATED_LINE] * UNRELATED_LINE_COUNT, SKILL_LOAD_LINE]
    )
    with read_deadlines_started(TickingClock()):
        assert gate.decision_for(_payload("git push", transcript_path)) is None


def test_check_that_raises_should_deny_with_a_reason_that_names_the_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def check_that_raises(all_fields: dict[str, object]) -> str | None:
        raise KeyError("head")

    monkeypatch.setattr(gate, "duplicate_followup_reason", check_that_raises)
    exit_code, output = _run_main(_payload("gh pr create --body 'Adds a gate.'", _transcript(tmp_path, "pr-lifecycle")))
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


