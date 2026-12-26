"""Bounded headless Claude capture and stored-handoff replay."""

import argparse
import ctypes
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import IO

from handoff_checks.config.constants import (
    ALL_ACCOUNT_BROKER_RELATIVE_PARTS,
    ALL_BROKER_RUN_ARGUMENTS,
    ALL_CLAUDE_ARGUMENTS,
    ALL_WINDOWS_TREE_KILL_WORDS,
    ATTEMPT_SEPARATOR,
    BROKER_COMMAND_SEPARATOR,
    BROKER_MISSING_REASON,
    CLAUDE_HOME_PARENT_INDEX,
    ERROR_TAIL_LENGTH,
    KERNEL32_LIBRARY_NAME,
    LATENCY_DECIMALS,
    PIPE_DRAIN_GRACE_SECONDS,
    PROCESS_HANDLE_ATTRIBUTE,
    STOPPED_JOB_EXIT_CODE,
    SUITE_ROOT,
    TREE_KILL_TIMEOUT_SECONDS,
    WINDOWS_CHILD_CREATION_FLAGS,
    WINDOWS_CREATE_NO_WINDOW,
    WORKSPACE_SUFFIX,
)
from handoff_checks.grading import (
    EvaluationItemBlocked,
    EvaluationRunFatal,
    digest,
    grade,
)
from handoff_checks.prompting import prompt


def attempt_id(each_case: dict, repeat: int) -> str:
    """Name one repeat of one case.

    Args:
        each_case: Case record.
        repeat: One-based repeat number.

    Returns:
        The case ID joined to the repeat number, such as ``hook-latency#2``.
    """
    return f"{each_case['id']}{ATTEMPT_SEPARATOR}{repeat}"


def account_broker_path() -> Path:
    """Find the account broker in the repository or in the installed home.

    Raises:
        EvaluationRunFatal: Neither location holds the broker script.

    Returns:
        Path of the broker script.
    """
    package_root = SUITE_ROOT.parents[CLAUDE_HOME_PARENT_INDEX]
    for each_relative_parts in ALL_ACCOUNT_BROKER_RELATIVE_PARTS:
        candidate_path = package_root.joinpath(*each_relative_parts)
        if candidate_path.is_file():
            return candidate_path
    raise EvaluationRunFatal(BROKER_MISSING_REASON)


def _command(settings: argparse.Namespace, report_path: Path) -> list[str]:
    return [
        sys.executable,
        str(account_broker_path()),
        *ALL_BROKER_RUN_ARGUMENTS,
        str(report_path),
        BROKER_COMMAND_SEPARATOR,
        settings.claude,
        *ALL_CLAUDE_ARGUMENTS,
        "--model",
        settings.model,
        "--effort",
        settings.effort,
        "--max-budget-usd",
        str(settings.call_cost_usd),
    ]


def _final_event(stdout_text: str) -> dict:
    parsed_stdout = json.loads(stdout_text)
    all_events = parsed_stdout if isinstance(parsed_stdout, list) else [parsed_stdout]
    all_final_events = [
        each_event
        for each_event in all_events
        if isinstance(each_event, dict) and each_event.get("type") == "result"
    ]
    if not all_final_events:
        raise ValueError("no result event")
    return all_final_events[-1]


def _score_capture(
    each_case: dict, completed_call: subprocess.CompletedProcess[str]
) -> dict:
    if completed_call.returncode:
        return {
            "status": "infra_error",
            "failure": "provider_or_launcher",
            "detail": completed_call.stderr[-ERROR_TAIL_LENGTH:],
        }
    final_event = _final_event(completed_call.stdout)
    usage_by_key = {
        "cost_usd": final_event.get("total_cost_usd"),
        "usage": final_event.get("usage"),
        "model_usage": final_event.get("modelUsage"),
        "turns": final_event.get("num_turns"),
    }
    if final_event.get("is_error"):
        failure = str(final_event.get("subtype"))
        return {"status": "infra_error", "failure": failure, **usage_by_key}
    handoff_text = final_event.get("result")
    try:
        handoff_grade = grade(each_case, handoff_text)
    except EvaluationItemBlocked as error:
        return {"status": "output_error", "failure": str(error), **usage_by_key}
    return {
        "status": "scored",
        "handoff": handoff_text,
        "grade": handoff_grade,
        **usage_by_key,
    }


def _kernel32() -> ctypes.CDLL:
    kernel32 = ctypes.WinDLL(KERNEL32_LIBRARY_NAME, use_last_error=True)
    kernel32.CreateJobObjectW.restype = ctypes.c_void_p
    kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p)
    kernel32.AssignProcessToJobObject.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
    kernel32.TerminateJobObject.argtypes = (ctypes.c_void_p, ctypes.c_uint)
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    return kernel32


def _job_holding(child: subprocess.Popen[str]) -> int | None:
    if sys.platform != "win32":
        return None
    job = None
    try:
        kernel32 = _kernel32()
        job = kernel32.CreateJobObjectW(None, None)
        if job and kernel32.AssignProcessToJobObject(job, int(getattr(child, PROCESS_HANDLE_ATTRIBUTE))):
            return int(job)
    except (OSError, AttributeError, TypeError, ValueError, ctypes.ArgumentError):
        pass
    if job:
        _job_call_succeeded(job, "CloseHandle")
    return None


def _job_call_succeeded(job: int | None, call_name: str, *all_arguments: int) -> bool:
    if job is None:
        return False
    try:
        return bool(getattr(_kernel32(), call_name)(job, *all_arguments))
    except (OSError, AttributeError, TypeError, ValueError, ctypes.ArgumentError):
        return False


