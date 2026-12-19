#!/usr/bin/env python3
"""PreToolUse hook that holds a chat post until its prose passes the plain language checker.

It reads the text of a Claude Duet chat message, edit or status checklist, runs
``find_reply_prose_findings`` from the installed ``scripts`` folder, which sits
beside ``hooks`` both in this package and under ``~/.agents``, and denies the
call with one line per finding. Text in fenced code and closed folds passes,
because the checker leaves it out. A checker that cannot load or raises shows
the user a warning that names this gate and the error, and the call goes on.
"""

from __future__ import annotations

import importlib
import sys
from collections.abc import Callable
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)

from hooks_constants.hook_block_logger import log_hook_block
from hooks_constants.plain_language_post_gate_constants import (
    ALL_CHAT_POST_TOOL_NAMES,
    ALL_POSTED_TEXT_KEYS,
    CHECKER_FUNCTION_NAME,
    CHECKER_MODULE_NAME,
    DENY_DECISION,
    DENY_REASON_HEADER,
    FINDING_LINE_TEMPLATE,
    HOOK_EVENT_NAME,
    INSTALL_ROOT_PARENT_DEPTH,
    LINE_BREAK,
    POSTED_FIELD_SEPARATOR,
    QUOTED_LINE_LIMIT,
    SCRIPTS_DIRECTORY_NAME,
    TOOL_INPUT_KEY,
    TOOL_NAME_KEY,
)
from hooks_constants.pre_tool_use_stdin import print_decision_from_stdin

FindingsFinder = Callable[[str], list[tuple[int, int, str]]]


def posted_text(tool_name: str, all_tool_input_fields: dict[str, object]) -> str:
    """Return the prose a chat posting route sends a person, each text field in its own paragraph."""
    if tool_name not in ALL_CHAT_POST_TOOL_NAMES:
        return ""
    return POSTED_FIELD_SEPARATOR.join(
        each_value
        for each_key in ALL_POSTED_TEXT_KEYS
        if isinstance(each_value := all_tool_input_fields.get(each_key), str) and each_value.strip()
    )


def load_findings_finder() -> FindingsFinder:
    """Import the shared checker from the scripts folder beside this hooks folder."""
    scripts_directory = str(
        Path(__file__).resolve().parents[INSTALL_ROOT_PARENT_DEPTH] / SCRIPTS_DIRECTORY_NAME
    )
    if scripts_directory not in sys.path:
        sys.path.append(scripts_directory)
    return getattr(importlib.import_module(CHECKER_MODULE_NAME), CHECKER_FUNCTION_NAME)


def deny_reason(text: str, find_findings: FindingsFinder) -> str | None:
    """Return the denial listing each finding with its line, or None for clean prose."""
    all_lines = text.split(LINE_BREAK)
    all_finding_lines = [
        FINDING_LINE_TEMPLATE.format(
            line=each_line,
            column=each_column,
            rule=each_rule,
            quoted_line=(all_lines[each_line - 1].strip() if each_line <= len(all_lines) else "")[
                :QUOTED_LINE_LIMIT
            ],
        )
        for each_line, each_column, each_rule in find_findings(text)
    ]
    if not all_finding_lines:
        return None
    return LINE_BREAK.join([DENY_REASON_HEADER, *all_finding_lines])


def decision_for(all_hook_input_fields: dict[str, object]) -> dict[str, object] | None:
    """Return the deny for a chat post with plain language findings, or None to let it through."""
    tool_name = all_hook_input_fields.get(TOOL_NAME_KEY)
    all_tool_input_fields = all_hook_input_fields.get(TOOL_INPUT_KEY)
    if not isinstance(tool_name, str) or not isinstance(all_tool_input_fields, dict):
        return None
    text = posted_text(tool_name, all_tool_input_fields)
    if not text.strip():
        return None
    reason = deny_reason(text, load_findings_finder())
    if reason is None:
        return None
    log_hook_block(Path(__file__).name, HOOK_EVENT_NAME, reason, tool_name=tool_name)
    return {
        "hookSpecificOutput": {
            "hookEventName": HOOK_EVENT_NAME,
            "permissionDecision": DENY_DECISION,
            "permissionDecisionReason": reason,
        }
    }


def main() -> int:
    return print_decision_from_stdin(decision_for)


if __name__ == "__main__":
    sys.exit(main())
