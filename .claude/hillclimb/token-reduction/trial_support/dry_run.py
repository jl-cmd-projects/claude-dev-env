"""Print a run's plan, seed, argv, model and prompt metadata in launch order without launching or writing anything.

::

    dry run: arm baseline of claude-code, model claude-fable-5-2, effort high, family fable, 7 tasks x 5 trials
    plan: fix-chargeback-parsing t1 run
    argv: [...]
    prompt: 412 chars, 412 UTF-8 bytes, prefix 0 chars, sha256 3f1c0a9e5b27

The model family is the letters-only word right after ``claude-`` in the
arm's model id, or ``unknown``. The prompt line describes the stdin a trial sends: the arm's
prompt prefix and the task prompt, with the first 12 hex digits of its SHA-256.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable
from pathlib import Path

from trial_support.config.constants import (
    DRY_RUN_RUN_DIRECTORY,
    DRY_RUN_WORKSPACE,
    FILESYSTEM_FATAL_EXIT_CODE,
    INVALID_INPUT_EXIT_CODE,
    MODEL_FAMILY_PATTERN,
    PLANNED_BLOCKED,
    PLANNED_RUN,
    PLANNED_SKIP,
    PROMPT_DIGEST_LENGTH,
    PROMPT_ENCODING,
    SESSION_TIMEOUT_SECONDS,
    SUCCESS_EXIT_CODE,
    SUMMARY_LOGGER_NAME,
    UNKNOWN_MODEL_FAMILY,
)
from trial_support.definitions import Arm, Task, TrialItemBlocked, TrialRunFatal
from trial_support.launcher import LaunchRequest, arm_launch_request, launch_argv
from trial_support.manifest import is_trial_done
from trial_support.order import interleaved_order, trial_order
from trial_support.run_inputs import RunInputs, RunSettings, read_arms, read_inputs

summary_logger = logging.getLogger(SUMMARY_LOGGER_NAME)


def _planned_status(eval_root: Path, inputs: RunInputs, task: Task, trial_id: str) -> str:
    try:
        is_done = is_trial_done(eval_root, inputs.all_keys, inputs.arm, task.task_id, trial_id)
    except TrialItemBlocked as blocked:
        return f"{PLANNED_BLOCKED} ({blocked.label})"
    return PLANNED_SKIP if is_done else PLANNED_RUN


def _planned_request(arm: Arm, task: Task, trial_id: str, account_digest: str | None) -> LaunchRequest:
    return arm_launch_request(
        arm, task, trial_id, Path(DRY_RUN_WORKSPACE), Path(DRY_RUN_RUN_DIRECTORY), SESSION_TIMEOUT_SECONDS, account_digest
    )


def model_family(model: str) -> str:
    """Return the family word of a Claude model id.

    ::

        "claude-fable-5-2" -> "fable"     "claude-haiku-5-5" -> "haiku"     "claude-fable" -> "fable"
        "gpt-5" -> "unknown"              "claude-3-5-sonnet" -> "unknown"

    Args:
        model: The arm's model id.

    Returns:
        The letters-only word right after ``claude-``, or ``unknown`` when
        the id has no such word.
    """
    family_match = MODEL_FAMILY_PATTERN.match(model)
    return family_match.group(1) if family_match else UNKNOWN_MODEL_FAMILY


def prompt_metadata(request: LaunchRequest, arm: Arm) -> str:
    """Describe the stdin one trial sends, without printing the prompt.

    Args:
        request: The trial's launch request, whose prompt is the arm's prefix and the task prompt.
        arm: The arm, for the prefix length.

    Returns:
        The prompt's character count, UTF-8 byte count, prefix character
        count and the first 12 hex digits of its SHA-256.
    """
    prompt_bytes = request.prompt.encode(PROMPT_ENCODING)
    prompt_digest = hashlib.sha256(prompt_bytes).hexdigest()[:PROMPT_DIGEST_LENGTH]
    return (
        f"{len(request.prompt)} chars, {len(prompt_bytes)} UTF-8 bytes,"
        f" prefix {len(arm.prompt_prefix)} chars, sha256 {prompt_digest}"
    )


def _log_header(settings: RunSettings, all_inputs: list[RunInputs], claude_path: str) -> None:
    for each_inputs in all_inputs:
        arm = each_inputs.arm
        summary_logger.info(
            "dry run: arm %s of %s, model %s, effort %s, family %s, %d tasks x %d trials",
            arm.arm, arm.harness, arm.model, arm.reasoning_effort, model_family(arm.model),
            len(each_inputs.all_tasks), settings.trial_count,
        )
    summary_logger.info("fixture sha256: %s", all_inputs[0].fixture_hash)
    summary_logger.info("claude: %s", claude_path)
    summary_logger.info("order seed: %d", settings.order_seed)


def _planned_trials(settings: RunSettings, all_inputs: list[RunInputs]) -> list[tuple[RunInputs, Task, str]]:
    if len(all_inputs) == 1:
        (inputs,) = all_inputs
        return [
            (inputs, each_task, each_trial_id)
            for each_task, each_trial_id in trial_order(inputs.all_tasks, settings.trial_count, settings.order_seed)
        ]
    inputs_by_name = {each_inputs.arm.arm: each_inputs for each_inputs in all_inputs}
    summary_logger.info("interleave: arms %s", json.dumps(sorted(inputs_by_name)))
    return [
        (inputs_by_name[each_arm_name], each_task, each_trial_id)
        for each_arm_name, each_task, each_trial_id in interleaved_order(
            all_inputs[0].all_tasks, list(inputs_by_name), settings.trial_count, settings.order_seed
        )
    ]


def _log_plan(settings: RunSettings, all_inputs: list[RunInputs], claude_path: str) -> None:
    _log_header(settings, all_inputs, claude_path)
    arm_prefix_by_name = {
        each_inputs.arm.arm: f"{each_inputs.arm.arm} " if len(all_inputs) > 1 else "" for each_inputs in all_inputs
    }
    for each_inputs, each_task, each_trial_id in _planned_trials(settings, all_inputs):
        arm = each_inputs.arm
        each_status = _planned_status(settings.eval_root, each_inputs, each_task, each_trial_id)
        summary_logger.info("plan: %s%s %s %s", arm_prefix_by_name[arm.arm], each_task.task_id, each_trial_id, each_status)
        each_request = _planned_request(arm, each_task, each_trial_id, settings.account_digest)
        each_argv = launch_argv(each_request, settings.is_direct, claude_path)
        summary_logger.info("argv: %s", json.dumps(each_argv))
        summary_logger.info("prompt: %s", prompt_metadata(each_request, arm))
    summary_logger.info("stdin: the arm's prompt prefix and the task prompt, UTF-8; nothing launched, nothing written")


def dry_run_arms(
    eval_root: Path,
    all_arm_names: list[str],
    trial_count: int,
    task_id: str | None,
    is_direct: bool,
    claude_resolver: Callable[[], str | None],
    order_seed: int,
    account_digest: str | None = None,
) -> int:
    """Validate the inputs and print the planned trials and argv of one arm, or of several interleaved.

    Two or more arms print in ``order.interleaved_order`` order, each plan
    line naming its arm. An arm without MCP servers shows its per-trial
    config file under ``<run-directory>``; the dry run writes no such file.

    Args:
        eval_root: The eval root holding the arms, tasks, fixture and manifest.
        all_arm_names: One arm, or two or more distinct arms to interleave.
        trial_count: Trials ``t1`` to ``tN`` per task and arm.
        task_id: One task to plan, or None for every task.
        is_direct: Whether sessions would run on the caller's account.
        claude_resolver: Returns the ``claude`` launcher path, or None.
        order_seed: Seed of the per-trial task and arm shuffle.
        account_digest: The account every brokered launch is pinned to, or None.

    Returns:
        0 when every input is valid, 2 when an input or the launcher is refused,
        3 when ``trials.jsonl`` cannot be read.
    """
    settings = RunSettings(eval_root, all_arm_names[0], trial_count, task_id, is_direct, order_seed, account_digest)
    try:
        all_inputs = [read_inputs(eval_root, each_arm, task_id) for each_arm in read_arms(eval_root, all_arm_names)]
    except TrialRunFatal as error:
        summary_logger.error("refused: %s", error)
        return INVALID_INPUT_EXIT_CODE
    except OSError as error:
        summary_logger.error("fatal: %s: %s", error.filename or eval_root, error.strerror or error)
        return FILESYSTEM_FATAL_EXIT_CODE
    claude_path = claude_resolver()
    if claude_path is None:
        summary_logger.error("refused: claude is not on PATH")
        return INVALID_INPUT_EXIT_CODE
    _log_plan(settings, all_inputs, claude_path)
    return SUCCESS_EXIT_CODE


def dry_run_arm(
    eval_root: Path,
    arm_name: str,
    trial_count: int,
    task_id: str | None,
    is_direct: bool,
    claude_resolver: Callable[[], str | None],
    order_seed: int,
) -> int:
    """Validate the inputs and print one arm's planned trials and argv: ``dry_run_arms`` with one name.

    Returns:
        0 when every input is valid, 2 when an input or the launcher is refused,
        3 when ``trials.jsonl`` cannot be read.
    """
    return dry_run_arms(eval_root, [arm_name], trial_count, task_id, is_direct, claude_resolver, order_seed)
