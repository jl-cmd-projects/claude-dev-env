"""Quota-aware, resumable nightly training loop for claude-dev-env setups.

Searches models, reasoning effort, tools, MCP gating, plugins, hooks, rules,
and skills against sealed training tasks, keeping only changes that improve
finished tasks per plan dollar without hurting pass rate, and pruning any
component that earns nothing.

Holdout tasks are never read by this module.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Protocol, Sequence

from paired_stats import evaluate_pair
from grader import grade_patch
from models import (
    PairedVerdict,
    ReactionHypothesis,
    ReasoningEffort,
    SetupConfig,
    TaskSpec,
    TrialOutcome,
    sha256_text,
)
from pricing import price_tokens
from sandbox import build_offline_env, extract_production_patch, materialize_clean_workspace
from setup_config import (
    bare_install_setup,
    build_claude_cli_args,
    current_default_setup,
    materialize_setup,
)

DECISION_HEADER = "ts\tphase\tdecision\twhy\tevidence\tresult\n"
PAUSE_FILENAME = "PAUSE"
REACTIONS_FILENAME = "reactions.jsonl"


class QuotaExhaustedError(RuntimeError):
    """Raised when an account hits its quota limit and the nightly run should pause."""


class BudgetCapReachedError(QuotaExhaustedError):
    """Raised when session spend reaches a configured per-account or total dollar cap."""


class TaskExecutor(Protocol):
    """Callable interface that runs one SetupConfig on one sealed TaskSpec."""

    def run_task(self, task: TaskSpec, setup: SetupConfig) -> TrialOutcome: ...


@dataclass(frozen=True)
class Proposal:
    """One candidate setup change and the hypothesis behind it."""

    phase: str
    hypothesis: str
    setup: SetupConfig


def _sanitize_tsv_cell(value: str) -> str:
    cleaned = value.replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()
    if cleaned and cleaned[0] in ("=", "+", "-", "@", '"'):
        return "'" + cleaned
    return cleaned


def append_decision_row(
    log_path: Path,
    phase: str,
    decision: str,
    why: str,
    evidence: str,
    result: str,
) -> None:
    """Append one show-me-your-work TSV row, creating the header on first write."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if not log_path.exists():
        log_path.write_text(DECISION_HEADER, encoding="utf-8")
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    cells = [_sanitize_tsv_cell(c) for c in (ts, phase, decision, why, evidence, result)]
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write("\t".join(cells) + "\n")


def load_train_tasks(train_tasks_dir: Path, limit: int | None = None) -> list[TaskSpec]:
    """Load public training TaskSpecs in manifest order, preferring certified tasks."""
    certified_path = train_tasks_dir / "certified_manifest.json"
    manifest_path = certified_path if certified_path.is_file() else (train_tasks_dir / "manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("split") != "train":
        raise ValueError(f"Refusing non-train manifest in training loop: {manifest.get('split')}")
    task_ids = list(manifest["task_ids"])
    if limit is not None:
        task_ids = task_ids[:limit]
    specs: list[TaskSpec] = []
    for tid in task_ids:
        data = json.loads((train_tasks_dir / tid / "task.json").read_text(encoding="utf-8"))
        spec = TaskSpec.from_dict(data)
        if spec.split != "train":
            raise ValueError(f"Holdout task {spec.task_id} found inside train_tasks_dir")
        specs.append(spec)
    return specs


def load_recorded_outcomes(trials_path: Path) -> dict[tuple[str, str], TrialOutcome]:
    """Load previously completed (task_id, setup_digest) outcomes for idempotent resume."""
    recorded: dict[tuple[str, str], TrialOutcome] = {}
    if not trials_path.is_file():
        return recorded
    for line in trials_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        outcome = TrialOutcome.from_dict(json.loads(line))
        recorded[(outcome.task_id, outcome.setup_digest)] = outcome
    return recorded


def record_outcome(trials_path: Path, outcome: TrialOutcome) -> None:
    """Append one TrialOutcome to the JSONL checkpoint log."""
    trials_path.parent.mkdir(parents=True, exist_ok=True)
    with trials_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(outcome.to_dict(), sort_keys=True) + "\n")


