"""Tests for what the Bash and PowerShell PreToolUse chain costs to run.

A Bash tool call starts one interpreter, the dispatcher's own. Each roster
entry then runs in that process through runpy, so the roster's exact content is
the chain's cost after that single start. The roster holds the MSYS rewriter,
the npx pele and pieces-per-level notes, the
gh global account gate, the gh API budget gate, the cloud GraphQL gate, the
Python Windows invocation gate, the transcript root search gate, the pull
request lifecycle gate, the merge review gate, and the resolve thread gate;
any other hook added here fails this test.
"""

import sys
from pathlib import Path

_HOOKS_ROOT = Path(__file__).resolve().parent.parent
if str(_HOOKS_ROOT) not in sys.path:
    sys.path.insert(0, str(_HOOKS_ROOT))

from hooks_constants.bash_pre_tool_use_dispatcher_constants import (
    ALL_BASH_AND_POWERSHELL_TOOL_NAMES,
    ALL_BASH_HOSTED_HOOK_ENTRIES,
    ALL_BASH_ONLY_TOOL_NAMES,
    BashHostedHookEntry,
)


def test_bash_roster_starts_only_the_secret_gate_the_rewriter_the_two_note_hooks_and_the_ten_gates() -> None:
    assert ALL_BASH_HOSTED_HOOK_ENTRIES == (
        BashHostedHookEntry(
            script_relative_path="blocking/secret_input_gate.py",
            applicable_tool_names=ALL_BASH_AND_POWERSHELL_TOOL_NAMES
            | frozenset({"exec_command", "shell_command"}),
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
