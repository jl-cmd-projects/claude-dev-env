from __future__ import annotations

import functools
import re
from collections.abc import Sequence

from ..config.witness_constants import (
    ALL_BUGFIX_KEYWORDS,
    ALL_EXPLICIT_CHANGE_KEYWORDS,
    ALL_NEGATION_KEYWORDS,
    ALL_RAISE_INTENT_KEYWORDS,
    ALL_REFACTOR_KEYWORDS,
    ALL_STOPWORDS,
    ALL_VAGUE_REQUEST_PATTERNS,
    COMMA_SPACE_SEPARATOR,
    MAX_QUESTION_CHANGES_SHOWN,
    MIN_TOKEN_LENGTH,
    MINIMUM_EXPLICIT_CLAUSE_TOKENS,
    MINIMUM_INPUTS_FOR_SAFE_REFACTOR,
    PERCENTAGE_DECIMALS,
    PERCENTAGE_SCALE,
    TOKEN_PATTERN,
    VAGUE_TOKEN_EXTRA_MARGIN,
    WORD_BOUNDARY_PATTERN_TEMPLATE,
)
from .models import (
    BehaviorChange,
    ChangeKind,
    ExecutionObservation,
    RequestIntent,
    VerdictKind,
    VisualChange,
    WitnessInput,
    WitnessVerdict,
)

_PYTHON_FILE_MENTION_PATTERN = re.compile(
    r"[A-Za-z0-9_./\\-]+\.py(?:::[A-Za-z0-9_]+)?"
)
_NEGATION_WINDOW_CHARS = 32


@functools.lru_cache(maxsize=256)
def _compiled_phrase_pattern(phrase: str) -> re.Pattern[str]:
    return re.compile(WORD_BOUNDARY_PATTERN_TEMPLATE.format(phrase=re.escape(phrase)))


def _contains_whole_phrase(lowered_text: str, phrase: str) -> bool:
    return _compiled_phrase_pattern(phrase).search(lowered_text) is not None


def _contains_unnegated_phrase(lowered_text: str, phrase: str) -> bool:
    for each_match in _compiled_phrase_pattern(phrase).finditer(lowered_text):
        prefix = lowered_text[max(0, each_match.start() - _NEGATION_WINDOW_CHARS) : each_match.start()]
        if prefix.endswith(("(", ",", ";", ":")):
            prefix = prefix[:-1]
        trimmed_prefix = prefix.lstrip()
        clause_start = max(
            trimmed_prefix.rfind("."),
            trimmed_prefix.rfind(";"),
            trimmed_prefix.rfind(","),
            trimmed_prefix.rfind("("),
        )
        local_prefix = trimmed_prefix[clause_start + 1 :] if clause_start != -1 else trimmed_prefix
        if not any(_contains_whole_phrase(local_prefix, each_neg) for each_neg in ALL_NEGATION_KEYWORDS):
            return True
    return False


def _contains_any_phrase(lowered_text: str, all_phrases: Sequence[str]) -> bool:
    return any(_contains_whole_phrase(lowered_text, each_phrase) for each_phrase in all_phrases)


def _contains_any_unnegated_phrase(lowered_text: str, all_phrases: Sequence[str]) -> bool:
    return any(
        _contains_unnegated_phrase(lowered_text, each_phrase)
        for each_phrase in all_phrases
    )


def classify_request_intent(request_text: str) -> RequestIntent:
    """Classify the pull request description into one broad intent category.

    Args:
        request_text: Pull request title and body describing the requested change.

    Returns:
        The inferred RequestIntent. Vague or empty requests classify as VAGUE.
    """
    lowered = request_text.strip().lower()
    if not lowered:
        return RequestIntent.VAGUE
    if _contains_any_unnegated_phrase(lowered, ALL_REFACTOR_KEYWORDS):
        return RequestIntent.REFACTOR
    is_vague_phrased = _contains_any_phrase(lowered, ALL_VAGUE_REQUEST_PATTERNS)
    all_meaningful = _meaningful_tokens(lowered)
    if is_vague_phrased and len(all_meaningful) < (
        MINIMUM_EXPLICIT_CLAUSE_TOKENS + VAGUE_TOKEN_EXTRA_MARGIN
    ):
        return RequestIntent.VAGUE
    if _contains_any_phrase(lowered, ALL_BUGFIX_KEYWORDS):
        return RequestIntent.BUGFIX
    if (
        _contains_any_phrase(lowered, ALL_EXPLICIT_CHANGE_KEYWORDS)
        and len(all_meaningful) >= MINIMUM_EXPLICIT_CLAUSE_TOKENS
    ):
        return RequestIntent.BEHAVIOR_CHANGE
    return RequestIntent.VAGUE


