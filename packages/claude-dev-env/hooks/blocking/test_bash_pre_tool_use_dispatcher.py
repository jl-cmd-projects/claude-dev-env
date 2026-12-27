"""Golden-differential and unit tests for the Bash/PowerShell PreToolUse dispatcher.

The golden-differential tests run a payload through every applicable hook as its
own subprocess (the standalone path), compute the precedence decision the chain
produced, then run the dispatcher on the same payload and assert an equal
decision. The unit tests pin the deny>ask>allow precedence, the es_exe
updatedInput passthrough, and the fail-open posture on a crashed hook.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_HOOKS_DIR = str(Path(__file__).resolve().parent.parent)
_BLOCKING_DIR = Path(__file__).resolve().parent
if _HOOKS_DIR not in sys.path:
    sys.path.insert(0, _HOOKS_DIR)
_blocking_dir_text = str(_BLOCKING_DIR)
if _blocking_dir_text not in sys.path:
    sys.path.insert(0, _blocking_dir_text)

from bash_pre_tool_use_dispatcher import (  # noqa: E402
    BashDispatcherDecision,
    _emit_decision,
    aggregate_bash_hook_results,
    dispatch,
    select_applicable_entries,
)
from hooks_constants.bash_pre_tool_use_dispatcher_constants import (  # noqa: E402
    BASH_TOOL_NAME,
    POWERSHELL_TOOL_NAME,
    BashHostedHookEntry,
)
from hooks_constants.hosted_hook_runner import HostedHookRun  # noqa: E402

_HOOKS_ROOT = _BLOCKING_DIR.parent
_DISPATCHER_SCRIPT = str(_BLOCKING_DIR / "bash_pre_tool_use_dispatcher.py")


def _bash_payload(command: str) -> str:
    """Build a Bash tool payload JSON string carrying command."""
    return json.dumps({"tool_name": BASH_TOOL_NAME, "tool_input": {"command": command}})


def _decision_from_stdout(stdout_text: str) -> tuple[str, str]:
    """Parse a hook or dispatcher stdout into (permissionDecision, reason)."""
    stripped = stdout_text.strip()
    if not stripped:
        return "", ""
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        return "", ""
    hook_specific = parsed.get("hookSpecificOutput", {})
    if not isinstance(hook_specific, dict):
        return "", ""
    decision = hook_specific.get("permissionDecision", "")
    reason = hook_specific.get("permissionDecisionReason", "")
    decision_text = decision if isinstance(decision, str) else ""
    return decision_text, (reason if isinstance(reason, str) else "")


def _run_process(script_or_hook_path: str, payload_text: str) -> subprocess.CompletedProcess[str]:
    """Run a hook or the dispatcher as a subprocess with the current environment."""
    return subprocess.run(
        [sys.executable, script_or_hook_path],
        check=False,
        input=payload_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _expected_precedence(payload_text: str, tool_name: str) -> str:
    """Return the decision the standalone chain yields for payload by precedence."""
    all_decisions = []
    for each_entry in select_applicable_entries(tool_name):
        hook_path = str(_HOOKS_ROOT / each_entry.script_relative_path)
        decision, _reason = _decision_from_stdout(_run_process(hook_path, payload_text).stdout)
        all_decisions.append(decision)
    for each_winning in ("deny", "ask", "allow"):
        if each_winning in all_decisions:
            return each_winning
    return ""


def test_clean_command_yields_no_decision_matching_the_standalone_chain() -> None:
    """A benign command produces no decision from the chain and from the dispatcher."""
    payload_text = _bash_payload("echo hello world")
    expected_decision = _expected_precedence(payload_text, BASH_TOOL_NAME)
    dispatcher_decision, _reason = _decision_from_stdout(
        _run_process(_DISPATCHER_SCRIPT, payload_text).stdout
    )
    assert dispatcher_decision == expected_decision


def test_dispatcher_exits_zero_on_a_clean_command() -> None:
    """The dispatcher exits zero for a command no hook decides on."""
    completed = _run_process(_DISPATCHER_SCRIPT, _bash_payload("echo hi"))
    assert completed.returncode == 0


def _run(stdout: str) -> HostedHookRun:
    """Build a HostedHookRun carrying stdout with no crash."""
    return HostedHookRun(captured_stdout=stdout, did_crash=False)


def _decision_json(decision: str, reason: str) -> str:
    """Build a hook stdout string carrying one permission decision."""
    return json.dumps(
        {"hookSpecificOutput": {"permissionDecision": decision, "permissionDecisionReason": reason}}
    )


def test_deny_wins_over_ask_and_allow() -> None:
    """A deny from any hook overrides an ask and an allow from others."""
    all_runs = [
        _run(_decision_json("allow", "")),
        _run(_decision_json("ask", "please confirm")),
        _run(_decision_json("deny", "blocked hard")),
    ]
    aggregated = aggregate_bash_hook_results(all_runs)
    assert aggregated.decision == "deny"
    assert "blocked hard" in aggregated.reasons


def test_ask_wins_over_allow() -> None:
    """An ask overrides an allow when no hook denies."""
    all_runs = [_run(_decision_json("allow", "")), _run(_decision_json("ask", "confirm this"))]
    aggregated = aggregate_bash_hook_results(all_runs)
    assert aggregated.decision == "ask"
    assert "confirm this" in aggregated.reasons


def test_allow_with_updated_input_is_carried_through() -> None:
    """An allow carrying updatedInput surfaces that rewrite when no hook denies or asks."""
    rewritten = json.dumps(
        {
            "hookSpecificOutput": {
                "permissionDecision": "allow",
                "updatedInput": {"command": "es.exe rewritten"},
            }
        }
    )
    aggregated = aggregate_bash_hook_results([_run(rewritten)])
    assert aggregated.decision == "allow"
    assert aggregated.updated_input == {"command": "es.exe rewritten"}


def test_no_decision_when_every_hook_is_silent() -> None:
    """A chain where every hook emits nothing produces no dispatcher decision."""
    aggregated = aggregate_bash_hook_results([_run(""), _run("")])
    assert aggregated.decision == ""


def test_a_crashed_hook_contributes_no_decision() -> None:
    """A crashed hook fails open: its empty output adds no deny, ask, or allow."""
    crashed_run = HostedHookRun(captured_stdout="", did_crash=True)
    aggregated = aggregate_bash_hook_results([crashed_run])
    assert aggregated.decision == ""
    assert isinstance(aggregated, BashDispatcherDecision)


def test_deny_preserves_system_message_and_suppress_output() -> None:
    """A silent-deny shape carries systemMessage and suppressOutput through aggregation."""
    silent_deny = json.dumps(
        {
            "hookSpecificOutput": {
                "permissionDecision": "deny",
                "permissionDecisionReason": "GH-REDIRECT GATE: duplicate blocked",
            },
            "suppressOutput": True,
            "systemMessage": "[gh-gate] blocked redirected gh pr create",
        }
    )
    aggregated = aggregate_bash_hook_results([_run(silent_deny)])
    assert aggregated.decision == "deny"
    assert aggregated.should_suppress_output is True
    assert aggregated.all_system_messages == ["[gh-gate] blocked redirected gh pr create"]
    assert "GH-REDIRECT GATE" in aggregated.reasons[0]


def test_additional_context_is_collected_from_deciding_hooks() -> None:
    """additionalContext from hosted hooks is retained for the emitted payload."""
    deny_with_context = json.dumps(
        {
            "hookSpecificOutput": {
                "permissionDecision": "deny",
                "permissionDecisionReason": "blocked",
                "additionalContext": "see docs/runbook.md",
            }
        }
    )
    aggregated = aggregate_bash_hook_results([_run(deny_with_context)])
    assert aggregated.all_additional_context == ["see docs/runbook.md"]


def test_dispatcher_imports_standalone_with_only_blocking_on_the_path() -> None:
    """The dispatcher's bootstrap resolves hooks_constants without hooks/ on PYTHONPATH."""
    subprocess_environment = {**os.environ, "PYTHONPATH": str(_BLOCKING_DIR)}
    completed = subprocess.run(
        [sys.executable, "-c", "import bash_pre_tool_use_dispatcher; print('ok')"],
        check=False,
        capture_output=True,
        text=True,
        env=subprocess_environment,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "ok"


def test_emit_decision_re_emits_silent_deny_fields(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """_emit_decision writes systemMessage, suppressOutput, and additionalContext."""
    silent_deny = BashDispatcherDecision(
        decision="deny",
        reasons=["GH-REDIRECT GATE: duplicate blocked"],
        all_system_messages=["[gh-gate] blocked redirected gh pr create"],
        all_additional_context=["see docs/runbook.md"],
        should_suppress_output=True,
    )
    _emit_decision(silent_deny)
    captured = capsys.readouterr()
    emitted_payload = json.loads(captured.out.strip())
    hook_specific = emitted_payload["hookSpecificOutput"]
    assert hook_specific["permissionDecision"] == "deny"
    assert "GH-REDIRECT GATE" in hook_specific["permissionDecisionReason"]
    assert hook_specific["additionalContext"] == "see docs/runbook.md"
    assert emitted_payload["systemMessage"] == "[gh-gate] blocked redirected gh pr create"
    assert emitted_payload["suppressOutput"] is True


def test_emit_decision_sends_a_rewrite_through_the_permission_prompt(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A rewritten command reaches the harness with updatedInput and no permissionDecision."""
    rewrite = BashDispatcherDecision(
        decision="allow",
        updated_input={"command": "MSYS2_ARG_CONV_EXCL='*' git show HEAD:a.py"},
    )
    _emit_decision(rewrite)
    hook_specific = json.loads(capsys.readouterr().out.strip())["hookSpecificOutput"]
    assert "permissionDecision" not in hook_specific
    assert hook_specific["updatedInput"] == {
        "command": "MSYS2_ARG_CONV_EXCL='*' git show HEAD:a.py"
    }


def _enable_shell_guards(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Turn the shell-guards plugin on in a temp user settings file."""
    user_directory = tmp_path / "user-config"
    user_directory.mkdir()
    (user_directory / "settings.json").write_text(
        json.dumps({"enabledPlugins": {"shell-guards@mods-marketplace": True}}), encoding="utf-8"
    )
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(user_directory))
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))


