from __future__ import annotations

import hashlib
import json
import os
import secrets
import signal
import subprocess
import sys
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from subprocess_window_access import hidden_window_creation_flags

from ..config.witness_constants import (
    ALL_ALLOWED_SUBPROCESS_ENV_KEYS,
    BATCH_TIMEOUT_MULTIPLIER,
    EXECUTION_TIMEOUT_SECONDS,
    MAX_REPR_LENGTH,
    PAIR_EXECUTOR_WORKERS,
    PROBE_TIMEOUT_SECONDS,
    PROCESS_KILL_TIMEOUT_SECONDS,
    UTF8_ENCODING,
    WORKER_SCRIPT,
)
from .models import (
    BehaviorChange,
    CallableTarget,
    ChangeKind,
    ExecutionObservation,
    InputOrigin,
    ProbeDefinition,
    WitnessInput,
)


@dataclass(frozen=True)
class TargetRunSummary:
    """Side-by-side execution summary for one callable target."""

    all_changes: tuple[BehaviorChange, ...]
    was_observable: bool


@dataclass(frozen=True)
class ProbeRunSummary:
    """Side-by-side execution summary for one repository probe."""

    change: BehaviorChange | None
    did_succeed_on_either_side: bool


def compare_target_side_by_side(
    base_root: Path,
    head_root: Path,
    target: CallableTarget,
    all_inputs: Sequence[WitnessInput],
    timeout_seconds: float = EXECUTION_TIMEOUT_SECONDS,
) -> TargetRunSummary:
    """Run base and head versions of target on all_inputs and return behavior diffs.

    Args:
        base_root: Root directory of the base checkout.
        head_root: Root directory of the head checkout.
        target: Changed callable target to execute.
        all_inputs: Recorded and generated inputs to run on both sides.
        timeout_seconds: Per-input execution timeout in seconds.

    Returns:
        TargetRunSummary with behavioral diffs and observability status.
    """
    if not all_inputs:
        return TargetRunSummary(all_changes=(), was_observable=False)
    with ThreadPoolExecutor(max_workers=PAIR_EXECUTOR_WORKERS) as executor:
        base_future = executor.submit(
            _execute_inputs_in_worktree, base_root, target, all_inputs, timeout_seconds
        )
        head_future = executor.submit(
            _execute_inputs_in_worktree, head_root, target, all_inputs, timeout_seconds
        )
        all_base = base_future.result()
        all_head = head_future.result()
    all_changes: list[BehaviorChange] = []
    has_load_on_both = any(each_obs.did_load for each_obs in all_base) and any(
        each_obs.did_load for each_obs in all_head
    )
    has_success_on_either = any(each_obs.did_succeed for each_obs in all_base) or any(
        each_obs.did_succeed for each_obs in all_head
    )
    has_mutual_timeout = False
    for each_input, each_before, each_after in zip(
        all_inputs, all_base, all_head, strict=True
    ):
        if each_before.did_timeout and each_after.did_timeout:
            has_mutual_timeout = True
        change_kind = classify_observation_pair(each_before, each_after)
        if change_kind != ChangeKind.UNCHANGED:
            all_changes.append(
                BehaviorChange(
                    target_label=target.target_label,
                    change_kind=change_kind,
                    witness_input=each_input,
                    before=each_before,
                    after=each_after,
                )
            )
    was_observable = (
        has_load_on_both and has_success_on_either and not has_mutual_timeout
    ) or (bool(all_changes) and not has_mutual_timeout)
    return TargetRunSummary(all_changes=tuple(all_changes), was_observable=was_observable)


