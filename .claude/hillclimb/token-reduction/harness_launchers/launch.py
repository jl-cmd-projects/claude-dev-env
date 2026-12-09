"""Launch one headless trial of one task on Codex CLI (the codex-cli and ChatGPT suites) or Antigravity CLI and label how it ended.

::

    HarnessLaunchRequest(suite, arm, task_id, prompt, trial_id, workspace, run_directory)
        -> run_capped(...)                  stream, stderr (and Codex's last message) in run_directory
        -> label                            ok, timeout, turn-cap, launch-error, no-telemetry,
                                            session-error, nonzero-exit, codex-command-failed,
                                            account-mismatch, or a broker label such as
                                            broker-wait-meter-unread
        -> TrialLaunch                      the paths of the raw telemetry and the final message

The caller copies the fixture into ``workspace`` first. It removes the copy
after grading. An ``ok`` or ``turn-cap`` trial holds telemetry. The caller
reduces it with ``harness_extractors`` and grades it. A ``turn-cap`` trial
grades as a fail, the way ``error_max_turns`` does on Claude Code. Every other
label leaves nothing to grade.

A Codex command whose ``codex`` resolves to a ``.cmd`` file is checked for
cmd.exe metacharacters before anything starts, on either route, and a refused
one is ``launch-error``. On the brokered route the marketplace overrides name
the home the broker chooses, so the relay checks them after the broker starts,
and a refusal there ends as ``codex-not-started``. On the direct route the
overrides carry the home path, so a home path that holds one of those
characters refuses the launch. Broker exit 5 with a child exit of 127 means the relay
could not start ``codex``: ``codex-not-started``. A live file with two
``thread.started`` events means the broker moved the trial to another account
after a usage limit, in the same workspace the first attempt edited. That
trial is ``broker-retried`` and holds nothing to grade. A pinned run never
retries, because the broker waits instead.

An Antigravity trial records the digest of the account its own ``agy`` log
names. A trial whose request declares an account digest and whose log names
another account, or no single account, is ``account-mismatch`` and holds
nothing to grade.

A brokered Codex launch that exits non-zero takes the label
``trial_support.broker_refusal.classify_broker_exit`` gives for the ``codex``
product: broker exit 5 is ``codex-command-failed`` (``codex`` ran and exited
non-zero), or ``codex-not-started`` when the relay could not start it. The
launch keeps that refusal, so the runner can wait and launch again, or stop,
the way a refused Claude launch does. A Codex launch also names the Codex home
it ran under, so the runner can read that home's user configuration.
"""

from __future__ import annotations

import dataclasses
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from harness_launchers.antigravity import (
    antigravity_account_digest,
    antigravity_session_end,
    antigravity_turn_key,
    antigravity_words,
)
from harness_launchers.codex import (
    brokered_words,
    codex_final_message,
    codex_home,
    codex_thread_count,
    codex_thread_identity,
    codex_turn_key,
    codex_words,
    default_codex_home,
    find_rollout,
    frozen_codex_command,
    is_thread_start,
)
from harness_launchers.config.constants import (
    ANTIGRAVITY_SUCCESS_STATUS,
    BROKER_REPORT_FILE_TEMPLATE,
    DIRECT_ACCOUNT_DIGEST,
    HARNESS_LOG_FILE_TEMPLATE,
    LABEL_ACCOUNT_MISMATCH,
    LABEL_BROKER_RETRIED,
    LABEL_LAUNCH_ERROR,
    LABEL_NO_TELEMETRY,
    LABEL_NONZERO_EXIT,
    LABEL_OK,
    LABEL_SESSION_ERROR,
    LAST_MESSAGE_FILE_TEMPLATE,
    LIVE_STREAM_FILE_TEMPLATE,
    RELAY_FREEZE_MARKETPLACES_FLAG,
    RELAY_SCRIPT,
    REPOSITORY_BROKER_SCRIPT,
    STDERR_FILE_TEMPLATE,
    STREAM_FILE_TEMPLATE,
    TEXT_ENCODING,
)
from harness_launchers.process import CappedCommand, CappedRun, run_capped
from harness_launchers.relay import (
    batch_argument_refusal,
    home_record_path,
    pid_record_path,
)
from harness_suites.config.constants import ANTIGRAVITY_CLI, BROKER_ROUTE, CODEX_CLI
from harness_suites.suite import HarnessSuite, SuiteArm
from trial_support.broker_refusal import BrokerRefusal, classify_broker_exit
from trial_support.config.suite_constants import CODEX_BROKER_PRODUCT
from trial_support.definitions import TrialItemBlocked
from trial_support.provenance import account_digest, read_broker_report


