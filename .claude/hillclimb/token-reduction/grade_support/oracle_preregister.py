"""Write or check the pre-registered oracle cases and their expected answers.

::

    python -m grade_support.oracle_preregister --write   build, refuse any spec disagreement, write both files
    python -m grade_support.oracle_preregister --check   rebuild; exit 1 unless both files match byte for byte

For each edit task the script draws the cases with ``ORACLE_SEED``, runs the
oracle child on a clean room of the pristine fixture plus the reference
patch, and keeps the child's answers as the expected ones. It also derives
every answer from the task statement (``oracle_cases.spec_answer``) and
refuses to write when the two disagree on any case. ``fixed_cases.json``
holds the cases and answers; ``config/oracle_preregistration.py`` holds the file's
SHA-256, so ``grader_digest`` names the committed answers and the grader
refuses any other bytes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from collections.abc import Sequence

from grade_support.check_process import child_environment
from grade_support.clean_room import (
    discard_clean_room,
    lock_clean_room,
    require_production_paths,
)
from grade_support.config.constants import (
    CASE_ID_KEY,
    EVAL_ROOT_PATH,
    FIXED_CASES_PATH,
    FIXTURE_DIRECTORY_NAME,
    ORACLE_CASES_DIGEST_KEY,
    ORACLE_CASES_KEY,
    ORACLE_EXPECTED_KEY,
    ORACLE_SEED_KEY,
    ORACLE_TASKS_KEY,
    PREREGISTRATION_PATH,
    PREREGISTRATION_TEMPLATE,
    PRODUCTION_PATHS_KEY,
    TASKS_FILE_NAME,
    TEXT_ENCODING,
)
from grade_support.config.oracle_domain import ALL_ORACLE_TASK_IDS, ORACLE_SEED
from grade_support.oracle import child_answers, reference_clean_room
from grade_support.oracle_cases import Case, cases_for, spec_answer
from grade_support.oracle_channel import comparable
from token_table_support.strict_json import decode_strict_json

report_logger = logging.getLogger("grade.oracle_preregister")


def _production_paths() -> tuple[str, ...]:
    tasks_document = decode_strict_json(
        (EVAL_ROOT_PATH / TASKS_FILE_NAME).read_bytes().decode(TEXT_ENCODING)
    )
    return require_production_paths(tasks_document[PRODUCTION_PATHS_KEY])


def reference_answers(task_id: str, all_cases: Sequence[Case]) -> list[object]:
    """Run the oracle child on the reference patch and return its answers in case order.

    Args:
        task_id: An edit task with oracle cases.
        all_cases: The cases to ask.

    Returns:
        One tagged answer per case.
    """
    all_production_paths = _production_paths()
    clean_room = reference_clean_room(
        EVAL_ROOT_PATH / FIXTURE_DIRECTORY_NAME, task_id, all_production_paths
    )
    try:
        lock_clean_room(clean_room)
        return child_answers(clean_room, all_cases, child_environment())
    finally:
        discard_clean_room(clean_room)


def _cases_digest(all_cases: Sequence[Case]) -> str:
    return hashlib.sha256(
        json.dumps(list(all_cases), sort_keys=True, separators=(",", ":")).encode(
            TEXT_ENCODING
        )
    ).hexdigest()


def spec_disagreements() -> dict[str, list[str]]:
    """Return, per task, the case ids where the reference child and the task statement disagree.

    Returns:
        Only tasks with at least one disagreement; empty when the two derivations agree everywhere.
    """
    all_disagreements: dict[str, list[str]] = {}
    for each_task_id in ALL_ORACLE_TASK_IDS:
        all_cases = cases_for(each_task_id, ORACLE_SEED)
        all_answers = reference_answers(each_task_id, all_cases)
        all_differing = [
            str(each_case[CASE_ID_KEY])
            for each_case, each_answer in zip(all_cases, all_answers, strict=True)
            if comparable(each_answer) != comparable(spec_answer(each_case))
        ]
        if all_differing:
            all_disagreements[each_task_id] = all_differing
    return all_disagreements


def build_fixed_cases_text() -> str:
    """Return the text of ``fixed_cases.json`` the reference child gives today.

    Returns:
        Sorted, compact JSON with a final newline.
    """
    all_tasks: dict[str, object] = {}
    for each_task_id in ALL_ORACLE_TASK_IDS:
        all_cases = cases_for(each_task_id, ORACLE_SEED)
        all_answers = reference_answers(each_task_id, all_cases)
        all_tasks[each_task_id] = {
            ORACLE_CASES_KEY: all_cases,
            ORACLE_CASES_DIGEST_KEY: _cases_digest(all_cases),
            ORACLE_EXPECTED_KEY: {
                str(each_case[CASE_ID_KEY]): each_answer
                for each_case, each_answer in zip(all_cases, all_answers, strict=True)
            },
        }
    return (
        json.dumps(
            {ORACLE_SEED_KEY: ORACLE_SEED, ORACLE_TASKS_KEY: all_tasks},
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    )


def _preregistration_text(fixed_cases_text: str) -> str:
    return PREREGISTRATION_TEMPLATE.format(
        digest=hashlib.sha256(fixed_cases_text.encode(TEXT_ENCODING)).hexdigest()
    )


def main(all_arguments: Sequence[str]) -> int:
    """Write or check the pre-registered files.

    Args:
        all_arguments: ``--write`` or ``--check``.

    Returns:
        0 when written or when both files match; 1 on a spec disagreement or a mismatch.
    """
    parser = argparse.ArgumentParser(
        description="Write or check the pre-registered oracle cases."
    )
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument("--write", action="store_true")
    mode_group.add_argument("--check", action="store_true")
    parsed = parser.parse_args(all_arguments)
    all_disagreements = spec_disagreements()
    if all_disagreements:
        report_logger.error("reference and spec disagree: %s", all_disagreements)
        return 1
    fixed_cases_text = build_fixed_cases_text()
    preregistration_text = _preregistration_text(fixed_cases_text)
    if parsed.write:
        FIXED_CASES_PATH.parent.mkdir(parents=True, exist_ok=True)
        FIXED_CASES_PATH.write_bytes(fixed_cases_text.encode(TEXT_ENCODING))
        PREREGISTRATION_PATH.write_bytes(preregistration_text.encode(TEXT_ENCODING))
        return 0
    is_fixed_current = (
        FIXED_CASES_PATH.is_file()
        and FIXED_CASES_PATH.read_bytes() == fixed_cases_text.encode(TEXT_ENCODING)
    )
    is_registration_current = (
        PREREGISTRATION_PATH.read_bytes() == preregistration_text.encode(TEXT_ENCODING)
    )
    if not (is_fixed_current and is_registration_current):
        report_logger.error(
            "pre-registered oracle files differ from a rebuild; run --write and review the diff"
        )
        return 1
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    sys.exit(main(sys.argv[1:]))
