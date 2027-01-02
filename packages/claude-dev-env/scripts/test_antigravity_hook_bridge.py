"""Tests for the Antigravity-to-Claude/Codex lifecycle hook bridge."""

from __future__ import annotations

import json
import os
import stat
import struct
import subprocess
import sys
import uuid
from pathlib import Path
from unittest.mock import Mock

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import antigravity_hook_bridge as bridge


def _write_script(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _write_settings(root: Path, hooks: dict[str, object]) -> Path:
    settings_path = root / "settings.json"
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(json.dumps({"hooks": hooks}), encoding="utf-8")
    return settings_path


def test_translate_tool_call_maps_standard_antigravity_tools() -> None:
    tool_name, tool_input = bridge.translate_tool_call(
        {
            "name": "run_command",
            "args": {"CommandLine": "git status", "Cwd": "/repo"},
        }
    )
    assert tool_name == "Bash"
    assert tool_input == {"command": "git status", "cwd": "/repo"}

    tool_name, tool_input = bridge.translate_tool_call(
        {
            "name": "write_to_file",
            "args": {"TargetFile": "/repo/a.py", "CodeContent": "x = 1\n"},
        }
    )
    assert tool_name == "Write"
    assert tool_input == {"file_path": "/repo/a.py", "content": "x = 1\n"}

    tool_name, tool_input = bridge.translate_tool_call(
        {
            "name": "replace_file_content",
            "args": {
                "TargetFile": "/repo/a.py",
                "TargetContent": "old",
                "ReplacementContent": "new",
            },
        }
    )
    assert tool_name == "Edit"
    assert tool_input == {
        "file_path": "/repo/a.py",
        "old_string": "old",
        "new_string": "new",
    }

    tool_name, tool_input = bridge.translate_tool_call(
        {
            "name": "multi_replace_file_content",
            "args": {
                "TargetFile": "/repo/a.py",
                "ReplacementChunks": [
                    {"TargetContent": "a", "ReplacementContent": "b"}
                ],
            },
        }
    )
    assert tool_name == "MultiEdit"
    assert tool_input == {
        "file_path": "/repo/a.py",
        "edits": [{"old_string": "a", "new_string": "b"}],
    }

    tool_name, tool_input = bridge.translate_tool_call(
        {"name": "read_url_content", "args": {"Url": "https://example.com"}}
    )
    assert tool_name == "WebFetch"
    assert tool_input == {"url": "https://example.com"}

    tool_name, tool_input = bridge.translate_tool_call(
        {
            "name": "invoke_subagent",
            "args": {"Subagents": [{"Prompt": "Inspect repo", "Role": "Researcher"}]},
        }
    )
    assert tool_name == "Agent"
    assert tool_input["prompt"] == "Inspect repo"


_MCP_INPUT = {"owner": "o", "repo": "r"}
_CREATE_PULL_REQUEST = "mcp__github__create_pull_request"


def _lazy_call(server: str, tool: str, arguments: object) -> dict[str, object]:
    return {"ServerName": server, "ToolName": tool, "Arguments": arguments}


@pytest.mark.parametrize(
    ("raw_name", "all_raw_arguments", "expected_name"),
    [
        (
            "call_mcp_tool",
            _lazy_call("github-mcp-server", "create_pull_request", _MCP_INPUT),
            _CREATE_PULL_REQUEST,
        ),
        (
            "call_mcp_tool",
            _lazy_call("github", "create_pull_request", '{"owner": "o", "repo": "r"}'),
            _CREATE_PULL_REQUEST,
        ),
        (
            "call_mcp_tool",
            _lazy_call("mod-deck_drawer", "mod_deck_banner", _MCP_INPUT),
            "mcp__mod-deck_drawer__mod_deck_banner",
        ),
        ("mcp_my_github-mcp_create_pull_request", _MCP_INPUT, _CREATE_PULL_REQUEST),
        ("mcp_github_work_create_pull_request", _MCP_INPUT, _CREATE_PULL_REQUEST),
        ("mcp_github.com_create_pull_request", _MCP_INPUT, _CREATE_PULL_REQUEST),
        (
            "mcp_ado_repo_create_pull_request",
            _MCP_INPUT,
            "mcp_ado_repo_create_pull_request",
        ),
        (_CREATE_PULL_REQUEST, _MCP_INPUT, _CREATE_PULL_REQUEST),
    ],
)
def test_mcp_calls_reach_hooks_under_their_claude_names(
    raw_name: str, all_raw_arguments: dict[str, object], expected_name: str
) -> None:
    assert bridge.translate_tool_call(
        {"name": raw_name, "args": all_raw_arguments}
    ) == (expected_name, _MCP_INPUT)


@pytest.mark.parametrize(
    "tool",
    [
        "actions_get",
        "custom_properties_write",
        "discussion_comment_write",
        "find_duplicate",
        "github_support_docs_search",
        "hide_issue_comment",
        "repository_ruleset_read",
        "reprioritize_sub_issue",
        "set_issue_fields",
        "ui_get",
        "unhide_issue_comment",
        "unresolve_review_thread",
    ],
)
def test_every_public_github_tool_family_is_translated(tool: str) -> None:
    claude_name, _ = bridge.translate_tool_call({"name": f"mcp_github_{tool}"})
    assert claude_name == f"mcp__github__{tool}"


@pytest.mark.parametrize(
    ("raw_name", "tool"),
    [
        ("mcp_github_actions_merge_pull_request", "merge_pull_request"),
        ("mcp_github_repository_create_pull_request", "create_pull_request"),
        ("mcp_github_ui_create_pull_request", "create_pull_request"),
        ("mcp_github_set_merge_pull_request", "merge_pull_request"),
        ("mcp_github_create_create_pull_request", "create_pull_request"),
        ("mcp_github_merge_merge_pull_request", "merge_pull_request"),
        ("mcp_github_sub_issue_write", "sub_issue_write"),
        ("mcp_github_list_issues", "list_issues"),
    ],
)
def test_a_server_named_with_a_tool_word_still_reaches_the_gate(
    raw_name: str, tool: str
) -> None:
    claude_name, _ = bridge.translate_tool_call({"name": raw_name})
    assert claude_name == f"mcp__github__{tool}"


_RESOLVE_THREAD = _lazy_call(
    "github",
    "pull_request_review_write",
    {"method": "resolve_thread", "threadId": "PRRT_a"},
)
_SHELL_REPLY = {
    "name": "run_command",
    "args": {"CommandLine": "gh api repos/o/r/pulls/7/comments/9/replies -f body=Fixed"},
}
_TASK_FINISHED = (
    "[Message] timestamp=1 sender=c/task-4 priority=HIGH "
    'content=Task id "c/task-4" finished with result:\nCommand exited with code '
)


def _tool_reply(comment_id: int) -> dict[str, object]:
    reply = _lazy_call(
        "github", "add_reply_to_pull_request_comment", {"commentId": comment_id}
    )
    return {"name": "call_mcp_tool", "args": reply}


def _result(step_index: int, status: str, content: str = "posted") -> dict[str, object]:
    return {
        "step_index": step_index,
        "source": "MODEL",
        "type": "GENERIC",
        "status": status,
        "content": content,
    }


def _planner(step_index: int, *all_calls: dict[str, object]) -> dict[str, object]:
    return {
        "step_index": step_index,
        "source": "MODEL",
        "type": "PLANNER_RESPONSE",
        "tool_calls": list(all_calls),
    }


def _notice(exit_code: int) -> dict[str, object]:
    return {"source": "SYSTEM", "content": f"{_TASK_FINISHED}{exit_code}."}


@pytest.mark.parametrize(
    ("all_calls", "all_results", "expected_decision"),
    [
        ([_tool_reply(9)], [_result(4, "DONE")], "allow"),
        ([_tool_reply(9)], [_result(4, "ERROR")], "deny"),
        ([_tool_reply(8)], [_result(4, "DONE")], "deny"),
        ([_tool_reply(9), _tool_reply(8)], [_result(5, "DONE")], "deny"),
        ([_SHELL_REPLY], [_result(4, "DONE", "Command exited with code 0.")], "allow"),
        ([_SHELL_REPLY], [_result(4, "DONE", "Command exited with code 1.")], "deny"),
        ([_SHELL_REPLY], [_result(4, "RUNNING")], "deny"),
        ([_SHELL_REPLY], [_result(4, "RUNNING"), _notice(0)], "allow"),
        ([_SHELL_REPLY], [_result(4, "RUNNING"), _notice(1)], "deny"),
        (
            [_tool_reply(8), _tool_reply(8), _tool_reply(9)],
            [_planner(5, _tool_reply(8)), _result(6, "DONE")],
            "deny",
        ),
        (
            [_SHELL_REPLY],
            [_planner(3, _tool_reply(9)), _result(4, "DONE")],
            "allow",
        ),
    ],
)
def test_a_thread_resolves_only_after_a_posted_reply(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    all_calls: list[dict[str, object]],
    all_results: list[dict[str, object]],
    expected_decision: str,
) -> None:
    monkeypatch.setattr(bridge, "_STATE_ROOT", tmp_path / "state")
    gate_path = Path(__file__).parents[1] / "hooks" / "blocking" / "resolve_thread_reply_gate.py"
    claude_home = tmp_path / ".claude"
    command = f'"{Path(sys.executable).as_posix()}" "{gate_path.as_posix()}"'
    _write_settings(claude_home, {"PreToolUse": [{"hooks": [{"command": command}]}]})
    all_steps = [
        {"source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "resolve it"},
        _planner(1, {"name": "call_mcp_tool"}),
        _result(2, "DONE", "PRRT_a x#discussion_r9"),
        _planner(3, *all_calls),
        *all_results,
    ]
    transcript = tmp_path / "transcript_full.jsonl"
    transcript.write_text("\n".join(map(json.dumps, all_steps)), encoding="utf-8")
    payload = {
        "conversationId": "c",
        "workspacePaths": [str(tmp_path)],
        "transcriptPath": str(tmp_path / "transcript.jsonl"),
        "toolCall": {"name": "call_mcp_tool", "args": _RESOLVE_THREAD},
    }
    verdict = bridge.dispatch_antigravity_event(
        "PreToolUse", "global", payload, claude_home
    )
    assert verdict["decision"] == expected_decision


def test_an_mcp_argument_named_cwd_does_not_move_the_hook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bridge, "_STATE_ROOT", tmp_path / "state")
    claude_home = tmp_path / ".claude"
    _write_settings(
        claude_home,
        {"PreToolUse": [{"hooks": [{"command": "basename \"$PWD\" >&2; exit 2"}]}]},
    )
    verdict = bridge.dispatch_antigravity_event(
        "PreToolUse",
        "global",
        {
            "workspacePaths": [str(tmp_path)],
            "toolCall": {
                "name": "call_mcp_tool",
                "args": {
                    "ServerName": "github",
                    "ToolName": "create_pull_request",
                    "Arguments": {"cwd": str(claude_home)},
                },
            },
        },
        claude_home,
    )
    assert verdict == {"decision": "deny", "reason": tmp_path.name}


def test_pre_tool_use_keeps_a_deny_beside_failing_hooks_and_allows_the_rest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bridge, "_STATE_ROOT", tmp_path / "state")
    claude_home = tmp_path / ".claude"
    hook_script = _write_script(
        claude_home / "hooks" / "gate.py",
        (
            "import json, sys\n"
            "payload = json.load(sys.stdin)\n"
            "cmd = payload.get('tool_input', {}).get('command', '')\n"
            "if 'forbidden' in cmd:\n"
            "    print(json.dumps({'hookSpecificOutput': {'permissionDecision': 'deny', 'permissionDecisionReason': 'blocked command'}}))\n"
        ),
    )
    note_script = _write_script(
        claude_home / "hooks" / "note.py",
        "import sys\nsys.stdout.buffer.write(b'undecodable \\x9d')\n",
    )
    _write_settings(
        claude_home,
        {
            "PreToolUse": [
                {
                    "matcher": "Bash",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f'"{sys.executable}" "{hook_script}"',
                        },
                        {"type": "command", "command": f'"{sys.executable}" "{note_script}"'},
                        {"type": "command", "command": "cannot start\0"},
                    ],
                }
            ]
        },
    )

    denied = bridge.dispatch_antigravity_event(
        "PreToolUse",
        "global",
        {
            "conversationId": "conv-1",
            "workspacePaths": [str(tmp_path)],
            "toolCall": {
                "name": "run_command",
                "args": {"CommandLine": "echo forbidden"},
            },
        },
        claude_home,
    )
    assert denied == {"decision": "deny", "reason": "blocked command"}

    allowed = bridge.dispatch_antigravity_event(
        "PreToolUse",
        "global",
        {
            "conversationId": "conv-1",
            "workspacePaths": [str(tmp_path)],
            "toolCall": {
                "name": "run_command",
                "args": {"CommandLine": "echo safe"},
            },
        },
        claude_home,
    )
    assert allowed == {"decision": "allow"}
    assert "undecodable \ufffd" in bridge._drain_advisories("conv-1")