def compare_probe_side_by_side(
    base_root: Path,
    head_root: Path,
    probe: ProbeDefinition,
    timeout_seconds: float = PROBE_TIMEOUT_SECONDS,
) -> ProbeRunSummary:
    """Run one repository probe command in base and head worktrees and compare outcomes.

    Args:
        base_root: Root directory of the base checkout.
        head_root: Root directory of the head checkout.
        probe: Repository probe definition to execute.
        timeout_seconds: Command execution timeout in seconds.

    Returns:
        ProbeRunSummary with any detected BehaviorChange and success flag.
    """
    with ThreadPoolExecutor(max_workers=PAIR_EXECUTOR_WORKERS) as executor:
        base_future = executor.submit(_run_probe_command, base_root, probe, timeout_seconds)
        head_future = executor.submit(_run_probe_command, head_root, probe, timeout_seconds)
        before_obs = base_future.result()
        after_obs = head_future.result()
    did_succeed_either = before_obs.did_succeed or after_obs.did_succeed
    change_kind = classify_observation_pair(before_obs, after_obs)
    if change_kind == ChangeKind.UNCHANGED:
        return ProbeRunSummary(change=None, did_succeed_on_either_side=did_succeed_either)
    probe_input = WitnessInput(
        target_label=f"probe::{probe.name}",
        origin=InputOrigin.PROBE,
        all_positional_arguments=probe.all_command_tokens,
        all_keyword_arguments=(),
        source_note=probe.name,
    )
    return ProbeRunSummary(
        change=BehaviorChange(
            target_label=probe_input.target_label,
            change_kind=change_kind,
            witness_input=probe_input,
            before=before_obs,
            after=after_obs,
        ),
        did_succeed_on_either_side=did_succeed_either,
    )


def classify_observation_pair(
    before: ExecutionObservation,
    after: ExecutionObservation,
) -> ChangeKind:
    """Classify the behavioral difference between a base and head observation.

    Args:
        before: Observation from running the base code.
        after: Observation from running the head code.

    Returns:
        ChangeKind describing whether and how behavior changed.
    """
    if after.did_timeout and not before.did_timeout:
        return ChangeKind.TIMEOUT
    if before.did_timeout and not after.did_timeout:
        return ChangeKind.FIX_CRASH if after.did_succeed else ChangeKind.EXCEPTION_CHANGED
    if before.did_load and not after.did_load:
        return ChangeKind.REGRESSION_CRASH
    if before.did_succeed and not after.did_succeed:
        return ChangeKind.REGRESSION_CRASH
    if not before.did_succeed and after.did_succeed:
        return ChangeKind.FIX_CRASH
    if not before.did_succeed and not after.did_succeed:
        before_err = (
            before.exception_type,
            before.exception_digest or before.exception_message,
            before.stdout_digest or before.stdout_text,
            before.stderr_digest or before.stderr_text,
            before.exit_code,
        )
        after_err = (
            after.exception_type,
            after.exception_digest or after.exception_message,
            after.stdout_digest or after.stdout_text,
            after.stderr_digest or after.stderr_text,
            after.exit_code,
        )
        return ChangeKind.EXCEPTION_CHANGED if before_err != after_err else ChangeKind.UNCHANGED
    if _successful_observations_differ(before, after):
        return ChangeKind.RETURN_CHANGED
    return ChangeKind.UNCHANGED


def _successful_observations_differ(
    before: ExecutionObservation,
    after: ExecutionObservation,
) -> bool:
    before_sig = (
        before.return_digest or before.return_repr,
        before.args_mutation_digest,
        before.stdout_digest or before.stdout_text,
        before.stderr_digest or before.stderr_text,
        before.exit_code,
    )
    after_sig = (
        after.return_digest or after.return_repr,
        after.args_mutation_digest,
        after.stdout_digest or after.stdout_text,
        after.stderr_digest or after.stderr_text,
        after.exit_code,
    )
    return before_sig != after_sig


def _execute_inputs_in_worktree(
    worktree_root: Path,
    target: CallableTarget,
    all_inputs: Sequence[WitnessInput],
    timeout_seconds: float,
) -> tuple[ExecutionObservation, ...]:
    batch_timeout = timeout_seconds * max(1, min(len(all_inputs), BATCH_TIMEOUT_MULTIPLIER))
    batch_observations = _run_worker_batch(worktree_root, target, all_inputs, batch_timeout)
    if batch_observations is not None:
        return batch_observations
    return tuple(
        _run_single_input_or_timeout(worktree_root, target, each_input, timeout_seconds)
        for each_input in all_inputs
    )


def _run_single_input_or_timeout(
    worktree_root: Path,
    target: CallableTarget,
    witness_input: WitnessInput,
    timeout_seconds: float,
) -> ExecutionObservation:
    single = _run_worker_batch(worktree_root, target, (witness_input,), timeout_seconds)
    if single is not None and len(single) == 1:
        return single[0]
    return ExecutionObservation(
        did_succeed=False,
        did_load=True,
        exception_type="TimeoutError",
        exception_message=f"Exceeded {timeout_seconds}s execution limit",
        did_timeout=True,
    )