def read_pause_state(state_dir: Path) -> dict[str, str] | None:
    """Return pause metadata when state_dir/PAUSE exists, else None."""
    pause_path = state_dir / PAUSE_FILENAME
    if not pause_path.is_file():
        return None
    try:
        data = json.loads(pause_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {
                "paused_at": str(data.get("paused_at", "")),
                "reason": str(data.get("reason", "paused by user")),
            }
    except json.JSONDecodeError:
        pass
    return {"paused_at": "", "reason": pause_path.read_text(encoding="utf-8").strip() or "paused by user"}


def pause_loop(state_dir: Path, reason: str = "paused by user") -> dict[str, str]:
    """Write the PAUSE sentinel so scheduled nightly runs skip work until resumed."""
    state_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "paused_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "reason": reason.strip() or "paused by user",
    }
    (state_dir / PAUSE_FILENAME).write_text(
        json.dumps(payload, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return payload


def resume_loop(state_dir: Path) -> bool:
    """Remove the PAUSE sentinel and return True when a pause file existed."""
    pause_path = state_dir / PAUSE_FILENAME
    if not pause_path.is_file():
        return False
    pause_path.unlink()
    return True


def record_reaction(
    state_dir: Path,
    note: str,
    *,
    drop_hooks: Sequence[str] = (),
    drop_rules: Sequence[str] = (),
    drop_skills: Sequence[str] = (),
    drop_plugins: Sequence[str] = (),
    model: str | None = None,
    reasoning_effort: ReasoningEffort | None = None,
) -> ReactionHypothesis:
    """Append one user reaction hypothesis to state_dir/reactions.jsonl."""
    state_dir.mkdir(parents=True, exist_ok=True)
    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fingerprint = sha256_text(
        json.dumps(
            {
                "created_at": created_at,
                "note": note,
                "drop_hooks": list(drop_hooks),
                "drop_rules": list(drop_rules),
                "drop_skills": list(drop_skills),
                "drop_plugins": list(drop_plugins),
                "model": model,
                "reasoning_effort": reasoning_effort,
            },
            sort_keys=True,
        )
    )[:10]
    reaction = ReactionHypothesis(
        reaction_id=fingerprint,
        created_at=created_at,
        note=note.strip(),
        drop_hooks=tuple(drop_hooks),
        drop_rules=tuple(drop_rules),
        drop_skills=tuple(drop_skills),
        drop_plugins=tuple(drop_plugins),
        model=model,
        reasoning_effort=reasoning_effort,
    )
    reactions_path = state_dir / REACTIONS_FILENAME
    with reactions_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(reaction.to_dict(), sort_keys=True) + "\n")
    return reaction


def load_reactions(state_dir: Path) -> list[ReactionHypothesis]:
    """Load recorded user reaction hypotheses from state_dir/reactions.jsonl."""
    reactions_path = state_dir / REACTIONS_FILENAME
    if not reactions_path.is_file():
        return []
    items: list[ReactionHypothesis] = []
    for line in reactions_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        items.append(ReactionHypothesis.from_dict(json.loads(line)))
    return items


def _parse_broker_report(report_path: Path | None) -> tuple[str | None, str | None]:
    if report_path is None or not report_path.is_file():
        return None, None
    try:
        data = json.loads(report_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None, None
    if not isinstance(data, dict):
        return None, None

    raw_status = data.get("status")
    status = str(raw_status).lower() if raw_status is not None else None
    account_name: str | None = None
    events = data.get("events")
    if isinstance(events, list):
        for event in events:
            if not isinstance(event, dict) or event.get("type") != "pick":
                continue
            decision = event.get("decision")
            if not isinstance(decision, dict):
                continue
            chosen = decision.get("account") or decision.get("profile")
            if chosen:
                account_name = str(chosen)
    return account_name, status


def parse_stream_json_usage(stream_text: str, fallback_model: str) -> dict[str, int | str]:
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
            workspace = materialize_clean_workspace(self.repo_root, task.base_commit, tmp_path / "workspace")
            config_dir = materialize_setup(self.repo_root, setup, tmp_path / "claude-config")

            cli_args = build_claude_cli_args(setup, task.prompt, materialized_dir=config_dir)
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
                    cost_usd=Decimal("0"),
                    uncached_input_tokens=0,
                    cache_write_tokens=0,
                    cache_read_tokens=0,
                    output_tokens=0,
                    requests=0,
                    duration_seconds=time.monotonic() - started,
                    terminal_status="timeout",
                    error_reason=f"timed out after {self.timeout_seconds}s",
                )

            account_name, broker_status = _parse_broker_report(report_path)
            if self.account_broker_script is not None and (
                completed.returncode in (2, 3) or broker_status in ("wait", "no_usable_account")
            ):
                raise QuotaExhaustedError(
                    f"account broker paused (exit {completed.returncode}, status {broker_status or 'unknown'})"
                )

            usage = parse_stream_json_usage(completed.stdout or "", fallback_model=setup.model)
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


def _apply_reaction_to_setup(incumbent: SetupConfig, reaction: ReactionHypothesis) -> SetupConfig:
    drop_hooks = set(reaction.drop_hooks)
    drop_rules = set(reaction.drop_rules)
    drop_skills = set(reaction.drop_skills)
    drop_plugins = set(reaction.drop_plugins)
    return replace(
        incumbent,
        name=f"reaction-{reaction.reaction_id}",
        model=reaction.model if reaction.model is not None else incumbent.model,
        reasoning_effort=(
            reaction.reasoning_effort if reaction.reasoning_effort is not None else incumbent.reasoning_effort
        ),
        enabled_hooks=tuple(item for item in incumbent.enabled_hooks if item not in drop_hooks),
        enabled_rules=tuple(item for item in incumbent.enabled_rules if item not in drop_rules),
        enabled_skills=tuple(item for item in incumbent.enabled_skills if item not in drop_skills),
        enabled_plugins=tuple(item for item in incumbent.enabled_plugins if item not in drop_plugins),
    )


def generate_search_proposals(
    incumbent: SetupConfig,
    reactions: Sequence[ReactionHypothesis] = (),
) -> list[Proposal]:
    """Generate ordered search and ablation proposals from the current incumbent setup."""
    proposals: list[Proposal] = []

    for reaction in reactions:
        candidate = _apply_reaction_to_setup(incumbent, reaction)
        if candidate.config_digest == incumbent.config_digest:
            continue
        proposals.append(
            Proposal(
                phase="reaction-hypothesis",
                hypothesis=reaction.note or f"Test user reaction {reaction.reaction_id}",
                setup=candidate,
            )
        )

    if incumbent.mcp_servers != "none" or incumbent.built_in_tools is None:
        proposals.append(
            Proposal(
                phase="coarse-tools",
                hypothesis="Disable MCP servers and restrict built-in tools to core coding tools to cut fixed prompt prefix cost",
                setup=replace(
                    incumbent,
                    name="prune-tools-no-mcp",
                    built_in_tools=("Read", "Edit", "Write", "Glob", "Grep", "Bash"),
                    mcp_servers="none",
                ),
            )
        )

    for model, effort in (
        ("sonnet", "medium"),
        ("sonnet", "high"),
        ("haiku", "high"),
        ("opus", "medium"),
    ):
        if incumbent.model == model and incumbent.reasoning_effort == effort:
            continue
        proposals.append(
            Proposal(
                phase="coarse-model",
                hypothesis=f"Switch to {model} at {effort} effort to test tasks per plan dollar",
                setup=replace(
                    incumbent,
                    name=f"{model}-{effort}",
                    model=model,
                    reasoning_effort=effort,
                ),
            )
        )

    if "lean-start" not in incumbent.enabled_plugins:
        proposals.append(
            Proposal(
                phase="coarse-plugins",
                hypothesis="Enable lean-start plugin to shorten skill listings and defer rarely used tools",
                setup=replace(
                    incumbent,
                    name="enable-lean-start",
                    enabled_plugins=tuple(sorted((*incumbent.enabled_plugins, "lean-start"))),
                ),
            )
        )

    if incumbent.enabled_skills:
        proposals.append(
            Proposal(
                phase="ablation-skills",
                hypothesis="Remove all skills to test whether skill catalog tokens earn their cost",
                setup=replace(incumbent, name="drop-all-skills", enabled_skills=()),
            )
        )
    if incumbent.enabled_rules:
        proposals.append(
            Proposal(
                phase="ablation-rules",
                hypothesis="Remove all rules to test whether rule instructions earn their cost",
                setup=replace(incumbent, name="drop-all-rules", enabled_rules=()),
            )
        )
    if incumbent.enabled_hooks:
        proposals.append(
            Proposal(
                phase="ablation-hooks",
                hypothesis="Remove all hooks to test whether hook overhead earns its cost",
                setup=replace(incumbent, name="drop-all-hooks", enabled_hooks=()),
            )
        )

    for kind, field_name, items in (
        ("hook", "enabled_hooks", incumbent.enabled_hooks),
        ("rule", "enabled_rules", incumbent.enabled_rules),
        ("skill", "enabled_skills", incumbent.enabled_skills),
    ):
        if len(items) > 1:
            half = len(items) // 2
            first_half = items[:half]
            second_half = items[half:]
            proposals.append(
                Proposal(
                    phase=f"ablation-{kind}-split",
                    hypothesis=f"Drop first half of {kind}s ({len(first_half)} items) via binary ablation",
                    setup=replace(incumbent, name=f"drop-{kind}s-first-half", **{field_name: second_half}),
                )
            )
            proposals.append(
                Proposal(
                    phase=f"ablation-{kind}-split",
                    hypothesis=f"Drop second half of {kind}s ({len(second_half)} items) via binary ablation",
                    setup=replace(incumbent, name=f"drop-{kind}s-second-half", **{field_name: first_half}),
                )
            )
        elif len(items) == 1:
            proposals.append(
                Proposal(
                    phase=f"ablation-{kind}-single",
                    hypothesis=f"Drop single {kind} {items[0]} to verify it earns positive value",
                    setup=replace(incumbent, name=f"drop-{kind}-{items[0]}", **{field_name: ()}),
                )
            )

    return proposals


def _track_and_enforce_budget(
    spend_by_account: dict[str, Decimal],
    outcome: TrialOutcome,
    *,
    max_spend_per_account_usd: Decimal | None,
    max_total_spend_usd: Decimal | None,
) -> None:
    account_key = outcome.account_name or "default"
    spend_by_account[account_key] = spend_by_account.get(account_key, Decimal("0")) + outcome.cost_usd
    if max_spend_per_account_usd is not None and spend_by_account[account_key] >= max_spend_per_account_usd:
        raise BudgetCapReachedError(
            f"account '{account_key}' reached spend cap (${spend_by_account[account_key]:.4f} >= ${max_spend_per_account_usd:.2f})"
        )
    if max_total_spend_usd is not None:
        total_spend = sum(spend_by_account.values(), Decimal("0"))
        if total_spend >= max_total_spend_usd:
            raise BudgetCapReachedError(
                f"session reached total spend cap (${total_spend:.4f} >= ${max_total_spend_usd:.2f})"
            )


def run_paired_comparison(
    tasks: Sequence[TaskSpec],
    baseline: SetupConfig,
    candidate: SetupConfig,
    executor: TaskExecutor,
    trials_path: Path,
    *,
    min_pairs: int = 20,
    max_pass_rate_drop: float = 0.0,
    min_gain_ratio: Decimal = Decimal("1.05"),
    max_spend_per_account_usd: Decimal | None = Decimal("2.00"),
    max_total_spend_usd: Decimal | None = None,
    spend_by_account: dict[str, Decimal] | None = None,
) -> PairedVerdict:
    """Run interleaved paired trials for baseline and candidate with idempotent resume."""
    recorded = load_recorded_outcomes(trials_path)
    tracker = spend_by_account if spend_by_account is not None else {}
    base_outcomes: list[TrialOutcome] = []
    cand_outcomes: list[TrialOutcome] = []

    for index, task in enumerate(tasks):
        order = (baseline, candidate) if index % 2 == 0 else (candidate, baseline)
        for setup in order:
            key = (task.task_id, setup.config_digest)
            if key not in recorded:
                outcome = executor.run_task(task, setup)
                record_outcome(trials_path, outcome)
                recorded[key] = outcome
                _track_and_enforce_budget(
                    tracker,
                    outcome,
                    max_spend_per_account_usd=max_spend_per_account_usd,
                    max_total_spend_usd=max_total_spend_usd,
                )
        base_outcomes.append(recorded[(task.task_id, baseline.config_digest)])
        cand_outcomes.append(recorded[(task.task_id, candidate.config_digest)])

    return evaluate_pair(
        base_outcomes,
        cand_outcomes,
        min_pairs=min_pairs,
        max_pass_rate_drop=max_pass_rate_drop,
        min_gain_ratio=min_gain_ratio,
    )


def run_baseline_only(
    repo_root: Path,
    train_tasks_dir: Path,
    state_dir: Path,
    executor: TaskExecutor,
    *,
    pairs_per_verdict: int = 20,
    model: str = "opus",
    reasoning_effort: ReasoningEffort = "high",
    max_spend_per_account_usd: Decimal | None = Decimal("2.00"),
    max_total_spend_usd: Decimal | None = None,
) -> dict[str, object]:
    """Run only the current-default baseline setup on training tasks and log cost per pass."""
    state_dir.mkdir(parents=True, exist_ok=True)
    trials_path = state_dir / "trials.jsonl"
    decision_log = state_dir / "decision.tsv"
    baseline = current_default_setup(repo_root, model=model, reasoning_effort=reasoning_effort)

    pause_state = read_pause_state(state_dir)
    if pause_state is not None:
        append_decision_row(
            decision_log,
            "baseline-only",
            "skipped baseline run while paused",
            pause_state["reason"],
            PAUSE_FILENAME,
            "paused-user",
        )
        return {
            "setup_name": baseline.name,
            "setup_digest": baseline.config_digest,
            "paused": True,
            "pause_reason": pause_state["reason"],
            "paused_for_quota": False,
            "paused_for_budget": False,
            "tasks_evaluated": 0,
            "passes": 0,
            "total_cost_usd": "0",
            "cost_per_pass_usd": "0",
            "spend_by_account_usd": {},
        }

    tasks = load_train_tasks(train_tasks_dir, limit=pairs_per_verdict)
    recorded = load_recorded_outcomes(trials_path)
    spend_by_account: dict[str, Decimal] = {}
    outcomes: list[TrialOutcome] = []
    paused_for_quota = False
    paused_for_budget = False

    for task in tasks:
        key = (task.task_id, baseline.config_digest)
        if key not in recorded:
            try:
                outcome = executor.run_task(task, baseline)
                record_outcome(trials_path, outcome)
                recorded[key] = outcome
                outcomes.append(outcome)
                _track_and_enforce_budget(
                    spend_by_account,
                    outcome,
                    max_spend_per_account_usd=max_spend_per_account_usd,
                    max_total_spend_usd=max_total_spend_usd,
                )
            except BudgetCapReachedError as exc:
                paused_for_budget = True
                append_decision_row(
                    decision_log,
                    "baseline-only",
                    f"paused baseline run on {task.task_id} at spend cap",
                    str(exc),
                    "trials.jsonl",
                    "paused-budget",
                )
                break
            except QuotaExhaustedError as exc:
                paused_for_quota = True
                append_decision_row(
                    decision_log,
                    "baseline-only",
                    f"paused baseline run on {task.task_id} due to account quota",
                    str(exc),
                    "trials.jsonl",
                    "paused-quota",
                )
                break
        else:
            outcomes.append(recorded[key])

    passes = sum(1 for item in outcomes if item.passed)
    total_cost = sum((item.cost_usd for item in outcomes), Decimal("0"))
    cost_per_pass = (total_cost / Decimal(passes)) if passes > 0 else Decimal("0")
    append_decision_row(
        decision_log,
        "baseline-only",
        f"evaluated {baseline.name} ({model}/{reasoning_effort}) on {len(outcomes)} tasks",
        "record baseline pass rate and plan dollar cost per passed task",
        f"trials.jsonl ({baseline.config_digest})",
        f"pass {passes}/{len(outcomes)}, cost ${total_cost:.4f}, $/pass ${cost_per_pass:.4f}",
    )
    return {
        "setup_name": baseline.name,
        "setup_digest": baseline.config_digest,
        "paused": False,
        "paused_for_quota": paused_for_quota,
        "paused_for_budget": paused_for_budget,
        "tasks_evaluated": len(outcomes),
        "passes": passes,
        "total_cost_usd": f"{total_cost:.6f}",
        "cost_per_pass_usd": f"{cost_per_pass:.6f}",
        "spend_by_account_usd": {k: f"{v:.6f}" for k, v in sorted(spend_by_account.items())},
    }


def run_nightly_session(
    repo_root: Path,
    train_tasks_dir: Path,
    state_dir: Path,
    executor: TaskExecutor,
    *,
    pairs_per_verdict: int = 200,
    min_pairs: int = 20,
    max_verdicts: int = 2,
    min_gain_ratio: Decimal = Decimal("1.05"),
    max_pass_rate_drop: float = 0.0,
    max_spend_per_account_usd: Decimal | None = Decimal("2.00"),
    max_total_spend_usd: Decimal | None = None,
    model: str = "opus",
    reasoning_effort: ReasoningEffort = "high",
) -> dict[str, object]:
    """Execute one quota-bounded nightly training session and persist incumbent state."""
    state_dir.mkdir(parents=True, exist_ok=True)
    trials_path = state_dir / "trials.jsonl"
    decision_log = state_dir / "decision.tsv"
    incumbent_path = state_dir / "incumbent.json"
    tested_path = state_dir / "tested_digests.json"

    default_baseline = current_default_setup(repo_root, model=model, reasoning_effort=reasoning_effort)
    bare_baseline = bare_install_setup(model=default_baseline.model, reasoning_effort=default_baseline.reasoning_effort)

    if incumbent_path.is_file():
        incumbent = SetupConfig.from_dict(json.loads(incumbent_path.read_text(encoding="utf-8")))
    else:
        incumbent = default_baseline
        incumbent_path.write_text(json.dumps(incumbent.to_dict(), indent=2) + "\n", encoding="utf-8")

    pause_state = read_pause_state(state_dir)
    if pause_state is not None:
        append_decision_row(
            decision_log,
            "session",
            "skipped nightly session while paused",
            pause_state["reason"],
            PAUSE_FILENAME,
            "paused-user",
        )
        return {
            "incumbent_name": incumbent.name,
            "incumbent_digest": incumbent.config_digest,
            "paused": True,
            "pause_reason": pause_state["reason"],
            "verdicts_completed": 0,
            "paused_for_quota": False,
            "paused_for_budget": False,
            "spend_by_account_usd": {},
            "verdicts": [],
        }

    tasks = load_train_tasks(train_tasks_dir, limit=pairs_per_verdict)
    tested_digests: set[str] = (
        set(json.loads(tested_path.read_text(encoding="utf-8"))) if tested_path.is_file() else {incumbent.config_digest}
    )

    verdicts_run: list[dict[str, object]] = []
    spend_by_account: dict[str, Decimal] = {}
    paused_for_quota = False
    paused_for_budget = False

    if bare_baseline.config_digest not in tested_digests and len(verdicts_run) < max_verdicts:
        try:
            bare_verdict = run_paired_comparison(
                tasks,
                default_baseline,
                bare_baseline,
                executor,
                trials_path,
                min_pairs=min_pairs,
                max_pass_rate_drop=max_pass_rate_drop,
                min_gain_ratio=min_gain_ratio,
                max_spend_per_account_usd=max_spend_per_account_usd,
                max_total_spend_usd=max_total_spend_usd,
                spend_by_account=spend_by_account,
            )
            tested_digests.add(bare_baseline.config_digest)
            verdicts_run.append(bare_verdict.to_dict())
            append_decision_row(
                decision_log,
                "baseline-calibration",
                f"compared bare-install against current-default on {bare_verdict.n_pairs} pairs",
                "measure overhead of full claude-dev-env against bare install",
                f"trials.jsonl ({bare_baseline.config_digest})",
                f"{bare_verdict.verdict} ({bare_verdict.gain_ratio:.2f}x, pass {bare_verdict.candidate_passes}/{bare_verdict.n_pairs} vs {bare_verdict.baseline_passes}/{bare_verdict.n_pairs})",
            )
            if bare_verdict.verdict == "keep":
                incumbent = bare_baseline
                incumbent_path.write_text(json.dumps(incumbent.to_dict(), indent=2) + "\n", encoding="utf-8")
        except BudgetCapReachedError as exc:
            paused_for_budget = True
            append_decision_row(
                decision_log,
                "baseline-calibration",
                "paused during bare-install calibration at spend cap",
                str(exc),
                "trials.jsonl",
                "paused-budget",
            )
        except QuotaExhaustedError:
            paused_for_quota = True

    if not paused_for_quota and not paused_for_budget:
        reactions = load_reactions(state_dir)
        for proposal in generate_search_proposals(incumbent, reactions=reactions):
            if len(verdicts_run) >= max_verdicts:
                break
            if proposal.setup.config_digest in tested_digests:
                continue
            try:
                verdict = run_paired_comparison(
                    tasks,
                    incumbent,
                    proposal.setup,
                    executor,
                    trials_path,
                    min_pairs=min_pairs,
                    max_pass_rate_drop=max_pass_rate_drop,
                    min_gain_ratio=min_gain_ratio,
                    max_spend_per_account_usd=max_spend_per_account_usd,
                    max_total_spend_usd=max_total_spend_usd,
                    spend_by_account=spend_by_account,
                )
            except BudgetCapReachedError as exc:
                paused_for_budget = True
                append_decision_row(
                    decision_log,
                    proposal.phase,
                    f"paused during {proposal.setup.name} at spend cap",
                    str(exc),
                    "trials.jsonl",
                    "paused-budget",
                )
                break
            except QuotaExhaustedError:
                paused_for_quota = True
                append_decision_row(
                    decision_log,
                    proposal.phase,
                    f"paused during {proposal.setup.name} due to account quota",
                    "stop cleanly and resume remaining pairs on next nightly window",
                    "trials.jsonl",
                    "paused-quota",
                )
                break

            tested_digests.add(proposal.setup.config_digest)
            verdicts_run.append(verdict.to_dict())
            append_decision_row(
                decision_log,
                proposal.phase,
                f"tested {proposal.setup.name} against {incumbent.name} on {verdict.n_pairs} pairs",
                proposal.hypothesis,
                f"trials.jsonl ({proposal.setup.config_digest})",
                f"{verdict.verdict} ({verdict.gain_ratio:.2f}x, 95% CI [{verdict.gain_ratio_ci_low:.2f}x,{verdict.gain_ratio_ci_high:.2f}x], pass {verdict.candidate_passes} vs {verdict.baseline_passes})",
            )
            if verdict.verdict == "keep":
                incumbent = proposal.setup
                incumbent_path.write_text(json.dumps(incumbent.to_dict(), indent=2) + "\n", encoding="utf-8")

    tested_path.write_text(json.dumps(sorted(tested_digests), indent=2) + "\n", encoding="utf-8")
    return {
        "incumbent_name": incumbent.name,
        "incumbent_digest": incumbent.config_digest,
        "paused": False,
        "verdicts_completed": len(verdicts_run),
        "paused_for_quota": paused_for_quota,
        "paused_for_budget": paused_for_budget,
        "spend_by_account_usd": {k: f"{v:.6f}" for k, v in sorted(spend_by_account.items())},
        "verdicts": verdicts_run,
    }


def _build_status_report(state_dir: Path) -> dict[str, object]:
    pause_state = read_pause_state(state_dir)
    incumbent_path = state_dir / "incumbent.json"
    incumbent = (
        json.loads(incumbent_path.read_text(encoding="utf-8"))
        if incumbent_path.is_file()
        else None
    )
    trials = load_recorded_outcomes(state_dir / "trials.jsonl")
    reactions = load_reactions(state_dir)
    return {
        "state_dir": str(state_dir),
        "paused": pause_state is not None,
        "pause_state": pause_state,
        "incumbent_name": incumbent.get("name") if isinstance(incumbent, dict) else None,
        "recorded_trials": len(trials),
        "recorded_reactions": len(reactions),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one quota-bounded nightly training session.")
    parser.add_argument("--repo-root", type=Path, default=None)
    parser.add_argument("--train-tasks-dir", type=Path, default=None)
    parser.add_argument("--train-vault-dir", type=Path, default=None)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--pairs-per-verdict", type=int, default=200)
    parser.add_argument("--min-pairs", type=int, default=20)
    parser.add_argument("--max-verdicts", type=int, default=2)
    parser.add_argument("--docker-image", type=str, default=None)
    parser.add_argument("--account-broker", type=Path, default=None)
    parser.add_argument("--baseline-only", action="store_true")
    parser.add_argument("--model", type=str, default="opus")
    parser.add_argument("--effort", type=str, default="high")
    parser.add_argument("--pause", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--add-reaction", action="store_true")
    parser.add_argument("--reaction-note", type=str, default="")
    parser.add_argument("--drop-hook", action="append", default=[])
    parser.add_argument("--drop-rule", action="append", default=[])
    parser.add_argument("--drop-skill", action="append", default=[])
    parser.add_argument("--drop-plugin", action="append", default=[])
    parser.add_argument("--max-spend-per-account-usd", type=Decimal, default=Decimal("2.00"))
    args = parser.parse_args(argv)

    if args.pause:
        payload = pause_loop(args.state_dir, reason=args.reaction_note or "paused by user")
        print(json.dumps({"paused": True, **payload}, indent=2))
        return 0

    if args.resume:
        removed = resume_loop(args.state_dir)
        print(json.dumps({"paused": False, "resumed": removed}, indent=2))
        return 0

    if args.status:
        print(json.dumps(_build_status_report(args.state_dir), indent=2))
        return 0

    if args.add_reaction:
        reaction = record_reaction(
            args.state_dir,
            note=args.reaction_note or "user reaction hypothesis",
            drop_hooks=args.drop_hook,
            drop_rules=args.drop_rule,
            drop_skills=args.drop_skill,
            drop_plugins=args.drop_plugin,
            model=args.model if "--model" in (argv if argv is not None else sys.argv[1:]) else None,
            reasoning_effort=args.effort if "--effort" in (argv if argv is not None else sys.argv[1:]) else None,
        )
        print(json.dumps(reaction.to_dict(), indent=2))
        return 0

    if args.repo_root is None or args.train_tasks_dir is None or args.train_vault_dir is None:
        parser.error("--repo-root, --train-tasks-dir, and --train-vault-dir are required for training runs")

    executor = ClaudeCodeExecutor(
        args.repo_root,
        args.train_vault_dir,
        docker_image=args.docker_image,
        account_broker_script=args.account_broker,
    )
    if args.baseline_only:
        summary = run_baseline_only(
            args.repo_root,
            args.train_tasks_dir,
            args.state_dir,
            executor,
            pairs_per_verdict=args.pairs_per_verdict,
            model=args.model,
            reasoning_effort=args.effort,
            max_spend_per_account_usd=args.max_spend_per_account_usd,
        )
    else:
        summary = run_nightly_session(
            args.repo_root,
            args.train_tasks_dir,
            args.state_dir,
            executor,
            pairs_per_verdict=args.pairs_per_verdict,
            min_pairs=args.min_pairs,
            max_verdicts=args.max_verdicts,
            max_spend_per_account_usd=args.max_spend_per_account_usd,
            model=args.model,
            reasoning_effort=args.effort,
        )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
