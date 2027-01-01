"""Find an ask about spending credits the user already has, with no model call.

The ask judge needs a signed-in ``claude``, and a cloud container has none, so
this check holds the rule there::

    "Spend up to 290 Flow credits on testing the template?"  -> that sentence
    "Flow credits still wait for your yes."                  -> that sentence
    "Flow is out of credits. Should I buy 500 credits?"      -> None, a new charge
    "I used 36 credits. Should the sky be darker?"           -> None, no credit ask
"""

from __future__ import annotations

from collections.abc import Iterator

from harness.user_messages import user_facing_text
from hooks_constants.held_credit_ask_constants import (
    CLOSING_MARKS,
    CREDIT_PATTERN,
    GO_AHEAD_PATTERN,
    LABEL_FIELD_NAME,
    NEW_CHARGE_PATTERN,
    OPTIONS_FIELD_NAME,
    QUESTION_FIELD_NAME,
    QUESTION_MARK,
    QUESTIONS_FIELD_NAME,
    SENTENCE_END_PATTERN,
    SPEND_PATTERN,
    SPENT_PATTERN,
)


def _names_credit_spend(text: str) -> bool:
    return CREDIT_PATTERN.search(text) is not None and SPEND_PATTERN.search(text) is not None


def _is_credit_ask(sentence: str) -> bool:
    if sentence.rstrip(CLOSING_MARKS).endswith(QUESTION_MARK):
        return _names_credit_spend(sentence)
    return (
        CREDIT_PATTERN.search(sentence) is not None
        and GO_AHEAD_PATTERN.search(sentence) is not None
        and SPENT_PATTERN.search(sentence) is None
    )


def _dicts_in(field_value: object) -> list[dict[str, object]]:
    return [each_item for each_item in field_value if isinstance(each_item, dict)] if isinstance(field_value, list) else []


def _option_labels(all_tool_input_fields: object) -> Iterator[str]:
    if not isinstance(all_tool_input_fields, dict):
        return
    for each_card in [all_tool_input_fields, *_dicts_in(all_tool_input_fields.get(QUESTIONS_FIELD_NAME))]:
        if QUESTION_FIELD_NAME in each_card:
            yield from (str(each_option.get(LABEL_FIELD_NAME)) for each_option in _dicts_in(each_card.get(OPTIONS_FIELD_NAME)))


def held_credit_ask(all_tool_input_fields: object) -> str | None:
    """Return the sentence or option label that asks about spending held credits, or None."""
    message_text = user_facing_text(all_tool_input_fields)
    if NEW_CHARGE_PATTERN.search(message_text):
        return None
    for each_sentence in SENTENCE_END_PATTERN.split(message_text):
        if _is_credit_ask(each_sentence.strip()):
            return each_sentence.strip()
    return next(filter(_names_credit_spend, _option_labels(all_tool_input_fields)), None)
