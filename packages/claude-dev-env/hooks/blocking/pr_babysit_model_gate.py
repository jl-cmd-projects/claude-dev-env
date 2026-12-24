#!/usr/bin/env python3
"""PreToolUse gate: PR babysitting runs on one model and effort per host.

An agent on any other model is refused and told to start a helper on the right
one, then to end its turn once its own work is done.

::

    Claude Code    Sonnet at low
    Codex          Sol at low
    Antigravity    Helium at high

These calls count as babysitting::

    Skill pstack:babysit                             a babysit skill
    Read ~/.claude/.../playbooks/babysit.md          an installed babysit guide, also through cat
    mcp__x__subscribe_pr_activity                    a pull request subscription
    watch-pr 12                                      the watcher, without --status-only
    gh pr checks 12 --watch                          a watch command
    gh run watch 12                                  a watched workflow run
    while :; do gh pr checks 12; sleep 60; done      a PR read in a tight loop or beside 10 seconds of sleep
    watch -n 60 gh pr view 12                        a PR read under watch

One read, such as ``gh pr view 12``, passes. A payload with no model, or with a
model of another vendor, passes. When the effort cannot be read, the model alone
decides. Codex sends no effort, so the gate reads it from the session rollout.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)

from hooks_constants.agent_quota_throttle_hook_constants import (
    ANTIGRAVITY_HOOK_BRIDGE_ACTIVE_VALUE,
    ANTIGRAVITY_HOOK_BRIDGE_ENV_VAR,
)
from hooks_constants.bash_pre_tool_use_dispatcher_constants import DENY_DECISION, HOOK_EVENT_NAME
from hooks_constants.cloud_graphql_gate_constants import ALL_GH_HELP_FLAGS, GH_API_SUBCOMMAND
from hooks_constants.gh_api_budget_gate_constants import (
    ALL_GH_API_READ_METHODS,
    ALL_GH_API_SHORT_BODY_OPTIONS,
    ALL_GH_RUN_WATCH_COMMAND_WORDS,
    GH_COMMAND_PATH_LENGTH,
    GH_SHORT_OPTION_LENGTH,
    GH_WATCH_OPTION,
    WATCH_PROGRAM_NAME,
)
from hooks_constants.gh_argument_lists import (
    all_gh_call_argument_lists,
    brace_split_segments,
    watch_interval_and_command,
)
from hooks_constants.gh_command_words import gh_api_method, gh_command_words_and_options
from hooks_constants.gh_shell_loop_scan import (
    segments_outside_loops,
    tight_gh_loop_segments,
    total_sleep_seconds,
)
from hooks_constants.hook_block_logger import log_hook_block
from hooks_constants.hook_specific_output_keys import (
    HOOK_EVENT_NAME_KEY,
    HOOK_SPECIFIC_OUTPUT_KEY,
    PERMISSION_DECISION_KEY,
    PERMISSION_DECISION_REASON_KEY,
)
from hooks_constants.pr_babysit_model_gate_constants import (
    ALL_COMMAND_LOOKUPS,
    ALL_FILE_READER_PROGRAM_NAMES,
    ALL_HOME_INSTALL_DIRECTORY_NAMES,
    ALL_INSTALL_ROOT_VARIABLES,
    ALL_NON_READ_GH_OPTIONS,
    ALL_PR_READ_COMMAND_PATHS,
    ALL_SCRIPT_RUNNER_SUBCOMMANDS,
    ALL_SHELL_COMMAND_INPUT_KEYS,
    ALL_SINGLE_READ_WATCH_PR_OPTIONS,
    ALL_WATCH_OFF_ARGUMENTS,
    ALL_WATCH_PR_INTERPRETER_NAMES,
    ALL_WATCH_PR_PROGRAM_NAMES,
    ANTIGRAVITY_BABYSITTER,
    BABYSIT_COMMAND_HINT_PATTERN,
    BABYSIT_SKILL_PREFIX,
    CLAUDE_BABYSITTER,
    CLAUDE_MODEL_PREFIX,
    CODEX_BABYSITTER,
    CODEX_MODEL_PREFIX,
    COMMAND_LOOKUP_LENGTH,
    DENY_REASON_TEMPLATE,
    EFFORT_KEY,
    EFFORT_LEVEL_KEY,
    GATE_HOOK_NAME,
    HEREDOC_PATTERN,
    INSTALLED_BABYSIT_GUIDE_PATTERN,
    INSTALLED_GUIDE_NAME_PATTERN,
    MINIMUM_BABYSIT_WAIT_SECONDS,
    MODEL_KEY,
    MODEL_WORD_PATTERN,
    PR_READ_ENDPOINT_PATTERN,
    QUOTED_LINE_BREAK,
    QUOTED_TEXT_PATTERN,
    READ_PATH_INPUT_KEY,
    READ_TOOL_NAME,
    ROLLOUT_PAYLOAD_KEY,
    ROLLOUT_TURN_CONTEXT_TYPE,
    ROLLOUT_TYPE_KEY,
    SED_IN_PLACE_OPTION_PATTERN,
    SED_PROGRAM_NAME,
    SKILL_INPUT_KEY,
    SKILL_NAMESPACE_SEPARATOR,
    SKILL_TOOL_NAME,
    SUBSCRIBE_TOOL_SUFFIX,
    TRANSCRIPT_PATH_KEY,
    TURN_ID_KEY,
    Babysitter,
)
from hooks_constants.piped_pytest_blocker_constants import WRAPPED_COMMAND_TOKEN_JOIN
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.pytest_invocation import unquoted_token
from hooks_constants.shell_command_segments import token_basename
from hooks_constants.shell_command_wrappers import (
    all_wrapped_command_segments,
    all_wrapped_command_texts,
    segment_program_and_arguments,
)


def _host_babysitter(model: str) -> Babysitter | None:
    if os.environ.get(ANTIGRAVITY_HOOK_BRIDGE_ENV_VAR) == ANTIGRAVITY_HOOK_BRIDGE_ACTIVE_VALUE:
        return ANTIGRAVITY_BABYSITTER
    if CLAUDE_MODEL_PREFIX in model:
        return CLAUDE_BABYSITTER
    return CODEX_BABYSITTER if model.startswith(CODEX_MODEL_PREFIX) else None


def _codex_turn_effort(all_payload_fields: dict[str, object]) -> object:
    """Return the effort the Codex rollout records for this turn, or None when unreadable."""
    try:
        rollout_path = Path(str(all_payload_fields.get(TRANSCRIPT_PATH_KEY)))
        all_records = [
            json.loads(each_line)
            for each_line in rollout_path.read_text(encoding="utf-8").splitlines()
            if ROLLOUT_TURN_CONTEXT_TYPE in each_line
        ]
        all_efforts = [
            each_record[ROLLOUT_PAYLOAD_KEY].get(EFFORT_KEY)
            for each_record in all_records
            if each_record[ROLLOUT_TYPE_KEY] == ROLLOUT_TURN_CONTEXT_TYPE
            and each_record[ROLLOUT_PAYLOAD_KEY].get(TURN_ID_KEY)
            == all_payload_fields.get(TURN_ID_KEY)
        ]
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return None
    return all_efforts[-1] if all_efforts else None


def _current_effort(all_payload_fields: dict[str, object], babysitter: Babysitter) -> str:
    if babysitter is CODEX_BABYSITTER:
        effort = _codex_turn_effort(all_payload_fields)
    else:
        effort = all_payload_fields.get(EFFORT_KEY)
        effort = effort.get(EFFORT_LEVEL_KEY) if isinstance(effort, dict) else None
    return effort.lower() if isinstance(effort, str) else ""


def _may_babysit(model: str, effort: str, babysitter: Babysitter) -> bool:
    all_model_words = MODEL_WORD_PATTERN.findall(model)
    if babysitter.model_word not in all_model_words:
        return False
    if babysitter is ANTIGRAVITY_BABYSITTER:
        return babysitter.effort in all_model_words
    return effort in ("", babysitter.effort)


def _runs_watch_pr(program_name: str, all_arguments: list[str]) -> bool:
    all_words = [unquoted_token(each) for each in all_arguments]
    if program_name in ALL_WATCH_PR_INTERPRETER_NAMES and all_words:
        all_scripts = [
            each
            for each in all_words
            if not each.startswith("-") and each not in ALL_SCRIPT_RUNNER_SUBCOMMANDS
        ]
        program_name = token_basename(all_scripts[0]) if all_scripts else program_name
    return program_name in ALL_WATCH_PR_PROGRAM_NAMES and ALL_SINGLE_READ_WATCH_PR_OPTIONS.isdisjoint(
        all_words
    )


def _is_installed_guide(file_path: str) -> bool:
    if INSTALLED_BABYSIT_GUIDE_PATTERN.search(file_path):
        return True
    normalized_path = file_path.replace("\\", "/")
    if INSTALLED_GUIDE_NAME_PATTERN.search(normalized_path) is None:
        return False
    all_roots = [os.environ.get(each) for each in ALL_INSTALL_ROOT_VARIABLES]
    all_roots += [str(Path.home() / each) for each in ALL_HOME_INSTALL_DIRECTORY_NAMES]
    return any(
        normalized_path.startswith(each.replace("\\", "/").rstrip("/") + "/")
        for each in all_roots
        if each
    )


def _reads_installed_guide(program_name: str, all_arguments: list[str]) -> bool:
    if program_name == SED_PROGRAM_NAME and any(
        SED_IN_PLACE_OPTION_PATTERN.match(unquoted_token(each)) for each in all_arguments
    ):
        return False
    return program_name in ALL_FILE_READER_PROGRAM_NAMES and any(
        _is_installed_guide(unquoted_token(each)) for each in all_arguments
    )


def _is_pr_read(all_command_words: list[str]) -> bool:
    if tuple(all_command_words[:GH_COMMAND_PATH_LENGTH]) in ALL_PR_READ_COMMAND_PATHS:
        return True
    return all_command_words[:1] == [GH_API_SUBCOMMAND] and any(
        PR_READ_ENDPOINT_PATTERN.search(unquoted_token(each)) for each in all_command_words[1:]
    )


def _only_reads(all_arguments: list[str], all_option_names: list[str]) -> bool:
    if not ALL_GH_HELP_FLAGS.isdisjoint(all_option_names):
        return False
    method = gh_api_method(all_arguments)
    if method is not None:
        return method in ALL_GH_API_READ_METHODS
    return ALL_NON_READ_GH_OPTIONS.isdisjoint(all_option_names) and (
        ALL_GH_API_SHORT_BODY_OPTIONS.isdisjoint(
            each_option[:GH_SHORT_OPTION_LENGTH] for each_option in all_option_names
        )
    )


def _pr_reads(all_argument_lists: list[list[str]]) -> list[tuple[list[str], list[str]]]:
    all_reads = []
    for each_arguments in all_argument_lists:
        all_command_words, all_option_names = gh_command_words_and_options(each_arguments)
        if _is_pr_read(all_command_words) and _only_reads(each_arguments, all_option_names):
            all_reads.append((each_arguments, all_option_names))
    return all_reads


def _watches_checks(all_arguments: list[str], all_option_names: list[str]) -> bool:
    return GH_WATCH_OPTION in all_option_names and ALL_WATCH_OFF_ARGUMENTS.isdisjoint(
        unquoted_token(each).lower() for each in all_arguments
    )


def _is_run_watch(all_arguments: list[str]) -> bool:
    all_command_words, all_option_names = gh_command_words_and_options(all_arguments)
    return (
        tuple(all_command_words[:GH_COMMAND_PATH_LENGTH]) == ALL_GH_RUN_WATCH_COMMAND_WORDS
        and ALL_GH_HELP_FLAGS.isdisjoint(all_option_names)
    )


def _is_watch_of_a_pr_read(all_segment_tokens: list[str]) -> bool:
    program_name, all_arguments = segment_program_and_arguments(all_segment_tokens)
    if program_name != WATCH_PROGRAM_NAME:
        return False
    _interval_seconds, watched_command = watch_interval_and_command(all_arguments)
    return bool(_pr_reads(all_gh_call_argument_lists(watched_command, True)))


def _reads_a_pr(all_segments: list[list[str]]) -> bool:
    return any(
        _pr_reads(all_gh_call_argument_lists(WRAPPED_COMMAND_TOKEN_JOIN.join(each_segment)))
        for each_segment in all_segments
    )


def _is_watched_or_waited_pr_read(command: str, all_segments: list[list[str]]) -> bool:
    all_gh_calls = all_gh_call_argument_lists(command)
    if any(_is_run_watch(each) for each in all_gh_calls):
        return True
    all_reads = _pr_reads(all_gh_calls)
    if not all_reads:
        return False
    if any(_watches_checks(*each_read) for each_read in all_reads):
        return True
    if any(_is_watch_of_a_pr_read(each) for each in all_segments):
        return True
    all_command_texts = all_wrapped_command_texts(command)
    if any(_reads_a_pr(tight_gh_loop_segments(each)) for each in all_command_texts):
        return True
    wait_seconds = total_sleep_seconds(
        [
            each_segment
            for each_text in all_command_texts
            for each_segment in segments_outside_loops(each_text, _reads_a_pr)
        ]
    )
    return wait_seconds is None or wait_seconds >= MINIMUM_BABYSIT_WAIT_SECONDS


def is_babysit_command(command: str) -> bool:
    """Return True when a shell command watches a pull request or reads a babysit guide.

    ::

        gh pr checks 12 --watch           -> True
        sleep 60; gh pr checks 12         -> True
        gh pr checks 12                   -> False
        echo "gh pr checks 12 --watch"    -> False

    Args:
        command: The shell command text the agent is about to run.
    """
    if BABYSIT_COMMAND_HINT_PATTERN.search(command) is None:
        return False
    if HEREDOC_PATTERN.search(command) is None:
        command = QUOTED_TEXT_PATTERN.sub(
            lambda quoted: quoted.group().replace("\n", QUOTED_LINE_BREAK), command
        )
    all_segments = [
        each_part
        for each_segment in all_wrapped_command_segments(command)
        for each_part in brace_split_segments(each_segment)
    ]
    for each_segment in all_segments:
        program_name, all_arguments = segment_program_and_arguments(each_segment)
        if tuple(each_segment[:COMMAND_LOOKUP_LENGTH]) in ALL_COMMAND_LOOKUPS:
            continue
        if _runs_watch_pr(program_name, all_arguments) or _reads_installed_guide(
            program_name, all_arguments
        ):
            return True
    return _is_watched_or_waited_pr_read(command, all_segments)


def is_babysit_call(tool_name: str, all_tool_fields: dict[str, object]) -> bool:
    """Return True when one tool call starts or carries on babysitting a pull request.

    Args:
        tool_name: The ``tool_name`` of the PreToolUse payload.
        all_tool_fields: The ``tool_input`` of the PreToolUse payload.
    """
    if tool_name.endswith(SUBSCRIBE_TOOL_SUFFIX):
        return True
    if tool_name == SKILL_TOOL_NAME:
        skill_name = str(all_tool_fields.get(SKILL_INPUT_KEY, ""))
        return skill_name.rpartition(SKILL_NAMESPACE_SEPARATOR)[2].startswith(BABYSIT_SKILL_PREFIX)
    if tool_name == READ_TOOL_NAME:
        file_path = str(all_tool_fields.get(READ_PATH_INPUT_KEY, ""))
        return _is_installed_guide(file_path)
    return any(
        is_babysit_command(command)
        for command in map(all_tool_fields.get, ALL_SHELL_COMMAND_INPUT_KEYS)
        if isinstance(command, str)
    )


def deny_reason(all_payload_fields: dict[str, object]) -> str | None:
    """Return the refusal for a babysitting call on the wrong model, or None when it passes.

    Args:
        all_payload_fields: The PreToolUse payload.
    """
    model = all_payload_fields.get(MODEL_KEY)
    tool_input = all_payload_fields.get("tool_input")
    if not isinstance(model, str) or not isinstance(tool_input, dict):
        return None
    lowered_model = model.lower()
    babysitter = _host_babysitter(lowered_model)
    if babysitter is None or not is_babysit_call(str(all_payload_fields.get("tool_name")), tool_input):
        return None
    effort = _current_effort(all_payload_fields, babysitter)
    if _may_babysit(lowered_model, effort, babysitter):
        return None
    return DENY_REASON_TEMPLATE.format(
        model_word=babysitter.model_word.capitalize(),
        effort=babysitter.effort,
        current_model=f"{model} at {effort}" if effort else model,
        spawn_step=babysitter.spawn_step,
    )


def main() -> None:
    """Deny a babysitting call from an agent on the wrong model or effort."""
    all_payload_fields = read_hook_input_dictionary_from_stdin() or {}
    reason = deny_reason(all_payload_fields)
    if reason is None:
        return
    log_hook_block(GATE_HOOK_NAME, HOOK_EVENT_NAME, reason, str(all_payload_fields.get("tool_name")))
    hook_output = {
        HOOK_SPECIFIC_OUTPUT_KEY: {
            HOOK_EVENT_NAME_KEY: HOOK_EVENT_NAME,
            PERMISSION_DECISION_KEY: DENY_DECISION,
            PERMISSION_DECISION_REASON_KEY: reason,
        }
    }
    sys.stdout.write(json.dumps(hook_output))


if __name__ == "__main__":
    main()
