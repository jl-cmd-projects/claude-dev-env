"""Render arm rows as a Markdown table and diff it against the committed copy.

Means divide in ``decimal`` at 60 significant digits and round
``ROUND_HALF_UP``: tokens to whole numbers with comma separators, requests per
trial to one decimal place::

    trial cumulative inputs 1 and 2      -> mean 1.5     -> "2"
    trial outputs 2,499 and 2,500        -> mean 2,499.5 -> "2,500"
    requests 1 and 2                     -> mean 1.5     -> "1.5"

Every text cell is an identifier from ``[A-Za-z0-9._-]+`` or ``unset``, so no
cell needs escaping. The ``input reduction vs step baseline`` cell comes from
``token_table_support.reduction``: the pooled factor ``compare_arms.py``
reports for the arm against its step's baseline arm, such as ``11.19x``,
``undefined`` when the arm's summed means are zero, ``not comparable`` when
the comparison refuses the pair, and ``-`` for a baseline arm, a legacy arm,
or an arm whose step has no baseline. Rows sort by harness, then model-ladder step, then arm,
so each step's arms sit together after the legacy arms, whose ``ladder step``
cell is ``-``; the model and reasoning effort cells show what each step ran
on. The output cell ends with `` (partial)`` when the arm's records carry
streaming-start output counts. The accounts cell lists each
``account_digest`` the arm's provenance log names with its trial count, so a
mixed arm shows every account: ``0d6e4079e367 (34), dc814dd1fe68 (1)``.
The graders cell lists each ``grader_digest`` the same way, ``unrecorded`` for
a trial whose provenance line predates the key, such as ``unrecorded (35)``.

When ``shipped_arms.json`` exists, the reduction factor of each harness
against the 100x target follows the table (``token_table_support.harness_factors``).

Below the table, ``Records digest`` is SHA-256 over the exact bytes of every
file the table read, so ``--check`` fails on any byte change in a record, the
manifest or a provenance log, including one that leaves every rounded cell
unchanged.
"""

from __future__ import annotations

import difflib
from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal, localcontext
from fractions import Fraction

from token_table_support.aggregate import ArmRow
from token_table_support.config.constants import (
    CELL_SEPARATOR,
    DECIMAL_PRECISION,
    DIFF_FROM_LABEL,
    DIFF_TO_LABEL,
    LEFT_ALIGNMENT,
    LINE_TERMINATOR,
    PARTIAL_OUTPUT_SUFFIX,
    RECORDS_DIGEST_LINE_TEMPLATE,
    RIGHT_ALIGNMENT,
    TENTH_STEP,
    UNGRADED_CELL,
    UNSET_EFFORT_CELL,
    WHOLE_STEP,
)
from token_table_support.config.table_layout import (
    ALL_COLUMN_TITLES,
    LEGACY_STEP_CELL,
    LEGACY_STEP_SORT_KEY,
    NO_FACTOR_CELL,
    TEXT_COLUMN_COUNT,
)
from token_table_support.provenance_log import account_counts_text


def rounded(exact_mean: Fraction, step: str) -> Decimal:
    """Divide an exact mean in ``decimal`` and round it half up to ``step``.

    Args:
        exact_mean: The mean as an exact fraction.
        step: Quantum to round to, such as ``"1"`` or ``"0.1"``.

    Returns:
        The rounded decimal.
    """
    with localcontext() as decimal_context:
        decimal_context.prec = DECIMAL_PRECISION
        quotient = Decimal(exact_mean.numerator) / Decimal(exact_mean.denominator)
        return quotient.quantize(Decimal(step), rounding=ROUND_HALF_UP)


def _tokens_cell(token_count: Fraction | int) -> str:
    return f"{int(rounded(Fraction(token_count), WHOLE_STEP)):,}"


def generated_tokens_cell(row: ArmRow) -> str:
    """Return the arm's mean output per trial, ending in `` (partial)`` for streaming-start counts.

    Args:
        row: A row from ``build_rows``.

    Returns:
        The rounded mean with comma separators, such as ``2,500`` or ``440 (partial)``.
    """
    generated_suffix = "" if row.has_final_usage else PARTIAL_OUTPUT_SUFFIX
    return _tokens_cell(row.mean_generated) + generated_suffix