def _sanitized_environment() -> dict[str, str]:
    allowed_upper = {each_key.upper() for each_key in ALL_ALLOWED_SUBPROCESS_ENV_KEYS}
    environment = {
        each_key: each_setting
        for each_key, each_setting in os.environ.items()
        if each_key.upper() in allowed_upper
    }
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["PYTHONHASHSEED"] = "0"
    environment["PYTHONNOUSERSITE"] = "1"
    return environment


def _kill_process_tree(process: subprocess.Popen[str]) -> None:
    if os.name == "nt":
        try:
            completed = subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(process.pid)],
                capture_output=True,
                check=False,
                timeout=PROCESS_KILL_TIMEOUT_SECONDS,
                creationflags=hidden_window_creation_flags(),
            )
            if completed.returncode != 0:
                process.kill()
        except (OSError, subprocess.SubprocessError):
            process.kill()
        return
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except OSError:
        process.kill()


def _run_subprocess_bounded(
    all_command_tokens: Sequence[str],
    cwd: Path,
    timeout_seconds: float,
    input_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    popen_kwargs: dict[str, object] = {
        "cwd": cwd,
        "stdin": subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": UTF8_ENCODING,
        "errors": "replace",
        "env": _sanitized_environment(),
        "creationflags": hidden_window_creation_flags(),
    }
    if os.name != "nt":
        popen_kwargs["start_new_session"] = True
    process = subprocess.Popen(list(all_command_tokens), **popen_kwargs)
    try:
        stdout_text, stderr_text = process.communicate(
            input=input_text, timeout=timeout_seconds
        )
    except subprocess.TimeoutExpired:
        _kill_process_tree(process)
        try:
            process.communicate(timeout=PROCESS_KILL_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            process.kill()
            if process.stdout is not None:
                process.stdout.close()
            if process.stderr is not None:
                process.stderr.close()
        raise
    return subprocess.CompletedProcess(
        args=list(all_command_tokens),
        returncode=process.returncode or 0,
        stdout=stdout_text or "",
        stderr=stderr_text or "",
    )


def _run_worker_batch(
    worktree_root: Path,
    target: CallableTarget,
    all_inputs: Sequence[WitnessInput],
    timeout_seconds: float,
) -> tuple[ExecutionObservation, ...] | None:
    reply_sentinel = f"__WITNESS_REPLY_{secrets.token_hex(8)}__:"
    payload = _serialize_worker_payload(worktree_root, target, all_inputs, reply_sentinel)
    try:
        completed = _run_subprocess_bounded(
            (sys.executable, "-c", WORKER_SCRIPT),
            cwd=worktree_root,
            timeout_seconds=timeout_seconds,
            input_text=payload,
        )
    except subprocess.TimeoutExpired:
        return None
    except (OSError, subprocess.SubprocessError) as failure:
        return _broadcast_error(all_inputs, type(failure).__name__, str(failure), 0)
    return _parse_worker_reply(completed, all_inputs, reply_sentinel)


def _serialize_worker_payload(
    worktree_root: Path,
    target: CallableTarget,
    all_inputs: Sequence[WitnessInput],
    reply_sentinel: str,
) -> str:
    return json.dumps(
        {
            "worktree": str(worktree_root),
            "module_path": target.module_path,
            "module_name": target.module_name,
            "symbol_name": target.symbol_name,
            "max_repr": MAX_REPR_LENGTH,
            "reply_sentinel": reply_sentinel,
            "inputs": [
                {
                    "args": list(each_input.all_positional_arguments),
                    "kwargs": dict(each_input.all_keyword_arguments),
                }
                for each_input in all_inputs
            ],
        }
    )


def _parse_worker_reply(
    completed: subprocess.CompletedProcess[str],
    all_inputs: Sequence[WitnessInput],
    reply_sentinel: str,
) -> tuple[ExecutionObservation, ...] | None:
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()[:MAX_REPR_LENGTH]
        return _broadcast_error(
            all_inputs,
            "SubprocessError",
            detail or f"exit {completed.returncode}",
            completed.returncode,
        )
    marker_index = completed.stdout.rfind(reply_sentinel)
    if marker_index == -1:
        detail = (completed.stderr or completed.stdout).strip()[:MAX_REPR_LENGTH]
        return _broadcast_error(
            all_inputs,
            "SubprocessError",
            detail or "Worker emitted no framed reply",
            completed.returncode,
        )
    raw_json = completed.stdout[marker_index + len(reply_sentinel) :].strip()
    try:
        raw_records = json.loads(raw_json)
    except ValueError as failure:
        return _broadcast_error(
            all_inputs,
            "SubprocessError",
            f"Worker emitted malformed JSON: {failure}",
            completed.returncode,
        )
    if (
        not isinstance(raw_records, list)
        or len(raw_records) != len(all_inputs)
        or not all(isinstance(each_record, dict) for each_record in raw_records)
    ):
        return _broadcast_error(
            all_inputs,
            "SubprocessError",
            "Worker reply shape did not match input count",
            completed.returncode,
        )
    return tuple(_observation_from_mapping(each_record) for each_record in raw_records)


def _broadcast_error(
    all_inputs: Sequence[WitnessInput],
    exception_type: str,
    exception_message: str,
    exit_code: int,
) -> tuple[ExecutionObservation, ...]:
    return tuple(
        ExecutionObservation(
            did_succeed=False,
            did_load=False,
            exception_type=exception_type,
            exception_message=exception_message,
            exception_digest=_text_digest(f"{exception_type}:{exception_message}"),
            exit_code=exit_code,
        )
        for _ in all_inputs
    )


def _observation_from_mapping(all_record_fields: dict[str, object]) -> ExecutionObservation:
    raw_exit = all_record_fields.get("exit_code", 0)
    return ExecutionObservation(
        did_succeed=bool(all_record_fields.get("did_succeed", False)),
        did_load=bool(all_record_fields.get("did_load", True)),
        return_repr=all_record_fields.get("return_repr")
        if isinstance(all_record_fields.get("return_repr"), str)
        else None,
        return_digest=str(all_record_fields.get("return_digest", "")),
        args_mutation_digest=str(all_record_fields.get("args_mutation_digest", "")),
        exception_type=all_record_fields.get("exception_type")
        if isinstance(all_record_fields.get("exception_type"), str)
        else None,
        exception_message=all_record_fields.get("exception_message")
        if isinstance(all_record_fields.get("exception_message"), str)
        else None,
        exception_digest=str(all_record_fields.get("exception_digest", "")),
        stdout_text=str(all_record_fields.get("stdout_text", "")),
        stdout_digest=str(all_record_fields.get("stdout_digest", "")),
        stderr_text=str(all_record_fields.get("stderr_text", "")),
        stderr_digest=str(all_record_fields.get("stderr_digest", "")),
        exit_code=raw_exit if isinstance(raw_exit, int) else 0,
        did_timeout=bool(all_record_fields.get("did_timeout", False)),
    )


def _run_probe_command(
    worktree_root: Path,
    probe: ProbeDefinition,
    timeout_seconds: float,
) -> ExecutionObservation:
    try:
        completed = _run_subprocess_bounded(
            probe.all_command_tokens,
            cwd=worktree_root,
            timeout_seconds=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        return ExecutionObservation(
            did_succeed=False,
            did_load=True,
            exception_type="TimeoutError",
            exception_message=f"Probe exceeded {timeout_seconds}s limit",
            did_timeout=True,
        )
    except (OSError, subprocess.SubprocessError) as failure:
        return ExecutionObservation(
            did_succeed=False,
            did_load=False,
            exception_type=type(failure).__name__,
            exception_message=str(failure),
            exception_digest=_text_digest(f"{type(failure).__name__}:{failure}"),
        )
    return _observation_from_probe_process(completed)


def _observation_from_probe_process(
    completed: subprocess.CompletedProcess[str],
) -> ExecutionObservation:
    did_succeed = completed.returncode == 0
    full_stderr = completed.stderr
    return ExecutionObservation(
        did_succeed=did_succeed,
        did_load=True,
        return_repr=None,
        exception_type=None if did_succeed else "ProbeExitError",
        exception_message=None
        if did_succeed
        else (full_stderr.strip()[:MAX_REPR_LENGTH] or f"exit {completed.returncode}"),
        exception_digest="" if did_succeed else _text_digest(full_stderr or str(completed.returncode)),
        stdout_text=completed.stdout[:MAX_REPR_LENGTH],
        stdout_digest=_text_digest(completed.stdout),
        stderr_text=full_stderr[:MAX_REPR_LENGTH],
        stderr_digest=_text_digest(full_stderr),
        exit_code=completed.returncode,
        did_timeout=False,
    )


def _text_digest(text: str) -> str:
    return hashlib.sha256(text.encode(UTF8_ENCODING, errors="replace")).hexdigest()
