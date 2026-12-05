"""Shape checks on the short top and the fold of one written handoff."""

import itertools
import re

from handoff_checks.config.constants import (
    ALL_FOLD_TITLES,
    ALL_IDENTIFIER_SHAPE_PATTERNS,
    CODE_FENCE_PATTERN,
    COUNTED_WORD_PATTERN,
    FLOWCHART_LINE_PATTERN,
    FOLD_OPEN_ATTRIBUTE_PATTERN,
    FOLD_OPEN_PATTERN,
    FOLD_SUMMARY,
    HEADING_MARK,
    MAX_OPENING_SENTENCES,
    MAX_SENTENCE_WORDS,
    MAX_TOP_WORDS,
    MERMAID_DIRECTIVE_START,
    MERMAID_INFO,
    MIN_OPENING_SENTENCES,
    NEWLINE,
    OPENING_END_PATTERN,
    OPENING_LINE_PATTERN,
    OUTER_FENCE_PATTERN,
    PREAMBLE_TITLE_PATTERN,
    SECTION_LINE_PATTERN,
    SENTENCE_BREAK_PATTERN,
    SUMMARY_MARKUP_PATTERN,
    TERM_PATTERN_TEMPLATE,
    WINDOWS_LINE_END,
    WORD_PATTERN,
)


def _title_line(line: str, title_line_pattern: str) -> tuple[str, str] | None:
    title_match = re.match(title_line_pattern, line, re.IGNORECASE)
    if not title_match:
        return None
    inline_body = title_match.group("rest") or ""
    marker = title_match.group("marker")
    is_title_set_apart = bool(
        title_match.group("separator") or HEADING_MARK in marker
    )
    if inline_body and not (marker.strip() and is_title_set_apart):
        return None
    return title_match.group("title").lower(), inline_body


def sections(handoff_text: str) -> tuple[str, list[tuple[str, str]]]:
    """Split a handoff into its preamble and its titled sections.

    ::

        "## What this does\\n\\nIt is slow.\\n\\n## The goal\\n\\np95 < 50 ms."
        -> ("## What this does\\n\\nIt is slow.", [("goal", "p95 < 50 ms.")])

    A section starts at a line that carries one of the five fold titles as
    a heading, a numbered point, a bold lead, or the title alone on its
    line. Text may follow the title of a heading, or a numbered or bold
    title that ends in a bold close, a full stop or a colon, so
    "1. Goal reached on the first try." starts no section. Title text is
    lowercased.

    Args:
        handoff_text: The handoff as the model wrote it.

    Returns:
        The text before the first section, then each section title with its body.
    """
    all_sections: list[tuple[str, list[str]]] = [("", [])]
    for each_line in handoff_text.splitlines():
        section_start = _title_line(each_line, SECTION_LINE_PATTERN)
        if section_start:
            all_sections.append((section_start[0], [section_start[1]]))
        else:
            all_sections[-1][1].append(each_line)
    return NEWLINE.join(all_sections[0][1]).strip(), [
        (each_title, NEWLINE.join(all_body_lines).strip())
        for each_title, all_body_lines in all_sections[1:]
    ]


def unwrapped(handoff_text: str) -> str:
    """Drop one code fence that wraps the whole reply.

    ::

        "```markdown\\n## What this does\\n...\\n```" -> "## What this does\\n..."

    A model sometimes hands the handoff over inside a fence for copying.
    The checks read the handoff inside it. A reply that is one mermaid
    fence stays as it is. Windows line ends become plain line feeds.

    Args:
        handoff_text: The reply as the model wrote it.

    Returns:
        The handoff with surrounding space and one wrapping fence removed.
    """
    stripped_text = handoff_text.replace(WINDOWS_LINE_END, NEWLINE).strip()
    wrapper_match = re.fullmatch(OUTER_FENCE_PATTERN, stripped_text, re.DOTALL)
    return wrapper_match.group("body").strip() if wrapper_match else stripped_text


def _top_text(handoff_body: str) -> str:
    fold_start = re.search(
        FOLD_OPEN_PATTERN, handoff_body, re.IGNORECASE | re.MULTILINE
    )
    return handoff_body[: fold_start.start()] if fold_start else handoff_body


def _is_statement_line(line: str) -> bool:
    return not re.match(OPENING_END_PATTERN, line)


def _opening_statement(top_text: str) -> str | None:
    all_lines = top_text.splitlines()
    for each_index, each_line in enumerate(all_lines):
        opening_title = _title_line(each_line, OPENING_LINE_PATTERN)
        if opening_title:
            all_statement_lines = itertools.takewhile(
                _is_statement_line, all_lines[each_index + 1 :]
            )
            return NEWLINE.join([opening_title[1], *all_statement_lines])
        if each_line.strip() and not re.match(PREAMBLE_TITLE_PATTERN, each_line):
            return None
    return None


def _word_count(text: str) -> int:
    return len(re.findall(COUNTED_WORD_PATTERN, text))


def _sentences(text: str) -> list[str]:
    return [
        each_sentence
        for each_sentence in re.split(SENTENCE_BREAK_PATTERN, text.strip())
        if re.search(WORD_PATTERN, each_sentence)
    ]


def _code_terms_found(each_case: dict, opening_statement: str) -> list[str]:
    all_terms = each_case["required_identifiers"] + each_case["plain_top_banned_terms"]
    all_found = [
        each_term
        for each_term in all_terms
        if re.search(
            TERM_PATTERN_TEMPLATE.format(term=re.escape(each_term)),
            opening_statement,
            re.IGNORECASE,
        )
    ]
    all_found.extend(
        each_pattern
        for each_pattern in ALL_IDENTIFIER_SHAPE_PATTERNS
        if re.search(each_pattern, opening_statement)
    )
    return all_found


