"""Render one comparison as a byte-stable Markdown section.

Numbers round through ``token_table_support.render.rounded``: tokens to whole
numbers with comma separators, factors to two decimal places with an ``x``,
p-values as the exact fraction with four decimal places beside it::

    mean 2,499.5             -> "2,500"
    factor 1.875             -> "1.88x"
    p 1/252                  -> "1/252 (0.0040)"

A pair inside one model-ladder step names its step before the model, adds the
baseline-strength line to the rule lines, and ends with ``Ladder failure:
yes`` or ``no`` after the verdict. A legacy pair has none of the three. A
reference pair states under the model line that its reference arm takes the
baseline role and sets the noise floor, and has no ``Ladder failure`` line.
"""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction

from comparison_support.config.constants import (
    ALL_TASK_COLUMN_TITLES,
    ALLOWED_PASS_LOSS,
    EMPTY_CELL,
    FACTOR_STEP,
    FACTOR_SUFFIX,
    MINIMUM_TRIALS_PER_TASK_PER_ARM,
    NO_CELL,
    POOLED_ROW_LABEL,
    PROBABILITY_STEP,
    TASK_TEXT_COLUMN_COUNT,
    UNDEFINED_FACTOR_CELL,
    YES_CELL,
)
from comparison_support.decision import Comparison, TaskComparison
from comparison_support.sections import SectionKey, section_heading
from token_table_support.config.constants import (
    CELL_SEPARATOR,
    LEFT_ALIGNMENT,
    LINE_TERMINATOR,
    RECORDS_DIGEST_LINE_TEMPLATE,
    RIGHT_ALIGNMENT,
    UNSET_EFFORT_CELL,
    WHOLE_STEP,
)
from token_table_support.provenance_log import account_counts_text
from token_table_support.render import rounded


def _tokens_cell(token_count: Fraction | int) -> str:
    return f"{int(rounded(Fraction(token_count), WHOLE_STEP)):,}"


def _factor_cell(factor: Fraction | None) -> str:
    if factor is None:
        return UNDEFINED_FACTOR_CELL
    return f"{rounded(factor, FACTOR_STEP):,}{FACTOR_SUFFIX}"


def _yes_no_cell(is_met: bool) -> str:
    return YES_CELL if is_met else NO_CELL


def _probability_cell(probability: Fraction) -> str:
    return f"{probability} ({rounded(probability, PROBABILITY_STEP)})"


def _task_cells(task: TaskComparison) -> list[str]:
    return [
        task.task_id,
        str(task.baseline_count),
        str(task.treatment_count),
        _tokens_cell(task.baseline_mean),
        _tokens_cell(task.treatment_mean),
        _tokens_cell(task.baseline_min),
        _tokens_cell(task.baseline_max),
        _tokens_cell(task.baseline_range),
        _tokens_cell(task.difference),
        _factor_cell(task.reduction_factor),
        _yes_no_cell(task.exceeds_baseline_range),
        _yes_no_cell(task.is_completely_separated),
        _probability_cell(task.mann_whitney_p),
        f"{task.baseline_passes}/{task.baseline_count}",
        f"{task.treatment_passes}/{task.treatment_count}",
    ]


def _pooled_cells(comparison: Comparison) -> list[str]:
    task_count = len(comparison.all_tasks)
    return [
        POOLED_ROW_LABEL,
        str(comparison.baseline_trial_count),
        str(comparison.treatment_trial_count),
        _tokens_cell(comparison.baseline_mean_sum),
        _tokens_cell(comparison.treatment_mean_sum),
        EMPTY_CELL,
        EMPTY_CELL,
        EMPTY_CELL,
        _tokens_cell(comparison.pooled_difference),
        _factor_cell(comparison.pooled_reduction_factor),
        f"{comparison.exceeding_task_count} of {task_count}",
        f"{comparison.separated_task_count} of {task_count}",
        EMPTY_CELL,
        f"{comparison.baseline_pass_count}/{comparison.baseline_trial_count}",
        f"{comparison.treatment_pass_count}/{comparison.treatment_trial_count}",
    ]


def _table_line(all_cells: Sequence[str]) -> str:
    return f"| {CELL_SEPARATOR.join(all_cells)} |{LINE_TERMINATOR}"


def _run_detail(comparison: Comparison) -> str:
    if not comparison.has_balanced_baseline:
        return "baseline tasks hold unequal trial counts, so there are no run totals"
    all_totals = comparison.baseline_run_totals
    return (
        f"difference {_tokens_cell(comparison.pooled_difference)}, run totals from"
        f" {_tokens_cell(min(all_totals))} to {_tokens_cell(max(all_totals))},"
        f" range {_tokens_cell(comparison.baseline_run_range)}"
    )


def _settings_text(model: str, reasoning_effort: str | None) -> str:
    return f"{model} {reasoning_effort or UNSET_EFFORT_CELL}"


def _baseline_strength_line(comparison: Comparison) -> list[str]:
    thresholds = comparison.thresholds
    if thresholds is None:
        return []
    weakest_task = comparison.weakest_baseline_task
    return [
        (
            f"- Baseline passes enough trials to test non-inferiority:"
            f" {_yes_no_cell(not comparison.is_baseline_too_weak)}"
            f" (pooled passes {comparison.baseline_pass_count} of {comparison.baseline_trial_count},"
            f" minimum {thresholds.pooled_pass_fraction_minimum};"
            f" weakest task {weakest_task.task_id} {weakest_task.baseline_passes} of {weakest_task.baseline_count},"
            f" minimum {thresholds.task_pass_fraction_minimum})"
        )
    ]


