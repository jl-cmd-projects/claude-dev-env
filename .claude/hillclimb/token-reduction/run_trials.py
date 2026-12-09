"""Run headless Claude Code trials of one arm and record their usage.

::

    python run_trials.py --arm baseline --trials 5 [--task-id <id>] [--direct] [--seed N] [--dry-run]
    python run_trials.py --arm baseline --arm no-mcp-servers --trials 5 --interleave [...]
    python run_trials.py --arm baseline --trials 5 --recollect fix-chargeback-parsing:t5 [--direct] [--seed N]
    python run_trials.py --arm baseline --trials 5 [--recollect TASK:TRIAL] --account-digest 0d6e4079e367
    python run_trials.py --arm baseline --arm no-mcp-servers --interleave --trials 5 --account-digest 0d6e4079e367 --supersede-stale [--dry-run]
    python run_trials.py --arm baseline --arm no-mcp-servers --interleave --trials 5 --account-digest 0d6e4079e367 --write-preregistration
    python run_trials.py --arm baseline-s1 --arm no-mcp-servers-s1 --interleave --ladder-step 1 --trials 5 --account-digest 0d6e4079e367
    python run_trials.py --suite codex-cli --ladder-step 1 --account-digest 0d6e4079e367 [--dry-run]

A command line with ``--suite`` runs a harness suite through
``trial_support.suite_cli``. It keeps the same exit-code contract and names no
arm of ``arms.json``. The suite modules load with ``importlib``, so the Claude
Code ``runner_digest`` leaves them out.

Trials run trial-major: every task's ``t1``, then every task's ``t2``, with the
task order of trial ``tK`` shuffled by ``random.Random(seed + K)``. The seed
defaults to 20261205 and is logged. ``--interleave`` runs two or more arms in
one pass: inside each trial index every task runs once per arm, back to back,
in an arm order drawn from the same seeded generator (``order.interleaved_order``),
so the arms share time of day and service conditions. Every named arm's lock
is taken before the first launch.

Before the first launch the runner checks the manifest's framing and rows,
takes the arm's advisory lock under the system temporary directory, runs the
meter preflight of a brokered run, and then removes each records file of the
arm that no manifest row names, logging each removal. A preflight refusal
therefore changes no records file. A run with no preflight (direct, or every
trial present) removes orphan records files the same way.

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

``--recollect TASK:TRIAL`` re-collects one committed trial of one arm. Under
the arm's run lock it removes that trial's manifest row, records file and
provenance line (``trial_support.recollect``), then runs the arm for that
task only, so the trial goes through the same launch, grading, builder check
and commit as any other. The trial id must be one of ``t1`` to ``tN``, and
the manifest must hold exactly one row for it. It takes one ``--arm`` and no
``--interleave`` or ``--dry-run``.

Once the arms' locks are held, and before any input past ``arms.json`` is
read, a live run reads the checkout it starts from
(``trial_support.checkout.clean_checkout_commit``): the HEAD commit of the
git checkout holding the eval root, refused with exit 2 when a run input
(``arms.json``, ``tasks.json``, ``fixture/``, ``grade.py``,
``grade_support/``, ``token_table_support/``, ``trial_support/``,
``comparison_support/``, ``preregistration/``, ``shipped_arms.json``,
``harness_suites/``, ``harness_launchers/``, ``harness_extractors/``,
``run_trials.py``, ``extract_usage.py``, and the launcher's session and launch modules beside
the eval root, ``session_eval_support/`` and ``rules_eval_support/``) is
modified, staged, deleted or untracked. Each
committed trial's provenance line and the run log's ``run`` entry record that
commit as ``source_commit``. Records and tables are not guarded, so a resumed
run starts from a checkout holding the records the last run wrote.

Then, when a pre-registration file under ``preregistration/<harness>/`` names an arm of the run
(``trial_support.preregistration``), every frozen input must equal it: the
runner and grader digests (read once at run start, before the checkout
check, and recorded on each trial), the decision-rule digest, the SHA-256 of ``tasks.json``, the
fixture hash, ``--trials``, ``--seed``, ``--account-digest``, and each arm's
``arm_digest``, the arm listed, and the run's arm names equal to the ones
it lists in ``run_arms``. A file written by the command line also pins
``claude --version`` and the Claude Code user configuration digest of the
pinned account (``trial_support.claude_user_config``); the run reads that
digest at the start and before each launch, records it on each trial, and
stops with exit 2 when it changes. A difference, an unlisted arm, or a missing file
under ``--supersede-stale``, refuses the run with exit 2 before any record
changes. Such a pre-registered run also refuses, exit 2, when
``claude --version`` gives no answer, or, without ``--supersede-stale``, when
a named arm holds a stale record (see below), such as one from another Claude
Code version, so a compared pair never counts a trial the pre-registration
does not govern. ``--write-preregistration`` writes that file for the named
arms from a clean checkout (``--account-digest`` required) and exits. A named
arm that already holds trials the file would count (records whose digests
match) is listed in ``prior_trial_counts`` when it is the ``baseline`` arm or
another file of its step lists it; any other such arm refuses the writer,
exit 2, since a pre-registration comes before the first trial it governs.
The writer also refuses, exit 2, to replace an existing file when one of its
arms, the baseline included, holds more such trials than that file's
``prior_trial_counts``, and when a file of its step that shares an arm pins
another account, decision digest, seed or trials per task.

``--supersede-stale`` (with ``--account-digest``, without ``--recollect`` or
``--task-id``) re-collects every stale record of the named arms
(``trial_support.supersede``): a manifest row whose provenance line is
missing, lacks ``account_digest``, ``arm_digest``, ``grader_digest``,
``claude_version`` or ``user_config_digest`` (an older line may lack
``runner_digest`` and ``source_commit``), or holds one of those or
``runner_digest`` that differs from the pinned digest, the arm's current
``arm_digest``, the runner's ``grader_digest`` or ``runner_digest``, this
run's ``claude --version``, or this run's Claude Code user configuration
digest (the last two left out by the dry run, which starts no ``claude`` and
reads no configuration). After the meter preflight
and before the first launch, under the arms' locks, the runner removes each
arm's stale rows, records files and run log lines, logging each, then runs
every missing trial through the normal path. A record whose digests match is
never touched, so a second invocation after a kill removes nothing it wrote
and runs only what is missing. ``--dry-run`` lists the records it would
remove and the trials it would run. A fixture change makes every record
stale through ``grader_digest``, but the fixture hash guard refuses such a run
first (exit 2): grading inputs stay frozen for a comparison.

``--ladder-step K`` names the model-ladder step of the run
(``trial_support.ladder``). An arm with ``ladder_step`` K in ``arms.json`` is
named ``<arm>-sK``. A run of ladder arms needs ``--ladder-step`` equal to their
step, and every arm's model and effort must equal what ``ladder.json`` names
for that step and harness. A run whose arms mix steps, or mix ladder arms with
other arms, is refused with exit 2. Each step's arms keep their own records,
so ``--supersede-stale`` on one step never touches another step's records.

A brokered launch runs the account broker of this checkout,
``packages/claude-dev-env/scripts/account_broker.py``, and each committed
trial's provenance line records its ``broker_digest``.

``--account-digest D`` (12 lowercase hex digits, the ``account_digest`` a
provenance line records) pins every brokered launch: the broker argv gains
``--account-digest D``, so the broker runs only on that account and waits
when that account has no room. It takes no ``--direct``. With or without it, a trial
is discarded before grading, labeled ``account-mismatch``, when its account
differs from ``D`` or from the one account the arm's other committed trials
share, or when those trials already name two accounts. It writes no row,
records or provenance line, so it stays missing.

A brokered run (no ``--direct``) with a trial to launch first runs the meter
preflight (``trial_support.meter_preflight``): it starts the same broker
command a trial starts, pinned the same way, around a child that does
nothing, until the broker chooses the account. A meter the broker could not
read is read again after a bounded backoff. When no read succeeds, the run
stops with runner exit 5, 6 or 7 before any trial starts and before any
records file changes, so no trial is recorded as
``broker-wait`` for want of a first meter reading. Under ``--recollect`` the
preflight runs after the runner checks that it can remove the trial (one
manifest row, LF-only files) and before it removes the trial.

Each brokered trial's non-zero broker exit is labeled by its cause
(``trial_support.broker_refusal``) from the report's structured fields, never
its reason text::

    the broker refused before claude started (no attempt event ran claude):
      broker-wait-meter-unread       wait broker_refusal.wait_seconds (after an HTTP 429, until the
                                     broker's retry_at plus a margin), then launch the same trial
                                     again, up to METER_PREFLIGHT_READ_ATTEMPTS launches; then stop, exit 5
      broker-sign-in-refused         stop at once, exit 7
      broker-wait-no-room,
      broker-wait-outside-roster-spent  stop at once, exit 6
      any other refusal              stop at once, exit 5
    claude ran:
      broker-model-blocked           record the failed trial, then stop, exit 8
      broker-sign-in-refused         record the failed trial, then stop, exit 7
      broker-usage-limited           record the failed trial, then stop, exit 6 (a usage limit, or an
                                     account block, which the broker records the same way)
      any other label                record the failed trial and go on

A refused launch writes no trial entry in the run log and nothing in the
eval root: the run log gets a ``broker_refusal`` entry for each refused
launch instead, and the summary names the trial the run stopped at and how
many scheduled trials it did not launch. A stop ends every arm of an
interleaved run. Trials written before the stop stay.

``--dry-run`` reads the tasks, the arms, the manifest, the fixture hash guard
and the ``claude`` launcher path, prints the seed, every planned
``(task, trial)`` in launch order with ``run``, ``skip`` or ``blocked``, the
argv each trial starts, and each trial's resolved model, effort, model family
and assembled prompt size and digest, then exits. It launches nothing, runs
no meter preflight and writes nothing, not even the run directory.

Runner exit codes, one meaning each. They are the runner's own; the account
broker's exit codes are a separate contract that the runner reads, labels
and never passes through (``broker exit 6`` is an unknown or ambiguous
digest, ``runner exit 6`` is spent quota)::

    0  every requested trial is present
    1  a trial is missing; run the same command again to resume
    2  an input file, the manifest's contents, an arm, the task id or the
       fixture hash is refused, a run input does not parse as Python
       (between launches too; trials written stay),
       another runner holds a named arm's lock,
       the checkout differs from HEAD in a run input or is no checkout,
       claude --version changed during the run (trials written stay), the
       run differs from its comparison's pre-registration, or
       --supersede-stale has no pinned account or no pre-registration, or
       the arms are not one model-ladder step that --ladder-step names
    3  a filesystem error stopped the run: an OSError while the runner reads
       trials.jsonl, or creates, opens, locks, writes, swaps in or removes a
       file or directory it owns (a lock file, a records file or its
       directory, a run log, trials.jsonl, the fixture hash, an orphan
       records file); fix the named path, then run again
    4  a trial ran on an account other than --account-digest or the arm's
       established account and was discarded; it is missing, and the run
       ends 4 even when other trials are missing too
    5  RUNNER_NO_METER_READING_EXIT_CODE: no meter reading, at the meter
       preflight or before a trial's claude started: the meter stayed
       unread (such as an HTTP 429 rate limit) through every read or
       launch, the digest names no roster account or more than one (broker
       exit 6), every account was unusable for no reported cause, the broker
       report is malformed, or the broker failed or ran past its timeout
    6  RUNNER_QUOTA_SPENT_EXIT_CODE: the account has no room (quota spent), at
       the preflight or at a trial's launch, or claude hit a usage limit or
       an account block; run again after the reset the last line names, when
       the broker knows one
    7  RUNNER_SIGN_IN_REJECTED_EXIT_CODE: the broker reports the account signed
       out (``signed_out`` on every unread meter: HTTP 401 or 403, or no
       usable token) or claude reported a sign-in failure, at the preflight
       or at a trial's launch; the run stopped at once; sign the account in
       again
    8  RUNNER_MODEL_BLOCKED_EXIT_CODE: the account refused the arm's model
       without usage credits (``model_blocked``); the run stopped at once
    9  RUNNER_GRADER_STOP_EXIT_CODE: the grader could not vouch for a grade
       (``grader-integrity``: a watched file changed, or a child could not
       run restricted; ``grader-input``: an input it grades from is unusable);
       the run stopped at once and that trial wrote nothing

Runner exits 5 to 9 stop the run: no further trial launches, and each
outranks exits 4 and 1. Trials written before the stop stay.

An ``OSError`` never reaches the interpreter's default exit 1, so exit 1
always means missing trials. An ``OSError`` inside one trial's private
temporary workspace, its grading or its clean room stays that trial's
failure, exit 1, because the next run starts a fresh one.
"""