def render_verdict(
    request_text: str,
    executed_input_count: int,
    all_behavior_changes: Sequence[BehaviorChange],
    all_visual_changes: Sequence[VisualChange],
    all_syntax_errors: Sequence[tuple[str, str]],
    all_unobservable_targets: Sequence[str],
    request_intent: RequestIntent | None = None,
) -> WitnessVerdict:
    """Produce one fail-closed verdict from differential execution evidence.

    Args:
        request_text: Pull request title and body describing intended behavior.
        executed_input_count: Count of recorded and generated inputs executed.
        all_behavior_changes: Observed behavioral diffs between base and head.
        all_visual_changes: Observed image or theme visual diffs.
        all_syntax_errors: Syntax or corrupt-artifact errors in head files.
        all_unobservable_targets: Changed files or symbols that could not be run.
        request_intent: Optional precomputed RequestIntent matching request_text.

    Returns:
        A single WitnessVerdict of SAFE, BROKEN, or QUESTION.
    """
    if all_syntax_errors:
        first_path, first_error = all_syntax_errors[0]
        return WitnessVerdict(
            kind=VerdictKind.BROKEN,
            summary=f"Head revision fails on {first_path}: {first_error}",
            all_unobservable_targets=tuple(all_unobservable_targets),
            all_visual_changes=tuple(all_visual_changes),
        )
    intent = (
        request_intent
        if request_intent is not None
        else classify_request_intent(request_text)
    )
    broken = _check_broken_conditions(
        request_text, intent, all_behavior_changes, all_visual_changes, all_unobservable_targets
    )
    if broken is not None:
        return broken
    all_matched, all_unmatched = _partition_changes_by_request(
        request_text, intent, all_behavior_changes
    )
    if all_unmatched or all_visual_changes or all_unobservable_targets:
        return _build_question_verdict(
            all_matched, all_unmatched, all_visual_changes, all_unobservable_targets
        )
    if executed_input_count < MINIMUM_INPUTS_FOR_SAFE_REFACTOR:
        return WitnessVerdict(
            kind=VerdictKind.QUESTION,
            summary="No differential inputs ran against the changed code.",
            question="No executable inputs covered this change. Confirm whether it is safe to merge.",
            all_matched_changes=all_matched,
        )
    if intent == RequestIntent.BUGFIX and not all_matched:
        return WitnessVerdict(
            kind=VerdictKind.QUESTION,
            summary=f"Bugfix request reproduced zero behavior changes across {executed_input_count} input(s).",
            question="The requested bugfix produced identical behavior on all executed inputs. Confirm the fix ran on a failing case.",
        )
    return _build_safe_verdict(intent, executed_input_count, all_matched)


def _check_broken_conditions(
    request_text: str,
    intent: RequestIntent,
    all_behavior_changes: Sequence[BehaviorChange],
    all_visual_changes: Sequence[VisualChange],
    all_unobservable_targets: Sequence[str],
) -> WitnessVerdict | None:
    crash_verdict = _find_crash_or_timeout(
        request_text, all_behavior_changes, all_visual_changes, all_unobservable_targets
    )
    if crash_verdict is not None:
        return crash_verdict
    if intent != RequestIntent.REFACTOR:
        return None
    if all_behavior_changes:
        first_change = all_behavior_changes[0]
        return _broken_from_change(
            first_change,
            f"Refactor altered behavior of {first_change.target_label}",
            all_visual_changes,
            all_unobservable_targets,
        )
    if all_visual_changes:
        first_visual = all_visual_changes[0]
        return WitnessVerdict(
            kind=VerdictKind.BROKEN,
            summary=f"Refactor altered visual artifact {first_visual.relative_path}",
            before_summary=first_visual.before_path or "missing",
            after_summary=first_visual.after_path or "missing",
            all_visual_changes=tuple(all_visual_changes),
            all_unobservable_targets=tuple(all_unobservable_targets),
        )
    return None


def _find_crash_or_timeout(
    request_text: str,
    all_behavior_changes: Sequence[BehaviorChange],
    all_visual_changes: Sequence[VisualChange],
    all_unobservable_targets: Sequence[str],
) -> WitnessVerdict | None:
    for each_change in all_behavior_changes:
        if each_change.change_kind == ChangeKind.TIMEOUT:
            return _broken_from_change(
                each_change,
                f"New code timed out on {each_change.target_label}",
                all_visual_changes,
                all_unobservable_targets,
            )
        if each_change.change_kind == ChangeKind.REGRESSION_CRASH and not (
            _request_allows_new_exception(request_text, each_change)
        ):
            return _broken_from_change(
                each_change,
                f"New crash in {each_change.target_label}: {each_change.after.exception_type}",
                all_visual_changes,
                all_unobservable_targets,
            )
    return None


