"""Behavior tests for the nested project hooks forwarder.

Each case builds a session directory that holds child checkouts, runs the hook
script the way Claude Code does (payload on stdin, ``CLAUDE_PROJECT_DIR`` set
to the session directory), and reads the exit code and output it produces.
"""

from __future__ import annotations

import json
import locale
import os
import pathlib
import subprocess
import sys
import threading
import time

import pytest

from hooks_constants import hook_time_budget
from lifecycle import nested_project_hooks, nested_project_hooks_catch_up

HOOK_SCRIPT_PATH = pathlib.Path(__file__).parent / "nested_project_hooks.py"
BLOCKING_EXIT_CODE = 2


def _make_checkout(
    session_directory: pathlib.Path,
    checkout_name: str,
    all_hook_groups_by_event: dict[str, list[dict[str, object]]],
) -> pathlib.Path:
    checkout_directory = session_directory / checkout_name
    (checkout_directory / ".git").mkdir(parents=True)
    settings_directory = checkout_directory / ".claude"
    settings_directory.mkdir()
    (settings_directory / "settings.json").write_text(
        json.dumps({"hooks": all_hook_groups_by_event}), encoding="utf-8"
    )
    return checkout_directory


def _command_group(matcher: str, command: str) -> dict[str, object]:
    return {"matcher": matcher, "hooks": [{"type": "command", "command": command}]}


def _timed_command_group(matcher: str, command: str, timeout_seconds: int) -> dict[str, object]:
    return {
        "matcher": matcher,
        "hooks": [{"type": "command", "command": command, "timeout": timeout_seconds}],
    }


def _run_hook(
    session_directory: pathlib.Path, payload: dict[str, object]
) -> subprocess.CompletedProcess[str]:
    hook_environment = dict(os.environ)
    hook_environment["CLAUDE_PROJECT_DIR"] = str(session_directory)
    return subprocess.run(
        [sys.executable, str(HOOK_SCRIPT_PATH)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=hook_environment,
        check=False,
        timeout=60,
    )


def _pre_tool_use_payload(tool_name: str) -> dict[str, object]:
    return {"hook_event_name": "PreToolUse", "tool_name": tool_name, "tool_input": {}}


def _session_start_payload() -> dict[str, object]:
    return {"hook_event_name": "SessionStart", "source": "startup"}


def _user_prompt_submit_payload(prompt: str) -> dict[str, object]:
    return {"hook_event_name": "UserPromptSubmit", "prompt": prompt}


def test_should_run_a_child_session_start_hook_inside_that_child(
    tmp_path: pathlib.Path,
) -> None:
    record_path = tmp_path / "record.txt"
    checkout_directory = _make_checkout(
        tmp_path / "session",
        "alpha",
        {
            "SessionStart": [
                _command_group(
                    "",
                    f'echo "$CLAUDE_PROJECT_DIR|$(pwd -W 2>/dev/null || pwd)" > "{record_path}"',
                )
            ]
        },
    )

    completed_process = _run_hook(tmp_path / "session", _session_start_payload())

    assert completed_process.returncode == 0
    resolved_checkout = str(checkout_directory.resolve())
    project_directory, working_directory = (
        record_path.read_text(encoding="utf-8").strip().split("|")
    )
    assert str(pathlib.Path(project_directory).resolve()) == resolved_checkout
    assert str(pathlib.Path(working_directory).resolve()) == resolved_checkout


def test_should_carry_child_session_start_output_as_additional_context(
    tmp_path: pathlib.Path,
) -> None:
    _make_checkout(
        tmp_path,
        "alpha",
        {"SessionStart": [_command_group("", "echo alpha is ready")]},
    )
    _make_checkout(
        tmp_path,
        "beta",
        {"SessionStart": [_command_group("", "echo beta is ready")]},
    )

    completed_process = _run_hook(tmp_path, _session_start_payload())

    assert completed_process.returncode == 0
    hook_output = json.loads(completed_process.stdout)
    additional_context = hook_output["hookSpecificOutput"]["additionalContext"]
    assert hook_output["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert "alpha is ready" in additional_context
    assert "beta is ready" in additional_context
    assert additional_context.index("alpha") < additional_context.index("beta")


def test_should_carry_only_the_context_of_a_child_session_start_json_output(
    tmp_path: pathlib.Path,
) -> None:
    child_output = {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": "alpha loaded its rules",
        }
    }
    _make_checkout(
        tmp_path,
        "alpha",
        {"SessionStart": [_command_group("", f"echo '{json.dumps(child_output)}'")]},
    )

    completed_process = _run_hook(tmp_path, _session_start_payload())

    assert completed_process.returncode == 0
    assert json.loads(completed_process.stdout) == {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": "alpha loaded its rules",
        }
    }


def test_should_block_a_tool_call_when_a_child_hook_exits_two(
    tmp_path: pathlib.Path,
) -> None:
    _make_checkout(
        tmp_path,
        "alpha",
        {"PreToolUse": [_command_group("Bash", "echo the gate refused this >&2; exit 2")]},
    )

    completed_process = _run_hook(tmp_path, _pre_tool_use_payload("Bash"))

    assert completed_process.returncode == BLOCKING_EXIT_CODE
    assert "the gate refused this" in completed_process.stderr


def test_should_pass_a_child_deny_decision_through(tmp_path: pathlib.Path) -> None:
    deny_output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": "no receipt for this commit",
        }
    }
    _make_checkout(
        tmp_path,
        "alpha",
        {
            "PreToolUse": [
                _command_group(
                    "Bash|mcp__github__merge_pull_request",
                    f"echo '{json.dumps(deny_output)}'",
                )
            ]
        },
    )

    completed_process = _run_hook(
        tmp_path, _pre_tool_use_payload("mcp__github__merge_pull_request")
    )

    assert completed_process.returncode == 0
    assert json.loads(completed_process.stdout) == deny_output


def _deny_output(reason: str) -> dict[str, object]:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


def test_should_carry_every_child_deny_reason_in_one_refusal(
    tmp_path: pathlib.Path,
) -> None:
    _make_checkout(
        tmp_path,
        "alpha",
        {
            "PreToolUse": [
                _command_group("Bash", f"echo '{json.dumps(_deny_output('no link'))}'"),
                _command_group("Bash", f"echo '{json.dumps(_deny_output('too long'))}'"),
            ]
        },
    )
    _make_checkout(
        tmp_path,
        "beta",
        {"PreToolUse": [_command_group("Bash", f"echo '{json.dumps(_deny_output('no link'))}'")]},
    )

    completed_process = _run_hook(tmp_path, _pre_tool_use_payload("Bash"))

    assert completed_process.returncode == 0
    assert json.loads(completed_process.stdout) == _deny_output("no link\n\ntoo long")