from __future__ import annotations

import argparse
import importlib
import json
import logging
import platform
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from functools import partial
from pathlib import Path

from token_table_support.config.constants import LINE_TERMINATOR, TEXT_ENCODING
from token_table_support.console import escape_unencodable_stdout
from trial_support.broker_refusal import wait_seconds
from trial_support.checkout import clean_checkout_commit
from trial_support.claude_user_config import live_claude_config_digest
from trial_support.config.constants import (
    ACCOUNT_DIGEST_PATTERN,
    ACCOUNT_MISMATCH_EXIT_CODE,
    BROKER_DIGEST_KEY,
    BROKER_REFUSAL_LOG_KIND,
    DEFAULT_ORDER_SEED,
    DIRECT_ACCOUNT_KEY,
    EVAL_ROOT,
    FAILED_STATUS,
    FAILURE_ACCOUNT_MISMATCH,
    FILESYSTEM_FATAL_EXIT_CODE,
    GRADER_MODULE_NAME,
    INVALID_INPUT_EXIT_CODE,
    METER_PREFLIGHT_LOG_KIND,
    METER_PREFLIGHT_READ_ATTEMPTS,
    MINIMUM_INTERLEAVED_ARMS,
    MISSING_TRIALS_EXIT_CODE,
    REBUILD_REMINDER,
    RECOLLECT_SEPARATOR,
    REFUSED_STATUS,
    REPOSITORY_BROKER_SCRIPT,
    RUN_DIRECTORY_PREFIX,
    RUN_LOG_FILE_NAME,
    RUNNER_GRADER_STOP_EXIT_CODE,
    RUNNER_NO_METER_READING_EXIT_CODE,
    SESSION_TIMEOUT_SECONDS,
    SKIPPED_STATUS,
    SUCCESS_EXIT_CODE,
    SUMMARY_LOGGER_NAME,
    TEXT_NEWLINE,
    TRIAL_ID_PREFIX,
    WRITTEN_STATUS,
)
from trial_support.config.run_guard_constants import (
    FAILURE_LAUNCH_INPUTS_CHANGED,
    SOURCE_COMMIT_KEY,
    SUITE_CLI_MODULE_NAME,
    SUPERSEDE_LOG_KIND,
)
from trial_support.definitions import Arm, Task, TrialItemBlocked, TrialRunFatal
from trial_support.dry_run import dry_run_arm, dry_run_arms
from trial_support.ladder import require_one_step
from trial_support.launcher import Launcher, probe_claude_version, session_launcher
from trial_support.manifest import TrialKey, is_trial_done
from trial_support.meter_preflight import (
    MeterPreflight,
    MeterPreflightRunFatal,
    live_meter_preflight,
    require_meter_reading,
)
from trial_support.order import interleaved_order, trial_order
from trial_support.platform_seam import resolve_claude
from trial_support.preflight import held_run_locks, remove_orphan_records
from trial_support.preregistration import (
    PreregistrationTerms,
    arms_comparison_path,
    governed_arms,
    has_preregistration,
    require_preregistration,
    write_preregistration,
)
from trial_support.provenance import (
    RunContext,
    broker_digest,
    grader_digest,
    runner_digest,
)
from trial_support.recollect import remove_trial, require_removable
from trial_support.run_inputs import RunInputs, RunSettings, read_arms, read_inputs
from trial_support.suite_flag import is_suite_command
from trial_support.supersede import (
    remove_stale,
    require_no_stale,
    require_pinned_account,
    stale_trials,
    without_stale,
)
from trial_support.treatments import arm_digest
from trial_support.trial import (
    Grader,
    GraderRunStop,
    RunPlan,
    TrialReport,
    execute_trial,
)

