"""Checks on plain-language brevity, boundaries, and contract rules of one written handoff."""

import re

from handoff_checks.config.constants import (
    ALL_HYGIENE_TERMS,
    ALL_LIVE_PROOF_TERMS,
    ALL_NON_REPO_FORBIDDEN_PATTERNS,
    ALL_PRESCRIPTION_BLOAT_PATTERNS,
    ALL_UI_PROOF_TERMS,
    APPENDIX_HEADING_PATTERN,
    COUNTED_WORD_PATTERN,
    DISCIPLINE_HEADER_PATTERN,
    DONE_WHEN_TITLE,
    FOLD_PATTERN,
    GOAL_TITLE,
    HARD_BOUNDARIES_PATTERN,
    MAX_FOLD_WORDS,
    MAX_OPEN_ROUTE_WORDS,
    OPEN_ROUTE_TITLE,
    TERM_PATTERN_TEMPLATE,
)
from handoff_checks.short_top import sections, unwrapped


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


def _section_text(detail_text: str, title: str) -> str:
    return next(
        (
            each_body
            for each_title, each_body in sections(detail_text)[1]
            if each_title == title
        ),
        "",
    )


def _without_appendix(detail_text: str) -> str:
    appendix_match = re.search(
        APPENDIX_HEADING_PATTERN, detail_text, re.IGNORECASE | re.MULTILINE
    )
    return detail_text[: appendix_match.start()] if appendix_match else detail_text


def _word_count(text: str) -> int:
    return len(re.findall(COUNTED_WORD_PATTERN, text))


def plain_fold_findings(detail_text: str) -> tuple[bool, dict]:
    """Score whether the fold stays brief, plain, and free of build prescriptions.

    ::

        220-word fold, 18-word Open route, no Discipline header -> (True, {...})
        fold with Discipline: line or model table               -> (False, {...})

    Any carried-file appendix written by ``handoff_packet.py build`` is left
    out of the fold word count so attached files never penalize brevity.

    Args:
        detail_text: The fold body, or the whole handoff when it has no fold.

    Returns:
        Pass verdict and diagnostic counts for fold brevity and bloat markers.
    """
    authored_text = _without_appendix(detail_text)
    route_body = _section_text(authored_text, OPEN_ROUTE_TITLE)
    fold_words = _word_count(authored_text)
    route_words = _word_count(route_body)
    has_discipline_header = bool(
        re.search(DISCIPLINE_HEADER_PATTERN, authored_text, re.IGNORECASE | re.MULTILINE)
    )
    all_bloat_hits = [
        each_pattern
        for each_pattern in ALL_PRESCRIPTION_BLOAT_PATTERNS
        if re.search(each_pattern, authored_text, re.IGNORECASE)
    ]
    is_met = (
        not has_discipline_header
        and not all_bloat_hits
        and fold_words <= MAX_FOLD_WORDS
        and route_words <= MAX_OPEN_ROUTE_WORDS
    )
    return is_met, {
        "fold_words": fold_words,
        "route_words": route_words,
        "has_discipline_header": has_discipline_header,
        "prescription_bloat_hits": all_bloat_hits,
    }


