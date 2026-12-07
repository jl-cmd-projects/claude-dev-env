"""Run one smoke trial of a harness suite end to end, outside the trial manifest.

::

    python -m harness_launchers.smoke --harness codex-cli --ladder-step 1 --arm baseline --task-id count-limit-failures --account-digest <12 hex digits> --out <folder>

    copy fixture -> launch_trial -> harness_extractors (records.jsonl, summary.json) -> grade.grade_trial
    stdout: one JSON line with the label, turn count, request count, token totals,
            cumulative input, outcome and account digest

The smoke writes only into ``--out``: the raw stream, stderr, the broker
report, the records file and the summary. It never writes ``trials.jsonl``,
``usage_records/``, ``run_logs/`` or a table. Those stay with
``run_trials.py``. The workspace copy is removed when the trial ends.
"""

from __future__ import annotations

import argparse
import importlib
import json
import logging
import shutil
import sys
from pathlib import Path

from extract_usage import UsageExtractionRunFatal, read_transcript
from harness_extractors.antigravity_usage import (
    extract_antigravity_usage,
    read_antigravity_stream,
)
from harness_extractors.codex_usage import extract_codex_usage
from harness_extractors.config.constants import ALL_SUMMARY_TOTAL_KEYS
from harness_extractors.telemetry_lines import HarnessExtraction, write_extraction
from harness_launchers.config.constants import (
    ALL_CUMULATIVE_INPUT_KEYS,
    ALL_GRADABLE_LABELS,
    ALL_RECORD_TOTAL_FIELDS,
    ANTIGRAVITY_EXECUTABLE_NAME,
    CODEX_EXECUTABLE_NAME,
    FIXTURE_DIRECTORY,
    GRADER_MODULE_NAME,
    LABEL_TURN_CAP,
    RECORDS_FILE_NAME,
    SUMMARY_FILE_NAME,
    TASKS_PATH,
)
from harness_launchers.launch import (
    HarnessLaunchRequest,
    TrialLaunch,
    is_brokered,
    launch_trial,
)
from harness_suites.config.constants import (
    ALL_SUITE_PATHS_BY_HARNESS,
    CODEX_CLI,
    SIGNED_IN_ROUTE,
)
from harness_suites.suite import HarnessSuite, SuiteRunFatal, load_suite
from trial_support.config.constants import FAIL_OUTCOME
from trial_support.definitions import Task, load_production_paths, load_tasks
from trial_support.fixture_tree import copy_fixture, remove_workspace

logger = logging.getLogger("harness_smoke")
summary_logger = logging.getLogger("harness_smoke.summary")


def harness_executable(suite: HarnessSuite) -> str | None:
    """Return the command that starts the suite's harness.

    Args:
        suite: The suite.

    Returns:
        ``codex`` for a brokered Codex suite, which the broker resolves; else the
        resolved ``codex`` or ``agy`` path, or None when it is not on PATH.
    """
    if is_brokered(suite):
        return CODEX_EXECUTABLE_NAME if shutil.which(CODEX_EXECUTABLE_NAME) is not None else None
    executable_name = (
        CODEX_EXECUTABLE_NAME
        if suite.cli == CODEX_CLI
        else ANTIGRAVITY_EXECUTABLE_NAME
    )
    return shutil.which(executable_name)


def extract_trial(suite: HarnessSuite, launch: TrialLaunch) -> HarnessExtraction:
    """Reduce a launched trial's telemetry with the merged harness extractor.

    Args:
        suite: The suite whose harness ran.
        launch: The launched trial, with its telemetry path.

    A Codex trial that ran to its end is checked against its ``codex exec --json``
    stream as well. A ``turn-cap`` trial was stopped mid-turn, so its stream has
    no ``turn.completed`` event, and only the rollout's own totals check it.
    A ``turn-cap`` Antigravity trial can end before its ``result`` event, so its
    finished steps are counted and the extraction is marked stopped.

    Returns:
        The extraction.

    Raises:
        UsageExtractionRunFatal: The trial has no telemetry path, or the extractor refuses it.
    """
    if launch.telemetry_path is None:
        raise UsageExtractionRunFatal(
            f"{launch.label}: the trial has no telemetry file"
        )
    if suite.cli == CODEX_CLI:
        exec_events_text = None if launch.label == LABEL_TURN_CAP else read_transcript(launch.stream_path)
        return extract_codex_usage(read_transcript(launch.telemetry_path), exec_events_text)
    was_stopped = launch.label == LABEL_TURN_CAP
    return extract_antigravity_usage(read_antigravity_stream(launch.telemetry_path, was_stopped), was_stopped)


