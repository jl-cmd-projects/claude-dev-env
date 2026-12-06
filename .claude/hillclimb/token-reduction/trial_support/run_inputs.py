"""Read and validate everything one run of an arm needs before its first launch.

::

    arms.json      -> the arm
    tasks.json     -> the selected tasks and production_paths
    fixture/       -> its tree hash, checked against fixture_hashes/<harness>.sha256
    trials.jsonl   -> framing, rows, and the keys of finished trials
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from trial_support.config.constants import (
    ARMS_FILE_NAME,
    FIXTURE_DIRECTORY_NAME,
    TASKS_FILE_NAME,
)
from trial_support.definitions import (
    Arm,
    Task,
    TrialRunFatal,
    load_arms,
    load_production_paths,
    load_tasks,
    select_arm,
)
from trial_support.fixture_tree import fixture_tree_hash, guard_fixture_hash
from trial_support.manifest import TrialKey, manifest_keys
from trial_support.preflight import require_manifest_framing


@dataclass(frozen=True)
class RunSettings:
    eval_root: Path
    arm_name: str
    trial_count: int
    task_id: str | None
    is_direct: bool
    order_seed: int
    account_digest: str | None = None
    is_superseding: bool = False
    ladder_step: int | None = None


@dataclass(frozen=True)
class RunInputs:
    arm: Arm
    all_tasks: list[Task]
    production_paths: tuple[str, ...]
    fixture_directory: Path
    fixture_hash: str
    all_keys: set[TrialKey]


def selected_tasks(all_tasks: list[Task], task_id: str | None) -> list[Task]:
    """Return every task, or the one task the command line names.

    Args:
        all_tasks: Tasks from ``tasks.json``.
        task_id: One task id, or None.

    Returns:
        The selected tasks in file order.

    Raises:
        TrialRunFatal: No task has that id.
    """
    if task_id is None:
        return all_tasks
    all_matches = [each_task for each_task in all_tasks if each_task.task_id == task_id]
    if not all_matches:
        raise TrialRunFatal(f"{TASKS_FILE_NAME}: no task has task_id {task_id!r}")
    return all_matches


def read_arms(eval_root: Path, all_arm_names: list[str]) -> list[Arm]:
    """Return each arm named on the command line from one read of ``arms.json``.

    Args:
        eval_root: The eval root holding ``arms.json``.
        all_arm_names: The arm names, distinct.

    Returns:
        The arms in the order named.

    Raises:
        TrialRunFatal: The arms file is refused, a name repeats, or a name
            does not name exactly one arm.
    """
    if len(set(all_arm_names)) != len(all_arm_names):
        raise TrialRunFatal(f"--arm names must be distinct, got {all_arm_names}")
    all_arms = load_arms(eval_root / ARMS_FILE_NAME)
    return [select_arm(all_arms, each_name) for each_name in all_arm_names]


def read_inputs(eval_root: Path, arm: Arm, task_id: str | None) -> RunInputs:
    """Read the tasks, production paths, fixture hash and manifest one run needs.

    Args:
        eval_root: The eval root.
        arm: The arm being run.
        task_id: One task to run, or None for every task.

    Returns:
        The run's inputs.

    Raises:
        TrialRunFatal: The tasks file, the task id, the fixture, the manifest's
            framing or rows, or the fixture hash guard is refused.
    """
    all_tasks = selected_tasks(load_tasks(eval_root / TASKS_FILE_NAME), task_id)
    production_paths = load_production_paths(eval_root / TASKS_FILE_NAME)
    fixture_directory = eval_root / FIXTURE_DIRECTORY_NAME
    fixture_hash = fixture_tree_hash(fixture_directory)
    require_manifest_framing(eval_root)
    all_keys = manifest_keys(eval_root)
    has_earlier_trials = any(each_key[0] == arm.harness for each_key in all_keys)
    guard_fixture_hash(eval_root, arm.harness, fixture_hash, has_earlier_trials)
    return RunInputs(arm, all_tasks, production_paths, fixture_directory, fixture_hash, all_keys)
