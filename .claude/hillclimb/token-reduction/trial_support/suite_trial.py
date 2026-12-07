"""Run one ``(arm, task, trial)`` of a CLI suite: fresh workspace, launch, reduce, grade, commit.

::

    copy fixture -> hash the copy        differs from the run's fixture hash: fixture-drift
    launch       -> harness_launchers.launch.launch_trial
                    refused before the CLI ran (broker refusal with no attempt that ran it):
                                         status refused; the runner waits and launches again, or stops
                    label ok             reduce, grade
                    label turn-cap       reduce (a stopped Antigravity stream keeps its finished steps), graded fail
                    any other label      broker-retried, no-telemetry, timeout, account-mismatch,
                                         session-error, nonzero-exit, codex-command-failed, a broker
                                         label: nothing written; a broker refusal that names a runner
                                         exit stays on the report so the runner stops
    reduce       -> harness_extractors: Codex rollout (checked against the exec stream unless the
                    trial hit its turn cap), Antigravity stream; unusable: unusable-stream
    model        -> every record names the step's model, and the telemetry names no other
                    effort, else served-model-mismatch
    account      -> the launch names no account, or one other than --account-digest or the arm's
                    established account: account-mismatch
    user config  -> the digest of the CLI's user configuration for the trial's home differs from the
                    run's pinned digest: SuiteDriftStop, the run stops with exit 2 and this trial writes nothing
    edit scope   -> workspace paths outside production_paths that differ from the fixture, any
                    unreadable path outside them, the CLI's recorded edits (harness_extractors.edit_targets)
                    outside the workspace, and, for an edit task, recorded edits inside the workspace
                    outside production_paths: the trial is graded fail whatever the grader says
    hash fixture/ again before grading   differs: fixture-drift
    grade        -> grade.grade_trial on the final message and the workspace, as a Claude Code trial;
                    a grader stop raises GraderRunStop
    commit       -> manifest row, records and provenance line together (manifest.commit_trial)

The records and run log of a suite arm live under its record harness
(``codex-cli``, ``chatgpt`` or ``antigravity-cli``) and its ladder arm name
``<arm>-s<step>``, so ChatGPT trials never share a row, a records folder or a
run log with Codex trials. The provenance line names the suite harness, the
suite digest, the ladder step, the CLI version and the user configuration
digest beside the fields a Claude Code line holds.
"""

from __future__ import annotations

import platform
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import extract_usage
from extract_usage import UsageExtractionRunFatal, render_records
from grade_support.clean_room import changes_outside_production
from grade_support.edit_scope import edit_scope
from grade_support.input_errors import GradeInputRunFatal, GradeIntegrityRunStop
from harness_extractors.antigravity_usage import (
    extract_antigravity_usage,
    read_antigravity_stream,
)
from harness_extractors.codex_usage import extract_codex_usage
from harness_extractors.edit_targets import antigravity_edit_targets, codex_edit_targets
from harness_extractors.telemetry_lines import HarnessExtraction
from harness_launchers.config.constants import LABEL_LAUNCH_ERROR, LABEL_OK, LABEL_TURN_CAP
from harness_launchers.launch import HarnessLaunchRequest, TrialLaunch
from harness_suites.config.constants import CODEX_CLI
from harness_suites.suite import HarnessSuite, SuiteArm
from token_table_support.config.constants import ALL_GRADED_OUTCOMES
from trial_support.config.constants import (
    ALL_GRADER_ERRORS,
    ALL_LAUNCH_ERRORS,
    DIRECT_ACCOUNT_KEY,
    EDIT_TASK_KIND,
    FAIL_OUTCOME,
    FAILED_STATUS,
    FAILURE_ACCOUNT_MISMATCH,
    FAILURE_COMMIT,
    FAILURE_FIXTURE_DRIFT,
    FAILURE_GRADER,
    FAILURE_GRADER_INPUT,
    FAILURE_GRADER_INTEGRITY,
    FAILURE_LAUNCH,
    FAILURE_MODEL_MISMATCH,
    FAILURE_UNUSABLE_STREAM,
    REFUSED_STATUS,
    UTC_SECONDS_FORMAT,
    WALL_SECONDS_DIGITS,
    WRITTEN_STATUS,
)
from trial_support.config.run_guard_constants import (
    RUNNER_DIGEST_KEY,
    SOURCE_COMMIT_KEY,
)
from trial_support.config.suite_run_constants import (
    CLI_VERSION_KEY,
    SUITE_DIGEST_KEY,
    USER_CONFIG_DIGEST_KEY,
)
from trial_support.definitions import Arm, Task, TrialItemBlocked, TrialRunFatal
from trial_support.fixture_tree import (
    copy_fixture,
    fixture_tree_hash,
    remove_workspace,
    store_fixture_hash,
)
from trial_support.manifest import commit_trial, manifest_row
from trial_support.provenance import (
    broker_digest,
    established_account_digests,
    grader_digest,
    require_expected_account,
)
from trial_support.trial import Grader, GraderRunStop, TrialReport

