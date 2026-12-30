"""Paired statistical evaluator for comparing two setups on the same tasks.

Primary metric: finished tasks per plan dollar (passes / total_cost_usd).
Two setups are always compared on their exact intersection of task IDs.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from decimal import Decimal

from config.nightly_training_constants import (
    BINOMIAL_BASE,
    BOOTSTRAP_CI_DECIMALS,
    BOOTSTRAP_HIGH_QUANTILE,
    BOOTSTRAP_LOW_QUANTILE,
    DEFAULT_BOOTSTRAP_RESAMPLES,
    DEFAULT_BOOTSTRAP_SEED,
    DEFAULT_HOLDOUT_TARGET_GAIN,
    DEFAULT_MIN_GAIN_RATIO,
    DEFAULT_MIN_PAIRS,
    MAX_PASS_RATE_DROP,
    MCNEMAR_ALPHA,
    VERDICT_INCONCLUSIVE,
    VERDICT_KEEP,
    VERDICT_REVERT,
)
from models import PairedVerdict, TrialOutcome, VerdictKind


def exact_mcnemar_two_sided_p(baseline_only: int, candidate_only: int) -> float:
    """Compute exact two-sided McNemar binomial p-value for discordant pairs.

    Args:
        baseline_only: Count of tasks passed only by baseline.
        candidate_only: Count of tasks passed only by candidate.

    Returns:
        Two-sided exact binomial p-value clamped to ``[0.0, 1.0]``.
    """
    discordant_count = baseline_only + candidate_only
    if discordant_count == 0:
        return 1.0
    smaller_count = min(baseline_only, candidate_only)
    tail = sum(
        math.comb(discordant_count, each_index)
        for each_index in range(smaller_count + 1)
    ) / (BINOMIAL_BASE**discordant_count)
    return min(1.0, 2.0 * tail)


def paired_bootstrap_gain_ci(
    all_pairs: Sequence[tuple[TrialOutcome, TrialOutcome]],
    resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
) -> tuple[float, float]:
    """Compute a 95% paired bootstrap confidence interval for tasks_per_dollar gain ratio.

    Args:
        all_pairs: Paired ``(baseline, candidate)`` trial outcomes on shared tasks.
        resamples: Number of bootstrap draws.
        seed: Deterministic PRNG seed.

    Returns:
        Tuple of ``(low, high)`` rounded gain-ratio bounds.
    """
    pair_count = len(all_pairs)
    if pair_count == 0:
        return (0.0, 0.0)
    base_passed = tuple(1 if base_out.passed else 0 for base_out, _ in all_pairs)
    cand_passed = tuple(1 if cand_out.passed else 0 for _, cand_out in all_pairs)
    base_costs = tuple(float(base_out.cost_usd) for base_out, _ in all_pairs)
    cand_costs = tuple(float(cand_out.cost_usd) for _, cand_out in all_pairs)
    rng = random.Random(seed)
    randrange = rng.randrange
    ratios: list[float] = []
    for _ in range(resamples):
        base_pass = 0
        cand_pass = 0
        base_cost = 0.0
        cand_cost = 0.0
        for _ in range(pair_count):
            sample_index = randrange(pair_count)
            base_pass += base_passed[sample_index]
            cand_pass += cand_passed[sample_index]
            base_cost += base_costs[sample_index]
            cand_cost += cand_costs[sample_index]
        if base_pass == 0 or base_cost <= 0.0 or cand_cost <= 0.0:
            continue
        ratios.append((cand_pass / cand_cost) / (base_pass / base_cost))
    if not ratios:
        return (0.0, 0.0)
    ratios.sort()
    low_idx = max(0, int(BOOTSTRAP_LOW_QUANTILE * len(ratios)))
    high_idx = min(len(ratios) - 1, int(BOOTSTRAP_HIGH_QUANTILE * len(ratios)))
    return (
        round(ratios[low_idx], BOOTSTRAP_CI_DECIMALS),
        round(ratios[high_idx], BOOTSTRAP_CI_DECIMALS),
    )


def _empty_paired_verdict(baseline_name: str, candidate_name: str) -> PairedVerdict:
    return PairedVerdict(
        baseline_name=baseline_name,
        candidate_name=candidate_name,
        n_pairs=0,
        baseline_passes=0,
        candidate_passes=0,
        both_pass=0,
        both_fail=0,
        baseline_only_passes=0,
        candidate_only_passes=0,
        baseline_cost_usd=Decimal("0"),
        candidate_cost_usd=Decimal("0"),
        baseline_tasks_per_dollar=Decimal("0"),
        candidate_tasks_per_dollar=Decimal("0"),
        gain_ratio=Decimal("0"),
        pass_rate_delta=0.0,
        mcnemar_two_sided_p=1.0,
        gain_ratio_ci_low=0.0,
        gain_ratio_ci_high=0.0,
        verdict="inconclusive",
        reason="no shared tasks between baseline and candidate",
    )


def _decide_paired_verdict(
    n_pairs: int,
    min_pairs: int,
    baseline_passes: int,
    pass_rate_delta: float,
    mcnemar_p: float,
    gain_ratio: Decimal,
    min_gain_ratio: Decimal,
    ci_low: float,
    ci_high: float,
) -> tuple[VerdictKind, str]:
    if n_pairs < min_pairs:
        return VERDICT_INCONCLUSIVE, f"fewer than {min_pairs} paired tasks ({n_pairs})"
    if baseline_passes == 0:
        return (
            VERDICT_INCONCLUSIVE,
            "baseline passed 0 tasks; tasks_per_dollar ratio undefined",
        )
    if pass_rate_delta < -MAX_PASS_RATE_DROP and mcnemar_p < MCNEMAR_ALPHA:
        return (
            VERDICT_REVERT,
            f"statistically significant pass_rate_delta drop ({pass_rate_delta:+.3f}, p={mcnemar_p:.4f})",
        )
    if pass_rate_delta < -MAX_PASS_RATE_DROP:
        return (
            VERDICT_REVERT,
            f"pass_rate_delta ({pass_rate_delta:+.3f}) exceeds tolerance (-{MAX_PASS_RATE_DROP:.3f})",
        )
    if gain_ratio >= min_gain_ratio and Decimal(str(ci_low)) > Decimal("1.0"):
        return (
            VERDICT_KEEP,
            f"gain {gain_ratio:.2f}x tasks/dollar (95% CI [{ci_low:.2f}x, {ci_high:.2f}x]) with non-inferior passes",
        )
    if gain_ratio < Decimal("1.0"):
        return VERDICT_REVERT, f"worse tasks/dollar ({gain_ratio:.2f}x)"
    return (
        VERDICT_INCONCLUSIVE,
        f"gain {gain_ratio:.2f}x within noise (95% CI [{ci_low:.2f}x, {ci_high:.2f}x])",
    )


def _summarize_pair_metrics(
    all_pairs: Sequence[tuple[TrialOutcome, TrialOutcome]],
) -> tuple[int, int, int, int, Decimal, Decimal, Decimal, Decimal, Decimal]:
    both_pass = sum(
        1 for base_out, cand_out in all_pairs if base_out.passed and cand_out.passed
    )
    both_fail = sum(
        1
        for base_out, cand_out in all_pairs
        if not base_out.passed and not cand_out.passed
    )
    baseline_only = sum(
        1 for base_out, cand_out in all_pairs if base_out.passed and not cand_out.passed
    )
    candidate_only = sum(
        1 for base_out, cand_out in all_pairs if not base_out.passed and cand_out.passed
    )
    baseline_passes = both_pass + baseline_only
    candidate_passes = both_pass + candidate_only
    baseline_cost = sum((base_out.cost_usd for base_out, _ in all_pairs), Decimal("0"))
    candidate_cost = sum((cand_out.cost_usd for _, cand_out in all_pairs), Decimal("0"))
    baseline_tpd = (
        (Decimal(baseline_passes) / baseline_cost)
        if baseline_cost > 0
        else Decimal("0")
    )
    candidate_tpd = (
        (Decimal(candidate_passes) / candidate_cost)
        if candidate_cost > 0
        else Decimal("0")
    )
    gain_ratio = (candidate_tpd / baseline_tpd) if baseline_tpd > 0 else Decimal("0")
    return (
        both_pass,
        both_fail,
        baseline_only,
        candidate_only,
        baseline_cost,
        candidate_cost,
        baseline_tpd,
        candidate_tpd,
        gain_ratio,
    )


def _build_paired_verdict(
    baseline_name: str,
    candidate_name: str,
    all_pairs: Sequence[tuple[TrialOutcome, TrialOutcome]],
    min_pairs: int,
    min_gain_ratio: Decimal,
) -> PairedVerdict:
    n_pairs = len(all_pairs)
    (
        both_pass,
        both_fail,
        baseline_only,
        candidate_only,
        baseline_cost,
        candidate_cost,
        baseline_tpd,
        candidate_tpd,
        gain_ratio,
    ) = _summarize_pair_metrics(all_pairs)
    baseline_passes = both_pass + baseline_only
    candidate_passes = both_pass + candidate_only
    pass_rate_delta = (candidate_passes - baseline_passes) / n_pairs
    mcnemar_p = exact_mcnemar_two_sided_p(baseline_only, candidate_only)
    ci_low, ci_high = paired_bootstrap_gain_ci(all_pairs)
    verdict, reason = _decide_paired_verdict(
        n_pairs,
        min_pairs,
        baseline_passes,
        pass_rate_delta,
        mcnemar_p,
        gain_ratio,
        min_gain_ratio,
        ci_low,
        ci_high,
    )
    return PairedVerdict(
        baseline_name=baseline_name,
        candidate_name=candidate_name,
        n_pairs=n_pairs,
        baseline_passes=baseline_passes,
        candidate_passes=candidate_passes,
        both_pass=both_pass,
        both_fail=both_fail,
        baseline_only_passes=baseline_only,
        candidate_only_passes=candidate_only,
        baseline_cost_usd=baseline_cost,
        candidate_cost_usd=candidate_cost,
        baseline_tasks_per_dollar=baseline_tpd,
        candidate_tasks_per_dollar=candidate_tpd,
        gain_ratio=gain_ratio,
        pass_rate_delta=pass_rate_delta,
        mcnemar_two_sided_p=mcnemar_p,
        gain_ratio_ci_low=ci_low,
        gain_ratio_ci_high=ci_high,
        verdict=verdict,
        reason=reason,
    )


def evaluate_pair(
    all_baseline_outcomes: Sequence[TrialOutcome],
    all_candidate_outcomes: Sequence[TrialOutcome],
    *,
    min_pairs: int = DEFAULT_MIN_PAIRS,
    min_gain_ratio: Decimal = DEFAULT_MIN_GAIN_RATIO,
) -> PairedVerdict:
    """Compare candidate against baseline on the exact intersection of task IDs.

    Args:
        all_baseline_outcomes: Baseline trial outcomes.
        all_candidate_outcomes: Candidate trial outcomes.
        min_pairs: Minimum shared task pairs required before emitting keep or revert.
        min_gain_ratio: Minimum tasks_per_dollar ratio required to emit keep.

    Returns:
        PairedVerdict with counts, costs, confidence interval, and verdict.
    """
    base_by_task = {row.task_id: row for row in all_baseline_outcomes}
    cand_by_task = {row.task_id: row for row in all_candidate_outcomes}
    shared_ids = sorted(set(base_by_task) & set(cand_by_task))
    baseline_name = (
        all_baseline_outcomes[0].setup_name if all_baseline_outcomes else "baseline"
    )
    candidate_name = (
        all_candidate_outcomes[0].setup_name if all_candidate_outcomes else "candidate"
    )
    if not shared_ids:
        return _empty_paired_verdict(baseline_name, candidate_name)
    pairs = [(base_by_task[tid], cand_by_task[tid]) for tid in shared_ids]
    return _build_paired_verdict(
        baseline_name, candidate_name, pairs, min_pairs, min_gain_ratio
    )


def _evaluate_holdout_verdict(
    all_baseline_outcomes: Sequence[TrialOutcome],
    all_candidate_outcomes: Sequence[TrialOutcome],
    target_gain_ratio: Decimal,
) -> PairedVerdict:
    return evaluate_pair(
        all_baseline_outcomes,
        all_candidate_outcomes,
        min_pairs=1,
        min_gain_ratio=target_gain_ratio,
    )


def evaluate_holdout_target(
    all_baseline_outcomes: Sequence[TrialOutcome],
    all_candidate_outcomes: Sequence[TrialOutcome],
    *,
    target_gain_ratio: Decimal = DEFAULT_HOLDOUT_TARGET_GAIN,
) -> dict[str, object]:
    """Check the final holdout predicate: at least as many passes at <= 1/target cost each.

    Args:
        all_baseline_outcomes: Holdout outcomes for the reference setup.
        all_candidate_outcomes: Holdout outcomes for the candidate setup.
        target_gain_ratio: Required cost reduction multiple per passed task.

    Returns:
        Dictionary containing ``goal_met``, per-pass costs, and serialized verdict.
    """
    verdict = _evaluate_holdout_verdict(
        all_baseline_outcomes,
        all_candidate_outcomes,
        target_gain_ratio,
    )
    passes_non_inferior = verdict.candidate_passes >= verdict.baseline_passes
    cost_per_pass_base = (
        verdict.baseline_cost_usd / Decimal(verdict.baseline_passes)
        if verdict.baseline_passes > 0
        else Decimal("0")
    )
    cost_per_pass_cand = (
        verdict.candidate_cost_usd / Decimal(verdict.candidate_passes)
        if verdict.candidate_passes > 0
        else Decimal("0")
    )
    cost_target_met = (
        cost_per_pass_base > 0
        and verdict.candidate_passes > 0
        and cost_per_pass_cand <= (cost_per_pass_base / target_gain_ratio)
    )
    goal_met = passes_non_inferior and cost_target_met
    return {
        "goal_met": goal_met,
        "passes_non_inferior": passes_non_inferior,
        "cost_target_met": cost_target_met,
        "baseline_cost_per_pass_usd": f"{cost_per_pass_base:.6f}",
        "candidate_cost_per_pass_usd": f"{cost_per_pass_cand:.6f}",
        "verdict": verdict.to_dict(),
    }
