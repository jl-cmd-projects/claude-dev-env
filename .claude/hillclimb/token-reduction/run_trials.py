"""Run headless Claude Code trials of one arm and record their usage.

::

    python run_trials.py --arm baseline --trials 5 [--task-id <id>] [--direct] [--seed N] [--dry-run]

Trials run trial-major: every task's ``t1``, then every task's ``t2``, with the
task order of trial ``tK`` shuffled by ``random.Random(seed + K)``. The seed
defaults to 20261205 and is logged.

Before the first launch the runner checks the manifest's framing and rows,
takes the arm's advisory lock under the system temporary directory, and
removes each records file of the arm that no manifest row names, logging
each removal.

Each ``(task, trial)`` runs in a fresh temporary copy of ``fixture/`` whose
hash must equal the run's fixture hash. A trial whose manifest row and records
file both exist is skipped. A session that stops at the turn cap is committed
as a fail when its telemetry reconciles. A trial that fails to launch, times
out, hits an API error, ends in another result subtype, yields no usable
requests, disagrees with its result event on input tokens, or cannot be
graded writes nothing. A committed trial also appends one sanitized line to
``run_logs/<harness>/<arm>.jsonl``. The per-run log, streams and broker
reports stay in a temporary directory outside the repository, whose path is
printed at the end.

``--dry-run`` reads the tasks, the arms, the manifest, the fixture hash guard
and the ``claude`` launcher path, prints the seed, every planned
``(task, trial)`` in launch order with ``run``, ``skip`` or ``blocked``, and
the argv each trial starts, then exits. It launches nothing and writes
nothing, not even the run directory.

Exit codes: 0 when every requested trial is present, 1 when any is missing,
2 when an input file, the manifest, the arm, the task id or the fixture hash
is refused, or another runner holds the arm's lock.
"""

from __future__ import annotations

import argparse
import importlib
import json
import logging
import platform
import sys
import tempfile
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from token_table_support.config.constants import LINE_TERMINATOR, TEXT_ENCODING
from token_table_support.console import escape_unencodable_stdout
from trial_support.config.constants import (
    DEFAULT_ORDER_SEED,
    EVAL_ROOT,
    FAILED_STATUS,
    GRADER_MODULE_NAME,
    INVALID_INPUT_EXIT_CODE,
    MISSING_TRIALS_EXIT_CODE,
    REBUILD_REMINDER,
    RUN_DIRECTORY_PREFIX,
    RUN_LOG_FILE_NAME,
    SESSION_TIMEOUT_SECONDS,
    SKIPPED_STATUS,
    SUCCESS_EXIT_CODE,
    SUMMARY_LOGGER_NAME,
    TEXT_NEWLINE,
    WRITTEN_STATUS,
)
from trial_support.definitions import Arm, Task, TrialItemBlocked, TrialRunFatal
from trial_support.dry_run import dry_run_arm
from trial_support.launcher import Launcher, probe_claude_version, session_launcher
from trial_support.manifest import TrialKey, is_trial_done
from trial_support.order import trial_order
from trial_support.platform_seam import resolve_claude
from trial_support.preflight import held_run_lock, remove_orphan_records
from trial_support.provenance import RunContext
from trial_support.run_inputs import RunInputs, RunSettings, read_arm, read_inputs
from trial_support.trial import Grader, RunPlan, TrialReport, execute_trial

summary_logger = logging.getLogger(SUMMARY_LOGGER_NAME)

__all__ = ["default_grader", "dry_run_arm", "main", "run_arm"]


def default_grader(
    all_task_fields: dict[str, object],
    final_message_text: str,
    workspace_path: Path,
    pristine_fixture_path: Path,
    all_production_paths: tuple[str, ...],
) -> str:
    """Grade through ``grade.grade_trial``, imported when the first trial is graded.

    Args:
        all_task_fields: One decoded entry of ``tasks.json``.
        final_message_text: The ``result`` field of the session's result event.
        workspace_path: The trial workspace.
        pristine_fixture_path: The committed fixture an edit task's clean room starts from.
        all_production_paths: The workspace trees an edit task's check sees.

    Returns:
        ``pass`` or ``fail``, as the grader decides.
    """
    return importlib.import_module(GRADER_MODULE_NAME).grade_trial(
        all_task_fields, final_message_text, workspace_path, pristine_fixture_path, all_production_paths
    )


