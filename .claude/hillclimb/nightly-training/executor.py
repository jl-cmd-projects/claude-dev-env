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

from grader import grade_patch
from models import SetupConfig, TaskSpec, TrialOutcome
from pricing import price_tokens
from sandbox import (
    build_offline_env,
    extract_production_patch,
    materialize_clean_workspace,
)
from setup_config import build_claude_cli_args, materialize_setup

BROKER_QUOTA_EXIT_CODES = frozenset({3, 4})
BROKER_ERROR_EXIT_CODES = frozenset({2, 6, 127})


class QuotaExhaustedError(RuntimeError):
    """Raised when an account hits its quota limit and the nightly run should pause."""


class BudgetCapReachedError(QuotaExhaustedError):
    """Raised when session spend reaches a configured per-account or total dollar cap."""


class TrialExecutionError(RuntimeError):
    """Raised when the broker or CLI fails before running any assistant turns."""


class TaskExecutor(Protocol):
    """Callable interface that runs one SetupConfig on one sealed TaskSpec."""

    def run_task(self, task: TaskSpec, setup: SetupConfig) -> TrialOutcome: ...


def _parse_broker_report(
    report_path: Path | None,
) -> tuple[str | None, str | None, str | None]:
    if report_path is None or not report_path.is_file():
        return None, None, None
    try:
        data = json.loads(report_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None, None, None
    if not isinstance(data, dict):
        return None, None, None

    raw_status = data.get("status")
    status = str(raw_status).lower() if raw_status is not None else None

    account_name: str | None = None
    final_action: str | None = None
    final_decision = data.get("final_decision")
    if isinstance(final_decision, dict):
        raw_action = final_decision.get("action")
        if raw_action is not None:
            final_action = str(raw_action).lower()
        chosen = final_decision.get("account") or final_decision.get("profile")
        if chosen:
            account_name = str(chosen)

    if account_name is None:
        events = data.get("events")
        if isinstance(events, list):
            for event in reversed(events):
                if not isinstance(event, dict):
                    continue
                event_type = event.get("type")
                if event_type == "attempt":
                    chosen = event.get("account") or event.get("profile")
                    if chosen:
                        account_name = str(chosen)
                        break
                elif event_type == "pick":
                    decision = event.get("decision")
                    if isinstance(decision, dict):
                        chosen = decision.get("account") or decision.get("profile")
                        if chosen:
                            account_name = str(chosen)
                            break

    return account_name, status, final_action


def parse_stream_json_usage(
    stream_text: str, fallback_model: str
) -> dict[str, int | str]:
    """Extract deduplicated token usage from a Claude Code stream-json transcript."""
    by_msg: dict[str, dict[str, int | str]] = {}
    terminal_status = "unknown"
    for line in stream_text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "result":
            terminal_status = str(event.get("subtype", "success"))
        if event.get("type") != "assistant":
            continue
        msg = event.get("message")
        if not isinstance(msg, dict):
            continue
        model = str(msg.get("model") or fallback_model)
        if model == "<synthetic>":
            continue
        msg_id = str(msg.get("id") or f"req-{len(by_msg)}")
        usage = msg.get("usage")
        if not isinstance(usage, dict):
            continue
        by_msg[msg_id] = {
            "model": model,
            "uncached": int(usage.get("input_tokens", 0)),
            "cache_write": int(usage.get("cache_creation_input_tokens", 0)),
            "cache_read": int(usage.get("cache_read_input_tokens", 0)),
            "output": int(usage.get("output_tokens", 0)),
        }
    return {
        "model": next((str(v["model"]) for v in by_msg.values()), fallback_model),
        "uncached": sum(int(v["uncached"]) for v in by_msg.values()),
        "cache_write": sum(int(v["cache_write"]) for v in by_msg.values()),
        "cache_read": sum(int(v["cache_read"]) for v in by_msg.values()),
        "output": sum(int(v["output"]) for v in by_msg.values()),
        "requests": len(by_msg),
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
        timeout_seconds: int = 300,
        account_broker_script: Path | None = None,
    ) -> None:
        self.repo_root = repo_root
        self.train_vault_dir = train_vault_dir
        self.docker_image = docker_image
        self.timeout_seconds = timeout_seconds
        self.account_broker_script = account_broker_script

    def run_task(self, task: TaskSpec, setup: SetupConfig) -> TrialOutcome:
        started = time.monotonic()
        with tempfile.TemporaryDirectory(prefix=f"trial-{task.task_id}-") as tmp:
            tmp_path = Path(tmp)
            workspace = materialize_clean_workspace(
                self.repo_root, task.base_commit, tmp_path / "workspace"
            )
            config_dir = materialize_setup(
                self.repo_root, setup, tmp_path / "claude-config"
            )

            cli_args = build_claude_cli_args(
                setup, task.prompt, materialized_dir=config_dir
            )
            report_path: Path | None = None
            if self.account_broker_script is not None:
                report_path = tmp_path / "broker-report.json"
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
                env = build_offline_env()
            else:
                command = cli_args
                env = build_offline_env({"CLAUDE_CONFIG_DIR": str(config_dir)})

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
                    output_tokens=0,
                    requests=0,
                    duration_seconds=time.monotonic() - started,
                    terminal_status="timeout",
                    error_reason=f"timed out after {self.timeout_seconds}s",
                )

            account_name, broker_status, final_action = _parse_broker_report(
                report_path
            )
            if self.account_broker_script is not None:
                if (
                    completed.returncode in BROKER_QUOTA_EXIT_CODES
                    or broker_status in ("wait", "no_usable_account")
                    or final_action == "wait"
                ):
                    raise QuotaExhaustedError(
                        f"account broker paused (exit {completed.returncode}, status {broker_status or final_action or 'unknown'})"
                    )
                if completed.returncode in BROKER_ERROR_EXIT_CODES:
                    stderr_tail = (completed.stderr or "").strip()[-240:]
                    raise TrialExecutionError(
                        f"account broker failed (exit {completed.returncode}, status {broker_status or 'unknown'}): {stderr_tail}"
                    )

            usage = parse_stream_json_usage(
                completed.stdout or "", fallback_model=setup.model
            )
            if completed.returncode != 0 and int(usage["requests"]) == 0:
                stderr_tail = (completed.stderr or "").strip()[-240:]
                raise TrialExecutionError(
                    f"CLI exited with code {completed.returncode} and zero parsed assistant requests: {stderr_tail}"
                )

            cost = price_tokens(
                str(usage["model"]),
                int(usage["uncached"]),
                int(usage["cache_write"]),
                int(usage["cache_read"]),
                int(usage["output"]),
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
                model=str(usage["model"]),
                passed=grade.passed,
                cost_usd=cost.total_usd,
                uncached_input_tokens=int(usage["uncached"]),
                cache_write_tokens=int(usage["cache_write"]),
                cache_read_tokens=int(usage["cache_read"]),
                output_tokens=int(usage["output"]),
                requests=int(usage["requests"]),
                duration_seconds=round(time.monotonic() - started, 3),
                terminal_status=str(usage["terminal_status"]),
                error_reason=None if grade.passed else grade.reason,
                account_name=account_name,
            )