def smoke_summary(
    launch: TrialLaunch, extraction: HarnessExtraction | None, outcome: str | None
) -> dict[str, object]:
    """Return the counts a smoke trial reports, with no path, id or account name.

    Args:
        launch: The launched trial.
        extraction: Its extraction, or None when it had no usable telemetry.
        outcome: ``pass``, ``fail``, or None when it was not graded.

    Returns:
        The label, exit code, turns, wall-clock seconds, request count, token
        totals, cumulative input (uncached input + cache write + cache read),
        outcome and account digest.
    """
    all_totals: dict[str, int] = {}
    if extraction is not None:
        all_totals = {
            each_key: sum(
                getattr(each_record, each_field)
                for each_record in extraction.all_records
            )
            for each_key, each_field in zip(ALL_SUMMARY_TOTAL_KEYS, ALL_RECORD_TOTAL_FIELDS, strict=True)
        }
    return {
        "label": launch.label,
        "exit_code": launch.exit_code,
        "turn_count": launch.turn_count,
        "wall_seconds": round(launch.wall_seconds, 1),
        "request_count": len(extraction.all_records) if extraction is not None else 0,
        "totals": all_totals,
        "cumulative_input_tokens": sum(
            all_totals.get(each_key, 0) for each_key in ALL_CUMULATIVE_INPUT_KEYS
        ),
        "outcome": outcome,
        "account_digest": launch.account_digest,
    }


def _grade(task: Task, launch: TrialLaunch, workspace: Path) -> str:
    if launch.label == LABEL_TURN_CAP:
        return FAIL_OUTCOME
    grader = importlib.import_module(GRADER_MODULE_NAME)
    production_paths = load_production_paths(TASKS_PATH)
    return str(
        grader.grade_trial(
            task.all_fields,
            launch.final_message,
            workspace,
            FIXTURE_DIRECTORY,
            production_paths,
        )
    )


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run one smoke trial of a harness suite."
    )
    parser.add_argument(
        "--harness", required=True, choices=sorted(ALL_SUITE_PATHS_BY_HARNESS)
    )
    parser.add_argument("--ladder-step", required=True, type=int)
    parser.add_argument("--arm", required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--trial-id", default="t1")
    parser.add_argument("--account-digest")
    parser.add_argument("--out", required=True, type=Path)
    return parser.parse_args()


def _reduce_and_grade(
    suite: HarnessSuite, task: Task, launch: TrialLaunch, workspace: Path, out_directory: Path
) -> tuple[HarnessExtraction | None, str | None]:
    if launch.label not in ALL_GRADABLE_LABELS:
        return None, None
    try:
        extraction = extract_trial(suite, launch)
    except UsageExtractionRunFatal as error:
        logger.error("telemetry refused: %s", error)
        return None, FAIL_OUTCOME if launch.label == LABEL_TURN_CAP else None
    write_extraction(extraction, out_directory / RECORDS_FILE_NAME, out_directory / SUMMARY_FILE_NAME)
    return extraction, _grade(task, launch, workspace)


def _run_smoke(parsed: argparse.Namespace, suite: HarnessSuite, task: Task, executable: str) -> dict[str, object]:
    arm = suite.arm_named(parsed.arm)
    parsed.out.mkdir(parents=True, exist_ok=True)
    for each_extraction_file_name in (RECORDS_FILE_NAME, SUMMARY_FILE_NAME):
        (parsed.out / each_extraction_file_name).unlink(missing_ok=True)
    workspace = copy_fixture(FIXTURE_DIRECTORY)
    try:
        request = HarnessLaunchRequest(
            suite, arm, task.task_id, arm.prompt_prefix + task.prompt, parsed.trial_id, workspace, parsed.out,
            parsed.account_digest,
        )
        launch = launch_trial(request, (executable,))
        extraction, outcome = _reduce_and_grade(suite, task, launch, workspace, parsed.out)
    finally:
        remove_workspace(workspace)
    return smoke_summary(launch, extraction, outcome)


def main() -> int:
    """Run the command line.

    Returns:
        0 when the trial was launched, reduced and graded; 1 when it ended
        with nothing to grade or its telemetry was refused; 2 on bad input.
    """
    parsed = _parse_arguments()
    logging.basicConfig(format="%(name)s: %(message)s", stream=sys.stderr)
    summary_logger.addHandler(logging.StreamHandler(sys.stdout))
    summary_logger.setLevel(logging.INFO)
    summary_logger.propagate = False
    try:
        suite = load_suite(ALL_SUITE_PATHS_BY_HARNESS[parsed.harness], parsed.ladder_step)
    except SuiteRunFatal as error:
        logger.error("suite refused: %s", error)
        return 2
    all_tasks_by_id = {each_task.task_id: each_task for each_task in load_tasks(TASKS_PATH)}
    executable = harness_executable(suite)
    is_account_declarable = is_brokered(suite) or suite.account_route == SIGNED_IN_ROUTE
    if parsed.account_digest is not None and not is_account_declarable:
        logger.error("--account-digest needs a brokered or signed-in suite; %s runs on the direct route", parsed.harness)
        return 2
    if parsed.account_digest is None and is_brokered(suite):
        logger.error("%s runs pinned to one account; pass --account-digest", parsed.harness)
        return 2
    all_arm_names = {each_arm.arm for each_arm in suite.arms}
    if parsed.task_id not in suite.task_ids or parsed.arm not in all_arm_names or executable is None:
        logger.error(
            "task %s or arm %s is not in the suite, or the harness command is not on PATH", parsed.task_id, parsed.arm
        )
        return 2
    summary = _run_smoke(parsed, suite, all_tasks_by_id[parsed.task_id], executable)
    summary_logger.info("%s", json.dumps(summary))
    is_recordable = summary["outcome"] is not None and summary["request_count"] != 0
    return 0 if is_recordable else 1


if __name__ == "__main__":
    sys.exit(main())
