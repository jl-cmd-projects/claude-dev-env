"""Headless Claude Code trial executor and account broker integration."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from decimal import Decimal
from pathlib import Path
from typing import Protocol

from config.nightly_training_constants import (
    ALL_BROKER_ERROR_EXIT_CODES,
    ALL_BROKER_QUOTA_EXIT_CODES,
    ALL_BROKER_QUOTA_STATUSES,
    BROKER_WAIT_STATUS,
    CLAUDE_CONFIG_DIR_ENV_KEY,
    DEFAULT_TRIAL_TIMEOUT_SECONDS,
    DURATION_DECIMALS,
    STDERR_TAIL_LIMIT,
)
from grader import grade_patch
from models import SetupConfig, TaskSpec, TrialOutcome
from pricing import price_tokens
from sandbox import (
    build_offline_env,
    extract_production_patch,
    materialize_clean_workspace,
)
from setup_config import build_claude_cli_args, materialize_setup


class QuotaExhaustedError(RuntimeError):
    """Raised when an account hits its quota limit and the nightly run should pause."""


class BudgetCapReachedError(QuotaExhaustedError):
    """Raised when session spend reaches a configured per-account or total dollar cap."""


class TrialExecutionError(RuntimeError):
    """Raised when the broker or CLI fails before running any assistant turns."""


class TaskExecutor(Protocol):
    """Callable interface that runs one SetupConfig on one sealed TaskSpec."""

    def run_task(self, task: TaskSpec, setup: SetupConfig) -> TrialOutcome: ...


def _extract_event_account(all_events: object) -> str | None:
    if not isinstance(all_events, list):
        return None
    for each_event in reversed(all_events):
        if not isinstance(each_event, dict):
            continue
        event_type = each_event.get("type")
        if event_type == "attempt":
            chosen = each_event.get("account") or each_event.get("profile")
            if chosen:
                return str(chosen)
        elif event_type == "pick":
            decision = each_event.get("decision")
            if isinstance(decision, dict):
                chosen = decision.get("account") or decision.get("profile")
                if chosen:
                    return str(chosen)
    return None


def _parse_broker_report(
    report_path: Path | None,
) -> tuple[str | None, str | None, str | None]:
    if report_path is None or not report_path.is_file():
        return None, None, None
    try:
        report_payload = json.loads(report_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None, None, None
    if not isinstance(report_payload, dict):
        return None, None, None

    raw_status = report_payload.get("status")
    status = str(raw_status).lower() if raw_status is not None else None

    account_name: str | None = None
    final_action: str | None = None
    final_decision = report_payload.get("final_decision")
    if isinstance(final_decision, dict):
        raw_action = final_decision.get("action")
        if raw_action is not None:
            final_action = str(raw_action).lower()
        chosen = final_decision.get("account") or final_decision.get("profile")
        if chosen:
            account_name = str(chosen)

    if account_name is None:
        account_name = _extract_event_account(report_payload.get("events"))

    return account_name, status, final_action


def parse_stream_json_usage(
    stream_text: str, fallback_model: str
) -> dict[str, int | str]:
    """Extract deduplicated token usage from a Claude Code stream-json transcript.

    Args:
        stream_text: Raw newline-delimited JSON output from ``claude -p``.
        fallback_model: Model identifier used when no assistant message reports one.

    Returns:
        Dictionary with model, token counts, request count, and terminal status.
    """
    by_message: dict[str, dict[str, int | str]] = {}
    terminal_status = "unknown"
    for each_line in stream_text.splitlines():
        stripped = each_line.strip()
        if not stripped:
            continue
        try:
            event = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "result":
            terminal_status = str(event.get("subtype", "success"))
        if event.get("type") != "assistant":
            continue
        assistant_message = event.get("message")
        if not isinstance(assistant_message, dict):
            continue
        model = str(assistant_message.get("model") or fallback_model)
        if model == "<synthetic>":
            continue
        message_id = str(assistant_message.get("id") or f"req-{len(by_message)}")
        usage = assistant_message.get("usage")
        if not isinstance(usage, dict):
            continue
        by_message[message_id] = {
            "model": model,
            "uncached": int(usage.get("input_tokens", 0)),
            "cache_write": int(usage.get("cache_creation_input_tokens", 0)),
            "cache_read": int(usage.get("cache_read_input_tokens", 0)),
            "output": int(usage.get("output_tokens", 0)),
        }
    return {
        "model": next(
            (str(each_usage["model"]) for each_usage in by_message.values()),
            fallback_model,
        ),
        "uncached": sum(int(each_usage["uncached"]) for each_usage in by_message.values()),
        "cache_write": sum(
            int(each_usage["cache_write"]) for each_usage in by_message.values()
        ),
        "cache_read": sum(
            int(each_usage["cache_read"]) for each_usage in by_message.values()
        ),
        "output": sum(int(each_usage["output"]) for each_usage in by_message.values()),
        "requests": len(by_message),
        "terminal_status": terminal_status,
    }


class ClaudeCodeExecutor:
    """Runs headless Claude Code trials in isolated workspaces and grades via separate vault."""

    def __init__(
        self,
        repo_root: Path,
        train_vault_dir: Path,
        *,
        docker_image: str | None = None,
        timeout_seconds: int = DEFAULT_TRIAL_TIMEOUT_SECONDS,
        account_broker_script: Path | None = None,
    ) -> None:
        self.repo_root = repo_root
        self.train_vault_dir = train_vault_dir
        self.docker_image = docker_image
        self.timeout_seconds = timeout_seconds
        self.account_broker_script = account_broker_script

    def _build_invocation(
        self,
        setup: SetupConfig,
        task: TaskSpec,
        config_dir: Path,
        trial_root: Path,
    ) -> tuple[list[str], dict[str, str], Path | None]:
        cli_args = build_claude_cli_args(
            setup, task.prompt, materialized_dir=config_dir
        )
        if self.account_broker_script is not None:
            report_path = trial_root / "broker-report.json"
            command = [
                sys.executable,
                str(self.account_broker_script),
                "run",
                "--product",
                "claude",
                "--report",
                str(report_path),
                "--",
                *cli_args,
            ]
            return command, build_offline_env(), report_path
        return cli_args, build_offline_env({CLAUDE_CONFIG_DIR_ENV_KEY: str(config_dir)}), None

    def _timeout_outcome(
        self, task: TaskSpec, setup: SetupConfig, started: float
    ) -> TrialOutcome:
        return TrialOutcome(
            task_id=task.task_id,
            setup_name=setup.name,
            setup_digest=setup.config_digest,
            model=setup.model,
            passed=False,
            cost_usd=Decimal(0),
            uncached_input_tokens=0,
            cache_write_tokens=0,
            cache_read_tokens=0,
            completion_tokens=0,
            requests=0,
            duration_seconds=time.monotonic() - started,
            terminal_status="timeout",
            error_reason=f"timed out after {self.timeout_seconds}s",
        )

    def _check_broker_status(
        self,
        completed: subprocess.CompletedProcess[str],
        report_path: Path | None,
    ) -> str | None:
        account_name, broker_status, final_action = _parse_broker_report(report_path)
        if self.account_broker_script is None:
            return account_name
        if (
            completed.returncode in ALL_BROKER_QUOTA_EXIT_CODES
            or broker_status in ALL_BROKER_QUOTA_STATUSES
            or final_action == BROKER_WAIT_STATUS
        ):
            raise QuotaExhaustedError(
                f"account broker paused (exit {completed.returncode}, status {broker_status or final_action or 'unknown'})"
            )
        if completed.returncode in ALL_BROKER_ERROR_EXIT_CODES:
            stderr_tail = (completed.stderr or "").strip()[-STDERR_TAIL_LIMIT:]
            raise TrialExecutionError(
                f"account broker failed (exit {completed.returncode}, status {broker_status or 'unknown'}): {stderr_tail}"
            )
        return account_name

    def _grade_and_build_outcome(
        self,
        workspace: Path,
        task: TaskSpec,
        setup: SetupConfig,
        all_usage: dict[str, int | str],
        started: float,
        account_name: str | None,
    ) -> TrialOutcome:
        cost = price_tokens(
            str(all_usage["model"]),
            int(all_usage["uncached"]),
            int(all_usage["cache_write"]),
            int(all_usage["cache_read"]),
            int(all_usage["output"]),
        )
        patch = extract_production_patch(workspace, task)
        grade = grade_patch(
            self.repo_root,
            self.train_vault_dir,
            task,
            patch,
            docker_image=self.docker_image,
        )
        return TrialOutcome(
            task_id=task.task_id,
            setup_name=setup.name,
            setup_digest=setup.config_digest,
            model=str(all_usage["model"]),
            passed=grade.passed,
            cost_usd=cost.total_usd,
            uncached_input_tokens=int(all_usage["uncached"]),
            cache_write_tokens=int(all_usage["cache_write"]),
            cache_read_tokens=int(all_usage["cache_read"]),
            completion_tokens=int(all_usage["output"]),
            requests=int(all_usage["requests"]),
            duration_seconds=round(time.monotonic() - started, DURATION_DECIMALS),
            terminal_status=str(all_usage["terminal_status"]),
            error_reason=None if grade.passed else grade.reason,
            account_name=account_name,
        )

    def run_task(self, task: TaskSpec, setup: SetupConfig) -> TrialOutcome:
        """Execute one headless Claude Code trial and grade its production patch.

        Args:
            task: Sealed TaskSpec to attempt.
            setup: Candidate SetupConfig to materialize and invoke.

        Returns:
            TrialOutcome with grade, exact dollar cost, and token telemetry.

        Raises:
            QuotaExhaustedError: When the account broker signals quota exhaustion.
            TrialExecutionError: When the broker or CLI fails before running turns.
        """
        started = time.monotonic()
        with tempfile.TemporaryDirectory(prefix=f"trial-{task.task_id}-") as trial_dir:
            trial_root = Path(trial_dir)
            workspace = materialize_clean_workspace(
                self.repo_root, task.base_commit, trial_root / "workspace"
            )
            config_dir = materialize_setup(
                self.repo_root, setup, trial_root / "claude-config"
            )
            command, env, report_path = self._build_invocation(
                setup, task, config_dir, trial_root
            )
            try:
                completed = subprocess.run(
                    command,
                    cwd=workspace,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=self.timeout_seconds,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return self._timeout_outcome(task, setup, started)

            account_name = self._check_broker_status(completed, report_path)
            usage = parse_stream_json_usage(
                completed.stdout or "", fallback_model=setup.model
            )
            if completed.returncode != 0 and int(usage["requests"]) == 0:
                stderr_tail = (completed.stderr or "").strip()[-STDERR_TAIL_LIMIT:]
                raise TrialExecutionError(
                    f"CLI exited with code {completed.returncode} and zero parsed assistant requests: {stderr_tail}"
                )
            return self._grade_and_build_outcome(
                workspace, task, setup, usage, started, account_name
            )