@dataclass(frozen=True)
class HarnessLaunchRequest:
    suite: HarnessSuite
    arm: SuiteArm
    task_id: str
    prompt: str
    trial_id: str
    workspace: Path
    run_directory: Path
    pinned_account_digest: str | None = None


@dataclass(frozen=True)
class TrialLaunch:
    label: str
    detail: str
    exit_code: int | None
    wall_seconds: float
    turn_count: int
    stream_path: Path
    stderr_path: Path
    telemetry_path: Path | None
    final_message: str
    account_digest: str | None
    refusal: BrokerRefusal | None = None
    codex_home: Path | None = None


@dataclass(frozen=True)
class _TrialPaths:
    stream_path: Path
    stderr_path: Path
    last_message_path: Path
    report_path: Path
    live_path: Path
    log_path: Path


def _trial_paths(request: HarnessLaunchRequest) -> _TrialPaths:
    all_names = {"arm": request.arm.arm, "task_id": request.task_id, "trial_id": request.trial_id}
    run_directory = request.run_directory.resolve()
    return _TrialPaths(
        run_directory / STREAM_FILE_TEMPLATE.format(**all_names),
        run_directory / STDERR_FILE_TEMPLATE.format(**all_names),
        run_directory / LAST_MESSAGE_FILE_TEMPLATE.format(**all_names),
        run_directory / BROKER_REPORT_FILE_TEMPLATE.format(**all_names),
        run_directory / LIVE_STREAM_FILE_TEMPLATE.format(**all_names),
        run_directory / HARNESS_LOG_FILE_TEMPLATE.format(**all_names),
    )


def is_brokered(suite: HarnessSuite) -> bool:
    """Report whether the suite's trials start through the account broker.

    Args:
        suite: The suite.

    Returns:
        Whether the suite runs ``codex`` on the broker route.
    """
    return suite.cli == CODEX_CLI and suite.account_route == BROKER_ROUTE


def launch_words(
    request: HarnessLaunchRequest, all_executable_words: tuple[str, ...], all_broker_words: tuple[str, ...]
) -> list[str]:
    """Return the exact argv one trial starts.

    Args:
        request: The trial's suite, arm, prompt and paths.
        all_executable_words: The words that start the harness: ``codex`` (a name the broker resolves, or a
            resolved path on the direct route) or the resolved ``agy`` path.
        all_broker_words: The interpreter and broker script a brokered Codex launch starts.

    Returns:
        The argv. For a brokered Codex suite it is the broker's ``run`` around
        ``relay.py <live file> --freeze-codex-marketplaces codex exec ...``, so
        the live file shows each line while the broker holds the stream, and the
        relay adds the marketplace overrides of the home the broker chose. A
        direct Codex launch carries the overrides of ``CODEX_HOME`` (else ``~/.codex``).
    """
    paths = _trial_paths(request)
    if request.suite.cli == ANTIGRAVITY_CLI:
        return antigravity_words(request.suite, request.arm, request.prompt, paths.log_path, all_executable_words)
    if not is_brokered(request.suite):
        return _direct_codex_words(request, paths, all_executable_words)
    all_relayed_words = (
        sys.executable,
        str(RELAY_SCRIPT),
        str(paths.live_path),
        RELAY_FREEZE_MARKETPLACES_FLAG,
        *all_executable_words,
    )
    all_codex_words = codex_words(request.suite, request.arm, request.workspace, paths.last_message_path, all_relayed_words)
    return brokered_words(
        all_codex_words,
        paths.report_path,
        request.pinned_account_digest,
        all_broker_words,
    )


def _stdin_bytes(request: HarnessLaunchRequest) -> bytes:
    return (
        b""
        if request.suite.cli == ANTIGRAVITY_CLI
        else request.prompt.encode(TEXT_ENCODING)
    )


