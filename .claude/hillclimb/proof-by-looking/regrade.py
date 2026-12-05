"""Regrade the stored rows of an earlier attempt with the current grader, at no cost.

::

    python .claude/hillclimb/proof-by-looking/regrade.py --source superseded-baseline-3 --check
    python .claude/hillclimb/proof-by-looking/regrade.py --source superseded-baseline-3 --variant baseline

Each stored row keeps the session's tool calls in its ``steps`` field, or in
its trace file for rows from before that field existed. ``--check`` prints the
rows whose grade the current grader changes and writes nothing. Without it, the
regraded rows go to ``<variant>/results.jsonl`` under the variant's current run
digest, each marked with ``meta.regraded_from``, and their traces are copied
alongside. No session starts and nothing is spent.
"""

import argparse
import importlib.util
import json
import logging
import shutil
import sys
from pathlib import Path

flow_directory = Path(__file__).resolve().parent
all_import_roots = [
    str(each_root)
    for each_root in (
        flow_directory,
        flow_directory.parent / "features-start-with-an-eval",
    )
]
sys.path[:0] = [
    each_root for each_root in all_import_roots if each_root not in sys.path
]

from proof_eval_support.config.constants import (
    CASES_FILE,
    DEFAULT_EFFORT,
    DEFAULT_MAX_TURNS,
    DEFAULT_MODEL,
    DEFAULT_TIMEOUT_SECONDS,
    FLOW_ROOT,
    REGRADED_FROM_FIELD,
    RESULTS_FILE_NAME,
    STATE_FILE,
    TRACE_FILE_TEMPLATE,
    TRACES_DIRECTORY_NAME,
)
from proof_eval_support.grading import ToolStep, grade_session
from proof_eval_support.records import (
    steps_from_records,
    steps_from_trace,
    without_home_path,
)
from session_eval_support.config.constants import (
    RUN_DIGEST_FIELD,
    USAGE_ERROR_EXIT_CODE,
)
from session_eval_support.rows import append_row, read_rows, select_variant

run_specification = importlib.util.spec_from_file_location(
    "proof_run", flow_directory / "run.py"
)
proof_run = importlib.util.module_from_spec(run_specification)
sys.modules["proof_run"] = proof_run
run_specification.loader.exec_module(proof_run)

logger = logging.getLogger(__name__)


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", required=True, help="folder of stored rows under the flow"
    )
    parser.add_argument(
        "--variant", default="", help="arm whose digest the regraded rows take"
    )
    parser.add_argument(
        "--check", action="store_true", help="print changed grades and write nothing"
    )
    return parser.parse_args()


def _trace_path(source_directory: Path, row_by_field: dict[str, object]) -> Path:
    file_name = TRACE_FILE_TEMPLATE.format(
        case_id=row_by_field["prompt_id"], rep=row_by_field["rep"]
    )
    return source_directory / TRACES_DIRECTORY_NAME / file_name


def row_steps(
    source_directory: Path, row_by_field: dict[str, object]
) -> list[ToolStep]:
    """Return the tool calls a stored row made.

    Args:
        source_directory: The attempt's folder.
        row_by_field: One row of its results file.

    Returns:
        The calls from the row's ``steps`` field, or from its trace file
        when the row has none.
    """
    if "steps" in row_by_field:
        return steps_from_records(row_by_field["steps"])
    return steps_from_trace(
        json.loads(
            _trace_path(source_directory, row_by_field).read_text(encoding="utf-8")
        )
    )


def regraded_row(
    source_directory: Path,
    row_by_field: dict[str, object],
    case_by_id: dict[str, dict[str, object]],
) -> dict[str, object]:
    """Return a stored row with the current grader's grade.

    Args:
        source_directory: The attempt's folder.
        row_by_field: One row of its results file.
        case_by_id: The cases from cases.json.

    Returns:
        A copy of the row with ``grade`` recomputed from its tool calls and
        its final report.
    """
    case_by_field = case_by_id[str(row_by_field["prompt_id"])]
    grade = grade_session(
        case_by_field,
        row_steps(source_directory, row_by_field),
        str(row_by_field["final_text"]),
    )
    return {**row_by_field, "grade": grade}


def _changed_grades(
    source_directory: Path,
    all_rows: list[dict[str, object]],
    case_by_id: dict[str, dict[str, object]],
) -> list[tuple[dict[str, object], dict[str, int]]]:
    all_regraded = [
        (each_row, regraded_row(source_directory, each_row, case_by_id)["grade"])
        for each_row in all_rows
    ]
    return [
        (each_row, each_grade)
        for each_row, each_grade in all_regraded
        if each_grade != each_row["grade"]
    ]


def _check(
    source_directory: Path,
    all_rows: list[dict[str, object]],
    case_by_id: dict[str, dict[str, object]],
) -> int:
    all_changed = _changed_grades(source_directory, all_rows, case_by_id)
    for each_row, each_grade in all_changed:
        logger.info(
            "%s rep %s: %s -> %s",
            each_row["prompt_id"],
            each_row["rep"],
            each_row["grade"],
            each_grade,
        )
    logger.info("%d of %d rows change", len(all_changed), len(all_rows))
    return 0


def _variant_plan(variant_name: str, all_cases: list[dict[str, object]]) -> proof_run.RunPlan:
    state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    arguments = argparse.Namespace(
        variant=variant_name,
        label="",
        model=DEFAULT_MODEL,
        effort=DEFAULT_EFFORT,
        max_turns=DEFAULT_MAX_TURNS,
        timeout_s=DEFAULT_TIMEOUT_SECONDS,
    )
    return proof_run._plan(arguments, select_variant(state["variants"], variant_name), all_cases)


def _write(
    source_directory: Path,
    all_rows: list[dict[str, object]],
    case_by_id: dict[str, dict[str, object]],
    variant_name: str,
) -> None:
    plan = _variant_plan(variant_name, list(case_by_id.values()))
    (plan.variant_directory / TRACES_DIRECTORY_NAME).mkdir(parents=True, exist_ok=True)
    for each_row in all_rows:
        new_row = regraded_row(source_directory, each_row, case_by_id)
        new_row["meta"] = {
            **each_row["meta"],
            RUN_DIGEST_FIELD: plan.digest,
            REGRADED_FROM_FIELD: source_directory.name,
        }
        append_row(
            plan.variant_directory / RESULTS_FILE_NAME, without_home_path(new_row)
        )
        trace_path = _trace_path(source_directory, each_row)
        if trace_path.is_file():
            shutil.copy2(trace_path, plan.variant_directory / TRACES_DIRECTORY_NAME / trace_path.name)


def main() -> int:
    """Check or write the current grader's grades for one attempt's stored rows.

    Returns:
        Process exit status, zero when done.
    """
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    arguments = _parse_arguments()
    source_directory = FLOW_ROOT / arguments.source
    all_rows = read_rows(source_directory / RESULTS_FILE_NAME)
    case_by_id = {
        each_case["id"]: each_case
        for each_case in json.loads(CASES_FILE.read_text(encoding="utf-8"))
    }
    if arguments.check:
        return _check(source_directory, all_rows, case_by_id)
    if not arguments.variant:
        logger.error("--variant is required unless --check is given")
        return USAGE_ERROR_EXIT_CODE
    _write(source_directory, all_rows, case_by_id, arguments.variant)
    return 0


if __name__ == "__main__":
    sys.exit(main())