def _rule_lines(comparison: Comparison) -> list[str]:
    success_detail = (
        f"pooled passes {comparison.treatment_pass_count} against {comparison.baseline_pass_count},"
        f" largest task loss {comparison.largest_task_pass_loss}, allowed loss {ALLOWED_PASS_LOSS}"
    )
    return _baseline_strength_line(comparison) + [
        (
            f"- Pooled difference exceeds the range of the baseline run totals:"
            f" {_yes_no_cell(comparison.exceeds_baseline_run_range)} ({_run_detail(comparison)})"
        ),
        (
            f"- Tasks whose difference exceeds their own baseline range, reported only:"
            f" {comparison.exceeding_task_count} of {len(comparison.all_tasks)}"
        ),
        f"- Non-inferior task success: {_yes_no_cell(comparison.is_non_inferior)} ({success_detail})",
        (
            f"- At least {MINIMUM_TRIALS_PER_TASK_PER_ARM} trials per arm in every task:"
            f" {_yes_no_cell(comparison.has_enough_trials)}"
        ),
        f"- Arms hold the same trial count in every task: {_yes_no_cell(comparison.has_matched_trial_counts)}",
        f"- Arms agree on output_tokens_final: {_yes_no_cell(comparison.has_matching_final_usage)}",
        (
            f"- Both arms ran on one model and reasoning effort: {_yes_no_cell(comparison.has_shared_settings)}"
            f" (baseline {_settings_text(comparison.baseline.model, comparison.baseline.reasoning_effort)};"
            f" treatment {_settings_text(comparison.treatment.model, comparison.treatment.reasoning_effort)})"
        ),
        (
            f"- Both arms ran on one recorded account_digest: {_yes_no_cell(comparison.has_shared_account)}"
            f" (baseline {account_counts_text(comparison.baseline.account_counts)};"
            f" treatment {account_counts_text(comparison.treatment.account_counts)})"
        ),
        f"- Each arm ran one arm definition: {_yes_no_cell(comparison.has_one_arm_definition_per_arm)}",
        (
            f"- Both arms ran on one recorded grader_digest: {_yes_no_cell(comparison.has_shared_grader)}"
            f" (baseline {account_counts_text(comparison.baseline.grader_counts)};"
            f" treatment {account_counts_text(comparison.treatment.grader_counts)})"
        ),
    ]


def render_comparison(comparison: Comparison, is_reference_pair: bool = False) -> str:
    """Render the comparison's section, from its heading to its verdict line.

    The decision rule judges a reference pair exactly as a baseline pair, the
    reference arm in the baseline role; only this rendering tells them apart.

    Args:
        comparison: Output of ``compare``.
        is_reference_pair: ``ArmPair.is_reference_pair`` of the pair compared:
            the baseline slot holds the reference arm the treatment names in
            ``arms.json``, so the section states that arm's run-total range is
            the noise floor and carries no ``Ladder failure`` line.

    Returns:
        The section text, LF line endings, ending with one newline.
    """
    key = SectionKey(comparison.harness, comparison.baseline.arm, comparison.treatment.arm)
    step_prefix = "" if comparison.ladder_step is None else f"Ladder step {comparison.ladder_step}. "
    settings_line = (
        f"{step_prefix}Model `{comparison.baseline.model}`, reasoning effort"
        f" `{comparison.baseline.reasoning_effort or UNSET_EFFORT_CELL}`. Unit: one trial, blocked by task."
        " Outcome: cumulative input tokens per trial (uncached, cache write and cache read)."
        " Pooled figures sum the per-task means."
    )
    numeric_column_count = len(ALL_TASK_COLUMN_TITLES) - TASK_TEXT_COLUMN_COUNT
    alignment = [LEFT_ALIGNMENT] * TASK_TEXT_COLUMN_COUNT + [RIGHT_ALIGNMENT] * numeric_column_count
    all_parts = [section_heading(key), "", settings_line, ""]
    if is_reference_pair:
        reference_arm = comparison.baseline.arm
        all_parts.extend(
            [
                (
                    f"Reference pair: `{comparison.treatment.arm}` names `{reference_arm}` as its pre-registered"
                    f" reference arm, so `{reference_arm}` takes the baseline role and the noise floor is the"
                    f" range of `{reference_arm}`'s own run totals."
                ),
                "",
            ]
        )
    table_text = _table_line(ALL_TASK_COLUMN_TITLES) + _table_line(alignment)
    table_text += "".join(_table_line(_task_cells(each)) for each in comparison.all_tasks)
    table_text += _table_line(_pooled_cells(comparison))
    all_parts.append(table_text.removesuffix(LINE_TERMINATOR))
    all_parts.append("")
    all_parts.extend(_rule_lines(comparison))
    all_parts.extend(["", RECORDS_DIGEST_LINE_TEMPLATE.format(records_digest=comparison.records_digest)])
    all_parts.extend(["", f"Verdict: **{comparison.verdict}**"])
    if comparison.ladder_step is not None and not is_reference_pair:
        all_parts.append(f"Ladder failure: {_yes_no_cell(comparison.is_ladder_failure)}")
    return LINE_TERMINATOR.join(all_parts) + LINE_TERMINATOR