def _launched_account(request: HarnessLaunchRequest, paths: _TrialPaths) -> str | None:
    if request.suite.cli == ANTIGRAVITY_CLI:
        return antigravity_account_digest(paths.log_path)
    if not is_brokered(request.suite):
        return DIRECT_ACCOUNT_DIGEST
    try:
        return account_digest(paths.report_path, False)
    except TrialItemBlocked:
        return request.pinned_account_digest


def _direct_codex_words(
    request: HarnessLaunchRequest, paths: _TrialPaths, all_executable_words: tuple[str, ...]
) -> list[str]:
    all_codex_words = codex_words(request.suite, request.arm, request.workspace, paths.last_message_path, all_executable_words)
    return frozen_codex_command(all_codex_words, default_codex_home())


def _start_refusal(request: HarnessLaunchRequest, all_executable_words: tuple[str, ...], paths: _TrialPaths) -> str | None:
    if request.suite.cli != CODEX_CLI:
        return None
    all_codex_words = (
        codex_words(request.suite, request.arm, request.workspace, paths.last_message_path, all_executable_words)
        if is_brokered(request.suite)
        else _direct_codex_words(request, paths, all_executable_words)
    )
    resolved_command = shutil.which(all_codex_words[0]) or all_codex_words[0]
    return batch_argument_refusal(resolved_command, all_codex_words[1:])


@dataclass(frozen=True)
class _RunLabel:
    label: str
    detail: str
    refusal: BrokerRefusal | None = None


def _nonzero_label(request: HarnessLaunchRequest, exit_code: int, report_path: Path) -> _RunLabel:
    if not is_brokered(request.suite):
        return _RunLabel(LABEL_NONZERO_EXIT, f"session exited {exit_code}")
    refusal = classify_broker_exit(exit_code, read_broker_report(report_path), CODEX_BROKER_PRODUCT)
    return _RunLabel(refusal.label, refusal.detail, refusal)


def _recorded_home(live_path: Path) -> str:
    try:
        return home_record_path(live_path).read_bytes().decode(TEXT_ENCODING)
    except (OSError, UnicodeDecodeError):
        return ""


def _codex_outcome(
    request: HarnessLaunchRequest, run: CappedRun, paths: _TrialPaths
) -> TrialLaunch:
    report_fields = (
        read_broker_report(paths.report_path) if is_brokered(request.suite) else None
    )
    thread_identity = codex_thread_identity(paths.stream_path) or codex_thread_identity(paths.live_path)
    home = codex_home(report_fields, _recorded_home(paths.live_path))
    rollout_path = None if thread_identity is None else find_rollout(home, thread_identity)
    run_label = _run_label(request, run, paths.report_path)
    label, detail = run_label.label, run_label.detail
    thread_count = codex_thread_count(paths.live_path)
    if is_brokered(request.suite) and thread_count > 1:
        label, detail = LABEL_BROKER_RETRIED, f"the broker ran codex {thread_count} times in one workspace"
    if label == LABEL_OK and rollout_path is None:
        label, detail = LABEL_NO_TELEMETRY, "no rollout file names the stream's thread"
    launch = _trial_launch(
        request,
        run,
        paths,
        _RunLabel(label, detail, run_label.refusal),
        rollout_path,
        codex_final_message(paths.last_message_path),
    )
    return dataclasses.replace(launch, codex_home=home)


def _antigravity_outcome(
    request: HarnessLaunchRequest, run: CappedRun, paths: _TrialPaths
) -> TrialLaunch:
    session_end = antigravity_session_end(paths.stream_path)
    run_label = _run_label(request, run, paths.report_path)
    label, detail = run_label.label, run_label.detail
    if label == LABEL_OK and session_end is None:
        label, detail = LABEL_NO_TELEMETRY, "the stream holds no result event"
    if (
        label == LABEL_OK
        and session_end is not None
        and session_end.status != ANTIGRAVITY_SUCCESS_STATUS
    ):
        label, detail = LABEL_SESSION_ERROR, f"result status {session_end.status!r}"
    signed_in_digest = antigravity_account_digest(paths.log_path)
    declared_digest = request.pinned_account_digest
    if declared_digest is not None and signed_in_digest != declared_digest:
        signed_in_name = "no single account" if signed_in_digest is None else f"account {signed_in_digest}"
        label, detail = LABEL_ACCOUNT_MISMATCH, f"the agy log names {signed_in_name}, not {declared_digest}"
    final_message = session_end.final_text if session_end is not None else ""
    return _trial_launch(
        request, run, paths, _RunLabel(label, detail), paths.stream_path, final_message
    )


