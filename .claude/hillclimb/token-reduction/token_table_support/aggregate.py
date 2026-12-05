"""Reduce validated usage records to per-trial totals and per-arm rows.

Means stay exact fractions here. Rounding happens only in ``render``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from token_table_support.config.constants import PASS_OUTCOME
from token_table_support.provenance_log import ArmProvenance, arm_provenance
from token_table_support.records import (
    TableBuildRunFatal,
    TrialRow,
    UsageRecord,
    load_records,
    require_records_tree,
    trial_order_key,
)


@dataclass(frozen=True)
class TrialTotals:
    request_count: int
    first_context_length: int
    uncached_input: int
    cache_write: int
    cache_read: int
    generated: int

    @property
    def cumulative_input(self) -> int:
        return self.uncached_input + self.cache_write + self.cache_read


@dataclass(frozen=True)
class ArmRow:
    harness: str
    arm: str
    model: str
    reasoning_effort: str | None
    has_final_usage: bool
    task_count: int
    trial_count: int
    mean_requests: Fraction
    mean_initial_context: Fraction
    mean_uncached_input: Fraction
    mean_cache_write: Fraction
    mean_cache_read: Fraction
    mean_cumulative_input: Fraction
    min_cumulative_input: int
    max_cumulative_input: int
    mean_generated: Fraction
    pass_count: int
    graded_count: int
    account_counts: tuple[tuple[str, int], ...]
    grader_counts: tuple[tuple[str, int], ...] = ()


def _arm_settings(trial: TrialRow) -> dict[str, object]:
    return {
        "model": trial.model,
        "reasoning_effort": trial.reasoning_effort,
        "output_tokens_final": trial.has_final_usage,
    }


def _require_arm_agreement(all_arm_trials: Sequence[TrialRow]) -> None:
    first_trial = all_arm_trials[0]
    first_settings = _arm_settings(first_trial)
    arm_label = f"harness {first_trial.harness!r} arm {first_trial.arm!r}"
    all_disagreements = [
        (each_trial, each_field, each_setting)
        for each_trial in all_arm_trials[1:]
        for each_field, each_setting in _arm_settings(each_trial).items()
        if each_setting != first_settings[each_field]
    ]
    if not all_disagreements:
        return
    trial, field_name, setting = all_disagreements[0]
    raise TableBuildRunFatal(
        f"{trial.location}: {field_name} {setting!r} disagrees with"
        f" {first_settings[field_name]!r} at {first_trial.location} for {arm_label}"
    )


def require_arm_agreement(all_trials: Sequence[TrialRow]) -> None:
    """Refuse an arm whose rows disagree on model, reasoning effort or ``output_tokens_final``.

    Args:
        all_trials: Manifest rows from ``load_trials``, any number of arms.

    Raises:
        TableBuildRunFatal: A row of an arm disagrees with that arm's first row
            in task and trial order; the message names both rows.
    """
    for each_arm_trials in _trials_by_arm(all_trials).values():
        _require_arm_agreement(each_arm_trials)


def _trials_by_arm(all_trials: Sequence[TrialRow]) -> dict[tuple[str, str], list[TrialRow]]:
    trials_by_arm: dict[tuple[str, str], list[TrialRow]] = {}
    for each_trial in all_trials:
        trials_by_arm.setdefault((each_trial.harness, each_trial.arm), []).append(each_trial)
    return {
        each_arm_key: sorted(trials_by_arm[each_arm_key], key=trial_order_key)
        for each_arm_key in sorted(trials_by_arm)
    }


def trial_totals(all_records: Sequence[UsageRecord]) -> TrialTotals:
    """Sum one trial's records.

    Args:
        all_records: The trial's records in request order, at least one request record.

    Returns:
        Request count and first-request context length over request records,
        and the four token sums over every record, aggregates included.
    """
    all_requests = [each_record for each_record in all_records if not each_record.is_aggregate]
    first_record = all_requests[0]
    return TrialTotals(
        request_count=len(all_requests),
        first_context_length=first_record.uncached_input_tokens
        + first_record.cache_write_tokens
        + first_record.cache_read_tokens,
        uncached_input=sum(each.uncached_input_tokens for each in all_records),
        cache_write=sum(each.cache_write_tokens for each in all_records),
        cache_read=sum(each.cache_read_tokens for each in all_records),
        generated=sum(each.generated_tokens for each in all_records),
    )


def _mean(all_counts: Sequence[int]) -> Fraction:
    return Fraction(sum(all_counts), len(all_counts))


def _arm_row(
    all_arm_trials: Sequence[TrialRow], all_totals: Sequence[TrialTotals], provenance: ArmProvenance
) -> ArmRow:
    first_trial = all_arm_trials[0]
    all_cumulative = [each.cumulative_input for each in all_totals]
    all_graded = [each for each in all_arm_trials if each.outcome is not None]
    return ArmRow(
        harness=first_trial.harness,
        arm=first_trial.arm,
        model=first_trial.model,
        reasoning_effort=first_trial.reasoning_effort,
        has_final_usage=all(each.has_final_usage for each in all_arm_trials),
        task_count=len({each.task_id for each in all_arm_trials}),
        trial_count=len(all_arm_trials),
        mean_requests=_mean([each.request_count for each in all_totals]),
        mean_initial_context=_mean([each.first_context_length for each in all_totals]),
        mean_uncached_input=_mean([each.uncached_input for each in all_totals]),
        mean_cache_write=_mean([each.cache_write for each in all_totals]),
        mean_cache_read=_mean([each.cache_read for each in all_totals]),
        mean_cumulative_input=_mean(all_cumulative),
        min_cumulative_input=min(all_cumulative),
        max_cumulative_input=max(all_cumulative),
        mean_generated=_mean([each.generated for each in all_totals]),
        pass_count=sum(1 for each in all_graded if each.outcome == PASS_OUTCOME),
        graded_count=len(all_graded),
        account_counts=provenance.account_counts,
        grader_counts=provenance.grader_counts,
    )


def build_rows(root: Path, all_trials: Sequence[TrialRow]) -> list[ArmRow]:
    """Validate every records file and aggregate one row per harness and arm.

    Args:
        root: Eval root holding ``usage_records/``.
        all_trials: Manifest rows from ``load_trials``.

    Returns:
        Rows sorted by harness then arm, independent of manifest order, each
        with the account and grader digests its trials ran on from ``run_logs/``.

    Raises:
        TableBuildRunFatal: The records tree, a records file, an arm or an
            arm's provenance log fails validation.
    """
    require_records_tree(root, all_trials)
    require_arm_agreement(all_trials)
    all_rows: list[ArmRow] = []
    for each_arm_trials in _trials_by_arm(all_trials).values():
        all_totals = [trial_totals(load_records(root, each)) for each in each_arm_trials]
        all_rows.append(_arm_row(each_arm_trials, all_totals, arm_provenance(root, each_arm_trials)))
    return all_rows
