"""Print the ``claude-daytoday`` acceptance profile of a pilot folder, or of the committed records and run logs.

::

    python daytoday_profile.py --pilot-dir C:/dev/cde-daytoday/.teamwork/scratch/pilot/run-1
    python daytoday_profile.py --records

A pilot folder is what ``run_trials.py --suite claude-daytoday --pilot-out``
writes: its ``run_log.jsonl`` holds one line per trial, and the last
``written`` line of each arm, task and trial counts. ``--records`` reads the
``claude-daytoday`` rows of ``trials.jsonl`` for the outcome and the lines of
``run_logs/claude-daytoday/<arm>.jsonl`` for the usage. Per arm, and per task
inside it, the report prints::

    trials, passes
    context per request        cumulative input / requests, pooled over the trials
    subagent share             subagent input / cumulative input
    requests per trial
    cache write per trial
    residual share             billed input no logged request carries / cumulative input

The gates read the ``baseline`` arm::

    context per request >= 150,000
    subagent share      >= 40%
    passes              >= 4/5 of the trials pooled, and >= 3/5 on every task

The pass shares divide by the trials the run owes, not by the trials written.
The task ids come from ``harness_suites/claude_daytoday_tasks.json`` below
``--eval-root``. For ``--records`` each arm owes ``trials_per_task_per_arm`` of
``harness_suites/claude_daytoday.json`` per task. A pilot folder holds no
schedule line, so it owes as many trials per task as its run log names
distinct trial ids. A trial that was not written counts as not passing, a task
with no written trial is listed as absent, and an absent task fails the gate.

The last line is ``suite profile: PASS`` or ``suite profile: FAIL: <reasons>``.
Exit 0 on PASS, 1 on FAIL, 2 when the input cannot be read.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import TextIO

from harness_suites.config.daytoday_suite_constants import DAYTODAY_HARNESS
from harness_suites.config.daytoday_tasks_constants import TASK_ID_FIELD
from harness_suites.daytoday_suite import load_daytoday_suite
from harness_suites.daytoday_tasks import load_daytoday_tasks
from harness_suites.fields import SuiteRunFatal
from trial_support.config.constants import WRITTEN_STATUS
from trial_support.config.daytoday_suite_run_constants import (
    ARM_KEY,
    CACHE_WRITE_KEY,
    CUMULATIVE_INPUT_KEY,
    DAYTODAY_AGENTS_RELATIVE_PATH,
    DAYTODAY_ARMS_RELATIVE_PATH,
    DAYTODAY_SUITE_RELATIVE_PATH,
    DEFAULT_LADDER_STEP,
    HARNESS_KEY,
    KIND_KEY,
    LADDER_ARM_SEPARATOR,
    LINE_END,
    MANIFEST_FILE_NAME,
    MINIMUM_BASELINE_CONTEXT_PER_REQUEST,
    MINIMUM_POOLED_PASS_SHARE,
    MINIMUM_SUBAGENT_SHARE,
    MINIMUM_TASK_PASS_SHARE,
    OUTCOME_KEY,
    PASS_OUTCOME,
    PERCENT_SCALE,
    PILOT_RUN_LOG_FILE_NAME,
    PROFILE_FAIL_WORD,
    PROFILE_GATE_ARM,
    PROFILE_GATES_FAIL_EXIT_CODE,
    PROFILE_GATES_PASS_EXIT_CODE,
    PROFILE_INPUT_EXIT_CODE,
    PROFILE_PASS_WORD,
    REASON_SEPARATOR,
    REQUEST_COUNT_KEY,
    RUN_LOG_SUFFIX,
    RUN_LOGS_DIRECTORY_NAME,
    STATUS_KEY,
    SUBAGENT_INPUT_KEY,
    TASK_ID_KEY,
    TRIAL_ID_KEY,
    TRIAL_LINE_KIND,
    UNLOGGED_INPUT_KEY,
    WORD_SEPARATOR,
)


class ProfileInputRunFatal(ValueError):
    """A pilot folder or a committed file cannot be read as day-to-day trials."""


@dataclass(frozen=True)
class ProfileTrial:
    arm: str
    task_id: str
    trial_id: str
    is_pass: bool
    request_count: int
    cumulative_input: int
    subagent_input: int
    residual_input: int
    cache_write: int


@dataclass(frozen=True)
class ProfileExpectation:
    all_task_ids: tuple[str, ...]
    trials_per_task: int


@dataclass(frozen=True)
class ProfileSummary:
    trial_count: int
    pass_count: int
    context_per_request: Fraction
    subagent_share: Fraction
    requests_per_trial: Fraction
    cache_write_per_trial: Fraction
    residual_share: Fraction


def _json_lines(file_path: Path) -> list[dict[str, object]]:
    try:
        all_texts = file_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as error:
        raise ProfileInputRunFatal(
            f"{file_path.name}: cannot be read ({error})"
        ) from error
    all_objects: list[dict[str, object]] = []
    for each_text in all_texts:
        if not each_text.strip():
            continue
        try:
            decoded = json.loads(each_text)
        except ValueError as error:
            raise ProfileInputRunFatal(
                f"{file_path.name}: a line is not JSON ({error})"
            ) from error
        if isinstance(decoded, dict):
            all_objects.append(decoded)
    return all_objects


def _count(all_fields: dict[str, object], key: str, location: str) -> int:
    candidate = all_fields.get(key)
    if not isinstance(candidate, int) or isinstance(candidate, bool) or candidate < 0:
        raise ProfileInputRunFatal(
            f"{location}: {key} must be a count, got {candidate!r}"
        )
    return candidate


def _residual(all_fields: dict[str, object], location: str) -> int:
    all_residual = all_fields.get(UNLOGGED_INPUT_KEY)
    if not isinstance(all_residual, dict):
        raise ProfileInputRunFatal(
            f"{location}: {UNLOGGED_INPUT_KEY} must be an object"
        )
    return sum(
        _count(all_residual, each_model, location) for each_model in all_residual
    )


def _trial(
    all_fields: dict[str, object], arm: str, is_pass: bool, location: str
) -> ProfileTrial:
    return ProfileTrial(
        arm=arm,
        task_id=str(all_fields.get(TASK_ID_KEY)),
        trial_id=str(all_fields.get(TRIAL_ID_KEY)),
        is_pass=is_pass,
        request_count=_count(all_fields, REQUEST_COUNT_KEY, location),
        cumulative_input=_count(all_fields, CUMULATIVE_INPUT_KEY, location),
        subagent_input=_count(all_fields, SUBAGENT_INPUT_KEY, location),
        residual_input=_residual(all_fields, location),
        cache_write=_count(all_fields, CACHE_WRITE_KEY, location),
    )


def load_pilot_trials(pilot_directory: Path) -> list[ProfileTrial]:
    """Read the graded trials of a pilot folder.

    Args:
        pilot_directory: A folder ``--pilot-out`` wrote.

    Returns:
        One trial per arm, task and trial id: its last ``written`` line.

    Raises:
        ProfileInputRunFatal: The run log is missing, holds a line that is not
            JSON, or a written line lacks a usage count.
    """
    log_path = pilot_directory / PILOT_RUN_LOG_FILE_NAME
    last_by_key: dict[tuple[str, str, str], dict[str, object]] = {}
    for each_fields in _json_lines(log_path):
        if (
            each_fields.get(KIND_KEY) != TRIAL_LINE_KIND
            or each_fields.get(STATUS_KEY) != WRITTEN_STATUS
        ):
            continue
        trial_key = (
            str(each_fields.get(ARM_KEY)),
            str(each_fields.get(TASK_ID_KEY)),
            str(each_fields.get(TRIAL_ID_KEY)),
        )
        last_by_key[trial_key] = each_fields
    return [
        _trial(
            each_fields,
            each_key[0],
            each_fields.get(OUTCOME_KEY) == PASS_OUTCOME,
            f"{log_path.name} {WORD_SEPARATOR.join(each_key)}",
        )
        for each_key, each_fields in sorted(last_by_key.items())
    ]


def load_committed_trials(eval_root: Path) -> list[ProfileTrial]:
    """Read the committed day-to-day trials: the manifest's outcome joined with the run log's usage.

    Args:
        eval_root: The eval root holding ``trials.jsonl`` and ``run_logs/``.

    Returns:
        One trial per ``claude-daytoday`` manifest row.

    Raises:
        ProfileInputRunFatal: A file cannot be read, or a row has no run log line.
    """
    all_trials: list[ProfileTrial] = []
    lines_by_arm: dict[str, dict[tuple[str, str], dict[str, object]]] = {}
    for each_row in _json_lines(eval_root / MANIFEST_FILE_NAME):
        if each_row.get(HARNESS_KEY) != DAYTODAY_HARNESS:
            continue
        arm = str(each_row.get(ARM_KEY))
        if arm not in lines_by_arm:
            log_path = (
                eval_root
                / RUN_LOGS_DIRECTORY_NAME
                / DAYTODAY_HARNESS
                / f"{arm}{RUN_LOG_SUFFIX}"
            )
            lines_by_arm[arm] = {
                (str(each.get(TASK_ID_KEY)), str(each.get(TRIAL_ID_KEY))): each
                for each in _json_lines(log_path)
            }
        trial_key = (str(each_row.get(TASK_ID_KEY)), str(each_row.get(TRIAL_ID_KEY)))
        log_fields = lines_by_arm[arm].get(trial_key)
        location = f"{arm} {WORD_SEPARATOR.join(trial_key)}"
        if log_fields is None:
            raise ProfileInputRunFatal(
                f"{location}: the manifest row has no run log line"
            )
        all_trials.append(
            _trial(log_fields, arm, each_row.get(OUTCOME_KEY) == PASS_OUTCOME, location)
        )
    return all_trials


def _task_ids(eval_root: Path) -> tuple[str, ...]:
    try:
        all_tasks = load_daytoday_tasks(eval_root).all_tasks
    except SuiteRunFatal as error:
        raise ProfileInputRunFatal(f"the task file: {error}") from error
    return tuple(str(each_task[TASK_ID_FIELD]) for each_task in all_tasks)


def _ladder_step(record_arm: str) -> int:
    _, separator, step = record_arm.rpartition(LADDER_ARM_SEPARATOR)
    return int(step) if separator and step.isdigit() else DEFAULT_LADDER_STEP


def pilot_expectation(pilot_directory: Path, eval_root: Path) -> ProfileExpectation:
    """Return the trials a pilot folder owes: every task of the task file, each as often as the run log names a trial id.

    Args:
        pilot_directory: A folder ``--pilot-out`` wrote.
        eval_root: The eval root whose task file names the tasks.

    Returns:
        The task ids, and the count of distinct trial ids among the run log's
        trial lines of any status.

    Raises:
        ProfileInputRunFatal: The run log or the task file cannot be read.
    """
    all_trial_ids = {
        str(each_fields.get(TRIAL_ID_KEY))
        for each_fields in _json_lines(pilot_directory / PILOT_RUN_LOG_FILE_NAME)
        if each_fields.get(KIND_KEY) == TRIAL_LINE_KIND
    }
    return ProfileExpectation(_task_ids(eval_root), len(all_trial_ids))


def committed_expectation(
    eval_root: Path, all_trials: Sequence[ProfileTrial]
) -> ProfileExpectation:
    """Return the trials the committed run owes: every task of the task file, ``trials_per_task_per_arm`` each.

    Args:
        eval_root: The eval root holding the suite file and the task file.
        all_trials: The committed trials; the first one's ladder step selects the suite step.

    Returns:
        The task ids and the suite's trial count per task and arm.

    Raises:
        ProfileInputRunFatal: The suite file or the task file cannot be read.
    """
    ladder_step = _ladder_step(all_trials[0].arm) if all_trials else DEFAULT_LADDER_STEP
    try:
        suite = load_daytoday_suite(
            eval_root / DAYTODAY_SUITE_RELATIVE_PATH,
            ladder_step,
            eval_root / DAYTODAY_AGENTS_RELATIVE_PATH,
            eval_root / DAYTODAY_ARMS_RELATIVE_PATH,
        )
    except SuiteRunFatal as error:
        raise ProfileInputRunFatal(f"the suite file: {error}") from error
    return ProfileExpectation(_task_ids(eval_root), suite.trials_per_task_per_arm)


def _share(numerator: int, denominator: int) -> Fraction:
    return Fraction(numerator, denominator) if denominator else Fraction(0)


def summarize(all_trials: Sequence[ProfileTrial]) -> ProfileSummary:
    """Pool a group of trials into the profile's figures.

    Args:
        all_trials: The trials of one arm, or of one task of one arm.

    Returns:
        The counts and the pooled ratios; a ratio over zero is zero.
    """
    request_total = sum(each.request_count for each in all_trials)
    input_total = sum(each.cumulative_input for each in all_trials)
    return ProfileSummary(
        trial_count=len(all_trials),
        pass_count=sum(each.is_pass for each in all_trials),
        context_per_request=_share(input_total, request_total),
        subagent_share=_share(
            sum(each.subagent_input for each in all_trials), input_total
        ),
        requests_per_trial=_share(request_total, len(all_trials)),
        cache_write_per_trial=_share(
            sum(each.cache_write for each in all_trials), len(all_trials)
        ),
        residual_share=_share(
            sum(each.residual_input for each in all_trials), input_total
        ),
    )


def _percent(share: Fraction) -> str:
    return f"{float(share) * PERCENT_SCALE:.1f}%"


def _summary_text(summary: ProfileSummary) -> str:
    return (
        f"trials {summary.trial_count}, passes {summary.pass_count},"
        f" context/request {float(summary.context_per_request):,.0f},"
        f" subagent share {_percent(summary.subagent_share)},"
        f" requests/trial {float(summary.requests_per_trial):.1f},"
        f" cache write/trial {float(summary.cache_write_per_trial):,.0f},"
        f" residual share {_percent(summary.residual_share)}"
    )


def _base_arm(record_arm: str) -> str:
    base, separator, step = record_arm.rpartition(LADDER_ARM_SEPARATOR)
    return base if separator and step.isdigit() else record_arm


def _by_task(all_trials: Sequence[ProfileTrial]) -> dict[str, list[ProfileTrial]]:
    trials_by_task: dict[str, list[ProfileTrial]] = {}
    for each_trial in all_trials:
        trials_by_task.setdefault(each_trial.task_id, []).append(each_trial)
    return dict(sorted(trials_by_task.items()))


def _absent_tasks(
    all_trials: Sequence[ProfileTrial], expectation: ProfileExpectation | None
) -> list[str]:
    if expectation is None:
        return []
    all_written = {each.task_id for each in all_trials}
    return [each for each in expectation.all_task_ids if each not in all_written]


def _pass_failures(
    all_baseline: Sequence[ProfileTrial],
    summary: ProfileSummary,
    expectation: ProfileExpectation | None,
) -> list[str]:
    arm_count = len({each.arm for each in all_baseline})
    owed_per_task = (
        0 if expectation is None else arm_count * expectation.trials_per_task
    )
    owed_total = (
        0 if expectation is None else owed_per_task * len(expectation.all_task_ids)
    )
    pooled_total = max(summary.trial_count, owed_total)
    all_failures: list[str] = []
    if _share(summary.pass_count, pooled_total) < MINIMUM_POOLED_PASS_SHARE:
        all_failures.append(
            f"pooled passes {summary.pass_count}/{pooled_total} < {_percent(MINIMUM_POOLED_PASS_SHARE)}"
        )
    all_absent = _absent_tasks(all_baseline, expectation)
    if all_absent:
        all_failures.append(
            f"tasks absent: {WORD_SEPARATOR.join(all_absent)}"
            f" (no written {PROFILE_GATE_ARM} trial of {owed_per_task} owed each)"
        )
    for each_task_id, each_trials in _by_task(all_baseline).items():
        task_summary = summarize(each_trials)
        task_total = max(task_summary.trial_count, owed_per_task)
        if _share(task_summary.pass_count, task_total) < MINIMUM_TASK_PASS_SHARE:
            all_failures.append(
                f"{each_task_id} passes {task_summary.pass_count}/{task_total}"
                f" < {_percent(MINIMUM_TASK_PASS_SHARE)}"
            )
    return all_failures


def gate_failures(
    all_trials: Sequence[ProfileTrial], expectation: ProfileExpectation | None = None
) -> list[str]:
    """List the suite gates the baseline arm misses.

    Args:
        all_trials: Every trial read.
        expectation: The tasks and the trial count the run owes; None divides
            the pass shares by the trials written.

    Returns:
        One reason per missed gate; empty when every gate holds.
    """
    all_baseline = [
        each for each in all_trials if _base_arm(each.arm) == PROFILE_GATE_ARM
    ]
    if not all_baseline:
        return [f"no {PROFILE_GATE_ARM} trials"]
    summary = summarize(all_baseline)
    all_failures: list[str] = []
    if summary.context_per_request < MINIMUM_BASELINE_CONTEXT_PER_REQUEST:
        all_failures.append(
            f"context/request {float(summary.context_per_request):,.0f} < {MINIMUM_BASELINE_CONTEXT_PER_REQUEST:,}"
        )
    if summary.subagent_share < MINIMUM_SUBAGENT_SHARE:
        all_failures.append(
            f"subagent share {_percent(summary.subagent_share)} < {_percent(MINIMUM_SUBAGENT_SHARE)}"
        )
    all_failures.extend(_pass_failures(all_baseline, summary, expectation))
    return all_failures


def profile_lines(
    all_trials: Sequence[ProfileTrial], expectation: ProfileExpectation | None = None
) -> list[str]:
    """Render the per-arm and per-task profile and the gate verdict.

    Args:
        all_trials: Every trial read.
        expectation: The tasks and the trial count the run owes, or None.

    Returns:
        The report lines, the verdict last; an arm lists each owed task it has
        no written trial for as absent.
    """
    trials_by_arm: dict[str, list[ProfileTrial]] = {}
    for each_trial in all_trials:
        trials_by_arm.setdefault(each_trial.arm, []).append(each_trial)
    all_lines: list[str] = []
    for each_arm, each_trials in sorted(trials_by_arm.items()):
        all_lines.append(f"arm {each_arm}: {_summary_text(summarize(each_trials))}")
        all_lines.extend(
            f"  task {each_task_id}: {_summary_text(summarize(each_task_trials))}"
            for each_task_id, each_task_trials in _by_task(each_trials).items()
        )
        all_lines.extend(
            f"  task {each_task_id}: absent"
            for each_task_id in _absent_tasks(each_trials, expectation)
        )
    all_failures = gate_failures(all_trials, expectation)
    all_lines.append(
        f"gates: {PROFILE_GATE_ARM} context/request >= {MINIMUM_BASELINE_CONTEXT_PER_REQUEST:,},"
        f" subagent share >= {_percent(MINIMUM_SUBAGENT_SHARE)},"
        f" passes >= {_percent(MINIMUM_POOLED_PASS_SHARE)} pooled and >= {_percent(MINIMUM_TASK_PASS_SHARE)} per task"
    )
    all_lines.append(
        f"suite profile: {PROFILE_PASS_WORD}"
        if not all_failures
        else f"suite profile: {PROFILE_FAIL_WORD}: {REASON_SEPARATOR.join(all_failures)}"
    )
    return all_lines


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Print the claude-daytoday acceptance profile."
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--pilot-dir", type=Path, default=None, help="A folder --pilot-out wrote."
    )
    source.add_argument(
        "--records",
        action="store_true",
        help="Read the committed records and run logs.",
    )
    parser.add_argument(
        "--eval-root",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="The eval root whose task file names the tasks, and --records reads.",
    )
    return parser


def main(all_arguments: Sequence[str], profile_stream: TextIO) -> int:
    """Print the profile of a pilot folder or of the committed trials.

    Args:
        all_arguments: The command line words after the script name.
        profile_stream: Where the profile lines and a refusal are written.

    Returns:
        0 when every gate holds, 1 when one fails, 2 when the input cannot be read.
    """
    parsed = _parser().parse_args(list(all_arguments))
    try:
        if parsed.pilot_dir is not None:
            all_trials = load_pilot_trials(parsed.pilot_dir)
            expectation = pilot_expectation(parsed.pilot_dir, parsed.eval_root)
        else:
            all_trials = load_committed_trials(parsed.eval_root)
            expectation = committed_expectation(parsed.eval_root, all_trials)
    except ProfileInputRunFatal as error:
        profile_stream.write(f"refused: {error}{LINE_END}")
        return PROFILE_INPUT_EXIT_CODE
    all_lines = profile_lines(all_trials, expectation)
    profile_stream.writelines(f"{each_line}{LINE_END}" for each_line in all_lines)
    return (
        PROFILE_GATES_PASS_EXIT_CODE
        if all_lines[-1].endswith(PROFILE_PASS_WORD)
        else PROFILE_GATES_FAIL_EXIT_CODE
    )


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], sys.stdout))