def _broken_from_change(
    change: BehaviorChange,
    summary: str,
    all_visual_changes: Sequence[VisualChange],
    all_unobservable_targets: Sequence[str],
) -> WitnessVerdict:
    return WitnessVerdict(
        kind=VerdictKind.BROKEN,
        summary=summary,
        failing_input=change.witness_input,
        before_summary=format_observation(change.before),
        after_summary=format_observation(change.after),
        all_unmatched_changes=(change,),
        all_visual_changes=tuple(all_visual_changes),
        all_unobservable_targets=tuple(all_unobservable_targets),
    )


def _partition_changes_by_request(
    request_text: str,
    intent: RequestIntent,
    all_behavior_changes: Sequence[BehaviorChange],
) -> tuple[tuple[BehaviorChange, ...], tuple[BehaviorChange, ...]]:
    all_matched: list[BehaviorChange] = []
    all_unmatched: list[BehaviorChange] = []
    for each_change in all_behavior_changes:
        clause = _match_change_to_request(request_text, intent, each_change)
        if clause is not None:
            all_matched.append(
                BehaviorChange(
                    target_label=each_change.target_label,
                    change_kind=each_change.change_kind,
                    witness_input=each_change.witness_input,
                    before=each_change.before,
                    after=each_change.after,
                    matched_request_clause=clause,
                )
            )
        else:
            all_unmatched.append(each_change)
    return tuple(all_matched), tuple(all_unmatched)


def _request_mentions_other_module(lowered_request: str, target_label: str) -> bool:
    if "::" not in target_label:
        return False
    module_path = target_label.split("::", 1)[0].replace("\\", "/").lower()
    module_name = module_path.rsplit("/", 1)[-1]
    for each_match in _PYTHON_FILE_MENTION_PATTERN.finditer(lowered_request):
        mentioned = each_match.group(0).replace("\\", "/").lower()
        mentioned_path = mentioned.split("::", 1)[0]
        if mentioned_path != module_path and mentioned_path != module_name:
            return True
    return False


def _match_change_to_request(
    request_text: str,
    intent: RequestIntent,
    change: BehaviorChange,
) -> str | None:
    if intent in (RequestIntent.VAGUE, RequestIntent.REFACTOR):
        return None
    lowered_request = request_text.lower()
    if _request_mentions_other_module(lowered_request, change.target_label):
        return None
    symbol_name = change.target_label.split("::")[-1].lower()
    has_symbol = _contains_whole_phrase(lowered_request, symbol_name)
    if change.change_kind == ChangeKind.FIX_CRASH and intent == RequestIntent.BUGFIX:
        exception_name = (change.before.exception_type or "").lower()
        if (
            has_symbol
            and bool(exception_name)
            and _contains_whole_phrase(lowered_request, exception_name)
        ):
            return f"fixes {change.before.exception_type} in {symbol_name}"
    return None


def _request_allows_new_exception(
    request_text: str,
    change: BehaviorChange,
) -> bool:
    lowered = request_text.lower()
    if _request_mentions_other_module(lowered, change.target_label):
        return False
    if not _contains_any_unnegated_phrase(lowered, ALL_RAISE_INTENT_KEYWORDS):
        return False
    exception_name = (change.after.exception_type or "").lower()
    symbol_name = change.target_label.split("::")[-1].lower()
    return (
        bool(exception_name)
        and _contains_whole_phrase(lowered, exception_name)
        and _contains_whole_phrase(lowered, symbol_name)
    )


def _build_question_verdict(
    all_matched: tuple[BehaviorChange, ...],
    all_unmatched: tuple[BehaviorChange, ...],
    all_visual_changes: Sequence[VisualChange],
    all_unobservable_targets: Sequence[str],
) -> WitnessVerdict:
    if all_visual_changes:
        return _visual_question_verdict(
            all_matched, all_unmatched, all_visual_changes, all_unobservable_targets
        )
    if all_unmatched:
        return _behavior_question_verdict(
            all_matched, all_unmatched, all_unobservable_targets
        )
    joined_gaps = COMMA_SPACE_SEPARATOR.join(
        all_unobservable_targets[:MAX_QUESTION_CHANGES_SHOWN]
    )
    return WitnessVerdict(
        kind=VerdictKind.QUESTION,
        summary=f"{len(all_unobservable_targets)} changed target(s) had no side-by-side execution.",
        question=f"Changed path(s) {joined_gaps} could not be executed side by side. Confirm they are safe.",
        all_matched_changes=all_matched,
        all_unobservable_targets=tuple(all_unobservable_targets),
    )


