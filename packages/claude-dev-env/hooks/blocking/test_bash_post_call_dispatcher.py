"""Behavior tests for the Bash PostToolUse dispatcher.

One interpreter start runs every hosted PostToolUse hook a Bash call fires.
The unit tests pin selection and call order with a fake
runner; the end-to-end test checks that an ordinary Bash call stays silent.
``hooks/conftest.py`` already puts the hooks and blocking directories on
sys.path for test collection, so this file needs no bootstrap of its own.
"""

import io
import json
import sys
from pathlib import Path

import pytest

from bash_post_call_dispatcher import (
    additional_context_from_hook_output,
    block_reason_from_hook_output,
    dispatch,
    main,
    select_applicable_entries,
)
from hooks_constants.bash_pre_tool_use_dispatcher_constants import (
    BASH_TOOL_NAME,
    BashHostedHookEntry,
)
from hooks_constants.hosted_hook_runner import HostedHookRun

_ALL_EXPECTED_ROSTER_PATHS = [
    "advisory/pr_done_reminder.py",
    "advisory/owned_pr_review_loop.py",
    "blocking/verify_before_acting.py",
    "advisory/cleanup_label.py",
]
_BLOCK_REASON = "Bash ran after reasoning that hedged"


def test_select_applicable_entries_returns_the_hosted_hooks_for_bash() -> None:
    all_entries = select_applicable_entries(BASH_TOOL_NAME)
    all_script_paths = [each_entry.script_relative_path for each_entry in all_entries]
    assert all_script_paths == _ALL_EXPECTED_ROSTER_PATHS


def test_select_applicable_entries_returns_none_for_a_write_tool() -> None:
    assert select_applicable_entries("Write") == []


def test_dispatch_runs_every_hosted_hook_in_roster_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    all_call_paths: list[str] = []

    def _fake_run_hook(script_path: str, payload_text: str) -> HostedHookRun:
        del payload_text
        all_call_paths.append(Path(script_path).name)
        return HostedHookRun(captured_stdout="", did_crash=False)

    monkeypatch.setattr("bash_post_call_dispatcher.run_hook_capturing_output", _fake_run_hook)

    dispatch('{"tool_name": "Bash"}', BASH_TOOL_NAME)

    assert all_call_paths == [Path(each_path).name for each_path in _ALL_EXPECTED_ROSTER_PATHS]


def test_dispatch_forwards_hosted_hook_additional_context_as_one_payload(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    context_by_hook = {
        "pr_done_reminder.py": json.dumps(
            {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "PR #42"}}
        ),
    }

    def _fake_run_hook(script_path: str, payload_text: str) -> HostedHookRun:
        del payload_text
        return HostedHookRun(
            captured_stdout=context_by_hook.get(Path(script_path).name, ""), did_crash=False
        )

    monkeypatch.setattr("bash_post_call_dispatcher.run_hook_capturing_output", _fake_run_hook)

    dispatch('{"tool_name": "Bash"}', BASH_TOOL_NAME)

    emitted = json.loads(capsys.readouterr().out)
    assert emitted == {
        "hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "PR #42"}
    }
    assert "decision" not in emitted


def test_dispatch_forwards_a_hosted_hook_block_with_the_other_hooks_context(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    output_by_hook = {
        "pr_done_reminder.py": json.dumps(
            {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "PR #42"}}
        ),
        "verify_before_acting.py": json.dumps(
            {
                "decision": "block",
                "reason": _BLOCK_REASON,
                "hookSpecificOutput": {"hookEventName": "PostToolUse"},
            }
        ),
    }

    def _fake_run_hook(script_path: str, payload_text: str) -> HostedHookRun:
        del payload_text
        return HostedHookRun(
            captured_stdout=output_by_hook.get(Path(script_path).name, ""), did_crash=False
        )

    monkeypatch.setattr("bash_post_call_dispatcher.run_hook_capturing_output", _fake_run_hook)

    dispatch('{"tool_name": "Bash"}', BASH_TOOL_NAME)

    assert json.loads(capsys.readouterr().out) == {
        "decision": "block",
        "reason": _BLOCK_REASON,
        "hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "PR #42"},
    }


