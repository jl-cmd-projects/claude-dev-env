"""Build the token-reduction table from ``trials.jsonl`` and its usage records.

::

    python build_table.py            -> table on stdout, exit 0
    python build_table.py --write    -> results.md rewritten, exit 0
    python build_table.py --check    -> exit 0 on a match, exit 1 with a diff on drift
    any invalid input                -> exit 2, stderr names the offending path

Invalid input includes any filesystem error, and a ``results.md`` that is a
symbolic link or anything other than a regular file under ``--write`` or
``--check``.

Each row names its model-ladder step (``comparison_support.ladder``: the
``ladder_step`` of ``arms.json``, else the ``-s<k>`` arm-name suffix), its
model and its reasoning effort, so every step's arms show as their own rows;
legacy arms show ``-``. The rounding rule lives in ``token_table_support.render``.

Each ladder arm's ``input reduction vs step baseline`` cell is the pooled
factor of its comparison with its step's baseline arm, computed by the same
``comparison_support`` code ``compare_arms.py`` runs
(``token_table_support.reduction``). Once a ladder arm has a step
baseline, the ``arms.json`` and ``ladder.json`` inputs ``compare_arms.py``
refuses are invalid input here too: two baseline arms in one step, a refused
``reference_arm``, and a missing or malformed ``ladder.json`` for a pair that
passes the task and grading checks.

The table ends with a digest over the exact bytes of every records input it
read: ``trials.jsonl``, each records file and each provenance log
(``token_table_support.records_digest``), so ``--check`` exits 1 on any byte
change in one of them. ``arms.json`` stays out of the digest: the build reads
its ``arms`` list and, from each entry that carries ``ladder_step``, the
harness, the arm name and the step. Those reach the table as the
``ladder step`` cells and the row order, which ``--check`` compares. A
change to any other key of an entry, such as ``max_turns``, leaves the table
as it is; a ``reference_arm`` is only validated.

When ``shipped_arms.json`` exists, a section after the table reports each
harness's reduction factor against the 100x target
(``token_table_support.harness_factors``): the headline line for the
declared zero-configuration arm, a line for each other declared cold arm, and
the best ship-eligible arm, labelled as picked after the run. A changed
headline or cold arm name changes the section, which ``--check`` compares;
other keys and the order of harnesses are ignored. A malformed file is
invalid input.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from comparison_support.ladder import arm_step, load_ladder_steps
from token_table_support.aggregate import build_rows
from token_table_support.config.constants import (
    DRIFT_EXIT_CODE,
    INVALID_INPUT_EXIT_CODE,
    RESULTS_FILE_NAME,
    TEXT_ENCODING,
)
from token_table_support.console import escape_unencodable_stdout
from token_table_support.harness_factors import (
    load_shipped_arms,
    render_harness_section,
)
from token_table_support.records import TableBuildRunFatal, load_trials, read_utf8_text
from token_table_support.records_digest import table_records_digest
from token_table_support.reduction import compare_ladder_arms, reduction_cells
from token_table_support.render import drift_diff, render_table

table_logger = logging.getLogger("build_table.table")
error_logger = logging.getLogger("build_table")


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build the token-reduction table.")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--write", action="store_true", help="write results.md")
    mode_group.add_argument("--check", action="store_true", help="exit 1 with a diff on drift")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent)
    return parser.parse_args()


def _configure_logging() -> None:
    escape_unencodable_stdout()
    table_handler = logging.StreamHandler(sys.stdout)
    table_handler.terminator = ""
    table_logger.addHandler(table_handler)
    table_logger.setLevel(logging.INFO)
    table_logger.propagate = False
    logging.basicConfig(format="%(name)s: %(message)s", stream=sys.stderr)


def _require_plain_table_file(committed_table_path: Path) -> None:
    if committed_table_path.is_symlink():
        raise TableBuildRunFatal(f"{RESULTS_FILE_NAME}: is a symbolic link")
    if committed_table_path.exists() and not committed_table_path.is_file():
        raise TableBuildRunFatal(f"{RESULTS_FILE_NAME}: is not a regular file")


def _write_table_file(committed_table_path: Path, regenerated_text: str) -> None:
    try:
        committed_table_path.write_bytes(regenerated_text.encode(TEXT_ENCODING))
    except OSError as error:
        raise TableBuildRunFatal(f"{RESULTS_FILE_NAME}: cannot be written ({error.strerror})") from error


def _check_drift(committed_table_path: Path, regenerated_text: str) -> int:
    if not committed_table_path.is_file():
        error_logger.error("%s: committed table is missing", RESULTS_FILE_NAME)
        table_logger.info("%s", drift_diff("", regenerated_text))
        return DRIFT_EXIT_CODE
    committed_text = read_utf8_text(committed_table_path, RESULTS_FILE_NAME)
    if committed_text == regenerated_text:
        return 0
    table_logger.info("%s", drift_diff(committed_text, regenerated_text))
    return DRIFT_EXIT_CODE


def _run(parsed: argparse.Namespace) -> int:
    root: Path = parsed.root
    all_trials = load_trials(root)
    all_rows = build_rows(root, all_trials)
    step_by_arm = load_ladder_steps(root)
    comparison_by_arm = compare_ladder_arms(root, all_rows, step_by_arm)
    regenerated_text = render_table(
        all_rows,
        table_records_digest(root, all_trials),
        {(each.harness, each.arm): arm_step(each.harness, each.arm, step_by_arm).ladder_step for each in all_rows},
        reduction_cells(comparison_by_arm),
        render_harness_section(load_shipped_arms(root), all_rows, step_by_arm, comparison_by_arm),
    )
    committed_table_path = root / RESULTS_FILE_NAME
    if parsed.write or parsed.check:
        _require_plain_table_file(committed_table_path)
    if parsed.write:
        _write_table_file(committed_table_path, regenerated_text)
        return 0
    if parsed.check:
        return _check_drift(committed_table_path, regenerated_text)
    table_logger.info("%s", regenerated_text)
    return 0


def main() -> int:
    """Print, write or check the table.

    Returns:
        0 on success, 1 on drift under ``--check``, 2 on invalid input.
    """
    parsed = _parse_arguments()
    _configure_logging()
    try:
        return _run(parsed)
    except TableBuildRunFatal as error:
        error_logger.error("%s", error)
        return INVALID_INPUT_EXIT_CODE
    except OSError as error:
        error_logger.error("%s: %s", error.filename or parsed.root, error.strerror or error)
        return INVALID_INPUT_EXIT_CODE


if __name__ == "__main__":
    sys.exit(main())