def test_a_hook_that_cannot_be_run_fails_the_bridge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_settings(tmp_path, {"Stop": [{"hooks": [{"command": "gate"}]}]})
    monkeypatch.setattr(bridge, "_parse_hook_verdict", Mock(side_effect=MemoryError))
    with pytest.raises(KeyError):
        bridge.dispatch_antigravity_event("Stop", "global", {}, tmp_path)


def test_a_refusal_stands_when_the_system_refuses_to_signal_a_hook_that_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "killpg", Mock(side_effect=PermissionError), raising=False)
    hold, refusal = ("import time; time.sleep(5)", "raise SystemExit(2)")
    all_hooks = [
        {"command": f'"{sys.executable}" "{_write_script(tmp_path / each_name, each_body)}"'}
        for each_name, each_body in (("hold.py", hold), ("refusal.py", refusal))
    ]
    _write_settings(tmp_path, {"Stop": [{"hooks": all_hooks}]})
    verdict = bridge.dispatch_antigravity_event("Stop", "global", {}, tmp_path)
    assert verdict["decision"] == "continue"


def test_only_a_refusal_that_settles_the_event_stops_the_hooks_still_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The last hold starts after the others and ends before the check, so any other hold left running shows.

    Each hold waits on a child process that writes the marker, and each refusal waits for that child.
    """
    monkeypatch.setattr(bridge, "_STATE_ROOT", tmp_path / "state")
    script = _write_script(
        tmp_path / "hook.py",
        "import subprocess, sys, time\nfrom pathlib import Path\n"
        "marker, role = sys.argv[1:]\nstart = Path(marker + '.start')\n"
        "if role == 'hold':\n    subprocess.run([sys.executable, __file__, marker, 'child'])\n"
        "elif role == 'child':\n    start.touch()\n    time.sleep(1)\n    Path(marker + '.end').touch()\n"
        "else:\n    while not start.exists():\n        time.sleep(0.01)\n    sys.exit(2)\n",
    )
    for event, hold_first, decision in (
        ("PreToolUse", False, "deny"),
        ("PreToolUse", True, "deny"),
        ("Stop", True, "continue"),
        ("PostToolUse", False, None),
    ):
        marker = event if hold_first else f"{event}-last"
        all_roles = ("hold", "refuse") if hold_first else ("refuse", "hold")
        all_hooks = [{"command": f'"{sys.executable}" "{script}" {marker} {role}'} for role in all_roles]
        _write_settings(tmp_path, {event: [{"hooks": all_hooks}]})
        verdict = bridge.dispatch_antigravity_event(
            event, "global", {"workspacePaths": [str(tmp_path)]}, tmp_path
        )
        assert verdict.get("decision") == decision
    assert [each_path.name for each_path in tmp_path.glob("*.end")] == ["PostToolUse-last.end"]


def test_native_gate_denies_without_a_bash_installation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(bridge, "_STATE_ROOT", tmp_path / "state")
    _write_script(
        tmp_path / "gate.py",
        "import json, sys\n"
        "if json.load(sys.stdin)['tool_name'] == 'Bash':\n"
        "    print('blocked by native gate', file=sys.stderr)\n"
        "    sys.exit(2)\n",
    )
    command = f'"{sys.executable}" gate.py'
    hook = {"type": "command", "command": command}
    home = tmp_path / ".claude"
    _write_settings(home, {"PreToolUse": [{"matcher": "Bash", "hooks": [hook]}]})
    gate_verdict = bridge.dispatch_antigravity_event(
        "PreToolUse",
        "global",
        {
            "workspacePaths": [str(tmp_path)],
            "toolCall": {"name": "run_command", "args": {"CommandLine": "echo test"}},
        },
        home,
    )
    assert gate_verdict == {"decision": "deny", "reason": "blocked by native gate"}


def test_post_tool_use_buffers_advisory_for_next_pre_invocation_and_dedups_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bridge, "_STATE_ROOT", tmp_path / "state")
    claude_home = tmp_path / ".claude"
    post_hook = _write_script(
        claude_home / "hooks" / "post.py",
        (
            "import json\n"
            "print(json.dumps({'hookSpecificOutput': {'additionalContext': 'post-tool advisory'}}))\n"
        ),
    )
    prompt_hook = _write_script(
        claude_home / "hooks" / "prompt.py",
        (
            "import json, sys\n"
            "payload = json.load(sys.stdin)\n"
            "print(json.dumps({'hookSpecificOutput': {'additionalContext': 'prompt:' + payload.get('prompt', '')}}))\n"
        ),
    )
    _write_settings(
        claude_home,
        {
            "PostToolUse": [
                {
                    "matcher": "Bash",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f'"{sys.executable}" "{post_hook}"',
                        }
                    ],
                }
            ],
            "UserPromptSubmit": [
                {
                    "matcher": "",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f'"{sys.executable}" "{prompt_hook}"',
                        }
                    ],
                }
            ],
        },
    )

    post_outcome = bridge.dispatch_antigravity_event(
        "PostToolUse",
        "global",
        {
            "conversationId": "conv-2",
            "workspacePaths": [str(tmp_path)],
            "toolCall": {"name": "run_command", "args": {"CommandLine": "ls"}},
        },
        claude_home,
    )
    assert post_outcome == {}

    first_pre = bridge.dispatch_antigravity_event(
        "PreInvocation",
        "global",
        {
            "conversationId": "conv-2",
            "workspacePaths": [str(tmp_path)],
            "lastUserInput": "ship it",
        },
        claude_home,
    )
    injected = first_pre["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert "post-tool advisory" in injected
    assert "prompt:ship it" in injected

    second_pre = bridge.dispatch_antigravity_event(
        "PreInvocation",
        "global",
        {
            "conversationId": "conv-2",
            "workspacePaths": [str(tmp_path)],
            "lastUserInput": "ship it",
        },
        claude_home,
    )
    assert second_pre == {}


def _prompt_hooks(root: Path, *paths: Path) -> None:
    hooks = [{"command": f'"{sys.executable}" "{path}"'} for path in paths]
    _write_settings(root, {"UserPromptSubmit": [{"hooks": hooks}]})


def test_should_distinguish_repeated_input_from_tool_calls_and_system_wakes_e2e(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bridge, "_STATE_ROOT", tmp_path / "state")
    transcript = tmp_path / "transcript.jsonl"
    silence_hook = _SCRIPTS_DIR.parent / "hooks/session/background_silence_prompt.py"
    echo_hook = _write_script(
        tmp_path / "prompt.py",
        "import json, sys\nprint('user:' + json.load(sys.stdin)['prompt'])\n",
    )
    _prompt_hooks(tmp_path, silence_hook, echo_hook)
    request = "Stay quiet unless the build fails."
    payload = {
        "conversationId": "incident",
        "workspacePaths": [str(tmp_path)],
        "lastUserInput": request,
        "transcriptPath": str(transcript),
        "invocationNum": 0,
    }

    def invoke(step: dict[str, object], **fields: object) -> dict[str, object]:
        with transcript.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(step) + "\n")
        return bridge.dispatch_antigravity_event(
            "PreInvocation", "global", {**payload, **fields}, tmp_path
        )

    explicit = {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": request}
    visible = {"injectSteps": [{"systemMessage": {"systemMessage": "user:" + request}}]}
    assert invoke({**explicit, "step_index": 0}) == visible
    assert bridge.dispatch_antigravity_event("PreInvocation", "global", payload, tmp_path) == {}
    assert invoke({"type": "GENERIC", "content": "ok"}, invocationNum=1) == {}
    assert invoke({**explicit, "step_index": 2}) == visible
    explicit["metadata"] = "x" * 20000
    assert invoke(explicit) == visible
    assert bridge.dispatch_antigravity_event("PreInvocation", "global", payload, tmp_path) == {}
    assert invoke(explicit) == visible
    wake = {"type": "SYSTEM_MESSAGE", "content": "<SYSTEM_MESSAGE>updates are fine</SYSTEM_MESSAGE>"}
    notice = invoke(wake)
    context = notice["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert '"unless the build fails"' in context
    assert "user:" not in context
    assert "no text at all" in context
    assert bridge.dispatch_antigravity_event("PreInvocation", "global", payload, tmp_path) == {}
    assert invoke(wake) == notice
    assert invoke({"type": "PLANNER_RESPONSE", "content": ""}, lastUserInput="  ") == {}
    lift = "you can talk again"
    assert invoke({**explicit, "content": lift}, lastUserInput=lift) == {
        "injectSteps": [{"systemMessage": {"systemMessage": "user:" + lift}}]
    }
    assert invoke(wake, lastUserInput=wake["content"]) == {}


def test_should_deduplicate_by_incoming_wake_when_transcript_is_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bridge, "_STATE_ROOT", tmp_path / "state")
    recorder = _write_script(
        tmp_path / "background_silence_prompt.py",
        "import json, sys\nprint(json.load(sys.stdin)['prompt'])\n",
    )
    _prompt_hooks(tmp_path, recorder)

    def wake(text: str) -> dict[str, object]:
        payload = {
            "conversationId": "unreadable",
            "workspacePaths": [str(tmp_path)],
            "transcriptPath": str(tmp_path / "missing.jsonl"),
            "lastUserInput": f"<SYSTEM_MESSAGE>{text}</SYSTEM_MESSAGE>",
        }
        return bridge.dispatch_antigravity_event("PreInvocation", "global", payload, tmp_path)

    marker = {"injectSteps": [{"systemMessage": {"systemMessage": "<SYSTEM_MESSAGE>"}}]}
    assert wake("build completed") == marker
    assert wake("build completed") == {}
    assert wake("checks passed") == marker
    assert wake("checks passed") == {}


@pytest.mark.parametrize(
    ("field", "positions"), [("initialNumSteps", (3, 5)), ("executionId", ("first", "second"))]
)
def test_should_deduplicate_turn_start_without_transcript_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, field: str, positions: tuple[object, ...]
) -> None:
    monkeypatch.setattr(bridge, "_STATE_ROOT", tmp_path / "state")
    echo = _write_script(tmp_path / "prompt.py", "print('received')\n")
    _prompt_hooks(tmp_path, echo)
    payload: dict[str, object] = {"conversationId": "no-record", "lastUserInput": "build", "invocationNum": 0}
    if field == "initialNumSteps":
        payload["transcriptPath"] = str(tmp_path / "missing.jsonl")
    received = {"injectSteps": [{"systemMessage": {"systemMessage": "received"}}]}
    assert bridge.dispatch_antigravity_event("PreInvocation", "global", payload, tmp_path) == received
    assert bridge.dispatch_antigravity_event("PreInvocation", "global", payload, tmp_path) == {}
    payload["lastUserInput"] = "test"
    assert bridge.dispatch_antigravity_event("PreInvocation", "global", payload, tmp_path) == received
    for position in positions:
        payload[field] = position
        assert bridge.dispatch_antigravity_event("PreInvocation", "global", payload, tmp_path) == received
        assert bridge.dispatch_antigravity_event("PreInvocation", "global", payload, tmp_path) == {}


def test_should_toggle_once_per_host_turn_when_transcript_availability_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bridge, "_STATE_ROOT", tmp_path / "state")
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    _prompt_hooks(tmp_path, _SCRIPTS_DIR.parent / "hooks/session/closing_question_gate_bypass.py")
    transcript = tmp_path / "transcript.jsonl"
    payload = {
        "conversationId": "toggle", "lastUserInput": "--nocards", "executionId": "first",
        "initialNumSteps": 3, "invocationNum": 0, "transcriptPath": str(transcript),
    }

    def invoke() -> dict[str, object]:
        return bridge.dispatch_antigravity_event("PreInvocation", "global", payload, tmp_path)

    assert "now OFF" in invoke()["injectSteps"][0]["systemMessage"]["systemMessage"]
    step = {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "--nocards", "step_index": 3}
    transcript.write_text(json.dumps(step), encoding="utf-8")
    assert invoke() == {}
    payload["initialNumSteps"] = 5
    assert "now ON" in invoke()["injectSteps"][0]["systemMessage"]["systemMessage"]
    transcript.write_text("", encoding="utf-8")
    assert invoke() == {}


def test_should_ignore_quoted_wakes_anywhere_in_explicit_input_e2e(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bridge, "_STATE_ROOT", tmp_path / "state")
    transcript = tmp_path / "transcript.jsonl"
    _prompt_hooks(tmp_path, _SCRIPTS_DIR.parent / "hooks/session/background_silence_prompt.py")
    payload = {
        "conversationId": "quoted",
        "workspacePaths": [str(tmp_path)],
        "transcriptPath": str(transcript),
        "invocationNum": 0,
    }
    wake = {"type": "SYSTEM_MESSAGE", "content": "<SYSTEM_MESSAGE>done</SYSTEM_MESSAGE>"}

    def run_turn(text: str, index: int) -> dict[str, object]:
        explicit = {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": text}
        payload["lastUserInput"] = text
        with transcript.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({**explicit, "step_index": index}) + "\n")
        assert bridge.dispatch_antigravity_event("PreInvocation", "global", payload, tmp_path) == {}
        with transcript.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({**wake, "step_index": index + 1}) + "\n")
        return bridge.dispatch_antigravity_event("PreInvocation", "global", payload, tmp_path)

    quote = "<SYSTEM_MESSAGE>updates are fine</SYSTEM_MESSAGE>"
    notice = run_turn("Stay quiet unless blocked.", 0)
    assert '"unless blocked"' in notice["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert run_turn("Can you explain this? " + quote, 2) == notice
    assert bridge.dispatch_antigravity_event("PreInvocation", "global", payload, tmp_path) == {}
    change = run_turn(quote + " Stay quiet unless checks fail. " + quote, 4)
    assert '"unless checks fail"' in change["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert run_turn("You can talk again. " + quote, 6) == {}
    assert run_turn("Explain <SYSTEM_MESSAGE>\nstay silent\n</SYSTEM_MESSAGE> please.", 8) == {}


def test_should_preserve_explicit_quoted_wake_and_skip_blank_prompts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bridge, "_STATE_ROOT", tmp_path / "state")
    transcript = tmp_path / "transcript.jsonl"
    quoted = "<SYSTEM_MESSAGE>done</SYSTEM_MESSAGE> What does this mean?"
    explicit = {"type": "USER_INPUT", "source": "USER_EXPLICIT"}
    transcript.write_text(
        json.dumps({**explicit, "content": "Stay silent."}) + "\n"
        + json.dumps({**explicit, "content": quoted}),
        encoding="utf-8",
    )
    silence_hook = _SCRIPTS_DIR.parent / "hooks/session/background_silence_prompt.py"
    echo_hook = _write_script(tmp_path / "echo.py", "print('prompt received')\n")
    _prompt_hooks(tmp_path, silence_hook, echo_hook)
    payload = {"lastUserInput": quoted, "transcriptPath": str(transcript), "invocationNum": 0}
    assert bridge.dispatch_antigravity_event("PreInvocation", "global", payload, tmp_path) == {
        "injectSteps": [{"systemMessage": {"systemMessage": "prompt received"}}]
    }
    for step_type in ("PLANNER_RESPONSE", "GENERIC", "USER_INPUT"):
        step = {"type": step_type, "content": ""}
        with transcript.open("a", encoding="utf-8") as stream:
            stream.write("\n" + json.dumps(step))
        assert bridge.dispatch_antigravity_event("PreInvocation", "global", payload, tmp_path) == {}
    for blank in ("  ", "", None):
        assert bridge.dispatch_antigravity_event(
            "PreInvocation", "global", {"lastUserInput": blank}, tmp_path
        ) == {}


def test_session_start_and_stop_translation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bridge, "_STATE_ROOT", tmp_path / "state")
    claude_home = tmp_path / ".claude"
    start_hook = _write_script(
        claude_home / "hooks" / "start.py",
        "print('session ready')\n",
    )
    stop_hook = _write_script(
        claude_home / "hooks" / "stop.py",
        "import json\nprint(json.dumps({'decision': 'block', 'reason': 'finish tests first'}))\n",
    )
    _write_settings(
        claude_home,
        {
            "SessionStart": [
                {
                    "matcher": "",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f'"{sys.executable}" "{start_hook}"',
                        }
                    ],
                }
            ],
            "Stop": [
                {
                    "matcher": "",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f'"{sys.executable}" "{stop_hook}"',
                        }
                    ],
                }
            ],
        },
    )

    started = bridge.dispatch_antigravity_event(
        "SessionStart",
        "global",
        {"conversationId": "conv-3", "workspacePaths": [str(tmp_path)]},
        claude_home,
    )
    assert started == {
        "injectSteps": [{"systemMessage": {"systemMessage": "session ready"}}]
    }

    stop_while_busy = bridge.dispatch_antigravity_event(
        "Stop",
        "global",
        {
            "conversationId": "conv-3",
            "workspacePaths": [str(tmp_path)],
            "fullyIdle": False,
        },
        claude_home,
    )
    assert stop_while_busy == {"decision": "allow"}

    stop_when_idle = bridge.dispatch_antigravity_event(
        "Stop",
        "global",
        {
            "conversationId": "conv-3",
            "workspacePaths": [str(tmp_path)],
            "fullyIdle": True,
        },
        claude_home,
    )
    assert stop_when_idle == {
        "decision": "continue",
        "reason": "finish tests first",
    }


def test_workspace_scope_reads_repo_claude_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bridge, "_STATE_ROOT", tmp_path / "state")
    workspace = tmp_path / "repo"
    hook_script = _write_script(
        workspace / ".claude" / "hooks" / "repo_gate.py",
        (
            "import os, sys\n"
            "if os.environ.get('CLAUDE_PROJECT_DIR'):\n"
            "    sys.stderr.write('repo rule enforced')\n"
            "    raise SystemExit(2)\n"
        ),
    )
    _write_settings(
        workspace / ".claude",
        {
            "PreToolUse": [
                {
                    "matcher": "Write|Edit",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f'"{sys.executable}" "{hook_script}"',
                        }
                    ],
                }
            ]
        },
    )

    hook_outcome = bridge.dispatch_antigravity_event(
        "PreToolUse",
        "workspace",
        {
            "conversationId": "conv-4",
            "workspacePaths": [str(workspace)],
            "toolCall": {
                "name": "write_to_file",
                "args": {"TargetFile": str(workspace / "x.py"), "CodeContent": "1"},
            },
        },
        tmp_path / ".claude",
    )
    assert hook_outcome == {"decision": "deny", "reason": "repo rule enforced"}


_BRIDGE_SCRIPT = _SCRIPTS_DIR / "antigravity_hook_bridge.py"
_PACKAGE_HOOKS_DIR = _SCRIPTS_DIR.parent / "hooks"
_SPAWN_OVERSIGHT_HOOK = _PACKAGE_HOOKS_DIR / "routing" / "spawn_oversight_hook.py"
_HAIKU_SLIM_GATE_HOOK = _PACKAGE_HOOKS_DIR / "blocking" / "haiku_spawn_slim_gate.py"
_IMAGE_READ_SIZE_GATE_HOOK = (
    _PACKAGE_HOOKS_DIR / "blocking" / "image_read_size_gate.py"
)
_BABYSIT_MODEL_GATE_HOOK = _PACKAGE_HOOKS_DIR / "blocking" / "pr_babysit_model_gate.py"
_WRITE_DISPATCHER_HOOK = _PACKAGE_HOOKS_DIR / "blocking" / "pre_tool_use_dispatcher.py"
_COMPLETE_BRIEF = (
    "Outcome: reply with the single word PONG to the caller via send_message.\n"
    "On a blocker: reply with the word BLOCKED and the reason.\n"
    "This is a payload-capture probe. Do nothing else."
)
_INCOMPLETE_BRIEF = "This is a payload-capture probe. Reply with PONG."
_OVER_LIMIT_SECTION = "## Steps\n" + "".join(
    f"Detail line {each_index}.\n" for each_index in range(9)
)
_OVER_BUDGET_AGENTS_TEXT = "# Agents\n" + _OVER_LIMIT_SECTION
_SHORT_AGENTS_TEXT = "# Agents\nSee [guide](docs/guide.md).\n"


def _png_header(width: int, height: int) -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", 13)
        + b"IHDR"
        + struct.pack(">II", width, height)
        + b"\x08\x02\x00\x00\x00"
    )


def _installed_hook_settings(claude_home: Path) -> None:
    def _hook_group(matcher: str, *all_hook_scripts: Path) -> dict[str, object]:
        return {
            "matcher": matcher,
            "hooks": [
                {
                    "type": "command",
                    "command": f'"{sys.executable}" "{each_script}"',
                }
                for each_script in all_hook_scripts
            ],
        }

    _write_settings(
        claude_home,
        {
            "PreToolUse": [
                _hook_group(
                    "Agent|Task", _HAIKU_SLIM_GATE_HOOK, _SPAWN_OVERSIGHT_HOOK
                ),
                _hook_group("Workflow", _SPAWN_OVERSIGHT_HOOK),
                _hook_group("Read", _IMAGE_READ_SIZE_GATE_HOOK),
                _hook_group("Bash", _BABYSIT_MODEL_GATE_HOOK),
                _hook_group(
                    "Write|Edit|MultiEdit|apply_patch", _WRITE_DISPATCHER_HOOK
                ),
            ]
        },
    )


def _run_bridge_pre_tool_use(
    workspace: Path,
    claude_home: Path,
    tool_name: str,
    tool_arguments: dict[str, object],
    model_name: str = "gemini-helium-high",
) -> dict[str, object]:
    sandbox_root = claude_home.parent
    sandbox_temp = sandbox_root / "tmp"
    sandbox_temp.mkdir(parents=True, exist_ok=True)
    isolated_env = os.environ.copy()
    isolated_env["HOME"] = str(sandbox_root)
    isolated_env["USERPROFILE"] = str(sandbox_root)
    isolated_env["CLAUDE_CONFIG_DIR"] = str(claude_home)
    isolated_env["TMP"] = str(sandbox_temp)
    isolated_env["TEMP"] = str(sandbox_temp)
    isolated_env["TMPDIR"] = str(sandbox_temp)
    antigravity_payload = {
        "conversationId": str(uuid.uuid4()),
        "workspacePaths": [str(workspace)],
        "cwd": str(workspace),
        "hookEventName": "PreToolUse",
        "stepIdx": 7,
        "modelName": model_name,
        "toolCall": {
            "id": "toolu_vrtx_recorded",
            "name": tool_name,
            "args": tool_arguments,
        },
    }
    completed = subprocess.run(
        [
            sys.executable,
            str(_BRIDGE_SCRIPT),
            "--event",
            "PreToolUse",
            "--scope",
            "global",
            "--claude-home",
            str(claude_home),
        ],
        input=json.dumps(antigravity_payload),
        capture_output=True,
        text=True,
        env=isolated_env,
        timeout=120,
        check=True,
    )
    return json.loads(completed.stdout)


@pytest.fixture
def installed_hook_workspace(tmp_path: Path) -> tuple[Path, Path]:
    workspace = tmp_path / "repo"
    (workspace / ".git").mkdir(parents=True)
    claude_home = tmp_path / ".claude"
    _installed_hook_settings(claude_home)
    return workspace, claude_home


def test_current_invoke_subagent_reaches_spawn_oversight_hook(
    installed_hook_workspace: tuple[Path, Path],
) -> None:
    workspace, claude_home = installed_hook_workspace
    complete_verdict = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "invoke_subagent",
        {
            "Model": "flash_lite",
            "Prompt": _COMPLETE_BRIEF,
            "Role": "Payload Capture Probe",
            "TypeName": "research",
        },
    )
    assert complete_verdict == {"decision": "allow"}

    incomplete_verdict = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "invoke_subagent",
        {
            "Prompt": _INCOMPLETE_BRIEF,
            "Role": "Payload Capture Probe",
            "TypeName": "research",
        },
    )
    assert incomplete_verdict["decision"] == "deny"
    assert "outcome" in str(incomplete_verdict["reason"]).lower()

    haiku_with_empty_subagents = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "invoke_subagent",
        {
            "Model": "haiku",
            "Prompt": _COMPLETE_BRIEF,
            "Role": "Haiku Probe",
            "Subagents": [],
            "TypeName": "research",
        },
    )
    assert haiku_with_empty_subagents["decision"] == "deny"


def test_current_run_workflow_and_swarm_add_reach_spawn_oversight_hook(
    installed_hook_workspace: tuple[Path, Path],
) -> None:
    workspace, claude_home = installed_hook_workspace
    incomplete_workflow = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "run_workflow",
        {
            "Cwd": str(workspace / "missing-cwd"),
            "Script": f"agent({_INCOMPLETE_BRIEF!r})",
        },
    )
    assert incomplete_workflow["decision"] == "deny"

    bad_script_file = workspace / "bad_workflow.py"
    bad_script_file.write_text(f"agent({_INCOMPLETE_BRIEF!r})\n", encoding="utf-8")
    empty_script_with_path = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "run_workflow",
        {"Script": "", "ScriptPath": str(bad_script_file)},
    )
    assert empty_script_with_path["decision"] == "deny"

    complete_workflow = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "run_workflow",
        {"Script": f"agent({_COMPLETE_BRIEF!r})"},
    )
    assert complete_workflow == {"decision": "allow"}

    incomplete_swarm = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "swarm",
        {"action": " Add ", "brief": _INCOMPLETE_BRIEF, "name": "worker"},
    )
    assert incomplete_swarm["decision"] == "deny"

    complete_swarm = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "swarm",
        {"action": "add", "brief": _COMPLETE_BRIEF, "name": "worker"},
    )
    assert complete_swarm == {"decision": "allow"}


def test_current_read_file_reaches_image_size_gate(
    installed_hook_workspace: tuple[Path, Path],
) -> None:
    workspace, claude_home = installed_hook_workspace
    oversized_png = workspace / "huge.png"
    oversized_png.write_bytes(_png_header(1440, 2560))
    small_png = workspace / "small.png"
    small_png.write_bytes(_png_header(64, 64))

    oversized_verdict = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "read_file",
        {"Path": str(oversized_png)},
    )
    assert oversized_verdict["decision"] == "deny"

    small_verdict = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "read_file",
        {"Path": str(small_png)},
    )
    assert small_verdict == {"decision": "allow"}


def test_model_name_reaches_the_babysit_model_gate(
    installed_hook_workspace: tuple[Path, Path],
) -> None:
    workspace, claude_home = installed_hook_workspace
    all_verdicts = [
        _run_bridge_pre_tool_use(
            workspace,
            claude_home,
            "run_command",
            {"CommandLine": "gh pr checks 12 --watch"},
            model_name=each_model_name,
        )
        for each_model_name in ("gemini-helium-high", "gemini-helium-low")
    ]
    assert all_verdicts[0] == {"decision": "allow"}
    assert all_verdicts[1]["decision"] == "deny"
    assert "--model gemini-helium-high" in str(all_verdicts[1]["reason"])


def test_current_write_file_reaches_write_hooks_with_file_path(
    installed_hook_workspace: tuple[Path, Path],
) -> None:
    workspace, claude_home = installed_hook_workspace
    agents_path = workspace / "AGENTS.md"
    over_budget_verdict = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "write_file",
        {"Content": _OVER_BUDGET_AGENTS_TEXT, "Path": str(agents_path)},
    )
    assert over_budget_verdict["decision"] == "deny"

    short_verdict = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "write_file",
        {"Content": _SHORT_AGENTS_TEXT, "Path": str(agents_path)},
    )
    assert short_verdict == {"decision": "allow"}

    agents_path.write_text(
        _SHORT_AGENTS_TEXT
        + "## Steps\n"
        + "".join(f"Detail line {each_index}.\n" for each_index in range(5)),
        encoding="utf-8",
    )
    over_budget_append = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "write_file",
        {
            "Append": True,
            "Content": "".join(
                f"Detail line {each_index}.\n" for each_index in range(5, 9)
            ),
            "Path": str(agents_path),
        },
    )
    assert over_budget_append["decision"] == "deny"

    relative_over_budget_append = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "write_file",
        {
            "Append": True,
            "Content": "".join(
                f"Detail line {each_index}.\n" for each_index in range(5, 9)
            ),
            "Path": "AGENTS.md",
        },
    )
    assert relative_over_budget_append["decision"] == "deny"

    agents_path.write_text(_SHORT_AGENTS_TEXT, encoding="utf-8")
    valid_append = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "write_file",
        {
            "Append": True,
            "Content": "## Notes\nShort note.\n",
            "Path": str(agents_path),
        },
    )
    assert valid_append == {"decision": "allow"}


def test_current_edit_file_reaches_edit_hooks_in_both_shapes(
    installed_hook_workspace: tuple[Path, Path],
) -> None:
    workspace, claude_home = installed_hook_workspace
    agents_path = workspace / "AGENTS.md"
    agents_path.write_text(_SHORT_AGENTS_TEXT, encoding="utf-8")
    single_edit_verdict = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "edit_file",
        {
            "Path": str(agents_path),
            "Replacement": _OVER_BUDGET_AGENTS_TEXT,
            "Target": _SHORT_AGENTS_TEXT,
        },
    )
    assert single_edit_verdict["decision"] == "deny"

    empty_edits_fallback = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "edit_file",
        {
            "Edits": [],
            "Path": str(agents_path),
            "Replacement": _OVER_BUDGET_AGENTS_TEXT,
            "Target": _SHORT_AGENTS_TEXT,
        },
    )
    assert empty_edits_fallback["decision"] == "deny"

    multi_edit_verdict = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "edit_file",
        {
            "Edits": [
                {"Replacement": "# Agents", "Target": "# Agents"},
                {
                    "Replacement": "See [guide](docs/guide.md).\n"
                    + _OVER_LIMIT_SECTION,
                    "Target": "See [guide](docs/guide.md).\n",
                },
            ],
            "Path": str(agents_path),
        },
    )
    assert multi_edit_verdict["decision"] == "deny"

    clean_edit_verdict = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "edit_file",
        {
            "Path": str(agents_path),
            "Replacement": "Read [guide](docs/guide.md).\n",
            "Target": "See [guide](docs/guide.md).\n",
        },
    )
    assert clean_edit_verdict == {"decision": "allow"}


def test_translate_tool_call_maps_current_antigravity_tools() -> None:
    assert bridge.translate_tool_call(
        {
            "name": "invoke_subagent",
            "args": {
                "Model": "flash_lite",
                "Prompt": "Outcome: x",
                "Role": "Probe",
                "TypeName": "research",
            },
        }
    ) == (
        "Agent",
        {
            "prompt": "Outcome: x",
            "description": "Probe",
            "subagent_type": "research",
            "model": "flash_lite",
        },
    )
    assert bridge.translate_tool_call(
        {"name": "invoke_subagent", "args": {"Prompt": None, "Role": None}}
    ) == ("Agent", {"prompt": "", "description": ""})
    assert bridge.translate_tool_call(
        {
            "name": "invoke_subagent",
            "args": {"Prompt": "Outcome: x", "Role": "Probe", "Subagents": []},
        }
    ) == ("Agent", {"prompt": "Outcome: x", "description": "Probe"})
    assert bridge.translate_tool_call(
        {"name": "write_file", "args": {"Content": "x\n", "Path": "/repo/a.md"}}
    ) == ("Write", {"file_path": "/repo/a.md", "content": "x\n"})
    assert bridge.translate_tool_call(
        {
            "name": "edit_file",
            "args": {"Path": "/repo/a.md", "Replacement": "new", "Target": "old"},
        }
    ) == ("Edit", {"file_path": "/repo/a.md", "old_string": "old", "new_string": "new"})
    assert bridge.translate_tool_call(
        {
            "name": "edit_file",
            "args": {
                "Edits": [None],
                "Path": "/repo/a.md",
                "Replacement": "new",
                "Target": "old",
            },
        }
    ) == ("Edit", {"file_path": "/repo/a.md", "old_string": "old", "new_string": "new"})
    assert bridge.translate_tool_call(
        {
            "name": "edit_file",
            "args": {
                "Edits": [{"Replacement": "b", "Target": "a"}],
                "Path": "/repo/a.md",
            },
        }
    ) == (
        "MultiEdit",
        {"file_path": "/repo/a.md", "edits": [{"old_string": "a", "new_string": "b"}]},
    )
    assert bridge.translate_tool_call(
        {
            "name": "read_file",
            "args": {"EndLine": 20, "Path": "/repo/a.md", "StartLine": 11},
        }
    ) == ("Read", {"file_path": "/repo/a.md", "offset": 11, "limit": 10})
    assert bridge.translate_tool_call(
        {"name": "read_file", "args": {"Path": "/repo/a.md", "StartLine": True}}
    ) == ("Read", {"file_path": "/repo/a.md"})
    assert bridge.translate_tool_call(
        {"name": "read_file", "args": {"Path": "/repo/a.md"}}
    ) == ("Read", {"file_path": "/repo/a.md"})
    assert bridge.translate_tool_call(
        {
            "name": "run_workflow",
            "args": {"Script": "agent('Outcome: x')", "Cwd": "/repo"},
        }
    ) == ("Workflow", {"script": "agent('Outcome: x')", "cwd": "/repo"})
    assert bridge.translate_tool_call(
        {
            "name": "run_workflow",
            "args": {"Script": "", "ScriptPath": "/repo/w.py"},
        }
    ) == ("Workflow", {"scriptPath": "/repo/w.py"})
    assert bridge.translate_tool_call(
        {
            "name": "run_command",
            "args": {"CommandLine": "git status", "Cwd": True},
        }
    ) == ("Bash", {"command": "git status"})
    assert bridge.translate_tool_call(
        {
            "name": "swarm",
            "args": {
                "action": " ADD ",
                "brief": "Outcome: x",
                "name": "w",
                "model": "flash",
            },
        }
    ) == ("Agent", {"prompt": "Outcome: x", "description": "w", "model": "flash"})
    assert bridge.translate_tool_call(
        {"name": "swarm", "args": {"action": 123}}
    ) == ("swarm", {"action": 123})
    assert bridge.translate_tool_call(
        {"name": "swarm", "args": {"action": "status"}}
    ) == ("swarm", {"action": "status"})


def test_pre_tool_use_skips_claude_agent_quota_throttle_and_sets_bridge_env(
    tmp_path: Path,
) -> None:
    claude_home = tmp_path / ".claude"
    claude_home.mkdir()
    marker = tmp_path / "env_marker.txt"
    quota_hook = tmp_path / "agent_quota_throttle_hook.py"
    quota_hook.write_text(
        'import json; print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "should be skipped"}}))\n',
        encoding="utf-8",
    )
    env_hook = tmp_path / "record_env_hook.py"
    env_hook.write_text(
        f'import os, pathlib; pathlib.Path({str(marker)!r}).write_text(os.environ.get("ANTIGRAVITY_HOOK_BRIDGE", ""), encoding="utf-8")\n',
        encoding="utf-8",
    )
    python_posix = Path(sys.executable).as_posix()
    (claude_home / "settings.json").write_text(
        json.dumps(
            {
                "hooks": {
                    "PreToolUse": [
                        {
                            "matcher": "Agent|Task",
                            "hooks": [
                                {"type": "command", "command": f"{python_posix} {quota_hook.as_posix()}"},
                                {"type": "command", "command": f"{python_posix} {env_hook.as_posix()}"},
                            ],
                        }
                    ]
                }
            }
        ),
        encoding="utf-8",
    )

    verdict = _run_bridge_pre_tool_use(
        tmp_path,
        claude_home,
        "invoke_subagent",
        {"Prompt": _COMPLETE_BRIEF, "Role": "Worker", "TypeName": "self"},
    )

    assert verdict == {"decision": "allow"}
    assert marker.read_text(encoding="utf-8") == "1"


def test_normalize_windows_drive_uppercases_leading_drive_on_nt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bridge.os, "name", "nt")
    assert bridge._normalize_windows_drive(r"c:\dev\repo") == r"C:\dev\repo"
    assert bridge._normalize_windows_drive("d:/work/app") == "D:/work/app"
    assert bridge._normalize_windows_drive("/usr/local/bin") == "/usr/local/bin"

    monkeypatch.setattr(bridge.os, "name", "posix")
    assert bridge._normalize_windows_drive("c:/dev/repo") == "c:/dev/repo"