def _run_windows_taskkill(process_id: int) -> None:
    try:
        subprocess.run(
            [*ALL_WINDOWS_TREE_KILL_WORDS, str(process_id)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            check=False, timeout=TREE_KILL_TIMEOUT_SECONDS, creationflags=WINDOWS_CREATE_NO_WINDOW,
        )
    except (subprocess.TimeoutExpired, OSError):
        return


def _stop_windows_tree(child: subprocess.Popen[str], job: int | None) -> None:
    if not _job_call_succeeded(job, "TerminateJobObject", STOPPED_JOB_EXIT_CODE):
        _run_windows_taskkill(child.pid)
    if child.poll() is None:
        child.kill()


def _close_pipe(pipe: IO[str] | None) -> None:
    if pipe is None:
        return
    try:
        pipe.close()
    except OSError:
        return


def _drain_pipes(child: subprocess.Popen[str]) -> None:
    try:
        child.communicate(timeout=PIPE_DRAIN_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        for each_pipe in (child.stdin, child.stdout, child.stderr):
            _close_pipe(each_pipe)


def _stop_process_tree(child: subprocess.Popen[str], job: int | None) -> None:
    if sys.platform == "win32":
        _stop_windows_tree(child, job)
    else:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except OSError:
            child.kill()
    _drain_pipes(child)


def _run_claude(
    all_command: list[str], prompt_text: str, timeout_seconds: float, working_directory: Path
) -> subprocess.CompletedProcess[str]:
    child = subprocess.Popen(
        all_command,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace", cwd=working_directory,
        start_new_session=sys.platform != "win32",
        creationflags=WINDOWS_CHILD_CREATION_FLAGS if sys.platform == "win32" else 0,
    )
    did_complete = False
    job = None
    try:
        job = _job_holding(child)
        stdout_text, stderr_text = child.communicate(input=prompt_text, timeout=timeout_seconds)
        did_complete = True
    finally:
        if not did_complete:
            _stop_process_tree(child, job)
        _job_call_succeeded(job, "CloseHandle")
    return subprocess.CompletedProcess(all_command, child.returncode, stdout_text, stderr_text)


def _capture(
    each_case: dict,
    repeat: int,
    settings: argparse.Namespace,
    record_root: Path,
    skill_text: str,
) -> dict:
    attempt_name = attempt_id(each_case, repeat).replace(ATTEMPT_SEPARATOR, ".")
    record_stem = str(record_root.resolve() / attempt_name)
    working_directory = Path(record_stem + WORKSPACE_SUFFIX)
    working_directory.mkdir()
    prompt_text = prompt(each_case, skill_text)
    completed_call = _run_claude(
        _command(settings, Path(record_stem + ".broker.json")),
        prompt_text,
        settings.timeout,
        working_directory,
    )
    for each_suffix, each_record_text in (
        (".prompt.txt", prompt_text),
        (".stdout.json", completed_call.stdout),
        (".stderr.txt", completed_call.stderr),
    ):
        Path(record_stem + each_suffix).write_text(each_record_text, encoding="utf-8")
    return {
        "exit_code": completed_call.returncode,
        **_score_capture(each_case, completed_call),
    }


def _attempt_header(
    each_case: dict, repeat: int, settings: argparse.Namespace, skill_text: str
) -> dict:
    return {
        "id": attempt_id(each_case, repeat),
        "case": each_case["id"],
        "repeat": repeat,
        "mode": "fresh_skill_text_with_session_record",
        "arm": settings.arm,
        "model_requested": settings.model,
        "effort": settings.effort,
        "input_sha256": digest(each_case["session_record"].encode()),
        "skill_sha256": digest(skill_text.encode()),
    }


def execute(
    each_case: dict,
    repeat: int,
    settings: argparse.Namespace,
    record_root: Path,
    skill_text: str,
) -> dict:
    """Capture one fresh handoff under its wall-clock and dollar ceilings.

    Args:
        each_case: Session record with hidden labels.
        repeat: One-based repeat number.
        settings: Model, effort, executable, timeout and per-call dollar cap.
        record_root: New run directory.
        skill_text: Full text of the handoff skill under test.

    Returns:
        Captured attempt with status, cost and scoring evidence.

    Raises:
        EvaluationRunFatal: The account broker script is not installed.
    """
    each_attempt = _attempt_header(each_case, repeat, settings, skill_text)
    started = time.monotonic()
    try:
        each_attempt.update(
            _capture(each_case, repeat, settings, record_root, skill_text)
        )
    except EvaluationRunFatal:
        raise
    except subprocess.TimeoutExpired:
        each_attempt.update(status="infra_error", failure="timeout")
    except (ValueError, OSError) as error:
        each_attempt.update(status="output_error", failure="capture", detail=str(error))
    each_attempt["latency_seconds"] = round(
        time.monotonic() - started, LATENCY_DECIMALS
    )
    return each_attempt


def replay(each_case: dict, repeat: int, handoff_by_attempt_id: dict) -> dict:
    """Score one stored handoff with no model call.

    Args:
        each_case: Controller labels.
        repeat: One-based repeat number.
        handoff_by_attempt_id: Captured handoffs by attempt ID.

    Returns:
        Stored-handoff attempt record.
    """
    each_attempt = {
        "id": attempt_id(each_case, repeat),
        "case": each_case["id"],
        "repeat": repeat,
        "mode": "stored_replay",
    }
    try:
        each_attempt.update(
            status="scored",
            grade=grade(each_case, handoff_by_attempt_id[each_attempt["id"]]),
        )
    except (KeyError, EvaluationItemBlocked) as error:
        each_attempt.update(status="output_error", failure=str(error))
    return each_attempt