def test_should_drop_the_gates_the_shell_guards_mod_holds_while_it_is_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable_shell_guards(tmp_path, monkeypatch)
    all_script_paths = [each_entry.script_relative_path for each_entry in select_applicable_entries(BASH_TOOL_NAME)]
    assert all_script_paths == [
        "blocking/secret_input_gate.py",
        "blocking/msys_rev_path_rewriter.py",
        "session/npx_pele_guidance.py",
        "advisory/pieces_per_level_note.py",
        "blocking/pr_babysit_model_gate.py",
        "blocking/gh_api_budget_gate.py",
        "blocking/cloud_graphql_gate.py",
        "blocking/python_windows_invocation_gate.py",
        "blocking/transcript_root_search_gate.py",
        "blocking/cleanup_push_command_gate.py",
        "blocking/pr_lifecycle_skill_gate.py",
        "blocking/merge_review_gate.py",
        "blocking/resolve_thread_reply_gate.py",
        "blocking/pull_request_judge.py",
        "advisory/owning_pull_request_note.py",
    ]


def test_should_pass_a_headless_claude_command_while_the_shell_guards_mod_is_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable_shell_guards(tmp_path, monkeypatch)
    completed = subprocess.run(
        [sys.executable, _DISPATCHER_SCRIPT],
        check=False,
        input=_bash_payload("claude -p 'say hello'"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ},
    )
    assert _decision_from_stdout(completed.stdout) == ("", "")


