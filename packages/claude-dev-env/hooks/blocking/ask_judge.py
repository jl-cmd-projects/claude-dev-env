#!/usr/bin/env python3
"""PreToolUse judge for every message to the user, with nothing of its own shown to them.

A ``prompt`` hook that blocks prints its whole prompt into the chat. This
command hook asks the same two questions of the ``claude`` judge and answers::

    needless ask                  -> deny, with the judge's one-line reason
    claim with no source          -> allow, the reason as additionalContext for the agent
    both pass, or no judge answer -> no output
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from closing_reply_judge import judge_command, log_no_verdict, model_answer

from harness.model_judge import judge_executable
from harness.user_messages import user_facing_text
from hooks_constants.ask_judge_constants import (
    ALL_VERDICT_SCHEMA_FLAGS,
    ASK_CHECK_NAME,
    ASK_WORDING_PATTERN,
    CLAIM_CHECK_NAME,
    CLAIM_SOURCE_PROMPT,
    HELD_ASK_REASON,
    HELD_ASKS_FOLDER_NAME,
    HOOK_INPUT_PLACEHOLDER,
    JUDGE_NAME_TEMPLATE,
    JUDGE_TIMEOUT_SECONDS,
    MISSING_REASON,
    NEEDED_ASK_PROMPT,
    NO_VERDICT_LOG_MESSAGE,
    QUESTION_FIELD_NAMES,
    QUOTED_OR_LINKED_PATTERN,
    REASON_PARAGRAPH_SEPARATOR,
    REASON_WORD_SEPARATOR,
    SELF_CHECK_REMINDER,
    VERDICT_PASS_KEY,
    VERDICT_REASON_KEY,
)


def _verdict(answer_text: str) -> dict[str, object] | None:
    try:
        verdict = json.loads(answer_text)
    except (ValueError, RecursionError):
        return None
    if isinstance(verdict, dict) and isinstance(verdict.get(VERDICT_PASS_KEY), bool):
        return verdict
    return None


def failure_reason(answer_text: str, check_name: str) -> str | None:
    """Return the reason of a failing verdict, or None for a pass or an unreadable answer."""
    verdict = _verdict(answer_text)
    if verdict is None:
        log_no_verdict(NO_VERDICT_LOG_MESSAGE, JUDGE_NAME_TEMPLATE.format(check=check_name))
        return None
    if verdict[VERDICT_PASS_KEY]:
        return None
    reason = verdict.get(VERDICT_REASON_KEY)
    words = reason.split() if isinstance(reason, str) else []
    return REASON_WORD_SEPARATOR.join(words) or MISSING_REASON


def _held_ask_reason(hook_input: str) -> str | None:
    try:
        payload = json.loads(hook_input)
        message = json.dumps(payload["tool_input"], sort_keys=True)
        typed_text = user_facing_text(payload["tool_input"])
        prose = re.sub(QUOTED_OR_LINKED_PATTERN, " ", typed_text, flags=re.DOTALL)
        is_question_call = not QUESTION_FIELD_NAMES.isdisjoint(payload["tool_input"])
        if not is_question_call and not re.search(ASK_WORDING_PATTERN, prose):
            return None
        fingerprint = hashlib.sha256(f"{payload.get('session_id')}{message}".encode()).hexdigest()
        held_asks_folder = Path(tempfile.gettempdir()) / HELD_ASKS_FOLDER_NAME
        held_asks_folder.mkdir(exist_ok=True)
        (held_asks_folder / fingerprint).touch(exist_ok=False)
    except (ValueError, KeyError, TypeError, RecursionError, OSError):
        return None
    return HELD_ASK_REASON


def _judged_reason(check_name: str, answer_text: str | None) -> str | None:
    return None if answer_text is None else failure_reason(answer_text, check_name)


def hook_answer(ask_reason: str | None, claim_reason: str | None) -> dict[str, object] | None:
    """Return the PreToolUse answer for the two reasons, or None when both pass."""
    if ask_reason is None and claim_reason is None:
        return None
    specific_output: dict[str, object] = {"hookEventName": "PreToolUse"}
    if ask_reason is not None:
        specific_output["permissionDecision"] = "deny"
        specific_output["permissionDecisionReason"] = ask_reason
    if claim_reason is not None:
        specific_output["additionalContext"] = claim_reason
    return {"hookSpecificOutput": specific_output, "suppressOutput": True}


def main() -> None:
    """Judge the hook input on stdin and print the answer, if there is one."""
    claude_path = judge_executable()
    hook_input = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    if claude_path is None:
        sys.stdout.write(json.dumps(hook_answer(_held_ask_reason(hook_input), SELF_CHECK_REMINDER)))
        return
    with ThreadPoolExecutor() as each_pool:
        all_answers = each_pool.map(
            lambda each_prompt, each_check: model_answer(
                [*judge_command(claude_path), *ALL_VERDICT_SCHEMA_FLAGS],
                each_prompt.replace(HOOK_INPUT_PLACEHOLDER, hook_input),
                JUDGE_TIMEOUT_SECONDS,
                judge_name=JUDGE_NAME_TEMPLATE.format(check=each_check),
            ),
            (NEEDED_ASK_PROMPT, CLAIM_SOURCE_PROMPT),
            (ASK_CHECK_NAME, CLAIM_CHECK_NAME),
        )
        ask_answer, claim_answer = all_answers
    ask_reason = _judged_reason(ASK_CHECK_NAME, ask_answer)
    claim_reason = _judged_reason(CLAIM_CHECK_NAME, claim_answer)
    if ask_answer is None or _verdict(ask_answer) is None:
        ask_reason = _held_ask_reason(hook_input)
        claim_reason = REASON_PARAGRAPH_SEPARATOR.join(filter(None, (claim_reason, SELF_CHECK_REMINDER)))
    answer = hook_answer(ask_reason, claim_reason)
    if answer is not None:
        sys.stdout.write(json.dumps(answer))


if __name__ == "__main__":
    main()