def _append_log(log_path: Path, all_log_fields: dict[str, object]) -> None:
    with log_path.open("a", encoding=TEXT_ENCODING, newline=TEXT_NEWLINE) as log_file:
        log_file.write(json.dumps(all_log_fields, ensure_ascii=True, default=str) + LINE_TERMINATOR)


def _finished_or_blocked(plan: RunPlan, all_keys: set[TrialKey], task: Task, trial_id: str) -> TrialReport | None:
    try:
        if is_trial_done(plan.eval_root, all_keys, plan.arm, task.task_id, trial_id):
            return TrialReport(task.task_id, trial_id, SKIPPED_STATUS)
    except TrialItemBlocked as blocked:
        return TrialReport(task.task_id, trial_id, FAILED_STATUS, blocked.label, blocked.detail)
    return None


def _trial_log_fields(report: TrialReport) -> dict[str, object]:
    return {
        "kind": "trial",
        "task_id": report.task_id,
        "trial_id": report.trial_id,
        "status": report.status,
        "failure": report.failure_label,
        "detail": report.failure_detail,
        **report.log_fields,
    }


def _run_every_trial(plan: RunPlan, inputs: RunInputs, trial_count: int, log_path: Path) -> list[TrialReport]:
    all_reports: list[TrialReport] = []
    for each_task, each_trial_id in trial_order(inputs.all_tasks, trial_count, plan.context.order_seed):
        each_report = _finished_or_blocked(plan, inputs.all_keys, each_task, each_trial_id)
        each_report = each_report or execute_trial(plan, each_task, each_trial_id)
        all_reports.append(each_report)
        _append_log(log_path, _trial_log_fields(each_report))
    return all_reports


def _run_log_fields(inputs: RunInputs, context: RunContext) -> dict[str, object]:
    return {
        "kind": "run",
        "started": datetime.now(timezone.utc).isoformat(),
        "harness": inputs.arm.harness,
        "arm": inputs.arm.arm,
        "claude_version": context.claude_version,
        "platform_system": platform.system(),
        "platform_release": platform.release(),
        "python_version": sys.version,
        "fixture_sha256": inputs.fixture_hash,
        "production_paths": list(inputs.production_paths),
        "order_seed": context.order_seed,
        "is_direct": context.is_direct,
    }


def _log_summary(all_reports: list[TrialReport], log_path: Path) -> None:
    count_by_status = Counter(each_report.status for each_report in all_reports)
    summary_logger.info(
        "trials: %d written, %d skipped, %d failed",
        count_by_status[WRITTEN_STATUS],
        count_by_status[SKIPPED_STATUS],
        count_by_status[FAILED_STATUS],
    )
    for each_report in all_reports:
        if each_report.status == FAILED_STATUS:
            summary_logger.info(
                "  missing %s %s: %s: %s",
                each_report.task_id,
                each_report.trial_id,
                each_report.failure_label,
                each_report.failure_detail,
            )
    summary_logger.info("run log: %s", log_path)
    if count_by_status[WRITTEN_STATUS]:
        summary_logger.info(REBUILD_REMINDER)


