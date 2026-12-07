"""Read and validate the Claude web suite: answer tasks sent as one chat each, with arms set in claude.ai settings.

::

    {"harness": "claude-web",
     "ladder": [{"ladder_step": 1, "model": "claude-sonnet-5-5", "reasoning_effort": "medium"}, ...],
     "account_route": "signed-in", "max_turns": 1, "max_capture_events": 200,
     "trials_per_task_per_arm": 5,
     "task_ids": ["resolve-retry-budget", ..., "sum-settled-cents"],
     "fixture_archive_sha256_prefix": "09a15e02e818",
     "parity_caveats": ["..."],
     "arms": [{"arm": "baseline", "hypothesis": "baseline", "settings": {}, "run_approved": true},
              {"arm": "all-off", "hypothesis": "combined-gating",
               "settings": {"memory": "off", "web_search": "off", "connectors": "off"},
               "run_approved": true}, ...]}

A chat reply cannot edit the fixture, so every task is an answer task. A task
id names a task in ``tasks.json`` or in ``claude_web_tasks.json``, which holds
the web-only tasks with their ground truth outside the grader's frozen files.
The baseline keeps the account's settings and sets none. A treatment turns one
or more of ``memory``, ``web_search`` and ``connectors`` off, and no two arms
set the same thing. ``run_approved`` marks the arms that run now; the others
wait for the user's approval of their trials, and each approval gets its own
pre-registration (``trial_support.web_suite_run``). The loader
refuses a suite that breaks any of these rules, or whose ladder breaks the
rules in ``harness_suites/ladder.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from comparison_support.config.constants import MINIMUM_TRIALS_PER_TASK_PER_ARM
from harness_extractors.config.claude_web_constants import CLAUDE_WEB_HARNESS
from harness_suites.config.constants import (
    ALL_CLAUDE_WEB_REASONING_EFFORTS,
    ALL_HYPOTHESES,
    ALL_ROUTES_BY_HARNESS,
    ALL_WEB_SETTING_NAMES,
    ALL_WEB_SUITE_ARM_KEYS,
    ALL_WEB_SUITE_KEYS,
    ANSWER_TASK_KIND,
    BASELINE_ARM,
    BASELINE_HYPOTHESIS,
    CLAUDE_WEB_TASKS_PATH,
    FIXTURE_ARCHIVE_SHA256_PREFIX_LENGTH,
    MINIMUM_SUITE_TASKS,
    TASKS_PATH,
    WEB_SETTING_OFF,
)
from harness_suites.fields import (
    SuiteRunFatal,
    identifier,
    positive_count,
    require_keys,
    text_list,
)
from harness_suites.ladder import LadderStep, parse_ladder, select_step
from harness_suites.suite import read_suite_document
from trial_support.definitions import Task, TrialRunFatal, load_tasks


@dataclass(frozen=True)
class WebSuiteArm:
    arm: str
    hypothesis: str
    all_settings: tuple[tuple[str, str], ...]
    is_run_approved: bool


@dataclass(frozen=True)
class ClaudeWebSuite:
    harness: str
    ladder_step: int
    model: str
    reasoning_effort: str
    all_ladder_steps: tuple[LadderStep, ...]
    account_route: str
    max_turns: int
    max_capture_events: int
    trials_per_task_per_arm: int
    task_ids: tuple[str, ...]
    fixture_archive_sha256_prefix: str
    parity_caveats: tuple[str, ...]
    arms: tuple[WebSuiteArm, ...]

    def arm_named(self, arm_name: str) -> WebSuiteArm:
        """Return the arm with this name.

        Args:
            arm_name: The arm's name.

        Returns:
            The arm.

        Raises:
            SuiteRunFatal: The suite has no arm with that name.
        """
        for each_arm in self.arms:
            if each_arm.arm == arm_name:
                return each_arm
        raise SuiteRunFatal(f"{self.harness}: no arm named {arm_name!r}")


def _parse_settings(candidate: object, location: str) -> tuple[tuple[str, str], ...]:
    if not isinstance(candidate, dict):
        raise SuiteRunFatal(f"{location}: must be an object")
    for each_name, each_setting_state in candidate.items():
        if each_name not in ALL_WEB_SETTING_NAMES or each_setting_state != WEB_SETTING_OFF:
            raise SuiteRunFatal(
                f"{location}: each key must be one of {sorted(ALL_WEB_SETTING_NAMES)} set to {WEB_SETTING_OFF!r}, got {each_name!r}: {each_setting_state!r}"
            )
    return tuple(sorted(candidate.items()))


def _parse_arm(all_fields: object, location: str) -> WebSuiteArm:
    all_arm_fields = require_keys(all_fields, ALL_WEB_SUITE_ARM_KEYS, location)
    arm_name = identifier(all_arm_fields["arm"], f"{location}.arm")
    hypothesis = all_arm_fields["hypothesis"]
    if hypothesis not in ALL_HYPOTHESES:
        raise SuiteRunFatal(f"{location}.hypothesis: must be one of {sorted(ALL_HYPOTHESES)}, got {hypothesis!r}")
    is_run_approved = all_arm_fields["run_approved"]
    if not isinstance(is_run_approved, bool):
        raise SuiteRunFatal(f"{location}.run_approved: must be true or false")
    return WebSuiteArm(arm_name, str(hypothesis), _parse_settings(all_arm_fields["settings"], f"{location}.settings"), is_run_approved)


def _require_arm_set(all_arms: tuple[WebSuiteArm, ...], location: str) -> None:
    all_folded_names = [each_arm.arm.casefold() for each_arm in all_arms]
    if len(set(all_folded_names)) != len(all_folded_names):
        raise SuiteRunFatal(f"{location}: two arms share a name, ignoring letter case")
    all_baselines = [each_arm for each_arm in all_arms if each_arm.arm == BASELINE_ARM]
    if len(all_baselines) != 1:
        raise SuiteRunFatal(f"{location}: needs exactly one {BASELINE_ARM!r} arm")
    baseline = all_baselines[0]
    if baseline.hypothesis != BASELINE_HYPOTHESIS or baseline.all_settings or not baseline.is_run_approved:
        raise SuiteRunFatal(f"{location}: the baseline arm keeps the account's settings and runs")
    all_treatments = [each_arm for each_arm in all_arms if each_arm is not baseline]
    if any(each_arm.hypothesis == BASELINE_HYPOTHESIS or not each_arm.all_settings for each_arm in all_treatments):
        raise SuiteRunFatal(f"{location}: a treatment arm names its hypothesis and turns at least one setting off")
    if len({each_arm.all_settings for each_arm in all_arms}) != len(all_arms):
        raise SuiteRunFatal(f"{location}: two arms set the same settings")
    if not any(each_arm.is_run_approved for each_arm in all_treatments):
        raise SuiteRunFatal(f"{location}: needs at least one treatment arm that runs")


def load_answer_tasks(tasks_path: Path = TASKS_PATH, web_tasks_path: Path = CLAUDE_WEB_TASKS_PATH) -> dict[str, Task]:
    """Return every answer task a Claude web suite may name, by task id.

    Args:
        tasks_path: The shared ``tasks.json``.
        web_tasks_path: The web-only tasks file.

    Returns:
        The answer tasks of both files.

    Raises:
        SuiteRunFatal: A file is unusable, or both files name one task id.
    """
    try:
        all_shared_tasks = load_tasks(tasks_path)
        all_web_tasks = load_tasks(web_tasks_path)
    except TrialRunFatal as error:
        raise SuiteRunFatal(str(error)) from error
    all_shared_ids = {each_task.task_id.casefold() for each_task in all_shared_tasks}
    all_repeated = sorted(each_task.task_id for each_task in all_web_tasks if each_task.task_id.casefold() in all_shared_ids)
    if all_repeated:
        raise SuiteRunFatal(f"{web_tasks_path.name}: {all_repeated} are already in {tasks_path.name}")
    return {
        each_task.task_id: each_task
        for each_task in (*all_shared_tasks, *all_web_tasks)
        if each_task.kind == ANSWER_TASK_KIND
    }


def _require_tasks(all_task_ids: tuple[str, ...], all_answer_tasks: dict[str, Task], location: str) -> None:
    if len(all_task_ids) < MINIMUM_SUITE_TASKS or len(set(all_task_ids)) != len(all_task_ids):
        raise SuiteRunFatal(f"{location}.task_ids: needs at least {MINIMUM_SUITE_TASKS} distinct tasks")
    all_unknown = sorted(set(all_task_ids) - set(all_answer_tasks))
    if all_unknown:
        raise SuiteRunFatal(f"{location}.task_ids: {all_unknown} are not answer tasks of either tasks file")


def _archive_prefix(candidate: object, location: str) -> str:
    is_hex_prefix = (
        isinstance(candidate, str)
        and len(candidate) == FIXTURE_ARCHIVE_SHA256_PREFIX_LENGTH
        and all(each_character in "0123456789abcdef" for each_character in candidate)
    )
    if not is_hex_prefix:
        raise SuiteRunFatal(f"{location}: must be {FIXTURE_ARCHIVE_SHA256_PREFIX_LENGTH} lowercase hex digits")
    return str(candidate)


def parse_web_suite(
    all_fields: object,
    location: str,
    ladder_step: int,
    all_answer_tasks: dict[str, Task],
) -> ClaudeWebSuite:
    """Validate the decoded Claude web suite and select one ladder step.

    Args:
        all_fields: The decoded JSON document.
        location: A name for failure messages, such as the file name.
        ladder_step: The ladder step the run uses.
        all_answer_tasks: The answer tasks its task ids may name.

    Returns:
        The suite, with the step's model and effort.

    Raises:
        SuiteRunFatal: Any rule in the module docstring is broken, or the
            ladder has no such step.
    """
    all_suite_fields = require_keys(all_fields, ALL_WEB_SUITE_KEYS, location)
    if all_suite_fields["harness"] != CLAUDE_WEB_HARNESS:
        raise SuiteRunFatal(f"{location}.harness: must be {CLAUDE_WEB_HARNESS!r}")
    all_ladder_steps = parse_ladder(all_suite_fields["ladder"], f"{location}.ladder", ALL_CLAUDE_WEB_REASONING_EFFORTS, False)
    selected_step = select_step(all_ladder_steps, ladder_step, f"{location}.ladder")
    account_route = all_suite_fields["account_route"]
    if account_route not in ALL_ROUTES_BY_HARNESS[CLAUDE_WEB_HARNESS]:
        raise SuiteRunFatal(f"{location}.account_route: must be one of {sorted(ALL_ROUTES_BY_HARNESS[CLAUDE_WEB_HARNESS])}")
    all_task_ids = text_list(all_suite_fields["task_ids"], f"{location}.task_ids")
    _require_tasks(all_task_ids, all_answer_tasks, location)
    all_arm_entries = all_suite_fields["arms"]
    if not isinstance(all_arm_entries, list):
        raise SuiteRunFatal(f"{location}.arms: must be a list")
    all_arms = tuple(
        _parse_arm(each_entry, f"{location}.arms[{each_index}]") for each_index, each_entry in enumerate(all_arm_entries)
    )
    _require_arm_set(all_arms, f"{location}.arms")
    return ClaudeWebSuite(
        harness=CLAUDE_WEB_HARNESS,
        ladder_step=selected_step.ladder_step,
        model=selected_step.model,
        reasoning_effort=selected_step.reasoning_effort,
        all_ladder_steps=all_ladder_steps,
        account_route=str(account_route),
        max_turns=positive_count(all_suite_fields["max_turns"], f"{location}.max_turns", 1),
        max_capture_events=positive_count(all_suite_fields["max_capture_events"], f"{location}.max_capture_events", 1),
        trials_per_task_per_arm=positive_count(
            all_suite_fields["trials_per_task_per_arm"],
            f"{location}.trials_per_task_per_arm",
            MINIMUM_TRIALS_PER_TASK_PER_ARM,
        ),
        task_ids=all_task_ids,
        fixture_archive_sha256_prefix=_archive_prefix(
            all_suite_fields["fixture_archive_sha256_prefix"], f"{location}.fixture_archive_sha256_prefix"
        ),
        parity_caveats=text_list(all_suite_fields["parity_caveats"], f"{location}.parity_caveats"),
        arms=all_arms,
    )


def load_web_suite(
    suite_path: Path,
    ladder_step: int,
    tasks_path: Path = TASKS_PATH,
    web_tasks_path: Path = CLAUDE_WEB_TASKS_PATH,
) -> ClaudeWebSuite:
    """Read the Claude web suite with the strict JSON decoder, validate it, and select one ladder step.

    Args:
        suite_path: The suite file, ``harness_suites/claude_web.json``.
        ladder_step: The ladder step the run uses.
        tasks_path: The shared ``tasks.json``.
        web_tasks_path: The web-only tasks file.

    Returns:
        The suite, with the step's model and effort.

    Raises:
        SuiteRunFatal: A file is unreadable, is not strict JSON, or breaks a rule.
    """
    all_answer_tasks = load_answer_tasks(tasks_path, web_tasks_path)
    return parse_web_suite(read_suite_document(suite_path), suite_path.name, ladder_step, all_answer_tasks)