@pytest.mark.parametrize(
    ("captured_stdout", "expected_reason"),
    [
        (json.dumps({"decision": "block", "reason": _BLOCK_REASON}), _BLOCK_REASON),
        ('{"decision": "block"}', ""),
        ('{"decision": "approve", "reason": "fine"}', None),
        ("", None),
        ("not json", None),
        ("[]", None),
    ],
)
def test_block_reason_from_hook_output_reads_only_a_block_decision(
    captured_stdout: str, expected_reason: str | None
) -> None:
    assert block_reason_from_hook_output(captured_stdout) == expected_reason


def test_dispatch_writes_nothing_when_no_hosted_hook_printed_context(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def _fake_run_hook(script_path: str, payload_text: str) -> HostedHookRun:
        del script_path, payload_text
        return HostedHookRun(captured_stdout="", did_crash=False)

    monkeypatch.setattr("bash_post_call_dispatcher.run_hook_capturing_output", _fake_run_hook)

    dispatch('{"tool_name": "Bash"}', BASH_TOOL_NAME)

    assert capsys.readouterr().out == ""


def test_additional_context_from_hook_output_reads_context_under_hook_specific_output() -> None:
    captured_stdout = json.dumps(
        {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "PR #7"}}
    )
    assert additional_context_from_hook_output(captured_stdout) == "PR #7"


@pytest.mark.parametrize(
    "captured_stdout",
    [
        "",
        "   ",
        "not json",
        "[]",
        '{"decision": "block"}',
        '{"hookSpecificOutput": {}}',
        '{"additionalContext": "PR #7"}',
    ],
)
def test_additional_context_from_hook_output_ignores_non_context_output(
    captured_stdout: str,
) -> None:
    assert additional_context_from_hook_output(captured_stdout) is None


def test_main_exits_zero_and_writes_nothing_to_stdout(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = json.dumps({"tool_name": "Write", "tool_input": {}})
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload))

    with pytest.raises(SystemExit) as raised_exit:
        main()

    assert int(raised_exit.value.code or 0) == 0
    assert capsys.readouterr().out == ""


def test_end_to_end_hosted_hooks_leave_an_ordinary_call_silent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = json.dumps(
        {
            "cwd": str(tmp_path),
            "tool_name": "Bash",
            "tool_input": {"command": "git status"},
            "tool_response": {"stdout": "clean", "stderr": ""},
        }
    )

    dispatch(payload, BASH_TOOL_NAME)

    assert capsys.readouterr().out == ""


_EXIT_PROBE_SOURCE = "import sys\nsys.stderr.write('probe child says stop\\n')\nsys.exit({exit_code})\n"


def _write_exit_probe(tmp_path: Path, exit_code: int) -> str:
    probe_path = tmp_path / f"exit_{exit_code}_probe.py"
    probe_path.write_text(_EXIT_PROBE_SOURCE.format(exit_code=exit_code), encoding="utf-8")
    return str(probe_path)


@pytest.mark.parametrize(("child_exit_code", "expected_exit_code"), [(2, 2), (1, 0), (0, 0)])
def test_should_pass_a_hosted_hook_exit_two_to_the_host_with_its_stderr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    child_exit_code: int,
    expected_exit_code: int,
) -> None:
    dispatcher_module = sys.modules[main.__module__]
    probe_entry = BashHostedHookEntry(
        script_relative_path=_write_exit_probe(tmp_path, child_exit_code),
        applicable_tool_names=frozenset({BASH_TOOL_NAME}),
    )
    monkeypatch.setattr(dispatcher_module, "ALL_BASH_POST_TOOL_USE_HOSTED_HOOK_ENTRIES", (probe_entry,))
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"tool_name": BASH_TOOL_NAME})))

    with pytest.raises(SystemExit) as raised_exit:
        main()

    assert (raised_exit.value.code or 0) == expected_exit_code
    assert "probe child says stop" in capsys.readouterr().err