def _run_locked(
    settings: RunSettings,
    arm: Arm,
    launcher_factory: Callable[[bool], Launcher],
    grader: Grader,
    version_probe: Callable[[], str | None],
    run_directory: Path,
) -> int:
    log_path = run_directory / RUN_LOG_FILE_NAME
    inputs = read_inputs(settings.eval_root, arm, settings.task_id)
    for each_removed in remove_orphan_records(settings.eval_root, arm, inputs.all_keys):
        summary_logger.info("removed orphan records file %s", each_removed)
    context = RunContext(version_probe(), settings.order_seed, settings.is_direct)
    _append_log(log_path, _run_log_fields(inputs, context))
    plan = RunPlan(
        eval_root=settings.eval_root,
        fixture_directory=inputs.fixture_directory,
        fixture_hash=inputs.fixture_hash,
        production_paths=inputs.production_paths,
        run_directory=run_directory,
        arm=arm,
        context=context,
        timeout_seconds=SESSION_TIMEOUT_SECONDS,
        launcher=launcher_factory(settings.is_direct),
        grader=grader,
    )
    all_reports = _run_every_trial(plan, inputs, settings.trial_count, log_path)
    _log_summary(all_reports, log_path)
    is_complete = all(each_report.status != FAILED_STATUS for each_report in all_reports)
    return SUCCESS_EXIT_CODE if is_complete else MISSING_TRIALS_EXIT_CODE


def run_arm(
    eval_root: Path,
    arm_name: str,
    trial_count: int,
    task_id: str | None,
    is_direct: bool,
    launcher_factory: Callable[[bool], Launcher],
    grader: Grader,
    version_probe: Callable[[], str | None],
    run_directory: Path,
    order_seed: int,
    lock_directory: Path,
) -> int:
    """Run every missing trial of one arm and report what is still missing.

    Args:
        eval_root: The eval root holding the arms, tasks, fixture and manifest.
        arm_name: The arm to run.
        trial_count: Trials ``t1`` to ``tN`` per task.
        task_id: One task to run, or None for every task.
        is_direct: Whether sessions run on the caller's account.
        launcher_factory: Builds the launcher from ``is_direct``.
        grader: Grades one trial.
        version_probe: Returns the ``claude --version`` text.
        run_directory: Directory outside the repository for the log and streams.
        order_seed: Seed of the per-trial task shuffle.
        lock_directory: Directory of the arm's advisory lock file.

    Returns:
        The exit code described in the module docstring.
    """
    settings = RunSettings(eval_root, arm_name, trial_count, task_id, is_direct, order_seed)
    try:
        arm = read_arm(eval_root, arm_name)
        with held_run_lock(lock_directory, arm):
            return _run_locked(settings, arm, launcher_factory, grader, version_probe, run_directory)
    except TrialRunFatal as error:
        summary_logger.error("refused: %s", error)
        return INVALID_INPUT_EXIT_CODE


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run headless trials of one arm and record their usage.")
    parser.add_argument("--arm", required=True, help="Arm name from arms.json.")
    parser.add_argument("--trials", type=int, required=True, help="Trials t1 to tN per task.")
    parser.add_argument("--task-id", default=None, help="Run only this task.")
    parser.add_argument("--direct", action="store_true", help="Run on the caller's account, skipping the broker.")
    parser.add_argument("--seed", type=int, default=DEFAULT_ORDER_SEED, help="Seed of the per-trial task shuffle.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and print the plan; launch and write nothing.")
    parsed = parser.parse_args()
    if parsed.trials < 1:
        parser.error("--trials must be at least 1")
    return parsed


def main() -> int:
    """Run the command line.

    Returns:
        The exit code described in the module docstring.
    """
    parsed = _parse_arguments()
    escape_unencodable_stdout()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    summary_logger.addHandler(handler)
    summary_logger.setLevel(logging.INFO)
    summary_logger.propagate = False
    if parsed.dry_run:
        return dry_run_arm(EVAL_ROOT, parsed.arm, parsed.trials, parsed.task_id, parsed.direct, resolve_claude, parsed.seed)
    return run_arm(
        eval_root=EVAL_ROOT,
        arm_name=parsed.arm,
        trial_count=parsed.trials,
        task_id=parsed.task_id,
        is_direct=parsed.direct,
        launcher_factory=session_launcher,
        grader=default_grader,
        version_probe=probe_claude_version,
        run_directory=Path(tempfile.mkdtemp(prefix=RUN_DIRECTORY_PREFIX)),
        order_seed=parsed.seed,
        lock_directory=Path(tempfile.gettempdir()),
    )


if __name__ == "__main__":
    sys.exit(main())
