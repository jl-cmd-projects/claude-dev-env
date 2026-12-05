"""Checks on the expert register of the detail one written handoff carries."""

import re

from handoff_checks.config.constants import (
    DISCIPLINE_LINE_PATTERN,
    GOAL_TITLE,
    TERM_PATTERN_TEMPLATE,
)
from handoff_checks.short_top import sections


def names_any(all_forms: list[str], text: str) -> bool:
    """Tell whether a text holds one of the accepted forms as a whole term.

    ::

        forms ["stale", "orphaned"]: "a stale registration" -> True
                                     "a Stale entry"        -> True
                                     "stalemate"            -> False

    Args:
        all_forms: Accepted spellings of one labeled term.
        text: A line, a section or the whole detail of a handoff.

    Returns:
        True when a form stands in the text with no letter, digit or
        underscore on either side. Letter case is ignored.
    """
    return any(
        re.search(
            TERM_PATTERN_TEMPLATE.format(term=re.escape(each_form)),
            text,
            re.IGNORECASE,
        )
        for each_form in all_forms
    )


def _goal_text(expert_text: str) -> str:
    return next(
        (
            each_body
            for each_title, each_body in sections(expert_text)[1]
            if each_title == GOAL_TITLE
        ),
        "",
    )


def register_findings(each_case: dict, expert_text: str) -> tuple[dict, dict]:
    """Score the expert register of the detail the next session reads.

    ::

        The goal starts "Discipline: CI test pipeline"   -> discipline True
        The goal holds "assertions", "globs", "timeouts" -> invariants True
        the detail says "a stale registration"           -> failure_modes True

    The discipline line must name one labeled word of the field. Each
    constraint the user set must stand in The goal. Each labeled failure
    must carry one of the names an expert in the field gives it.

    Args:
        each_case: Controller labels for this session record.
        expert_text: The fold body, or the whole handoff when it has no fold.

    Returns:
        The verdict of each register check, then the counts behind them.
    """
    goal_text = _goal_text(expert_text)
    discipline_line = re.match(DISCIPLINE_LINE_PATTERN, goal_text, re.IGNORECASE)
    discipline_field = discipline_line.group("field").strip() if discipline_line else ""
    all_missing_invariant_terms = [
        each_forms[0]
        for each_forms in each_case["invariant_terms"]
        if not names_any(each_forms, goal_text)
    ]
    all_unnamed_failure_modes = [
        each_failure_mode["name"]
        for each_failure_mode in each_case["failure_modes"]
        if not names_any(each_failure_mode["forms"], expert_text)
    ]
    verdict_by_check = {
        "discipline": names_any(each_case["discipline_forms"], discipline_field),
        "invariants": not all_missing_invariant_terms,
        "failure_modes": not all_unnamed_failure_modes,
    }
    return verdict_by_check, {
        "discipline_field": discipline_field,
        "invariant_terms_found": len(each_case["invariant_terms"])
        - len(all_missing_invariant_terms),
        "invariant_terms_total": len(each_case["invariant_terms"]),
        "missing_invariant_terms": all_missing_invariant_terms,
        "named_failure_modes": len(each_case["failure_modes"])
        - len(all_unnamed_failure_modes),
        "total_failure_modes": len(each_case["failure_modes"]),
        "unnamed_failure_modes": all_unnamed_failure_modes,
    }
