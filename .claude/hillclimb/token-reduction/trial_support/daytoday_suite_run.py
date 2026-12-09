"""Dry-run, pre-register, run and pilot the ``claude-daytoday`` suite: brokered ``claude -p`` sessions shaped like day-to-day work.

::

    python run_trials.py --suite claude-daytoday --ladder-step 1 [--account-digest D] [--arm A] [--task-id ID] --dry-run
    python run_trials.py --suite claude-daytoday --ladder-step 1 --account-digest D --write-preregistration
    python run_trials.py --suite claude-daytoday --ladder-step 1 --account-digest D [--arm A ...] [--task-id ID]
    python run_trials.py --suite claude-daytoday --ladder-step 1 [--account-digest D] [--arm A] [--task-id ID]
                         --pilot-out <folder outside the repository> [--pilot-trials N]

The suite (``harness_suites/claude_daytoday.json``), its tasks
(``harness_suites/claude_daytoday_tasks.json``) and its fixture
(``harness_suites/daytoday_fixture/``, built on demand and held to
``DAYTODAY_FIXTURE_TREE_SHA256``) sit outside the grader's inputs. Each trial::

    copy the daytoday fixture -> hash the copy        differs: fixture-drift, nothing written
    harness_launchers.claude_daytoday                 the broker runs claude -p in the copy; the arm's
                                                      agent files go into <workspace>/.claude/agents/
                                                      and its overlay files into <workspace>/.claude/
    settings delta that fails to apply                the account home's settings.json changed: the
                                                      run stops, exit 2, and this trial writes nothing
    no exit (wall timeout)                            timeout, nothing written
    broker exit with claude never started             a waitable refusal waits and launches again, up
                                                      to METER_PREFLIGHT_READ_ATTEMPTS launches; any
                                                      other one stops the run with its runner exit
    broker report's attempt account                   another account than --account-digest or the
                                                      arm's committed trials: account-mismatch
    Claude config digest of the trial's account home  differs from the pinned digest: the run stops,
                                                      exit 2, and this trial writes nothing
    stdout, main transcript, subagent transcripts     harness_extractors.claude_daytoday_usage; its
                                                      failure code blocks the trial
    edit scope                                        the launcher's agent and overlay files are left
                                                      out of the workspace checks; an edit
                                                      target inside the trial's scratch folder or the
                                                      session scratchpad is allowed; otherwise as for
                                                      a Claude Code trial
    grade.grade_trial on the final message            error_max_turns or an edit out of scope: fail
    manifest.commit_trial                             harness claude-daytoday, arm <arm>-s<step>

Before the first launch, a run, a pilot, a pre-registration and a dry run
fingerprint this process's interpreter with the grader's own
``library_fingerprints``, ``site_fingerprints`` and
``interpreter_fingerprints``. The runner grades in its own process, so an
interpreter file this account cannot read would stop the run at the first
edit task. The command refuses with exit 2 instead and names the file. A
dry run prints the check's result.

The pinned ``user_config_digest`` is ``claude_user_config``'s digest of the
account home with the opt-in file the trial's child reads. The launcher sets
``CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE`` on the broker and the child to a
per-trial file reading ``{"enabled": false}``, so the user's own opt-in file
never reaches a trial. The pre-registration, the run start and every trial
read the digest with that variable naming a file of those same bytes, so the
digest pins what the child loads, and turning the user's attended opt-in on or
off does not move it.

The pre-registration ``preregistration/claude-daytoday/s<step>-<8 hex>.json``
pins the suite, tasks, fixture, agent-file (agent and overlay files) and
settings-delta digests, the runner, grader and decision digests, the seed, the
trial count, the arms, ``claude --version``, the account and the user
configuration digest. The writer reads the user configuration twice, at least
``USER_CONFIG_SETTLE_SECONDS`` apart, and refuses when the two reads differ,
when an arm's settings delta does not apply to the account home's
``settings.json``, or once any trial of a suite arm exists.

Every trial's manifest row sets ``output_tokens_final`` false. A day-to-day
session's transcripts hold streaming snapshots, so a generated count can
fall short of the billed one. One value for every row keeps each arm uniform
and every pair of arms comparable. The run log line keeps the trial's own
``generated_totals_agree``. Every committed line names its session by
``session_digest`` only: no session id, account name or path.

``--pilot-out`` runs the named arms and tasks, ``--pilot-trials`` trials each,
without a pre-registration, and writes only under that folder, which must
sit outside the repository::

    <pilot>/run_log.jsonl                                  one line per trial
    <pilot>/<arm>-s<step>/<task>/<trial>/stream.jsonl      the stdout copy
    <pilot>/<arm>-s<step>/<task>/<trial>/records.jsonl     the extraction records
    <pilot>/<arm>-s<step>/<task>/<trial>/summary.json      the extraction summary
    <pilot>/<arm>-s<step>/<task>/<trial>/grade.json        the outcome; a trial that has it is skipped
    <pilot>/<arm>-s<step>/<task>/<trial>/transcripts/      main.jsonl and subagents/agent-*.jsonl

``daytoday_profile.py`` reads a pilot folder. The exit codes keep the
runner's contract::

    0  every trial present          1  a trial missing
    2  refused input or drift       3  a filesystem error
    4  an account mismatch          5 to 8  a broker stop     9  a grader stop
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import platform
import shutil
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from functools import partial
from pathlib import Path

from extract_usage import UsageExtractionRunFatal, UsageRecord, render_records
from grade_support.clean_room import (
    InterpreterTree,
    LoadedLibrary,
    changes_outside_production,
    interpreter_fingerprints,
    interpreter_tree,
    library_fingerprints,
    loaded_library,
    site_directories,
    site_fingerprints,
)
from grade_support.edit_scope import (
    edit_scope,
    native_spelling,
    recorded_edit_paths,
    session_paths,
)
from harness_extractors.claude_daytoday_usage import (
    ClaudeDaytodayUsageRunFatal,
    compaction_count,
    extract_claude_daytoday_usage,
    main_transcript_path,
    subagent_transcript_paths,
    thread_input_tokens,
    unlogged_input_tokens_by_model,
)
from harness_extractors.config.claude_daytoday_constants import SIDECHAIN_KEY
from harness_extractors.telemetry_lines import HarnessExtraction
from harness_launchers.claude_daytoday import (
    DaytodayLaunch,
    DaytodayLaunchError,
    DaytodayLaunchRequest,
    DaytodayUserSettingsError,
    arm_settings,
    daytoday_dry_run_text,
    launch_daytoday_trial,
    trial_files,
)
from harness_launchers.config.claude_daytoday_constants import (
    CLAUDE_BROKER_PRODUCT,
    UNATTENDED_OPT_IN_OFF_TEXT,
)
from harness_suites.config.daytoday_suite_constants import (
    DAYTODAY_HARNESS,
    UNATTENDED_OPT_IN_FILE_VARIABLE,
)
from harness_suites.config.daytoday_tasks_constants import (
    DAYTODAY_FIXTURE_TREE_SHA256,
    KIND_FIELD,
    PROMPT_FIELD,
    TASK_ID_FIELD,
)
from harness_suites.daytoday_suite import (
    DaytodayArm,
    DaytodaySuite,
    load_daytoday_suite,
)
from harness_suites.daytoday_tasks import (
    DaytodayTaskSet,
    daytoday_fixture_root,
    load_daytoday_tasks,
)
from harness_suites.fields import SuiteRunFatal
from token_table_support.config.constants import (
    LINE_TERMINATOR,
    MODEL_USAGE_RECORD_PREFIX,
    TEXT_ENCODING,
)
from trial_support.broker_refusal import (
    BrokerRefusal,
    classify_broker_exit,
    wait_seconds,
)
from trial_support.claude_user_config import (
    claude_config_digest,
    live_claude_config_digest,
    managed_claude_home,
)
from trial_support.config.constants import (
    ACCOUNT_MISMATCH_EXIT_CODE,
    ASSISTANT_EVENT_TYPE,
    DRY_RUN_RUN_DIRECTORY,
    DRY_RUN_WORKSPACE,
    EDIT_TASK_KIND,
    EVENT_TYPE_KEY,
    FAIL_OUTCOME,
    FAILED_STATUS,
    FAILURE_ACCOUNT_MISMATCH,
    FAILURE_BROKER_ACCOUNT,
    FAILURE_COMMIT,
    FAILURE_FIXTURE_DRIFT,
    FAILURE_GRADER,
    FAILURE_LAUNCH,
    FAILURE_TIMEOUT,
    FAILURE_UNUSABLE_STREAM,
    FILESYSTEM_FATAL_EXIT_CODE,
    INVALID_INPUT_EXIT_CODE,
    MAX_TURNS_SUBTYPE,
    METER_PREFLIGHT_READ_ATTEMPTS,
    MISSING_TRIALS_EXIT_CODE,
    PACKAGE_ROOT,
    PARENT_TOOL_USE_KEY,
    PLANNED_BLOCKED,
    PLANNED_RUN,
    PLANNED_SKIP,
    REBUILD_REMINDER,
    REFUSED_STATUS,
    RUN_LOG_FILE_NAME,
    RUNNER_GRADER_STOP_EXIT_CODE,
    SKIPPED_STATUS,
    SUCCESS_EXIT_CODE,
    TERMINAL_EVENT_TYPE,
    UTC_SECONDS_FORMAT,
    WALL_SECONDS_DIGITS,
    WRITTEN_STATUS,
)
from trial_support.config.daytoday_suite_run_constants import (
    AGENT_FILES_DIGEST_KEY,
    ALL_CLAUDE_VERSION_WORDS,
    ARM_KEY,
    ATTEMPT_SUFFIX_TEMPLATE,
    BROKER_SCRIPT_CHECKOUT_DEPTH,
    CACHE_WRITE_KEY,
    COMPACTION_COUNT_KEY,
    CUMULATIVE_INPUT_KEY,
    DAYTODAY_AGENTS_RELATIVE_PATH,
    DAYTODAY_ARMS_RELATIVE_PATH,
    DAYTODAY_OUTPUT_TOKENS_FINAL,
    DAYTODAY_SUITE_RELATIVE_PATH,
    DAYTODAY_TASKS_RELATIVE_PATH,
    DEFAULT_PILOT_TRIAL_COUNT,
    DRY_RUN_WORKER_COUNT,
    FAILURE_TRANSCRIPT_INCOMPLETE,
    FIXTURE_SHA256_KEY,
    GENERATED_TOTALS_AGREE_KEY,
    GRADER_INTERPRETER_READABLE_TEMPLATE,
    GRADER_INTERPRETER_REFUSAL_TEMPLATE,
    KIND_KEY,
    MAIN_THREAD_INPUT_KEY,
    OPT_IN_PROBE_PREFIX,
    OUTCOME_KEY,
    PILOT_GRADE_FILE_NAME,
    PILOT_MAIN_TRANSCRIPT_FILE_NAME,
    PILOT_RECORDS_FILE_NAME,
    PILOT_RUN_LOG_FILE_NAME,
    PILOT_STREAM_FILE_NAME,
    PILOT_SUBAGENTS_DIRECTORY_NAME,
    PILOT_SUMMARY_FILE_NAME,
    PILOT_TRANSCRIPTS_DIRECTORY_NAME,
    REPOSITORY_MARKER_NAME,
    REQUEST_COUNT_KEY,
    SCRATCH_DIRECTORY_NAME,
    SESSION_DIGEST_KEY,
    SESSION_DIGEST_LENGTH,
    SETTINGS_DELTA_DIGEST_KEY,
    SHORT_DIGEST_LENGTH,
    STATUS_KEY,
    SUBAGENT_INPUT_KEY,
    TASK_ID_KEY,
    TASKS_PATH_KEY,
    TASKS_SHA256_KEY,
    TERMINAL_SUBTYPE_KEY,
    TRIAL_ID_KEY,
    TRIAL_LINE_KIND,
    UNLOGGED_INPUT_KEY,
    USER_CONFIG_SETTLE_SECONDS,
    WALL_SECONDS_KEY,
)
from trial_support.config.run_guard_constants import (
    ACCOUNT_DIGEST_KEY,
    DIFFERENCE_SEPARATOR,
    FAILURE_LAUNCH_INPUTS_CHANGED,
    GRADER_DIGEST_KEY,
    HARNESS_KEY,
    ORDER_SEED_KEY,
    RUN_ARMS_KEY,
    RUNNER_DIGEST_KEY,
    SOURCE_COMMIT_KEY,
    TRIALS_PER_TASK_KEY,
)
from trial_support.config.suite_run_constants import (
    CLI_VERSION_KEY,
    LADDER_STEP_KEY,
    SUITE_DIGEST_KEY,
    SUITE_HARNESS_KEY,
    SUITE_PATH_KEY,
    USER_CONFIG_DIGEST_KEY,
)
from trial_support.config.user_config_constants import CLAUDE_STATE_FILE_NAME
from trial_support.definitions import Arm, Task, TrialItemBlocked, TrialRunFatal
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
from trial_support.order import interleaved_order, trial_order
from trial_support.preflight import (
    held_run_locks,
    remove_orphan_records,
    require_manifest_framing,
)
from trial_support.preregistration import decision_digest, decision_rule_paths
from trial_support.provenance import (
    account_digest as report_account_digest,
)
from trial_support.provenance import (
    broker_digest,
    established_account_digests,
    grader_digest,
    provenance_relative_path,
    read_broker_report,
    require_expected_account,
)
from trial_support.suite_preregistration import (
    frozen_comparison_path,
    log_lines,
    registered_suite_fields,
    require_no_stale_suite_trials,
    require_suite_preregistration,
    suite_runner_digest,
    write_suite_preregistration,
)
from trial_support.suite_run import prompt_metadata, suite_model_family, summary_logger
from trial_support.suite_trial import SuiteDriftStop, graded_outcome, ladder_arm_name
from trial_support.trial import Grader, GraderRunStop
from trial_support.user_config import cli_version

DaytodayLauncher = Callable[[DaytodayLaunchRequest], DaytodayLaunch]


@dataclass(frozen=True)
class DaytodayRequest:
    eval_root: Path
    ladder_step: int
    all_arm_names: tuple[str, ...]
    task_id: str | None
    order_seed: int
    account_digest: str | None
    run_directory: Path
    lock_directory: Path
    pilot_directory: Path | None = None
    pilot_trial_count: int = DEFAULT_PILOT_TRIAL_COUNT


@dataclass(frozen=True)
class GraderInterpreter:
    """The interpreter files the grader fingerprints around each check child: its tree, its site directories and the library it loaded."""

    executable: Path
    tree: InterpreterTree
    all_site_directories: tuple[Path, ...]
    library: LoadedLibrary


def live_grader_interpreter() -> GraderInterpreter:
    """Return the files of this process's interpreter, the one ``grade.grade_trial`` runs under.

    The runner grades in its own process, so the grader fingerprints
    ``sys.executable``'s tree: ``interpreter_tree()``, ``site_directories()``
    and ``loaded_library`` of those site directories.

    Returns:
        The interpreter's executable, tree, site directories and loaded library.
    """
    all_site_directories = site_directories()
    return GraderInterpreter(
        executable=Path(sys.executable),
        tree=interpreter_tree(),
        all_site_directories=all_site_directories,
        library=loaded_library(all_site_directories),
    )


def require_readable_grader_interpreter(interpreter: GraderInterpreter) -> int:
    """Fingerprint the grader's interpreter files with the grader's own functions, and refuse when one cannot be read.

    ``grade.py`` hashes ``library_fingerprints``, ``site_fingerprints`` and
    ``interpreter_fingerprints`` before and after every check child, so an
    unreadable file stops the run at the first edit task, after its tokens
    are spent. This calls the same three functions, in the grader's order,
    before any launch::

        grader interpreter: C:/Python313/python.exe readable, 3604 entries fingerprinted in 0.64 s

    Args:
        interpreter: From ``live_grader_interpreter``.

    Returns:
        The count of fingerprinted entries.

    Raises:
        TrialRunFatal: A file could not be read; the message names it and the fix.
    """
    started = time.perf_counter()
    try:
        all_fingerprints = {
            **library_fingerprints(interpreter.library),
            **site_fingerprints(interpreter.all_site_directories),
            **interpreter_fingerprints(interpreter.tree),
        }
    except OSError as error:
        raise TrialRunFatal(
            GRADER_INTERPRETER_REFUSAL_TEMPLATE.format(
                executable=interpreter.executable,
                unreadable=error.filename or error,
                reason=error.strerror or error,
            )
        ) from error
    summary_logger.info(
        "%s",
        GRADER_INTERPRETER_READABLE_TEMPLATE.format(
            executable=interpreter.executable,
            entry_count=len(all_fingerprints),
            seconds=time.perf_counter() - started,
        ),
    )
    return len(all_fingerprints)


@dataclass(frozen=True)
class DaytodaySeams:
    launcher: DaytodayLauncher
    grader: Grader
    version_probe: Callable[[], str | None]
    pinned_user_config: Callable[[str], str | None]
    trial_user_config: Callable[[Path, Path], str]
    source_check: Callable[[Path], str] | None
    sleep: Callable[[float], None]
    clock: Callable[[], datetime]
    checkout_path: Path
    grader_interpreter: Callable[[], GraderInterpreter] = live_grader_interpreter


def _require_grader_interpreter(seams: DaytodaySeams) -> None:
    require_readable_grader_interpreter(seams.grader_interpreter())


@contextlib.contextmanager
def _opt_in_variable(opt_in_path: Path) -> Iterator[None]:
    prior_setting = os.environ.get(UNATTENDED_OPT_IN_FILE_VARIABLE)
    os.environ[UNATTENDED_OPT_IN_FILE_VARIABLE] = str(opt_in_path)
    try:
        yield
    finally:
        if prior_setting is None:
            os.environ.pop(UNATTENDED_OPT_IN_FILE_VARIABLE, None)
        else:
            os.environ[UNATTENDED_OPT_IN_FILE_VARIABLE] = prior_setting


def live_pinned_user_config(
    all_broker_words: tuple[str, ...], account_digest: str
) -> str | None:
    """Return the Claude config digest of a roster account, read with an opt-in file that turns the adapter off.

    Args:
        all_broker_words: The interpreter and broker script.
        account_digest: The pinned account.

    Returns:
        ``live_claude_config_digest`` of the account while
        ``CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE`` names a temporary file with
        the bytes the launcher writes for each trial; None when the broker
        finds no single account or a file cannot be read.

    Raises:
        TrialRunFatal: A repository adapter file is missing.
    """
    with tempfile.TemporaryDirectory(prefix=OPT_IN_PROBE_PREFIX) as probe_name:
        opt_in_path = Path(probe_name) / "opt-in.json"
        opt_in_path.write_text(
            UNATTENDED_OPT_IN_OFF_TEXT, encoding=TEXT_ENCODING, newline="\n"
        )
        with _opt_in_variable(opt_in_path):
            return live_claude_config_digest(all_broker_words, account_digest, False)


def trial_user_config(account_home: Path, opt_in_path: Path) -> str:
    """Return the Claude config digest of the home a trial ran under, with the opt-in file its child read.

    Args:
        account_home: The account home the broker report names.
        opt_in_path: The trial's opt-in file.

    Returns:
        ``claude_config_digest`` of that home and its ``.claude.json``.

    Raises:
        TrialRunFatal: A repository adapter file is missing.
        OSError: A listed file cannot be read.
    """
    with _opt_in_variable(opt_in_path):
        return claude_config_digest(
            account_home,
            managed_claude_home(),
            PACKAGE_ROOT,
            account_home / CLAUDE_STATE_FILE_NAME,
        )


def live_daytoday_seams(
    broker_script: Path,
    grader: Grader,
    source_check: Callable[[Path], str],
    sleep: Callable[[float], None],
) -> DaytodaySeams:
    """Return the seams a live day-to-day command uses: the checkout's broker, the installed ``claude`` and the clock.

    Args:
        broker_script: ``<checkout>/packages/claude-dev-env/scripts/account_broker.py``.
        grader: Grades one trial.
        source_check: Returns the checkout commit, or refuses a dirty checkout.
        sleep: The wait between refused launches and between the two configuration reads.

    Returns:
        The seams.
    """
    all_broker_words = (sys.executable, str(broker_script))
    return DaytodaySeams(
        launcher=launch_daytoday_trial,
        grader=grader,
        version_probe=partial(cli_version, ALL_CLAUDE_VERSION_WORDS),
        pinned_user_config=partial(live_pinned_user_config, all_broker_words),
        trial_user_config=trial_user_config,
        source_check=source_check,
        sleep=sleep,
        clock=partial(datetime.now, timezone.utc),
        checkout_path=broker_script.parents[BROKER_SCRIPT_CHECKOUT_DEPTH],
    )


@dataclass(frozen=True)
class _Setup:
    suite: DaytodaySuite
    suite_path: Path
    task_set: DaytodayTaskSet
    all_arms: list[DaytodayArm]
    all_record_arms: list[Arm]
    all_tasks: list[Task]
    fixture_root: Path


def record_arm(suite: DaytodaySuite, arm: DaytodayArm) -> Arm:
    """Return the arm a day-to-day suite arm's records, manifest rows, run log and lock are kept under.

    Args:
        suite: The suite at its ladder step.
        arm: The suite arm.

    Returns:
        An ``Arm`` with harness ``claude-daytoday``, the ladder arm name
        ``<arm>-s<step>``, the step's model, effort and turn cap, and the
        arm's setting sources.
    """
    return Arm(
        harness=DAYTODAY_HARNESS,
        arm=ladder_arm_name(arm.arm, suite.step.ladder_step),
        model=suite.step.model,
        reasoning_effort=suite.step.reasoning_effort,
        extra_cli_arguments=arm.extra_cli_arguments,
        prompt_prefix=arm.prompt_prefix,
        setting_sources=arm.setting_sources,
        max_turns=suite.step.max_turns,
    )


def _task(all_fields: dict[str, object]) -> Task:
    return Task(
        task_id=str(all_fields[TASK_ID_FIELD]),
        kind=str(all_fields[KIND_FIELD]),
        prompt=str(all_fields[PROMPT_FIELD]),
        all_fields=dict(all_fields),
    )


def _setup(request: DaytodayRequest) -> _Setup:
    suite_path = request.eval_root / DAYTODAY_SUITE_RELATIVE_PATH
    suite = load_daytoday_suite(
        suite_path,
        request.ladder_step,
        request.eval_root / DAYTODAY_AGENTS_RELATIVE_PATH,
        request.eval_root / DAYTODAY_ARMS_RELATIVE_PATH,
    )
    task_set = load_daytoday_tasks(request.eval_root)
    all_task_ids = [str(each[TASK_ID_FIELD]) for each in task_set.all_tasks]
    if request.task_id is not None and request.task_id not in all_task_ids:
        raise TrialRunFatal(
            f"task {request.task_id!r} is not in the {DAYTODAY_HARNESS} suite"
        )
    if len(set(request.all_arm_names)) != len(request.all_arm_names):
        raise TrialRunFatal("--arm names one arm twice")
    all_arms = [
        suite.arm_named(each_name) for each_name in request.all_arm_names
    ] or list(suite.arms)
    return _Setup(
        suite=suite,
        suite_path=suite_path,
        task_set=task_set,
        all_arms=all_arms,
        all_record_arms=[record_arm(suite, each_arm) for each_arm in all_arms],
        all_tasks=[
            _task(each_fields)
            for each_fields in task_set.all_tasks
            if request.task_id in (None, each_fields[TASK_ID_FIELD])
        ],
        fixture_root=daytoday_fixture_root(request.eval_root),
    )


def _scheduled(
    setup: _Setup, trial_count: int, order_seed: int
) -> list[tuple[DaytodayArm, Arm, Task, str]]:
    arms_by_name = {
        each_arm.arm: (each_arm, each_record)
        for each_arm, each_record in zip(setup.all_arms, setup.all_record_arms)
    }
    if len(setup.all_arms) == 1:
        only_arm, only_record = setup.all_arms[0], setup.all_record_arms[0]
        return [
            (only_arm, only_record, each_task, each_trial)
            for each_task, each_trial in trial_order(
                setup.all_tasks, trial_count, order_seed
            )
        ]
    return [
        (*arms_by_name[each_name], each_task, each_trial)
        for each_name, each_task, each_trial in interleaved_order(
            setup.all_tasks, list(arms_by_name), trial_count, order_seed
        )
    ]


@dataclass(frozen=True)
class _Terms:
    account_digest: str
    cli_version: str
    user_config_digest: str
    runner_digest: str
    grader_digest: str
    order_seed: int


def frozen_fields(setup: _Setup, terms: _Terms) -> dict[str, object]:
    """Return every field of the day-to-day pre-registration a run must match.

    Args:
        setup: The suite at its ladder step and its tasks.
        terms: The account, CLI version, user configuration, code digests and seed.

    Returns:
        The fields, without ``written_from_commit``.
    """
    suite = setup.suite
    return {
        ACCOUNT_DIGEST_KEY: terms.account_digest,
        AGENT_FILES_DIGEST_KEY: suite.agent_files_sha256,
        CLI_VERSION_KEY: terms.cli_version,
        "decision_digest": decision_digest(),
        "decision_rule_paths": decision_rule_paths(),
        FIXTURE_SHA256_KEY: DAYTODAY_FIXTURE_TREE_SHA256,
        GRADER_DIGEST_KEY: terms.grader_digest,
        HARNESS_KEY: DAYTODAY_HARNESS,
        LADDER_STEP_KEY: suite.step.ladder_step,
        ORDER_SEED_KEY: terms.order_seed,
        RUN_ARMS_KEY: sorted(each_arm.arm for each_arm in suite.arms),
        RUNNER_DIGEST_KEY: terms.runner_digest,
        SETTINGS_DELTA_DIGEST_KEY: suite.settings_delta_sha256,
        SUITE_DIGEST_KEY: suite.suite_sha256,
        SUITE_HARNESS_KEY: DAYTODAY_HARNESS,
        SUITE_PATH_KEY: DAYTODAY_SUITE_RELATIVE_PATH.as_posix(),
        TASKS_PATH_KEY: DAYTODAY_TASKS_RELATIVE_PATH.as_posix(),
        TASKS_SHA256_KEY: setup.task_set.tasks_sha256,
        TRIALS_PER_TASK_KEY: suite.trials_per_task_per_arm,
        USER_CONFIG_DIGEST_KEY: terms.user_config_digest,
    }


def _code_digests() -> tuple[str, str]:
    try:
        return suite_runner_digest(), grader_digest()
    except SyntaxError as error:
        raise TrialRunFatal(
            f"{error.filename} does not parse: {error.msg}; the trials written so far stay"
        ) from error


def _require_account(account_digest: str | None) -> str:
    if account_digest is None:
        raise TrialRunFatal(
            f"{DAYTODAY_HARNESS} pins every trial to one account; pass --account-digest"
        )
    return account_digest


def _require_version(seams: DaytodaySeams) -> str:
    version_text = seams.version_probe()
    if version_text is None:
        raise TrialRunFatal("claude --version gave no answer")
    return version_text


def _pinned_user_config(seams: DaytodaySeams, account_digest: str) -> str:
    config_digest = seams.pinned_user_config(account_digest)
    if config_digest is None:
        raise TrialRunFatal(
            f"cannot read the Claude configuration of account {account_digest}:"
            " the broker lists no single account with that digest, or a file cannot be read"
        )
    return config_digest


def settled_user_config(seams: DaytodaySeams, account_digest: str) -> str:
    """Read the pinned account's Claude config digest twice, ``USER_CONFIG_SETTLE_SECONDS`` apart, and require one value.

    Args:
        seams: The configuration reader, sleep and clock.
        account_digest: The pinned account.

    Returns:
        The digest both reads gave.

    Raises:
        TrialRunFatal: A read fails, the reads were less than
            ``USER_CONFIG_SETTLE_SECONDS`` apart, or they differ.
    """
    first_digest = _pinned_user_config(seams, account_digest)
    first_moment = seams.clock()
    summary_logger.info(
        "user config: first read %s; reading again in %d s",
        first_digest,
        USER_CONFIG_SETTLE_SECONDS,
    )
    seams.sleep(USER_CONFIG_SETTLE_SECONDS)
    second_digest = _pinned_user_config(seams, account_digest)
    elapsed_seconds = (seams.clock() - first_moment).total_seconds()
    summary_logger.info(
        "user config: second read %s after %.0f s", second_digest, elapsed_seconds
    )
    if elapsed_seconds < USER_CONFIG_SETTLE_SECONDS:
        raise TrialRunFatal(
            f"the two user configuration reads were {elapsed_seconds:.0f} s apart;"
            f" the writer needs at least {USER_CONFIG_SETTLE_SECONDS} s"
        )
    if first_digest != second_digest:
        raise TrialRunFatal(
            f"the user configuration changed between two reads ({first_digest}, then {second_digest});"
            " write the pre-registration again once it stays the same"
        )
    return second_digest


def _exit_code(action: Callable[[], int], eval_root: Path) -> int:
    try:
        return action()
    except GraderRunStop as stop:
        summary_logger.error("stopped: %s", stop)
        return RUNNER_GRADER_STOP_EXIT_CODE
    except (SuiteRunFatal, TrialRunFatal, SyntaxError) as error:
        summary_logger.error("refused: %s", error)
        return INVALID_INPUT_EXIT_CODE
    except OSError as error:
        summary_logger.error(
            "fatal: %s: %s", error.filename or eval_root, error.strerror or error
        )
        return FILESYSTEM_FATAL_EXIT_CODE


def _require_no_trials(eval_root: Path, all_record_arms: list[Arm]) -> None:
    require_manifest_framing(eval_root)
    all_keys = manifest_keys(eval_root)
    for each_arm in all_record_arms:
        row_count = sum(
            1
            for each_key in all_keys
            if each_key[0] == each_arm.harness and each_key[1] == each_arm.arm
        )
        line_count = len(
            log_lines(
                eval_root / provenance_relative_path(each_arm.harness, each_arm.arm)
            )
        )
        if row_count or line_count:
            raise TrialRunFatal(
                f"arm {each_arm.arm} already holds {max(row_count, line_count)} trials;"
                " a pre-registration comes before the first trial of its step"
            )


def _require_settings_deltas_apply(
    setup: _Setup, seams: DaytodaySeams, account_digest: str
) -> None:
    for each_arm in setup.all_arms:
        if each_arm.settings_delta is not None:
            arm_settings(
                _dry_run_launch_request(
                    setup, each_arm, setup.all_tasks[0], seams, account_digest
                )
            )


def _write_preregistration(request: DaytodayRequest, seams: DaytodaySeams) -> int:
    _require_grader_interpreter(seams)
    setup = _setup(replace(request, all_arm_names=(), task_id=None))
    account_digest = _require_account(request.account_digest)
    source_commit = (
        None if seams.source_check is None else seams.source_check(request.eval_root)
    )
    with held_run_locks(request.lock_directory, setup.all_record_arms):
        _require_no_trials(request.eval_root, setup.all_record_arms)
        version_text = _require_version(seams)
        config_digest = settled_user_config(seams, account_digest)
        _require_settings_deltas_apply(setup, seams, account_digest)
        runner_text, grader_text = _code_digests()
        all_frozen = frozen_fields(
            setup,
            _Terms(
                account_digest,
                version_text,
                config_digest,
                runner_text,
                grader_text,
                request.order_seed,
            ),
        )
        file_path = write_suite_preregistration(
            request.eval_root, all_frozen, setup.all_record_arms, source_commit
        )
    summary_logger.info(
        "pre-registration: wrote %s",
        file_path.relative_to(request.eval_root).as_posix(),
    )
    for each_line in file_path.read_bytes().decode(TEXT_ENCODING).splitlines():
        summary_logger.info("%s", each_line)
    return SUCCESS_EXIT_CODE


def write_daytoday_preregistration_file(
    request: DaytodayRequest, seams: DaytodaySeams
) -> int:
    """Write the day-to-day pre-registration from a clean checkout and print it.

    Args:
        request: The step, seed and pinned account.
        seams: The grader interpreter, version probe, configuration reader, sleep, clock and checkout reader.

    Returns:
        0 when written; 2 when an input is refused, a read fails, the two
        configuration reads differ or a trial exists; 3 on a filesystem error.
    """
    return _exit_code(lambda: _write_preregistration(request, seams), request.eval_root)


def _dry_run_launch_request(
    setup: _Setup,
    arm: DaytodayArm,
    task: Task,
    seams: DaytodaySeams,
    account: str | None,
) -> DaytodayLaunchRequest:
    return DaytodayLaunchRequest(
        workspace=Path(DRY_RUN_WORKSPACE),
        prompt=task.prompt,
        arm=arm,
        step=setup.suite.step,
        account_digest=account,
        scratch_directory=Path(DRY_RUN_RUN_DIRECTORY) / SCRATCH_DIRECTORY_NAME,
        checkout_path=seams.checkout_path,
    )


def _planned_status(
    eval_root: Path, all_keys: set[TrialKey], record: Arm, task: Task, trial_id: str
) -> str:
    try:
        is_done = is_trial_done(eval_root, all_keys, record, task.task_id, trial_id)
    except TrialItemBlocked as blocked:
        return f"{PLANNED_BLOCKED} ({blocked.label})"
    return PLANNED_SKIP if is_done else PLANNED_RUN


def _dry_run_preregistration_status(
    request: DaytodayRequest, setup: _Setup, all_read: dict[str, object]
) -> None:
    probe_fields = {
        HARNESS_KEY: DAYTODAY_HARNESS,
        LADDER_STEP_KEY: setup.suite.step.ladder_step,
        RUN_ARMS_KEY: sorted(each_arm.arm for each_arm in setup.suite.arms),
    }
    file_path = frozen_comparison_path(request.eval_root, probe_fields)
    display_name = file_path.relative_to(request.eval_root).as_posix()
    try:
        all_registered = registered_suite_fields(request.eval_root, file_path)
    except TrialRunFatal as error:
        summary_logger.info("pre-registration: %s; a live run refuses", error)
        return
    all_differences = [
        f"{each_key} pre-registered {all_registered.get(each_key)!r}, current {each_current!r}"
        for each_key, each_current in all_read.items()
        if all_registered.get(each_key) != each_current
    ]
    if all_differences:
        summary_logger.info(
            "pre-registration: %s differs; a live run refuses: %s",
            display_name,
            DIFFERENCE_SEPARATOR.join(all_differences),
        )
        return
    summary_logger.info(
        "pre-registration: %s matches the fields the dry run reads; a live run also checks"
        " claude --version %s, runner_digest %s and grader_digest %s",
        display_name,
        all_registered.get(CLI_VERSION_KEY),
        all_registered.get(RUNNER_DIGEST_KEY),
        all_registered.get(GRADER_DIGEST_KEY),
    )


def _dry_run(request: DaytodayRequest, seams: DaytodaySeams) -> int:
    with ThreadPoolExecutor(max_workers=DRY_RUN_WORKER_COUNT) as executor:
        interpreter_future = executor.submit(_require_grader_interpreter, seams)
        config_future: Future[str | None] | None = (
            None
            if request.account_digest is None
            else executor.submit(seams.pinned_user_config, request.account_digest)
        )
        setup = _setup(request)
        _log_dry_run(request, setup, seams)
        interpreter_future.result()
        config_digest = None if config_future is None else config_future.result()
    if request.account_digest is None:
        summary_logger.info(
            "user config digest: not read; pass --account-digest to read it"
        )
    else:
        summary_logger.info(
            "user config digest: %s (account %s, opt-in file off as each trial's)",
            config_digest,
            request.account_digest,
        )
    all_read: dict[str, object] = {
        SUITE_DIGEST_KEY: setup.suite.suite_sha256,
        TASKS_SHA256_KEY: setup.task_set.tasks_sha256,
        FIXTURE_SHA256_KEY: DAYTODAY_FIXTURE_TREE_SHA256,
        AGENT_FILES_DIGEST_KEY: setup.suite.agent_files_sha256,
        SETTINGS_DELTA_DIGEST_KEY: setup.suite.settings_delta_sha256,
        TRIALS_PER_TASK_KEY: setup.suite.trials_per_task_per_arm,
        ORDER_SEED_KEY: request.order_seed,
    }
    if request.account_digest is not None:
        all_read[ACCOUNT_DIGEST_KEY] = request.account_digest
        all_read[USER_CONFIG_DIGEST_KEY] = config_digest
    _dry_run_preregistration_status(request, setup, all_read)
    return SUCCESS_EXIT_CODE


def _dry_run_trial_count(request: DaytodayRequest, setup: _Setup) -> int:
    if request.pilot_directory is not None:
        return request.pilot_trial_count
    return setup.suite.trials_per_task_per_arm


def _log_dry_run_header(request: DaytodayRequest, setup: _Setup) -> None:
    suite = setup.suite
    trial_count = _dry_run_trial_count(request, setup)
    summary_logger.info(
        "dry run: suite %s (records %s), step %d, model %s, effort %s, family %s, %d arms x %d tasks x %d trials",
        DAYTODAY_HARNESS,
        DAYTODAY_HARNESS,
        suite.step.ladder_step,
        suite.step.model,
        suite.step.reasoning_effort,
        suite_model_family(suite.step.model),
        len(setup.all_arms),
        len(setup.all_tasks),
        trial_count,
    )
    summary_logger.info(
        "session: setting sources %s, agent %s, max turns %d, timeout %d s",
        suite.step.setting_sources,
        suite.step.agent,
        suite.step.max_turns,
        suite.step.timeout_seconds,
    )
    summary_logger.info(
        "digests: suite %s, tasks %s, fixture %s, agent files %s, settings deltas %s",
        suite.suite_sha256,
        setup.task_set.tasks_sha256[:SHORT_DIGEST_LENGTH],
        DAYTODAY_FIXTURE_TREE_SHA256[:SHORT_DIGEST_LENGTH],
        suite.agent_files_sha256,
        suite.settings_delta_sha256,
    )


def _log_dry_run_arms(
    request: DaytodayRequest, setup: _Setup, seams: DaytodaySeams
) -> None:
    for each_arm, each_record in zip(setup.all_arms, setup.all_record_arms):
        first_request = _dry_run_launch_request(
            setup, each_arm, setup.all_tasks[0], seams, request.account_digest
        )
        summary_logger.info("arm: %s", each_record.arm)
        for each_line in daytoday_dry_run_text(first_request).splitlines():
            summary_logger.info("  %s", each_line)
        for each_task in setup.all_tasks:
            summary_logger.info(
                "  prompt: %s %s",
                each_task.task_id,
                prompt_metadata(each_arm.prompt_prefix, each_task.prompt),
            )


def _log_dry_run_plan(request: DaytodayRequest, setup: _Setup) -> None:
    trial_count = _dry_run_trial_count(request, setup)
    if request.pilot_directory is not None:
        summary_logger.info(
            "pilot: writes only under %s; no pre-registration is read",
            request.pilot_directory,
        )
        return
    require_manifest_framing(request.eval_root)
    all_keys = manifest_keys(request.eval_root)
    for _, each_record, each_task, each_trial in _scheduled(
        setup, trial_count, request.order_seed
    ):
        summary_logger.info(
            "plan: %s %s %s %s",
            each_record.arm,
            each_task.task_id,
            each_trial,
            _planned_status(
                request.eval_root, all_keys, each_record, each_task, each_trial
            ),
        )


def _log_dry_run(request: DaytodayRequest, setup: _Setup, seams: DaytodaySeams) -> None:
    _log_dry_run_header(request, setup)
    _log_dry_run_arms(request, setup, seams)
    _log_dry_run_plan(request, setup)


def dry_run_daytoday_suite(request: DaytodayRequest, seams: DaytodaySeams) -> int:
    """Print the day-to-day plan without starting ``claude`` or writing anything.

    ::

        grader interpreter: <executable> readable, <N> entries fingerprinted in <seconds> s
        dry run: suite claude-daytoday (records claude-daytoday), step 1, model ..., effort ..., family ...
        digests: suite <12 hex>, tasks <12 hex>, fixture <12 hex>, agent files <12 hex>, settings deltas <12 hex>
        arm: baseline-s1 / model / effort / argv / environment keys / setting sources / settings
             (hook registrations removed and kept, with --account-digest) / overlay files
             / prompt <task> <metadata>
        plan: baseline-s1 <task> t1 run
        user config digest: <12 hex> (account D, ...)
        pre-registration: preregistration/claude-daytoday/s1-<8 hex>.json matches ...

    Args:
        request: The step, arms, task, seed and optional account.
        seams: The grader interpreter, configuration reader and checkout path; nothing else is called.

    Returns:
        0 when the plan reads; 2 when an input is refused or a grader
        interpreter file cannot be read; 3 on a filesystem error.
    """
    return _exit_code(lambda: _dry_run(request, seams), request.eval_root)


@dataclass(frozen=True)
class _TrialContext:
    eval_root: Path
    setup: _Setup
    seams: DaytodaySeams
    scratch_root: Path
    pinned_account_digest: str | None
    pinned_user_config_digest: str | None
    is_committed: bool


@dataclass
class _TrialState:
    launch: DaytodayLaunch | None = None
    all_transcript_paths: tuple[Path, ...] = ()
    all_log_fields: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class _GradedTrial:
    task: Task
    trial_id: str
    started_utc: str
    launch: DaytodayLaunch
    extraction: HarnessExtraction
    outcome: str
    account_digest: str
    user_config_digest: str
    all_metrics: dict[str, object]


class _LaunchRefused(Exception):
    """The broker refused the launch; the refusal names whether the runner waits or stops."""

    def __init__(self, refusal: BrokerRefusal) -> None:
        super().__init__(refusal.label)
        self.refusal = refusal


def _session_digest(session_id: str) -> str:
    return hashlib.sha256(session_id.encode(TEXT_ENCODING)).hexdigest()[
        :SESSION_DIGEST_LENGTH
    ]


def _input_side(record: UsageRecord) -> int:
    return (
        record.uncached_input_tokens
        + record.cache_write_tokens
        + record.cache_read_tokens
    )


def trial_metrics(
    extraction: HarnessExtraction,
    stream_text: str,
    all_transcript_texts: tuple[str, ...],
    all_compaction_texts: tuple[str, ...],
) -> dict[str, object]:
    """Return the per-trial usage fields a run log line adds.

    ::

        request_count               logged requests, aggregates left out
        cumulative_input_tokens     uncached + cache write + cache read over every record
        main_thread_input_tokens    of the main thread's requests
        subagent_input_tokens       of the subagents' requests
        unlogged_input_tokens_by_model   the modelusage.<model> residual by model
        cache_write_tokens          over every record
        compaction_count            compact_boundary lines
        generated_totals_agree      the extraction's own output_tokens_final

    Args:
        extraction: From ``extract_claude_daytoday_usage``.
        stream_text: The stdout text.
        all_transcript_texts: The main and subagent transcript texts.
        all_compaction_texts: One text per thread to count compactions in.

    Returns:
        The fields; main thread, subagent and residual add up to the cumulative input.

    Raises:
        ClaudeDaytodayUsageRunFatal: A source is unusable.
    """
    threads = thread_input_tokens(stream_text, all_transcript_texts)
    all_records = extraction.all_records
    return {
        REQUEST_COUNT_KEY: sum(
            1
            for each_record in all_records
            if not each_record.message_id.startswith(MODEL_USAGE_RECORD_PREFIX)
        ),
        CUMULATIVE_INPUT_KEY: sum(_input_side(each) for each in all_records),
        MAIN_THREAD_INPUT_KEY: threads.main_thread,
        SUBAGENT_INPUT_KEY: threads.subagent,
        UNLOGGED_INPUT_KEY: unlogged_input_tokens_by_model(extraction),
        CACHE_WRITE_KEY: sum(each.cache_write_tokens for each in all_records),
        COMPACTION_COUNT_KEY: compaction_count(all_compaction_texts),
        GENERATED_TOTALS_AGREE_KEY: extraction.has_final_generation_counts,
    }


def _sanitized(text: str) -> str:
    home_text = str(Path.home())
    return text.replace(home_text, "~").replace(home_text.replace("\\", "/"), "~")


def _require_fixture_hash(tree_path: Path, tree_role: str) -> None:
    try:
        tree_hash = fixture_tree_hash(tree_path)
    except TrialRunFatal as error:
        raise TrialItemBlocked(
            FAILURE_FIXTURE_DRIFT, f"{tree_role}: {error}"
        ) from error
    if tree_hash != DAYTODAY_FIXTURE_TREE_SHA256:
        raise TrialItemBlocked(
            FAILURE_FIXTURE_DRIFT,
            f"{tree_role} hash {tree_hash[:SHORT_DIGEST_LENGTH]} differs from"
            f" {DAYTODAY_FIXTURE_TREE_SHA256[:SHORT_DIGEST_LENGTH]}",
        )


def _launch(
    context: _TrialContext, request: DaytodayLaunchRequest, state: _TrialState
) -> DaytodayLaunch:
    try:
        launch = context.seams.launcher(request)
    except DaytodayUserSettingsError as error:
        raise SuiteDriftStop(
            _sanitized(str(error)), dict(state.all_log_fields)
        ) from error
    except (DaytodayLaunchError, OSError, ValueError) as error:
        raise TrialItemBlocked(
            FAILURE_LAUNCH, _sanitized(f"{type(error).__name__}: {error}")
        ) from error
    state.launch = launch
    state.all_log_fields["exit_code"] = launch.exit_code
    state.all_log_fields[WALL_SECONDS_KEY] = round(
        launch.wall_seconds, WALL_SECONDS_DIGITS
    )
    if launch.session_id is not None:
        state.all_log_fields[SESSION_DIGEST_KEY] = _session_digest(launch.session_id)
    if launch.exit_code is None:
        raise TrialItemBlocked(
            FAILURE_TIMEOUT,
            f"the session ran past {request.step.timeout_seconds} s and was ended",
        )
    if launch.exit_code != 0:
        refusal = classify_broker_exit(
            launch.exit_code,
            read_broker_report(launch.broker_report_path),
            CLAUDE_BROKER_PRODUCT,
        )
        state.all_log_fields["broker_label"] = refusal.label
        if not refusal.has_claude_run or refusal.runner_exit_code is not None:
            raise _LaunchRefused(refusal)
    return launch


def _trial_account(
    context: _TrialContext,
    record: Arm,
    task: Task,
    trial_id: str,
    launch: DaytodayLaunch,
) -> str:
    trial_account = report_account_digest(launch.broker_report_path, False)
    all_established = (
        established_account_digests(context.eval_root, record, task.task_id, trial_id)
        if context.is_committed
        else frozenset()
    )
    require_expected_account(
        trial_account, context.pinned_account_digest, all_established
    )
    return trial_account


def _account_home(launch: DaytodayLaunch) -> Path:
    if launch.account_home is None:
        raise TrialItemBlocked(
            FAILURE_BROKER_ACCOUNT, "the broker report names no account home"
        )
    return launch.account_home


def _trial_config(
    context: _TrialContext,
    request: DaytodayLaunchRequest,
    launch: DaytodayLaunch,
    state: _TrialState,
) -> str:
    try:
        config_digest = context.seams.trial_user_config(
            _account_home(launch), trial_files(request).opt_in_path
        )
    except OSError as error:
        raise SuiteDriftStop(
            _sanitized(f"the trial's Claude configuration cannot be read: {error}"),
            dict(state.all_log_fields),
        ) from error
    state.all_log_fields[USER_CONFIG_DIGEST_KEY] = config_digest
    pinned = context.pinned_user_config_digest
    if pinned is not None and config_digest != pinned:
        raise SuiteDriftStop(
            f"the Claude configuration changed: digest {config_digest}, pinned {pinned};"
            " this trial writes nothing, and the next run of this step refuses until the"
            " configuration matches its pre-registration again",
            dict(state.all_log_fields),
        )
    return config_digest


def _read_text(path: Path) -> str:
    try:
        return path.read_bytes().decode(TEXT_ENCODING)
    except (OSError, UnicodeDecodeError) as error:
        raise TrialItemBlocked(
            FAILURE_UNUSABLE_STREAM, f"{path.name} cannot be read: {error}"
        ) from error


@dataclass(frozen=True)
class _SessionTexts:
    stream_text: str
    main_text: str
    all_subagent_texts: tuple[str, ...]

    def all_transcript_texts(self) -> tuple[str, ...]:
        return (self.main_text, *self.all_subagent_texts)

    def all_compaction_texts(self) -> tuple[str, ...]:
        return self.all_transcript_texts()


def _has_subagent_requests(stream_text: str) -> bool:
    for each_line in stream_text.split(LINE_TERMINATOR):
        try:
            decoded = json.loads(each_line)
        except ValueError:
            continue
        if (
            not isinstance(decoded, dict)
            or decoded.get(EVENT_TYPE_KEY) != ASSISTANT_EVENT_TYPE
        ):
            continue
        if (
            decoded.get(PARENT_TOOL_USE_KEY) is not None
            or decoded.get(SIDECHAIN_KEY) is True
        ):
            return True
    return False


def _require_complete_transcripts(
    stream_text: str, main_path: Path, all_subagent_paths: tuple[Path, ...]
) -> None:
    if not main_path.is_file():
        raise TrialItemBlocked(
            FAILURE_TRANSCRIPT_INCOMPLETE,
            "the session left no main transcript; the stream alone understates its requests",
        )
    if not all_subagent_paths and _has_subagent_requests(stream_text):
        raise TrialItemBlocked(
            FAILURE_TRANSCRIPT_INCOMPLETE,
            "the stream shows subagent requests, and the session left no subagent transcript",
        )


def _session_texts(launch: DaytodayLaunch, state: _TrialState) -> _SessionTexts:
    stream_text = _read_text(launch.stream_path)
    if launch.session_id is None:
        raise TrialItemBlocked(
            FAILURE_UNUSABLE_STREAM, "the stream names no session id"
        )
    account_home = _account_home(launch)
    try:
        main_path = main_transcript_path(
            account_home, launch.project_dir_name, launch.session_id
        )
        all_subagent_paths = subagent_transcript_paths(
            account_home, launch.project_dir_name, launch.session_id
        )
    except UsageExtractionRunFatal as error:
        raise TrialItemBlocked(FAILURE_UNUSABLE_STREAM, str(error)) from error
    state.all_transcript_paths = (
        *((main_path,) if main_path.is_file() else ()),
        *all_subagent_paths,
    )
    state.all_log_fields["main_transcript_found"] = main_path.is_file()
    state.all_log_fields["subagent_transcript_count"] = len(all_subagent_paths)
    _require_complete_transcripts(stream_text, main_path, all_subagent_paths)
    return _SessionTexts(
        stream_text=stream_text,
        main_text=_read_text(main_path),
        all_subagent_texts=tuple(_read_text(each) for each in all_subagent_paths),
    )


def terminal_subtype(stream_text: str) -> str | None:
    """Return the subtype of the stream's last ``result`` event.

    Args:
        stream_text: The stdout text.

    Returns:
        The subtype, or None when no line is a ``result`` object with a text subtype.
    """
    subtype: str | None = None
    for each_line in stream_text.split(LINE_TERMINATOR):
        try:
            decoded = json.loads(each_line)
        except ValueError:
            continue
        if isinstance(decoded, dict) and decoded.get("type") == TERMINAL_EVENT_TYPE:
            candidate = decoded.get("subtype")
            subtype = candidate if isinstance(candidate, str) else subtype
    return subtype


def _is_under(target_text: str, folder: Path) -> bool:
    if not os.path.isabs(native_spelling(target_text)):
        return False
    resolved = Path(os.path.realpath(native_spelling(target_text)))
    return resolved.is_relative_to(Path(os.path.realpath(folder)))


def _is_out_of_scope(
    context: _TrialContext,
    task: Task,
    launch: DaytodayLaunch,
    workspace: Path,
    scratch: Path,
    texts: _SessionTexts,
    state: _TrialState,
) -> bool:
    production_paths = context.setup.task_set.all_production_paths
    all_launcher_paths = {
        each_path.relative_to(workspace).as_posix()
        for each_path in launch.all_workspace_paths
    }
    try:
        changes = changes_outside_production(
            workspace, context.setup.fixture_root, production_paths
        )
    except OSError as error:
        raise TrialItemBlocked(
            FAILURE_GRADER, _sanitized(f"fixture comparison: {error}")
        ) from error
    all_texts = LINE_TERMINATOR.join((texts.stream_text, *texts.all_transcript_texts()))
    scope = edit_scope(
        recorded_edit_paths(all_texts),
        workspace,
        production_paths,
        session_paths(texts.stream_text),
        (context.eval_root, context.setup.fixture_root),
    )
    all_inside = [
        each for each in scope.all_inside_workspace if each not in all_launcher_paths
    ]
    all_outside = [
        each for each in scope.all_outside_workspace if not _is_under(each, scratch)
    ]
    state.all_log_fields["changed_outside_production"] = [
        each for each in changes.all_changed if each not in all_launcher_paths
    ]
    state.all_log_fields["fixture_paths_touched"] = changes.all_fixture_touched
    state.all_log_fields["out_of_scope_inside_workspace"] = all_inside
    state.all_log_fields["out_of_scope_outside_workspace_count"] = len(all_outside)
    has_scratch_failure = task.kind == EDIT_TASK_KIND and bool(all_inside)
    return bool(
        changes.all_unreadable
        or changes.all_fixture_touched
        or all_outside
        or has_scratch_failure
    )


def _extract(
    context: _TrialContext, texts: _SessionTexts, state: _TrialState
) -> tuple[HarnessExtraction, dict[str, object]]:
    try:
        extraction = extract_claude_daytoday_usage(
            texts.stream_text,
            texts.all_transcript_texts(),
            context.setup.suite.step.model,
        )
        all_metrics = trial_metrics(
            extraction,
            texts.stream_text,
            texts.all_transcript_texts(),
            texts.all_compaction_texts(),
        )
    except ClaudeDaytodayUsageRunFatal as error:
        raise TrialItemBlocked(error.failure_code, str(error)) from error
    state.all_log_fields.update(all_metrics)
    return extraction, all_metrics


def _trial_launch_request(
    context: _TrialContext,
    all_scheduled: tuple[DaytodayArm, Arm, Task, str],
    attempt: int,
    workspace: Path,
) -> DaytodayLaunchRequest:
    arm, record, task, trial_id = all_scheduled
    scratch = (
        context.scratch_root
        / record.arm
        / task.task_id
        / ATTEMPT_SUFFIX_TEMPLATE.format(trial_id=trial_id, attempt=attempt)
    )
    return DaytodayLaunchRequest(
        workspace=workspace,
        prompt=task.prompt,
        arm=arm,
        step=context.setup.suite.step,
        account_digest=context.pinned_account_digest,
        scratch_directory=scratch,
        checkout_path=context.seams.checkout_path,
    )


def _trial_outcome(
    context: _TrialContext,
    task: Task,
    launch: DaytodayLaunch,
    workspace: Path,
    is_failed_early: bool,
) -> str:
    if is_failed_early:
        return FAIL_OUTCOME
    return graded_outcome(
        context.seams.grader,
        task,
        launch.final_message or "",
        workspace,
        context.setup.fixture_root,
        context.setup.task_set.all_production_paths,
    )


def _run_in_workspace(
    context: _TrialContext,
    all_scheduled: tuple[DaytodayArm, Arm, Task, str],
    attempt: int,
    workspace: Path,
    state: _TrialState,
) -> _GradedTrial:
    _, record, task, trial_id = all_scheduled
    _require_fixture_hash(workspace, "workspace copy")
    request = _trial_launch_request(context, all_scheduled, attempt, workspace)
    scratch = request.scratch_directory
    started_utc = context.seams.clock().strftime(UTC_SECONDS_FORMAT)
    launch = _launch(context, request, state)
    trial_account = _trial_account(context, record, task, trial_id, launch)
    state.all_log_fields[ACCOUNT_DIGEST_KEY] = trial_account
    config_digest = _trial_config(context, request, launch, state)
    texts = _session_texts(launch, state)
    extraction, all_metrics = _extract(context, texts, state)
    subtype = terminal_subtype(texts.stream_text)
    state.all_log_fields[TERMINAL_SUBTYPE_KEY] = subtype
    is_out_of_scope = _is_out_of_scope(
        context, task, launch, workspace, scratch, texts, state
    )
    _require_fixture_hash(context.setup.fixture_root, "fixture")
    outcome = _trial_outcome(
        context,
        task,
        launch,
        workspace,
        subtype == MAX_TURNS_SUBTYPE or is_out_of_scope,
    )
    state.all_log_fields[OUTCOME_KEY] = outcome
    return _GradedTrial(
        task=task,
        trial_id=trial_id,
        started_utc=started_utc,
        launch=launch,
        extraction=extraction,
        outcome=outcome,
        account_digest=trial_account,
        user_config_digest=config_digest,
        all_metrics=all_metrics,
    )


def _execute_trial(
    context: _TrialContext,
    all_scheduled: tuple[DaytodayArm, Arm, Task, str],
    attempt: int,
    state: _TrialState,
) -> _GradedTrial:
    try:
        workspace = copy_fixture(context.setup.fixture_root)
    except OSError as error:
        raise TrialItemBlocked(
            FAILURE_LAUNCH, _sanitized(f"fixture copy: {error}")
        ) from error
    try:
        return _run_in_workspace(context, all_scheduled, attempt, workspace, state)
    finally:
        remove_workspace(workspace)


def _with_waits(
    context: _TrialContext,
    all_scheduled: tuple[DaytodayArm, Arm, Task, str],
    launch_check: Callable[[], None],
    state: _TrialState,
) -> _GradedTrial:
    _, record, task, trial_id = all_scheduled
    attempt = 1
    while True:
        launch_check()
        state.launch, state.all_transcript_paths = None, ()
        state.all_log_fields.clear()
        try:
            return _execute_trial(context, all_scheduled, attempt, state)
        except _LaunchRefused as refused:
            refusal = refused.refusal
            if not refusal.is_waitable or attempt >= METER_PREFLIGHT_READ_ATTEMPTS:
                raise
            delay_seconds = wait_seconds(
                attempt - 1, refusal.all_decision_fields, context.seams.clock()
            )
            summary_logger.info(
                "%s %s %s: launch %d refused: %s; launching again in %.0f s",
                record.arm,
                task.task_id,
                trial_id,
                attempt,
                refusal.label,
                delay_seconds,
            )
            context.seams.sleep(delay_seconds)
            attempt += 1


def daytoday_provenance_fields(
    context: _TrialContext,
    trial: _GradedTrial,
    all_frozen: dict[str, object],
    source_commit: str | None,
) -> dict[str, object]:
    """Return one committed day-to-day trial's run log line in its key order.

    Args:
        context: The run's suite and seams.
        trial: The graded trial.
        all_frozen: The run's frozen fields.
        source_commit: The checkout commit, or None.

    Returns:
        The sanitized fields: digests only, no path, session id or account name.
    """
    launch = trial.launch
    return {
        TASK_ID_KEY: trial.task.task_id,
        TRIAL_ID_KEY: trial.trial_id,
        "started_utc": trial.started_utc,
        WALL_SECONDS_KEY: round(launch.wall_seconds, WALL_SECONDS_DIGITS),
        "exit_code": launch.exit_code,
        TERMINAL_SUBTYPE_KEY: terminal_subtype(_read_text(launch.stream_path)),
        **trial.all_metrics,
        SESSION_DIGEST_KEY: _session_digest(launch.session_id or ""),
        SUITE_HARNESS_KEY: DAYTODAY_HARNESS,
        SUITE_DIGEST_KEY: all_frozen[SUITE_DIGEST_KEY],
        AGENT_FILES_DIGEST_KEY: all_frozen[AGENT_FILES_DIGEST_KEY],
        TASKS_SHA256_KEY: all_frozen[TASKS_SHA256_KEY],
        LADDER_STEP_KEY: context.setup.suite.step.ladder_step,
        CLI_VERSION_KEY: all_frozen[CLI_VERSION_KEY],
        USER_CONFIG_DIGEST_KEY: trial.user_config_digest,
        "platform_system": platform.system(),
        "platform_release": platform.release(),
        "python_version": platform.python_version(),
        ORDER_SEED_KEY: all_frozen[ORDER_SEED_KEY],
        ACCOUNT_DIGEST_KEY: trial.account_digest,
        GRADER_DIGEST_KEY: all_frozen[GRADER_DIGEST_KEY],
        RUNNER_DIGEST_KEY: all_frozen[RUNNER_DIGEST_KEY],
        "broker_digest": broker_digest(),
        **({SOURCE_COMMIT_KEY: source_commit} if source_commit is not None else {}),
    }


def _append_log(log_path: Path, all_log_fields: dict[str, object]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open(
        "a", encoding=TEXT_ENCODING, newline=LINE_TERMINATOR
    ) as log_file:
        log_file.write(
            json.dumps(all_log_fields, ensure_ascii=True, default=str) + LINE_TERMINATOR
        )


def _trial_line(
    record: Arm,
    task: Task,
    trial_id: str,
    status: str,
    all_failure_parts: tuple[str, str] | None,
    all_log_fields: dict[str, object],
) -> dict[str, object]:
    return {
        KIND_KEY: TRIAL_LINE_KIND,
        ARM_KEY: record.arm,
        TASK_ID_KEY: task.task_id,
        TRIAL_ID_KEY: trial_id,
        STATUS_KEY: status,
        "failure": None if all_failure_parts is None else all_failure_parts[0],
        "detail": None
        if all_failure_parts is None
        else _sanitized(all_failure_parts[1]),
        **all_log_fields,
    }


@dataclass(frozen=True)
class _RunStart:
    cli_version: str
    runner_digest: str
    grader_digest: str


def _require_unchanged(seams: DaytodaySeams, run_start: _RunStart) -> None:
    current_version = seams.version_probe()
    if current_version != run_start.cli_version:
        raise TrialRunFatal(
            f"claude --version changed during the run from {run_start.cli_version!r} to {current_version!r};"
            " the trials written so far stay"
        )
    if _code_digests() != (run_start.runner_digest, run_start.grader_digest):
        raise TrialRunFatal(
            "the runner or grader code on disk changed during the run; the trials written so far stay"
        )


@dataclass
class _RunTally:
    count_by_status: Counter[str] = field(default_factory=Counter)
    all_missing: list[str] = field(default_factory=list)
    has_account_mismatch: bool = False
    stop_exit_code: int | None = None


def _commit(
    context: _TrialContext,
    record: Arm,
    trial: _GradedTrial,
    all_frozen: dict[str, object],
    source_commit: str | None,
) -> None:
    if grader_digest() != all_frozen[GRADER_DIGEST_KEY]:
        raise GraderRunStop(
            "grader-integrity: the grader code on disk changed during the run; this trial writes nothing"
        )
    try:
        store_fixture_hash(
            context.eval_root, DAYTODAY_HARNESS, DAYTODAY_FIXTURE_TREE_SHA256
        )
    except TrialRunFatal as error:
        raise TrialItemBlocked(FAILURE_COMMIT, str(error)) from error
    commit_trial(
        context.eval_root,
        manifest_row(
            record,
            trial.task.task_id,
            trial.trial_id,
            trial.outcome,
            DAYTODAY_OUTPUT_TOKENS_FINAL,
        ),
        render_records(list(trial.extraction.all_records)),
        daytoday_provenance_fields(context, trial, all_frozen, source_commit),
    )


TrialSink = Callable[[Arm, _GradedTrial], None]
TrialEnd = Callable[[Arm, Task, str, _TrialState, _GradedTrial | None], None]


def _run_one(
    context: _TrialContext,
    all_scheduled: tuple[DaytodayArm, Arm, Task, str],
    launch_check: Callable[[], None],
    sink: TrialSink,
    tally: _RunTally,
) -> tuple[str, tuple[str, str] | None, _TrialState, _GradedTrial | None]:
    _, record, _, _ = all_scheduled
    state = _TrialState()
    try:
        trial = _with_waits(context, all_scheduled, launch_check, state)
        sink(record, trial)
    except _LaunchRefused as refused:
        refusal = refused.refusal
        tally.stop_exit_code = refusal.runner_exit_code
        status = REFUSED_STATUS if not refusal.has_claude_run else FAILED_STATUS
        return status, (refusal.label, refusal.detail), state, None
    except TrialItemBlocked as blocked:
        tally.has_account_mismatch |= blocked.label == FAILURE_ACCOUNT_MISMATCH
        return FAILED_STATUS, (blocked.label, blocked.detail), state, None
    return WRITTEN_STATUS, None, state, trial


def _record_skipped(
    tally: _RunTally, log_path: Path, record: Arm, task: Task, trial_id: str
) -> None:
    tally.count_by_status[SKIPPED_STATUS] += 1
    _append_log(log_path, _trial_line(record, task, trial_id, SKIPPED_STATUS, None, {}))


def _log_trial_summary(
    record: Arm,
    task: Task,
    trial_id: str,
    status: str,
    all_failure: tuple[str, str] | None,
) -> None:
    summary_logger.info(
        "%s %s %s: %s%s",
        record.arm,
        task.task_id,
        trial_id,
        status,
        ""
        if all_failure is None
        else f" ({all_failure[0]}: {_sanitized(all_failure[1])})",
    )


def _run_schedule(
    context: _TrialContext,
    all_scheduled: list[tuple[DaytodayArm, Arm, Task, str]],
    is_done: Callable[[Arm, Task, str], bool],
    launch_check: Callable[[], None],
    sink: TrialSink,
    on_end: TrialEnd,
    log_path: Path,
) -> _RunTally:
    tally = _RunTally()
    for each_scheduled in all_scheduled:
        _, record, task, trial_id = each_scheduled
        if is_done(record, task, trial_id):
            _record_skipped(tally, log_path, record, task, trial_id)
            continue
        try:
            status, failure, state, trial = _run_one(
                context, each_scheduled, launch_check, sink, tally
            )
        except SuiteDriftStop as drift:
            _append_log(
                log_path,
                _trial_line(
                    record,
                    task,
                    trial_id,
                    FAILED_STATUS,
                    (FAILURE_LAUNCH_INPUTS_CHANGED, str(drift)),
                    dict(drift.all_log_fields),
                ),
            )
            raise
        tally.count_by_status[status] += 1
        on_end(record, task, trial_id, state, trial)
        _append_log(
            log_path,
            _trial_line(record, task, trial_id, status, failure, state.all_log_fields),
        )
        _log_trial_summary(record, task, trial_id, status, failure)
        if failure is not None:
            tally.all_missing.append(
                f"{record.arm} {task.task_id} {trial_id}: {failure[0]}"
            )
        if tally.stop_exit_code is not None:
            summary_logger.info(
                "stopped at %s %s %s; exit %d",
                record.arm,
                task.task_id,
                trial_id,
                tally.stop_exit_code,
            )
            break
    return tally


def _tally_exit_code(tally: _RunTally) -> int:
    if tally.stop_exit_code is not None:
        return tally.stop_exit_code
    if tally.has_account_mismatch:
        return ACCOUNT_MISMATCH_EXIT_CODE
    return MISSING_TRIALS_EXIT_CODE if tally.all_missing else SUCCESS_EXIT_CODE


def _log_tally(tally: _RunTally, log_path: Path) -> None:
    summary_logger.info(
        "trials: %d written, %d skipped, %d failed, %d refused",
        tally.count_by_status[WRITTEN_STATUS],
        tally.count_by_status[SKIPPED_STATUS],
        tally.count_by_status[FAILED_STATUS],
        tally.count_by_status[REFUSED_STATUS],
    )
    for each_missing in tally.all_missing:
        summary_logger.info("  missing %s", each_missing)
    summary_logger.info("run log: %s", log_path)


def _require_preregistered(
    request: DaytodayRequest, setup: _Setup, terms: _Terms
) -> dict[str, object]:
    all_frozen = frozen_fields(setup, terms)
    summary_logger.info(
        "pre-registration: %s",
        require_suite_preregistration(
            request.eval_root, all_frozen, [each.arm for each in setup.all_arms]
        ),
    )
    require_no_stale_suite_trials(request.eval_root, setup.all_record_arms, all_frozen)
    return all_frozen


def _prepare_manifest(request: DaytodayRequest, setup: _Setup) -> set[TrialKey]:
    require_manifest_framing(request.eval_root)
    all_keys = manifest_keys(request.eval_root)
    guard_fixture_hash(
        request.eval_root,
        DAYTODAY_HARNESS,
        DAYTODAY_FIXTURE_TREE_SHA256,
        any(each_key[0] == DAYTODAY_HARNESS for each_key in all_keys),
    )
    for each_record in setup.all_record_arms:
        for each_removed in remove_orphan_records(
            request.eval_root, each_record, all_keys
        ):
            summary_logger.info("removed orphan records file %s", each_removed)
    return all_keys


def _run_locked(request: DaytodayRequest, setup: _Setup, seams: DaytodaySeams) -> int:
    account_digest = _require_account(request.account_digest)
    source_commit = (
        None if seams.source_check is None else seams.source_check(request.eval_root)
    )
    run_start = _RunStart(_require_version(seams), *_code_digests())
    pinned_config = _pinned_user_config(seams, account_digest)
    all_frozen = _require_preregistered(
        request,
        setup,
        _Terms(
            account_digest,
            run_start.cli_version,
            pinned_config,
            run_start.runner_digest,
            run_start.grader_digest,
            request.order_seed,
        ),
    )
    all_keys = _prepare_manifest(request, setup)
    context = _TrialContext(
        eval_root=request.eval_root,
        setup=setup,
        seams=seams,
        scratch_root=request.run_directory / SCRATCH_DIRECTORY_NAME,
        pinned_account_digest=account_digest,
        pinned_user_config_digest=pinned_config,
        is_committed=True,
    )
    log_path = request.run_directory / RUN_LOG_FILE_NAME

    def is_done(record: Arm, task: Task, trial_id: str) -> bool:
        return is_trial_done(
            request.eval_root, all_keys, record, task.task_id, trial_id
        )

    def sink(record: Arm, trial: _GradedTrial) -> None:
        _commit(context, record, trial, all_frozen, source_commit)

    tally = _run_schedule(
        context,
        _scheduled(setup, setup.suite.trials_per_task_per_arm, request.order_seed),
        is_done,
        partial(_require_unchanged, seams, run_start),
        sink,
        _no_trial_end,
        log_path,
    )
    _log_tally(tally, log_path)
    if tally.count_by_status[WRITTEN_STATUS]:
        summary_logger.info(REBUILD_REMINDER)
    return _tally_exit_code(tally)


def _no_trial_end(
    record: Arm,
    task: Task,
    trial_id: str,
    state: _TrialState,
    trial: _GradedTrial | None,
) -> None:
    del record, task, trial_id, state, trial


def _run(request: DaytodayRequest, seams: DaytodaySeams) -> int:
    _require_grader_interpreter(seams)
    setup = _setup(request)
    with held_run_locks(request.lock_directory, setup.all_record_arms):
        return _run_locked(request, setup, seams)


def run_daytoday_suite(request: DaytodayRequest, seams: DaytodaySeams) -> int:
    """Run every missing trial of the named day-to-day arms at one ladder step under the step's pre-registration.

    Args:
        request: The step, arms, task, seed, pinned account, run directory and lock directory.
        seams: The grader interpreter, launcher, grader, version probe, configuration readers, checkout reader, sleep and clock.

    Returns:
        The exit code the module docstring lists.
    """
    return _exit_code(lambda: _run(request, seams), request.eval_root)


def repository_root(eval_root: Path) -> Path:
    """Return the checkout that holds the eval root.

    Args:
        eval_root: The eval root.

    Returns:
        The nearest folder at or above the eval root that holds ``.git``, else the eval root.
    """
    resolved = eval_root.resolve()
    for each_folder in (resolved, *resolved.parents):
        if (each_folder / REPOSITORY_MARKER_NAME).exists():
            return each_folder
    return resolved


def _pilot_directory(request: DaytodayRequest) -> Path:
    if request.pilot_directory is None:
        raise TrialRunFatal("a pilot names --pilot-out")
    pilot_directory = request.pilot_directory.resolve()
    checkout = repository_root(request.eval_root)
    if pilot_directory == checkout or pilot_directory.is_relative_to(checkout):
        raise TrialRunFatal(
            f"--pilot-out {request.pilot_directory} is inside the repository; a pilot writes outside it"
        )
    return pilot_directory


def _copy_if_present(source: Path, destination: Path) -> None:
    if source.is_file():
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)


def _pilot_trial_directory(
    pilot_directory: Path, record: Arm, task: Task, trial_id: str
) -> Path:
    return pilot_directory / record.arm / task.task_id / trial_id


def _write_pilot_files(
    trial_directory: Path, state: _TrialState, trial: _GradedTrial | None
) -> None:
    trial_directory.mkdir(parents=True, exist_ok=True)
    if state.launch is not None:
        _copy_if_present(
            state.launch.stream_path, trial_directory / PILOT_STREAM_FILE_NAME
        )
    transcripts = trial_directory / PILOT_TRANSCRIPTS_DIRECTORY_NAME
    for each_index, each_path in enumerate(state.all_transcript_paths):
        is_main = (
            each_index == 0
            and state.all_log_fields.get("main_transcript_found") is True
        )
        destination = (
            transcripts / PILOT_MAIN_TRANSCRIPT_FILE_NAME
            if is_main
            else transcripts / PILOT_SUBAGENTS_DIRECTORY_NAME / each_path.name
        )
        _copy_if_present(each_path, destination)
    if trial is None:
        return
    (trial_directory / PILOT_RECORDS_FILE_NAME).write_text(
        render_records(list(trial.extraction.all_records)),
        encoding=TEXT_ENCODING,
        newline=LINE_TERMINATOR,
    )
    (trial_directory / PILOT_SUMMARY_FILE_NAME).write_text(
        trial.extraction.summary_line(), encoding=TEXT_ENCODING, newline=LINE_TERMINATOR
    )
    (trial_directory / PILOT_GRADE_FILE_NAME).write_text(
        json.dumps({OUTCOME_KEY: trial.outcome}) + LINE_TERMINATOR,
        encoding=TEXT_ENCODING,
        newline=LINE_TERMINATOR,
    )


def _pilot_is_done(
    pilot_directory: Path, record: Arm, task: Task, trial_id: str
) -> bool:
    return (
        _pilot_trial_directory(pilot_directory, record, task, trial_id)
        / PILOT_GRADE_FILE_NAME
    ).is_file()


def _ignore_graded(record: Arm, trial: _GradedTrial) -> None:
    del record, trial


def _write_pilot_trial(
    pilot_directory: Path,
    record: Arm,
    task: Task,
    trial_id: str,
    state: _TrialState,
    trial: _GradedTrial | None,
) -> None:
    _write_pilot_files(
        _pilot_trial_directory(pilot_directory, record, task, trial_id), state, trial
    )


def _pilot(request: DaytodayRequest, seams: DaytodaySeams) -> int:
    pilot_directory = _pilot_directory(request)
    _require_grader_interpreter(seams)
    setup = _setup(request)
    version_text = _require_version(seams)
    pinned_config = (
        None
        if request.account_digest is None
        else _pinned_user_config(seams, request.account_digest)
    )
    summary_logger.info(
        "pilot: %s, claude %s, account %s, user config %s; no pre-registration is read,"
        " and nothing under the eval root changes except the git-ignored generated"
        " fixture under harness_suites/ when it is first built",
        pilot_directory,
        version_text,
        request.account_digest or "chosen by the broker",
        pinned_config or "read per trial",
    )
    context = _TrialContext(
        eval_root=request.eval_root,
        setup=setup,
        seams=seams,
        scratch_root=request.run_directory / SCRATCH_DIRECTORY_NAME,
        pinned_account_digest=request.account_digest,
        pinned_user_config_digest=None,
        is_committed=False,
    )
    log_path = pilot_directory / PILOT_RUN_LOG_FILE_NAME
    tally = _run_schedule(
        context,
        _scheduled(setup, request.pilot_trial_count, request.order_seed),
        partial(_pilot_is_done, pilot_directory),
        _no_launch_check,
        _ignore_graded,
        partial(_write_pilot_trial, pilot_directory),
        log_path,
    )
    _log_tally(tally, log_path)
    return _tally_exit_code(tally)


def _no_launch_check() -> None:
    return None


def pilot_daytoday_suite(request: DaytodayRequest, seams: DaytodaySeams) -> int:
    """Run selected day-to-day trials without a pre-registration and write only under ``--pilot-out``.

    Args:
        request: The step, arms, task, seed, optional account, pilot folder and trial count.
        seams: The grader interpreter, launcher, grader, version probe, configuration readers, sleep and clock.

    Returns:
        0 when every trial graded; 1 when a trial is missing; 2 when an input is
        refused or the folder sits inside the repository; 3 on a filesystem error;
        5 to 8 on a broker stop; 9 on a grader stop.
    """
    return _exit_code(lambda: _pilot(request, seams), request.eval_root)