summary_logger = logging.getLogger(SUMMARY_LOGGER_NAME)

__all__ = ["default_grader", "dry_run_arm", "dry_run_arms", "main", "run_arm", "run_arms"]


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


def _trial_log_fields(report: TrialReport, all_arm_label_fields: dict[str, str]) -> dict[str, object]:
    return {
        "kind": "trial",
        **all_arm_label_fields,
        "task_id": report.task_id,
        "trial_id": report.trial_id,
        "status": report.status,
        "failure": report.failure_label,
        "detail": report.failure_detail,
        **report.log_fields,
    }


def _scheduled_trials(
    all_prepared: list[tuple[RunPlan, RunInputs]], trial_count: int, order_seed: int, is_interleaved: bool
) -> list[tuple[RunPlan, RunInputs, Task, str]]:
    if not is_interleaved:
        ((plan, inputs),) = all_prepared
        return [
            (plan, inputs, each_task, each_trial_id)
            for each_task, each_trial_id in trial_order(inputs.all_tasks, trial_count, order_seed)
        ]
    prepared_by_name = {each_plan.arm.arm: (each_plan, each_inputs) for each_plan, each_inputs in all_prepared}
    first_inputs = all_prepared[0][1]
    return [
        (*prepared_by_name[each_arm_name], each_task, each_trial_id)
        for each_arm_name, each_task, each_trial_id in interleaved_order(
            first_inputs.all_tasks, list(prepared_by_name), trial_count, order_seed
        )
    ]


@dataclass(frozen=True)
class RunStop:
    arm_name: str
    report: TrialReport
    exit_code: int
    unlaunched_count: int


def _refusal_log_fields(
    report: TrialReport, all_arm_label_fields: dict[str, str], launch_number: int, wait_seconds_planned: float | None
) -> dict[str, object]:
    return {
        "kind": BROKER_REFUSAL_LOG_KIND,
        **all_arm_label_fields,
        "task_id": report.task_id,
        "trial_id": report.trial_id,
        "launch": launch_number,
        "failure": report.failure_label,
        "detail": report.failure_detail,
        "exit_code": report.log_fields.get("exit_code"),
        "wait_seconds": wait_seconds_planned,
    }