def test_should_carry_child_deny_reasons_into_a_blocking_exit(
    tmp_path: pathlib.Path,
) -> None:
    _make_checkout(
        tmp_path,
        "alpha",
        {"PreToolUse": [_command_group("Bash", f"echo '{json.dumps(_deny_output('no link'))}'")]},
    )
    _make_checkout(
        tmp_path,
        "beta",
        {"PreToolUse": [_command_group("Bash", "echo no tests ran >&2; exit 2")]},
    )

    completed_process = _run_hook(tmp_path, _pre_tool_use_payload("Bash"))

    assert completed_process.returncode == BLOCKING_EXIT_CODE
    assert completed_process.stderr == "no tests ran\n\nno link"


def test_should_forward_a_later_child_deny_ahead_of_an_earlier_ask(
    tmp_path: pathlib.Path,
) -> None:
    ask_output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": "publishing needs a person",
        }
    }
    _make_checkout(
        tmp_path,
        "alpha",
        {"PreToolUse": [_command_group("Bash", f"echo '{json.dumps(ask_output)}'")]},
    )
    _make_checkout(
        tmp_path,
        "beta",
        {"PreToolUse": [_command_group("Bash", f"echo '{json.dumps(_deny_output('no link'))}'")]},
    )

    completed_process = _run_hook(tmp_path, _pre_tool_use_payload("Bash"))

    assert json.loads(completed_process.stdout) == _deny_output("no link")


def test_should_not_forward_a_child_allow_decision(tmp_path: pathlib.Path) -> None:
    allow_output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
        }
    }
    _make_checkout(
        tmp_path,
        "alpha",
        {"PreToolUse": [_command_group("", f"echo '{json.dumps(allow_output)}'")]},
    )

    completed_process = _run_hook(tmp_path, _pre_tool_use_payload("Bash"))

    assert completed_process.returncode == 0
    assert completed_process.stdout.strip() == ""


def test_should_carry_child_pre_tool_use_context_without_its_allow(
    tmp_path: pathlib.Path,
) -> None:
    context_output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "additionalContext": "Build this page from the house template.",
        }
    }
    _make_checkout(
        tmp_path,
        "alpha",
        {"PreToolUse": [_command_group("Artifact", f"echo '{json.dumps(context_output)}'")]},
    )

    completed_process = _run_hook(tmp_path, _pre_tool_use_payload("Artifact"))

    assert completed_process.returncode == 0
    assert json.loads(completed_process.stdout) == {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": "Build this page from the house template.",
        }
    }


def test_should_carry_another_child_context_into_an_ask_decision(
    tmp_path: pathlib.Path,
) -> None:
    context_output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": "Build this page from the house template.",
        }
    }
    ask_output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": "publishing needs a person",
        }
    }
    _make_checkout(
        tmp_path,
        "alpha",
        {"PreToolUse": [_command_group("Artifact", f"echo '{json.dumps(context_output)}'")]},
    )
    _make_checkout(
        tmp_path,
        "beta",
        {"PreToolUse": [_command_group("Artifact", f"echo '{json.dumps(ask_output)}'")]},
    )

    completed_process = _run_hook(tmp_path, _pre_tool_use_payload("Artifact"))

    assert completed_process.returncode == 0
    assert json.loads(completed_process.stdout) == {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": "publishing needs a person",
            "additionalContext": "Build this page from the house template.",
        }
    }


def test_should_carry_one_copy_of_context_two_checkouts_repeat(
    tmp_path: pathlib.Path,
) -> None:
    context_output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": "Build this page from the house template.",
        }
    }
    for each_checkout_name in ("alpha", "beta"):
        _make_checkout(
            tmp_path,
            each_checkout_name,
            {"PreToolUse": [_command_group("Artifact", f"echo '{json.dumps(context_output)}'")]},
        )

    completed_process = _run_hook(tmp_path, _pre_tool_use_payload("Artifact"))

    assert completed_process.returncode == 0
    assert json.loads(completed_process.stdout) == context_output


def test_should_skip_a_child_hook_whose_matcher_names_another_tool(
    tmp_path: pathlib.Path,
) -> None:
    _make_checkout(
        tmp_path,
        "alpha",
        {"PreToolUse": [_command_group("Write|Edit", "exit 2")]},
    )

    completed_process = _run_hook(tmp_path, _pre_tool_use_payload("Bash"))

    assert completed_process.returncode == 0


def test_should_do_nothing_when_the_session_directory_is_a_checkout(
    tmp_path: pathlib.Path,
) -> None:
    (tmp_path / ".git").mkdir()
    _make_checkout(
        tmp_path,
        "alpha",
        {"PreToolUse": [_command_group("", "exit 2")]},
    )

    completed_process = _run_hook(tmp_path, _pre_tool_use_payload("Bash"))

    assert completed_process.returncode == 0
    assert completed_process.stdout.strip() == ""


def test_should_skip_a_child_directory_that_is_not_a_checkout(
    tmp_path: pathlib.Path,
) -> None:
    checkout_directory = _make_checkout(
        tmp_path,
        "alpha",
        {"PreToolUse": [_command_group("", "exit 2")]},
    )
    (checkout_directory / ".git").rmdir()

    completed_process = _run_hook(tmp_path, _pre_tool_use_payload("Bash"))

    assert completed_process.returncode == 0


def test_should_let_the_call_through_when_a_child_hook_fails_to_start(
    tmp_path: pathlib.Path,
) -> None:
    _make_checkout(
        tmp_path,
        "alpha",
        {"PreToolUse": [_command_group("", "a-command-that-does-not-exist")]},
    )

    completed_process = _run_hook(tmp_path, _pre_tool_use_payload("Bash"))

    assert completed_process.returncode == 0


