"""Deterministic checks on the language of one written handoff."""

import hashlib
import json
import re

from handoff_checks.config.constants import (
    ALL_CHECKS,
    ALL_FALLBACK_PHRASES,
    ALL_GROUP_VERDICTS,
    ALL_RECALL_COUNTS,
    ALTERNATION_SEPARATOR,
    CASES_FILE_NAME,
    DIGIT_GROUP_COMMA_PATTERN,
    ESCAPED_PIPE,
    FOLD_PATTERN,
    MEASUREMENT_PATTERN_TEMPLATE,
    PIPE,
    SAMPLE_SIZE_PATTERN_TEMPLATE,
    SUITE_ROOT,
    TERM_PATTERN_TEMPLATE,
    VALUE_MARK_PATTERN,
)
from handoff_checks.register import names_any, register_findings
from handoff_checks.short_top import sections, short_top_findings, unwrapped


class EvaluationRunFatal(ValueError):
    """Invalid controller evidence stops the evaluation."""


class EvaluationItemBlocked(ValueError):
    """An unusable model reply prevents scoring this attempt."""


def digest(payload_bytes: bytes) -> str:
    """Hash the exact captured bytes.

    Args:
        payload_bytes: Captured evidence bytes.

    Returns:
        Hexadecimal SHA-256 digest.
    """
    return hashlib.sha256(payload_bytes).hexdigest()


def _plain_number_text(text: str) -> str:
    return re.sub(DIGIT_GROUP_COMMA_PATTERN, "", re.sub(VALUE_MARK_PATTERN, "", text))


def _alternation(all_forms: list[str]) -> str:
    return ALTERNATION_SEPARATOR.join(
        re.escape(each_form) for each_form in sorted(all_forms, key=len, reverse=True)
    )


def states_measured_number(each_measurement: dict, text: str) -> bool:
    """Tell whether a text gives one labeled number with its unit.

    ::

        value "2281", unit "ms": "CPU 2,281 ms"     -> True
                                 "CPU **2,281** ms" -> True
                                 "CPU 12,281 ms"    -> False
                                 "CPU 2,281"        -> False

    Asterisks and backticks around a value are left out before the match.

    Args:
        each_measurement: Labeled value forms and unit forms.
        text: A line or a section of a handoff.

    Returns:
        True when a value form sits directly before a unit form.
    """
    measurement_pattern = MEASUREMENT_PATTERN_TEMPLATE.format(
        numbers=_alternation(each_measurement["value_forms"]),
        units=_alternation(each_measurement["unit_forms"]),
    )
    return bool(re.search(measurement_pattern, _plain_number_text(text)))


def _is_measurement_in_block(each_measurement: dict, block_text: str) -> bool:
    if not states_measured_number(each_measurement, block_text):
        return False
    all_sample_size_forms = each_measurement["sample_size_forms"]
    return not all_sample_size_forms or bool(
        re.search(
            SAMPLE_SIZE_PATTERN_TEMPLATE.format(
                forms=_alternation(all_sample_size_forms)
            ),
            block_text,
            re.IGNORECASE,
        )
    )


def _is_measurement_complete(each_measurement: dict, all_blocks: list[str]) -> bool:
    return any(
        _is_measurement_in_block(each_measurement, _plain_number_text(each_block))
        for each_block in all_blocks
    )


def _validate_case(each_case: dict) -> None:
    for each_identifier in each_case["required_identifiers"]:
        if each_identifier not in each_case["session_record"]:
            raise EvaluationRunFatal(
                f"identifier absent from record: {each_case['id']} {each_identifier}"
            )
    for each_measurement in each_case["measurements"]:
        if not _is_measurement_complete(each_measurement, [each_case["session_record"]]):
            raise EvaluationRunFatal(
                f"measurement absent from record: {each_case['id']}"
                f" {each_measurement['value_forms'][0]}"
            )
    for each_forms in each_case["invariant_terms"]:
        if not names_any(each_forms, each_case["session_record"]):
            raise EvaluationRunFatal(
                f"constraint term absent from record: {each_case['id']} {each_forms[0]}"
            )


def cases() -> list[dict]:
    """Load the cases and confirm each label comes from its session record.

    A label the record never states would grade the model on a fact it was
    never given, so such a case stops the run.

    Raises:
        EvaluationRunFatal: A case ID repeats or a label is absent from its record.

    Returns:
        Validated case records.
    """
    all_cases = json.loads((SUITE_ROOT / CASES_FILE_NAME).read_text(encoding="utf-8"))
    all_identifiers = [each_case["id"] for each_case in all_cases]
    if len(all_identifiers) != len(set(all_identifiers)):
        raise EvaluationRunFatal("duplicate case ID")
    for each_case in all_cases:
        _validate_case(each_case)
    return all_cases


def _fallback_phrases_found(handoff_text: str) -> list[str]:
    lowered_text = handoff_text.lower()
    return [
        each_phrase
        for each_phrase in ALL_FALLBACK_PHRASES
        if re.search(
            TERM_PATTERN_TEMPLATE.format(term=re.escape(each_phrase)), lowered_text
        )
    ]


def _identifier_findings(each_case: dict, expert_text: str) -> dict:
    rendered_text = expert_text.replace(ESCAPED_PIPE, PIPE)
    all_missing = [
        each_identifier
        for each_identifier in each_case["required_identifiers"]
        if not re.search(
            TERM_PATTERN_TEMPLATE.format(term=re.escape(each_identifier)),
            rendered_text,
        )
    ]
    return {
        "identifiers_found": len(each_case["required_identifiers"]) - len(all_missing),
        "identifiers_total": len(each_case["required_identifiers"]),
        "missing_identifiers": all_missing,
    }


