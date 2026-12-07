"""Report each harness's input reduction factor against the 100x target.

``shipped_arms.json`` declares, per harness, the zero-configuration (cold)
arms and which one is the headline::

    {"harnesses": {"claude-code": {"headline_arm": "cold-unattended-s1",
                                   "cold_arms": ["cold-unattended-s1"]}}}

Every factor is a ``token_table_support.reduction`` comparison of an arm with
its own step's baseline arm, the pooled quantity ``compare_arms.py`` reports.
A legacy arm and a reference pair never supply one. Each harness gets these
lines, in this order::

    headline (zero configuration)   the declared headline arm; "not run" when it holds no trials
    cold arm                        each other declared cold arm; "not run" when it holds no trials
    best measured arm (selected     the ship-eligible arm with the largest factor, ties to the
        after the run)              first name; "none" when no arm is ship-eligible

Only the headline line can show ``yes`` under ``100x target met``. It needs
a ship-eligible verdict and a factor of at least 100. The other lines always
show ``no``, so a factor picked after the run never meets the target. The
test reads the exact factor, so ``99.996`` shows as ``100.00x`` beside
``no``. Every factor cell is the arm table's cell for the arm, including
``not comparable`` for a pair the comparison refuses. A harness with ladder
arms that the file does not declare gets a headline line whose arm is
``not declared`` and whose factor is ``-``. With no ``shipped_arms.json`` the table has no section.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from comparison_support.config.constants import SHIP_ELIGIBLE_VERDICT
from comparison_support.decision import Comparison
from comparison_support.ladder import arm_step, baseline_arm_of
from token_table_support.aggregate import ArmRow
from token_table_support.config.constants import (
    CELL_SEPARATOR,
    IDENTIFIER_PATTERN,
    IDENTIFIER_RULE,
    LEFT_ALIGNMENT,
    LINE_TERMINATOR,
    RIGHT_ALIGNMENT,
    UNSET_EFFORT_CELL,
)
from token_table_support.config.harness_factor_layout import (
    ALL_SECTION_COLUMN_TITLES,
    BEST_LINE_LABEL,
    COLD_ARMS_KEY,
    COLD_LINE_LABEL,
    EMPTY_SECTION_CELL,
    HARNESSES_KEY,
    HEADLINE_ARM_KEY,
    HEADLINE_LINE_LABEL,
    NO_ARM_CELL,
    NOT_DECLARED_CELL,
    NOT_RUN_CELL,
    SECTION_INTRO_LINE,
    SECTION_TEXT_COLUMN_COUNT,
    SHIPPED_ARMS_FILE_NAME,
    TARGET_FACTOR,
    TARGET_MET_CELL,
    TARGET_MISSED_CELL,
)
from token_table_support.records import TableBuildRunFatal, read_utf8_text
from token_table_support.reduction import ArmKey, reduction_cells
from token_table_support.render import generated_tokens_cell
from token_table_support.strict_json import decode_strict_json


@dataclass(frozen=True)
class ShippedArms:
    headline_arm: str
    all_cold_arms: tuple[str, ...]


def _identifier(candidate: object, location: str) -> str:
    if not isinstance(candidate, str) or not IDENTIFIER_PATTERN.fullmatch(candidate):
        raise TableBuildRunFatal(
            f"{location}: must match {IDENTIFIER_RULE}, got {candidate!r}"
        )
    return candidate


def _shipped_arms(harness_fields: object, location: str) -> ShippedArms:
    if not isinstance(harness_fields, dict):
        raise TableBuildRunFatal(f"{location}: must be an object")
    headline_arm = _identifier(
        harness_fields.get(HEADLINE_ARM_KEY), f"{location}.{HEADLINE_ARM_KEY}"
    )
    all_cold_candidates = harness_fields.get(COLD_ARMS_KEY)
    if not isinstance(all_cold_candidates, list):
        raise TableBuildRunFatal(f"{location}.{COLD_ARMS_KEY}: must be a list")
    all_cold_arms = tuple(
        _identifier(each_arm, f"{location}.{COLD_ARMS_KEY}[{each_index}]")
        for each_index, each_arm in enumerate(all_cold_candidates)
    )
    if len(set(all_cold_arms)) != len(all_cold_arms):
        raise TableBuildRunFatal(f"{location}.{COLD_ARMS_KEY}: lists an arm twice")
    if headline_arm not in all_cold_arms:
        raise TableBuildRunFatal(
            f"{location}: {HEADLINE_ARM_KEY} {headline_arm!r} must be one of {COLD_ARMS_KEY}"
        )
    return ShippedArms(headline_arm=headline_arm, all_cold_arms=all_cold_arms)


def load_shipped_arms(root: Path) -> dict[str, ShippedArms] | None:
    """Read each harness's declared cold arms and headline arm.

    Args:
        root: Eval root that may hold ``shipped_arms.json``.

    Returns:
        Harness to its declaration, or None when the file is missing.

    Raises:
        TableBuildRunFatal: The file is unreadable or malformed, a name is not
            an identifier, a cold arm is listed twice, or the headline arm is
            not one of the harness's cold arms.
    """
    shipped_path = root / SHIPPED_ARMS_FILE_NAME
    if not shipped_path.exists() and not shipped_path.is_symlink():
        return None
    if shipped_path.is_symlink() or not shipped_path.is_file():
        raise TableBuildRunFatal(f"{SHIPPED_ARMS_FILE_NAME}: must be a regular file")
    shipped_text = read_utf8_text(shipped_path, SHIPPED_ARMS_FILE_NAME)
    try:
        shipped_document = decode_strict_json(shipped_text)
    except ValueError as error:
        raise TableBuildRunFatal(
            f"{SHIPPED_ARMS_FILE_NAME}: malformed JSON ({error})"
        ) from error
    all_harness_fields = (
        shipped_document.get(HARNESSES_KEY)
        if isinstance(shipped_document, dict)
        else None
    )
    if not isinstance(all_harness_fields, dict):
        raise TableBuildRunFatal(
            f"{SHIPPED_ARMS_FILE_NAME}: must be an object whose {HARNESSES_KEY!r} is an object"
        )
    shipped_by_harness: dict[str, ShippedArms] = {}
    for each_harness, each_fields in all_harness_fields.items():
        location = f"{SHIPPED_ARMS_FILE_NAME}: {HARNESSES_KEY}.{each_harness}"
        _identifier(each_harness, location)
        shipped_by_harness[each_harness] = _shipped_arms(each_fields, location)
    return shipped_by_harness


@dataclass(frozen=True)
class FactorInputs:
    row_by_arm: Mapping[ArmKey, ArmRow]
    step_by_arm: Mapping[ArmKey, int]
    comparison_by_arm: Mapping[ArmKey, Comparison | None]


def _is_target_met(comparison: Comparison) -> bool:
    factor = comparison.pooled_reduction_factor
    return (
        comparison.verdict == SHIP_ELIGIBLE_VERDICT
        and factor is not None
        and factor >= TARGET_FACTOR
    )


def _placeholder_cells(harness: str, label: str, arm_cell: str, reduction_cell: str) -> list[str]:
    return [
        harness,
        label,
        arm_cell,
        EMPTY_SECTION_CELL,
        EMPTY_SECTION_CELL,
        EMPTY_SECTION_CELL,
        reduction_cell,
        EMPTY_SECTION_CELL,
        TARGET_MISSED_CELL,
        EMPTY_SECTION_CELL,
        EMPTY_SECTION_CELL,
    ]


def _step_baseline_row(harness: str, arm: str, ladder_step: int | None, inputs: FactorInputs) -> ArmRow | None:
    if ladder_step is None:
        return None
    all_arm_names = {each_arm for each_harness, each_arm in inputs.row_by_arm if each_harness == harness}
    baseline_arm = baseline_arm_of(harness, arm, all_arm_names, inputs.step_by_arm)
    return None if baseline_arm is None else inputs.row_by_arm[(harness, baseline_arm)]


def _arm_cells(
    harness: str, label: str, arm: str, inputs: FactorInputs, *, can_meet_target: bool
) -> list[str]:
    arm_key = (harness, arm)
    row = inputs.row_by_arm.get(arm_key)
    if row is None:
        return _placeholder_cells(harness, label, arm, NOT_RUN_CELL)
    ladder_step = arm_step(harness, arm, inputs.step_by_arm).ladder_step
    comparison = inputs.comparison_by_arm.get(arm_key)
    baseline_row = _step_baseline_row(harness, arm, ladder_step, inputs)
    is_target_met = (
        can_meet_target and comparison is not None and _is_target_met(comparison)
    )
    return [
        harness,
        label,
        arm,
        EMPTY_SECTION_CELL if ladder_step is None else str(ladder_step),
        row.model,
        row.reasoning_effort or UNSET_EFFORT_CELL,
        reduction_cells(inputs.comparison_by_arm).get(arm_key, EMPTY_SECTION_CELL),
        EMPTY_SECTION_CELL if comparison is None else comparison.verdict,
        TARGET_MET_CELL if is_target_met else TARGET_MISSED_CELL,
        generated_tokens_cell(row),
        EMPTY_SECTION_CELL if baseline_row is None else generated_tokens_cell(baseline_row),
    ]


def best_measured_arm(
    harness: str, comparison_by_arm: Mapping[ArmKey, Comparison | None]
) -> str | None:
    """Return the harness's ship-eligible arm with the largest factor against its step baseline.

    Args:
        harness: The harness name.
        comparison_by_arm: Output of ``reduction.compare_ladder_arms``.

    Returns:
        The arm name, ties going to the first name in sort order, or None
        when no arm of the harness is ship-eligible.
    """
    all_candidates: list[tuple[Fraction, str]] = []
    for (each_harness, each_arm), each_comparison in comparison_by_arm.items():
        if each_harness != harness or each_comparison is None:
            continue
        factor = each_comparison.pooled_reduction_factor
        if each_comparison.verdict == SHIP_ELIGIBLE_VERDICT and factor is not None:
            all_candidates.append((factor, each_arm))
    if not all_candidates:
        return None
    return min(all_candidates, key=lambda each: (-each[0], each[1]))[1]


def _harness_lines(
    harness: str, shipped: ShippedArms | None, inputs: FactorInputs
) -> list[list[str]]:
    if shipped is None:
        all_lines = [_placeholder_cells(harness, HEADLINE_LINE_LABEL, NOT_DECLARED_CELL, EMPTY_SECTION_CELL)]
    else:
        all_lines = [
            _arm_cells(
                harness,
                HEADLINE_LINE_LABEL,
                shipped.headline_arm,
                inputs,
                can_meet_target=True,
            )
        ]
        all_lines.extend(
            _arm_cells(
                harness, COLD_LINE_LABEL, each_arm, inputs, can_meet_target=False
            )
            for each_arm in shipped.all_cold_arms
            if each_arm != shipped.headline_arm
        )
    best_arm = best_measured_arm(harness, inputs.comparison_by_arm)
    if best_arm is None:
        all_lines.append(_placeholder_cells(harness, BEST_LINE_LABEL, NO_ARM_CELL, EMPTY_SECTION_CELL))
    else:
        all_lines.append(
            _arm_cells(
                harness, BEST_LINE_LABEL, best_arm, inputs, can_meet_target=False
            )
        )
    return all_lines


def _table_line(all_cells: Sequence[str]) -> str:
    return f"| {CELL_SEPARATOR.join(all_cells)} |{LINE_TERMINATOR}"


def render_harness_section(
    shipped_by_harness: Mapping[str, ShippedArms] | None,
    all_rows: Sequence[ArmRow],
    step_by_arm: Mapping[ArmKey, int],
    comparison_by_arm: Mapping[ArmKey, Comparison | None],
) -> str:
    """Render the reduction-factor-per-harness section that follows the arm table.

    Args:
        shipped_by_harness: Output of ``load_shipped_arms``.
        all_rows: Rows from ``build_rows``.
        step_by_arm: Output of ``comparison_support.ladder.load_ladder_steps``.
        comparison_by_arm: Output of ``reduction.compare_ladder_arms``.

    Returns:
        The intro line, a blank line and the section table, ending with one
        newline; empty when ``shipped_by_harness`` is None.
    """
    if shipped_by_harness is None:
        return ""
    inputs = FactorInputs(
        row_by_arm={(each.harness, each.arm): each for each in all_rows},
        step_by_arm=step_by_arm,
        comparison_by_arm=comparison_by_arm,
    )
    all_ladder_harnesses = {
        each.harness
        for each in all_rows
        if arm_step(each.harness, each.arm, step_by_arm).ladder_step is not None
    }
    numeric_column_count = len(ALL_SECTION_COLUMN_TITLES) - SECTION_TEXT_COLUMN_COUNT
    alignment = [LEFT_ALIGNMENT] * SECTION_TEXT_COLUMN_COUNT + [
        RIGHT_ALIGNMENT
    ] * numeric_column_count
    all_text_lines = [SECTION_INTRO_LINE + LINE_TERMINATOR, LINE_TERMINATOR]
    all_text_lines.extend(
        _table_line(each) for each in (ALL_SECTION_COLUMN_TITLES, alignment)
    )
    for each_harness in sorted(set(shipped_by_harness) | all_ladder_harnesses):
        all_text_lines.extend(
            _table_line(each_cells)
            for each_cells in _harness_lines(
                each_harness, shipped_by_harness.get(each_harness), inputs
            )
        )
    return "".join(all_text_lines)
