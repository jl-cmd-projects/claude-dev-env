#!/usr/bin/env python3
"""SessionStart, UserPromptSubmit, and PreToolUse hook: run nested checkout hooks.

Claude Code reads project hooks from ``<project>/.claude/settings.json`` of the
directory a session starts in. A cloud session that holds several repository
checkouts starts in their parent directory, which has no settings of its own,
and ``--add-dir`` loads no hooks from the checkouts. Their start hooks, prompt
hooks, and tool guards then never run. This hook runs them::

    session directory (no .git, no .claude/settings.json)
    |-- checkout-a/.claude/settings.json   hooks run with CLAUDE_PROJECT_DIR=checkout-a
    `-- checkout-b/.claude/settings.json   hooks run with CLAUDE_PROJECT_DIR=checkout-b

Each child hook receives the same stdin payload, runs inside its checkout, and
keeps its own matcher and timeout. A child ``exit 2`` blocks the tool call and a
child ``deny``, else a child ``ask``, passes through, a ``deny`` carrying every
refusing child's reason; a child ``allow`` is dropped,
so no child widens permissions for the session. The ``additionalContext`` of
every child, at SessionStart, UserPromptSubmit, and PreToolUse, joins into one
``additionalContext``.

All children of one event share a run budget 2 seconds under that event's
registration: 118 seconds at PreToolUse and UserPromptSubmit, 1798 at
SessionStart. Tool and prompt children run at the same time, as Claude Code
runs a project's own hooks, and start hooks run in turn.
A child gets the smaller of its own timeout and the time left,
and a child with no time left does not start. Each child that does not start
or is stopped writes one line to stderr and adds nothing, so a spent budget
never denies a call by itself.

When the session directory holds its own settings, Claude Code already runs
those hooks. A local session rooted in a checkout forwards nothing. A cloud
session (``CLAUDE_CODE_REMOTE=true``) rooted in a checkout forwards the sibling
checkouts beside it, which a thread attaches with add_repo after it starts.
A checkout that appears after SessionStart runs its start hooks once, before
the first later event's own hooks, as ``nested_project_hooks_catch_up`` shows.
A tool call that one of its gates would check while its start hooks still run
exits 2 with a note to retry, so no gate runs before its checkout's setup.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Iterable
from contextvars import copy_context
from dataclasses import dataclass
from pathlib import Path

_hooks_dir = str(Path(__file__).resolve().parent.parent)
if _hooks_dir not in sys.path:
    sys.path.insert(0, _hooks_dir)

from hooks_constants.nested_project_hooks_constants import (
    ADDITIONAL_CONTEXT_KEY,
    ALL_FORWARDED_PERMISSION_DECISIONS,
    BLOCKING_EXIT_CODE,
    CONTEXT_SECTION_SEPARATOR,
    DENY_PERMISSION_DECISION,
    HOOK_EVENT_NAME_KEY,
    ALL_MATCH_TARGET_KEYS_BY_EVENT,
    PRE_TOOL_USE_EVENT,
    PROJECT_DIRECTORY_ENVIRONMENT_VARIABLE,
    ALL_RUN_BUDGET_SECONDS_BY_EVENT,
    CUT_OFF_CHILD_LINE_TEMPLATE,
    NOT_STARTED_OUTCOME,
    STOPPED_OUTCOME_TEMPLATE,
    SESSION_START_EVENT,
    SHELL_COMMAND_FLAG,
    ALL_SHELL_PROGRAM_NAMES,
)
from hooks_constants.hook_specific_output_keys import (
    HOOK_EVENT_NAME_KEY as HOOK_EVENT_NAME_OUTPUT_KEY,
    HOOK_SPECIFIC_OUTPUT_KEY,
    PERMISSION_DECISION_KEY,
    PERMISSION_DECISION_REASON_KEY,
)
from hooks_constants.cloud_session import is_cloud_session
from hooks_constants.hook_time_budget import call_timeout, time_budget
from hooks_constants.subprocess_window import hidden_window_creation_flags
from hooks_constants.nested_project_hooks_constants import (
    CATCH_UP_ARGUMENT_COUNT,
    CATCH_UP_FLAG,
    CATCH_UP_SESSION_START_SOURCE,
    CHECKOUT_NAME_SEPARATOR,
    LATE_GATE_BUDGET_SHARE,
    DEFERRED_CALL_TEMPLATE,
    GATE_CUT_OFF_CALL_TEMPLATE,
)
from lifecycle.nested_project_hooks_catch_up import (
    claim_startup_checkouts,
    hook_output_context,
    is_late_attached,
    is_started,
    json_additional_context,
    mark_reported,
    mark_started,
    release_unfinished_startup_claims,
    run_catch_up,
    start_late_checkouts,
)
from lifecycle.nested_project_hooks_discovery import (
    NestedHook,
    collect_nested_hooks,
    find_nested_projects,
)


@dataclass(frozen=True)
class HookVerdict:
    """What this hook hands back to Claude Code."""

    exit_code: int
    stdout_text: str
    stderr_text: str


def _shell_program() -> str | None:
    for each_name in ALL_SHELL_PROGRAM_NAMES:
        found_path = shutil.which(each_name)
        if found_path:
            return found_path
    return None


def _hook_environment(
    project_directory: Path, all_extra_variables: dict[str, str] | None = None
) -> dict[str, str]:
    return {
        **os.environ,
        **(all_extra_variables or {}),
        PROJECT_DIRECTORY_ENVIRONMENT_VARIABLE: str(project_directory),
    }


def run_nested_hook(
    nested_hook: NestedHook,
    payload_text: str,
    all_extra_variables: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str] | None:
    """Run one nested hook the way Claude Code would run it in its own checkout.

    Args:
        nested_hook: The hook to run.
        payload_text: The stdin payload Claude Code handed this hook.
        all_extra_variables: Variables to set for this run on top of the
            session's own.

    Returns:
        The completed process, or None when no shell exists, the command
        cannot start, it outlives its timeout, or the run budget is spent.
    """
    shell_program = _shell_program()
    if shell_program is None:
        return None
    timeout_seconds = call_timeout(nested_hook.timeout_seconds)
    if timeout_seconds is None:
        _write_cut_off_line(nested_hook, NOT_STARTED_OUTCOME)
        return None
    try:
        completed_process = subprocess.run(
            [shell_program, SHELL_COMMAND_FLAG, nested_hook.command],
            input=payload_text.encode("utf-8", errors="replace"),
            capture_output=True,
            cwd=nested_hook.project_directory,
            env=_hook_environment(nested_hook.project_directory, all_extra_variables),
            timeout=timeout_seconds,
            check=False,
            creationflags=hidden_window_creation_flags(),
        )
    except subprocess.TimeoutExpired:
        _write_cut_off_line(nested_hook, STOPPED_OUTCOME_TEMPLATE.format(seconds=timeout_seconds))
        return None
    except OSError:
        return None
    return subprocess.CompletedProcess(
        completed_process.args,
        completed_process.returncode,
        _system_text(completed_process.stdout),
        _system_text(completed_process.stderr),
    )


def _system_text(output: bytes) -> str:
    return io.TextIOWrapper(io.BytesIO(output), errors="replace").read()


def _write_cut_off_line(nested_hook: NestedHook, outcome: str) -> None:
    sys.stderr.write(
        CUT_OFF_CHILD_LINE_TEMPLATE.format(
            checkout=nested_hook.project_directory.name,
            command=nested_hook.command,
            outcome=outcome,
        )
    )


def _parsed_hook_output(stdout_text: str) -> dict[str, object] | None:
    try:
        parsed_output = json.loads(stdout_text)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed_output, dict):
        return None
    return parsed_output


def _permission_decision(all_output_fields: dict[str, object]) -> object:
    specific_output = all_output_fields.get(HOOK_SPECIFIC_OUTPUT_KEY)
    if not isinstance(specific_output, dict):
        return None
    return specific_output.get(PERMISSION_DECISION_KEY)


def _deny_reason(all_output_fields: dict[str, object]) -> str:
    if _permission_decision(all_output_fields) != DENY_PERMISSION_DECISION:
        return ""
    specific_output = all_output_fields.get(HOOK_SPECIFIC_OUTPUT_KEY)
    reason = (
        specific_output.get(PERMISSION_DECISION_REASON_KEY)
        if isinstance(specific_output, dict)
        else None
    )
    return reason.strip() if isinstance(reason, str) else ""


def _joined_reasons(all_reasons: Iterable[str]) -> str:
    return CONTEXT_SECTION_SEPARATOR.join(dict.fromkeys(_non_empty_sections(all_reasons)))


def pre_tool_use_verdict(
    all_results: list[subprocess.CompletedProcess[str]],
) -> HookVerdict:
    """Fold nested PreToolUse results into the one verdict Claude Code reads.

    Claude Code shows one reason per refused call, so every refusing child's
    reason travels in that one reason::

        alpha exits 2 "no tests", beta denies "no link"  -> exit 2, both reasons
        alpha denies "no link", beta denies "too long"   -> deny, both reasons
        alpha asks, beta denies "no link"                -> deny, "no link"

    Args:
        all_results: The completed nested hooks, in run order.

    Returns:
        A blocking exit when any child exits 2, its stderr holding every
        exit-2 child's stderr and every child ``deny`` reason; else the first
        child ``deny`` output, its reason holding every child ``deny``
        reason, or with no ``deny`` the first child ``ask`` output, either
        carrying one copy of each distinct child ``additionalContext``; else
        a pass carrying that context, else an empty pass.
    """
    all_parsed_outputs = [
        _parsed_hook_output(each_result.stdout)
        for each_result in all_results
        if each_result.returncode == 0
    ]
    all_parsed_outputs = [each_output for each_output in all_parsed_outputs if each_output is not None]
    all_deny_reasons = [_deny_reason(each_output) for each_output in all_parsed_outputs]
    all_blocking_stderr = [
        each_result.stderr.strip()
        for each_result in all_results
        if each_result.returncode == BLOCKING_EXIT_CODE
    ]
    if all_blocking_stderr:
        return HookVerdict(
            BLOCKING_EXIT_CODE, "", _joined_reasons([*all_blocking_stderr, *all_deny_reasons])
        )
    all_context_sections = _non_empty_sections(
        json_additional_context(each_parsed_output) for each_parsed_output in all_parsed_outputs
    )
    all_distinct_context_sections = list(dict.fromkeys(all_context_sections))
    joined_context = CONTEXT_SECTION_SEPARATOR.join(all_distinct_context_sections)
    for each_decision in ALL_FORWARDED_PERMISSION_DECISIONS:
        for each_parsed_output in all_parsed_outputs:
            if _permission_decision(each_parsed_output) != each_decision:
                continue
            decision_output = dict(each_parsed_output)
            decision_specific_output = dict(decision_output[HOOK_SPECIFIC_OUTPUT_KEY])
            if joined_context:
                decision_specific_output[ADDITIONAL_CONTEXT_KEY] = joined_context
            joined_deny_reasons = _joined_reasons(all_deny_reasons)
            if each_decision == DENY_PERMISSION_DECISION and joined_deny_reasons:
                decision_specific_output[PERMISSION_DECISION_REASON_KEY] = joined_deny_reasons
            decision_output[HOOK_SPECIFIC_OUTPUT_KEY] = decision_specific_output
            return HookVerdict(0, json.dumps(decision_output), "")
    if not joined_context:
        return HookVerdict(0, "", "")
    hook_output = {
        HOOK_SPECIFIC_OUTPUT_KEY: {
            HOOK_EVENT_NAME_OUTPUT_KEY: PRE_TOOL_USE_EVENT,
            ADDITIONAL_CONTEXT_KEY: joined_context,
        }
    }
    return HookVerdict(0, json.dumps(hook_output), "")


def _non_empty_sections(all_sections: Iterable[str]) -> list[str]:
    return [each_section for each_section in all_sections if each_section]


def additional_context_verdict(
    all_results: list[subprocess.CompletedProcess[str]],
    event_name: str,
) -> HookVerdict:
    """Join nested hook output into one additional-context block.

    Args:
        all_results: The completed nested hooks, in run order.
        event_name: The envelope event name Claude Code expects.

    Returns:
        A pass whose stdout carries every child's context, or an empty pass
        when no child printed any.
    """
    all_context_sections = _non_empty_sections(
        hook_output_context(each_result.stdout) for each_result in all_results
    )
    stderr_text = CONTEXT_SECTION_SEPARATOR.join(
        _non_empty_sections(each_result.stderr.strip() for each_result in all_results)
    )
    if not all_context_sections:
        return HookVerdict(0, "", stderr_text)
    hook_output = {
        HOOK_SPECIFIC_OUTPUT_KEY: {
            HOOK_EVENT_NAME_OUTPUT_KEY: event_name,
            ADDITIONAL_CONTEXT_KEY: CONTEXT_SECTION_SEPARATOR.join(all_context_sections),
        }
    }
    return HookVerdict(0, json.dumps(hook_output), stderr_text)


def session_start_verdict(
    all_results: list[subprocess.CompletedProcess[str]],
) -> HookVerdict:
    """Join nested SessionStart output into one additional-context block."""
    return additional_context_verdict(all_results, SESSION_START_EVENT)


def _hook_outcomes(
    all_nested_hooks: list[NestedHook], payload_text: str
) -> list[tuple[NestedHook, subprocess.CompletedProcess[str] | None]]:
    return [(each_hook, run_nested_hook(each_hook, payload_text)) for each_hook in all_nested_hooks]


def _concurrent_hook_outcomes(
    all_nested_hooks: list[NestedHook], payload_text: str
) -> list[tuple[NestedHook, subprocess.CompletedProcess[str] | None]]:
    all_outcomes = [(each_hook, None) for each_hook in all_nested_hooks]

    def record_outcome(hook_index: int, nested_hook: NestedHook) -> None:
        all_outcomes[hook_index : hook_index + 1] = _hook_outcomes([nested_hook], payload_text)

    all_threads = [
        threading.Thread(target=copy_context().run, args=(record_outcome, *each_numbered_hook))
        for each_numbered_hook in enumerate(all_nested_hooks)
    ]
    for each_thread in all_threads:
        each_thread.start()
    for each_thread in all_threads:
        each_thread.join()
    return all_outcomes


def _startup_outcomes(
    all_nested_hooks: list[NestedHook],
    payload_text: str,
    all_payload_fields: dict[str, object],
    all_checkouts: list[Path],
) -> list[tuple[NestedHook, subprocess.CompletedProcess[str] | None]]:
    all_claimed_checkouts = claim_startup_checkouts(all_payload_fields, all_checkouts)
    try:
        all_outcomes = _hook_outcomes(
            [each for each in all_nested_hooks if each.project_directory in all_claimed_checkouts],
            payload_text,
        )
        _mark_startup_checkouts(all_payload_fields, all_claimed_checkouts, all_outcomes)
    finally:
        release_unfinished_startup_claims(all_payload_fields, all_claimed_checkouts)
    return all_outcomes


def _mark_startup_checkouts(
    all_payload_fields: dict[str, object],
    all_checkouts: list[Path],
    all_outcomes: list[tuple[NestedHook, subprocess.CompletedProcess[str] | None]],
) -> None:
    all_cut_off_checkouts = {
        each_hook.project_directory for each_hook, each_result in all_outcomes if each_result is None
    }
    mark_started(
        all_payload_fields,
        tuple(each for each in all_checkouts if each not in all_cut_off_checkouts),
    )


def _cut_off_late_checkouts(
    all_payload_fields: dict[str, object],
    all_late_hooks: list[NestedHook],
    all_outcomes: list[tuple[NestedHook, subprocess.CompletedProcess[str] | None]],
) -> list[Path]:
    return [
        each_hook.project_directory
        for each_hook, each_result in all_outcomes
        if each_result is None
        and (
            each_hook in all_late_hooks
            or is_late_attached(all_payload_fields, each_hook.project_directory)
        )
    ]


def _late_hooks(
    all_nested_hooks: list[NestedHook], all_payload_fields: dict[str, object]
) -> list[NestedHook]:
    return [
        each for each in all_nested_hooks if not is_started(all_payload_fields, each.project_directory)
    ]


def _deferred_call_verdict(
    all_waiting_checkouts: list[Path], catch_up_context: str, note_template: str
) -> HookVerdict:
    all_names = CHECKOUT_NAME_SEPARATOR.join(dict.fromkeys(each.name for each in all_waiting_checkouts))
    return HookVerdict(
        BLOCKING_EXIT_CODE,
        "",
        CONTEXT_SECTION_SEPARATOR.join(
            _non_empty_sections([note_template.format(checkouts=all_names), catch_up_context])
        ),
    )


def _with_catch_up_context(
    verdict: HookVerdict,
    catch_up_context: str,
    event_name: str,
) -> HookVerdict:
    if not catch_up_context or verdict.exit_code != 0:
        return verdict
    hook_output = _parsed_hook_output(verdict.stdout_text) if verdict.stdout_text else {}
    if hook_output is None:
        return verdict
    specific_output = hook_output.get(HOOK_SPECIFIC_OUTPUT_KEY)
    specific_output = dict(specific_output) if isinstance(specific_output, dict) else {}
    specific_output.setdefault(HOOK_EVENT_NAME_OUTPUT_KEY, event_name)
    existing_context = specific_output.get(ADDITIONAL_CONTEXT_KEY)
    specific_output[ADDITIONAL_CONTEXT_KEY] = CONTEXT_SECTION_SEPARATOR.join(
        _non_empty_sections(
            [existing_context if isinstance(existing_context, str) else "", catch_up_context]
        )
    )
    hook_output[HOOK_SPECIFIC_OUTPUT_KEY] = specific_output
    return HookVerdict(0, json.dumps(hook_output), verdict.stderr_text)


def _event_verdict(
    all_results: list[subprocess.CompletedProcess[str]], event_name: str
) -> HookVerdict:
    if event_name == PRE_TOOL_USE_EVENT:
        return pre_tool_use_verdict(all_results)
    return additional_context_verdict(all_results, event_name)


def forward_nested_hooks(
    session_directory: Path, payload_text: str, forward_siblings: bool = False
) -> HookVerdict:
    """Run the nested checkouts' hooks for one payload and fold their results.

    Args:
        session_directory: The directory the session started in.
        payload_text: The stdin payload Claude Code handed this hook.
        forward_siblings: Whether a session rooted in a checkout also forwards
            the checkouts beside it, as a cloud thread needs.

    Returns:
        The verdict for Claude Code. An empty pass for an unreadable payload
        or an event this hook does not forward.
    """
    payload = _parsed_hook_output(payload_text)
    if payload is None:
        return HookVerdict(0, "", "")
    event_name = payload.get(HOOK_EVENT_NAME_KEY)
    if not isinstance(event_name, str) or event_name not in ALL_MATCH_TARGET_KEYS_BY_EVENT:
        return HookVerdict(0, "", "")
    match_target = payload.get(ALL_MATCH_TARGET_KEYS_BY_EVENT[event_name])
    all_checkouts = find_nested_projects(session_directory, forward_siblings)
    all_nested_hooks = collect_nested_hooks(
        session_directory,
        event_name,
        match_target if isinstance(match_target, str) else "",
        forward_siblings,
        all_checkouts,
    )
    run_budget = ALL_RUN_BUDGET_SECONDS_BY_EVENT[event_name]
    is_session_start = event_name == SESSION_START_EVENT
    is_startup = is_session_start and match_target == CATCH_UP_SESSION_START_SOURCE
    all_late_hooks = [] if is_session_start else _late_hooks(all_nested_hooks, payload)
    late_gate_reserve = min(
        sum(each.timeout_seconds for each in all_late_hooks),
        run_budget * LATE_GATE_BUDGET_SHARE,
    )
    gate_reserve = late_gate_reserve + sum(
        each.timeout_seconds for each in all_nested_hooks if each not in all_late_hooks
    )
    started_at = time.monotonic()
    catch_up_report = start_late_checkouts(
        session_directory, payload, forward_siblings, max(0.0, run_budget - gate_reserve)
    )
    all_waiting_checkouts = [each.project_directory for each in _late_hooks(all_late_hooks, payload)]
    if event_name == PRE_TOOL_USE_EVENT and all_waiting_checkouts:
        return _deferred_call_verdict(
            all_waiting_checkouts, catch_up_report.context, DEFERRED_CALL_TEMPLATE
        )
    with time_budget(run_budget - (time.monotonic() - started_at)):
        if is_startup:
            all_outcomes = _startup_outcomes(all_nested_hooks, payload_text, payload, all_checkouts)
        elif is_session_start:
            all_outcomes = _hook_outcomes(all_nested_hooks, payload_text)
        else:
            all_outcomes = _concurrent_hook_outcomes(all_nested_hooks, payload_text)
    all_cut_off_late_checkouts = _cut_off_late_checkouts(payload, all_late_hooks, all_outcomes)
    if event_name == PRE_TOOL_USE_EVENT and all_cut_off_late_checkouts:
        return _deferred_call_verdict(
            all_cut_off_late_checkouts, catch_up_report.context, GATE_CUT_OFF_CALL_TEMPLATE
        )
    all_results = [each_result for _, each_result in all_outcomes if each_result is not None]
    verdict = _event_verdict(all_results, event_name)
    folded_verdict = _with_catch_up_context(verdict, catch_up_report.context, event_name)
    if folded_verdict is not verdict:
        mark_reported(payload, catch_up_report.all_finished_checkouts)
    return folded_verdict


def main() -> None:
    """Entry point: read the payload, forward it, and exit with the verdict.

    Run as ``nested_project_hooks.py --catch-up <session dir> <session id>
    <checkout>``, it is the detached runner that one late checkout's start
    hooks run in.
    """
    forward_siblings = is_cloud_session()
    all_arguments = sys.argv[1:]
    if all_arguments[:1] == [CATCH_UP_FLAG] and len(all_arguments) == CATCH_UP_ARGUMENT_COUNT:
        _, session_directory_argument, session_id, checkout_argument = all_arguments
        run_catch_up(Path(session_directory_argument), session_id, Path(checkout_argument), forward_siblings)
        sys.exit(0)
    session_directory_text = os.environ.get(PROJECT_DIRECTORY_ENVIRONMENT_VARIABLE)
    if not session_directory_text:
        sys.exit(0)
    payload_text = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    verdict = forward_nested_hooks(Path(session_directory_text), payload_text, forward_siblings)
    if verdict.stdout_text:
        sys.stdout.write(verdict.stdout_text)
    if verdict.stderr_text:
        sys.stderr.write(verdict.stderr_text)
    sys.exit(verdict.exit_code)


if __name__ == "__main__":
    main()