def _execute_with_broker_waits(
    plan: RunPlan,
    task: Task,
    trial_id: str,
    waits: MeterPreflight,
    log_path: Path,
    all_arm_label_fields: dict[str, str],
    launch_check: Callable[[], None],
) -> TrialReport:
    launch_number = 1
    launch_check()
    report = execute_trial(plan, task, trial_id)
    while (
        report.status == REFUSED_STATUS
        and report.refusal is not None
        and report.refusal.is_waitable
        and launch_number < METER_PREFLIGHT_READ_ATTEMPTS
    ):
        delay_seconds = wait_seconds(launch_number - 1, report.refusal.all_decision_fields, waits.clock())
        _append_log(log_path, _refusal_log_fields(report, all_arm_label_fields, launch_number, delay_seconds))
        summary_logger.info(
            "%s %s: launch %d of %d refused: %s: %s; launching again in %.0f s",
            task.task_id, trial_id, launch_number, METER_PREFLIGHT_READ_ATTEMPTS,
            report.failure_label, report.failure_detail, delay_seconds,
        )
        waits.sleep(delay_seconds)
        launch_number += 1
        launch_check()
        report = execute_trial(plan, task, trial_id)
    if report.status == REFUSED_STATUS:
        _append_log(log_path, _refusal_log_fields(report, all_arm_label_fields, launch_number, None))
    return report


def _stop_exit_code(report: TrialReport) -> int | None:
    if report.refusal is None:
        return None
    if report.status == REFUSED_STATUS:
        return report.refusal.runner_exit_code or RUNNER_NO_METER_READING_EXIT_CODE
    return report.refusal.runner_exit_code


def _require_unchanged_launch_inputs(
    version_probe: Callable[[], str | None],
    run_start: RunStart,
    config_check: Callable[[], str | None] | None = None,
) -> None:
    current_config = None if config_check is None else config_check()
    if config_check is not None and current_config is None:
        raise TrialRunFatal(
            "cannot read the Claude Code user configuration before a launch (user_config_digest);"
            " the trials written so far stay; run again once the broker lists the account and its files read"
        )
    if config_check is not None and current_config != run_start.user_config_digest:
        raise TrialRunFatal(
            "the Claude Code user configuration changed during the run (user_config_digest);"
            " the trials written so far stay; run again"
        )
    current_claude_version = version_probe()
    if current_claude_version != run_start.claude_version:
        raise TrialRunFatal(
            f"claude --version changed during the run from {run_start.claude_version!r} to {current_claude_version!r};"
            " the trials written so far stay; run again"
        )
    try:
        current_digests = (runner_digest(), grader_digest())
    except SyntaxError as error:
        raise TrialRunFatal(
            f"{error.filename} does not parse during the run: {error.msg}; the trials written so far stay; run again"
        ) from error
    if current_digests != (run_start.runner_digest, run_start.grader_digest):
        raise TrialRunFatal(
            f"the runner or grader code on disk changed during the run (runner_digest, grader_digest"
            f" {run_start.runner_digest} {run_start.grader_digest} to {current_digests[0]} {current_digests[1]});"
            " the trials written so far stay; run again"
        )


def _run_every_trial(
    all_scheduled: list[tuple[RunPlan, RunInputs, Task, str]],
    log_path: Path,
    is_interleaved: bool,
    waits: MeterPreflight,
    launch_check: Callable[[], None],
) -> tuple[list[tuple[str, TrialReport]], RunStop | None]:
    all_reports: list[tuple[str, TrialReport]] = []
    for each_index, (each_plan, each_inputs, each_task, each_trial_id) in enumerate(all_scheduled):
        all_arm_label_fields = {"arm": each_plan.arm.arm} if is_interleaved else {}
        each_report = _finished_or_blocked(each_plan, each_inputs.all_keys, each_task, each_trial_id)
        try:
            each_report = each_report or _execute_with_broker_waits(
                each_plan, each_task, each_trial_id, waits, log_path, all_arm_label_fields, launch_check
            )
        except GraderRunStop:
            raise
        except TrialRunFatal as changed_inputs:
            stopped_report = TrialReport(each_task.task_id, each_trial_id, FAILED_STATUS, FAILURE_LAUNCH_INPUTS_CHANGED, str(changed_inputs))
            return all_reports, RunStop(each_plan.arm.arm, stopped_report, INVALID_INPUT_EXIT_CODE, len(all_scheduled) - each_index)
        is_refused = each_report.status == REFUSED_STATUS
        if not is_refused:
            all_reports.append((each_plan.arm.arm, each_report))
            _append_log(log_path, _trial_log_fields(each_report, all_arm_label_fields))
        stop_exit_code = _stop_exit_code(each_report)
        if stop_exit_code is not None:
            unlaunched_count = len(all_scheduled) - each_index - (0 if is_refused else 1)
            return all_reports, RunStop(each_plan.arm.arm, each_report, stop_exit_code, unlaunched_count)
    return all_reports, None


def _run_log_fields(inputs: RunInputs, context: RunContext, all_interleaved_arms: list[str]) -> dict[str, object]:
    interleave_fields = {"interleaved_arms": sorted(all_interleaved_arms)} if all_interleaved_arms else {}
    source_fields = {SOURCE_COMMIT_KEY: context.source_commit} if context.source_commit is not None else {}
    return {
        "kind": "run",
        "started": datetime.now(timezone.utc).isoformat(),
        "harness": inputs.arm.harness,
        "arm": inputs.arm.arm,
        "arm_digest": arm_digest(inputs.arm),
        "claude_version": context.claude_version,
        "platform_system": platform.system(),
        "platform_release": platform.release(),
        "python_version": sys.version,
        "fixture_sha256": inputs.fixture_hash,
        "production_paths": list(inputs.production_paths),
        "order_seed": context.order_seed,
        "is_direct": context.is_direct,
        BROKER_DIGEST_KEY: DIRECT_ACCOUNT_KEY if context.is_direct else broker_digest(),
        **interleave_fields,
        **source_fields,
    }


