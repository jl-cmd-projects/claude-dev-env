"""Deny a pull request opening that repeats a follow-up, is oversize, is off ``main``, or fails the description check.

The gate asks for no skill load. It reads a create, a workflow run that opens a pull request,
and ``gh pr ready``. Every other call passes.

A gate silent at its 30 s ``hooks.json`` timeout lets the call through, so its git and GitHub reads
end by 21 s. ``blocking/gate_run_reads.py`` draws that budget.
A deny from a run that cut a read short says a second run may pass.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

hooks_directory = str(Path(__file__).resolve().parent.parent)
if hooks_directory not in sys.path:
    sys.path.insert(0, hooks_directory)

from hooks_constants.pr_lifecycle_skill_gate_constants import (
    AGENT_ID_FIELD,
    AGENT_ID_PATTERN,
    ALL_TRANSCRIPT_PATH_FIELDS,
    DENY_DECISION,
    GATE_NAME,
    HOOK_EVENT_NAME,
    PERMISSION_DECISION_REASON_KEY,
    SESSION_TRANSCRIPT_PATH_FIELD,
    SUBAGENT_TRANSCRIPT_DIRECTORY_NAME,
    SUBAGENT_TRANSCRIPT_FILE_TEMPLATE,
)
from hooks_constants.hook_specific_output_keys import (
    HOOK_SPECIFIC_OUTPUT_KEY,
    PERMISSION_DECISION_KEY,
)
from hooks_constants.pre_tool_use_stdin import print_decision_from_stdin
from blocking.followup_pr_dedupe import (
    all_create_argument_lists,
    create_tool_fields,
    duplicate_followup_reason,
    shell_command,
)
from blocking.gate_run_reads import gate_run, read_deadlines_started
from blocking.merge_review_gate_parts.create_folders import all_placed_creates
from blocking.description_check import description_reason
from blocking.pull_request_openings import normalized_command, workflow_opening
from blocking.pull_request_size import marks_ready, oversize_or_base_reason
from hooks_constants.gate_fault import gate_fault_reason
from hooks_constants.gate_run_reads_constants import READS_RAN_OUT_SENTENCE


def _matches_shell_command(command: str, folder: str | None) -> bool:
    return (
        next(all_create_argument_lists(command), None) is not None
        or workflow_opening(command, folder) is not None
        or marks_ready(command)
        or bool(all_placed_creates(command, folder))
    )


def _is_governed_action(all_payload_fields: dict[str, object]) -> bool:
    if create_tool_fields(all_payload_fields) is not None:
        return True
    if shell_command(all_payload_fields) is None:
        return False
    working_directory = all_payload_fields.get("cwd")
    folder = working_directory if isinstance(working_directory, str) else None
    return _matches_shell_command(normalized_command(all_payload_fields), folder)


def _subagent_transcript_path(all_payload_fields: dict[str, object]) -> str | None:
    session_path = all_payload_fields.get(SESSION_TRANSCRIPT_PATH_FIELD)
    agent_id = all_payload_fields.get(AGENT_ID_FIELD)
    if not isinstance(session_path, str) or not session_path:
        return None
    if not isinstance(agent_id, str) or not re.fullmatch(AGENT_ID_PATTERN, agent_id):
        return None
    subagent_path = (
        Path(session_path).with_suffix("")
        / SUBAGENT_TRANSCRIPT_DIRECTORY_NAME
        / SUBAGENT_TRANSCRIPT_FILE_TEMPLATE.format(agent_id=agent_id)
    )
    return str(subagent_path) if subagent_path.is_file() else None


def decision_for(all_payload_fields: dict[str, object]) -> dict[str, object] | None:
    """Return a deny for the first rule a pull request action breaks, else None.

    ::

        second follow-up pull request for one parent      -> DUPLICATE_FOLLOWUP_REASON_TEMPLATE
        follow-up read of open pull requests unanswered   -> UNANSWERED_FOLLOWUP_REASON_TEMPLATE
        follow-up with no repository, origin unread       -> UNREAD_ORIGIN_FOLLOWUP_REASON_TEMPLATE
        over 400 changed lines, no reason in the body     -> OVERSIZE_REASON_TEMPLATE
        a base other than main, no reason in the body     -> OTHER_BASE_REASON_TEMPLATE
        a stack slice with no combined cleanup            -> UNCLEANED_STACK_REASON_TEMPLATE
        a body the repository's description check refuses -> DESCRIPTION_REASON_TEMPLATE
        a body the hook cannot read, where one is checked -> UNREAD_BODY_REASON_TEMPLATE
        any deny above in a run whose deadline cut a read -> that reason + READS_RAN_OUT_SENTENCE
        a check raises once the call is known governed   -> gate_fault_reason naming the error

    The checks share one gate run, so two checks that ask git or GitHub one question read it once.
    A fault while the gate decides whether the call is governed still raises, so it never refuses an unrelated call.

    Args:
        all_payload_fields: The parsed PreToolUse input.
    """
    if not _is_governed_action(all_payload_fields):
        return None
    with gate_run() as run:
        try:
            reason = (
                duplicate_followup_reason(all_payload_fields)
                or oversize_or_base_reason(all_payload_fields)
                or description_reason(all_payload_fields)
            )
        except Exception as error:
            return deny_decision(gate_fault_reason(GATE_NAME, error))
    note = READS_RAN_OUT_SENTENCE if run.was_read_cut_short else ""
    return None if reason is None else deny_decision(reason + note)


def transcript_paths(all_payload_fields: dict[str, object]) -> list[str]:
    """Return each transcript path a hook payload names, with the subagent transcript last.

    ::

        transcript_path only                     -> [transcript_path]
        transcript_path and a known agent_id     -> [transcript_path, <session>/subagents/agent-<id>.jsonl]

    Args:
        all_payload_fields: The parsed PreToolUse input.
    """
    paths = [all_payload_fields.get(field) for field in ALL_TRANSCRIPT_PATH_FIELDS]
    paths.append(_subagent_transcript_path(all_payload_fields))
    return list(dict.fromkeys(path for path in paths if isinstance(path, str) and path))


def deny_decision(reason: str) -> dict[str, object]:
    """Return the PreToolUse output that denies a tool call with this reason.

    Args:
        reason: The text the agent reads as the deny reason.
    """
    return {
        HOOK_SPECIFIC_OUTPUT_KEY: {
            "hookEventName": HOOK_EVENT_NAME,
            PERMISSION_DECISION_KEY: DENY_DECISION,
            PERMISSION_DECISION_REASON_KEY: reason,
        }
    }


def main() -> int:
    """Start the read deadlines, read one payload, print a deny when needed, and exit zero."""
    with read_deadlines_started():
        return print_decision_from_stdin(decision_for)


if __name__ == "__main__":
    sys.exit(main())
