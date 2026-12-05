"""Exact one-sided Mann-Whitney p-value by enumeration over the pooled multiset.

The statistic is the treatment rank sum with mid-ranks for ties. Ranks are kept
doubled, so every mid-rank is an integer. Under the null every choice of
``len(treatment)`` positions out of the pooled sample is equally likely, so the
p-value is the count of choices whose rank sum is at most the observed sum,
over ``comb(N, len(treatment))``::

    treatment [1, 2, 3, 4, 5] against baseline [6, 7, 8, 9, 10]  -> 1/252
    treatment [1, 1] against baseline [1, 2]                     -> 1/2

The count runs as a subset-sum table over integers, which visits every choice
once in aggregate and stays exact for any sample size.
"""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction
from math import comb


def _doubled_mid_ranks(all_sorted_samples: Sequence[int]) -> dict[int, int]:
    doubled_rank_by_sample: dict[int, int] = {}
    position = 0
    while position < len(all_sorted_samples):
        sample = all_sorted_samples[position]
        tie_end = position
        while tie_end < len(all_sorted_samples) and all_sorted_samples[tie_end] == sample:
            tie_end += 1
        doubled_rank_by_sample[sample] = position + 1 + tie_end
        position = tie_end
    return doubled_rank_by_sample


def _shifted_counts(count_by_sum: dict[int, int], doubled_rank: int, all_shifted_counts: dict[int, int]) -> None:
    for each_sum, each_count in count_by_sum.items():
        all_shifted_counts[each_sum + doubled_rank] = all_shifted_counts.get(each_sum + doubled_rank, 0) + each_count


def _rank_sum_counts(all_doubled_ranks: Sequence[int], chosen_count: int) -> dict[int, int]:
    all_counts_by_size: list[dict[int, int]] = [{0: 1}] + [{} for _ in range(chosen_count)]
    for each_rank in all_doubled_ranks:
        for each_size in range(chosen_count, 0, -1):
            _shifted_counts(all_counts_by_size[each_size - 1], each_rank, all_counts_by_size[each_size])
    return all_counts_by_size[chosen_count]


def exact_treatment_lower_p(all_treatment: Sequence[int], all_baseline: Sequence[int]) -> Fraction:
    """Return the exact probability of a treatment rank sum this low or lower under the null.

    Args:
        all_treatment: Treatment outcomes, at least one.
        all_baseline: Baseline outcomes, at least one.

    Returns:
        The one-sided p for the alternative that treatment outcomes are lower.

    Raises:
        ValueError: Either sample is empty.
    """
    if not all_treatment or not all_baseline:
        raise ValueError("each sample needs at least one observation")
    all_pooled = sorted([*all_treatment, *all_baseline])
    doubled_rank_by_sample = _doubled_mid_ranks(all_pooled)
    observed_sum = sum(doubled_rank_by_sample[each] for each in all_treatment)
    count_by_sum = _rank_sum_counts([doubled_rank_by_sample[each] for each in all_pooled], len(all_treatment))
    at_or_below = sum(each_count for each_sum, each_count in count_by_sum.items() if each_sum <= observed_sum)
    return Fraction(at_or_below, comb(len(all_pooled), len(all_treatment)))
