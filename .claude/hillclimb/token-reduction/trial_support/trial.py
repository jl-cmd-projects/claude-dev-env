"""Run one ``(task, trial)``: fresh workspace, session, reduction, grade, commit.

::

    copy fixture -> hash the copy        differs from the run's fixture hash: fixture-drift
    launch       -> no exit in time      timeout
    reduce       -> exit 0               success graded; error_max_turns scored fail
                    exit not 0           error_max_turns with reconciled telemetry scored fail;
                                         anything else, by the brokered exit code below,
                                         else nonzero-exit

A brokered launch's non-zero exit is labeled by
``broker_refusal.classify_broker_exit`` from the account broker's exit code
and the structured fields of its report at ``request.report_path``: such as
broker-wait-meter-unread, broker-sign-in-refused, broker-model-blocked,
broker-usage-limited, broker-no-usable-account, advisor-blocked or a digest
refusal. When the report holds no attempt event that ran claude, the launch
never started claude: ``execute_trial`` returns status ``refused`` with the
refusal, writes nothing and grades nothing, and the runner waits and launches
the trial again or stops the run (``run_trials``). After claude ran, the
trial goes on below and keeps the refusal on its report, so the runner stops
the run after a model block, a sign-in failure or a usage limit.

A direct launch labels every non-zero exit ``nonzero-exit``.
A report value of the wrong JSON type reads as absent (``provenance.report_text``),
so a malformed report gets the label of a report that names no cause.
    account      -> the broker report's account (or direct) differs from --account-digest,
                    or from the one account the arm's other trials share: account-mismatch
    edit scope   -> list workspace paths outside production_paths that differ from the
                    fixture, and the recorded Edit, Write, MultiEdit and NotebookEdit
                    targets outside them (run log); a changed or removed fixture path
                    outside production_paths, any unreadable path outside them, or a
                    recorded edit outside the workspace and outside the scratchpad_path
                    of the stream's init event scores any trial fail whatever
                    the grade; a recorded
                    edit inside the workspace outside production_paths (a scratch file)
                    fails an edit trial and is allowed in an answer trial
    hash fixture/ again before grading   differs: fixture-drift
    commit records, provenance line and manifest row together

    grade        -> GradeIntegrityRunStop (a watched file changed, or a child
                    could not run restricted): GraderRunStop "grader-integrity: <reasons>";
                    grader_digest on disk after the grade differs from the run-start
                    digest in RunContext: GraderRunStop "grader-integrity: ...";
                    GradeInputRunFatal: GraderRunStop "grader-input: <reason>";
                    the run stops (runner exit 9) and this trial writes nothing

Every other failure raises ``TrialItemBlocked`` before ``commit_trial`` writes anything,
or inside it, where a partial write is undone. The workspace is removed
whether the trial passes, fails or errors.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import extract_usage
from extract_usage import UsageExtractionRunFatal
from grade_support.clean_room import changes_outside_production
from grade_support.edit_scope import edit_scope, recorded_edit_paths, session_paths
from grade_support.input_errors import GradeInputRunFatal, GradeIntegrityRunStop
from token_table_support.config.constants import ALL_GRADED_OUTCOMES
from trial_support.broker_refusal import BrokerRefusal, classify_broker_exit
from trial_support.config.constants import (
    ALL_GENERATED_FIELD_NAMES,
    ALL_GRADER_ERRORS,
    ALL_INPUT_FIELD_PAIRS,
    ALL_LAUNCH_ERRORS,
    EDIT_TASK_KIND,
    FAIL_OUTCOME,
    FAILED_STATUS,
    FAILURE_ACCOUNT_MISMATCH,
    FAILURE_COMMIT,
    FAILURE_EXIT_CODE,
    FAILURE_FIXTURE_DRIFT,
    FAILURE_GRADER,
    FAILURE_GRADER_INPUT,
    FAILURE_GRADER_INTEGRITY,
    FAILURE_LAUNCH,
    FAILURE_TIMEOUT,
    FAILURE_UNUSABLE_STREAM,
    MAX_TURNS_SUBTYPE,
    REFUSED_STATUS,
    UTC_SECONDS_FORMAT,
    WALL_SECONDS_DIGITS,
    WRITTEN_STATUS,
)
from trial_support.definitions import Arm, Task, TrialItemBlocked, TrialRunFatal
from trial_support.fixture_tree import (
    copy_fixture,
    fixture_tree_hash,
    remove_workspace,
    store_fixture_hash,
)
from trial_support.launcher import (
    Launcher,
    LaunchOutcome,
    LaunchRequest,
    arm_launch_request,
)
from trial_support.manifest import commit_trial, manifest_row
from trial_support.provenance import (
    RunContext,
    TrialStamp,
    account_digest,
    established_account_digests,
    grader_digest,
    provenance_fields,
    read_broker_report,
    require_expected_account,
)
from trial_support.reconcile import StreamReduction, reduce_stream

Grader = Callable[[dict[str, object], str, Path, Path, tuple[str, ...]], str]


@dataclass(frozen=True)
class RunPlan:
    eval_root: Path
    fixture_directory: Path
    fixture_hash: str
    production_paths: tuple[str, ...]
    run_directory: Path
    arm: Arm
    context: RunContext
    timeout_seconds: int
    launcher: Launcher
    grader: Grader


@dataclass
class TrialReport:
    task_id: str
    trial_id: str
    status: str
    failure_label: str | None = None
    failure_detail: str | None = None
    log_fields: dict[str, object] = field(default_factory=dict)
    refusal: BrokerRefusal | None = None


class GraderRunStop(TrialRunFatal):
    """The grader could not vouch for a grade, so the run stops with the grader-stop exit and this trial writes nothing."""


class LaunchRefused(Exception):
    """The broker refused the launch before claude started, so the trial has nothing to grade."""

    def __init__(self, refusal: BrokerRefusal) -> None:
        super().__init__(f"{refusal.label}: {refusal.detail}")
        self.refusal = refusal


def _request(plan: RunPlan, task: Task, trial_id: str, workspace: Path) -> LaunchRequest:
    return arm_launch_request(
        plan.arm,
        task,
        trial_id,
        workspace,
        plan.run_directory,
        plan.timeout_seconds,
        None if plan.context.is_direct else plan.context.pinned_account_digest,
    )


def _require_account(plan: RunPlan, task: Task, trial_id: str, request: LaunchRequest, report: TrialReport) -> None:
    trial_account = account_digest(request.report_path, plan.context.is_direct)
    report.log_fields["account_digest"] = trial_account
    try:
        all_established = established_account_digests(plan.eval_root, plan.arm, task.task_id, trial_id)
    except UnicodeDecodeError as error:
        raise TrialItemBlocked(FAILURE_ACCOUNT_MISMATCH, f"run log is not UTF-8: {error}") from error
    require_expected_account(trial_account, plan.context.pinned_account_digest, all_established)


def _launch(plan: RunPlan, request: LaunchRequest, report: TrialReport) -> LaunchOutcome:
    report.log_fields["stream_path"] = str(request.stream_path)
    try:
        launch_outcome: LaunchOutcome = plan.launcher(request)
    except ALL_LAUNCH_ERRORS as error:
        raise TrialItemBlocked(FAILURE_LAUNCH, f"{type(error).__name__}: {error}") from error
    report.log_fields["exit_code"] = launch_outcome.exit_code
    report.log_fields["wall_seconds"] = round(launch_outcome.wall_seconds, WALL_SECONDS_DIGITS)
    if launch_outcome.exit_code is None:
        raise TrialItemBlocked(FAILURE_TIMEOUT, f"no exit within {plan.timeout_seconds} s")
    return launch_outcome


def _billed_form(reduction: StreamReduction) -> dict[str, dict[str, int]]:
    all_billed_names = (*(each_pair[1] for each_pair in ALL_INPUT_FIELD_PAIRS), ALL_GENERATED_FIELD_NAMES[1])
    return {
        each_record.model: dict(
            zip(
                all_billed_names,
                (each_record.uncached_input_tokens, each_record.cache_write_tokens, each_record.cache_read_tokens, each_record.generated_tokens),
            )
        )
        for each_record in reduction.all_records
        if each_record.model in reduction.all_aggregate_models
    }


def _reduce(plan: RunPlan, stream_path: Path, report: TrialReport) -> StreamReduction:
    try:
        stream_text = extract_usage.read_transcript(stream_path)
    except UsageExtractionRunFatal as error:
        raise TrialItemBlocked(FAILURE_UNUSABLE_STREAM, str(error)) from error
    reduction = reduce_stream(stream_text, plan.arm.model)
    report.log_fields["terminal_subtype"] = reduction.terminal_subtype
    report.log_fields["num_turns"] = reduction.num_turns
    report.log_fields["request_count"] = reduction.request_count
    report.log_fields["token_totals"] = reduction.totals_by_model
    report.log_fields["result_event_usage"] = reduction.terminal_usage
    report.log_fields["modelusage_records"] = _billed_form(reduction)
    report.log_fields["output_tokens_final"] = reduction.has_final_generated_counts
    return reduction


def broker_exit_label(exit_code: int, all_report_fields: dict[str, object]) -> tuple[str, str]:
    """Return the failure label and detail of one brokered launch's non-zero exit.

    Args:
        exit_code: The account broker's exit code.
        all_report_fields: The decoded broker report, ``{}`` when unreadable.

    Returns:
        The label and detail ``broker_refusal.classify_broker_exit`` gives.
    """
    refusal = classify_broker_exit(exit_code, all_report_fields)
    return refusal.label, refusal.detail


def _require_claude_started(plan: RunPlan, request: LaunchRequest, exit_code: int, report: TrialReport) -> None:
    if plan.context.is_direct or exit_code == 0:
        return
    refusal = classify_broker_exit(exit_code, read_broker_report(request.report_path))
    report.refusal = refusal
    if not refusal.has_claude_run:
        raise LaunchRefused(refusal)


def _exit_failure(plan: RunPlan, exit_code: int, stream_note: str, report_path: Path) -> TrialItemBlocked:
    if plan.context.is_direct:
        return TrialItemBlocked(FAILURE_EXIT_CODE, f"session exited {exit_code}{stream_note}")
    label, detail = broker_exit_label(exit_code, read_broker_report(report_path))
    return TrialItemBlocked(label, f"{detail}{stream_note}")


def _reduce_after_exit(plan: RunPlan, request: LaunchRequest, exit_code: int, report: TrialReport) -> StreamReduction:
    stream_path = request.stream_path
    if exit_code == 0:
        return _reduce(plan, stream_path, report)
    try:
        reduction = _reduce(plan, stream_path, report)
    except TrialItemBlocked as stream_failure:
        raise _exit_failure(plan, exit_code, f"; stream {stream_failure}", request.report_path) from stream_failure
    if reduction.terminal_subtype != MAX_TURNS_SUBTYPE:
        raise _exit_failure(plan, exit_code, f"; result subtype {reduction.terminal_subtype!r}", request.report_path)
    return reduction


def _require_fixture_hash(plan: RunPlan, tree_path: Path, tree_role: str) -> None:
    try:
        tree_hash = fixture_tree_hash(tree_path)
    except TrialRunFatal as error:
        raise TrialItemBlocked(FAILURE_FIXTURE_DRIFT, f"{tree_role}: {error}") from error
    if tree_hash != plan.fixture_hash:
        raise TrialItemBlocked(FAILURE_FIXTURE_DRIFT, f"{tree_role} hash {tree_hash} differs from {plan.fixture_hash}")


def _grade(
    plan: RunPlan, task: Task, reduction: StreamReduction, workspace: Path, report: TrialReport, is_out_of_scope: bool
) -> str:
    if reduction.terminal_subtype == MAX_TURNS_SUBTYPE:
        report.log_fields["outcome"] = FAIL_OUTCOME
        return FAIL_OUTCOME
    try:
        outcome = plan.grader(
            task.all_fields, reduction.final_message_text, workspace, plan.fixture_directory, plan.production_paths
        )
    except GradeIntegrityRunStop as stop:
        raise GraderRunStop(f"{FAILURE_GRADER_INTEGRITY}: {stop}") from stop
    except GradeInputRunFatal as error:
        raise GraderRunStop(f"{FAILURE_GRADER_INPUT}: {error}") from error
    except ALL_GRADER_ERRORS as error:
        raise TrialItemBlocked(FAILURE_GRADER, f"{type(error).__name__}: {error}") from error
    if outcome not in ALL_GRADED_OUTCOMES:
        raise TrialItemBlocked(FAILURE_GRADER, f"grader returned {outcome!r}")
    if is_out_of_scope:
        outcome = FAIL_OUTCOME
    report.log_fields["outcome"] = outcome
    return outcome


def _is_outside_edit_scope(plan: RunPlan, task: Task, stream_path: Path, workspace: Path, report: TrialReport) -> bool:
    try:
        changes = changes_outside_production(workspace, plan.fixture_directory, plan.production_paths)
    except OSError as error:
        raise TrialItemBlocked(FAILURE_GRADER, f"fixture comparison: {error}") from error
    try:
        transcript = extract_usage.read_transcript(stream_path)
    except UsageExtractionRunFatal as error:
        raise TrialItemBlocked(FAILURE_UNUSABLE_STREAM, str(error)) from error
    scope = edit_scope(
        recorded_edit_paths(transcript),
        workspace,
        plan.production_paths,
        session_paths(transcript),
        (plan.eval_root, plan.fixture_directory),
    )
    report.log_fields["changed_outside_production"] = changes.all_changed
    report.log_fields["unreadable_outside_production"] = changes.all_unreadable
    report.log_fields["fixture_paths_touched"] = changes.all_fixture_touched
    report.log_fields["out_of_scope_edits"] = sorted({*scope.all_inside_workspace, *scope.all_outside_workspace})
    is_edit_task = task.kind == EDIT_TASK_KIND
    has_scratch_failure = is_edit_task and bool(scope.all_inside_workspace)
    return bool(changes.all_unreadable or changes.all_fixture_touched or scope.all_outside_workspace or has_scratch_failure)


def _require_run_start_grader(plan: RunPlan) -> None:
    run_start_digest = plan.context.grader_digest
    if run_start_digest is None:
        return
    graded_digest = grader_digest()
    if graded_digest != run_start_digest:
        raise GraderRunStop(
            f"{FAILURE_GRADER_INTEGRITY}: the grader code on disk changed during the run"
            f" (grader_digest {run_start_digest} to {graded_digest}); this trial writes nothing"
        )


def _session_fields(reduction: StreamReduction) -> dict[str, object]:
    return {
        "terminal_subtype": reduction.terminal_subtype,
        "num_turns": reduction.num_turns,
        "request_count": reduction.request_count,
        "first_request_context_length": reduction.first_context_length,
    }


def _run_in_workspace(plan: RunPlan, task: Task, trial_id: str, workspace: Path, report: TrialReport) -> None:
    _require_fixture_hash(plan, workspace, "workspace copy")
    request = _request(plan, task, trial_id, workspace)
    started_utc = datetime.now(timezone.utc).strftime(UTC_SECONDS_FORMAT)
    launch_outcome = _launch(plan, request, report)
    _require_claude_started(plan, request, int(launch_outcome.exit_code or 0), report)
    reduction = _reduce_after_exit(plan, request, int(launch_outcome.exit_code or 0), report)
    _require_account(plan, task, trial_id, request, report)
    is_out_of_scope = _is_outside_edit_scope(plan, task, request.stream_path, workspace, report)
    _require_fixture_hash(plan, plan.fixture_directory, "fixture")
    outcome = _grade(plan, task, reduction, workspace, report, is_out_of_scope)
    _require_run_start_grader(plan)
    row = manifest_row(plan.arm, task.task_id, trial_id, outcome, reduction.has_final_generated_counts)
    stamp = TrialStamp(task.task_id, trial_id, started_utc, round(launch_outcome.wall_seconds, WALL_SECONDS_DIGITS))
    all_provenance = provenance_fields(stamp, _session_fields(reduction), plan.context, request.report_path, plan.arm)
    try:
        store_fixture_hash(plan.eval_root, plan.arm.harness, plan.fixture_hash)
    except TrialRunFatal as error:
        raise TrialItemBlocked(FAILURE_COMMIT, str(error)) from error
    commit_trial(plan.eval_root, row, reduction.records_text, all_provenance)


def execute_trial(plan: RunPlan, task: Task, trial_id: str) -> TrialReport:
    """Run one trial in its own fresh copy of the fixture and commit it on success.

    Args:
        plan: The run's arm, paths, context, launcher and grader.
        task: The task to run.
        trial_id: The trial id, ``t1`` to ``tN``.

    Returns:
        A report whose status is ``written``; ``failed`` with the failure
        label and detail; or ``refused`` with the broker's refusal when claude
        never started. A failed or refused trial wrote no records, no
        provenance line and no row. A brokered launch's refusal stays on the
        report whatever its status.
    """
    report = TrialReport(task.task_id, trial_id, WRITTEN_STATUS)
    try:
        workspace = copy_fixture(plan.fixture_directory)
    except OSError as error:
        report.status, report.failure_label, report.failure_detail = FAILED_STATUS, FAILURE_LAUNCH, f"fixture copy: {error}"
        return report
    try:
        _run_in_workspace(plan, task, trial_id, workspace, report)
    except LaunchRefused as refused:
        report.status, report.failure_label, report.failure_detail = (
            REFUSED_STATUS, refused.refusal.label, refused.refusal.detail,
        )
    except TrialItemBlocked as failure:
        report.status, report.failure_label, report.failure_detail = FAILED_STATUS, failure.label, failure.detail
    finally:
        remove_workspace(workspace)
    return report
