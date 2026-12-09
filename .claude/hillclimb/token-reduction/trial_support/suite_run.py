"""Run, dry-run or pre-register the trials of one CLI suite at one ladder step.

::

    python run_trials.py --suite codex-cli --ladder-step 1 --account-digest D [--arm baseline --arm ...]
                         [--task-id ID] [--seed N] [--dry-run | --write-preregistration]

Every named suite arm runs ``trials_per_task_per_arm`` trials of every suite
task. With no ``--arm``, every arm runs. Several arms interleave inside each
trial index in the seeded order of ``order.interleaved_order``; one arm runs
in ``order.trial_order``. The run takes each arm's advisory lock, reads the
checkout it starts from (``source_check``) and reads the CLI's version. It
refuses with exit 2 before any record changes in these cases::

    the suite, the ladder step, an arm or the task id is refused
    --account-digest is missing (a brokered suite pins each launch to it; the
        Antigravity suite declares the signed-in account with it)
    <cli> --version gives no answer
    the step's pre-registration file is missing or differs from the run
    a named arm holds trials recorded under another account, suite, code,
      CLI version or user configuration

The pre-registration's ``user_config_digest`` is the digest each trial's user
configuration must equal (``trial_support.suite_preregistration``).

Each trial runs through ``trial_support.suite_trial.execute_suite_trial``.
Before each launch, the CLI version, the runner digest and the grader digest
must equal their values at the start. A change stops the run with exit 2. So
does a trial whose user configuration differs from the pinned one. The broker
can refuse a launch before ``codex`` starts. A waitable refusal waits and
launches again, up to ``METER_PREFLIGHT_READ_ATTEMPTS`` launches, as a Claude
Code run does. Any other refusal that names a runner exit stops the run with
that exit. The exit codes keep the runner's contract (``run_trials``)::

    0  every trial present          1  a trial missing
    2  refused input or drift       3  a filesystem error
    4  an account mismatch          5 to 9  a stop

``--dry-run`` prints the suite, its digest, the step's model, effort and model
family, and the pre-registration status. Then it prints every planned trial in
launch order: ``run``, ``skip`` or ``blocked``, its argv, and its prompt size
and digest. It starts no CLI and writes nothing. The live run checks the CLI
version and the user configuration. ``--write-preregistration`` writes the
file from a clean checkout and exits.
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from functools import partial
from pathlib import Path

from harness_launchers.codex import codex_account_home
from harness_launchers.launch import (
    HarnessLaunchRequest,
    TrialLaunch,
    is_brokered,
    launch_trial,
    launch_words,
)
from harness_suites.config.constants import (
    ALL_RECORD_HARNESSES_BY_SUITE,
    ALL_SUITE_PATHS_BY_HARNESS,
    ANTIGRAVITY_CLI,
    CODEX_CLI,
    SIGNED_IN_ROUTE,
)
from harness_suites.config.constants import EVAL_ROOT as SUITE_EVAL_ROOT
from harness_suites.suite import HarnessSuite, SuiteArm, SuiteRunFatal, load_suite
from token_table_support.config.constants import LINE_TERMINATOR, TEXT_ENCODING
from trial_support.broker_refusal import wait_seconds
from trial_support.config.constants import (
    ACCOUNT_MISMATCH_EXIT_CODE,
    DRY_RUN_RUN_DIRECTORY,
    DRY_RUN_WORKSPACE,
    FAILED_STATUS,
    FAILURE_ACCOUNT_MISMATCH,
    FILESYSTEM_FATAL_EXIT_CODE,
    FIXTURE_DIRECTORY_NAME,
    INVALID_INPUT_EXIT_CODE,
    METER_PREFLIGHT_READ_ATTEMPTS,
    MISSING_TRIALS_EXIT_CODE,
    MODEL_FAMILY_PATTERN,
    PLANNED_BLOCKED,
    PLANNED_RUN,
    PLANNED_SKIP,
    PROMPT_DIGEST_LENGTH,
    PROMPT_ENCODING,
    REBUILD_REMINDER,
    REFUSED_STATUS,
    RUN_LOG_FILE_NAME,
    RUNNER_GRADER_STOP_EXIT_CODE,
    RUNNER_NO_METER_READING_EXIT_CODE,
    SKIPPED_STATUS,
    SUCCESS_EXIT_CODE,
    SUMMARY_LOGGER_NAME,
    TASKS_FILE_NAME,
    UNKNOWN_MODEL_FAMILY,
    WRITTEN_STATUS,
)
from trial_support.config.run_guard_constants import (
    DIFFERENCE_SEPARATOR,
    FAILURE_LAUNCH_INPUTS_CHANGED,
)
from trial_support.config.suite_run_constants import (
    CLI_VERSION_KEY,
    GPT_MODEL_FAMILY_PATTERN,
    SUITE_DIGEST_KEY,
    USER_CONFIG_DIGEST_KEY,
)
from trial_support.definitions import (
    Arm,
    Task,
    TrialItemBlocked,
    TrialRunFatal,
    load_production_paths,
    load_tasks,
)
from trial_support.fixture_tree import fixture_tree_hash, guard_fixture_hash
from trial_support.manifest import TrialKey, is_trial_done, manifest_keys
from trial_support.order import interleaved_order, trial_order
from trial_support.preflight import (
    held_run_locks,
    remove_orphan_records,
    require_manifest_framing,
)
from trial_support.provenance import grader_digest
from trial_support.run_inputs import selected_tasks
from trial_support.suite_preregistration import (
    require_no_stale_suite_trials,
    SuiteTerms,
    registered_suite_fields,
    require_suite_preregistration,
    suite_comparison_path,
    suite_differences,
    suite_frozen_fields,
    suite_runner_digest,
    write_suite_preregistration,
)
from trial_support.suite_trial import (
    SuiteDriftStop,
    SuiteLauncher,
    SuiteRunContext,
    SuiteRunPlan,
    UserConfigReader,
    execute_suite_trial,
    record_arm,
)
from trial_support.trial import Grader, GraderRunStop, TrialReport
from trial_support.user_config import (
    antigravity_user_home,
    cli_version,
    user_config_digest,
)

summary_logger = logging.getLogger(SUMMARY_LOGGER_NAME)


@dataclass(frozen=True)
class SuiteRequest:
    eval_root: Path
    harness: str
    ladder_step: int
    all_arm_names: tuple[str, ...]
    task_id: str | None
    order_seed: int
    account_digest: str | None
    run_directory: Path
    lock_directory: Path


@dataclass(frozen=True)
class SuiteSeams:
    launcher_factory: Callable[[HarnessSuite], SuiteLauncher]
    grader: Grader
    version_probe: Callable[[HarnessSuite], str | None]
    user_config_reader: Callable[[HarnessSuite], UserConfigReader]
    pinned_user_config: Callable[[HarnessSuite, str], str | None]
    executable_words: Callable[[HarnessSuite], tuple[str, ...] | None]
    source_check: Callable[[Path], str] | None
    sleep: Callable[[float], None]
    clock: Callable[[], datetime]


def executable_words(suite: HarnessSuite) -> tuple[str, ...] | None:
    """Return the words that start the suite's CLI.

    Args:
        suite: The suite.

    Returns:
        ``("codex",)`` for a brokered suite, which the broker resolves on PATH;
        else the resolved ``codex`` or ``agy`` path; None when it is not on PATH.
    """
    if is_brokered(suite):
        return (CODEX_CLI,) if shutil.which(CODEX_CLI) is not None else None
    resolved = shutil.which(suite.cli)
    return None if resolved is None else (resolved,)


def _live_launcher(
    all_live_broker_words: tuple[str, ...], suite: HarnessSuite
) -> SuiteLauncher:
    all_words = executable_words(suite)
    if all_words is None:
        raise TrialRunFatal(f"the {suite.cli} command is not on PATH")
    return partial(_launch_with_words, all_words, all_live_broker_words)


def _launch_with_words(
    all_executable_words: tuple[str, ...],
    all_broker_words: tuple[str, ...],
    request: HarnessLaunchRequest,
) -> TrialLaunch:
    return launch_trial(request, all_executable_words, all_broker_words)


def _live_version(suite: HarnessSuite) -> str | None:
    resolved = shutil.which(suite.cli)
    return None if resolved is None else cli_version((resolved,))


def _trial_user_config(suite: HarnessSuite, launch: TrialLaunch) -> str:
    if suite.cli == ANTIGRAVITY_CLI:
        return user_config_digest(ANTIGRAVITY_CLI, antigravity_user_home())
    if launch.codex_home is None:
        raise OSError("the launch names no Codex home")
    return user_config_digest(CODEX_CLI, launch.codex_home)


def _live_user_config_reader(suite: HarnessSuite) -> UserConfigReader:
    return partial(_trial_user_config, suite)


def _live_pinned_user_config(
    all_live_broker_words: tuple[str, ...], suite: HarnessSuite, account_digest: str
) -> str | None:
    if suite.cli == ANTIGRAVITY_CLI:
        return user_config_digest(ANTIGRAVITY_CLI, antigravity_user_home())
    home = codex_account_home(account_digest, all_live_broker_words)
    return None if home is None else user_config_digest(CODEX_CLI, home)


def live_suite_seams(
    broker_script: Path,
    grader: Grader,
    source_check: Callable[[Path], str],
    sleep: Callable[[float], None],
) -> SuiteSeams:
    """Return the seams a live suite run uses: the checkout's broker, the installed CLIs and the system clock.

    Args:
        broker_script: The account broker a brokered launch starts.
        grader: Grades one trial.
        source_check: Returns the checkout commit, or refuses a dirty checkout.
        sleep: The wait between refused launches.

    Returns:
        The seams.
    """
    all_live_broker_words = (sys.executable, str(broker_script))
    return SuiteSeams(
        launcher_factory=partial(_live_launcher, all_live_broker_words),
        grader=grader,
        version_probe=_live_version,
        user_config_reader=_live_user_config_reader,
        pinned_user_config=partial(_live_pinned_user_config, all_live_broker_words),
        executable_words=executable_words,
        source_check=source_check,
        sleep=sleep,
        clock=partial(datetime.now, timezone.utc),
    )


def suite_model_family(model: str) -> str:
    """Return the family word of a suite model id.

    ::

        "claude-sonnet-5-5-medium" -> "sonnet"     "gpt-6.2-sol" -> "sol"     "o9" -> "unknown"

    Args:
        model: The step's model id.

    Returns:
        The letters-only word after ``claude-``, or after ``gpt-<version>-``, else ``unknown``.
    """
    for each_pattern in (MODEL_FAMILY_PATTERN, GPT_MODEL_FAMILY_PATTERN):
        family_match = each_pattern.match(model)
        if family_match:
            return family_match.group(1)
    return UNKNOWN_MODEL_FAMILY


@dataclass(frozen=True)
class _SuiteSetup:
    suite: HarnessSuite
    suite_path: Path
    record_harness: str
    all_suite_arms: list[SuiteArm]
    all_record_arms: list[Arm]


def _setup(request: SuiteRequest) -> _SuiteSetup:
    if request.harness not in ALL_RECORD_HARNESSES_BY_SUITE:
        raise TrialRunFatal(
            f"--suite must be one of {sorted(ALL_RECORD_HARNESSES_BY_SUITE)}, got {request.harness!r}"
        )
    suite_path = request.eval_root / ALL_SUITE_PATHS_BY_HARNESS[
        request.harness
    ].relative_to(SUITE_EVAL_ROOT)
    suite = load_suite(
        suite_path, request.ladder_step, request.eval_root / TASKS_FILE_NAME
    )
    all_suite_arms = (
        [suite.arm_named(each_name) for each_name in request.all_arm_names]
        if request.all_arm_names
        else list(suite.arms)
    )
    if len({each_arm.arm for each_arm in all_suite_arms}) != len(all_suite_arms):
        raise TrialRunFatal("--arm names one arm twice")
    record_harness = ALL_RECORD_HARNESSES_BY_SUITE[suite.harness]
    all_record_arms = [
        record_arm(suite, record_harness, each_arm) for each_arm in all_suite_arms
    ]
    return _SuiteSetup(
        suite, suite_path, record_harness, all_suite_arms, all_record_arms
    )


def _require_account(setup: _SuiteSetup, account_digest: str | None) -> str:
    is_declared = (
        is_brokered(setup.suite) or setup.suite.account_route == SIGNED_IN_ROUTE
    )
    if is_declared and account_digest is None:
        raise TrialRunFatal(
            f"{setup.suite.harness} runs on one pinned or declared account; pass --account-digest"
        )
    return account_digest or ""


def _suite_tasks(
    eval_root: Path, suite: HarnessSuite, task_id: str | None
) -> list[Task]:
    all_suite_tasks = [
        each_task
        for each_task in load_tasks(eval_root / TASKS_FILE_NAME)
        if each_task.task_id in suite.task_ids
    ]
    if task_id is not None and task_id not in suite.task_ids:
        raise TrialRunFatal(f"task {task_id!r} is not in the {suite.harness} suite")
    return selected_tasks(all_suite_tasks, task_id)


@dataclass(frozen=True)
class _SuiteInputs:
    all_tasks: list[Task]
    production_paths: tuple[str, ...]
    fixture_directory: Path
    fixture_hash: str
    all_keys: set[TrialKey]


def _read_inputs(request: SuiteRequest, setup: _SuiteSetup) -> _SuiteInputs:
    all_tasks = _suite_tasks(request.eval_root, setup.suite, request.task_id)
    production_paths = load_production_paths(request.eval_root / TASKS_FILE_NAME)
    fixture_directory = request.eval_root / FIXTURE_DIRECTORY_NAME
    fixture_hash = fixture_tree_hash(fixture_directory)
    require_manifest_framing(request.eval_root)
    all_keys = manifest_keys(request.eval_root)
    has_earlier_trials = any(
        each_key[0] == setup.record_harness for each_key in all_keys
    )
    guard_fixture_hash(
        request.eval_root, setup.record_harness, fixture_hash, has_earlier_trials
    )
    return _SuiteInputs(
        all_tasks, production_paths, fixture_directory, fixture_hash, all_keys
    )


def _scheduled(
    setup: _SuiteSetup, inputs: _SuiteInputs, order_seed: int
) -> list[tuple[SuiteArm, Arm, Task, str]]:
    trial_count = setup.suite.trials_per_task_per_arm
    arms_by_name = {
        each_arm.arm: (each_arm, each_record)
        for each_arm, each_record in zip(setup.all_suite_arms, setup.all_record_arms)
    }
    if len(setup.all_suite_arms) == 1:
        suite_arm, record = setup.all_suite_arms[0], setup.all_record_arms[0]
        return [
            (suite_arm, record, each_task, each_trial)
            for each_task, each_trial in trial_order(
                inputs.all_tasks, trial_count, order_seed
            )
        ]
    return [
        (*arms_by_name[each_name], each_task, each_trial)
        for each_name, each_task, each_trial in interleaved_order(
            inputs.all_tasks, list(arms_by_name), trial_count, order_seed
        )
    ]


def _planned_status(
    eval_root: Path, inputs: _SuiteInputs, record: Arm, task: Task, trial_id: str
) -> str:
    try:
        is_done = is_trial_done(
            eval_root, inputs.all_keys, record, task.task_id, trial_id
        )
    except TrialItemBlocked as blocked:
        return f"{PLANNED_BLOCKED} ({blocked.label})"
    return PLANNED_SKIP if is_done else PLANNED_RUN


def _terms(
    request: SuiteRequest,
    account_digest: str,
    version_text: str,
    config_digest: str,
    all_code_digests: tuple[str, str],
) -> SuiteTerms:
    return SuiteTerms(
        request.order_seed,
        account_digest,
        version_text,
        config_digest,
        all_code_digests[0],
        all_code_digests[1],
    )


def _append_log(log_path: Path, all_log_fields: dict[str, object]) -> None:
    with log_path.open(
        "a", encoding=TEXT_ENCODING, newline=LINE_TERMINATOR
    ) as log_file:
        log_file.write(
            json.dumps(all_log_fields, ensure_ascii=True, default=str) + LINE_TERMINATOR
        )


def prompt_metadata(prompt_prefix: str, task_prompt: str) -> str:
    """Describe the prompt a trial sends without printing it.

    ::

        prompt_metadata("Be brief. ", "Count...")  ->  "18 chars, 18 UTF-8 bytes, prefix 10 chars, sha256 3f2a..."

    Args:
        prompt_prefix: The arm's prompt prefix.
        task_prompt: The task's prompt.

    Returns:
        The length, UTF-8 size, prefix length and first 12 hex digits of the prompt's SHA-256.
    """
    prompt = prompt_prefix + task_prompt
    prompt_bytes = prompt.encode(PROMPT_ENCODING)
    prompt_digest = hashlib.sha256(prompt_bytes).hexdigest()[:PROMPT_DIGEST_LENGTH]
    return (
        f"{len(prompt)} chars, {len(prompt_bytes)} UTF-8 bytes,"
        f" prefix {len(prompt_prefix)} chars, sha256 {prompt_digest}"
    )


def dry_run_suite(request: SuiteRequest, seams: SuiteSeams) -> int:
    """Print a suite run's plan without starting a CLI or writing anything.

    Args:
        request: The suite, step, arms, task, seed and account of the run.
        seams: The executable lookup and the checkout reader; nothing else is called.

    Returns:
        0 when the plan reads; 2 when an input is refused or the run differs from
        its pre-registration in a field the dry run reads; 3 on a filesystem error.
    """
    try:
        setup = _setup(request)
        account_digest = _require_account(setup, request.account_digest)
        inputs = _read_inputs(request, setup)
        _log_dry_run(request, setup, inputs, account_digest, seams)
    except (SuiteRunFatal, TrialRunFatal, SyntaxError) as error:
        summary_logger.error("refused: %s", error)
        return INVALID_INPUT_EXIT_CODE
    except OSError as error:
        summary_logger.error(
            "fatal: %s: %s",
            error.filename or request.eval_root,
            error.strerror or error,
        )
        return FILESYSTEM_FATAL_EXIT_CODE
    return SUCCESS_EXIT_CODE


def _log_dry_run(
    request: SuiteRequest,
    setup: _SuiteSetup,
    inputs: _SuiteInputs,
    account_digest: str,
    seams: SuiteSeams,
) -> None:
    suite = setup.suite
    summary_logger.info(
        "dry run: suite %s (records %s), step %d, model %s, effort %s, family %s, %d arms x %d tasks x %d trials",
        suite.harness,
        setup.record_harness,
        suite.ladder_step,
        suite.model,
        suite.reasoning_effort,
        suite_model_family(suite.model),
        len(setup.all_suite_arms),
        len(inputs.all_tasks),
        suite.trials_per_task_per_arm,
    )
    _log_preregistration_status(request, setup, account_digest)
    if seams.source_check is not None:
        try:
            summary_logger.info("checkout: %s", seams.source_check(request.eval_root))
        except TrialRunFatal as error:
            summary_logger.info("checkout: a live run refuses: %s", error)
    all_executable = seams.executable_words(suite) or (suite.cli,)
    all_broker_words = (sys.executable, "<account_broker.py>")
    for each_arm, each_record, each_task, each_trial in _scheduled(
        setup, inputs, request.order_seed
    ):
        launch_request = HarnessLaunchRequest(
            suite,
            each_arm,
            each_task.task_id,
            each_arm.prompt_prefix + each_task.prompt,
            each_trial,
            Path(DRY_RUN_WORKSPACE),
            Path(DRY_RUN_RUN_DIRECTORY),
            account_digest or None,
        )
        summary_logger.info(
            "plan: %s %s %s %s",
            each_record.arm,
            each_task.task_id,
            each_trial,
            _planned_status(
                request.eval_root, inputs, each_record, each_task, each_trial
            ),
        )
        summary_logger.info(
            "argv: %s",
            json.dumps(launch_words(launch_request, all_executable, all_broker_words)),
        )
        summary_logger.info(
            "prompt: %s", prompt_metadata(each_arm.prompt_prefix, each_task.prompt)
        )


def _suite_file(request: SuiteRequest, setup: _SuiteSetup) -> Path:
    return suite_comparison_path(
        request.eval_root,
        setup.record_harness,
        setup.suite.ladder_step,
        [each_arm.arm for each_arm in setup.suite.arms],
    )


def _log_preregistration_status(
    request: SuiteRequest, setup: _SuiteSetup, account_digest: str
) -> None:
    try:
        all_registered = registered_suite_fields(
            request.eval_root, _suite_file(request, setup)
        )
    except TrialRunFatal as error:
        summary_logger.info("pre-registration: %s; a live run refuses", error)
        return
    registered_version = str(all_registered.get(CLI_VERSION_KEY))
    registered_config = str(all_registered.get(USER_CONFIG_DIGEST_KEY))
    terms = _terms(
        request,
        account_digest,
        registered_version,
        registered_config,
        _code_digests(),
    )
    all_frozen = suite_frozen_fields(
        request.eval_root, setup.suite, setup.suite_path, setup.record_harness, terms
    )
    all_differences = suite_differences(
        all_registered, all_frozen, [each.arm for each in setup.all_suite_arms]
    )
    if all_differences:
        raise TrialRunFatal(
            f"the run differs from the pre-registration: {DIFFERENCE_SEPARATOR.join(all_differences)}"
        )
    require_no_stale_suite_trials(request.eval_root, setup.all_record_arms, all_frozen)
    summary_logger.info(
        "pre-registration: matches; a live run also checks cli_version %s and user_config_digest %s",
        registered_version,
        registered_config,
    )


def write_suite_preregistration_file(request: SuiteRequest, seams: SuiteSeams) -> int:
    """Write the suite's pre-registration from a clean checkout and print it.

    Args:
        request: The suite, seed and account digest to pin.
        seams: The version probe, pinned user configuration reader and checkout reader.

    Returns:
        0 when written; 2 when an input is refused, the CLI or the account's home
        cannot be read, or a trial the file would count exists; 3 on a filesystem error.
    """
    try:
        setup = _setup(replace(request, all_arm_names=()))
        account_digest = _require_account(setup, request.account_digest)
        source_commit = (
            None
            if seams.source_check is None
            else seams.source_check(request.eval_root)
        )
        with held_run_locks(request.lock_directory, setup.all_record_arms):
            all_frozen = _frozen_for_writer(request, setup, account_digest, seams)
            file_path = write_suite_preregistration(
                request.eval_root, all_frozen, setup.all_record_arms, source_commit
            )
        file_text = file_path.read_bytes().decode(TEXT_ENCODING)
    except (SuiteRunFatal, TrialRunFatal, SyntaxError) as error:
        summary_logger.error("refused: %s", error)
        return INVALID_INPUT_EXIT_CODE
    except OSError as error:
        summary_logger.error(
            "fatal: %s: %s",
            error.filename or request.eval_root,
            error.strerror or error,
        )
        return FILESYSTEM_FATAL_EXIT_CODE
    summary_logger.info(
        "pre-registration: wrote %s",
        file_path.relative_to(request.eval_root).as_posix(),
    )
    for each_line in file_text.splitlines():
        summary_logger.info("%s", each_line)
    return SUCCESS_EXIT_CODE


def _frozen_for_writer(
    request: SuiteRequest, setup: _SuiteSetup, account_digest: str, seams: SuiteSeams
) -> dict[str, object]:
    version_text = seams.version_probe(setup.suite)
    if version_text is None:
        raise TrialRunFatal(f"{setup.suite.cli} --version gave no answer")
    config_digest = seams.pinned_user_config(setup.suite, account_digest)
    if config_digest is None:
        raise TrialRunFatal(
            f"cannot find the user configuration of account {account_digest} for {setup.suite.cli}"
        )
    terms = _terms(
        request,
        account_digest,
        version_text,
        config_digest,
        _code_digests(),
    )
    return suite_frozen_fields(
        request.eval_root, setup.suite, setup.suite_path, setup.record_harness, terms
    )


def _code_digests() -> tuple[str, str]:
    try:
        return suite_runner_digest(), grader_digest()
    except SyntaxError as error:
        raise TrialRunFatal(
            f"{error.filename} does not parse: {error.msg}; the trials written so far stay"
        ) from error


@dataclass(frozen=True)
class _RunStart:
    cli_version: str
    runner_digest: str
    grader_digest: str


def _require_unchanged(
    seams: SuiteSeams, suite: HarnessSuite, run_start: _RunStart
) -> None:
    current_version = seams.version_probe(suite)
    if current_version != run_start.cli_version:
        raise TrialRunFatal(
            f"{suite.cli} --version changed during the run from {run_start.cli_version!r} to {current_version!r};"
            " the trials written so far stay, and the next run of this step refuses until the"
            " version matches its pre-registration again"
        )
    current_digests = _code_digests()
    if current_digests != (run_start.runner_digest, run_start.grader_digest):
        raise TrialRunFatal(
            "the runner or grader code on disk changed during the run; the trials written so far stay,"
            " and the next run of this step refuses until the code matches its pre-registration again"
        )


@dataclass(frozen=True)
class _SuiteStop:
    arm_name: str
    report: TrialReport
    exit_code: int
    unlaunched_count: int


def _stop_exit_code(report: TrialReport) -> int | None:
    if report.refusal is None:
        return None
    if report.status == REFUSED_STATUS:
        return report.refusal.runner_exit_code or RUNNER_NO_METER_READING_EXIT_CODE
    return report.refusal.runner_exit_code


def _execute_with_waits(
    plan: SuiteRunPlan,
    all_scheduled_parts: tuple[SuiteArm, Arm, Task, str],
    seams: SuiteSeams,
    launch_check: Callable[[], None],
) -> TrialReport:
    suite_arm, record, task, trial_id = all_scheduled_parts
    launch_number = 1
    launch_check()
    report = execute_suite_trial(plan, suite_arm, task, trial_id)
    while (
        report.status == REFUSED_STATUS
        and report.refusal is not None
        and report.refusal.is_waitable
        and launch_number < METER_PREFLIGHT_READ_ATTEMPTS
    ):
        delay_seconds = wait_seconds(
            launch_number - 1, report.refusal.all_decision_fields, seams.clock()
        )
        summary_logger.info(
            "%s %s %s: launch %d refused: %s; launching again in %.0f s",
            record.arm,
            task.task_id,
            trial_id,
            launch_number,
            report.failure_label,
            delay_seconds,
        )
        seams.sleep(delay_seconds)
        launch_number += 1
        launch_check()
        report = execute_suite_trial(plan, suite_arm, task, trial_id)
    return report


def _trial_log_fields(record: Arm, report: TrialReport) -> dict[str, object]:
    return {
        "kind": "trial",
        "arm": record.arm,
        "task_id": report.task_id,
        "trial_id": report.trial_id,
        "status": report.status,
        "failure": report.failure_label,
        "detail": report.failure_detail,
        **report.log_fields,
    }


def _run_every_trial(
    plan: SuiteRunPlan,
    all_scheduled: list[tuple[SuiteArm, Arm, Task, str]],
    inputs: _SuiteInputs,
    seams: SuiteSeams,
    launch_check: Callable[[], None],
) -> tuple[list[tuple[str, TrialReport]], _SuiteStop | None]:
    log_path = plan.run_directory / RUN_LOG_FILE_NAME
    all_reports: list[tuple[str, TrialReport]] = []
    for each_index, each_scheduled in enumerate(all_scheduled):
        _, record, task, trial_id = each_scheduled
        try:
            is_done = is_trial_done(plan.eval_root, inputs.all_keys, record, task.task_id, trial_id)
        except TrialItemBlocked as blocked:
            each_report = TrialReport(task.task_id, trial_id, FAILED_STATUS, blocked.label, blocked.detail)
        else:
            each_report = TrialReport(task.task_id, trial_id, SKIPPED_STATUS) if is_done else None
        if each_report is None:
            try:
                each_report = _execute_with_waits(
                    plan, each_scheduled, seams, launch_check
                )
            except GraderRunStop:
                raise
            except TrialRunFatal as drift:
                has_launched = isinstance(drift, SuiteDriftStop)
                stopped = TrialReport(
                    task.task_id,
                    trial_id,
                    FAILED_STATUS,
                    FAILURE_LAUNCH_INPUTS_CHANGED,
                    str(drift),
                    dict(drift.all_log_fields) if has_launched else {},
                )
                _append_log(log_path, _trial_log_fields(record, stopped))
                return all_reports, _SuiteStop(
                    record.arm,
                    stopped,
                    INVALID_INPUT_EXIT_CODE,
                    len(all_scheduled) - each_index - (1 if has_launched else 0),
                )
        _append_log(log_path, _trial_log_fields(record, each_report))
        is_refused = each_report.status == REFUSED_STATUS
        if not is_refused:
            all_reports.append((record.arm, each_report))
        stop_exit_code = _stop_exit_code(each_report)
        if stop_exit_code is not None:
            unlaunched = len(all_scheduled) - each_index - (0 if is_refused else 1)
            return all_reports, _SuiteStop(
                record.arm, each_report, stop_exit_code, unlaunched
            )
    return all_reports, None


def _log_summary(
    all_reports: list[tuple[str, TrialReport]],
    log_path: Path,
    run_stop: _SuiteStop | None,
) -> None:
    count_by_status = Counter(each_report.status for _, each_report in all_reports)
    summary_logger.info(
        "trials: %d written, %d skipped, %d failed",
        count_by_status[WRITTEN_STATUS],
        count_by_status[SKIPPED_STATUS],
        count_by_status[FAILED_STATUS],
    )
    for each_arm_name, each_report in all_reports:
        if each_report.status == FAILED_STATUS:
            summary_logger.info(
                "  missing %s %s %s: %s: %s",
                each_arm_name,
                each_report.task_id,
                each_report.trial_id,
                each_report.failure_label,
                each_report.failure_detail,
            )
    if run_stop is not None:
        summary_logger.info(
            "stopped at %s %s %s: %s: %s; %d scheduled trials not launched; exit %d",
            run_stop.arm_name,
            run_stop.report.task_id,
            run_stop.report.trial_id,
            run_stop.report.failure_label,
            run_stop.report.failure_detail,
            run_stop.unlaunched_count,
            run_stop.exit_code,
        )
    summary_logger.info("run log: %s", log_path)
    if count_by_status[WRITTEN_STATUS]:
        summary_logger.info(REBUILD_REMINDER)


def _pinned_context(
    request: SuiteRequest, setup: _SuiteSetup, account_digest: str, seams: SuiteSeams
) -> tuple[SuiteRunContext, _RunStart]:
    suite = setup.suite
    source_commit = (
        None if seams.source_check is None else seams.source_check(request.eval_root)
    )
    version_text = seams.version_probe(suite)
    if version_text is None:
        raise TrialRunFatal(f"{suite.cli} --version gave no answer")
    run_start = _RunStart(version_text, *_code_digests())
    all_registered = registered_suite_fields(
        request.eval_root, _suite_file(request, setup)
    )
    current_config = seams.pinned_user_config(suite, account_digest)
    if current_config is None:
        raise TrialRunFatal(f"cannot find the user configuration of account {account_digest} for {suite.cli}")
    pinned_config = str(all_registered.get(USER_CONFIG_DIGEST_KEY))
    if current_config != pinned_config:
        raise TrialRunFatal(
            f"the {suite.cli} user configuration of account {account_digest} is {current_config},"
            f" and the pre-registration pins {pinned_config}"
        )
    all_code_digests = (run_start.runner_digest, run_start.grader_digest)
    terms = _terms(
        request, account_digest, version_text, pinned_config, all_code_digests
    )
    all_frozen = suite_frozen_fields(
        request.eval_root, suite, setup.suite_path, setup.record_harness, terms
    )
    all_run_arm_names = [each.arm for each in setup.all_suite_arms]
    summary_logger.info(
        "pre-registration: %s",
        require_suite_preregistration(request.eval_root, all_frozen, all_run_arm_names),
    )
    require_no_stale_suite_trials(request.eval_root, setup.all_record_arms, all_frozen)
    context = SuiteRunContext(
        request.order_seed,
        account_digest or None,
        source_commit,
        run_start.runner_digest,
        run_start.grader_digest,
        str(all_frozen[SUITE_DIGEST_KEY]),
        version_text,
        pinned_config,
        is_brokered(suite),
    )
    return context, run_start


def _run_log_fields(setup: _SuiteSetup, context: SuiteRunContext) -> dict[str, object]:
    return {
        "kind": "run",
        "started": datetime.now(timezone.utc).isoformat(),
        "suite_harness": setup.suite.harness,
        "harness": setup.record_harness,
        "ladder_step": setup.suite.ladder_step,
        "arms": [each.arm for each in setup.all_record_arms],
        SUITE_DIGEST_KEY: context.suite_digest,
        CLI_VERSION_KEY: context.cli_version,
        "order_seed": context.order_seed,
    }


def _run_exit_code(
    all_reports: list[tuple[str, TrialReport]], run_stop: _SuiteStop | None
) -> int:
    if run_stop is not None:
        return run_stop.exit_code
    if any(
        each_report.failure_label == FAILURE_ACCOUNT_MISMATCH
        for _, each_report in all_reports
    ):
        return ACCOUNT_MISMATCH_EXIT_CODE
    is_complete = all(
        each_report.status != FAILED_STATUS for _, each_report in all_reports
    )
    return SUCCESS_EXIT_CODE if is_complete else MISSING_TRIALS_EXIT_CODE


def _run_locked(
    request: SuiteRequest, setup: _SuiteSetup, account_digest: str, seams: SuiteSeams
) -> int:
    context, run_start = _pinned_context(request, setup, account_digest, seams)
    inputs = _read_inputs(request, setup)
    plan = SuiteRunPlan(
        request.eval_root,
        setup.suite,
        setup.record_harness,
        inputs.fixture_directory,
        inputs.fixture_hash,
        inputs.production_paths,
        request.run_directory,
        context,
        seams.launcher_factory(setup.suite),
        seams.grader,
        seams.user_config_reader(setup.suite),
    )
    log_path = request.run_directory / RUN_LOG_FILE_NAME
    _append_log(log_path, _run_log_fields(setup, context))
    for each_record in setup.all_record_arms:
        for each_removed in remove_orphan_records(
            request.eval_root, each_record, inputs.all_keys
        ):
            summary_logger.info("removed orphan records file %s", each_removed)
    launch_check = partial(_require_unchanged, seams, setup.suite, run_start)
    all_scheduled = _scheduled(setup, inputs, request.order_seed)
    all_reports, run_stop = _run_every_trial(
        plan, all_scheduled, inputs, seams, launch_check
    )
    _log_summary(all_reports, log_path, run_stop)
    return _run_exit_code(all_reports, run_stop)


def run_suite(request: SuiteRequest, seams: SuiteSeams) -> int:
    """Run every missing trial of the named suite arms at one ladder step.

    Args:
        request: The suite, step, arms, task, seed, account, run directory and lock directory.
        seams: The launcher, grader, version probe, user configuration reader, checkout reader, sleep and clock.

    Returns:
        The exit code the module docstring lists.
    """
    try:
        setup = _setup(request)
        account_digest = _require_account(setup, request.account_digest)
        with held_run_locks(request.lock_directory, setup.all_record_arms):
            return _run_locked(request, setup, account_digest, seams)
    except GraderRunStop as stop:
        summary_logger.error("stopped: %s", stop)
        return RUNNER_GRADER_STOP_EXIT_CODE
    except (SuiteRunFatal, TrialRunFatal, SyntaxError) as error:
        summary_logger.error("refused: %s", error)
        return INVALID_INPUT_EXIT_CODE
    except OSError as error:
        summary_logger.error(
            "fatal: %s: %s",
            error.filename or request.eval_root,
            error.strerror or error,
        )
        return FILESYSTEM_FATAL_EXIT_CODE
