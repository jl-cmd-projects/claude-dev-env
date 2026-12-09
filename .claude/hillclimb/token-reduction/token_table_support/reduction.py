"""Judge each ladder arm against its step's baseline arm with the committed comparison code.

The table's ``input reduction vs step baseline`` cell is the pooled factor
``compare_arms.py`` reports for the same pair: the sum over tasks of the
baseline arm's per-task mean cumulative input, divided by the same sum for the
arm. It comes from ``comparison_support.arm_samples.load_arm_pair`` and
``comparison_support.decision.compare``, so the table and ``comparisons.md``
share one computation::

    ladder arm with a same-step baseline        -> Comparison
    the comparison refuses the pair             -> None, cell "not comparable"
    baseline arm, legacy arm, or no step baseline -> absent, cell "-"

A legacy arm never gets a factor, and a reference pair (an arm against the
``reference_arm`` it names in ``arms.json``) never supplies one: the pair is
always the arm against its own step's baseline.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

from comparison_support.arm_samples import ComparisonRunFatal, load_arm_pair
from comparison_support.config.constants import (
    FACTOR_STEP,
    FACTOR_SUFFIX,
    UNDEFINED_FACTOR_CELL,
)
from comparison_support.decision import Comparison, compare
from comparison_support.ladder import arm_step, baseline_arm_of
from token_table_support.aggregate import ArmRow
from token_table_support.config.table_layout import NOT_COMPARABLE_CELL
from token_table_support.render import rounded

ArmKey = tuple[str, str]


def compare_ladder_arms(
    root: Path, all_rows: Sequence[ArmRow], step_by_arm: Mapping[ArmKey, int]
) -> dict[ArmKey, Comparison | None]:
    """Compare every ladder arm that is not a baseline with its step's baseline arm.

    Args:
        root: Eval root holding the records, ``arms.json`` and ``ladder.json``.
        all_rows: Rows from ``build_rows``.
        step_by_arm: Output of ``comparison_support.ladder.load_ladder_steps``.

    Returns:
        ``(harness, arm)`` to its comparison, or None when the comparison
        refuses the pair, for every ladder arm whose step's baseline holds trials.

    Raises:
        TableBuildRunFatal: One step holds two baseline arms, ``arms.json``
            holds a ``reference_arm`` that ``comparison_support.ladder``
            refuses, or a pair passes the task and grading checks while
            ``ladder.json`` is missing or malformed; ``compare_arms.py``
            refuses each.
    """
    arm_names_by_harness: dict[str, set[str]] = {}
    for each_row in all_rows:
        arm_names_by_harness.setdefault(each_row.harness, set()).add(each_row.arm)
    comparison_by_arm: dict[ArmKey, Comparison | None] = {}
    for each_row in all_rows:
        if arm_step(each_row.harness, each_row.arm, step_by_arm).ladder_step is None:
            continue
        baseline_arm = baseline_arm_of(
            each_row.harness,
            each_row.arm,
            arm_names_by_harness[each_row.harness],
            step_by_arm,
        )
        if baseline_arm is None:
            continue
        try:
            arm_pair = load_arm_pair(root, each_row.harness, baseline_arm, each_row.arm)
        except ComparisonRunFatal:
            comparison_by_arm[(each_row.harness, each_row.arm)] = None
            continue
        comparison_by_arm[(each_row.harness, each_row.arm)] = compare(arm_pair)
    return comparison_by_arm


def factor_cell(comparison: Comparison) -> str:
    """Return the pooled factor as ``comparisons.md`` writes it.

    Args:
        comparison: A comparison from ``compare_ladder_arms``.

    Returns:
        The factor rounded half up to two decimal places with an ``x``, such
        as ``11.19x``, or ``undefined`` when the arm's summed means are zero.
    """
    factor = comparison.pooled_reduction_factor
    if factor is None:
        return UNDEFINED_FACTOR_CELL
    return f"{rounded(factor, FACTOR_STEP):,}{FACTOR_SUFFIX}"


def reduction_cells(comparison_by_arm: Mapping[ArmKey, Comparison | None]) -> dict[ArmKey, str]:
    """Return the ``input reduction vs step baseline`` cell of every compared arm.

    Args:
        comparison_by_arm: Output of ``compare_ladder_arms``.

    Returns:
        ``(harness, arm)`` to its factor cell, or ``not comparable`` for a
        refused pair; a row absent here shows ``-``.
    """
    return {
        each_key: NOT_COMPARABLE_CELL if each_comparison is None else factor_cell(each_comparison)
        for each_key, each_comparison in comparison_by_arm.items()
    }
