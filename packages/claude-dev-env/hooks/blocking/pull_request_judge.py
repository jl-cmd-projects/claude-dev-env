"""Have a model read a pull request before it opens, and refuse a second item, unit test bloat, or a missing proof.

The hook runs ``git diff`` itself and hands the title, body and diff to one
``claude -p`` call with no tools. An ``agent`` hook may read no file outside
the working folder, so it refused a good pull request whose body file sat in a
temporary folder, and it let a pull request open when it ran out of time.

The judge answers only fault codes, and each code maps to one fixed sentence,
so no text the model writes reaches the agent. A judge that is not signed in,
times out, cannot start, or answers in another shape or with an unknown code lets the call
through and leaves one fixed line in ``~/.claude/logs/closing-reply-judge.log``.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

hooks_directory = str(Path(__file__).resolve().parent.parent)
for each_directory in (hooks_directory, str(Path(__file__).resolve().parent)):
    if each_directory not in sys.path:
        sys.path.insert(0, each_directory)

from blocking.closing_reply_judge_child import child_environment, judge_command, log_no_verdict
from blocking.gate_run_reads import ReadSlice, child_stdout
from blocking.pr_lifecycle_skill_gate import deny_decision
from blocking.pull_request_openings import all_openings, diff_against_base
from hooks_constants import pull_request_judge_constants as judge
from harness.model_judge import judge_executable
from hooks_constants.closing_reply_judge_constants import ANSWER_FENCE_PATTERN, NOT_SIGNED_IN_REASON
from hooks_constants.pre_tool_use_stdin import print_decision_from_stdin
from hooks_constants.pull_request_openings_constants import OWN_CALL_REASON


def _sentences_for(answer: str | None) -> str | None:
    try:
        verdict_text = json.loads(answer or "")["result"]
        fence_match = ANSWER_FENCE_PATTERN.match(verdict_text)
        verdict = json.loads(fence_match.group(1) if fence_match else verdict_text)
        all_faults = verdict[judge.FAULTS_KEY]
    except (ValueError, KeyError, TypeError, RecursionError):
        all_faults = None
    if not isinstance(all_faults, list) or not all(
        isinstance(each_fault, str) and each_fault in judge.SENTENCE_BY_FAULT
        for each_fault in all_faults
    ):
        log_no_verdict(judge.NO_VERDICT_LOG_LINE)
        return None
    all_sentences = [
        each_sentence
        for each_fault, each_sentence in judge.SENTENCE_BY_FAULT.items()
        if each_fault in all_faults
    ]
    return judge.SENTENCE_SEPARATOR.join(all_sentences) or None


def judged_fault(title: str, body: str, diff: str) -> str | None:
    """Return fixed sentences for the faults the judge names, or None when it passes or gets no verdict.

    The judge answers only codes from ``SENTENCE_BY_FAULT``, and no text it writes reaches the agent.

    Args:
        title: The pull request title.
        body: The body text.
        diff: The stat and patch against the base.
    """
    data = json.dumps({"title": title, "body": body, "diff": diff}, ensure_ascii=False)
    prompt = judge.JUDGE_PROMPT_TEMPLATE.replace(judge.DATA_PLACEHOLDER, data)
    claude_path = judge_executable()
    if claude_path is None:
        log_no_verdict(NOT_SIGNED_IN_REASON)
        return None
    all_words = [*judge_command(claude_path), *judge.ALL_MODEL_WORDS]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as empty_folder:
        answer = child_stdout(
            all_words,
            judge.JUDGE_TIMEOUT_SECONDS,
            ReadSlice.FOLLOWUP,
            empty_folder,
            child_environment(),
            prompt,
        )
    return _sentences_for(answer)


def decision_for(all_payload_fields: dict[str, object]) -> dict[str, object] | None:
    """Return a deny when the judge faults a pull request the call opens, or None to let it run.

    ::

        a list filter and a download command in one diff             -> deny, "... Split them ..."
        the same, body holds "Pull request points exception: <why>"  -> None, with no model call
        CLAUDE_PULL_REQUEST_JUDGE=off, or no pull request opened     -> None, with no model call
        a body the hook cannot read, or a tool head it cannot diff   -> deny, with no model call

    Args:
        all_payload_fields: The parsed PreToolUse input.
    """
    if os.environ.get(judge.SWITCH_ENVIRONMENT_VARIABLE) == judge.SWITCH_OFF:
        return None
    for each_opening in all_openings(all_payload_fields):
        if not each_opening.is_readable:
            return deny_decision(OWN_CALL_REASON)
        if not each_opening.is_body_read:
            return deny_decision(judge.UNREAD_BODY_REASON)
        if judge.EXCEPTION_PATTERN.search(each_opening.body):
            continue
        full_diff = diff_against_base(each_opening, judge.ALL_DIFF_WORDS)
        if full_diff is None and each_opening.is_pushed:
            return deny_decision(judge.UNREAD_CHANGE_REASON)
        diff = (full_diff or "")[: judge.DIFF_CHARACTER_LIMIT]
        fault = (
            judged_fault(each_opening.title, each_opening.body[: judge.BODY_CHARACTER_LIMIT], diff)
            if diff
            else None
        )
        if fault is not None:
            return deny_decision(judge.DENY_REASON_TEMPLATE.format(reason=fault))
    return None


def main() -> int:
    """Read one payload, print a deny when needed, and exit zero."""
    return print_decision_from_stdin(decision_for)


if __name__ == "__main__":
    sys.exit(main())