def _visual_question_verdict(
    all_matched: tuple[BehaviorChange, ...],
    all_unmatched: tuple[BehaviorChange, ...],
    all_visual_changes: Sequence[VisualChange],
    all_unobservable_targets: Sequence[str],
) -> WitnessVerdict:
    first_visual = all_visual_changes[0]
    percent = round(first_visual.changed_pixel_ratio * PERCENTAGE_SCALE, PERCENTAGE_DECIMALS)
    question = (
        f"Visual artifact {first_visual.relative_path} changed ({percent}% pixels differ, "
        f"max channel delta {first_visual.max_channel_delta}). Is the after image intended?"
    )
    return WitnessVerdict(
        kind=VerdictKind.QUESTION,
        summary=f"{len(all_visual_changes)} visual change(s) need before/after confirmation.",
        question=question,
        before_summary=first_visual.before_path or "missing",
        after_summary=first_visual.after_path or "missing",
        all_matched_changes=all_matched,
        all_unmatched_changes=all_unmatched,
        all_unobservable_targets=tuple(all_unobservable_targets),
        all_visual_changes=tuple(all_visual_changes),
    )


def _behavior_question_verdict(
    all_matched: tuple[BehaviorChange, ...],
    all_unmatched: tuple[BehaviorChange, ...],
    all_unobservable_targets: Sequence[str],
) -> WitnessVerdict:
    lead = all_unmatched[0]
    before_text = format_observation(lead.before)
    after_text = format_observation(lead.after)
    extra_count = len(all_unmatched) - 1
    suffix = f" (+{extra_count} more)" if extra_count > 0 else ""
    question = (
        f"On {format_input(lead.witness_input)}, {lead.target_label} changed from "
        f"{before_text} to {after_text}{suffix}. Is this change intended?"
    )
    return WitnessVerdict(
        kind=VerdictKind.QUESTION,
        summary=f"{len(all_unmatched)} behavior change(s) not unambiguously matched to request.",
        question=question,
        before_summary=before_text,
        after_summary=after_text,
        all_matched_changes=all_matched,
        all_unmatched_changes=all_unmatched[:MAX_QUESTION_CHANGES_SHOWN],
        all_unobservable_targets=tuple(all_unobservable_targets),
    )


def _build_safe_verdict(
    intent: RequestIntent,
    executed_input_count: int,
    all_matched: tuple[BehaviorChange, ...],
) -> WitnessVerdict:
    if not all_matched:
        summary = (
            f"Safe ({intent.value}): {executed_input_count} input(s) ran side by side "
            "with identical behavior."
        )
    else:
        summary = (
            f"Safe ({intent.value}): {executed_input_count} input(s) ran; "
            f"all {len(all_matched)} behavior change(s) matched the request."
        )
    return WitnessVerdict(
        kind=VerdictKind.SAFE,
        summary=summary,
        all_matched_changes=all_matched,
    )


def format_observation(observation: ExecutionObservation) -> str:
    """Format one ExecutionObservation into a compact before/after string.

    Args:
        observation: Observation recorded from running base or head.

    Returns:
        Compact single-line representation of the outcome.
    """
    if observation.did_timeout:
        return f"TIMEOUT ({observation.exception_message or 'limit exceeded'})"
    if not observation.did_succeed:
        return f"{observation.exception_type}({observation.exception_message or ''})"
    if observation.return_repr is not None:
        if observation.return_repr == "None" and observation.stdout_text:
            return f"None stdout={observation.stdout_text!r}"
        return observation.return_repr
    if observation.stdout_text:
        return f"exit={observation.exit_code} stdout={observation.stdout_text!r}"
    return f"exit={observation.exit_code}"


def format_input(witness_input: WitnessInput) -> str:
    """Format one WitnessInput into a compact call string.

    Args:
        witness_input: Recorded or generated input.

    Returns:
        Compact call signature showing positional and keyword arguments.
    """
    all_parts = [repr(each_arg) for each_arg in witness_input.all_positional_arguments]
    all_parts.extend(
        f"{each_key}={each_bound!r}"
        for each_key, each_bound in witness_input.all_keyword_arguments
    )
    return f"({COMMA_SPACE_SEPARATOR.join(all_parts)})"


def _meaningful_tokens(text: str) -> set[str]:
    return {
        each_match.group(0).lower()
        for each_match in TOKEN_PATTERN.finditer(text)
        if len(each_match.group(0)) >= MIN_TOKEN_LENGTH
        and each_match.group(0).lower() not in ALL_STOPWORDS
    }