def _row_cells(row: ArmRow, ladder_step: int | None, reduction_cell: str) -> list[str]:
    success_cell = f"{row.pass_count}/{row.graded_count}" if row.graded_count else UNGRADED_CELL
    range_cell = f"{_tokens_cell(row.min_cumulative_input)} to {_tokens_cell(row.max_cumulative_input)}"
    return [
        row.harness,
        row.arm,
        LEGACY_STEP_CELL if ladder_step is None else str(ladder_step),
        row.model,
        row.reasoning_effort or UNSET_EFFORT_CELL,
        str(row.task_count),
        str(row.trial_count),
        f"{rounded(row.mean_requests, TENTH_STEP):,}",
        _tokens_cell(row.mean_initial_context),
        _tokens_cell(row.mean_uncached_input),
        _tokens_cell(row.mean_cache_write),
        _tokens_cell(row.mean_cache_read),
        _tokens_cell(row.mean_cumulative_input),
        range_cell,
        reduction_cell,
        generated_tokens_cell(row),
        success_cell,
        account_counts_text(row.account_counts),
        account_counts_text(row.grader_counts),
    ]


def _table_line(all_cells: Sequence[str]) -> str:
    return f"| {CELL_SEPARATOR.join(all_cells)} |{LINE_TERMINATOR}"


def render_table(
    all_rows: Sequence[ArmRow],
    records_digest: str,
    step_by_arm: Mapping[tuple[str, str], int | None] | None = None,
    reduction_by_arm: Mapping[tuple[str, str], str] | None = None,
    harness_section: str = "",
) -> str:
    """Render rows as a GitHub-flavored Markdown table followed by the records digest.

    Args:
        all_rows: Rows from ``build_rows``.
        records_digest: ``records_digest.table_records_digest`` of the files the rows came from.
        step_by_arm: Each ``(harness, arm)`` row's model-ladder step; a row
            absent or mapped to None is a legacy arm.
        reduction_by_arm: Each compared ``(harness, arm)`` row's
            ``input reduction vs step baseline`` cell from
            ``reduction.reduction_cells``; a row absent here shows ``-``.
        harness_section: ``harness_factors.render_harness_section`` text,
            placed between the arm table and the digest line; empty for none.

    Returns:
        The header, the alignment line, one line per row, a blank line, then
        ``harness_section`` and another blank line when it is not empty, and
        the ``Records digest`` line, ending with one newline.
    """
    all_steps = step_by_arm or {}
    all_reductions = reduction_by_arm or {}

    def _step_of(row: ArmRow) -> int | None:
        return all_steps.get((row.harness, row.arm))

    def _order_key(row: ArmRow) -> tuple[str, int, str]:
        ladder_step = _step_of(row)
        return (row.harness, LEGACY_STEP_SORT_KEY if ladder_step is None else ladder_step, row.arm)

    numeric_column_count = len(ALL_COLUMN_TITLES) - TEXT_COLUMN_COUNT
    alignment = [LEFT_ALIGNMENT] * TEXT_COLUMN_COUNT + [RIGHT_ALIGNMENT] * numeric_column_count
    all_lines = [_table_line(ALL_COLUMN_TITLES), _table_line(alignment)]
    all_lines.extend(
        _table_line(
            _row_cells(
                each_row,
                _step_of(each_row),
                all_reductions.get((each_row.harness, each_row.arm), NO_FACTOR_CELL),
            )
        )
        for each_row in sorted(all_rows, key=_order_key)
    )
    all_lines.append(LINE_TERMINATOR)
    if harness_section:
        all_lines.extend([harness_section, LINE_TERMINATOR])
    all_lines.append(RECORDS_DIGEST_LINE_TEMPLATE.format(records_digest=records_digest) + LINE_TERMINATOR)
    return "".join(all_lines)


def _lines_keeping_terminator(text: str) -> list[str]:
    all_pieces = text.split(LINE_TERMINATOR)
    all_lines = [each_piece + LINE_TERMINATOR for each_piece in all_pieces[:-1]]
    if all_pieces[-1]:
        all_lines.append(all_pieces[-1])
    return all_lines


def drift_diff(committed_text: str, regenerated_text: str) -> str:
    """Return a unified diff from the committed table to the regenerated one.

    Args:
        committed_text: Contents of ``results.md``, or empty when it is missing.
        regenerated_text: Output of ``render_table``.

    Returns:
        The diff text, split into lines on ``"\\n"`` only.
    """
    return "".join(
        difflib.unified_diff(
            _lines_keeping_terminator(committed_text),
            _lines_keeping_terminator(regenerated_text),
            fromfile=DIFF_FROM_LABEL,
            tofile=DIFF_TO_LABEL,
        )
    )