def _opening_findings(each_case: dict, top_text: str) -> tuple[bool, dict]:
    maybe_statement = _opening_statement(top_text)
    opening_statement = maybe_statement or ""
    all_sentences = _sentences(opening_statement)
    longest_sentence_words = max(map(_word_count, all_sentences), default=0)
    all_code_terms = _code_terms_found(each_case, opening_statement)
    is_met = (
        maybe_statement is not None
        and MIN_OPENING_SENTENCES <= len(all_sentences) <= MAX_OPENING_SENTENCES
        and longest_sentence_words <= MAX_SENTENCE_WORDS
        and not all_code_terms
    )
    return is_met, {
        "opens_with_what_this_does": maybe_statement is not None,
        "opening_sentences": len(all_sentences),
        "longest_sentence_words": longest_sentence_words,
        "opening_code_terms": all_code_terms,
    }


def _first_drawing_line(fence_code: str) -> str:
    all_drawing_lines = [
        each_line.strip()
        for each_line in fence_code.splitlines()
        if each_line.strip()
        and not each_line.strip().startswith(MERMAID_DIRECTIVE_START)
    ]
    return all_drawing_lines[0] if all_drawing_lines else ""


def _mermaid_first_lines(top_text: str) -> list[str]:
    return [
        _first_drawing_line(each_fence.group("code"))
        for each_fence in re.finditer(
            CODE_FENCE_PATTERN, top_text, re.MULTILINE | re.DOTALL
        )
        if _is_mermaid_fence(each_fence)
    ]


def _is_mermaid_fence(fence_match: re.Match[str]) -> bool:
    return fence_match.group("info").strip().lower() == MERMAID_INFO


def _fence_text_counted(fence_match: re.Match[str]) -> str:
    return "" if _is_mermaid_fence(fence_match) else fence_match.group("code")


def _top_word_count(top_text: str) -> int:
    return _word_count(
        re.sub(
            CODE_FENCE_PATTERN,
            _fence_text_counted,
            top_text,
            flags=re.MULTILINE | re.DOTALL,
        )
    )


def _section_titles(text: str) -> list[str]:
    return [each_title for each_title, _ in sections(text)[1]]


def _summary_title(summary_markup: str) -> str:
    return re.sub(SUMMARY_MARKUP_PATTERN, "", summary_markup).strip().lower()


def _fold_findings(
    handoff_body: str, maybe_fold: re.Match[str] | None
) -> tuple[bool, dict]:
    fold_count = len(
        re.findall(FOLD_OPEN_PATTERN, handoff_body, re.IGNORECASE | re.MULTILINE)
    )
    if maybe_fold is None:
        return False, {
            "fold_count": fold_count,
            "fold_section_titles": [],
            "section_titles_outside_fold": _section_titles(handoff_body),
        }
    all_fold_titles = _section_titles(maybe_fold.group("body"))
    all_outside_titles = _section_titles(
        handoff_body[: maybe_fold.start()] + NEWLINE + handoff_body[maybe_fold.end() :]
    )
    is_met = (
        fold_count == 1
        and _summary_title(maybe_fold.group("summary")) == FOLD_SUMMARY
        and not re.search(
            FOLD_OPEN_ATTRIBUTE_PATTERN, maybe_fold.group("attributes"), re.IGNORECASE
        )
        and tuple(all_fold_titles) == ALL_FOLD_TITLES
        and not all_outside_titles
    )
    return is_met, {
        "fold_count": fold_count,
        "fold_section_titles": all_fold_titles,
        "section_titles_outside_fold": all_outside_titles,
    }


def short_top_findings(
    each_case: dict, handoff_body: str, maybe_fold: re.Match[str] | None
) -> tuple[dict, dict]:
    """Score the part of a handoff that its owner reads.

    ::

        "## What this does" + 2 plain sentences -> what_this_does True
        a mermaid fence, "flowchart TD"         -> flowchart True
        one "Full detail" fold, five sections   -> full_detail_fold True
        29 words above the fold, flowchart aside -> top_word_count True

    Words after the fold count toward the same 80-word limit. A summary
    wrapped in bold marks or tags reads as its plain text.

    Args:
        each_case: Controller labels for this session record.
        handoff_body: The handoff with any wrapping fence removed.
        maybe_fold: The match of the first whole fold, or None.

    Returns:
        The verdict of each short-top check, then the counts behind them.
    """
    top_text = _top_text(handoff_body)
    is_opening_met, opening_by_key = _opening_findings(each_case, top_text)
    all_mermaid_first_lines = _mermaid_first_lines(top_text)
    is_fold_met, fold_by_key = _fold_findings(handoff_body, maybe_fold)
    top_words = _top_word_count(top_text)
    words_after_fold = (
        _top_word_count(handoff_body[maybe_fold.end() :]) if maybe_fold else 0
    )
    verdict_by_check = {
        "what_this_does": is_opening_met,
        "flowchart": any(
            re.match(FLOWCHART_LINE_PATTERN, each_first_line)
            for each_first_line in all_mermaid_first_lines
        ),
        "full_detail_fold": is_fold_met,
        "top_word_count": top_words + words_after_fold <= MAX_TOP_WORDS,
    }
    return verdict_by_check, {
        **opening_by_key,
        "mermaid_first_lines": all_mermaid_first_lines,
        **fold_by_key,
        "top_words": top_words,
        "words_after_fold": words_after_fold,
    }