SuiteLauncher = Callable[[HarnessLaunchRequest], TrialLaunch]
UserConfigReader = Callable[[TrialLaunch], str]


class SuiteDriftStop(TrialRunFatal):
    """A trial ran under a CLI version or user configuration other than the pinned one, so the run stops with exit 2.

    ``all_log_fields`` holds the launched trial's run-log fields, such as its
    label and stream path, so the run log keeps the trial that stopped the run.
    """

    def __init__(self, message: str, all_log_fields: dict[str, object]) -> None:
        super().__init__(message)
        self.all_log_fields = all_log_fields


@dataclass(frozen=True)
class SuiteRunContext:
    order_seed: int
    pinned_account_digest: str | None
    source_commit: str | None
    runner_digest: str
    grader_digest: str
    suite_digest: str
    cli_version: str
    user_config_digest: str
    is_brokered: bool


@dataclass(frozen=True)
class SuiteRunPlan:
    eval_root: Path
    suite: HarnessSuite
    record_harness: str
    fixture_directory: Path
    fixture_hash: str
    production_paths: tuple[str, ...]
    run_directory: Path
    context: SuiteRunContext
    launcher: SuiteLauncher
    grader: Grader
    user_config_reader: UserConfigReader


def ladder_arm_name(arm_name: str, ladder_step: int) -> str:
    """Return the record arm name of a suite arm at one ladder step.

    Args:
        arm_name: The suite arm, such as ``baseline``.
        ladder_step: The step, such as 1.

    Returns:
        ``<arm>-s<step>``, such as ``baseline-s1``.
    """
    return f"{arm_name}-s{ladder_step}"


def record_arm(suite: HarnessSuite, record_harness: str, suite_arm: SuiteArm) -> Arm:
    """Return the arm a suite arm's records, manifest rows, run log and lock are kept under.

    Args:
        suite: The suite at its ladder step.
        record_harness: ``codex-cli``, ``chatgpt`` or ``antigravity-cli``.
        suite_arm: The suite arm.

    Returns:
        An ``Arm`` with the record harness, the ladder arm name, the step's
        model and effort, the arm's extra words and prompt prefix, and the
        suite's turn cap.
    """
    return Arm(
        harness=record_harness,
        arm=ladder_arm_name(suite_arm.arm, suite.ladder_step),
        model=suite.model,
        reasoning_effort=suite.reasoning_effort,
        extra_cli_arguments=suite_arm.extra_cli_arguments,
        prompt_prefix=suite_arm.prompt_prefix,
        setting_sources=None,
        max_turns=suite.max_turns,
    )


def _require_fixture_hash(plan: SuiteRunPlan, tree_path: Path, tree_role: str) -> None:
    try:
        tree_hash = fixture_tree_hash(tree_path)
    except TrialRunFatal as error:
        raise TrialItemBlocked(
            FAILURE_FIXTURE_DRIFT, f"{tree_role}: {error}"
        ) from error
    if tree_hash != plan.fixture_hash:
        raise TrialItemBlocked(
            FAILURE_FIXTURE_DRIFT,
            f"{tree_role} hash {tree_hash} differs from {plan.fixture_hash}",
        )


class _LaunchRefused(Exception):
    pass


def _launch(
    plan: SuiteRunPlan, request: HarnessLaunchRequest, report: TrialReport
) -> TrialLaunch:
    try:
        launch = plan.launcher(request)
    except ALL_LAUNCH_ERRORS as error:
        raise TrialItemBlocked(
            FAILURE_LAUNCH, f"{type(error).__name__}: {error}"
        ) from error
    report.log_fields["label"] = launch.label
    report.log_fields["exit_code"] = launch.exit_code
    report.log_fields["turn_count"] = launch.turn_count
    report.log_fields["wall_seconds"] = round(launch.wall_seconds, WALL_SECONDS_DIGITS)
    report.log_fields["stream_path"] = str(launch.stream_path)
    report.log_fields["account_digest"] = launch.account_digest
    report.refusal = launch.refusal
    if launch.refusal is not None and not launch.refusal.has_claude_run:
        raise _LaunchRefused()
    return launch


