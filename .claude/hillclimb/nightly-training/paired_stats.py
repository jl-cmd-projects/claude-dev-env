"""Paired statistical evaluator for comparing two setups on the same tasks.

Primary metric: finished tasks per plan dollar (passes / total_cost_usd).
Two setups are always compared on their exact intersection of task IDs.
"""

from __future__ import annotations

import math
import random
from decimal import Decimal
from typing import Sequence

from models import PairedVerdict, TrialOutcome, VerdictKind


def exact_mcnemar_two_sided_p(baseline_only: int, candidate_only: int) -> float:
    """Compute exact two-sided McNemar binomial p-value for discordant pairs."""
    n = baseline_only + candidate_only
    if n == 0:
        return 1.0
    k = min(baseline_only, candidate_only)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2**n)
    return min(1.0, 2.0 * tail)


def paired_bootstrap_gain_ci(
    pairs: Sequence[tuple[TrialOutcome, TrialOutcome]],
    resamples: int = 2000,
    seed: int = 20261229,
) -> tuple[float, float]:
    """Compute a 95% paired bootstrap confidence interval for tasks-per-dollar gain ratio."""
    n = len(pairs)
    if n == 0:
        return (0.0, 0.0)
    rng = random.Random(seed)
    ratios: list[float] = []
    for _ in range(resamples):
        b_pass = 0
        c_pass = 0
        b_cost = 0.0
        c_cost = 0.0
        for _ in range(n):
            b, c = pairs[rng.randrange(n)]
            if b.passed:
                b_pass += 1
            if c.passed:
                c_pass += 1
            b_cost += float(b.cost_usd)
            c_cost += float(c.cost_usd)
        if b_pass == 0 or b_cost <= 0.0 or c_cost <= 0.0:
            continue
        b_rate = b_pass / b_cost
        c_rate = c_pass / c_cost
        ratios.append(c_rate / b_rate)
    if not ratios:
        return (0.0, 0.0)
    ratios.sort()
    low_idx = max(0, int(0.025 * len(ratios)))
    high_idx = min(len(ratios) - 1, int(0.975 * len(ratios)))
    return (round(ratios[low_idx], 4), round(ratios[high_idx], 4))


def evaluate_pair(
    baseline_outcomes: Sequence[TrialOutcome],
    candidate_outcomes: Sequence[TrialOutcome],
    *,
    min_pairs: int = 20,
    max_pass_rate_drop: float = 0.02,
    min_gain_ratio: Decimal = Decimal("1.05"),
    bootstrap_resamples: int = 2000,
    seed: int = 20261229,
) -> PairedVerdict:
    """Compare candidate against baseline on the exact intersection of task IDs."""
    base_by_task = {row.task_id: row for row in baseline_outcomes}
    cand_by_task = {row.task_id: row for row in candidate_outcomes}
    shared_ids = sorted(set(base_by_task) & set(cand_by_task))

    baseline_name = baseline_outcomes[0].setup_name if baseline_outcomes else "baseline"
    candidate_name = candidate_outcomes[0].setup_name if candidate_outcomes else "candidate"

    if not shared_ids:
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

    pairs = [(base_by_task[tid], cand_by_task[tid]) for tid in shared_ids]
    n_pairs = len(pairs)
    both_pass = sum(1 for b, c in pairs if b.passed and c.passed)
    both_fail = sum(1 for b, c in pairs if not b.passed and not c.passed)
    baseline_only = sum(1 for b, c in pairs if b.passed and not c.passed)
    candidate_only = sum(1 for b, c in pairs if not b.passed and c.passed)
    baseline_passes = both_pass + baseline_only
    candidate_passes = both_pass + candidate_only

    baseline_cost = sum((b.cost_usd for b, _ in pairs), Decimal("0"))
    candidate_cost = sum((c.cost_usd for _, c in pairs), Decimal("0"))

    baseline_tpd = (Decimal(baseline_passes) / baseline_cost) if baseline_cost > 0 else Decimal("0")
    candidate_tpd = (Decimal(candidate_passes) / candidate_cost) if candidate_cost > 0 else Decimal("0")
    gain_ratio = (candidate_tpd / baseline_tpd) if baseline_tpd > 0 else Decimal("0")

    pass_rate_delta = (candidate_passes - baseline_passes) / n_pairs
    mcnemar_p = exact_mcnemar_two_sided_p(baseline_only, candidate_only)
    ci_low, ci_high = paired_bootstrap_gain_ci(pairs, resamples=bootstrap_resamples, seed=seed)

    verdict: VerdictKind
    if n_pairs < min_pairs:
        verdict = "inconclusive"
        reason = f"fewer than {min_pairs} paired tasks ({n_pairs})"
    elif baseline_passes == 0:
        verdict = "inconclusive"
        reason = "baseline passed 0 tasks; tasks-per-dollar ratio undefined"
    elif pass_rate_delta < -max_pass_rate_drop and mcnemar_p < 0.05:
        verdict = "revert"
        reason = f"statistically significant pass-rate drop ({pass_rate_delta:+.3f}, p={mcnemar_p:.4f})"
    elif pass_rate_delta < -max_pass_rate_drop:
        verdict = "revert"
        reason = f"pass-rate drop ({pass_rate_delta:+.3f}) exceeds tolerance (-{max_pass_rate_drop:.3f})"
    elif gain_ratio >= min_gain_ratio and Decimal(str(ci_low)) > Decimal("1.0"):
        verdict = "keep"
        reason = f"gain {gain_ratio:.2f}x tasks/dollar (95% CI [{ci_low:.2f}x, {ci_high:.2f}x]) with non-inferior passes"
    elif gain_ratio < Decimal("1.0"):
        verdict = "revert"
        reason = f"worse tasks/dollar ({gain_ratio:.2f}x)"
    else:
        verdict = "inconclusive"
        reason = f"gain {gain_ratio:.2f}x within noise (95% CI [{ci_low:.2f}x, {ci_high:.2f}x])"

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


def evaluate_holdout_target(
    baseline_outcomes: Sequence[TrialOutcome],
    candidate_outcomes: Sequence[TrialOutcome],
    *,
    target_gain_ratio: Decimal = Decimal("4.0"),
) -> dict[str, object]:
    """Check the final holdout predicate: at least as many passes at <= 1/target cost each."""
    verdict = evaluate_pair(
        baseline_outcomes,
        candidate_outcomes,
        min_pairs=1,
        max_pass_rate_drop=0.0,
        min_gain_ratio=target_gain_ratio,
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
    quarter_cost_met = (
        cost_per_pass_base > 0
        and verdict.candidate_passes > 0
        and cost_per_pass_cand <= (cost_per_pass_base / target_gain_ratio)
    )
    goal_met = passes_non_inferior and quarter_cost_met and verdict.gain_ratio >= target_gain_ratio
    return {
        "goal_met": goal_met,
        "passes_non_inferior": passes_non_inferior,
        "quarter_cost_met": quarter_cost_met,
        "baseline_cost_per_pass_usd": f"{cost_per_pass_base:.6f}",
        "candidate_cost_per_pass_usd": f"{cost_per_pass_cand:.6f}",
        "verdict": verdict.to_dict(),
    }
