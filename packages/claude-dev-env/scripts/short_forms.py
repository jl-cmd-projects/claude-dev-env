"""Find short forms and identifiers in prose a person reads.

A reader who asked for plain words gets every short form spelled out and
every thing named by what it does. This module reports what slips through::

    all_hits = find_short_forms("PR 01a took 943s.\\n")
    ok: [each_hit[:2] for each_hit in all_hits] == [(1, 1), (1, 13)]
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
    ALL_SKIPPABLE_EXPANSION_WORDS,
    ALL_PATH_LEAD_CHARACTERS,
    BLANK_CHARACTER,
    CLOSING_KEYWORD_PATTERN,
    CODE_SPAN_KIND,
    CODE_SPAN_PATTERN,
    DECADE_LEAD_PATTERN,
    DECADE_LEAD_WINDOW,
    DECADE_PATTERN,
    DURATION_NOUN_AFTER_PATTERN,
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
    MAXIMUM_EXPANSION_LETTER_COUNT,
    MINIMUM_EXPANSION_WORD_COUNT,
    MINIMUM_PLURAL_SHORT_FORM_LENGTH,
    NON_LETTER_PATTERN,
    NUMBER_SIGN_KIND,
    NUMBER_SIGN_PATTERN,
    OPEN_FOLD_ATTRIBUTE_PATTERN,
    PATH_CANDIDATE_PATTERN,
    PATH_EXTENSION_PATTERN,
    PATH_KIND,
    REPEATED_LETTER_PATTERN,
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
    WORD_PART_SEPARATOR_PATTERN,
)

MessageFor = Callable[[re.Match[str]], "str | None"]


def _blanked(text: str) -> str:
    return "".join(
        each_character if each_character == LINE_SEPARATOR else BLANK_CHARACTER
        for each_character in text
    )


def _blank_matches(pattern: re.Pattern[str], text: str) -> str:
    return pattern.sub(lambda each_match: _blanked(each_match.group(0)), text)


def _fence_after(line: str, open_fence: str) -> tuple[str, bool]:
    fence_match = FENCE_PATTERN.match(line)
    if fence_match is None:
        return open_fence, bool(open_fence)
    marker = fence_match.group("marker")
    if not open_fence:
        return marker, True
    is_closing = (
        marker[0] == open_fence[0]
        and len(marker) >= len(open_fence)
        and not fence_match.group("info").strip()
    )
    return ("" if is_closing else open_fence), True


def _without_fences_and_quotes(document_text: str) -> str:
    all_kept_lines: list[str] = []
    open_fence = ""
    for each_line in document_text.split(LINE_SEPARATOR):
        open_fence, is_hidden = _fence_after(each_line, open_fence)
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
        all_open_folds_closed.append(
            not OPEN_FOLD_ATTRIBUTE_PATTERN.search(tag.group(0))
        )
    elif all_open_folds_closed:
        all_open_folds_closed.pop()
    return is_inside_summary


def _unpaired_open_indexes(all_tags: list[re.Match[str]]) -> set[int]:
    all_open_indexes: list[int] = []
    for each_index, each_tag in enumerate(all_tags):
        is_details = each_tag.group("name").lower() != SUMMARY_TAG_NAME
        is_closing = bool(each_tag.group("closing"))
        if is_details and not is_closing:
            all_open_indexes.append(each_index)
        if is_details and is_closing and all_open_indexes:
            all_open_indexes.pop()
    return set(all_open_indexes)


def _matched_fold_tags(document_text: str) -> list[re.Match[str]]:
    all_tags = list(
        FOLD_TAG_PATTERN.finditer(_blank_matches(CODE_SPAN_PATTERN, document_text))
    )
    all_dropped_indexes = _unpaired_open_indexes(all_tags)
    return [
        each_tag
        for each_index, each_tag in enumerate(all_tags)
        if each_index not in all_dropped_indexes
    ]


def _without_closed_folds(document_text: str) -> str:
    all_pieces: list[str] = []
    all_open_folds_closed: list[bool] = []
    is_inside_summary = False
    position = 0
    for each_tag in _matched_fold_tags(document_text):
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
    return bool(PATH_EXTENSION_PATTERN.search(candidate))


def _letter_counts_for_word(word: str, letters: str, start: int) -> list[int]:
    lowered_word = word.lower()
    lowered_letters = letters.lower()
    if start >= len(letters) or lowered_word[:1] != lowered_letters[start]:
        return []
    all_counts = [1]
    position = 1
    for each_letter_index in range(start + 1, len(letters)):
        position = lowered_word.find(lowered_letters[each_letter_index], position) + 1
        if not position:
            break
        all_counts.append(each_letter_index - start + 1)
    return all_counts


def _words_spell(all_words: list[str], letters: str) -> bool:
    all_reachable_starts = {0}
    for each_word in all_words:
        all_reachable_starts = {
            each_start + each_count
            for each_start in all_reachable_starts
            for each_count in _letter_counts_for_word(each_word, letters, each_start)
        }
    return len(letters) in all_reachable_starts


def _expansion_letters(short_form: str) -> str:
    with_repeats = REPEATED_LETTER_PATTERN.sub(
        lambda each_match: each_match.group("letter") * int(each_match.group("count")),
        _short_form_base(short_form),
    )
    return NON_LETTER_PATTERN.sub("", with_repeats)


def _spells_out(words_text: str, short_form: str, is_words_first: bool) -> bool:
    letters = _expansion_letters(short_form)
    if len(letters) > MAXIMUM_EXPANSION_LETTER_COUNT:
        return False
    all_words = [
        each_part
        for each_part in WORD_PART_SEPARATOR_PATTERN.split(words_text)
        if each_part
    ]
    all_candidates = [
        all_words[-each_count:] if is_words_first else all_words[:each_count]
        for each_count in range(MINIMUM_EXPANSION_WORD_COUNT, len(all_words) + 1)
    ]
    for each_candidate in all_candidates:
        all_content_words = [
            each_word
            for each_word in each_candidate
            if each_word.lower() not in ALL_SKIPPABLE_EXPANSION_WORDS
        ]
        if len(all_content_words) < MINIMUM_EXPANSION_WORD_COUNT:
            continue
        if _words_spell(each_candidate, letters) or _words_spell(
            all_content_words, letters
        ):
            return True
    return False


def _short_form_base(token: str) -> str:
    if len(token) >= MINIMUM_PLURAL_SHORT_FORM_LENGTH and token.endswith("s"):
        return token[:-1]
    return token


def _definition_offsets(prose_text: str) -> dict[str, int]:
    all_offsets_by_base: dict[str, int] = {}
    all_definitions = [
        *(
            each_match
            for each_match in SPELLED_AFTER_PATTERN.finditer(prose_text)
            if _spells_out(each_match.group("words"), each_match.group("short"), False)
        ),
        *(
            each_match
            for each_match in SPELLED_BEFORE_PATTERN.finditer(prose_text)
            if _spells_out(each_match.group("words"), each_match.group("short"), True)
        ),
    ]
    for each_match in sorted(all_definitions, key=lambda each: each.start("short")):
        all_offsets_by_base.setdefault(
            _short_form_base(each_match.group("short")), each_match.start("short")
        )
    return all_offsets_by_base


def _short_form_message(all_offsets_by_base: dict[str, int]) -> MessageFor:
    def _message_for(candidate: re.Match[str]) -> str | None:
        base = _short_form_base(candidate.group("short"))
        is_defined = (
            base not in ALL_NEVER_DEFINED_SHORT_FORMS
            and all_offsets_by_base.get(base, len(candidate.string))
            <= candidate.start()
        )
        if base in ALL_ALLOWED_SHORT_FORMS or is_defined:
            return None
        return f"{SHORT_FORM_RULE}: {candidate.group('short')}"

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


def _time_unit_message(candidate: re.Match[str]) -> str | None:
    lead_text = candidate.string[
        max(0, candidate.start() - DECADE_LEAD_WINDOW) : candidate.start()
    ]
    follow_text = candidate.string[
        candidate.end() : candidate.end() + DECADE_LEAD_WINDOW
    ]
    is_decade = (
        bool(DECADE_PATTERN.fullmatch(candidate.group(0)))
        and bool(DECADE_LEAD_PATTERN.search(lead_text))
        and not DURATION_NOUN_AFTER_PATTERN.match(follow_text)
    )
    if is_decade:
        return None
    return f"{TIME_UNIT_RULE}: {candidate.group(0)}"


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
        (TIME_UNIT_PATTERN, _time_unit_message),
        (SHORT_FORM_PATTERN, _short_form_message(_definition_offsets(prose_text))),
    ]


def _line_starts(document_text: str) -> list[int]:
    return [0] + [
        each_match.end() for each_match in re.finditer(LINE_SEPARATOR, document_text)
    ]


def _line_and_column(all_line_starts: list[int], offset: int) -> tuple[int, int]:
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
    all_line_starts = _line_starts(document_text)
    return sorted(
        (*_line_and_column(all_line_starts, each_offset), each_message)
        for each_offset, each_message in all_offset_hits
    )