def _require_gradable_label(launch: TrialLaunch) -> None:
    if launch.label not in (LABEL_OK, LABEL_TURN_CAP):
        raise TrialItemBlocked(launch.label, launch.detail)


def _reduce(
    plan: SuiteRunPlan, launch: TrialLaunch, report: TrialReport
) -> HarnessExtraction:
    if launch.telemetry_path is None:
        raise TrialItemBlocked(
            FAILURE_UNUSABLE_STREAM, "the launch named no telemetry file"
        )
    was_stopped = launch.label == LABEL_TURN_CAP
    try:
        if plan.suite.cli == CODEX_CLI:
            exec_events_text = (
                None
                if was_stopped
                else extract_usage.read_transcript(launch.stream_path)
            )
            extraction = extract_codex_usage(
                extract_usage.read_transcript(launch.telemetry_path), exec_events_text
            )
        else:
            stream_text = read_antigravity_stream(launch.telemetry_path, was_stopped)
            extraction = extract_antigravity_usage(stream_text, was_stopped)
    except UsageExtractionRunFatal as error:
        raise TrialItemBlocked(FAILURE_UNUSABLE_STREAM, str(error)) from error
    all_models = sorted({each_record.model for each_record in extraction.all_records})
    report.log_fields["request_count"] = len(extraction.all_records)
    report.log_fields["models"] = all_models
    report.log_fields["stopped_before_result"] = (
        extraction.is_stopped_before_session_total
    )
    if all_models != [plan.suite.model]:
        raise TrialItemBlocked(
            FAILURE_MODEL_MISMATCH,
            f"records name {all_models}, the step runs {plan.suite.model}",
        )
    all_efforts = sorted(set(extraction.all_reasoning_efforts))
    if all_efforts and all_efforts != [plan.suite.reasoning_effort]:
        raise TrialItemBlocked(
            FAILURE_MODEL_MISMATCH,
            f"the telemetry names effort {all_efforts}, the step runs {plan.suite.reasoning_effort}",
        )
    return extraction


def _require_account(
    plan: SuiteRunPlan, arm: Arm, task: Task, trial_id: str, launch: TrialLaunch
) -> str:
    if launch.account_digest is None:
        raise TrialItemBlocked(
            FAILURE_ACCOUNT_MISMATCH, "the launch names no account; nothing written"
        )
    all_established = established_account_digests(
        plan.eval_root, arm, task.task_id, trial_id
    )
    require_expected_account(
        launch.account_digest, plan.context.pinned_account_digest, all_established
    )
    return launch.account_digest


def _require_pinned_user_config(
    plan: SuiteRunPlan, launch: TrialLaunch, report: TrialReport
) -> str:
    try:
        trial_digest = plan.user_config_reader(launch)
    except OSError as error:
        raise SuiteDriftStop(
            f"the CLI's user configuration cannot be read: {error}", report.log_fields
        ) from error
    report.log_fields[USER_CONFIG_DIGEST_KEY] = trial_digest
    if trial_digest != plan.context.user_config_digest:
        raise SuiteDriftStop(
            f"the CLI's user configuration changed: digest {trial_digest}, pinned {plan.context.user_config_digest};"
            " this trial writes nothing, and the next run of this step refuses until the configuration"
            " matches its pre-registration again",
            report.log_fields,
        )
    return trial_digest


def _recorded_edit_targets(plan: SuiteRunPlan, launch: TrialLaunch) -> list[str]:
    try:
        stream_text = read_antigravity_stream(launch.stream_path, launch.label == LABEL_TURN_CAP)
    except UsageExtractionRunFatal as error:
        raise TrialItemBlocked(FAILURE_UNUSABLE_STREAM, str(error)) from error
    if plan.suite.cli == CODEX_CLI:
        return codex_edit_targets(stream_text)
    return antigravity_edit_targets(stream_text)


