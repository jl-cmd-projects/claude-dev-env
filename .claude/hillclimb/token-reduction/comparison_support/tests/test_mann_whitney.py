"""Check the exact one-sided Mann-Whitney p-value against hand-computed cases."""

from __future__ import annotations

import itertools
from fractions import Fraction
from math import comb

import pytest

from comparison_support.mann_whitney import exact_treatment_lower_p


def _brute_force_p(all_treatment: list[int], all_baseline: list[int]) -> Fraction:
    all_pooled = sorted(all_treatment + all_baseline)
    all_doubled_ranks = [
        all_pooled.index(each) * 2 + all_pooled.count(each) + 1 for each in all_pooled
    ]
    observed = sum(all_doubled_ranks[all_pooled.index(each)] for each in all_treatment)
    all_sums = [
        sum(all_doubled_ranks[each_position] for each_position in each_subset)
        for each_subset in itertools.combinations(range(len(all_pooled)), len(all_treatment))
    ]
    return Fraction(sum(1 for each in all_sums if each <= observed), comb(len(all_pooled), len(all_treatment)))


def test_complete_separation_five_versus_five_is_one_in_252() -> None:
    assert exact_treatment_lower_p([1, 2, 3, 4, 5], [6, 7, 8, 9, 10]) == Fraction(1, 252)


def test_one_swapped_pair_five_versus_five_is_two_in_252() -> None:
    assert exact_treatment_lower_p([1, 2, 3, 4, 6], [5, 7, 8, 9, 10]) == Fraction(1, 126)


def test_treatment_above_every_baseline_trial_is_one() -> None:
    assert exact_treatment_lower_p([6, 7, 8, 9, 10], [1, 2, 3, 4, 5]) == 1


def test_ties_use_mid_ranks_over_the_pooled_multiset() -> None:
    assert exact_treatment_lower_p([1, 1], [1, 2]) == Fraction(1, 2)


def test_every_sample_tied_is_one() -> None:
    assert exact_treatment_lower_p([7, 7, 7], [7, 7]) == 1


def test_unequal_counts() -> None:
    assert exact_treatment_lower_p([1], [3, 4, 5]) == Fraction(1, 4)
    assert exact_treatment_lower_p([1, 4], [2, 3]) == Fraction(2, 3)
    assert exact_treatment_lower_p([1, 2, 3, 4, 5, 6], [7, 8, 9, 10, 11]) == Fraction(1, 462)


@pytest.mark.parametrize(
    ("all_treatment", "all_baseline"),
    [
        ([3, 3, 5, 1, 2], [3, 4, 4, 6, 2]),
        ([10, 10, 10, 9], [10, 11, 9, 9, 12, 8]),
        ([5, 6, 7], [1, 2, 3, 4, 5, 6, 7]),
    ],
)
def test_matches_brute_force_enumeration(all_treatment: list[int], all_baseline: list[int]) -> None:
    assert exact_treatment_lower_p(all_treatment, all_baseline) == _brute_force_p(all_treatment, all_baseline)


def test_empty_sample_is_refused() -> None:
    with pytest.raises(ValueError, match="at least one observation"):
        exact_treatment_lower_p([], [1])
