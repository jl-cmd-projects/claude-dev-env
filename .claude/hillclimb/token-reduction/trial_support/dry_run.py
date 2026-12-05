"""Print a run's plan, seed and argv in launch order without launching or writing anything."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path

from trial_support.config.constants import (
    BROKER_REPORT_TEMPLATE,
    DRY_RUN_RUN_DIRECTORY,
    DRY_RUN_WORKSPACE,
    INVALID_INPUT_EXIT_CODE,
    PLANNED_BLOCKED,
    PLANNED_RUN,
    PLANNED_SKIP,
    SESSION_TIMEOUT_SECONDS,
    STREAM_FILE_TEMPLATE,
    SUCCESS_EXIT_CODE,
    SUMMARY_LOGGER_NAME,
)
from trial_support.definitions import Arm, Task, TrialItemBlocked, TrialRunFatal
from trial_support.launcher import LaunchRequest, launch_argv
from trial_support.manifest import is_trial_done
from trial_support.order import trial_order
from trial_support.run_inputs import RunInputs, RunSettings, read_arm, read_inputs

summary_logger = logging.getLogger(SUMMARY_LOGGER_NAME)


def _planned_status(eval_root: Path, inputs: RunInputs, task: Task, trial_id: str) -> str:
    try:
        is_done = is_trial_done(eval_root, inputs.all_keys, inputs.arm, task.task_id, trial_id)
    except TrialItemBlocked as blocked:
        return f"{PLANNED_BLOCKED} ({blocked.label})"
    return PLANNED_SKIP if is_done else PLANNED_RUN


def _planned_request(arm: Arm, task: Task, trial_id: str) -> LaunchRequest:
    run_directory = Path(DRY_RUN_RUN_DIRECTORY)
    return LaunchRequest(
        workspace=Path(DRY_RUN_WORKSPACE),
        prompt=arm.prompt_prefix + task.prompt,
        model=arm.model,
        reasoning_effort=arm.reasoning_effort,
        extra_cli_arguments=arm.extra_cli_arguments,
        setting_sources=arm.setting_sources,
        max_turns=arm.max_turns,
        stream_path=run_directory / STREAM_FILE_TEMPLATE.format(task_id=task.task_id, trial_id=trial_id),
        report_path=run_directory / BROKER_REPORT_TEMPLATE.format(task_id=task.task_id, trial_id=trial_id),
        timeout_seconds=SESSION_TIMEOUT_SECONDS,
    )


def _log_plan(settings: RunSettings, inputs: RunInputs, claude_path: str) -> None:
    arm = inputs.arm
    summary_logger.info(
        "dry run: arm %s of %s, model %s, effort %s, %d tasks x %d trials",
        arm.arm, arm.harness, arm.model, arm.reasoning_effort, len(inputs.all_tasks), settings.trial_count,
    )
    summary_logger.info("fixture sha256: %s", inputs.fixture_hash)
    summary_logger.info("claude: %s", claude_path)
    summary_logger.info("order seed: %d", settings.order_seed)
    for each_task, each_trial_id in trial_order(inputs.all_tasks, settings.trial_count, settings.order_seed):
        each_status = _planned_status(settings.eval_root, inputs, each_task, each_trial_id)
        summary_logger.info("plan: %s %s %s", each_task.task_id, each_trial_id, each_status)
        each_argv = launch_argv(_planned_request(arm, each_task, each_trial_id), settings.is_direct, claude_path)
        summary_logger.info("argv: %s", json.dumps(each_argv))
    summary_logger.info("stdin: the arm's prompt prefix and the task prompt, UTF-8; nothing launched, nothing written")


def dry_run_arm(
    eval_root: Path,
    arm_name: str,
    trial_count: int,
    task_id: str | None,
    is_direct: bool,
    claude_resolver: Callable[[], str | None],
    order_seed: int,
) -> int:
    """Validate the inputs and print the planned trials and argv without running any.

    Args:
        eval_root: The eval root holding the arms, tasks, fixture and manifest.
        arm_name: The arm to plan.
        trial_count: Trials ``t1`` to ``tN`` per task.
        task_id: One task to plan, or None for every task.
        is_direct: Whether sessions would run on the caller's account.
        claude_resolver: Returns the ``claude`` launcher path, or None.
        order_seed: Seed of the per-trial task shuffle.

    Returns:
        0 when every input is valid, 2 when an input or the launcher is refused.
    """
    settings = RunSettings(eval_root, arm_name, trial_count, task_id, is_direct, order_seed)
    try:
        inputs = read_inputs(eval_root, read_arm(eval_root, arm_name), task_id)
    except TrialRunFatal as error:
        summary_logger.error("refused: %s", error)
        return INVALID_INPUT_EXIT_CODE
    claude_path = claude_resolver()
    if claude_path is None:
        summary_logger.error("refused: claude is not on PATH")
        return INVALID_INPUT_EXIT_CODE
    _log_plan(settings, inputs, claude_path)
    return SUCCESS_EXIT_CODE