def _is_outside_edit_scope(
    plan: SuiteRunPlan,
    task: Task,
    launch: TrialLaunch,
    workspace: Path,
    report: TrialReport,
) -> bool:
    try:
        changes = changes_outside_production(
            workspace, plan.fixture_directory, plan.production_paths
        )
    except OSError as error:
        raise TrialItemBlocked(
            FAILURE_GRADER, f"fixture comparison: {error}"
        ) from error
    scope = edit_scope(
        _recorded_edit_targets(plan, launch),
        workspace,
        plan.production_paths,
        None,
        (plan.eval_root, plan.fixture_directory),
    )
    report.log_fields["changed_outside_production"] = changes.all_changed
    report.log_fields["unreadable_outside_production"] = changes.all_unreadable
    report.log_fields["fixture_paths_touched"] = changes.all_fixture_touched
    report.log_fields["out_of_scope_edits"] = sorted(
        {*scope.all_inside_workspace, *scope.all_outside_workspace}
    )
    has_scratch_failure = task.kind == EDIT_TASK_KIND and bool(
        scope.all_inside_workspace
    )
    return bool(
        changes.all_unreadable
        or changes.all_fixture_touched
        or scope.all_outside_workspace
        or has_scratch_failure
    )


def _grade(
    plan: SuiteRunPlan,
    task: Task,
    launch: TrialLaunch,
    extraction: HarnessExtraction,
    workspace: Path,
    is_out_of_scope: bool,
) -> str:
    if launch.label == LABEL_TURN_CAP or extraction.is_stopped_before_session_total:
        return FAIL_OUTCOME
    outcome = graded_outcome(
        plan.grader,
        task,
        launch.final_message,
        workspace,
        plan.fixture_directory,
        plan.production_paths,
    )
    return FAIL_OUTCOME if is_out_of_scope else outcome


def graded_outcome(
    grader: Grader,
    task: Task,
    final_message: str,
    workspace: Path,
    fixture_directory: Path,
    all_production_paths: tuple[str, ...],
) -> str:
    """Grade one final message and map each grader failure to a run stop or a blocked trial.

    Args:
        grader: Grades one trial.
        task: The task.
        final_message: The session's final message.
        workspace: The trial workspace.
        fixture_directory: The committed fixture.
        all_production_paths: The workspace trees an edit task's check sees.

    Returns:
        ``pass`` or ``fail``.

    Raises:
        GraderRunStop: The grader could not vouch for a grade.
        TrialItemBlocked: ``grader-error``: the grader failed or returned another word.
    """
    try:
        outcome = grader(
            task.all_fields,
            final_message,
            workspace,
            fixture_directory,
            all_production_paths,
        )
    except GradeIntegrityRunStop as stop:
        raise GraderRunStop(f"{FAILURE_GRADER_INTEGRITY}: {stop}") from stop
    except GradeInputRunFatal as error:
        raise GraderRunStop(f"{FAILURE_GRADER_INPUT}: {error}") from error
    except ALL_GRADER_ERRORS as error:
        raise TrialItemBlocked(
            FAILURE_GRADER, f"{type(error).__name__}: {error}"
        ) from error
    if outcome not in ALL_GRADED_OUTCOMES:
        raise TrialItemBlocked(FAILURE_GRADER, f"grader returned {outcome!r}")
    return outcome


def _require_run_start_grader(plan: SuiteRunPlan) -> None:
    graded_digest = grader_digest()
    if graded_digest != plan.context.grader_digest:
        raise GraderRunStop(
            f"{FAILURE_GRADER_INTEGRITY}: the grader code on disk changed during the run"
            f" (grader_digest {plan.context.grader_digest} to {graded_digest}); this trial writes nothing"
        )


@dataclass(frozen=True)
class SuiteTrialFacts:
    task_id: str
    trial_id: str
    started_utc: str
    launch: TrialLaunch
    extraction: HarnessExtraction
    account_digest: str
    user_config_digest: str


def suite_provenance_fields(
    plan: SuiteRunPlan, facts: SuiteTrialFacts
) -> dict[str, object]:
    """Return one suite trial's provenance line in its committed key order.

    Args:
        plan: The run's suite, context and paths.
        facts: The trial's ids, start time, launch, extraction, account and user configuration digest.

    Returns:
        The sanitized fields: no path, account name or host name.
    """
    context = plan.context
    return {
        "task_id": facts.task_id,
        "trial_id": facts.trial_id,
        "started_utc": facts.started_utc,
        "wall_seconds": round(facts.launch.wall_seconds, WALL_SECONDS_DIGITS),
        "label": facts.launch.label,
        "turn_count": facts.launch.turn_count,
        "request_count": len(facts.extraction.all_records),
        "stopped_before_result": facts.extraction.is_stopped_before_session_total,
        "suite_harness": plan.suite.harness,
        SUITE_DIGEST_KEY: context.suite_digest,
        "ladder_step": plan.suite.ladder_step,
        CLI_VERSION_KEY: context.cli_version,
        USER_CONFIG_DIGEST_KEY: facts.user_config_digest,
        "platform_system": platform.system(),
        "platform_release": platform.release(),
        "python_version": platform.python_version(),
        "order_seed": context.order_seed,
        "account_digest": facts.account_digest,
        "grader_digest": context.grader_digest,
        RUNNER_DIGEST_KEY: context.runner_digest,
        "broker_digest": broker_digest() if context.is_brokered else DIRECT_ACCOUNT_KEY,
        **(
            {SOURCE_COMMIT_KEY: context.source_commit}
            if context.source_commit is not None
            else {}
        ),
    }