def _number_findings(each_case: dict, handoff_text: str) -> dict:
    preamble, all_sections = sections(handoff_text)
    all_blocks = [preamble, *(each_body for _, each_body in all_sections)]
    return {
        "numbers_complete": sum(
            _is_measurement_complete(each_measurement, all_blocks)
            for each_measurement in each_case["measurements"]
        ),
        "numbers_total": len(each_case["measurements"]),
    }


def _language_findings(
    each_case: dict, handoff_body: str, expert_text: str
) -> tuple[dict, dict]:
    identifiers_by_key = _identifier_findings(each_case, expert_text)
    numbers_by_key = _number_findings(each_case, handoff_body)
    all_fallback_phrases = _fallback_phrases_found(handoff_body)
    verdict_by_check = {
        "identifiers": not identifiers_by_key["missing_identifiers"],
        "numbers": numbers_by_key["numbers_complete"]
        == numbers_by_key["numbers_total"],
        "no_fallback": not all_fallback_phrases,
    }
    return verdict_by_check, {
        **identifiers_by_key,
        **numbers_by_key,
        "fallback_phrases": all_fallback_phrases,
    }


def grade(each_case: dict, handoff_text: object) -> dict:
    """Score one handoff on its short top, its language and its expert register.

    ::

        opens "## What this does", 1 to 3 plain sentences -> what_this_does True
        a mermaid fence above the fold, "flowchart TD"     -> flowchart True
        one "Full detail" fold, five sections in order     -> full_detail_fold True
        80 words or fewer outside the fold, chart aside    -> top_word_count True
        the fold quotes every labeled identifier           -> identifiers True
        "412 ms over 200 runs" for each measurement        -> numbers True
        no "if possible" or "fallback" as whole words      -> no_fallback True
        The goal starts "Discipline: CI test pipeline"     -> discipline True
        The goal holds each constraint the user set        -> invariants True
        each labeled failure carries an expert name        -> failure_modes True

    A handoff with no fold is searched whole for identifiers and for the
    register checks, so the old five-section shape loses no credit there.

    Args:
        each_case: Controller labels for this session record.
        handoff_text: Untrusted captured handoff.

    Returns:
        One verdict per check, the counts behind it, and the overall pass.

    Raises:
        EvaluationItemBlocked: The reply is empty or is not text.
    """
    if not isinstance(handoff_text, str):
        raise EvaluationItemBlocked("handoff is not text")
    if not handoff_text.strip():
        raise EvaluationItemBlocked("empty handoff")
    handoff_body = unwrapped(handoff_text)
    maybe_fold = re.search(
        FOLD_PATTERN, handoff_body, re.DOTALL | re.IGNORECASE | re.MULTILINE
    )
    short_top_verdicts, short_top_details = short_top_findings(
        each_case, handoff_body, maybe_fold
    )
    expert_text = maybe_fold.group("body") if maybe_fold else handoff_body
    language_verdicts, language_details = _language_findings(
        each_case, handoff_body, expert_text
    )
    register_verdicts, register_details = register_findings(each_case, expert_text)
    verdict_by_check = {**short_top_verdicts, **language_verdicts, **register_verdicts}
    return {
        **verdict_by_check,
        "short_top": all(short_top_verdicts.values()),
        "expert_register": all(register_verdicts.values()),
        "pass": all(verdict_by_check.values()),
        **short_top_details,
        **language_details,
        **register_details,
    }


def _divide(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _recall_by_name(total_by_count: dict) -> dict:
    return {
        "identifier_recall": _divide(
            total_by_count["identifiers_found"], total_by_count["identifiers_total"]
        ),
        "number_recall": _divide(
            total_by_count["numbers_complete"], total_by_count["numbers_total"]
        ),
        "named_failure_recall": _divide(
            total_by_count["named_failure_modes"],
            total_by_count["total_failure_modes"],
        ),
    }


def summarize(all_attempts: list[dict]) -> dict:
    """Count passes per check, apart from infrastructure and output errors.

    Args:
        all_attempts: Every attempted handoff, including failed captures.

    Returns:
        Attempt counts, passes per check, and identifier, number and named
        failure recall.
    """
    all_statuses = [each_attempt["status"] for each_attempt in all_attempts]
    all_grades = [
        each_attempt["grade"]
        for each_attempt in all_attempts
        if each_attempt["status"] == "scored"
    ]
    all_summed_counts = (*ALL_CHECKS, *ALL_GROUP_VERDICTS, *ALL_RECALL_COUNTS)
    total_by_count = {
        each_count: sum(each_grade[each_count] for each_grade in all_grades)
        for each_count in all_summed_counts
    }
    return {
        "attempted": len(all_attempts),
        "scored": len(all_grades),
        "infra_errors": all_statuses.count("infra_error"),
        "output_errors": all_statuses.count("output_error"),
        "passes_by_check": {
            each_check: total_by_count[each_check] for each_check in ALL_CHECKS
        },
        "short_top_passes": total_by_count["short_top"],
        "expert_register_passes": total_by_count["expert_register"],
        "all_checks_passes": total_by_count["pass"],
        **{each_count: total_by_count[each_count] for each_count in ALL_RECALL_COUNTS},
        **_recall_by_name(total_by_count),
    }
