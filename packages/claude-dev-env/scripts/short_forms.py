"""Find short forms and identifiers in prose a person reads.

A reader who asked for plain words gets every short form spelled out and
every thing named by what it does. This module reports what slips through::

    all_hits = find_short_forms("PR 01a took 943s.\\n")
    ok: all_hits == [(1, 1, "short-form: PR"), (1, 13, "time-unit: 943s")]
    ok: find_short_forms("Pull request 12646 took 943 seconds.\\n") == []

Fenced code, closed folds, block quotes, web addresses and link targets are
exempt, because the reader opens them only on purpose or they carry someone
else's words. The text of a fold's summary line stays checked, since the
reader sees it. Each finding blanks its span, so one token reports once.
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Callable

from dev_env_scripts_constants.short_form_constants import (
    ALL_ALLOWED_DOTTED_NAMES,
    ALL_ALLOWED_SHORT_FORMS,
    ALL_NEVER_DEFINED_SHORT_FORMS,
    ALL_PATH_LEAD_CHARACTERS,
    BLANK_CHARACTER,
    CLOSING_KEYWORD_PATTERN,
    CODE_SPAN_KIND,
    CODE_SPAN_PATTERN,
    FENCE_PATTERN,
    FILE_NAME_KIND,
    FILE_NAME_PATTERN,
    FOLD_TAG_PATTERN,
    HASH_KIND,
    HASH_PATTERN,
    HTML_TAG_PATTERN,
    IDENTIFIER_RULE,
    LINE_SEPARATOR,
    LINK_TARGET_PATTERN,
    MINIMUM_BARE_PATH_SLASH_COUNT,
    MINIMUM_PLURAL_SHORT_FORM_LENGTH,
    NUMBER_SIGN_KIND,
    NUMBER_SIGN_PATTERN,
    OPEN_FOLD_ATTRIBUTE,
    PATH_CANDIDATE_PATTERN,
    PATH_EXTENSION_PATTERN,
    PATH_KIND,
    SHORT_FORM_PATTERN,
    SHORT_FORM_RULE,
    SNAKE_CASE_KIND,
    SNAKE_CASE_PATTERN,
    SPELLED_AFTER_PATTERN,
    SPELLED_BEFORE_PATTERN,
    SUMMARY_TAG_NAME,
    TIME_UNIT_PATTERN,
    TIME_UNIT_RULE,
    URL_PATTERN,
)

MessageFor = Callable[[re.Match[str]], "str | None"]


def _blanked(text: str) -> str:
    return "".join(
        each_character if each_character == LINE_SEPARATOR else BLANK_CHARACTER
        for each_character in text
    )


def _blank_matches(pattern: re.Pattern[str], text: str) -> str:
    return pattern.sub(lambda each_match: _blanked(each_match.group(0)), text)


def _without_fences_and_quotes(document_text: str) -> str:
    all_kept_lines: list[str] = []
    is_inside_fence = False
    for each_line in document_text.split(LINE_SEPARATOR):
        is_fence_line = bool(FENCE_PATTERN.match(each_line))
        is_inside_fence = is_inside_fence != is_fence_line
        is_hidden = is_fence_line or is_inside_fence
        is_hidden = is_hidden or each_line.lstrip().startswith(">")
        all_kept_lines.append(_blanked(each_line) if is_hidden else each_line)
    return LINE_SEPARATOR.join(all_kept_lines)


def _fold_state_after(
    tag: re.Match[str], all_open_folds_closed: list[bool], is_inside_summary: bool
) -> bool:
    is_closing = bool(tag.group("closing"))
    if tag.group("name").lower() == SUMMARY_TAG_NAME:
        return not is_closing
    if not is_closing:
        all_open_folds_closed.append(OPEN_FOLD_ATTRIBUTE not in tag.group(0).lower())
    elif all_open_folds_closed:
        all_open_folds_closed.pop()
    return is_inside_summary


def _without_closed_folds(document_text: str) -> str:
    all_pieces: list[str] = []
    all_open_folds_closed: list[bool] = []
    is_inside_summary = False
    position = 0
    for each_tag in FOLD_TAG_PATTERN.finditer(document_text):
        piece = document_text[position : each_tag.start()]
        is_hidden = any(all_open_folds_closed) and not is_inside_summary
        all_pieces.append(_blanked(piece) if is_hidden else piece)
        all_pieces.append(each_tag.group(0))
        is_inside_summary = _fold_state_after(
            each_tag, all_open_folds_closed, is_inside_summary
        )
        position = each_tag.end()
    tail = document_text[position:]
    all_pieces.append(_blanked(tail) if any(all_open_folds_closed) else tail)
    return "".join(all_pieces)


def _is_path(candidate: str) -> bool:
    if not re.search(r"[A-Za-z]", candidate):
        return False
    if candidate.startswith(ALL_PATH_LEAD_CHARACTERS):
        return True
    has_many_slashes = candidate.count("/") >= MINIMUM_BARE_PATH_SLASH_COUNT
    return has_many_slashes or bool(PATH_EXTENSION_PATTERN.search(candidate))


def _short_form_base(token: str) -> str:
    if len(token) >= MINIMUM_PLURAL_SHORT_FORM_LENGTH and token.endswith("s"):
        return token[:-1]
    return token


def _definition_offsets(prose_text: str) -> dict[str, int]:
    all_offsets_by_base: dict[str, int] = {}
    all_definitions = [
        *SPELLED_AFTER_PATTERN.finditer(prose_text),
        *SPELLED_BEFORE_PATTERN.finditer(prose_text),
    ]
    for each_match in sorted(all_definitions, key=lambda each: each.start(1)):
        all_offsets_by_base.setdefault(
            _short_form_base(each_match.group(1)), each_match.start(1)
        )
    return all_offsets_by_base


def _short_form_message(all_offsets_by_base: dict[str, int]) -> MessageFor:
    def _message_for(short_form_match: re.Match[str]) -> str | None:
        base = _short_form_base(short_form_match.group(1))
        is_defined = (
            base not in ALL_NEVER_DEFINED_SHORT_FORMS
            and all_offsets_by_base.get(base, len(short_form_match.string))
            <= short_form_match.start()
        )
        if base in ALL_ALLOWED_SHORT_FORMS or is_defined:
            return None
        return f"{SHORT_FORM_RULE}: {short_form_match.group(1)}"

    return _message_for


def _scan(
    prose_text: str, pattern: re.Pattern[str], message_for: MessageFor
) -> tuple[str, list[tuple[int, str]]]:
    all_hits: list[tuple[int, str]] = []
    characters = list(prose_text)
    for each_match in pattern.finditer(prose_text):
        message = message_for(each_match)
        if message is None:
            continue
        all_hits.append((each_match.start(), message))
        characters[each_match.start() : each_match.end()] = _blanked(
            each_match.group(0)
        )
    return "".join(characters), all_hits


def _identifier(kind: str) -> MessageFor:
    return lambda _: f"{IDENTIFIER_RULE}: {kind}"


def _all_rules(prose_text: str) -> list[tuple[re.Pattern[str], MessageFor]]:
    return [
        (
            PATH_CANDIDATE_PATTERN,
            lambda each: (
                _identifier(PATH_KIND)(each) if _is_path(each.group(0)) else None
            ),
        ),
        (
            FILE_NAME_PATTERN,
            lambda each: (
                None
                if each.group(0) in ALL_ALLOWED_DOTTED_NAMES
                else _identifier(FILE_NAME_KIND)(each)
            ),
        ),
        (SNAKE_CASE_PATTERN, _identifier(SNAKE_CASE_KIND)),
        (HASH_PATTERN, _identifier(HASH_KIND)),
        (NUMBER_SIGN_PATTERN, _identifier(NUMBER_SIGN_KIND)),
        (TIME_UNIT_PATTERN, lambda each: f"{TIME_UNIT_RULE}: {each.group(0)}"),
        (SHORT_FORM_PATTERN, _short_form_message(_definition_offsets(prose_text))),
    ]


def _line_and_column(document_text: str, offset: int) -> tuple[int, int]:
    all_line_starts = [0] + [
        each_match.end() for each_match in re.finditer(LINE_SEPARATOR, document_text)
    ]
    line_index = bisect.bisect_right(all_line_starts, offset) - 1
    return line_index + 1, offset - all_line_starts[line_index] + 1


def find_short_forms(document_text: str) -> list[tuple[int, int, str]]:
    """Return each short form and identifier in prose a person reads.

    Args:
        document_text: Full draft or document source.

    Returns:
        Ordered ``(line number, column, message)`` triples, both 1-based.
    """
    prose_text = _without_closed_folds(_without_fences_and_quotes(document_text))
    for each_pattern in (URL_PATTERN, LINK_TARGET_PATTERN):
        prose_text = _blank_matches(each_pattern, prose_text)
    prose_text, all_offset_hits = _scan(
        prose_text, CODE_SPAN_PATTERN, _identifier(CODE_SPAN_KIND)
    )
    for each_pattern in (HTML_TAG_PATTERN, CLOSING_KEYWORD_PATTERN):
        prose_text = _blank_matches(each_pattern, prose_text)
    for each_pattern, each_message_for in _all_rules(prose_text):
        prose_text, all_rule_hits = _scan(prose_text, each_pattern, each_message_for)
        all_offset_hits.extend(all_rule_hits)
    return sorted(
        (*_line_and_column(document_text, each_offset), each_message)
        for each_offset, each_message in all_offset_hits
    )