def test_should_pass_a_headless_claude_command_while_no_mod_is_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    completed = _run_process(_DISPATCHER_SCRIPT, _bash_payload("claude -p 'say hello'"))
    assert _decision_from_stdout(completed.stdout) == ("", "")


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
    dispatcher_module = sys.modules[dispatch.__module__]
    probe_entry = dispatcher_module.BashHostedHookEntry(
        script_relative_path=_write_exit_probe(tmp_path, child_exit_code),
        applicable_tool_names=frozenset({BASH_TOOL_NAME}),
    )
    monkeypatch.setattr(dispatcher_module, "ALL_BASH_HOSTED_HOOK_ENTRIES", (probe_entry,))
    monkeypatch.setattr(sys, "stdin", io.StringIO(_bash_payload("echo one")))

    with pytest.raises(SystemExit) as raised_exit:
        dispatcher_module.main()

    assert (raised_exit.value.code or 0) == expected_exit_code
    assert "probe child says stop" in capsys.readouterr().err


def test_should_stop_the_chain_at_the_first_hosted_hook_that_exits_two(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dispatcher_module = sys.modules[dispatch.__module__]
    later_marker = tmp_path / "later_hook_ran.txt"
    later_probe = tmp_path / "later_probe.py"
    later_probe.write_text(
        f"from pathlib import Path\nPath({str(later_marker)!r}).write_text('ran')\n",
        encoding="utf-8",
    )
    all_entries = tuple(
        dispatcher_module.BashHostedHookEntry(
            script_relative_path=each_path, applicable_tool_names=frozenset({BASH_TOOL_NAME})
        )
        for each_path in (_write_exit_probe(tmp_path, 2), str(later_probe))
    )
    monkeypatch.setattr(dispatcher_module, "ALL_BASH_HOSTED_HOOK_ENTRIES", all_entries)

    exit_code = dispatch(_bash_payload("echo one"), BASH_TOOL_NAME)

    assert exit_code == 2
    assert not later_marker.exists()


FAULT_SYSTEM_MESSAGE = "transcript_root_search_gate.py hit a fault and did not check this call"


def test_a_system_message_with_no_decision_is_kept() -> None:
    """A hosted gate fault prints a systemMessage alone, and aggregation keeps it."""
    fault_run = HostedHookRun(
        captured_stdout=json.dumps({"systemMessage": FAULT_SYSTEM_MESSAGE}) + "\n", did_crash=False
    )
    aggregated = aggregate_bash_hook_results([_run(""), fault_run])
    assert aggregated.decision == ""
    assert aggregated.all_system_messages == [FAULT_SYSTEM_MESSAGE]


def test_dispatch_prints_a_system_message_alone_when_no_hook_decides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The dispatcher passes a fault message to the user with no permissionDecision."""
    fault_hook = tmp_path / "fault_hook.py"
    fault_hook.write_text(
        "import json\nprint(json.dumps({'systemMessage': " + repr(FAULT_SYSTEM_MESSAGE) + "}))\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "bash_pre_tool_use_dispatcher.select_applicable_entries",
        lambda tool_name: [
            BashHostedHookEntry(
                script_relative_path=str(fault_hook), applicable_tool_names=frozenset({BASH_TOOL_NAME})
            )
        ],
    )
    dispatch(_bash_payload("ls"), BASH_TOOL_NAME)
    all_lines = capsys.readouterr().out.splitlines()
    assert [json.loads(each_line) for each_line in all_lines] == [{"systemMessage": FAULT_SYSTEM_MESSAGE}]


ADVISORY_NOTE = "Run the installed Pele copy instead of npx"


def test_dispatch_prints_an_advisory_note_when_no_hook_decides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An advisory hook's additionalContext reaches the agent with no permissionDecision."""
    note_hook = tmp_path / "note_hook.py"
    note_hook.write_text(
        "import json\nprint(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', "
        "'additionalContext': " + repr(ADVISORY_NOTE) + "}}))\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "bash_pre_tool_use_dispatcher.select_applicable_entries",
        lambda tool_name: [
            BashHostedHookEntry(
                script_relative_path=str(note_hook), applicable_tool_names=frozenset({BASH_TOOL_NAME})
            )
        ],
    )
    dispatch(_bash_payload("npx pele --help"), BASH_TOOL_NAME)
    all_lines = capsys.readouterr().out.splitlines()
    assert [json.loads(each_line) for each_line in all_lines] == [
        {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": ADVISORY_NOTE}}
    ]


WATCH_THEN_COMMIT_COMMAND = 'gh run watch 1 && git commit -m "fix: add the gate, fix the tray, drop the smear"'


def test_dispatch_should_keep_the_pieces_note_beside_an_earlier_gate_deny(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The note hooks run before every gate, so a deny that stops the chain still carries their note."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("PIECES_NOTE_TEST_DEADLINE_SECONDS", "15")
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)
    dispatch(_bash_payload(WATCH_THEN_COMMIT_COMMAND), BASH_TOOL_NAME)
    hook_specific_output = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
    assert hook_specific_output["permissionDecision"] == "deny"
    assert "gh run watch" in hook_specific_output["permissionDecisionReason"]
    assert "add the gate" in hook_specific_output["additionalContext"]


def test_dispatch_prints_nothing_when_every_hook_is_silent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A chain with no decision and no message stays silent."""
    silent_hook = tmp_path / "silent_hook.py"
    silent_hook.write_text("", encoding="utf-8")
    monkeypatch.setattr(
        "bash_pre_tool_use_dispatcher.select_applicable_entries",
        lambda tool_name: [
            BashHostedHookEntry(
                script_relative_path=str(silent_hook), applicable_tool_names=frozenset({BASH_TOOL_NAME})
            )
        ],
    )
    dispatch(_bash_payload("ls"), BASH_TOOL_NAME)
    assert capsys.readouterr().out == ""
