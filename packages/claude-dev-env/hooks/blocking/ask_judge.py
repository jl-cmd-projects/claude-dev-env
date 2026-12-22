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
from hooks_constants.ask_judge_constants import (
    ANSWER_END_PATTERN,
    ANSWER_QUOTING_RULE,
    ASK_CHECK_NAME,
    ASK_WORDING_PATTERN,
    BROKEN_ANSWER_TAIL_PATTERN,
    BROKEN_REASON_PATTERN,
    CLAIM_CHECK_NAME,
    CLAIM_SOURCE_PROMPT,
    FAILING_ANSWER_PATTERN,
    HELD_ASK_REASON,
    HELD_ASKS_FOLDER_NAME,
    HOOK_INPUT_PLACEHOLDER,
    JUDGE_NAME_TEMPLATE,
    JUDGE_TIMEOUT_SECONDS,
    LINE_OPENING_PATTERN,
    LINE_OPENING_VERDICT_PATTERN,
    MISSING_REASON,
    NEEDED_ASK_PROMPT,
    NO_VERDICT_LOG_MESSAGE,
    OBJECT_AT_END_PATTERN,
    QUOTED_OR_LINKED_PATTERN,
    SELF_CHECK_REMINDER,
    TEXT_VALUE_SEPARATOR,
    REASON_WORD_SEPARATOR,
    VERDICT_PASS_KEY,
    VERDICT_REASON_KEY,
)


def failure_reason(answer_text: str, check_name: str) -> str | None:
    """Return the reason of a failing verdict, or None for a pass or an unreadable answer."""
    verdict = _final_verdict(answer_text)
    if verdict is None:
        log_no_verdict(NO_VERDICT_LOG_MESSAGE, JUDGE_NAME_TEMPLATE.format(check=check_name))
        return None
    if verdict.get(VERDICT_PASS_KEY) is not False:
        return None
    reason = verdict.get(VERDICT_REASON_KEY)
    words = reason.split() if isinstance(reason, str) else []
    return REASON_WORD_SEPARATOR.join(words) or MISSING_REASON


def _text_values(tool_input: object) -> list[str]:
    if isinstance(tool_input, str):
        return [tool_input]
    if isinstance(tool_input, dict):
        tool_input = list(tool_input.values())
    if not isinstance(tool_input, list):
        return []
    return [each_text for each_part in tool_input for each_text in _text_values(each_part)]


def _held_ask_reason(hook_input: str) -> str | None:
    try:
        payload = json.loads(hook_input)
        message = json.dumps(payload["tool_input"], sort_keys=True)
        typed_text = TEXT_VALUE_SEPARATOR.join(_text_values(payload["tool_input"]))
        prose = re.sub(QUOTED_OR_LINKED_PATTERN, " ", typed_text, flags=re.DOTALL)
        if not re.search(ASK_WORDING_PATTERN, prose):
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


def _broken_reason(answer_text: str) -> str:
    reason_match = re.search(BROKEN_REASON_PATTERN, answer_text, re.DOTALL)
    words = reason_match.group(1).split() if reason_match else []
    return REASON_WORD_SEPARATOR.join(words) or MISSING_REASON


def _has_broken_failure(
    answer_text: str,
    has_verdict: bool,
    final_end: int,
    all_decoded_spans: list[range],
) -> bool:
    ends_on_an_object = re.search(OBJECT_AT_END_PATTERN, answer_text) is not None
    line_opening = re.compile(LINE_OPENING_VERDICT_PATTERN).search(answer_text, final_end)
    return (
        not has_verdict
        or re.search(BROKEN_ANSWER_TAIL_PATTERN, answer_text[final_end:]) is not None
    ) and any(
        each_match.start() >= final_end
        and not any(each_match.start() in each_span for each_span in all_decoded_spans)
        and (ends_on_an_object or (line_opening and line_opening.start() < each_match.start()))
        for each_match in re.finditer(FAILING_ANSWER_PATTERN, answer_text)
    )


def _final_verdict(answer_text: str) -> dict[str, object] | None:
    decoder = json.JSONDecoder()
    final_verdict = None
    final_start = 0
    final_end = 0
    all_decoded_spans: list[range] = []
    decoded_end = 0
    for each_start in (each_match.start() for each_match in re.finditer("{", answer_text)):
        if each_start < decoded_end:
            continue
        try:
            candidate, decoded_end = decoder.raw_decode(answer_text, each_start)
        except (ValueError, RecursionError):
            continue
        all_decoded_spans.append(range(each_start, decoded_end))
        if isinstance(candidate, dict) and VERDICT_PASS_KEY in candidate:
            final_verdict, final_start, final_end = candidate, each_start, decoded_end
    answer_tail = answer_text[final_end:]
    is_quoted_failure = (
        final_verdict is not None
        and final_verdict[VERDICT_PASS_KEY] is False
        and not re.search(LINE_OPENING_PATTERN + r"\Z", answer_text[:final_start])
        and not re.fullmatch(ANSWER_END_PATTERN, answer_tail)
    )
    if _has_broken_failure(answer_text, final_verdict is not None, final_end, all_decoded_spans):
        return {VERDICT_PASS_KEY: False, VERDICT_REASON_KEY: _broken_reason(answer_tail)}
    return None if is_quoted_failure else final_verdict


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
                judge_command(claude_path),
                each_prompt.replace(HOOK_INPUT_PLACEHOLDER, hook_input) + ANSWER_QUOTING_RULE,
                JUDGE_TIMEOUT_SECONDS,
                judge_name=JUDGE_NAME_TEMPLATE.format(check=each_check),
            ),
            (NEEDED_ASK_PROMPT, CLAIM_SOURCE_PROMPT),
            (ASK_CHECK_NAME, CLAIM_CHECK_NAME),
        )
        ask_reason, claim_reason = map(
            _judged_reason, (ASK_CHECK_NAME, CLAIM_CHECK_NAME), all_answers
        )
    answer = hook_answer(ask_reason, claim_reason)
    if answer is not None:
        sys.stdout.write(json.dumps(answer))


if __name__ == "__main__":
    main()