def _log_summary(
    all_reports: list[tuple[str, TrialReport]], log_path: Path, is_interleaved: bool, run_stop: RunStop | None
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
                "  missing %s%s %s: %s: %s",
                f"{each_arm_name} " if is_interleaved else "",
                each_report.task_id,
                each_report.trial_id,
                each_report.failure_label,
                each_report.failure_detail,
            )
    if run_stop is not None:
        summary_logger.info(
            "stopped at %s%s %s: %s: %s; %d scheduled trials not launched; exit %d",
            f"{run_stop.arm_name} " if is_interleaved else "",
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


def _prepared_plans(
    settings: RunSettings, all_arms: list[Arm], all_inputs: list[RunInputs], all_plan_parts: tuple[RunContext, Launcher, Grader, Path]
) -> list[tuple[RunPlan, RunInputs]]:
    context, launcher, grader, run_directory = all_plan_parts
    all_interleaved_arms = [each_arm.arm for each_arm in all_arms] if len(all_arms) > 1 else []
    all_prepared: list[tuple[RunPlan, RunInputs]] = []
    for each_arm, each_inputs in zip(all_arms, all_inputs):
        _append_log(run_directory / RUN_LOG_FILE_NAME, _run_log_fields(each_inputs, context, all_interleaved_arms))
        each_plan = RunPlan(
            eval_root=settings.eval_root,
            fixture_directory=each_inputs.fixture_directory,
            fixture_hash=each_inputs.fixture_hash,
            production_paths=each_inputs.production_paths,
            run_directory=run_directory,
            arm=each_arm,
            context=context,
            timeout_seconds=SESSION_TIMEOUT_SECONDS,
            launcher=launcher,
            grader=grader,
        )
        all_prepared.append((each_plan, each_inputs))
    return all_prepared


def _has_pending_trial(all_scheduled: list[tuple[RunPlan, RunInputs, Task, str]]) -> bool:
    return any(
        _finished_or_blocked(each_plan, each_inputs.all_keys, each_task, each_trial_id) is None
        for each_plan, each_inputs, each_task, each_trial_id in all_scheduled
    )


def _require_meter(settings: RunSettings, meter_preflight: MeterPreflight, run_directory: Path) -> None:
    log_path = run_directory / RUN_LOG_FILE_NAME
    all_log_fields: dict[str, object] = {"kind": METER_PREFLIGHT_LOG_KIND, "account_digest": settings.account_digest}
    try:
        read_count = require_meter_reading(meter_preflight, run_directory, settings.account_digest)
    except MeterPreflightRunFatal as refusal:
        _append_log(log_path, {**all_log_fields, "exit_code": refusal.exit_code, "detail": refusal.message})
        raise
    _append_log(log_path, {**all_log_fields, "exit_code": SUCCESS_EXIT_CODE, "reads": read_count})


def _recollect(
    settings: RunSettings, all_arms: list[Arm], recollect_trial_id: str, meter_check: Callable[[], None] | None
) -> None:
    (arm,) = all_arms
    read_inputs(settings.eval_root, arm, settings.task_id)
    all_planned_ids = {f"{TRIAL_ID_PREFIX}{each_index}" for each_index in range(1, settings.trial_count + 1)}
    if settings.task_id is None or recollect_trial_id not in all_planned_ids:
        raise TrialRunFatal(
            f"--recollect needs a task and a trial id from {TRIAL_ID_PREFIX}1 to"
            f" {TRIAL_ID_PREFIX}{settings.trial_count}, got {settings.task_id!r} {recollect_trial_id!r}"
        )
    require_removable(settings.eval_root, arm, settings.task_id, recollect_trial_id)
    if meter_check is not None:
        meter_check()
    for each_changed in remove_trial(settings.eval_root, arm, settings.task_id, recollect_trial_id):
        summary_logger.info("recollect %s %s: removed from %s", settings.task_id, recollect_trial_id, each_changed)


ConfigProbe = Callable[[str | None, bool], str | None]


@dataclass(frozen=True)
class RunStart:
    claude_version: str | None
    runner_digest: str
    grader_digest: str
    user_config_digest: str | None = None


def _probed_config(config_check: Callable[[], str | None] | None) -> str | None:
    if config_check is None:
        return None
    config_digest = config_check()
    if config_digest is None:
        raise TrialRunFatal(
            "cannot read the Claude Code user configuration of the run's account;"
            " the broker lists no single account with that digest, or a file cannot be read"
        )
    return config_digest


def _planned_inputs(settings: RunSettings, all_arms: list[Arm], run_start: RunStart) -> list[RunInputs]:
    all_inputs = [read_inputs(settings.eval_root, each_arm, settings.task_id) for each_arm in all_arms]
    if not settings.is_superseding:
        return all_inputs
    pinned_digest = require_pinned_account(settings.account_digest, settings.is_direct)
    return [
        without_stale(
            each_inputs,
            stale_trials(
                settings.eval_root, each_arm, pinned_digest, run_start.grader_digest, run_start.claude_version,
                run_start.runner_digest, run_start.user_config_digest,
            ),
        )
        for each_arm, each_inputs in zip(all_arms, all_inputs)
    ]


def _supersede(settings: RunSettings, all_arms: list[Arm], log_path: Path, run_start: RunStart) -> None:
    pinned_digest = require_pinned_account(settings.account_digest, settings.is_direct)
    for each_arm in all_arms:
        all_removed, all_changed = remove_stale(
            settings.eval_root, each_arm, pinned_digest, run_start.grader_digest, run_start.claude_version,
            run_start.runner_digest, run_start.user_config_digest,
        )
        for each_stale in all_removed:
            summary_logger.info(
                "supersede: removed %s %s %s: %s", each_arm.arm, each_stale.task_id, each_stale.trial_id, each_stale.reason
            )
        if all_changed:
            _append_log(
                log_path,
                {
                    "kind": SUPERSEDE_LOG_KIND,
                    "arm": each_arm.arm,
                    "removed": [[each.task_id, each.trial_id, each.reason] for each in all_removed],
                    "changed": all_changed,
                },
            )


def _require_run_terms(
    settings: RunSettings,
    all_arms: list[Arm],
    source_check: Callable[[Path], str] | None,
    is_recollect: bool,
    run_start: RunStart,
) -> str | None:
    if settings.is_superseding:
        require_pinned_account(settings.account_digest, settings.is_direct)
    ladder_line = require_one_step(all_arms, settings.ladder_step)
    if ladder_line is not None:
        summary_logger.info("ladder: %s", ladder_line)
    source_commit = None if source_check is None else source_check(settings.eval_root)
    terms = PreregistrationTerms(
        settings.trial_count,
        settings.order_seed,
        settings.account_digest,
        is_recollect,
        run_start.runner_digest,
        run_start.grader_digest,
        run_start.claude_version,
        run_start.user_config_digest,
    )
    for each_line in require_preregistration(settings.eval_root, all_arms, terms, settings.is_superseding):
        summary_logger.info("pre-registration: %s", each_line)
    return source_commit


def _require_no_stale_records(settings: RunSettings, all_arms: list[Arm], run_start: RunStart) -> None:
    is_preregistered = has_preregistration(settings.eval_root, all_arms)
    if not is_preregistered or settings.account_digest is None:
        return
    if run_start.claude_version is None:
        raise TrialRunFatal("claude --version gave no answer; a pre-registered run records the Claude Code version")
    if settings.is_superseding:
        return
    require_no_stale(
        settings.eval_root, all_arms, settings.account_digest, run_start.grader_digest, run_start.claude_version,
        run_start.runner_digest, run_start.user_config_digest,
    )


def _run_locked(
    settings: RunSettings,
    all_arms: list[Arm],
    launcher_factory: Callable[[bool], Launcher],
    grader: Grader,
    version_probe: Callable[[], str | None],
    run_directory: Path,
    recollect_trial_id: str | None,
    meter_preflight: MeterPreflight | None,
    source_check: Callable[[Path], str] | None,
    config_probe: ConfigProbe | None = None,
) -> int:
    is_interleaved = len(all_arms) > 1
    is_unpinned = settings.account_digest is None and not settings.is_direct
    config_check = (
        None if config_probe is None or is_unpinned else partial(config_probe, settings.account_digest, settings.is_direct)
    )
    run_runner_digest, run_grader_digest = runner_digest(), grader_digest()
    run_start = RunStart(version_probe(), run_runner_digest, run_grader_digest, _probed_config(config_check))
    source_commit = _require_run_terms(settings, all_arms, source_check, recollect_trial_id is not None, run_start)
    _require_no_stale_records(settings, all_arms, run_start)
    waits = meter_preflight if meter_preflight is not None else live_meter_preflight()
    meter_check = (
        None
        if settings.is_direct or meter_preflight is None
        else partial(_require_meter, settings, meter_preflight, run_directory)
    )
    if recollect_trial_id is not None:
        _recollect(settings, all_arms, recollect_trial_id, meter_check)
        _require_unchanged_launch_inputs(version_probe, run_start, config_check)
        meter_check = None
    all_inputs = _planned_inputs(settings, all_arms, run_start)
    context = RunContext(
        run_start.claude_version, settings.order_seed, settings.is_direct, settings.account_digest, source_commit,
        run_start.runner_digest, run_start.grader_digest, run_start.user_config_digest,
    )
    all_plan_parts = (context, launcher_factory(settings.is_direct), grader, run_directory)
    all_prepared = _prepared_plans(settings, all_arms, all_inputs, all_plan_parts)
    all_scheduled = _scheduled_trials(all_prepared, settings.trial_count, settings.order_seed, is_interleaved)
    if meter_check is not None and _has_pending_trial(all_scheduled):
        meter_check()
    _require_unchanged_launch_inputs(version_probe, run_start, config_check)
    if settings.is_superseding:
        _supersede(settings, all_arms, run_directory / RUN_LOG_FILE_NAME, run_start)
    for each_arm, each_inputs in zip(all_arms, all_inputs):
        for each_removed in remove_orphan_records(settings.eval_root, each_arm, each_inputs.all_keys):
            summary_logger.info("removed orphan records file %s", each_removed)
    launch_check = partial(_require_unchanged_launch_inputs, version_probe, run_start, config_check)
    all_reports, run_stop = _run_every_trial(
        all_scheduled, run_directory / RUN_LOG_FILE_NAME, is_interleaved, waits, launch_check
    )
    _log_summary(all_reports, run_directory / RUN_LOG_FILE_NAME, is_interleaved, run_stop)
    if run_stop is not None:
        return run_stop.exit_code
    if any(each_report.failure_label == FAILURE_ACCOUNT_MISMATCH for _, each_report in all_reports):
        return ACCOUNT_MISMATCH_EXIT_CODE
    is_complete = all(each_report.status != FAILED_STATUS for _, each_report in all_reports)
    return SUCCESS_EXIT_CODE if is_complete else MISSING_TRIALS_EXIT_CODE


def run_arms(
    eval_root: Path,
    all_arm_names: list[str],
    trial_count: int,
    task_id: str | None,
    is_direct: bool,
    launcher_factory: Callable[[bool], Launcher],
    grader: Grader,
    version_probe: Callable[[], str | None],
    run_directory: Path,
    order_seed: int,
    lock_directory: Path,
    recollect_trial_id: str | None = None,
    account_digest: str | None = None,
    meter_preflight: MeterPreflight | None = None,
    is_superseding: bool = False,
    source_check: Callable[[Path], str] | None = None,
    ladder_step: int | None = None,
    config_probe: ConfigProbe | None = None,
) -> int:
    """Run every missing trial of one arm, or of several arms interleaved, and report what is still missing.

    Every named arm's lock is taken before any input is read past ``arms.json``.
    A brokered run with ``meter_preflight`` and at least one trial to launch
    runs the meter preflight before the first launch, and before a
    ``--recollect`` removal. A brokered launch the broker refuses before
    claude starts waits on ``meter_preflight``'s sleep and clock (the wall
    clock and ``time.sleep`` when it is None) or stops the run, as the module
    docstring lists.

    Args:
        eval_root: The eval root holding the arms, tasks, fixture and manifest.
        all_arm_names: One arm, or two or more distinct arms to interleave.
        trial_count: Trials ``t1`` to ``tN`` per task and arm.
        task_id: One task to run, or None for every task.
        is_direct: Whether sessions run on the caller's account.
        launcher_factory: Builds the launcher from ``is_direct``.
        grader: Grades one trial.
        version_probe: Returns the ``claude --version`` text; called at the
            start and again before each launch, relaunches included; a
            changed answer, or runner or grader code changed on disk, stops
            the run with exit 2, checked again after the meter preflight and
            before any stale record is removed.
        run_directory: Directory outside the repository for the log and streams.
        order_seed: Seed of the per-trial task and arm shuffle.
        lock_directory: Directory of the arms' advisory lock files.
        recollect_trial_id: A trial of ``task_id`` in the one named arm to
            remove and run again, or None.
        account_digest: The account every brokered launch is pinned to and
            every committed trial must carry, or None.
        meter_preflight: The broker process, sleep and clock the meter
            preflight uses, or None to launch without it. The command line
            passes ``live_meter_preflight()``; a direct run never uses it.
            Its sleep and clock also time the waits after a refused launch.
        is_superseding: Whether to remove the named arms' stale records
            after the meter preflight and before the first launch; needs
            ``account_digest`` and a pre-registration.
        source_check: Returns the checkout commit each trial records as
            ``source_commit``, or raises ``TrialRunFatal`` to refuse the
            checkout; the command line passes ``clean_checkout_commit``.
            None records no commit.
        ladder_step: The model-ladder step every named arm belongs to, or
            None for arms outside the ladder.
        config_probe: Returns the digest of the Claude Code user configuration
            of an account digest and a direct flag; called at the start and
            before each launch, a changed answer stops the run with exit 2.
            The command line passes ``claude_user_config.live_claude_config_digest``.
            None records no digest.

    Returns:
        The exit code described in the module docstring.
    """
    settings = RunSettings(
        eval_root, all_arm_names[0], trial_count, task_id, is_direct, order_seed, account_digest, is_superseding,
        ladder_step,
    )
    try:
        all_arms = read_arms(eval_root, all_arm_names)
        with held_run_locks(lock_directory, all_arms):
            return _run_locked(
                settings, all_arms, launcher_factory, grader, version_probe, run_directory, recollect_trial_id,
                meter_preflight, source_check, config_probe,
            )
    except MeterPreflightRunFatal as refusal:
        summary_logger.error("refused: meter preflight: %s", refusal.message)
        return refusal.exit_code
    except GraderRunStop as stop:
        summary_logger.error("stopped: %s", stop)
        return RUNNER_GRADER_STOP_EXIT_CODE
    except SyntaxError as error:
        summary_logger.error("refused: %s does not parse: %s", error.filename, error.msg)
        return INVALID_INPUT_EXIT_CODE
    except TrialRunFatal as error:
        summary_logger.error("refused: %s", error)
        return INVALID_INPUT_EXIT_CODE
    except OSError as error:
        summary_logger.error("fatal: %s: %s", error.filename or eval_root, error.strerror or error)
        return FILESYSTEM_FATAL_EXIT_CODE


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
    """Run every missing trial of one arm: ``run_arms`` with one name.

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
    return run_arms(
        eval_root, [arm_name], trial_count, task_id, is_direct, launcher_factory, grader, version_probe,
        run_directory, order_seed, lock_directory,
    )


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run headless trials of one arm and record their usage.")
    parser.add_argument("--arm", action="append", required=True, help="Arm name from arms.json; repeat with --interleave.")
    parser.add_argument("--trials", type=int, required=True, help="Trials t1 to tN per task.")
    parser.add_argument("--task-id", default=None, help="Run only this task.")
    parser.add_argument("--direct", action="store_true", help="Run on the caller's account, skipping the broker.")
    parser.add_argument("--seed", type=int, default=DEFAULT_ORDER_SEED, help="Seed of the per-trial task shuffle.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and print the plan; launch and write nothing.")
    parser.add_argument("--interleave", action="store_true", help="Alternate two or more arms inside each trial index.")
    parser.add_argument(
        "--recollect",
        metavar="TASK:TRIAL",
        default=None,
        help="Remove one committed trial of the arm and run it again through the normal path.",
    )
    parser.add_argument(
        "--account-digest",
        default=None,
        help="Pin every brokered launch to the account with this 12-hex-digit digest.",
    )
    parser.add_argument(
        "--ladder-step",
        type=int,
        default=None,
        help="The model-ladder step of the named arms, such as 1 for the -s1 arms.",
    )
    parser.add_argument(
        "--supersede-stale",
        action="store_true",
        help="Remove the named arms' records whose digests differ from this run's, then collect them again.",
    )
    parser.add_argument(
        "--write-preregistration",
        action="store_true",
        help="Write the comparison pre-registration of the named arms from a clean checkout and exit.",
    )
    parsed = parser.parse_args()
    if parsed.trials < 1:
        parser.error("--trials must be at least 1")
    if parsed.interleave and len(set(parsed.arm)) < MINIMUM_INTERLEAVED_ARMS:
        parser.error("--interleave needs two or more distinct --arm names")
    if not parsed.interleave and len(parsed.arm) > 1:
        parser.error("several --arm names need --interleave")
    if parsed.account_digest is not None:
        if ACCOUNT_DIGEST_PATTERN.fullmatch(parsed.account_digest) is None:
            parser.error("--account-digest takes 12 lowercase hex digits, such as 0d6e4079e367")
        if parsed.direct:
            parser.error("--account-digest pins a brokered run and takes no --direct")
    _check_supersede_and_writer(parser, parsed)
    parsed.recollect_trial_id = None
    if parsed.recollect is not None:
        _apply_recollect(parser, parsed)
    return parsed


def _check_supersede_and_writer(parser: argparse.ArgumentParser, parsed: argparse.Namespace) -> None:
    if parsed.supersede_stale:
        if parsed.account_digest is None:
            parser.error("--supersede-stale needs --account-digest; it removes records only on a pinned brokered run")
        if parsed.recollect is not None or parsed.task_id is not None:
            parser.error("--supersede-stale covers whole arms and takes no --recollect or --task-id")
    if parsed.write_preregistration:
        if parsed.account_digest is None:
            parser.error("--write-preregistration needs --account-digest")
        if parsed.dry_run or parsed.recollect is not None or parsed.task_id is not None or parsed.supersede_stale:
            parser.error("--write-preregistration takes no --dry-run, --recollect, --task-id or --supersede-stale")


def _apply_recollect(parser: argparse.ArgumentParser, parsed: argparse.Namespace) -> None:
    task_id, separator, trial_id = parsed.recollect.partition(RECOLLECT_SEPARATOR)
    if not separator or not task_id or not trial_id:
        parser.error("--recollect takes TASK:TRIAL, such as fix-chargeback-parsing:t5")
    if parsed.interleave or parsed.dry_run:
        parser.error("--recollect runs one arm and takes no --interleave or --dry-run")
    if parsed.task_id is not None and parsed.task_id != task_id:
        parser.error("--task-id and --recollect name different tasks")
    parsed.task_id = task_id
    parsed.recollect_trial_id = trial_id


def _write_checked_preregistration(
    eval_root: Path, all_arms: list[Arm], terms: PreregistrationTerms, source_commit: str, config_probe: ConfigProbe
) -> Path:
    for each_arm in all_arms:
        read_inputs(eval_root, each_arm, None)
    config_digest = _probed_config(partial(config_probe, terms.account_digest, False))
    pinned_terms = replace(terms, run_user_config_digest=config_digest)
    return write_preregistration(eval_root, all_arms, pinned_terms, source_commit, probe_claude_version())


def _write_preregistration(
    parsed: argparse.Namespace,
    eval_root: Path,
    checkout: Callable[[Path], str],
    lock_directory: Path,
    config_probe: ConfigProbe,
) -> int:
    terms = PreregistrationTerms(parsed.trials, parsed.seed, parsed.account_digest)
    try:
        source_commit = checkout(eval_root)
        all_arms = read_arms(eval_root, parsed.arm)
        require_one_step(all_arms, parsed.ladder_step)
        all_governed, _ = governed_arms(eval_root, arms_comparison_path(eval_root, all_arms))
        all_locked = all_arms + [each_arm for each_arm in all_governed if each_arm not in all_arms]
        with held_run_locks(lock_directory, all_locked):
            file_path = _write_checked_preregistration(eval_root, all_arms, terms, source_commit, config_probe)
        file_text = file_path.read_bytes().decode(TEXT_ENCODING)
    except SyntaxError as error:
        summary_logger.error("refused: %s does not parse: %s", error.filename, error.msg)
        return INVALID_INPUT_EXIT_CODE
    except TrialRunFatal as error:
        summary_logger.error("refused: %s", error)
        return INVALID_INPUT_EXIT_CODE
    except OSError as error:
        summary_logger.error("fatal: %s: %s", error.filename or eval_root, error.strerror or error)
        return FILESYSTEM_FATAL_EXIT_CODE
    summary_logger.info("pre-registration: wrote %s from checkout %s", file_path.relative_to(eval_root).as_posix(), source_commit)
    for each_line in file_text.splitlines():
        summary_logger.info("%s", each_line)
    return SUCCESS_EXIT_CODE


def _run_command_line(
    parsed: argparse.Namespace,
    eval_root: Path,
    broker_script: Path,
    sleep: Callable[[float], None],
    checkout: Callable[[Path], str],
    config_probe: ConfigProbe,
) -> int:
    try:
        run_directory = Path(tempfile.mkdtemp(prefix=RUN_DIRECTORY_PREFIX))
    except OSError as error:
        summary_logger.error("fatal: cannot create the run directory: %s", error.strerror or error)
        return FILESYSTEM_FATAL_EXIT_CODE
    return run_arms(
        eval_root=eval_root,
        all_arm_names=parsed.arm,
        trial_count=parsed.trials,
        task_id=parsed.task_id,
        is_direct=parsed.direct,
        launcher_factory=partial(session_launcher, broker_script=broker_script),
        grader=default_grader,
        version_probe=probe_claude_version,
        run_directory=run_directory,
        order_seed=parsed.seed,
        lock_directory=Path(tempfile.gettempdir()),
        recollect_trial_id=parsed.recollect_trial_id,
        account_digest=parsed.account_digest,
        meter_preflight=live_meter_preflight(broker_script, sleep),
        is_superseding=parsed.supersede_stale,
        source_check=checkout,
        ladder_step=parsed.ladder_step,
        config_probe=config_probe,
    )


def main(
    eval_root: Path = EVAL_ROOT,
    broker_script: Path = REPOSITORY_BROKER_SCRIPT,
    sleep: Callable[[float], None] = time.sleep,
    checkout: Callable[[Path], str] = clean_checkout_commit,
    config_probe: ConfigProbe | None = None,
) -> int:
    """Run the command line.

    The arguments are the seam a test drives the command line through; the
    command line itself passes none of them.

    Args:
        eval_root: The eval root to run, this script's folder by default.
        broker_script: The broker script the preflight and every brokered
            launch start, the checkout's broker by default.
        sleep: The wait between broker reads and refused launches.
        checkout: Returns the checkout commit a run records, or refuses a
            checkout whose run inputs differ from it; the live run and the
            pre-registration writer refuse, the dry run prints its answer.
        config_probe: Returns the Claude Code user configuration digest of an
            account digest and a direct flag; None uses
            ``live_claude_config_digest`` through ``broker_script``.

    Returns:
        The exit code described in the module docstring.
    """
    escape_unencodable_stdout()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    summary_logger.addHandler(handler)
    summary_logger.setLevel(logging.INFO)
    summary_logger.propagate = False
    if is_suite_command(sys.argv[1:]):
        suite_cli = importlib.import_module(SUITE_CLI_MODULE_NAME)
        return suite_cli.run_suite_command(
            sys.argv[1:], eval_root, suite_cli.live_seams_factory(broker_script, default_grader, checkout, sleep)
        )
    parsed = _parse_arguments()
    live_config_probe = config_probe or partial(live_claude_config_digest, (sys.executable, str(broker_script)))
    if parsed.write_preregistration:
        return _write_preregistration(parsed, eval_root, checkout, Path(tempfile.gettempdir()), live_config_probe)
    if parsed.dry_run:
        return dry_run_arms(
            eval_root,
            parsed.arm,
            parsed.trials,
            parsed.task_id,
            parsed.direct,
            resolve_claude,
            parsed.seed,
            parsed.account_digest,
            parsed.supersede_stale,
            checkout,
            parsed.ladder_step,
        )
    return _run_command_line(parsed, eval_root, broker_script, sleep, checkout, live_config_probe)

if __name__ == "__main__":
    sys.exit(main())