def _run_label(request: HarnessLaunchRequest, run: CappedRun, report_path: Path) -> _RunLabel:
    if run.stop_cause is not None:
        return _RunLabel(run.stop_cause, f"stopped after {run.wall_seconds:.0f} s and {run.turn_count} turns")
    if run.exit_code is not None and run.exit_code != 0:
        return _nonzero_label(request, run.exit_code, report_path)
    return _RunLabel(LABEL_OK, "")


def _trial_launch(
    request: HarnessLaunchRequest,
    run: CappedRun,
    paths: _TrialPaths,
    run_label: _RunLabel,
    telemetry_path: Path | None,
    final_message: str,
) -> TrialLaunch:
    return TrialLaunch(
        label=run_label.label,
        detail=run_label.detail,
        exit_code=run.exit_code,
        wall_seconds=run.wall_seconds,
        turn_count=run.turn_count,
        stream_path=paths.stream_path,
        stderr_path=paths.stderr_path,
        telemetry_path=telemetry_path,
        final_message=final_message,
        account_digest=_launched_account(request, paths),
        refusal=run_label.refusal,
    )


def _capped_command(request: HarnessLaunchRequest, paths: _TrialPaths, all_words: list[str]) -> CappedCommand:
    is_codex = request.suite.cli == CODEX_CLI
    return CappedCommand(
        all_words=tuple(all_words),
        working_directory=request.workspace,
        input_bytes=_stdin_bytes(request),
        stream_path=paths.stream_path,
        stderr_path=paths.stderr_path,
        timeout_seconds=request.suite.timeout_seconds,
        max_turns=request.suite.max_turns,
        turn_key=codex_turn_key if is_codex else antigravity_turn_key,
        live_turn_path=paths.live_path if is_brokered(request.suite) else None,
        group_leader_pid_path=pid_record_path(paths.live_path) if is_brokered(request.suite) else None,
        session_start=is_thread_start if is_codex else None,
    )


def _launch_error(paths: _TrialPaths, detail: str) -> TrialLaunch:
    return TrialLaunch(
        LABEL_LAUNCH_ERROR, detail, None, 0.0, 0, paths.stream_path, paths.stderr_path, None, "", None
    )


def launch_trial(
    request: HarnessLaunchRequest,
    all_executable_words: tuple[str, ...],
    all_broker_words: tuple[str, ...] = (sys.executable, str(REPOSITORY_BROKER_SCRIPT)),
) -> TrialLaunch:
    """Run one trial in its workspace under the suite's caps and return its telemetry paths and label.

    Args:
        request: The trial's suite, arm, task, prompt, workspace and run directory.
        all_executable_words: The words that start the harness, as ``launch_words`` takes them.
        all_broker_words: The interpreter and broker script a brokered Codex launch starts,
            the checkout's broker unless a test passes its own.

    Returns:
        The label, exit code, wall-clock seconds, turn count, stream, stderr and
        telemetry paths, the final message, and the account digest
        (``direct`` on the Codex direct route; None when a brokered report or
        an ``agy`` log names no account).
    """
    paths = _trial_paths(request)
    all_words = launch_words(request, all_executable_words, all_broker_words)
    refusal = _start_refusal(request, all_executable_words, paths)
    if refusal is not None:
        return _launch_error(paths, refusal)
    all_stale_paths = (
        paths.live_path,
        home_record_path(paths.live_path),
        pid_record_path(paths.live_path),
        paths.report_path,
        paths.last_message_path,
        paths.log_path,
    )
    for each_stale_path in all_stale_paths:
        each_stale_path.unlink(missing_ok=True)
    try:
        run = run_capped(_capped_command(request, paths, all_words))
    except OSError as error:
        return _launch_error(paths, f"{type(error).__name__}: {error}")
    if request.suite.cli == CODEX_CLI:
        return _codex_outcome(request, run, paths)
    return _antigravity_outcome(request, run, paths)
