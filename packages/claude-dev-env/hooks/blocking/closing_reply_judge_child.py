"""The ``claude -p`` judge child's command, environment and no-verdict log.

They sit apart from ``closing_reply_judge`` so ``pull_request_judge``, which runs
on every git command, loads none of the closing reply patterns.
"""

from __future__ import annotations

import datetime
from pathlib import Path

from harness.model_judge import judge_child_environment
from hooks_constants.closing_reply_judge_constants import (
    ALL_JUDGE_COMMAND_FLAGS,
    ALL_JUDGE_ENVIRONMENT_SETTINGS,
    ALL_LOG_PATH_PARTS,
    CHILD_DECODE_ERRORS,
    CHILD_TEXT_ENCODING,
    CLOSING_REPLY_JUDGE_NAME,
    LOG_LINE_TEMPLATE,
    NO_VERDICT_LOG_TEMPLATE,
)


def _log(diagnostic_text: str) -> None:
    timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    try:
        log_path = Path.home().joinpath(*ALL_LOG_PATH_PARTS)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open(
            "a", encoding=CHILD_TEXT_ENCODING, errors=CHILD_DECODE_ERRORS
        ) as log_file:
            log_file.write(LOG_LINE_TEMPLATE.format(timestamp=timestamp, text=diagnostic_text))
    except (OSError, RuntimeError):
        return


def log_no_verdict(reason: str, judge_name: str = CLOSING_REPLY_JUDGE_NAME) -> None:
    """Write one line to the judge log that names why the judge gave no verdict."""
    _log(NO_VERDICT_LOG_TEMPLATE.format(judge=judge_name, reason=reason))


def judge_command(claude_path: str) -> list[str]:
    """Return the ``claude -p`` command for the judge: Haiku at medium effort, JSON out, no tools, hooks, or MCP."""
    return [claude_path, *ALL_JUDGE_COMMAND_FLAGS]


def child_environment() -> dict[str, str]:
    """Return the judge child's environment: ``judge_child_environment`` with CLAUDE.md files and auto memory off."""
    return judge_child_environment(ALL_JUDGE_ENVIRONMENT_SETTINGS)
