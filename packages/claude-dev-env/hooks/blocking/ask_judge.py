#!/usr/bin/env python3
"""PreToolUse judge for every message to the user, with nothing of its own shown to them.

A ``prompt`` hook that blocks prints its whole prompt into the chat. This
command hook asks the same two questions of the ``claude`` judge and answers::

    ask to spend held credits -> deny, before any judge runs
    needless ask         -> deny, with the judge's one-line reason
    claim with no source -> allow, the reason as additionalContext for the agent
    no ask verdict, the message asks for something -> deny once for each prompt, with the needed-ask list
    no ask verdict, any other message or a later ask -> allow, a self-check reminder as additionalContext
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
from open_tasks_transcript import replayed_transcript
from user_step_wording import asks_the_user

from harness.model_judge import judge_executable
from harness.user_messages import user_facing_text
from hooks_constants.ask_judge_constants import (
    ALL_ASKING_UPDATE_TYPES,
    ALL_VERDICT_SCHEMA_FLAGS,
    ANSWERS_KEY,
    ASK_CHECK_NAME,
    CLAIM_CHECK_NAME,
    CLAIM_SOURCE_PROMPT,
    CREDIT_AMOUNT_PATTERN,
    CREDIT_ASK_PATTERN,
    CREDIT_DENY_TEMPLATE,
    CREDIT_MARK,
    HOOK_INPUT_PLACEHOLDER,
    JUDGE_DECIDES_PATTERN,
    JUDGE_NAME_TEMPLATE,
    JUDGE_TIMEOUT_SECONDS,
    MISSING_REASON,
    NEEDED_ASK_PROMPT,
    NO_VERDICT_LOG_MESSAGE,
    QUESTION_TEXT_KEY,
    QUESTIONS_KEY,
    QUOTED_PATTERN,
    REASON_PARAGRAPH_SEPARATOR,
    REASON_WORD_SEPARATOR,
    SELF_CHECK_REMINDER,
    TITLE_KEY,
    UNJUDGED_ASK_CONTEXT,
    UNJUDGED_ASK_MARKER_NAME,
    UNJUDGED_ASK_REASON,
    UPDATE_TYPE_KEY,
    VERDICT_OPENING_PATTERN,
    VERDICT_PASS_KEY,
    VERDICT_REASON_KEY,
)
from hooks_constants.once_per_session_constants import TRANSCRIPT_PATH_KEY
from hooks_constants.tool_names import ALL_QUESTION_TOOL_NAMES, ASK_USER_QUESTION_TOOL_NAME
from once_per_session import claim_turn_showing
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


def unjudged_ask_reason(hook_input: str) -> str | None:
    """Return the refusal for a message that asks the user for something and has no verdict, once for each prompt.

    ::

        "Reply ready and I'll start its checks."  first ask since the newest prompt -> UNJUDGED_ASK_REASON
        the same or a reworded ask after that     -> None, the agent checked it
        "The fix is merged."                      -> None, nothing is asked
    """
    try:
        all_hook_fields = json.loads(hook_input)
        all_untitled_fields = {**all_hook_fields["tool_input"], TITLE_KEY: None}
        is_ask = (
            all_hook_fields["tool_name"] in ALL_QUESTION_TOOL_NAMES
            or all_untitled_fields.get(UPDATE_TYPE_KEY) in ALL_ASKING_UPDATE_TYPES
            or asks_the_user(user_facing_text(all_untitled_fields))
        )
    except (ValueError, KeyError, TypeError, RecursionError):
        return None
    if not is_ask:
        return None
    prompt_key = str(replayed_transcript(all_hook_fields.get(TRANSCRIPT_PATH_KEY)).prompt_count)
    is_first_ask = claim_turn_showing(UNJUDGED_ASK_MARKER_NAME, all_hook_fields, prompt_key)
    return UNJUDGED_ASK_REASON if is_first_ask is True else None


def credit_ask_answer(hook_input: str) -> dict[str, object] | None:
    """Return the deny for an ask to spend credits the user already has, else None.

    ::

        "Want me to run it? It costs 36 credits."            -> deny, quoting the question
        "Flow is out of credits. Should I buy 500 credits?"  -> None, a new charge
    """
    try:
        tool_input = json.loads(hook_input)["tool_input"]
    except (ValueError, KeyError, TypeError, RecursionError):
        return None
    message_text = QUOTED_PATTERN.sub("", user_facing_text(tool_input))
    credit_ask = CREDIT_ASK_PATTERN.search(CREDIT_AMOUNT_PATTERN.sub(rf"{CREDIT_MARK}\g<0>", message_text))
    if credit_ask is None or JUDGE_DECIDES_PATTERN.search(message_text):
        return None
    phrase = credit_ask.group().replace(CREDIT_MARK, "").strip()
    return hook_answer(CREDIT_DENY_TEMPLATE.format(phrase=phrase), None)


def main() -> None:
    """Judge the hook input on stdin and print the answer, if there is one."""
    hook_input = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    settled_answer = started_session_answer(hook_input) or credit_ask_answer(hook_input)
    if settled_answer is not None:
        sys.stdout.write(json.dumps(settled_answer))
        return
    claude_path = judge_executable()
    with ThreadPoolExecutor() as each_pool:
        all_answers = each_pool.map(
            lambda each_prompt, each_check: None if claude_path is None else model_answer(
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
        ask_reason = unjudged_ask_reason(hook_input)
        agent_note = SELF_CHECK_REMINDER if ask_reason is None else UNJUDGED_ASK_CONTEXT
        claim_reason = REASON_PARAGRAPH_SEPARATOR.join(filter(None, (claim_reason, agent_note)))
    answer = hook_answer(ask_reason, claim_reason)
    if answer is not None:
        sys.stdout.write(json.dumps(answer))


if __name__ == "__main__":
    main()
