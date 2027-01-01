"""Find an ask about spending credits the user already has, with no model call.

The ask judge needs a signed-in ``claude``, and a cloud container has none, so
this check holds the rule there. Quoted text is left out first::

    "Spend up to 290 Flow credits on testing the template?"  -> that sentence
    "Flow credits still wait for your yes."                  -> that sentence
    "Want me to run it? It costs 36 credits."                -> the question
    "Flow is out of credits. Should I buy 500 credits?"      -> None, a new charge
    "I used 36 credits. Should the sky be darker?"           -> None, no credit ask
"""

from __future__ import annotations

from collections.abc import Iterator
from itertools import pairwise

from harness.user_messages import user_facing_text
from hooks_constants.held_credit_ask_constants import (
    CLOSING_MARKS,
    CREDIT_PATTERN,
    GO_AHEAD_PATTERN,
    LABEL_FIELD_NAME,
    LOOK_BACK_PATTERN,
    NEW_CHARGE_PATTERN,
    OPTIONS_FIELD_NAME,
    PERMISSION_PATTERN,
    PRICE_PATTERN,
    QUESTION_FIELD_NAME,
    QUESTION_MARK,
    QUESTIONS_FIELD_NAME,
    QUOTED_PATTERN,
    SENTENCE_END_PATTERN,
    SPEND_PATTERN,
    SPENT_PATTERN,
)


def _names_credit_spend(text: str) -> bool:
    return CREDIT_PATTERN.search(text) is not None and SPEND_PATTERN.search(text) is not None


def _is_question(sentence: str) -> bool:
    return sentence.rstrip(CLOSING_MARKS).endswith(QUESTION_MARK)


def _is_credit_ask(sentence: str) -> bool:
    if _is_question(sentence):
        return _names_credit_spend(sentence) and LOOK_BACK_PATTERN.search(sentence) is None
    return (
        CREDIT_PATTERN.search(sentence) is not None
        and GO_AHEAD_PATTERN.search(sentence) is not None
        and SPENT_PATTERN.search(sentence) is None
    )


def _is_priced_ask(question: str, neighbor: str) -> bool:
    return (
        _is_question(question)
        and PERMISSION_PATTERN.search(question) is not None
        and PRICE_PATTERN.search(neighbor) is not None
    )


def _dicts_in(field_value: object) -> list[dict[str, object]]:
    if not isinstance(field_value, list):
        return []
    return [each_item for each_item in field_value if isinstance(each_item, dict)]


def _option_labels(all_tool_input_fields: object) -> Iterator[str]:
    if not isinstance(all_tool_input_fields, dict):
        return
    for each_card in [all_tool_input_fields, *_dicts_in(all_tool_input_fields.get(QUESTIONS_FIELD_NAME))]:
        if QUESTION_FIELD_NAME in each_card:
            all_options = _dicts_in(each_card.get(OPTIONS_FIELD_NAME))
            yield from (str(each_option.get(LABEL_FIELD_NAME)) for each_option in all_options)


def held_credit_ask(all_tool_input_fields: object) -> str | None:
    """Return the sentence or option label that asks about spending held credits, or None."""
    message_text = QUOTED_PATTERN.sub("", user_facing_text(all_tool_input_fields))
    if NEW_CHARGE_PATTERN.search(message_text):
        return None
    all_sentences = [each_part.strip() for each_part in SENTENCE_END_PATTERN.split(message_text)]
    for each_sentence in filter(_is_credit_ask, all_sentences):
        return each_sentence
    for each_first, each_second in pairwise(all_sentences):
        if _is_priced_ask(each_first, each_second):
            return each_first
        if _is_priced_ask(each_second, each_first):
            return each_second
    return next(filter(_names_credit_spend, _option_labels(all_tool_input_fields)), None)
