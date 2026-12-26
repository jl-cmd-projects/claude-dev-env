"""Tests for the Bash and PowerShell dispatcher hosted-hook roster."""

from pathlib import Path
from runpy import run_path

ALL_CONSTANT_BINDINGS = run_path(
    str(Path(__file__).with_name("bash_pre_tool_use_dispatcher_constants.py"))
)
ALL_BASH_HOSTED_HOOK_ENTRIES = ALL_CONSTANT_BINDINGS["ALL_BASH_HOSTED_HOOK_ENTRIES"]
ALL_BASH_ONLY_TOOL_NAMES = ALL_CONSTANT_BINDINGS["ALL_BASH_ONLY_TOOL_NAMES"]
ALL_BASH_AND_POWERSHELL_TOOL_NAMES = ALL_CONSTANT_BINDINGS["ALL_BASH_AND_POWERSHELL_TOOL_NAMES"]
BashHostedHookEntry = ALL_CONSTANT_BINDINGS["BashHostedHookEntry"]


def test_roster_checks_writes_before_the_notes_and_runs_the_resolve_gate_last() -> None:
    assert ALL_BASH_HOSTED_HOOK_ENTRIES == (
        BashHostedHookEntry(
            script_relative_path="blocking/secret_input_gate.py",
            applicable_tool_names=ALL_BASH_AND_POWERSHELL_TOOL_NAMES | frozenset({"exec_command", "shell_command"}),
        ),
        BashHostedHookEntry(
            script_relative_path="blocking/msys_rev_path_rewriter.py",
            applicable_tool_names=ALL_BASH_ONLY_TOOL_NAMES,
        ),
        BashHostedHookEntry(
            script_relative_path="session/npx_pele_guidance.py",
            applicable_tool_names=ALL_BASH_AND_POWERSHELL_TOOL_NAMES,
        ),
        BashHostedHookEntry(
            script_relative_path="advisory/pieces_per_level_note.py",
            applicable_tool_names=ALL_BASH_AND_POWERSHELL_TOOL_NAMES,
        ),
        BashHostedHookEntry(
            script_relative_path="blocking/gh_global_account_switch_gate.py",
            applicable_tool_names=ALL_BASH_AND_POWERSHELL_TOOL_NAMES,
            replaced_by_plugin_name="shell-guards",
        ),
        BashHostedHookEntry(
            script_relative_path="blocking/pr_babysit_model_gate.py",
            applicable_tool_names=ALL_BASH_AND_POWERSHELL_TOOL_NAMES | frozenset({"exec_command", "shell_command"}),
        ),
        BashHostedHookEntry(
            script_relative_path="blocking/gh_api_budget_gate.py",
            applicable_tool_names=ALL_BASH_AND_POWERSHELL_TOOL_NAMES,
        ),
        BashHostedHookEntry(
            script_relative_path="blocking/cloud_graphql_gate.py",
            applicable_tool_names=ALL_BASH_AND_POWERSHELL_TOOL_NAMES,
        ),
        BashHostedHookEntry(
            script_relative_path="blocking/python_windows_invocation_gate.py",
            applicable_tool_names=ALL_BASH_AND_POWERSHELL_TOOL_NAMES,
        ),
        BashHostedHookEntry(
            script_relative_path="blocking/transcript_root_search_gate.py",
            applicable_tool_names=ALL_BASH_AND_POWERSHELL_TOOL_NAMES,
        ),
        BashHostedHookEntry(
            script_relative_path="blocking/cleanup_push_command_gate.py",
            applicable_tool_names=ALL_BASH_AND_POWERSHELL_TOOL_NAMES | frozenset({"exec_command", "shell_command"}),
        ),
        BashHostedHookEntry(
            script_relative_path="blocking/pr_lifecycle_skill_gate.py",
            applicable_tool_names=ALL_BASH_AND_POWERSHELL_TOOL_NAMES,
        ),
        BashHostedHookEntry(
            script_relative_path="blocking/merge_review_gate.py",
            applicable_tool_names=ALL_BASH_AND_POWERSHELL_TOOL_NAMES,
        ),
        BashHostedHookEntry(
            script_relative_path="blocking/resolve_thread_reply_gate.py",
            applicable_tool_names=ALL_BASH_AND_POWERSHELL_TOOL_NAMES,
        ),
        BashHostedHookEntry(
            script_relative_path="blocking/pull_request_judge.py",
            applicable_tool_names=ALL_BASH_AND_POWERSHELL_TOOL_NAMES,
        ),
        BashHostedHookEntry(
            script_relative_path="advisory/owning_pull_request_note.py",
            applicable_tool_names=ALL_BASH_AND_POWERSHELL_TOOL_NAMES,
        ),
    )
