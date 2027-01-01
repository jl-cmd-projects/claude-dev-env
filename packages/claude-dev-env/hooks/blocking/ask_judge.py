#!/usr/bin/env python3
"""PreToolUse judge for every message to the user, with nothing of its own shown to them.

A ``prompt`` hook that blocks prints its whole prompt into the chat. This
command hook asks the same two questions of the ``claude`` judge and answers::

    ask to spend held credits -> deny, before any judge runs
    needless ask         -> deny, with the judge's one-line reason
    claim with no source -> allow, the reason as additionalContext for the agent
    no ask verdict       -> allow, a self-check reminder as additionalContext for the agent
    ask passes, claim passes or has no verdict -> no output

In a session that another session started, an AskUserQuestion call gets the note
from ``started_session`` as every answer before any judge runs, so no card
reaches the user.
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from closing_reply_judge import judge_command, log_no_verdict, model_answer

from harness.model_judge import judge_executable
from harness.user_messages import user_facing_text
from hooks_constants.ask_judge_constants import (
    ALL_VERDICT_SCHEMA_FLAGS,
    ANSWERS_KEY,
    ASK_CHECK_NAME,
    CLAIM_CHECK_NAME,
    CLAIM_SOURCE_PROMPT,
    CREDIT_ASK_PATTERN,
    CREDIT_DENY_TEMPLATE,
    CREDIT_SPEND_PATTERN,
    HOOK_INPUT_PLACEHOLDER,
    JUDGE_NAME_TEMPLATE,
    JUDGE_TIMEOUT_SECONDS,
    MISSING_REASON,
    NEEDED_ASK_PROMPT,
    NEW_CHARGE_PATTERN,
    NO_VERDICT_LOG_MESSAGE,
    PERMISSION_PATTERN,
    PRICE_PATTERN,
    QUESTION_TEXT_KEY,
    QUESTIONS_KEY,
    QUOTED_PATTERN,
    REASON_PARAGRAPH_SEPARATOR,
    REASON_WORD_SEPARATOR,
    SELF_CHECK_REMINDER,
    SENTENCE_END_PATTERN,
    VERDICT_OPENING_PATTERN,
    VERDICT_PASS_KEY,
    VERDICT_REASON_KEY,
)
from hooks_constants.tool_names import ASK_USER_QUESTION_TOOL_NAME
from started_session import question_route_note


def _verdict(answer_text: str) -> dict[str, object] | None:
    """Return the verdict the answer opens with, or None when it opens with none or a second one follows.

    ::

        '{"ok": true} No "ok": false case applies.'             -> {"ok": True}
        '{"ok": true} {"ok": false, "reason": "Needless ask"}'  -> None
        'No verdict. The failure format is {"ok": false}.'      -> None
    """
    verdict_text = answer_text.lstrip()
    try:
        verdict, verdict_end = json.JSONDecoder().raw_decode(verdict_text)
    except (ValueError, RecursionError):
        return None
    if VERDICT_OPENING_PATTERN.search(verdict_text, verdict_end):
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


def started_session_answer(hook_input: str) -> dict[str, object] | None:
    """Return the answer to a question tool call in a session another session started, else None."""
    try:
        all_hook_fields = json.loads(hook_input)
        if all_hook_fields["tool_name"] != ASK_USER_QUESTION_TOOL_NAME:
            return None
        question_input = all_hook_fields["tool_input"]
        all_question_texts = [each_question[QUESTION_TEXT_KEY] for each_question in question_input[QUESTIONS_KEY]]
    except (ValueError, KeyError, TypeError, RecursionError):
        return None
    note = question_route_note(all_hook_fields)
    if note is None:
        return None
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "updatedInput": {**question_input, ANSWERS_KEY: dict.fromkeys(all_question_texts, note)},
        },
        "suppressOutput": True,
    }


def credit_ask_answer(hook_input: str) -> dict[str, object] | None:
    """Return the deny for an ask to spend credits the user already has, else None.

    It calls no model, so it holds where no ``claude`` is signed in::

        "Want me to run it? It costs 36 credits."            -> deny, quoting the question
        "Flow is out of credits. Should I buy 500 credits?"  -> None, a new charge
    """
    try:
        tool_input = json.loads(hook_input)["tool_input"]
        all_cards = [tool_input, *(tool_input.get(QUESTIONS_KEY) or [])]
        all_options = [each for card in all_cards if QUESTION_TEXT_KEY in card for each in card.get("options") or []]
        all_labels = [str(each_option.get("label")) for each_option in all_options]
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None
    message_text = QUOTED_PATTERN.sub("", user_facing_text(tool_input))
    if NEW_CHARGE_PATTERN.search(message_text):
        return None
    all_sentences = [each_part.strip() for each_part in SENTENCE_END_PATTERN.split(message_text)]
    all_asks = [
        each_sentence
        for before, each_sentence, after in zip(["", *all_sentences], all_sentences, [*all_sentences[1:], ""], strict=False)
        if CREDIT_ASK_PATTERN.match(each_sentence)
        or (PERMISSION_PATTERN.match(each_sentence) and (PRICE_PATTERN.search(before) or PRICE_PATTERN.search(after)))
    ] + list(filter(CREDIT_SPEND_PATTERN.match, all_labels))
    return hook_answer(CREDIT_DENY_TEMPLATE.format(phrase=all_asks[0]), None) if all_asks else None


def main() -> None:
    """Judge the hook input on stdin and print the answer, if there is one."""
    hook_input = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    settled_answer = started_session_answer(hook_input) or credit_ask_answer(hook_input)
    if settled_answer is not None:
        sys.stdout.write(json.dumps(settled_answer))
        return
    claude_path = judge_executable()
    if claude_path is None:
        sys.stdout.write(json.dumps(hook_answer(None, SELF_CHECK_REMINDER)))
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
        claim_reason = REASON_PARAGRAPH_SEPARATOR.join(filter(None, (claim_reason, SELF_CHECK_REMINDER)))
    answer = hook_answer(ask_reason, claim_reason)
    if answer is not None:
        sys.stdout.write(json.dumps(answer))


if __name__ == "__main__":
    main()
