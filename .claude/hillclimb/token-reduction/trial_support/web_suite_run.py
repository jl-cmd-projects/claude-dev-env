"""Pre-register, dry-run and import the trials of the Claude web suite from saved events pages.

::

    python run_trials.py --suite claude-web --ladder-step 1 --account-digest D --write-preregistration
    python run_trials.py --suite claude-web --ladder-step 1 [--arm all-off] [--task-id ID] [--seed N] --dry-run
    python run_trials.py --suite claude-web --ladder-step 1 --account-digest D --arm baseline
                         --task-id resolve-retry-budget --capture C:/captures/one.json

A web driver runs each trial as one chat and saves its events page. The
import turns one saved page into one trial of the named arm and task: the
first trial id, ``t1`` to ``tN``, the arm and task do not hold yet. It checks
the page (``trial_support.web_capture``), requires the task's prompt in the
chat's one prompt, grades the result event's final message, and commits the
manifest row, records and provenance line together. The records live under
the record harness ``claude-web`` and the ladder arm name ``<arm>-s<step>``.
The dry run prints every planned trial in the seeded interleaved order, so a
driver can follow it.

Every command refuses an arm whose ``run_approved`` is false, and a fixture
whose archive digest does not start with the suite's
``fixture_archive_sha256_prefix``. The import's exit codes::

    0  written              1  blocked: served model or effort, input totals, terminal subtype,
                               grader error; nothing written
    2  refused: suite, step, arm, task, account, pre-registration difference, a page that is
       not one complete single-prompt chat, a session imported before, a prompt that is not
       the task's, or an arm and task that hold every trial
    3  a filesystem error   4  an account mismatch      9  the grader could not vouch for a grade
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from extract_usage import UsageExtractionRunFatal
from harness_extractors.config.claude_web_constants import CLAUDE_WEB_HARNESS
from harness_suites.config.constants import (
    CLAUDE_WEB_SUITE_PATH,
    CLAUDE_WEB_TASKS_PATH,
    FIXTURE_ARCHIVE_SHA256_PREFIX_LENGTH,
)
from harness_suites.config.constants import EVAL_ROOT as SUITE_EVAL_ROOT
from harness_suites.fixture_archive import fixture_archive_sha256
from harness_suites.suite import SuiteRunFatal
from harness_suites.web_suite import (
    ClaudeWebSuite,
    WebSuiteArm,
    load_answer_tasks,
    load_web_suite,
)
from token_table_support.config.constants import (
    PROVENANCE_DIRECTORY_NAME,
    PROVENANCE_SUFFIX,
    TEXT_ENCODING,
)
from trial_support.config.constants import (
    ACCOUNT_MISMATCH_EXIT_CODE,
    DIRECT_ACCOUNT_KEY,
    FAIL_OUTCOME,
    FAILURE_ACCOUNT_MISMATCH,
    FAILURE_COMMIT,
    FILESYSTEM_FATAL_EXIT_CODE,
    FIXTURE_DIRECTORY_NAME,
    INVALID_INPUT_EXIT_CODE,
    MAX_TURNS_SUBTYPE,
    MISSING_TRIALS_EXIT_CODE,
    PLANNED_BLOCKED,
    PLANNED_RUN,
    PLANNED_SKIP,
    REBUILD_REMINDER,
    RUNNER_GRADER_STOP_EXIT_CODE,
    SUCCESS_EXIT_CODE,
    TASKS_FILE_NAME,
    TRIAL_ID_PREFIX,
    UTC_SECONDS_FORMAT,
)
from trial_support.config.run_guard_constants import (
    ACCOUNT_DIGEST_KEY,
    DIFFERENCE_SEPARATOR,
    GRADER_DIGEST_KEY,
    HARNESS_KEY,
    ORDER_SEED_KEY,
    RUN_ARMS_KEY,
    RUNNER_DIGEST_KEY,
    SOURCE_COMMIT_KEY,
    TRIALS_PER_TASK_KEY,
)
from trial_support.config.suite_run_constants import (
    LADDER_STEP_KEY,
    SUITE_DIGEST_KEY,
    SUITE_HARNESS_KEY,
    SUITE_PATH_KEY,
)
from trial_support.config.web_capture_constants import (
    CAPTURED_LABEL,
    FAILURE_ARCHIVE_DRIFT,
    FAILURE_ARM_NOT_APPROVED,
    FAILURE_CAPTURE_UNUSABLE,
    FAILURE_PROMPT_MISMATCH,
    FAILURE_SESSION_REPEATED,
    SESSION_DIGEST_KEY,
    WEB_TASKS_SHA256_KEY,
)
from trial_support.definitions import (
    Arm,
    Task,
    TrialItemBlocked,
    TrialRunFatal,
    load_production_paths,
)
from trial_support.fixture_tree import (
    copy_fixture,
    fixture_tree_hash,
    guard_fixture_hash,
    remove_workspace,
    store_fixture_hash,
)
from trial_support.manifest import (
    TrialKey,
    commit_trial,
    is_trial_done,
    manifest_keys,
    manifest_row,
)
from trial_support.order import interleaved_order
from trial_support.preflight import (
    held_run_locks,
    remove_orphan_records,
    require_manifest_framing,
)
from trial_support.preregistration import decision_digest, decision_rule_paths
from trial_support.provenance import (
    established_account_digests,
    grader_digest,
    require_expected_account,
)
from trial_support.suite_preregistration import (
    log_lines,
    registered_suite_fields,
    require_no_stale_suite_trials,
    require_suite_preregistration,
    suite_comparison_path,
    suite_differences,
    suite_digest,
    suite_runner_digest,
    write_suite_preregistration,
)
from trial_support.suite_run import (
    SuiteSeams,
    prompt_metadata,
    suite_model_family,
    summary_logger,
)
from trial_support.suite_trial import graded_outcome, ladder_arm_name
from trial_support.trial import GraderRunStop
from trial_support.web_capture import CaptureRunFatal, WebCapture, read_web_capture


@dataclass(frozen=True)
class WebRequest:
    eval_root: Path
    ladder_step: int
    all_arm_names: tuple[str, ...]
    task_id: str | None
    order_seed: int
    account_digest: str | None
    capture_path: Path | None
    lock_directory: Path


@dataclass(frozen=True)
class _WebSetup:
    suite: ClaudeWebSuite
    suite_path: Path
    web_tasks_path: Path
    all_arms: list[WebSuiteArm]
    all_tasks: list[Task]


def _web_record_arm(suite: ClaudeWebSuite, suite_arm: WebSuiteArm) -> Arm:
    """Return the arm a Claude web suite arm's records, manifest rows, run log and lock are kept under.

    Args:
        suite: The suite at its ladder step.
        suite_arm: The suite arm.

    Returns:
        An ``Arm`` with harness ``claude-web``, the ladder arm name, and the step's model and effort.
    """
    return Arm(
        harness=CLAUDE_WEB_HARNESS,
        arm=ladder_arm_name(suite_arm.arm, suite.ladder_step),
        model=suite.model,
        reasoning_effort=suite.reasoning_effort,
        extra_cli_arguments=(),
        prompt_prefix="",
        setting_sources=None,
        max_turns=suite.max_turns,
    )


def _selected_arms(
    suite: ClaudeWebSuite, all_arm_names: tuple[str, ...]
) -> list[WebSuiteArm]:
    if len(set(all_arm_names)) != len(all_arm_names):
        raise TrialRunFatal("--arm names one arm twice")
    all_arms = [suite.arm_named(each_name) for each_name in all_arm_names] or [
        each_arm for each_arm in suite.arms if each_arm.is_run_approved
    ]
    all_waiting = [
        each_arm.arm for each_arm in all_arms if not each_arm.is_run_approved
    ]
    if all_waiting:
        raise TrialRunFatal(
            f"{FAILURE_ARM_NOT_APPROVED}: {all_waiting} wait for the user's approval of their trials"
        )
    return all_arms


def _setup(request: WebRequest) -> _WebSetup:
    suite_path = request.eval_root / CLAUDE_WEB_SUITE_PATH.relative_to(SUITE_EVAL_ROOT)
    web_tasks_path = request.eval_root / CLAUDE_WEB_TASKS_PATH.relative_to(
        SUITE_EVAL_ROOT
    )
    tasks_path = request.eval_root / TASKS_FILE_NAME
    suite = load_web_suite(suite_path, request.ladder_step, tasks_path, web_tasks_path)
    if request.task_id is not None and request.task_id not in suite.task_ids:
        raise TrialRunFatal(
            f"task {request.task_id!r} is not in the {CLAUDE_WEB_HARNESS} suite"
        )
    task_by_id = load_answer_tasks(tasks_path, web_tasks_path)
    all_tasks = [
        task_by_id[each_id]
        for each_id in suite.task_ids
        if request.task_id in (None, each_id)
    ]
    all_arms = _selected_arms(suite, request.all_arm_names)
    archive_digest = fixture_archive_sha256(request.eval_root / FIXTURE_DIRECTORY_NAME)
    if not archive_digest.startswith(suite.fixture_archive_sha256_prefix):
        raise TrialRunFatal(
            f"{FAILURE_ARCHIVE_DRIFT}: the fixture archive digest {archive_digest[:FIXTURE_ARCHIVE_SHA256_PREFIX_LENGTH]} does not start with"
            f" the suite's {suite.fixture_archive_sha256_prefix}"
        )
    return _WebSetup(suite, suite_path, web_tasks_path, all_arms, all_tasks)


def _require_account(account_digest: str | None) -> str:
    if account_digest is None:
        raise TrialRunFatal(
            f"{CLAUDE_WEB_HARNESS} runs on one declared account; pass --account-digest"
        )
    return account_digest


def _web_frozen_fields(
    eval_root: Path, setup: _WebSetup, account_digest: str, order_seed: int
) -> dict[str, object]:
    """Return every field of the Claude web pre-registration an import must match.

    Args:
        eval_root: The eval root.
        setup: The suite, its file and its web tasks file.
        account_digest: The declared account.
        order_seed: The seed of the order the dry run prints.

    Returns:
        The fields, without ``written_from_commit``.

    Raises:
        OSError: A frozen input cannot be read.
    """
    suite = setup.suite
    return {
        ACCOUNT_DIGEST_KEY: account_digest,
        "decision_digest": decision_digest(),
        "decision_rule_paths": decision_rule_paths(),
        "fixture_sha256": fixture_tree_hash(eval_root / FIXTURE_DIRECTORY_NAME),
        GRADER_DIGEST_KEY: grader_digest(),
        HARNESS_KEY: CLAUDE_WEB_HARNESS,
        LADDER_STEP_KEY: suite.ladder_step,
        ORDER_SEED_KEY: order_seed,
        RUN_ARMS_KEY: sorted(each_arm.arm for each_arm in suite.arms),
        RUNNER_DIGEST_KEY: suite_runner_digest(),
        SUITE_DIGEST_KEY: suite_digest(setup.suite_path),
        SUITE_HARNESS_KEY: CLAUDE_WEB_HARNESS,
        SUITE_PATH_KEY: setup.suite_path.relative_to(eval_root).as_posix(),
        "tasks_sha256": hashlib.sha256(
            (eval_root / TASKS_FILE_NAME).read_bytes()
        ).hexdigest(),
        TRIALS_PER_TASK_KEY: suite.trials_per_task_per_arm,
        WEB_TASKS_SHA256_KEY: hashlib.sha256(
            setup.web_tasks_path.read_bytes()
        ).hexdigest(),
    }


def _exit_code(action: Callable[[], int], eval_root: Path) -> int:
    try:
        return action()
    except GraderRunStop as stop:
        summary_logger.error("stopped: %s", stop)
        return RUNNER_GRADER_STOP_EXIT_CODE
    except TrialItemBlocked as blocked:
        summary_logger.error("blocked: %s; nothing written", blocked)
        if blocked.label == FAILURE_ACCOUNT_MISMATCH:
            return ACCOUNT_MISMATCH_EXIT_CODE
        return MISSING_TRIALS_EXIT_CODE
    except (SuiteRunFatal, TrialRunFatal) as error:
        summary_logger.error("refused: %s", error)
        return INVALID_INPUT_EXIT_CODE
    except OSError as error:
        summary_logger.error(
            "fatal: %s: %s", error.filename or eval_root, error.strerror or error
        )
        return FILESYSTEM_FATAL_EXIT_CODE


def _write_preregistration(request: WebRequest, seams: SuiteSeams) -> int:
    setup = _setup(replace(request, all_arm_names=(), task_id=None))
    account_digest = _require_account(request.account_digest)
    source_commit = (
        None if seams.source_check is None else seams.source_check(request.eval_root)
    )
    all_step_arms = [
        _web_record_arm(setup.suite, each_arm) for each_arm in setup.suite.arms
    ]
    with held_run_locks(request.lock_directory, all_step_arms):
        all_frozen = _web_frozen_fields(
            request.eval_root, setup, account_digest, request.order_seed
        )
        file_path = write_suite_preregistration(
            request.eval_root, all_frozen, all_step_arms, source_commit
        )
    summary_logger.info(
        "pre-registration: wrote %s",
        file_path.relative_to(request.eval_root).as_posix(),
    )
    for each_line in file_path.read_bytes().decode(TEXT_ENCODING).splitlines():
        summary_logger.info("%s", each_line)
    return SUCCESS_EXIT_CODE


def write_web_preregistration_file(request: WebRequest, seams: SuiteSeams) -> int:
    """Write the Claude web pre-registration from a clean checkout and print it.

    Args:
        request: The step, seed and declared account to pin.
        seams: The checkout reader; nothing else is called.

    Returns:
        0 when written; 2 when an input is refused or a trial the file would count exists; 3 on a filesystem error.
    """
    return _exit_code(lambda: _write_preregistration(request, seams), request.eval_root)


def _planned_status(
    eval_root: Path, all_keys: set[TrialKey], record: Arm, task: Task, trial_id: str
) -> str:
    try:
        is_done = is_trial_done(eval_root, all_keys, record, task.task_id, trial_id)
    except TrialItemBlocked as blocked:
        return f"{PLANNED_BLOCKED} ({blocked.label})"
    return PLANNED_SKIP if is_done else PLANNED_RUN


def _log_preregistration_status(request: WebRequest, setup: _WebSetup) -> None:
    try:
        all_registered = registered_suite_fields(
            request.eval_root,
            suite_comparison_path(
                request.eval_root,
                CLAUDE_WEB_HARNESS,
                setup.suite.ladder_step,
                [each_arm.arm for each_arm in setup.suite.arms],
            ),
        )
    except TrialRunFatal as error:
        summary_logger.info("pre-registration: %s; an import refuses", error)
        return
    account_digest = request.account_digest or str(
        all_registered.get(ACCOUNT_DIGEST_KEY)
    )
    all_frozen = _web_frozen_fields(
        request.eval_root, setup, account_digest, request.order_seed
    )
    all_differences = suite_differences(
        all_registered, all_frozen, [each_arm.arm for each_arm in setup.all_arms]
    )
    if all_differences:
        raise TrialRunFatal(
            f"the run differs from the pre-registration: {DIFFERENCE_SEPARATOR.join(all_differences)}"
        )
    summary_logger.info("pre-registration: matches")


def _dry_run(request: WebRequest) -> int:
    setup = _setup(request)
    suite = setup.suite
    summary_logger.info(
        "dry run: suite %s (records %s), step %d, model %s, effort %s, family %s, %d arms x %d tasks x %d trials",
        CLAUDE_WEB_HARNESS,
        CLAUDE_WEB_HARNESS,
        suite.ladder_step,
        suite.model,
        suite.reasoning_effort,
        suite_model_family(suite.model),
        len(setup.all_arms),
        len(setup.all_tasks),
        suite.trials_per_task_per_arm,
    )
    _log_preregistration_status(request, setup)
    require_manifest_framing(request.eval_root)
    all_keys = manifest_keys(request.eval_root)
    record_by_name = {
        each_arm.arm: _web_record_arm(suite, each_arm) for each_arm in setup.all_arms
    }
    for each_name, each_task, each_trial in interleaved_order(
        setup.all_tasks,
        list(record_by_name),
        suite.trials_per_task_per_arm,
        request.order_seed,
    ):
        record = record_by_name[each_name]
        status = _planned_status(
            request.eval_root, all_keys, record, each_task, each_trial
        )
        summary_logger.info(
            "plan: %s %s %s %s", record.arm, each_task.task_id, each_trial, status
        )
        summary_logger.info("prompt: %s", prompt_metadata("", each_task.prompt))
    return SUCCESS_EXIT_CODE


def dry_run_web_suite(request: WebRequest) -> int:
    """Print the Claude web plan in the order a driver follows, without reading a page or writing anything.

    Args:
        request: The step, arms, task, seed and account of the run.

    Returns:
        0 when the plan reads; 2 when an input is refused or differs from the pre-registration; 3 on a filesystem error.
    """
    return _exit_code(lambda: _dry_run(request), request.eval_root)


def _require_new_session(eval_root: Path, session_digest: str) -> None:
    log_directory = eval_root / PROVENANCE_DIRECTORY_NAME / CLAUDE_WEB_HARNESS
    all_logs = (
        sorted(log_directory.glob(f"*{PROVENANCE_SUFFIX}"))
        if log_directory.is_dir()
        else []
    )
    all_matches = [
        f"{each_line.get('task_id')} {each_line.get('trial_id')} of {each_log.stem}"
        for each_log in all_logs
        for each_line in log_lines(each_log)
        if each_line.get(SESSION_DIGEST_KEY) == session_digest
    ]
    if all_matches:
        raise CaptureRunFatal(
            FAILURE_SESSION_REPEATED, f"{all_matches[0]} came from this chat"
        )


def _next_trial_id(
    eval_root: Path, all_keys: set[TrialKey], record: Arm, task: Task, trial_count: int
) -> str:
    for each_number in range(1, trial_count + 1):
        trial_id = f"{TRIAL_ID_PREFIX}{each_number}"
        if not is_trial_done(eval_root, all_keys, record, task.task_id, trial_id):
            return trial_id
    raise TrialRunFatal(
        f"{record.arm} {task.task_id} already holds its {trial_count} trials"
    )


def _read_capture(capture_path: Path, suite: ClaudeWebSuite, task: Task) -> WebCapture:
    try:
        capture_text = capture_path.read_bytes().decode(TEXT_ENCODING)
    except UnicodeDecodeError as error:
        raise CaptureRunFatal(
            FAILURE_CAPTURE_UNUSABLE, f"{capture_path.name}: {error}"
        ) from error
    capture = read_web_capture(capture_text, suite)
    if task.prompt not in capture.prompt_text:
        raise CaptureRunFatal(
            FAILURE_PROMPT_MISMATCH,
            f"the chat's prompt does not hold the prompt of task {task.task_id}",
        )
    return capture


def _grade(
    setup: _WebSetup,
    task: Task,
    capture: WebCapture,
    seams: SuiteSeams,
    eval_root: Path,
) -> str:
    if capture.reduction.terminal_subtype == MAX_TURNS_SUBTYPE:
        return FAIL_OUTCOME
    fixture_directory = eval_root / FIXTURE_DIRECTORY_NAME
    workspace = copy_fixture(fixture_directory)
    try:
        return graded_outcome(
            seams.grader,
            task,
            capture.reduction.final_message_text,
            workspace,
            fixture_directory,
            load_production_paths(eval_root / TASKS_FILE_NAME),
        )
    finally:
        remove_workspace(workspace)


@dataclass(frozen=True)
class _ImportedTrial:
    task: Task
    trial_id: str
    capture: WebCapture
    account_digest: str
    all_frozen: dict[str, object]
    source_commit: str | None


def _web_provenance_fields(
    setup: _WebSetup, trial: _ImportedTrial, imported_utc: str
) -> dict[str, object]:
    """Return one imported Claude web trial's provenance line in its committed key order.

    Args:
        setup: The suite at its ladder step.
        trial: The trial's task, id, page, account, frozen fields and checkout commit.
        imported_utc: When the import ran, in UTC seconds.

    Returns:
        The sanitized fields: no path, session id, account name or host name.
    """
    reduction = trial.capture.reduction
    return {
        "task_id": trial.task.task_id,
        "trial_id": trial.trial_id,
        "imported_utc": imported_utc,
        "label": CAPTURED_LABEL,
        "terminal_subtype": reduction.terminal_subtype,
        "num_turns": reduction.num_turns,
        "prompt_count": trial.capture.prompt_count,
        "event_count": trial.capture.event_count,
        "request_count": reduction.request_count,
        "first_request_context_length": reduction.first_context_length,
        "effort_levels": list(trial.capture.all_reasoning_efforts),
        SESSION_DIGEST_KEY: trial.capture.session_digest,
        SUITE_HARNESS_KEY: CLAUDE_WEB_HARNESS,
        SUITE_DIGEST_KEY: trial.all_frozen[SUITE_DIGEST_KEY],
        "ladder_step": setup.suite.ladder_step,
        ORDER_SEED_KEY: trial.all_frozen[ORDER_SEED_KEY],
        ACCOUNT_DIGEST_KEY: trial.account_digest,
        GRADER_DIGEST_KEY: trial.all_frozen[GRADER_DIGEST_KEY],
        RUNNER_DIGEST_KEY: trial.all_frozen[RUNNER_DIGEST_KEY],
        "broker_digest": DIRECT_ACCOUNT_KEY,
        **(
            {SOURCE_COMMIT_KEY: trial.source_commit}
            if trial.source_commit is not None
            else {}
        ),
    }


def _pinned_trial(
    request: WebRequest, setup: _WebSetup, record: Arm, seams: SuiteSeams
) -> _ImportedTrial:
    account_digest = _require_account(request.account_digest)
    source_commit = (
        None if seams.source_check is None else seams.source_check(request.eval_root)
    )
    all_frozen = _web_frozen_fields(
        request.eval_root, setup, account_digest, request.order_seed
    )
    summary_logger.info(
        "pre-registration: %s",
        require_suite_preregistration(
            request.eval_root, all_frozen, [setup.all_arms[0].arm]
        ),
    )
    require_no_stale_suite_trials(request.eval_root, [record], all_frozen)
    task = setup.all_tasks[0]
    capture = _read_capture(_capture_path(request), setup.suite, task)
    _require_new_session(request.eval_root, capture.session_digest)
    require_manifest_framing(request.eval_root)
    all_keys = manifest_keys(request.eval_root)
    guard_fixture_hash(
        request.eval_root,
        CLAUDE_WEB_HARNESS,
        str(all_frozen["fixture_sha256"]),
        any(each_key[0] == CLAUDE_WEB_HARNESS for each_key in all_keys),
    )
    for each_removed in remove_orphan_records(request.eval_root, record, all_keys):
        summary_logger.info("removed orphan records file %s", each_removed)
    trial_id = _next_trial_id(
        request.eval_root, all_keys, record, task, setup.suite.trials_per_task_per_arm
    )
    all_established = established_account_digests(
        request.eval_root, record, task.task_id, trial_id
    )
    require_expected_account(account_digest, account_digest, all_established)
    return _ImportedTrial(
        task, trial_id, capture, account_digest, all_frozen, source_commit
    )


def _capture_path(request: WebRequest) -> Path:
    if request.capture_path is None:
        raise TrialRunFatal("an import needs --capture")
    return request.capture_path


def _import_locked(
    request: WebRequest, setup: _WebSetup, record: Arm, seams: SuiteSeams
) -> int:
    trial = _pinned_trial(request, setup, record, seams)
    outcome = _grade(setup, trial.task, trial.capture, seams, request.eval_root)
    if grader_digest() != trial.all_frozen[GRADER_DIGEST_KEY]:
        raise GraderRunStop(
            "grader-integrity: the grader code on disk changed during the import"
        )
    try:
        store_fixture_hash(
            request.eval_root,
            CLAUDE_WEB_HARNESS,
            str(trial.all_frozen["fixture_sha256"]),
        )
    except TrialRunFatal as error:
        raise TrialItemBlocked(FAILURE_COMMIT, str(error)) from error
    commit_trial(
        request.eval_root,
        manifest_row(
            record,
            trial.task.task_id,
            trial.trial_id,
            outcome,
            trial.capture.reduction.has_final_generated_counts,
        ),
        trial.capture.reduction.records_text,
        _web_provenance_fields(
            setup, trial, seams.clock().strftime(UTC_SECONDS_FORMAT)
        ),
    )
    summary_logger.info(
        "written: %s %s %s %s", record.arm, trial.task.task_id, trial.trial_id, outcome
    )
    summary_logger.info(REBUILD_REMINDER)
    return SUCCESS_EXIT_CODE


def _import(request: WebRequest, seams: SuiteSeams) -> int:
    if len(request.all_arm_names) != 1 or request.task_id is None:
        raise TrialRunFatal("an import names one --arm and one --task-id")
    setup = _setup(request)
    record = _web_record_arm(setup.suite, setup.all_arms[0])
    with held_run_locks(request.lock_directory, [record]):
        return _import_locked(request, setup, record, seams)


def import_web_capture(request: WebRequest, seams: SuiteSeams) -> int:
    """Import one saved events page as the next trial of one arm and task.

    Args:
        request: The step, arm, task, seed, declared account, page and lock directory.
        seams: The grader, the checkout reader and the clock; nothing else is called.

    Returns:
        The exit code the module docstring lists.
    """
    try:
        return _exit_code(lambda: _import(request, seams), request.eval_root)
    except UsageExtractionRunFatal as error:
        summary_logger.error("refused: %s: %s", FAILURE_CAPTURE_UNUSABLE, error)
        return INVALID_INPUT_EXIT_CODE
