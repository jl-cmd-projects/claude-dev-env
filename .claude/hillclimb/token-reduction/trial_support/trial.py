"""Run one ``(task, trial)``: fresh workspace, session, reduction, grade, commit.

::

    copy fixture -> hash the copy        differs from the run's fixture hash: fixture-drift
    launch       -> no exit in time      timeout
    reduce       -> exit 0               success graded; error_max_turns scored fail
                    exit not 0           error_max_turns with reconciled telemetry scored fail;
                                         anything else, by the brokered exit code below,
                                         else nonzero-exit

A brokered launch's exit code is labeled from the account broker's contract
and its report at ``request.report_path``::

    3   broker-wait-meter-unread, broker-wait-no-room or
        broker-wait-outside-roster-spent from final_decision.wait_cause;
        broker-wait when the report names no known cause
    4   broker-no-usable-account (every account failed sign-in); advisor-blocked
        when the last attempt event's status is advisor_blocked, as a broker
        from before exit 5 existed reports it
    5   advisor-blocked: claude ran and failed; the detail names its own exit
        code from the last attempt event
    6   broker-unknown-account-digest when the report's unknown_account_digest
        event says --account-digest names no roster account;
        broker-ambiguous-account-digest when its ambiguous_account_digest event
        says two or more roster accounts share the digest;
        broker-account-digest-refused when the report names neither
    other  nonzero-exit

A direct launch labels every non-zero exit ``nonzero-exit``.
A report value of the wrong JSON type reads as absent (``provenance.report_text``),
so a malformed report gets the label of a report that names no cause.
    account      -> the broker report's account (or direct) differs from --account-digest,
                    or from the one account the arm's other trials share: account-mismatch
    hash fixture/ again before grading   differs: fixture-drift
    list workspace paths outside production_paths that differ from the fixture (run log)
    commit records, provenance line and manifest row together

Every failure raises ``TrialItemBlocked`` before ``commit_trial`` writes anything,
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
from grade_support.clean_room import paths_changed_outside
from token_table_support.config.constants import ALL_GRADED_OUTCOMES
from trial_support.config.constants import (
    ADVISOR_BLOCKED_STATUS,
    ALL_BROKER_WAIT_CAUSES,
    ALL_GENERATED_FIELD_NAMES,
    ALL_GRADER_ERRORS,
    ALL_INPUT_FIELD_PAIRS,
    ALL_LAUNCH_ERRORS,
    AMBIGUOUS_ACCOUNT_DIGEST_EVENT,
    ATTEMPT_EXIT_CODE_KEY,
    ATTEMPT_STATUS_KEY,
    BROKER_ADVISOR_BLOCKED_EXIT_CODE,
    BROKER_NO_USABLE_ACCOUNT_EXIT_CODE,
    BROKER_UNKNOWN_ACCOUNT_DIGEST_EXIT_CODE,
    BROKER_WAIT_EXIT_CODE,
    EVENT_TYPE_KEY,
    EVENTS_KEY,
    FAIL_OUTCOME,
    FAILED_STATUS,
    FAILURE_ACCOUNT_MISMATCH,
    FAILURE_ADVISOR_BLOCKED,
    FAILURE_BROKER_ACCOUNT_DIGEST_REFUSED,
    FAILURE_BROKER_AMBIGUOUS_ACCOUNT_DIGEST,
    FAILURE_BROKER_NO_USABLE_ACCOUNT,
    FAILURE_BROKER_UNKNOWN_ACCOUNT_DIGEST,
    FAILURE_BROKER_WAIT,
    FAILURE_COMMIT,
    FAILURE_EXIT_CODE,
    FAILURE_FIXTURE_DRIFT,
    FAILURE_GRADER,
    FAILURE_LAUNCH,
    FAILURE_TIMEOUT,
    FAILURE_UNUSABLE_STREAM,
    FINAL_DECISION_KEY,
    LABEL_WORD_SEPARATOR,
    MAX_TURNS_SUBTYPE,
    UNKNOWN_ACCOUNT_DIGEST_EVENT,
    UTC_SECONDS_FORMAT,
    WAIT_CAUSE_KEY,
    WAIT_CAUSE_WORD_SEPARATOR,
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
    last_attempt_event,
    provenance_fields,
    read_broker_report,
    report_mapping,
    report_text,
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


def _wait_label(all_report_fields: dict[str, object]) -> tuple[str, str]:
    wait_cause = report_text(report_mapping(all_report_fields, FINAL_DECISION_KEY), WAIT_CAUSE_KEY)
    if wait_cause not in ALL_BROKER_WAIT_CAUSES:
        return FAILURE_BROKER_WAIT, "no known wait_cause in the broker report"
    cause_words = wait_cause.replace(WAIT_CAUSE_WORD_SEPARATOR, LABEL_WORD_SEPARATOR)
    return f"{FAILURE_BROKER_WAIT}{LABEL_WORD_SEPARATOR}{cause_words}", f"wait_cause {wait_cause}"


def _digest_refusal_label(all_report_fields: dict[str, object]) -> tuple[str, str]:
    all_events = all_report_fields.get(EVENTS_KEY)
    all_event_types = (
        {report_text(each_event, EVENT_TYPE_KEY) for each_event in all_events if isinstance(each_event, dict)}
        if isinstance(all_events, list)
        else set()
    )
    if AMBIGUOUS_ACCOUNT_DIGEST_EVENT in all_event_types:
        return FAILURE_BROKER_AMBIGUOUS_ACCOUNT_DIGEST, "two or more roster accounts have that digest"
    if UNKNOWN_ACCOUNT_DIGEST_EVENT in all_event_types:
        return FAILURE_BROKER_UNKNOWN_ACCOUNT_DIGEST, "no roster account has that digest"
    return FAILURE_BROKER_ACCOUNT_DIGEST_REFUSED, "the report names neither an unknown nor an ambiguous digest"


def broker_exit_label(exit_code: int, all_report_fields: dict[str, object]) -> tuple[str, str]:
    """Return the failure label and detail of one brokered launch's non-zero exit.

    Args:
        exit_code: The account broker's exit code.
        all_report_fields: The decoded broker report, ``{}`` when unreadable.

    Returns:
        The label and a detail naming the exit code and what the report adds,
        as the module docstring's table lists them.
    """
    last_attempt = last_attempt_event(all_report_fields)
    is_advisor_blocked = last_attempt.get(ATTEMPT_STATUS_KEY) == ADVISOR_BLOCKED_STATUS
    claude_exit_detail = f"; claude exited {last_attempt.get(ATTEMPT_EXIT_CODE_KEY)}"
    if exit_code == BROKER_WAIT_EXIT_CODE:
        wait_label, wait_detail = _wait_label(all_report_fields)
        return wait_label, f"account broker exited {exit_code}; {wait_detail}"
    if exit_code == BROKER_ADVISOR_BLOCKED_EXIT_CODE or (
        exit_code == BROKER_NO_USABLE_ACCOUNT_EXIT_CODE and is_advisor_blocked
    ):
        return FAILURE_ADVISOR_BLOCKED, f"account broker exited {exit_code}{claude_exit_detail}"
    if exit_code == BROKER_NO_USABLE_ACCOUNT_EXIT_CODE:
        return FAILURE_BROKER_NO_USABLE_ACCOUNT, f"account broker exited {exit_code}; no account passed sign-in"
    if exit_code == BROKER_UNKNOWN_ACCOUNT_DIGEST_EXIT_CODE:
        digest_label, digest_detail = _digest_refusal_label(all_report_fields)
        return digest_label, f"account broker exited {exit_code}; {digest_detail}"
    return FAILURE_EXIT_CODE, f"session exited {exit_code}"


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


def _grade(plan: RunPlan, task: Task, reduction: StreamReduction, workspace: Path, report: TrialReport) -> str:
    if reduction.terminal_subtype == MAX_TURNS_SUBTYPE:
        report.log_fields["outcome"] = FAIL_OUTCOME
        return FAIL_OUTCOME
    try:
        outcome = plan.grader(
            task.all_fields, reduction.final_message_text, workspace, plan.fixture_directory, plan.production_paths
        )
    except ALL_GRADER_ERRORS as error:
        raise TrialItemBlocked(FAILURE_GRADER, f"{type(error).__name__}: {error}") from error
    if outcome not in ALL_GRADED_OUTCOMES:
        raise TrialItemBlocked(FAILURE_GRADER, f"grader returned {outcome!r}")
    report.log_fields["outcome"] = outcome
    return outcome


def _log_changes_outside_production(plan: RunPlan, workspace: Path, report: TrialReport) -> None:
    try:
        all_changed = paths_changed_outside(workspace, plan.fixture_directory, plan.production_paths)
    except OSError as error:
        raise TrialItemBlocked(FAILURE_GRADER, f"workspace comparison: {error}") from error
    report.log_fields["changed_outside_production"] = all_changed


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
    reduction = _reduce_after_exit(plan, request, int(launch_outcome.exit_code or 0), report)
    _require_account(plan, task, trial_id, request, report)
    _log_changes_outside_production(plan, workspace, report)
    _require_fixture_hash(plan, plan.fixture_directory, "fixture")
    outcome = _grade(plan, task, reduction, workspace, report)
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
        A report whose status is ``written``, or ``failed`` with the failure
        label and detail; a failed trial wrote no records, no provenance line
        and no row.
    """
    report = TrialReport(task.task_id, trial_id, WRITTEN_STATUS)
    try:
        workspace = copy_fixture(plan.fixture_directory)
    except OSError as error:
        report.status, report.failure_label, report.failure_detail = FAILED_STATUS, FAILURE_LAUNCH, f"fixture copy: {error}"
        return report
    try:
        _run_in_workspace(plan, task, trial_id, workspace, report)
    except TrialItemBlocked as failure:
        report.status, report.failure_label, report.failure_detail = FAILED_STATUS, failure.label, failure.detail
    finally:
        remove_workspace(workspace)
    return report