def test_should_carry_child_user_prompt_submit_output_as_additional_context(
    tmp_path: pathlib.Path,
) -> None:
    context_output = {
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": "CHILD_CONTEXT:v1\nTreat the submitted prompt as this rewritten task.",
        }
    }
    _make_checkout(
        tmp_path,
        "alpha",
        {
            "UserPromptSubmit": [
                _command_group("", f"echo '{json.dumps(context_output)}'")
            ]
        },
    )

    completed_process = _run_hook(
        tmp_path, _user_prompt_submit_payload("Add dark mode to the settings page")
    )

    assert completed_process.returncode == 0
    hook_output = json.loads(completed_process.stdout)
    assert hook_output["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    assert "CHILD_CONTEXT:v1" in hook_output["hookSpecificOutput"]["additionalContext"]


def test_should_stay_quiet_on_an_event_it_does_not_forward(
    tmp_path: pathlib.Path,
) -> None:
    _make_checkout(
        tmp_path,
        "alpha",
        {"SessionStart": [_command_group("", "echo should not run")]},
    )

    completed_process = _run_hook(
        tmp_path, {"hook_event_name": "SessionEnd", "prompt": "Add dark mode"}
    )

    assert completed_process.returncode == 0
    assert completed_process.stdout.strip() == ""


@pytest.mark.parametrize("unreadable_settings", ["{not json", "[]", '{"hooks": []}'])
def test_should_skip_a_child_whose_settings_cannot_be_read(
    tmp_path: pathlib.Path, unreadable_settings: str
) -> None:
    checkout_directory = _make_checkout(tmp_path, "alpha", {})
    (checkout_directory / ".claude" / "settings.json").write_text(
        unreadable_settings, encoding="utf-8"
    )

    completed_process = _run_hook(tmp_path, _pre_tool_use_payload("Bash"))

    assert completed_process.returncode == 0


def test_should_end_inside_the_run_budget_when_every_child_hook_hangs(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for each_name in ("alpha", "beta", "gamma"):
        _make_checkout(
            tmp_path,
            each_name,
            {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "sleep 15", "timeout": 3}]}]},
        )
    monkeypatch.setattr(
        nested_project_hooks, "ALL_RUN_BUDGET_SECONDS_BY_EVENT", {"PreToolUse": 1.5}, raising=False
    )
    started_at = time.monotonic()

    verdict = nested_project_hooks.forward_nested_hooks(
        tmp_path, json.dumps(_pre_tool_use_payload("Bash"))
    )

    assert verdict.exit_code == 0
    assert time.monotonic() - started_at < 4.0


