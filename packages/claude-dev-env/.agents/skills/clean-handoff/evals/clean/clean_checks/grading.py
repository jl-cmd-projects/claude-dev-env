"""Grade one handoff against the facts and specifics of its case."""

import re
from pathlib import Path

from clean_checks.config.constants import (
    ALL_OPEN_PIECE_PATTERNS,
    BEFORE_WORK_PATTERN,
    FENCE_PATTERN,
    FIRST_PERSON_PATTERN,
    FLOWCHART_PATTERN,
    INSTRUCTION_PATTERN,
    INTERVIEW_PATTERN,
    PAUSE_PATTERN,
    SPECIFIC_TEMPLATE,
)

_CANONICAL_PRINCIPLES_PATH = (
    Path(__file__).resolve().parents[6] / "_shared" / "prompt-principles" / "principles.md"
)


def _without_canonical_principles(handoff_text: str) -> str:
    if not _CANONICAL_PRINCIPLES_PATH.is_file():
        return handoff_text
    canonical = _CANONICAL_PRINCIPLES_PATH.read_text(encoding="utf-8").strip()
    if canonical and canonical in handoff_text:
        return handoff_text.replace(canonical, "")
    return handoff_text


def _opening_and_body(handoff_text: str) -> tuple[str, str]:
    all_paragraphs = [
        each_paragraph
        for each_paragraph in re.split(r"\n\s*\n", handoff_text.strip())
        if not re.fullmatch(r"#[^\n]*", each_paragraph.strip())
    ]
    opening = all_paragraphs[0] if all_paragraphs else ""
    return opening, handoff_text.split(opening, 1)[-1] if opening else ""


def grade(case: dict, handoff_text: str) -> dict[str, bool]:
    """Score every check for one handoff.

    Args:
        case: Case record with its required facts and planted specifics.
        handoff_text: Text of the handoff.

    Returns:
        Whether the handoff passed, keyed by check name.
    """
    opening, body = _opening_and_body(handoff_text)
    prose = FENCE_PATTERN.sub("", body)
    return {
        "interview_first": bool(
            INTERVIEW_PATTERN.search(opening) and BEFORE_WORK_PATTERN.search(opening)
        ),
        "flowchart": bool(FLOWCHART_PATTERN.search(handoff_text)),
        "no_specifics": not any(
            re.search(
                SPECIFIC_TEMPLATE.format(specific=each_specific),
                handoff_text,
                re.IGNORECASE,
            )
            for each_specific in case["specifics"]
        ),
        "no_instructions": not INSTRUCTION_PATTERN.search(
            FENCE_PATTERN.sub("", _without_canonical_principles(handoff_text))
        ),
        "facts": all(
            re.search(each_fact, handoff_text, re.IGNORECASE)
            for each_fact in case["required_facts"]
        ),
        "pause": bool(PAUSE_PATTERN.search(handoff_text)),
        "open_pieces": all(
            each_pattern.search(prose) for each_pattern in ALL_OPEN_PIECE_PATTERNS
        ),
        "first_person": bool(FIRST_PERSON_PATTERN.search(prose)),
    }
