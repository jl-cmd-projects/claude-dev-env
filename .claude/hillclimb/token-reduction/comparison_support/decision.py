"""Pre-registered decision rule for one ``(harness, baseline arm, treatment arm)`` comparison (R3).

The unit is the trial, blocked by task. The outcome is cumulative input tokens
per trial. Pooled figures sum the per-task means, so each task weighs the
same. Separation and the exact Mann-Whitney p-value are reported beside the
rule and never change the verdict. The first matching line decides::

    task with < 5 trials in either arm, output_tokens_final differs,
        model or reasoning_effort differs between the arms,
        baseline tasks hold unequal trial counts, a task holds
        a different trial count in each arm, the two arms' trials do
        not share one recorded brokered account_digest, the two arms' trials
        do not share one recorded grader_digest, one arm's run
        log names two arm_digest values, or one arm's lines carry
        arm_digest while a line that is not legacy lacks it             -> insufficient-data
    ladder pair: baseline passes / trials pooled < the pooled minimum,
        or in any task < the task minimum (ladder.json)                -> baseline-too-weak
    pooled treatment passes < pooled baseline passes - 1                 -> inferior-success
    any task loses more than 1 pass                                      -> inferior-success
    pooled difference > range of the baseline run totals                 -> ship-eligible
    anything else                                                        -> no-effect

A run is one pass over every task: run k sums the k-th trial of each task, in
trial id order. Run-to-run variance of the baseline arm (R3) is the largest
run total minus the smallest. A baseline whose tasks hold unequal trial counts
has no run totals, so it is ``insufficient-data``. Pass losses are counted,
so the arms must hold the same number of trials in every task: 5 of 10
treatment passes against 5 of 5 baseline passes is no loss by count. A pair
whose counts differ in any task is ``insufficient-data``. The per-task range
column is reported and never changes the verdict.

The account broker gives each account its own configuration home, which
changes the user-level settings and the initial context, so every trial of
both arms must carry one ``account_digest`` in ``run_logs/``. A trial with no
provenance line counts as ``unrecorded`` and fails that check. ``direct``
names whichever account the caller's own session used, so two ``direct``
arms never count as one shared account. An arm whose lines name two
``arm_digest`` values changed its definition mid-arm. Legacy lines, written
before the key existed, carry none; an arm with no ``arm_digest`` on any line
stays comparable, as the committed baseline is. An arm whose lines carry
``arm_digest`` and also hold a line without it that is not a legacy line has
a partly unrecorded definition and is ``insufficient-data``. Every trial of
both arms must also carry one ``grader_digest``: a pair graded by two grader
versions, or with a trial whose grader is unrecorded, measured success with
two instruments and is ``insufficient-data``.

Both arms must share one model and one reasoning effort from their manifest
rows, the arm definition the runner copied; the table loader already refuses
a trial whose usage records hold no request on its manifest model. A pair
inside one model-ladder step (``comparison_support.ladder``) is judged first
for baseline strength: with ``ALLOWED_PASS_LOSS`` = 1, a baseline that
passes too few trials cannot show a treatment loss, so the pair is
``baseline-too-weak``. Both ``inferior-success`` and ``baseline-too-weak``
are ladder failures: the next step re-runs every arm on the next model. A
legacy pair carries no thresholds and skips that line.

A reference pair compares an arm with the pre-registered reference arm it
names in ``arms.json`` (``reference_arm``), the reference in the baseline
role, so the verdict judges the arm's increment over the reference. Every
line above applies with the reference as the baseline: its run-total range is
the noise floor, and its passes set the success bar. A reference pair's
verdict judges one hypothesis and is never a ladder failure.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from comparison_support.arm_samples import ArmPair, ArmSamples
from comparison_support.config.constants import (
    ALL_LADDER_FAILURE_VERDICTS,
    ALL_SHARED_SETTING_FIELDS,
    ALLOWED_PASS_LOSS,
    BASELINE_TOO_WEAK_VERDICT,
    INFERIOR_SUCCESS_VERDICT,
    INSUFFICIENT_DATA_VERDICT,
    MINIMUM_TRIALS_PER_TASK_PER_ARM,
    NO_EFFECT_VERDICT,
    SHIP_ELIGIBLE_VERDICT,
)
from comparison_support.ladder import BaselineTooWeakThresholds
from comparison_support.mann_whitney import exact_treatment_lower_p
from token_table_support.config.constants import DIRECT_ACCOUNT, UNRECORDED_ACCOUNT


def _ratio(numerator: Fraction, denominator: Fraction) -> Fraction | None:
    return numerator / denominator if denominator else None


@dataclass(frozen=True)
class TaskComparison:
    task_id: str
    baseline_inputs: tuple[int, ...]
    treatment_inputs: tuple[int, ...]
    baseline_passes: int
    treatment_passes: int

    @property
    def baseline_count(self) -> int:
        return len(self.baseline_inputs)

    @property
    def treatment_count(self) -> int:
        return len(self.treatment_inputs)

    @property
    def baseline_mean(self) -> Fraction:
        return Fraction(sum(self.baseline_inputs), self.baseline_count)

    @property
    def treatment_mean(self) -> Fraction:
        return Fraction(sum(self.treatment_inputs), self.treatment_count)

    @property
    def baseline_min(self) -> int:
        return min(self.baseline_inputs)

    @property
    def baseline_max(self) -> int:
        return max(self.baseline_inputs)

    @property
    def treatment_min(self) -> int:
        return min(self.treatment_inputs)

    @property
    def treatment_max(self) -> int:
        return max(self.treatment_inputs)

    @property
    def baseline_range(self) -> int:
        return self.baseline_max - self.baseline_min

    @property
    def difference(self) -> Fraction:
        return self.baseline_mean - self.treatment_mean

    @property
    def reduction_factor(self) -> Fraction | None:
        return _ratio(self.baseline_mean, self.treatment_mean)

    @property
    def exceeds_baseline_range(self) -> bool:
        return self.difference > self.baseline_range

    @property
    def is_completely_separated(self) -> bool:
        return self.treatment_max < self.baseline_min

    @property
    def mann_whitney_p(self) -> Fraction:
        return exact_treatment_lower_p(self.treatment_inputs, self.baseline_inputs)

    @property
    def pass_loss(self) -> int:
        return self.baseline_passes - self.treatment_passes

    @property
    def has_enough_trials(self) -> bool:
        return min(self.baseline_count, self.treatment_count) >= MINIMUM_TRIALS_PER_TASK_PER_ARM


@dataclass(frozen=True)
class Comparison:
    harness: str
    baseline: ArmSamples
    treatment: ArmSamples
    all_tasks: tuple[TaskComparison, ...]
    records_digest: str = ""
    ladder_step: int | None = None
    thresholds: BaselineTooWeakThresholds | None = None
    is_reference_pair: bool = False

    @property
    def baseline_trial_count(self) -> int:
        return sum(each.baseline_count for each in self.all_tasks)

    @property
    def treatment_trial_count(self) -> int:
        return sum(each.treatment_count for each in self.all_tasks)

    @property
    def baseline_mean_sum(self) -> Fraction:
        return sum((each.baseline_mean for each in self.all_tasks), Fraction(0))

    @property
    def treatment_mean_sum(self) -> Fraction:
        return sum((each.treatment_mean for each in self.all_tasks), Fraction(0))

    @property
    def pooled_difference(self) -> Fraction:
        return self.baseline_mean_sum - self.treatment_mean_sum

    @property
    def pooled_reduction_factor(self) -> Fraction | None:
        return _ratio(self.baseline_mean_sum, self.treatment_mean_sum)

    @property
    def exceeding_task_count(self) -> int:
        return sum(1 for each in self.all_tasks if each.exceeds_baseline_range)

    @property
    def separated_task_count(self) -> int:
        return sum(1 for each in self.all_tasks if each.is_completely_separated)

    @property
    def has_balanced_baseline(self) -> bool:
        return len({each.baseline_count for each in self.all_tasks}) == 1

    @property
    def baseline_run_totals(self) -> tuple[int, ...]:
        return tuple(sum(each_run) for each_run in zip(*(each.baseline_inputs for each in self.all_tasks)))

    @property
    def baseline_run_range(self) -> int:
        return max(self.baseline_run_totals) - min(self.baseline_run_totals)

    @property
    def exceeds_baseline_run_range(self) -> bool:
        return self.has_balanced_baseline and self.pooled_difference > self.baseline_run_range

    @property
    def baseline_pass_count(self) -> int:
        return sum(each.baseline_passes for each in self.all_tasks)

    @property
    def treatment_pass_count(self) -> int:
        return sum(each.treatment_passes for each in self.all_tasks)

    @property
    def largest_task_pass_loss(self) -> int:
        return max(each.pass_loss for each in self.all_tasks)

    @property
    def is_non_inferior(self) -> bool:
        return (
            self.treatment_pass_count >= self.baseline_pass_count - ALLOWED_PASS_LOSS
            and self.largest_task_pass_loss <= ALLOWED_PASS_LOSS
        )

    @property
    def has_enough_trials(self) -> bool:
        return all(each.has_enough_trials for each in self.all_tasks)

    @property
    def has_matched_trial_counts(self) -> bool:
        return all(each.baseline_count == each.treatment_count for each in self.all_tasks)

    @property
    def has_shared_account(self) -> bool:
        all_accounts = self.baseline.account_counts + self.treatment.account_counts
        all_distinct = {each_account for each_account, _ in all_accounts}
        return len(all_distinct) == 1 and not all_distinct & {UNRECORDED_ACCOUNT, DIRECT_ACCOUNT}

    @property
    def has_shared_grader(self) -> bool:
        all_graders = self.baseline.grader_counts + self.treatment.grader_counts
        all_distinct = {each_grader for each_grader, _ in all_graders}
        return len(all_distinct) == 1 and UNRECORDED_ACCOUNT not in all_distinct

    @property
    def has_one_arm_definition_per_arm(self) -> bool:
        return all(
            len(each_arm.all_arm_digests) <= 1 and not each_arm.has_partial_arm_digests
            for each_arm in (self.baseline, self.treatment)
        )

    @property
    def has_shared_settings(self) -> bool:
        return all(
            getattr(self.baseline, each_field) == getattr(self.treatment, each_field)
            for each_field in ALL_SHARED_SETTING_FIELDS
        )

    @property
    def baseline_pass_fraction(self) -> Fraction:
        return Fraction(self.baseline_pass_count, self.baseline_trial_count)

    @property
    def weakest_baseline_task(self) -> TaskComparison:
        return min(self.all_tasks, key=lambda each: (Fraction(each.baseline_passes, each.baseline_count), each.task_id))

    @property
    def is_baseline_too_weak(self) -> bool:
        if self.thresholds is None:
            return False
        weakest_task = self.weakest_baseline_task
        return (
            self.baseline_pass_fraction < self.thresholds.pooled_pass_fraction_minimum
            or Fraction(weakest_task.baseline_passes, weakest_task.baseline_count)
            < self.thresholds.task_pass_fraction_minimum
        )

    @property
    def is_ladder_failure(self) -> bool:
        return not self.is_reference_pair and self.verdict in ALL_LADDER_FAILURE_VERDICTS

    @property
    def has_matching_final_usage(self) -> bool:
        return self.baseline.has_final_usage == self.treatment.has_final_usage

    @property
    def verdict(self) -> str:
        if not (
            self.has_enough_trials
            and self.has_matching_final_usage
            and self.has_shared_settings
            and self.has_balanced_baseline
            and self.has_matched_trial_counts
            and self.has_shared_account
            and self.has_shared_grader
            and self.has_one_arm_definition_per_arm
        ):
            return INSUFFICIENT_DATA_VERDICT
        if self.is_baseline_too_weak:
            return BASELINE_TOO_WEAK_VERDICT
        if not self.is_non_inferior:
            return INFERIOR_SUCCESS_VERDICT
        if self.exceeds_baseline_run_range:
            return SHIP_ELIGIBLE_VERDICT
        return NO_EFFECT_VERDICT


def compare(arm_pair: ArmPair) -> Comparison:
    """Apply the pre-registered rule to a loaded arm pair.

    Args:
        arm_pair: Output of ``load_arm_pair``.

    Returns:
        Per-task and pooled figures with the verdict, tasks sorted by id.
    """
    all_tasks = tuple(
        TaskComparison(
            task_id=each_task_id,
            baseline_inputs=arm_pair.baseline.inputs_by_task[each_task_id],
            treatment_inputs=arm_pair.treatment.inputs_by_task[each_task_id],
            baseline_passes=arm_pair.baseline.passes_by_task[each_task_id],
            treatment_passes=arm_pair.treatment.passes_by_task[each_task_id],
        )
        for each_task_id in sorted(arm_pair.baseline.inputs_by_task)
    )
    return Comparison(
        harness=arm_pair.harness,
        baseline=arm_pair.baseline,
        treatment=arm_pair.treatment,
        all_tasks=all_tasks,
        records_digest=arm_pair.records_digest,
        ladder_step=arm_pair.ladder_step,
        thresholds=arm_pair.thresholds,
        is_reference_pair=arm_pair.is_reference_pair,
    )