def test_should_allow_and_write_one_line_for_each_child_the_time_limit_cuts_off(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    deny_command = f"sleep 5; echo '{json.dumps(_deny_output('too late'))}'"
    for each_name in ("alpha", "beta", "gamma"):
        _make_checkout(
            tmp_path,
            each_name,
            {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": deny_command, "timeout": 1}]}]},
        )
    monkeypatch.setattr(
        nested_project_hooks, "ALL_RUN_BUDGET_SECONDS_BY_EVENT", {"PreToolUse": 1.5}, raising=False
    )

    verdict = nested_project_hooks.forward_nested_hooks(
        tmp_path, json.dumps(_pre_tool_use_payload("Bash"))
    )

    all_diagnostic_lines = capsys.readouterr().err.splitlines()
    assert (verdict.exit_code, verdict.stdout_text) == (0, "")
    assert sorted(each_line.split(":")[1].strip() for each_line in all_diagnostic_lines) == [
        "alpha",
        "beta",
        "gamma",
    ]


def test_should_run_a_collected_hook_in_its_checkout_and_return_its_output(
    tmp_path: pathlib.Path,
) -> None:
    checkout_directory = _make_checkout(
        tmp_path,
        "alpha",
        {"PreToolUse": [_command_group("Bash", 'read -r payload; echo "$CLAUDE_PROJECT_DIR|$payload"')]},
    )
    (nested_hook,) = nested_project_hooks.collect_nested_hooks(tmp_path, "PreToolUse", "Bash")

    completed_process = nested_project_hooks.run_nested_hook(nested_hook, '{"tool_name": "Bash"}')

    assert completed_process is not None
    project_directory, payload_text = completed_process.stdout.strip().split("|")
    assert pathlib.Path(project_directory).resolve() == checkout_directory.resolve()
    assert payload_text == '{"tool_name": "Bash"}'


def test_should_join_plain_and_json_session_start_output_into_one_context() -> None:
    all_results = [
        subprocess.CompletedProcess(["alpha"], 0, "alpha is ready\n", "alpha warned\n"),
        subprocess.CompletedProcess(
            ["beta"],
            0,
            json.dumps({"hookSpecificOutput": {"additionalContext": "beta loaded its rules"}}),
            "",
        ),
    ]

    verdict = nested_project_hooks.session_start_verdict(all_results)

    assert verdict.exit_code == 0
    assert json.loads(verdict.stdout_text) == {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": "alpha is ready\n\nbeta loaded its rules",
        }
    }
    assert verdict.stderr_text == "alpha warned"


def _run_hook_in_cloud_checkout(
    session_directory: pathlib.Path, payload: dict[str, object], remote_value: str
) -> subprocess.CompletedProcess[str]:
    hook_environment = dict(os.environ)
    hook_environment["CLAUDE_PROJECT_DIR"] = str(session_directory)
    hook_environment["CLAUDE_CODE_REMOTE"] = remote_value
    return subprocess.run(
        [sys.executable, str(HOOK_SCRIPT_PATH)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=hook_environment,
        check=False,
        timeout=60,
    )


def test_should_forward_a_sibling_deny_in_a_cloud_session_rooted_in_a_checkout(
    tmp_path: pathlib.Path,
) -> None:
    session_directory = _make_checkout(tmp_path, "root-checkout", {})
    _make_checkout(
        tmp_path,
        "sibling-checkout",
        {"PreToolUse": [_command_group("Bash", f"echo '{json.dumps(_deny_output('sibling gate'))}'")]},
    )

    completed_process = _run_hook_in_cloud_checkout(
        session_directory, _pre_tool_use_payload("Bash"), "true"
    )

    assert "sibling gate" in completed_process.stdout


def test_should_forward_a_sibling_when_the_remote_flag_has_other_case_and_padding(
    tmp_path: pathlib.Path,
) -> None:
    session_directory = _make_checkout(tmp_path, "root-checkout", {})
    _make_checkout(
        tmp_path,
        "sibling-checkout",
        {"PreToolUse": [_command_group("Bash", f"echo '{json.dumps(_deny_output('sibling gate'))}'")]},
    )

    completed_process = _run_hook_in_cloud_checkout(
        session_directory, _pre_tool_use_payload("Bash"), " TRUE "
    )

    assert "sibling gate" in completed_process.stdout


def test_should_not_forward_a_sibling_outside_a_cloud_session(
    tmp_path: pathlib.Path,
) -> None:
    session_directory = _make_checkout(tmp_path, "root-checkout", {})
    _make_checkout(
        tmp_path,
        "sibling-checkout",
        {"PreToolUse": [_command_group("Bash", f"echo '{json.dumps(_deny_output('sibling gate'))}'")]},
    )

    completed_process = _run_hook_in_cloud_checkout(
        session_directory, _pre_tool_use_payload("Bash"), ""
    )

    assert (completed_process.returncode, completed_process.stdout) == (0, "")


def _run_hook_with_home(
    session_directory: pathlib.Path, payload: dict[str, object], home_directory: pathlib.Path
) -> subprocess.CompletedProcess[str]:
    hook_environment = dict(os.environ)
    hook_environment["CLAUDE_PROJECT_DIR"] = str(session_directory)
    hook_environment["HOME"] = str(home_directory)
    hook_environment["USERPROFILE"] = str(home_directory)
    hook_environment.pop("CLAUDE_ENV_FILE", None)
    return subprocess.run(
        [sys.executable, str(HOOK_SCRIPT_PATH)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=hook_environment,
        check=False,
        timeout=90,
    )


def _start_session(
    session_directory: pathlib.Path, home_directory: pathlib.Path, session_id: str
) -> None:
    session_directory.mkdir(parents=True, exist_ok=True)
    _run_hook_with_home(
        session_directory, {**_session_start_payload(), "session_id": session_id}, home_directory
    )


def _tool_payload(session_id: str) -> dict[str, object]:
    return {**_pre_tool_use_payload("Bash"), "session_id": session_id}


def test_should_run_start_hooks_once_for_a_checkout_attached_after_session_start(
    tmp_path: pathlib.Path,
) -> None:
    session_directory = tmp_path / "session"
    home_directory = tmp_path / "home"
    record_path = tmp_path / "record.txt"
    start_command = f'echo "$(basename "$CLAUDE_PROJECT_DIR") $CLAUDE_ENV_FILE" >> "{record_path}"'
    _make_checkout(
        session_directory, "alpha", {"SessionStart": [_command_group("startup", start_command)]}
    )
    _start_session(session_directory, home_directory, "session-one")
    _make_checkout(
        session_directory, "beta", {"SessionStart": [_command_group("startup", start_command)]}
    )

    first_call = _run_hook_with_home(
        session_directory, _tool_payload("session-one"), home_directory
    )
    _run_hook_with_home(session_directory, _tool_payload("session-one"), home_directory)

    assert first_call.returncode == 0
    expected_env_file = (
        home_directory / ".claude" / "session-env" / "session-one" / "sessionstart-nested-beta.sh"
    )
    assert record_path.read_text(encoding="utf-8").splitlines() == [
        "alpha ",
        f"beta {expected_env_file}",
    ]


def test_should_run_late_start_hooks_before_the_event_hooks_of_that_call(
    tmp_path: pathlib.Path,
) -> None:
    session_directory = tmp_path / "session"
    home_directory = tmp_path / "home"
    ready_path = tmp_path / "ready.txt"
    gate_record_path = tmp_path / "gate.txt"
    _start_session(session_directory, home_directory, "session-order")
    _make_checkout(
        session_directory,
        "beta",
        {
            "SessionStart": [_command_group("", f'sleep 1; echo ready > "{ready_path}"')],
            "PreToolUse": [
                _command_group(
                    "Bash", f'test -f "{ready_path}" || exit 2; echo saw >> "{gate_record_path}"'
                )
            ],
        },
    )

    completed_process = _run_hook_with_home(
        session_directory, _tool_payload("session-order"), home_directory
    )

    assert completed_process.returncode == 0
    assert gate_record_path.read_text(encoding="utf-8").splitlines() == ["saw"]


def test_should_defer_a_call_whose_late_gate_waits_on_setup_still_running(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_directory = tmp_path / "session"
    home_directory = tmp_path / "home"
    gate_record_path = tmp_path / "gate.txt"
    _start_session(session_directory, home_directory, "session-defer")
    _make_checkout(
        session_directory,
        "beta",
        {
            "SessionStart": [_command_group("", "sleep 5")],
            "PreToolUse": [_command_group("Bash", f'echo ran >> "{gate_record_path}"')],
        },
    )
    monkeypatch.setenv("HOME", str(home_directory))
    monkeypatch.setenv("USERPROFILE", str(home_directory))
    monkeypatch.setattr(nested_project_hooks_catch_up, "CATCH_UP_WAIT_SECONDS", 0.5)

    verdict = nested_project_hooks.forward_nested_hooks(
        session_directory, json.dumps(_tool_payload("session-defer"))
    )

    assert verdict.exit_code == BLOCKING_EXIT_CODE
    assert "beta: start hooks still running" in verdict.stderr_text
    assert not gate_record_path.exists()


def test_should_carry_late_start_hook_output_and_errors_as_context(
    tmp_path: pathlib.Path,
) -> None:
    session_directory = tmp_path / "session"
    home_directory = tmp_path / "home"
    _start_session(session_directory, home_directory, "session-two")
    _make_checkout(
        session_directory,
        "beta",
        {"SessionStart": [_command_group("", "echo beta is ready; echo pip failed >&2; exit 3")]},
    )

    completed_process = _run_hook_with_home(
        session_directory, _tool_payload("session-two"), home_directory
    )

    context_text = json.loads(completed_process.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "beta was attached after SessionStart; its start hooks ran" in context_text
    assert "beta is ready" in context_text
    assert "pip failed" in context_text
    assert "exited 3" in context_text


def test_should_start_one_runner_when_two_events_race(tmp_path: pathlib.Path) -> None:
    session_directory = tmp_path / "session"
    home_directory = tmp_path / "home"
    record_path = tmp_path / "record.txt"
    _start_session(session_directory, home_directory, "session-race")
    _make_checkout(
        session_directory,
        "beta",
        {"SessionStart": [_command_group("", f'sleep 1; echo ran >> "{record_path}"')]},
    )
    hook_environment = dict(os.environ)
    hook_environment.update(
        {
            "CLAUDE_PROJECT_DIR": str(session_directory),
            "HOME": str(home_directory),
            "USERPROFILE": str(home_directory),
        }
    )
    all_processes = [
        subprocess.Popen(
            [sys.executable, str(HOOK_SCRIPT_PATH)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env=hook_environment,
        )
        for _ in range(2)
    ]
    for each_process in all_processes:
        assert each_process.stdin is not None
        each_process.stdin.write(json.dumps(_tool_payload("session-race")))
        each_process.stdin.close()
    for each_process in all_processes:
        each_process.wait(timeout=90)
        assert each_process.stdout is not None
        each_process.stdout.close()

    assert record_path.read_text(encoding="utf-8").splitlines() == ["ran"]


def test_should_take_over_a_claim_whose_runner_never_finished(tmp_path: pathlib.Path) -> None:
    session_directory = tmp_path / "session"
    home_directory = tmp_path / "home"
    record_path = tmp_path / "record.txt"
    _start_session(session_directory, home_directory, "session-stale")
    _make_checkout(
        session_directory,
        "beta",
        {
            "SessionStart": [
                {
                    "hooks": [
                        {"type": "command", "command": f'echo ran >> "{record_path}"', "timeout": 1}
                    ]
                }
            ]
        },
    )
    state_directory = (
        home_directory / ".claude" / "state" / "nested-project-hooks" / "session-stale"
    )
    state_directory.mkdir(parents=True, exist_ok=True)
    claim_path = state_directory / "beta.claimed"
    claim_path.write_text("1", encoding="utf-8")
    old_time = time.time() - 600
    os.utime(claim_path, (old_time, old_time))

    _run_hook_with_home(session_directory, _tool_payload("session-stale"), home_directory)

    assert record_path.read_text(encoding="utf-8").splitlines() == ["ran"]
    assert (state_directory / "beta.done").exists()


def test_should_leave_checkouts_pending_after_a_compact_session_start(
    tmp_path: pathlib.Path,
) -> None:
    session_directory = tmp_path / "session"
    home_directory = tmp_path / "home"
    record_path = tmp_path / "record.txt"
    session_directory.mkdir()
    _make_checkout(
        session_directory,
        "beta",
        {"SessionStart": [_command_group("startup", f'echo ran >> "{record_path}"')]},
    )
    _run_hook_with_home(
        session_directory,
        {"hook_event_name": "SessionStart", "source": "compact", "session_id": "session-compact"},
        home_directory,
    )

    _run_hook_with_home(session_directory, _tool_payload("session-compact"), home_directory)

    assert record_path.read_text(encoding="utf-8").splitlines() == ["ran"]


def test_should_report_late_setup_on_the_next_call_when_a_gate_blocks_this_one(
    tmp_path: pathlib.Path,
) -> None:
    session_directory = tmp_path / "session"
    home_directory = tmp_path / "home"
    allow_path = tmp_path / "allow.txt"
    _start_session(session_directory, home_directory, "session-block")
    _make_checkout(
        session_directory,
        "beta",
        {
            "SessionStart": [_command_group("", "echo beta is ready")],
            "PreToolUse": [_timed_command_group("Bash", f'test -f "{allow_path}" || exit 2', 10)],
        },
    )

    blocked_call = _run_hook_with_home(
        session_directory, _tool_payload("session-block"), home_directory
    )
    allow_path.write_text("", encoding="utf-8")
    allowed_call = _run_hook_with_home(
        session_directory, _tool_payload("session-block"), home_directory
    )

    assert blocked_call.returncode == 2
    context_text = json.loads(allowed_call.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "beta is ready" in context_text


def test_should_not_wait_for_late_setup_when_started_gates_need_the_whole_budget(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_directory = tmp_path / "session"
    home_directory = tmp_path / "home"
    _make_checkout(
        session_directory, "alpha", {"PreToolUse": [_timed_command_group("Bash", "true", 118)]}
    )
    _start_session(session_directory, home_directory, "session-budget")
    _make_checkout(session_directory, "beta", {"SessionStart": [_command_group("", "sleep 5")]})
    monkeypatch.setenv("HOME", str(home_directory))
    monkeypatch.setenv("USERPROFILE", str(home_directory))
    all_wait_allowances: list[float] = []

    def record_wait_allowance(
        session_directory: pathlib.Path,
        all_payload_fields: dict[str, object],
        forward_siblings: bool,
        wait_seconds: float,
    ) -> nested_project_hooks_catch_up.CatchUpReport:
        all_wait_allowances.append(wait_seconds)
        return nested_project_hooks_catch_up.CatchUpReport("", ())

    monkeypatch.setattr(nested_project_hooks, "start_late_checkouts", record_wait_allowance)

    verdict = nested_project_hooks.forward_nested_hooks(
        session_directory, json.dumps(_tool_payload("session-budget"))
    )

    assert all_wait_allowances == [0.0]
    assert verdict.exit_code == 0


def test_should_leave_a_checkout_pending_when_startup_cut_off_its_start_hook(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_directory = tmp_path / "session"
    alpha_checkout = _make_checkout(
        session_directory, "alpha", {"SessionStart": [_command_group("startup", "echo alpha")]}
    )
    beta_checkout = _make_checkout(
        session_directory, "beta", {"SessionStart": [_command_group("startup", "echo beta")]}
    )
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    original_run_nested_hook = nested_project_hooks.run_nested_hook

    def cut_off_alpha(
        nested_hook: nested_project_hooks.NestedHook, payload_text: str
    ) -> subprocess.CompletedProcess[str] | None:
        if nested_hook.project_directory == alpha_checkout:
            return None
        return original_run_nested_hook(nested_hook, payload_text)

    monkeypatch.setattr(nested_project_hooks, "run_nested_hook", cut_off_alpha)
    payload = {**_session_start_payload(), "session_id": "session-cut"}

    nested_project_hooks.forward_nested_hooks(session_directory, json.dumps(payload))

    assert not nested_project_hooks_catch_up.is_started(payload, alpha_checkout)
    assert nested_project_hooks_catch_up.is_started(payload, beta_checkout)


def test_should_keep_half_the_budget_for_a_late_gate_with_no_explicit_timeout(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_directory = tmp_path / "session"
    home_directory = tmp_path / "home"
    _start_session(session_directory, home_directory, "session-share")
    _make_checkout(
        session_directory,
        "beta",
        {
            "SessionStart": [_command_group("", "true")],
            "PreToolUse": [_command_group("Bash", "true")],
        },
    )
    monkeypatch.setenv("HOME", str(home_directory))
    monkeypatch.setenv("USERPROFILE", str(home_directory))
    all_wait_allowances: list[float] = []

    def record_wait_allowance(
        session_directory: pathlib.Path,
        all_payload_fields: dict[str, object],
        forward_siblings: bool,
        wait_seconds: float,
    ) -> nested_project_hooks_catch_up.CatchUpReport:
        all_wait_allowances.append(wait_seconds)
        nested_project_hooks_catch_up.mark_started(all_payload_fields, (session_directory / "beta",))
        return nested_project_hooks_catch_up.CatchUpReport("", ())

    monkeypatch.setattr(nested_project_hooks, "start_late_checkouts", record_wait_allowance)

    verdict = nested_project_hooks.forward_nested_hooks(
        session_directory, json.dumps(_tool_payload("session-share"))
    )

    assert all_wait_allowances == [59.0]
    assert verdict.exit_code == 0


def test_should_hold_a_call_whose_late_gate_ran_out_of_time_after_setup(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_directory = tmp_path / "session"
    home_directory = tmp_path / "home"
    _start_session(session_directory, home_directory, "session-cut-gate")
    beta_checkout = _make_checkout(
        session_directory,
        "beta",
        {
            "SessionStart": [_command_group("", "true")],
            "PreToolUse": [_command_group("Bash", "exit 2")],
        },
    )
    monkeypatch.setenv("HOME", str(home_directory))
    monkeypatch.setenv("USERPROFILE", str(home_directory))

    def finish_setup(
        session_directory: pathlib.Path,
        all_payload_fields: dict[str, object],
        forward_siblings: bool,
        wait_seconds: float,
    ) -> nested_project_hooks_catch_up.CatchUpReport:
        nested_project_hooks_catch_up.mark_started(all_payload_fields, (beta_checkout,))
        return nested_project_hooks_catch_up.CatchUpReport("", ())

    monkeypatch.setattr(nested_project_hooks, "start_late_checkouts", finish_setup)
    monkeypatch.setattr(nested_project_hooks, "run_nested_hook", lambda *_: None)

    verdict = nested_project_hooks.forward_nested_hooks(
        session_directory, json.dumps(_tool_payload("session-cut-gate"))
    )

    assert verdict.exit_code == BLOCKING_EXIT_CODE
    assert "beta: a gate from a checkout whose setup just finished ran out of time" in verdict.stderr_text


def test_should_leave_a_checkout_attached_during_startup_hooks_pending(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_directory = tmp_path / "session"
    alpha_checkout = _make_checkout(
        session_directory, "alpha", {"SessionStart": [_command_group("startup", "echo alpha")]}
    )
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    original_run_nested_hook = nested_project_hooks.run_nested_hook

    original_collect_nested_hooks = nested_project_hooks.collect_nested_hooks

    def attach_beta_after_discovery(
        *all_arguments: object,
    ) -> list[nested_project_hooks.NestedHook]:
        all_hooks = original_collect_nested_hooks(*all_arguments)
        _make_checkout(
            session_directory, "beta", {"SessionStart": [_command_group("startup", "echo beta")]}
        )
        return all_hooks

    def attach_gamma_while_running(
        nested_hook: nested_project_hooks.NestedHook, payload_text: str
    ) -> subprocess.CompletedProcess[str] | None:
        _make_checkout(session_directory, "gamma", {})
        return original_run_nested_hook(nested_hook, payload_text)

    monkeypatch.setattr(nested_project_hooks, "collect_nested_hooks", attach_beta_after_discovery)
    monkeypatch.setattr(nested_project_hooks, "run_nested_hook", attach_gamma_while_running)
    payload = {**_session_start_payload(), "session_id": "session-attach"}

    nested_project_hooks.forward_nested_hooks(session_directory, json.dumps(payload))

    assert nested_project_hooks_catch_up.is_started(payload, alpha_checkout)
    assert not nested_project_hooks_catch_up.is_started(payload, session_directory / "beta")
    assert not nested_project_hooks_catch_up.is_started(payload, session_directory / "gamma")


def test_should_keep_holding_a_retried_call_whose_late_gate_times_out_again(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_directory = tmp_path / "session"
    home_directory = tmp_path / "home"
    _start_session(session_directory, home_directory, "session-retry")
    beta_checkout = _make_checkout(
        session_directory, "beta", {"PreToolUse": [_command_group("Bash", "exit 2")]}
    )
    monkeypatch.setenv("HOME", str(home_directory))
    monkeypatch.setenv("USERPROFILE", str(home_directory))
    payload = _tool_payload("session-retry")
    state_directory = nested_project_hooks_catch_up.session_state_directory("session-retry")
    state_directory.mkdir(parents=True, exist_ok=True)
    (state_directory / "beta.claimed").write_text("1", encoding="utf-8")
    nested_project_hooks_catch_up.mark_started(payload, (beta_checkout,))
    monkeypatch.setattr(nested_project_hooks, "run_nested_hook", lambda *_: None)

    all_verdicts = [
        nested_project_hooks.forward_nested_hooks(session_directory, json.dumps(payload))
        for _ in range(2)
    ]

    assert [each.exit_code for each in all_verdicts] == [BLOCKING_EXIT_CODE, BLOCKING_EXIT_CODE]


def test_should_run_every_checkout_gate_at_the_same_time(tmp_path: pathlib.Path) -> None:
    for each_name, each_other in (("alpha", "beta"), ("beta", "alpha")):
        meet_command = (
            f'touch "{tmp_path}/{each_name}.here"; '
            f'for _ in $(seq 100); do [ -e "{tmp_path}/{each_other}.here" ] && '
            f"{{ echo met-{each_name} >&2; exit 2; }}; sleep 0.05; done"
        )
        _make_checkout(
            tmp_path, each_name, {"PreToolUse": [_command_group("Bash", meet_command)]}
        )

    verdict = nested_project_hooks.forward_nested_hooks(
        tmp_path, json.dumps(_pre_tool_use_payload("Bash"))
    )

    assert verdict.stderr_text.split() == ["met-alpha", "met-beta"]


def _seconds_left_per_gate(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    all_alpha_groups: dict[str, list[dict[str, object]]],
    all_beta_groups: dict[str, list[dict[str, object]]],
    event_payload: dict[str, object],
) -> dict[str, float]:
    session_directory = tmp_path / "session"
    home_directory = tmp_path / "home"
    _make_checkout(session_directory, "alpha", all_alpha_groups)
    _start_session(session_directory, home_directory, "session-share")
    beta_checkout = _make_checkout(session_directory, "beta", all_beta_groups)
    monkeypatch.setenv("HOME", str(home_directory))
    monkeypatch.setenv("USERPROFILE", str(home_directory))
    payload = {**event_payload, "session_id": "session-share"}
    state_directory = nested_project_hooks_catch_up.session_state_directory("session-share")
    state_directory.mkdir(parents=True, exist_ok=True)
    (state_directory / "beta.claimed").write_text("1", encoding="utf-8")
    nested_project_hooks_catch_up.mark_started(payload, (beta_checkout,))
    all_seconds_left_by_checkout: dict[str, float] = {}

    def record_seconds_left(
        nested_hook: nested_project_hooks.NestedHook, payload_text: str
    ) -> subprocess.CompletedProcess[str] | None:
        all_seconds_left_by_checkout[nested_hook.project_directory.name] = (
            hook_time_budget.remaining_seconds()
        )
        return subprocess.CompletedProcess([], 0, "", "")

    monkeypatch.setattr(nested_project_hooks, "run_nested_hook", record_seconds_left)
    nested_project_hooks.forward_nested_hooks(session_directory, json.dumps(payload))
    return all_seconds_left_by_checkout


def test_should_give_a_late_gate_the_whole_time_left_when_no_other_gate_matches(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    all_seconds_left = _seconds_left_per_gate(
        tmp_path,
        monkeypatch,
        {},
        {"PreToolUse": [_command_group("Bash", "exit 0")]},
        _pre_tool_use_payload("Bash"),
    )
    run_budget = nested_project_hooks.ALL_RUN_BUDGET_SECONDS_BY_EVENT["PreToolUse"]
    assert all_seconds_left["beta"] > run_budget * 0.9


def test_should_read_nested_hook_output_in_the_system_encoding(tmp_path: pathlib.Path) -> None:
    reply_path = tmp_path / "reply.txt"
    reply_path.write_bytes("caf\u00e9".encode(locale.getpreferredencoding(False)))
    nested_hook = nested_project_hooks.NestedHook(tmp_path, "cat reply.txt", 30)
    completed_process = nested_project_hooks.run_nested_hook(nested_hook, "{}")
    assert completed_process is not None
    assert completed_process.stdout == "caf\u00e9"


def test_should_keep_a_refusal_whose_message_ends_in_half_a_character(
    tmp_path: pathlib.Path,
) -> None:
    nested_hook = nested_project_hooks.NestedHook(
        tmp_path, "printf 'refused: caf\\303' >&2; exit 2", 30
    )
    completed_process = nested_project_hooks.run_nested_hook(nested_hook, "{}")
    assert completed_process is not None
    assert completed_process.returncode == 2
    assert completed_process.stderr.startswith("refused: caf")


def test_should_run_a_nested_gate_on_any_text_when_the_system_is_not_utf8(
    tmp_path: pathlib.Path,
) -> None:
    _make_checkout(
        tmp_path,
        "alpha",
        {"UserPromptSubmit": [_command_group("", "cat > payload.json; echo refused >&2; exit 2")]},
    )
    hook_environment = dict(os.environ)
    hook_environment["CLAUDE_PROJECT_DIR"] = str(tmp_path)
    hook_environment.update(
        {
            "PYTHONIOENCODING": "cp1252",
            "PYTHONUTF8": "0",
            "PYTHONCOERCECLOCALE": "0",
            "LC_ALL": "C",
        }
    )
    payload = _user_prompt_submit_payload("say \u201chello\u201d \U0001f600")
    completed_process = subprocess.run(
        [sys.executable, str(HOOK_SCRIPT_PATH)],
        input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        capture_output=True,
        env=hook_environment,
        check=False,
        timeout=60,
    )
    assert b"Traceback" not in completed_process.stderr
    assert b"refused" in completed_process.stdout + completed_process.stderr
    received_text = (tmp_path / "alpha" / "payload.json").read_text(encoding="ascii")
    assert json.loads(received_text) == payload


def test_should_keep_the_whole_prompt_budget_for_a_late_checkout_prompt_hook(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    all_seconds_left = _seconds_left_per_gate(
        tmp_path,
        monkeypatch,
        {"UserPromptSubmit": [_command_group("", "exit 0")]},
        {"UserPromptSubmit": [_command_group("", "exit 0")]},
        _user_prompt_submit_payload("hello"),
    )
    run_budget = nested_project_hooks.ALL_RUN_BUDGET_SECONDS_BY_EVENT["UserPromptSubmit"]
    assert sorted(all_seconds_left) == ["alpha", "beta"]
    assert all_seconds_left["beta"] > run_budget * 0.9


def test_should_keep_the_whole_budget_for_a_late_gate_beside_a_started_gate(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    all_seconds_left = _seconds_left_per_gate(
        tmp_path,
        monkeypatch,
        {"PreToolUse": [_command_group("Bash", "exit 0")]},
        {"PreToolUse": [_command_group("Bash", "exit 0")]},
        _pre_tool_use_payload("Bash"),
    )
    run_budget = nested_project_hooks.ALL_RUN_BUDGET_SECONDS_BY_EVENT["PreToolUse"]
    assert all_seconds_left["beta"] > run_budget * 0.9


def test_should_run_start_hooks_once_when_a_prompt_arrives_during_startup(
    tmp_path: pathlib.Path,
) -> None:
    session_directory = tmp_path / "session"
    home_directory = tmp_path / "home"
    record_path = tmp_path / "record.txt"
    start_command = f'echo start >> "{record_path}"; sleep 3; echo end >> "{record_path}"'
    _make_checkout(
        session_directory, "alpha", {"SessionStart": [_command_group("startup", start_command)]}
    )
    startup_thread = threading.Thread(
        target=_start_session, args=(session_directory, home_directory, "session-overlap")
    )
    startup_thread.start()
    deadline = time.monotonic() + 30
    while not record_path.exists() and time.monotonic() < deadline:
        time.sleep(0.05)

    prompt_event = _run_hook_with_home(
        session_directory,
        {**_user_prompt_submit_payload("hi"), "session_id": "session-overlap"},
        home_directory,
    )
    startup_thread.join()

    assert record_path.read_text(encoding="utf-8").splitlines() == ["start", "end"]
    assert "attached after SessionStart" not in prompt_event.stdout


def test_should_leave_a_checkout_to_the_event_that_claimed_it_before_startup(
    tmp_path: pathlib.Path,
) -> None:
    session_directory = tmp_path / "session"
    home_directory = tmp_path / "home"
    record_path = tmp_path / "record.txt"
    _make_checkout(
        session_directory,
        "alpha",
        {"SessionStart": [_command_group("startup", f'echo ran >> "{record_path}"')]},
    )
    _run_hook_with_home(session_directory, _tool_payload("session-early"), home_directory)

    _start_session(session_directory, home_directory, "session-early")

    assert record_path.read_text(encoding="utf-8").splitlines() == ["ran"]


def test_should_catch_up_a_checkout_whose_start_hook_startup_cut_off(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_directory = tmp_path / "session"
    home_directory = tmp_path / "home"
    record_path = tmp_path / "record.txt"
    _make_checkout(
        session_directory,
        "alpha",
        {"SessionStart": [_command_group("startup", f'echo ran >> "{record_path}"')]},
    )
    monkeypatch.setenv("HOME", str(home_directory))
    monkeypatch.setenv("USERPROFILE", str(home_directory))
    monkeypatch.setattr(nested_project_hooks, "run_nested_hook", lambda *_: None)
    nested_project_hooks.forward_nested_hooks(
        session_directory,
        json.dumps({**_session_start_payload(), "session_id": "session-released"}),
    )

    _run_hook_with_home(session_directory, _tool_payload("session-released"), home_directory)

    assert record_path.read_text(encoding="utf-8").splitlines() == ["ran"]


def test_should_not_take_over_a_checkout_that_waits_its_turn_at_startup(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_directory = tmp_path / "session"
    _make_checkout(
        session_directory, "alpha", {"SessionStart": [_timed_command_group("", "true", 1200)]}
    )
    beta_checkout = _make_checkout(
        session_directory,
        "beta",
        {"SessionStart": [_timed_command_group("", "true", 1)]},
    )
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    payload = _tool_payload("session-turn")
    nested_project_hooks_catch_up.claim_startup_checkouts(payload, [beta_checkout])
    state_directory = nested_project_hooks_catch_up.session_state_directory("session-turn")
    old_time = time.time() - 600
    os.utime(state_directory / "beta.claimed", (old_time, old_time))
    all_spawned: list[str] = []
    monkeypatch.setattr(
        nested_project_hooks_catch_up,
        "_spawn_runner",
        lambda _directory, _session_id, checkout: all_spawned.append(checkout.name),
    )

    nested_project_hooks_catch_up.start_late_checkouts(
        session_directory, payload, wait_seconds=0
    )

    assert "beta" not in all_spawned


def test_should_release_claim_when_catch_up_runner_fails_to_spawn(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_directory = tmp_path / "session"
    home_directory = tmp_path / "home"
    record_path = tmp_path / "record.txt"
    _start_session(session_directory, home_directory, "session-spawn-fail")
    _make_checkout(
        session_directory,
        "beta",
        {
            "SessionStart": [_command_group("", f'echo ran >> "{record_path}"')],
            "PreToolUse": [_command_group("Bash", "exit 0")],
        },
    )
    monkeypatch.setenv("HOME", str(home_directory))
    monkeypatch.setenv("USERPROFILE", str(home_directory))
    original_popen = nested_project_hooks_catch_up.subprocess.Popen

    def fail_spawn(*_all_args: object, **_all_kwargs: object) -> object:
        raise OSError("cannot spawn runner")

    monkeypatch.setattr(nested_project_hooks_catch_up.subprocess, "Popen", fail_spawn)
    monkeypatch.setattr(nested_project_hooks_catch_up, "CATCH_UP_WAIT_SECONDS", 0.5)
    payload_text = json.dumps(_tool_payload("session-spawn-fail"))
    state_directory = nested_project_hooks_catch_up.session_state_directory("session-spawn-fail")

    first_verdict = nested_project_hooks.forward_nested_hooks(session_directory, payload_text)

    assert first_verdict.exit_code == BLOCKING_EXIT_CODE
    assert not (state_directory / "beta.claimed").exists()

    monkeypatch.setattr(nested_project_hooks_catch_up.subprocess, "Popen", original_popen)
    monkeypatch.setattr(nested_project_hooks_catch_up, "CATCH_UP_WAIT_SECONDS", 10.0)
    second_verdict = nested_project_hooks.forward_nested_hooks(session_directory, payload_text)

    assert second_verdict.exit_code == 0
    assert (state_directory / "beta.done").exists()
    assert record_path.read_text(encoding="utf-8").splitlines() == ["ran"]


def test_should_finish_late_catch_up_when_start_hook_prints_invalid_utf8(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_directory = tmp_path / "session"
    home_directory = tmp_path / "home"
    _start_session(session_directory, home_directory, "session-invalid-utf8")
    invalid_utf8_command = (
        f'"{sys.executable}" -c "import sys; sys.stdout.buffer.write(b\'\\xff\\xfe beta ready\\n\')"'
    )
    _make_checkout(
        session_directory,
        "beta",
        {
            "SessionStart": [_command_group("", invalid_utf8_command)],
            "PreToolUse": [_command_group("Bash", "exit 0")],
        },
    )
    monkeypatch.setenv("HOME", str(home_directory))
    monkeypatch.setenv("USERPROFILE", str(home_directory))
    monkeypatch.setattr(nested_project_hooks_catch_up, "CATCH_UP_WAIT_SECONDS", 5.0)
    payload_text = json.dumps(_tool_payload("session-invalid-utf8"))
    state_directory = nested_project_hooks_catch_up.session_state_directory("session-invalid-utf8")

    verdict = nested_project_hooks.forward_nested_hooks(session_directory, payload_text)

    assert verdict.exit_code == 0
    assert (state_directory / "beta.done").exists()
    context_text = json.loads(verdict.stdout_text)["hookSpecificOutput"]["additionalContext"]
    assert "beta ready" in context_text
