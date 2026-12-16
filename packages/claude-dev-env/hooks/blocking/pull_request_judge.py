"""Have a model read a pull request before it opens, and refuse a second item, unit test bloat, or a missing proof.

The hook runs ``git diff`` itself and hands the title, body and diff to one
``claude -p`` call with no tools. An ``agent`` hook may read no file outside
the working folder, so it refused a good pull request whose body file sat in a
temporary folder, and it let a pull request open when it ran out of time.

A judge that times out, cannot start, or answers in another shape lets the
call through and leaves one line in ``~/.claude/logs/closing-reply-judge.log``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator, Mapping
from itertools import product
from pathlib import Path

hooks_directory = str(Path(__file__).resolve().parent.parent)
for each_directory in (hooks_directory, str(Path(__file__).resolve().parent)):
    if each_directory not in sys.path:
        sys.path.insert(0, each_directory)

from blocking import followup_pr_dedupe as dedupe
from blocking.closing_reply_judge import child_environment, judge_command, log_no_verdict
from blocking.merge_review_gate_parts.create_folders import all_placed_creates
from blocking.pr_lifecycle_skill_gate import deny_decision
from hooks_constants import pull_request_judge_constants as judge
from hooks_constants.closing_reply_judge_constants import (
    ANSWER_FENCE_PATTERN,
    CLAUDE_EXECUTABLE_NAME,
)
from hooks_constants.pre_tool_use_stdin import print_decision_from_stdin
from hooks_constants.pytest_invocation import unquoted_token
from hooks_constants.subprocess_window import hidden_window_creation_flags


def _child_stdout(
    all_words: list[str], folder: str | None, timeout_seconds: int, text: str = ""
) -> str | None:
    try:
        completed = subprocess.run(
            all_words,
            check=True,
            capture_output=True,
            encoding=judge.TEXT_ENCODING,
            errors=judge.DECODE_ERRORS,
            timeout=timeout_seconds,
            cwd=folder,
            env=child_environment(),
            creationflags=hidden_window_creation_flags(),
            input=text,
        )
    except (OSError, subprocess.SubprocessError) as error:
        log_no_verdict(judge.NO_ANSWER_LOG_TEMPLATE.format(program=all_words[0], error=repr(error)))
        return None
    return completed.stdout


def _all_opened(
    all_payload_fields: Mapping[str, object], command: str
) -> Iterator[tuple[Mapping[str, object], str | None]]:
    working_directory = all_payload_fields.get("cwd")
    folder = working_directory if isinstance(working_directory, str) else None
    tool_fields = dedupe.create_tool_fields(all_payload_fields)
    if tool_fields is not None:
        yield tool_fields, folder
    for each_create in all_placed_creates(command, folder):
        all_words = list(each_create.all_arguments)
        all_fields: dict[str, object] = {
            each_name: dedupe.option_value(all_words, each_spellings)
            for each_name, each_spellings in judge.ALL_SPELLINGS_BY_FIELD.items()
        }
        all_fields["body"] = dedupe.body_from_arguments(all_words, each_create.folder or "")
        if each_create.is_folder_followed:
            yield all_fields, each_create.folder
    all_runs = dedupe.all_pull_request_argument_lists(command, judge.ALL_WORKFLOW_RUN_WORDS, "")
    all_inputs = [unquoted_token(each_word).split("=", 1) for each_word in next(all_runs, [])]
    text_by_input = {each_input[0]: each_input[-1] for each_input in all_inputs}
    if text_by_input.keys() >= judge.ALL_OPENING_INPUT_NAMES:
        yield text_by_input, folder


def _diff_text(base: object, head: object, folder: str | None) -> str:
    all_bases = (f"origin/{base}",) if base else judge.ALL_DEFAULT_BASES
    all_heads = (str(head), f"origin/{head}") if head else (judge.CURRENT_HEAD,)
    for each_base, each_head in product(all_bases, all_heads):
        all_words = [*judge.ALL_DIFF_WORDS, f"{each_base}...{each_head}", "--"]
        diff = _child_stdout(all_words, folder, judge.DIFF_TIMEOUT_SECONDS)
        if diff is not None:
            return diff[: judge.DIFF_CHARACTER_LIMIT]
    return ""


def judged_fault(title: object, body: str, diff: str) -> str | None:
    """Return the judge's reason to refuse a pull request, or None when it passes or gets no verdict.

    Args:
        title: The pull request title.
        body: The body text.
        diff: The stat and patch against the base.
    """
    data = json.dumps({"title": title, "body": body, "diff": diff}, ensure_ascii=False)
    prompt = judge.JUDGE_PROMPT_TEMPLATE.replace(judge.DATA_PLACEHOLDER, data)
    claude_path = shutil.which(CLAUDE_EXECUTABLE_NAME) or CLAUDE_EXECUTABLE_NAME
    all_words = [*judge_command(claude_path), *judge.ALL_MODEL_WORDS]
    with tempfile.TemporaryDirectory() as empty_folder:
        answer = _child_stdout(all_words, empty_folder, judge.JUDGE_TIMEOUT_SECONDS, prompt)
    if answer is None:
        return None
    try:
        verdict_text = json.loads(answer)["result"]
        fence_match = ANSWER_FENCE_PATTERN.match(verdict_text)
        verdict = json.loads(fence_match.group(1) if fence_match else verdict_text)
        return None if verdict["ok"] else str(verdict["reason"])
    except (ValueError, KeyError, TypeError) as error:
        log_no_verdict(judge.NO_ANSWER_LOG_TEMPLATE.format(program="judge", error=repr(error)))
        return None


def decision_for(all_payload_fields: dict[str, object]) -> dict[str, object] | None:
    """Return a deny when the judge faults a pull request the call opens, or None to let it run.

    ::

        a list filter and a download command in one diff             -> deny, "... Split them ..."
        the same, body holds "Pull request points exception: <why>"  -> None, with no model call
        CLAUDE_PULL_REQUEST_JUDGE=off, or no pull request opened     -> None, with no model call

    Args:
        all_payload_fields: The parsed PreToolUse input.
    """
    if os.environ.get(judge.SWITCH_ENVIRONMENT_VARIABLE) == judge.SWITCH_OFF:
        return None
    command = dedupe.shell_command(all_payload_fields) or ""
    if sys.platform == judge.WINDOWS_PLATFORM:
        command = judge.GIT_BASH_DRIVE_PATTERN.sub(r"\1:/", command)
    for each_fields, each_folder in _all_opened(all_payload_fields, command):
        body = str(each_fields.get("body") or judge.COMMAND_SUBSTITUTION)
        if judge.COMMAND_SUBSTITUTION in body:
            body = judge.UNREAD_BODY_TEXT + command
        if judge.EXCEPTION_PATTERN.search(body):
            continue
        switched_branch = next(reversed(judge.SWITCH_PATTERN.findall(command)), None)
        head = each_fields.get("head") or switched_branch
        diff = _diff_text(each_fields.get("base"), head, each_folder)
        fault = judged_fault(each_fields.get("title"), body, diff) if diff else None
        if fault is not None:
            return deny_decision(judge.DENY_REASON_TEMPLATE.format(reason=fault))
    return None


def main() -> int:
    """Read one payload, print a deny when needed, and exit zero."""
    return print_decision_from_stdin(decision_for)


if __name__ == "__main__":
    sys.exit(main())