def register_findings(each_case: dict, expert_text: str) -> tuple[dict, dict]:
    """Score brevity, constraints, and failure naming in the fold detail.

    ::

        brief plain fold, no Discipline header           -> plain_fold True
        The goal holds "assertions", "globs", "timeouts" -> invariants True
        the detail says "a stale registration"           -> failure_modes True

    Args:
        each_case: Controller labels for this session record.
        expert_text: The fold body, or the whole handoff when it has no fold.

    Returns:
        The verdict of each fold check, then the counts behind them.
    """
    authored_text = _without_appendix(expert_text)
    goal_text = _section_text(authored_text, GOAL_TITLE)
    is_plain_fold, plain_fold_details = plain_fold_findings(expert_text)
    all_missing_invariant_terms = [
        each_forms[0]
        for each_forms in each_case["invariant_terms"]
        if not names_any(each_forms, goal_text)
    ]
    all_unnamed_failure_modes = [
        each_failure_mode["name"]
        for each_failure_mode in each_case["failure_modes"]
        if not names_any(each_failure_mode["forms"], authored_text)
    ]
    verdict_by_check = {
        "plain_fold": is_plain_fold,
        "invariants": not all_missing_invariant_terms,
        "failure_modes": not all_unnamed_failure_modes,
    }
    return verdict_by_check, {
        **plain_fold_details,
        "invariant_terms_found": len(each_case["invariant_terms"])
        - len(all_missing_invariant_terms),
        "invariant_terms_total": len(each_case["invariant_terms"]),
        "missing_invariant_terms": all_missing_invariant_terms,
        "named_failure_modes": len(each_case["failure_modes"])
        - len(all_unnamed_failure_modes),
        "total_failure_modes": len(each_case["failure_modes"]),
        "unnamed_failure_modes": all_unnamed_failure_modes,
    }


def _scope_contract_findings(
    authored_full: str,
    done_when_text: str,
    *,
    is_repository: bool,
    has_ui_surface: bool,
) -> tuple[dict[str, bool], dict[str, object]]:
    if is_repository:
        verdicts = {
            "repo_hygiene": names_any(list(ALL_HYGIENE_TERMS), done_when_text),
            "live_proof": names_any(list(ALL_LIVE_PROOF_TERMS), done_when_text),
        }
        if has_ui_surface:
            verdicts["ui_screenshot_proof"] = names_any(
                list(ALL_UI_PROOF_TERMS), done_when_text
            )
        return verdicts, {}
    all_repo_leaks = [
        each_pattern
        for each_pattern in ALL_NON_REPO_FORBIDDEN_PATTERNS
        if re.search(each_pattern, authored_full, re.IGNORECASE)
    ]
    return {"no_repo_boilerplate": not all_repo_leaks}, {
        "repo_boilerplate_hits": all_repo_leaks
    }


def hardened_contract_findings(
    handoff_text: str, *, is_repository: bool, has_ui_surface: bool = False
) -> tuple[dict[str, bool], dict[str, object]]:
    """Score one handoff against the hardened repository and non-repository contract.

    ::

        repository UI handoff with hygiene + screenshots  -> all verdicts True
        non-repository handoff mentioning "pull request"  -> no_repo_boilerplate False

    Args:
        handoff_text: Complete handoff text.
        is_repository: Whether the task belongs to a code repository.
        has_ui_surface: Whether the task involves a user-facing interface.

    Returns:
        Verdict mapping by contract rule and diagnostic detail mapping.
    """
    body_text = unwrapped(handoff_text)
    maybe_fold = re.search(FOLD_PATTERN, body_text, re.DOTALL | re.IGNORECASE | re.MULTILINE)
    fold_text = maybe_fold.group("body") if maybe_fold else body_text
    authored_fold = _without_appendix(fold_text)
    authored_full = (
        body_text[: maybe_fold.start()] + authored_fold + body_text[maybe_fold.end() :]
        if maybe_fold
        else authored_fold
    )
    goal_text = _section_text(authored_fold, GOAL_TITLE)
    done_when_text = _section_text(authored_fold, DONE_WHEN_TITLE)
    is_plain_fold, plain_fold_details = plain_fold_findings(fold_text)
    scope_verdicts, scope_details = _scope_contract_findings(
        authored_full, done_when_text, is_repository=is_repository, has_ui_surface=has_ui_surface
    )
    verdict_by_rule = {
        "plain_fold": is_plain_fold,
        "hard_boundaries": bool(re.search(HARD_BOUNDARIES_PATTERN, goal_text, re.IGNORECASE)),
        **scope_verdicts,
    }
    return verdict_by_rule, {**plain_fold_details, **scope_details}