def _run_in_workspace(
    plan: SuiteRunPlan,
    suite_arm: SuiteArm,
    task: Task,
    trial_id: str,
    workspace: Path,
    report: TrialReport,
) -> None:
    arm = record_arm(plan.suite, plan.record_harness, suite_arm)
    _require_fixture_hash(plan, workspace, "workspace copy")
    request = HarnessLaunchRequest(
        plan.suite,
        suite_arm,
        task.task_id,
        suite_arm.prompt_prefix + task.prompt,
        trial_id,
        workspace,
        plan.run_directory,
        plan.context.pinned_account_digest,
    )
    started_utc = datetime.now(timezone.utc).strftime(UTC_SECONDS_FORMAT)
    launch = _launch(plan, request, report)
    if launch.label == LABEL_LAUNCH_ERROR:
        _require_gradable_label(launch)
    if launch.account_digest is not None:
        _require_account(plan, arm, task, trial_id, launch)
    _require_gradable_label(launch)
    trial_user_config = _require_pinned_user_config(plan, launch, report)
    extraction = _reduce(plan, launch, report)
    trial_account = _require_account(plan, arm, task, trial_id, launch)
    is_out_of_scope = _is_outside_edit_scope(plan, task, launch, workspace, report)
    _require_fixture_hash(plan, plan.fixture_directory, "fixture")
    outcome = _grade(plan, task, launch, extraction, workspace, is_out_of_scope)
    report.log_fields["outcome"] = outcome
    _require_run_start_grader(plan)
    row = manifest_row(
        arm, task.task_id, trial_id, outcome, extraction.has_final_generation_counts
    )
    facts = SuiteTrialFacts(
        task.task_id,
        trial_id,
        started_utc,
        launch,
        extraction,
        trial_account,
        trial_user_config,
    )
    try:
        store_fixture_hash(plan.eval_root, plan.record_harness, plan.fixture_hash)
    except TrialRunFatal as error:
        raise TrialItemBlocked(FAILURE_COMMIT, str(error)) from error
    commit_trial(
        plan.eval_root,
        row,
        render_records(list(extraction.all_records)),
        suite_provenance_fields(plan, facts),
    )


def execute_suite_trial(
    plan: SuiteRunPlan, suite_arm: SuiteArm, task: Task, trial_id: str
) -> TrialReport:
    """Run one suite trial in its own fresh copy of the fixture and commit it on success.

    Args:
        plan: The run's suite, context, paths, launcher, grader and user configuration reader.
        suite_arm: The suite arm to run.
        task: The task to run.
        trial_id: The trial id, ``t1`` to ``tN``.

    Returns:
        A report whose status is ``written``; ``failed`` with the failure
        label and detail; or ``refused`` with the broker's refusal when the
        CLI never started. A failed or refused trial wrote nothing. A broker
        refusal stays on the report whatever its status.

    Raises:
        GraderRunStop: The grader could not vouch for a grade.
        SuiteDriftStop: The trial's user configuration differs from the pinned one.
    """
    report = TrialReport(task.task_id, trial_id, WRITTEN_STATUS)
    try:
        workspace = copy_fixture(plan.fixture_directory)
    except OSError as error:
        report.status, report.failure_label, report.failure_detail = (
            FAILED_STATUS,
            FAILURE_LAUNCH,
            f"fixture copy: {error}",
        )
        return report
    try:
        _run_in_workspace(plan, suite_arm, task, trial_id, workspace, report)
    except _LaunchRefused:
        refusal = report.refusal
        report.status = REFUSED_STATUS
        report.failure_label = None if refusal is None else refusal.label
        report.failure_detail = None if refusal is None else refusal.detail
    except TrialItemBlocked as failure:
        report.status, report.failure_label, report.failure_detail = (
            FAILED_STATUS,
            failure.label,
            failure.detail,
        )
    finally:
        remove_workspace(workspace)
    return report
