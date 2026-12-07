"""Load one harness's baseline and treatment arms as per-task samples of cumulative input.

``load_trials`` and ``build_rows`` from the table builder validate every input
first. Each trial counts ``trial_totals(load_records(...)).cumulative_input``,
``modelusage.`` aggregate records included. ``ComparisonRunFatal`` names the
manifest row behind each refusal::

    baseline arm equals treatment arm            refused
    an arm with no row for the harness           refused
    the arms sit on two ladder steps, or one
        is a ladder arm and one is legacy        refused, names both steps
    a ladder pair whose baseline slot is not
        the step's baseline arm or the treatment's
        declared reference_arm, or whose
        treatment slot is a baseline arm         refused, names both arms
    a ladder pair with no ladder.json            refused
    treatment model or effort differs (R6)       loaded; the rule says insufficient-data
    a task in one arm only                       refused, names that task's first row
    a trial with outcome null                    refused, names that row
    output_tokens_final differs between arms     loaded; the rule says insufficient-data
    account_digest not one shared value          loaded; the rule says insufficient-data
    both arms direct, or a trial unrecorded       loaded; the rule says insufficient-data
    two arm_digest values inside one arm         loaded; the rule says insufficient-data
    arm_digest on some lines, missing on a
        line that is not legacy                  loaded; the rule says insufficient-data
    grader_digest not one shared recorded value  loaded; the rule says insufficient-data

A reference pair, whose baseline slot holds the ``reference_arm`` the
treatment names in ``arms.json``, loads as any baseline pair and carries
``ArmPair.is_reference_pair``; the decision rule never reads that flag, so
it judges the pair exactly as a baseline pair.

Account and arm digests come from each arm's ``run_logs/<harness>/<arm>.jsonl``
through ``token_table_support.provenance_log``. Ladder steps come from
``comparison_support.ladder``; a pair inside one ladder step also carries the
baseline-too-weak thresholds from ``ladder.json``, and a legacy pair carries none.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from comparison_support.config.constants import ARMS_FILE_NAME
from comparison_support.ladder import (
    BaselineTooWeakThresholds,
    arm_step,
    load_baseline_too_weak_thresholds,
    load_ladder_steps,
    load_reference_arms,
    step_label,
)
from token_table_support.aggregate import ArmRow, build_rows, trial_totals
from token_table_support.config.constants import MANIFEST_FILE_NAME, PASS_OUTCOME
from token_table_support.provenance_log import arm_provenance
from token_table_support.records import (
    TableBuildRunFatal,
    TrialRow,
    load_records,
    load_trials,
    trial_order_key,
)
from token_table_support.records_digest import arm_pair_records_digest


class ComparisonRunFatal(TableBuildRunFatal):
    """Refuse an arm pair the decision rule cannot judge."""


@dataclass(frozen=True)
class ArmSamples:
    arm: str
    model: str
    reasoning_effort: str | None
    has_final_usage: bool
    inputs_by_task: dict[str, tuple[int, ...]]
    passes_by_task: dict[str, int]
    account_counts: tuple[tuple[str, int], ...] = ()
    all_arm_digests: frozenset[str] = frozenset()
    grader_counts: tuple[tuple[str, int], ...] = ()
    has_partial_arm_digests: bool = False


@dataclass(frozen=True)
class ArmPair:
    harness: str
    baseline: ArmSamples
    treatment: ArmSamples
    records_digest: str = ""
    ladder_step: int | None = None
    thresholds: BaselineTooWeakThresholds | None = None
    is_reference_pair: bool = False


def _arm_trials(all_trials: Sequence[TrialRow], harness: str, arm: str) -> list[TrialRow]:
    all_arm_trials = sorted(
        (each for each in all_trials if each.harness == harness and each.arm == arm),
        key=trial_order_key,
    )
    if not all_arm_trials:
        raise ComparisonRunFatal(f"{MANIFEST_FILE_NAME}: harness {harness!r} arm {arm!r} has no rows")
    return all_arm_trials


def _is_reference_pair(root: Path, harness: str, baseline: str, treatment: str) -> bool:
    return load_reference_arms(root).get((harness, treatment)) == baseline


def _shared_ladder_step(root: Path, harness: str, baseline: str, treatment: str) -> tuple[int | None, bool]:
    step_by_arm = load_ladder_steps(root)
    baseline_identity = arm_step(harness, baseline, step_by_arm)
    treatment_identity = arm_step(harness, treatment, step_by_arm)
    baseline_step = baseline_identity.ladder_step
    treatment_step = treatment_identity.ladder_step
    if baseline_step != treatment_step:
        raise ComparisonRunFatal(
            f"harness {harness!r}: arm {treatment!r} is {step_label(treatment_step)} and arm {baseline!r}"
            f" is {step_label(baseline_step)}; a comparison pairs arms of one ladder step only"
        )
    is_reference_pair = _is_reference_pair(root, harness, baseline, treatment)
    has_baseline_role = baseline_identity.is_baseline or is_reference_pair
    if baseline_step is not None and (not has_baseline_role or treatment_identity.is_baseline):
        raise ComparisonRunFatal(
            f"harness {harness!r}: a {step_label(baseline_step)} comparison pairs the step's baseline arm"
            f" with a treatment arm, or a treatment arm with the reference arm it names in {ARMS_FILE_NAME};"
            f" got baseline {baseline!r} and treatment {treatment!r}"
        )
    return baseline_step, is_reference_pair


def _require_tasks_covered(all_arm_trials: Sequence[TrialRow], all_other_arm_trials: Sequence[TrialRow]) -> None:
    all_other_tasks = {each.task_id for each in all_other_arm_trials}
    for each_trial in sorted(all_arm_trials, key=lambda each: each.manifest_line):
        if each_trial.task_id not in all_other_tasks:
            raise ComparisonRunFatal(
                f"{each_trial.location}: task {each_trial.task_id!r} has trials in arm {each_trial.arm!r}"
                f" and none in arm {all_other_arm_trials[0].arm!r}"
            )


def _require_same_tasks(all_baseline: Sequence[TrialRow], all_treatment: Sequence[TrialRow]) -> None:
    _require_tasks_covered(all_baseline, all_treatment)
    _require_tasks_covered(all_treatment, all_baseline)


def _require_graded(all_arm_trials: Sequence[TrialRow]) -> None:
    for each_trial in sorted(all_arm_trials, key=lambda each: each.manifest_line):
        if each_trial.outcome is None:
            raise ComparisonRunFatal(
                f"{each_trial.location}: outcome is null; grade every trial of arm {each_trial.arm!r} before comparing"
            )


def _arm_samples(root: Path, all_arm_trials: Sequence[TrialRow], row: ArmRow) -> ArmSamples:
    inputs_by_task: dict[str, list[int]] = {}
    passes_by_task: dict[str, int] = {}
    provenance = arm_provenance(root, all_arm_trials)
    for each_trial in all_arm_trials:
        cumulative_input = trial_totals(load_records(root, each_trial)).cumulative_input
        inputs_by_task.setdefault(each_trial.task_id, []).append(cumulative_input)
        passes_by_task[each_trial.task_id] = passes_by_task.get(each_trial.task_id, 0) + (
            each_trial.outcome == PASS_OUTCOME
        )
    return ArmSamples(
        arm=row.arm,
        model=row.model,
        reasoning_effort=row.reasoning_effort,
        has_final_usage=row.has_final_usage,
        inputs_by_task={each_task: tuple(all_inputs) for each_task, all_inputs in inputs_by_task.items()},
        passes_by_task=passes_by_task,
        account_counts=row.account_counts,
        all_arm_digests=provenance.all_arm_digests,
        grader_counts=row.grader_counts,
        has_partial_arm_digests=provenance.has_partial_arm_digests,
    )


def load_arm_pair(root: Path, harness: str, baseline: str, treatment: str) -> ArmPair:
    """Validate the manifest and load the two arms the comparison names.

    Args:
        root: Eval root holding ``trials.jsonl`` and ``usage_records/``.
        harness: Harness both arms ran on.
        baseline: Baseline arm name.
        treatment: Treatment arm name.

    Returns:
        Both arms' per-task samples and the digest of every byte they came
        from, each task's trials ordered by trial id
        with digit runs compared as numbers, so ``t10`` follows ``t9``.

    Raises:
        TableBuildRunFatal: An input fails the table builder's validation,
            ``arms.json`` or ``ladder.json`` is refused, or
            ``ComparisonRunFatal`` for a pair the rule cannot judge.
    """
    if baseline == treatment:
        raise ComparisonRunFatal(f"baseline and treatment must differ, both are {baseline!r}")
    all_trials = load_trials(root)
    row_by_arm = {(each.harness, each.arm): each for each in build_rows(root, all_trials)}
    all_baseline = _arm_trials(all_trials, harness, baseline)
    all_treatment = _arm_trials(all_trials, harness, treatment)
    ladder_step, is_reference_pair = _shared_ladder_step(root, harness, baseline, treatment)
    _require_same_tasks(all_baseline, all_treatment)
    _require_graded([*all_baseline, *all_treatment])
    return ArmPair(
        harness=harness,
        baseline=_arm_samples(root, all_baseline, row_by_arm[(harness, baseline)]),
        treatment=_arm_samples(root, all_treatment, row_by_arm[(harness, treatment)]),
        records_digest=arm_pair_records_digest(root, [*all_baseline, *all_treatment]),
        ladder_step=ladder_step,
        thresholds=None if ladder_step is None else load_baseline_too_weak_thresholds(root),
        is_reference_pair=is_reference_pair,
    )
