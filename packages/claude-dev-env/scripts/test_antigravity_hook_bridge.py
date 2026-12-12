"""Tests for the Antigravity-to-Claude/Codex lifecycle hook bridge."""

from __future__ import annotations

import json
import stat
import subprocess
import sys
import uuid
from pathlib import Path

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


def test_pre_tool_use_translates_claude_deny_and_allow(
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
                        }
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


def _real_hook_settings(claude_home: Path) -> None:
    def _hook_group(matcher: str, hook_script: Path) -> dict[str, object]:
        return {
            "matcher": matcher,
            "hooks": [
                {"type": "command", "command": f'"{sys.executable}" "{hook_script}"'}
            ],
        }

    _write_settings(
        claude_home,
        {
            "PreToolUse": [
                _hook_group("Agent|Task|Workflow", _SPAWN_OVERSIGHT_HOOK),
                _hook_group("Write|Edit|MultiEdit|apply_patch", _WRITE_DISPATCHER_HOOK),
            ]
        },
    )


def _run_bridge_pre_tool_use(
    workspace: Path, claude_home: Path, tool_name: str, tool_arguments: dict[str, object]
) -> dict[str, object]:
    antigravity_payload = {
        "conversationId": str(uuid.uuid4()),
        "workspacePaths": [str(workspace)],
        "cwd": str(workspace),
        "hookEventName": "PreToolUse",
        "stepIdx": 7,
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
        timeout=120,
        check=True,
    )
    return json.loads(completed.stdout)


@pytest.fixture
def real_hook_workspace(tmp_path: Path) -> tuple[Path, Path]:
    workspace = tmp_path / "repo"
    (workspace / ".git").mkdir(parents=True)
    claude_home = tmp_path / ".claude"
    _real_hook_settings(claude_home)
    return workspace, claude_home


def test_current_invoke_subagent_reaches_spawn_oversight_hook(
    real_hook_workspace: tuple[Path, Path],
) -> None:
    workspace, claude_home = real_hook_workspace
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


def test_current_run_workflow_and_swarm_add_reach_spawn_oversight_hook(
    real_hook_workspace: tuple[Path, Path],
) -> None:
    workspace, claude_home = real_hook_workspace
    incomplete_workflow = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "run_workflow",
        {"Script": f"agent({_INCOMPLETE_BRIEF!r})"},
    )
    assert incomplete_workflow["decision"] == "deny"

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
        {"action": "add", "brief": _INCOMPLETE_BRIEF, "name": "worker"},
    )
    assert incomplete_swarm["decision"] == "deny"

    complete_swarm = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "swarm",
        {"action": "add", "brief": _COMPLETE_BRIEF, "name": "worker"},
    )
    assert complete_swarm == {"decision": "allow"}


def test_current_write_file_reaches_write_hooks_with_file_path(
    real_hook_workspace: tuple[Path, Path],
) -> None:
    workspace, claude_home = real_hook_workspace
    agents_path = str(workspace / "AGENTS.md")
    over_budget_verdict = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "write_file",
        {"Content": _OVER_BUDGET_AGENTS_TEXT, "Path": agents_path},
    )
    assert over_budget_verdict["decision"] == "deny"

    appended_verdict = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "write_file",
        {"Append": True, "Content": _OVER_BUDGET_AGENTS_TEXT, "Path": agents_path},
    )
    assert appended_verdict["decision"] == "deny"

    short_verdict = _run_bridge_pre_tool_use(
        workspace,
        claude_home,
        "write_file",
        {"Content": _SHORT_AGENTS_TEXT, "Path": agents_path},
    )
    assert short_verdict == {"decision": "allow"}


def test_current_edit_file_reaches_edit_hooks_in_both_shapes(
    real_hook_workspace: tuple[Path, Path],
) -> None:
    workspace, claude_home = real_hook_workspace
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
        {"name": "run_workflow", "args": {"ScriptPath": "/repo/w.py"}}
    ) == ("Workflow", {"scriptPath": "/repo/w.py"})
    assert bridge.translate_tool_call(
        {
            "name": "swarm",
            "args": {
                "action": "add",
                "brief": "Outcome: x",
                "name": "w",
                "model": "flash",
            },
        }
    ) == ("Agent", {"prompt": "Outcome: x", "description": "w", "model": "flash"})
    assert bridge.translate_tool_call(
        {"name": "swarm", "args": {"action": "status"}}
    ) == ("swarm", {"action": "status"})
