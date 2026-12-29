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
import tempfile
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Protocol, Sequence

from paired_stats import evaluate_pair
from grader import grade_patch
from models import PairedVerdict, SetupConfig, TaskSpec, TrialOutcome
from pricing import price_tokens
from sandbox import build_offline_env, extract_production_patch, materialize_clean_workspace
from setup_config import (
    bare_install_setup,
    build_claude_cli_args,
    current_default_setup,
    materialize_setup,
)

DECISION_HEADER = "ts\tphase\tdecision\twhy\tevidence\tresult\n"


class QuotaExhaustedError(RuntimeError):
    """Raised when an account hits its quota limit and the nightly run should pause."""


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

            cli_args = build_claude_cli_args(setup, task.prompt)
            if self.account_broker_script is not None:
                command = ["python3", str(self.account_broker_script), "run", "--", *cli_args]
            else:
                command = cli_args

            env = build_offline_env({"CLAUDE_CONFIG_DIR": str(config_dir)})
            try:
                completed = subprocess.run(
                    command,
                    cwd=workspace,
                    env=env,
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

            if self.account_broker_script is not None and completed.returncode == 3:
                raise QuotaExhaustedError("account broker reported quota wait (exit 3)")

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
            )


def generate_search_proposals(incumbent: SetupConfig) -> list[Proposal]:
    """Generate ordered search and ablation proposals from the current incumbent setup."""
    proposals: list[Proposal] = []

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
        ("claude-sonnet-5-5", "medium"),
        ("claude-sonnet-5-5", "high"),
        ("claude-haiku-5-5", "high"),
        ("claude-opus-5-5", "medium"),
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


def run_paired_comparison(
    tasks: Sequence[TaskSpec],
    baseline: SetupConfig,
    candidate: SetupConfig,
    executor: TaskExecutor,
    trials_path: Path,
    *,
    min_pairs: int = 20,
    max_pass_rate_drop: float = 0.02,
    min_gain_ratio: Decimal = Decimal("1.05"),
) -> PairedVerdict:
    """Run interleaved paired trials for baseline and candidate with idempotent resume."""
    recorded = load_recorded_outcomes(trials_path)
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
        base_outcomes.append(recorded[(task.task_id, baseline.config_digest)])
        cand_outcomes.append(recorded[(task.task_id, candidate.config_digest)])

    return evaluate_pair(
        base_outcomes,
        cand_outcomes,
        min_pairs=min_pairs,
        max_pass_rate_drop=max_pass_rate_drop,
        min_gain_ratio=min_gain_ratio,
    )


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
) -> dict[str, object]:
    """Execute one quota-bounded nightly training session and persist incumbent state."""
    state_dir.mkdir(parents=True, exist_ok=True)
    trials_path = state_dir / "trials.jsonl"
    decision_log = state_dir / "decision.tsv"
    incumbent_path = state_dir / "incumbent.json"
    tested_path = state_dir / "tested_digests.json"

    tasks = load_train_tasks(train_tasks_dir, limit=pairs_per_verdict)
    default_baseline = current_default_setup(repo_root)
    bare_baseline = bare_install_setup(model=default_baseline.model, reasoning_effort=default_baseline.reasoning_effort)

    if incumbent_path.is_file():
        incumbent = SetupConfig.from_dict(json.loads(incumbent_path.read_text(encoding="utf-8")))
    else:
        incumbent = default_baseline
        incumbent_path.write_text(json.dumps(incumbent.to_dict(), indent=2) + "\n", encoding="utf-8")

    tested_digests: set[str] = (
        set(json.loads(tested_path.read_text(encoding="utf-8"))) if tested_path.is_file() else {incumbent.config_digest}
    )

    verdicts_run: list[dict[str, object]] = []
    paused_for_quota = False

    if bare_baseline.config_digest not in tested_digests and len(verdicts_run) < max_verdicts:
        try:
            bare_verdict = run_paired_comparison(
                tasks,
                default_baseline,
                bare_baseline,
                executor,
                trials_path,
                min_pairs=min_pairs,
                min_gain_ratio=min_gain_ratio,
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
        except QuotaExhaustedError:
            paused_for_quota = True

    if not paused_for_quota:
        for proposal in generate_search_proposals(incumbent):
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
                    min_gain_ratio=min_gain_ratio,
                )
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
        "verdicts_completed": len(verdicts_run),
        "paused_for_quota": paused_for_quota,
        "verdicts": verdicts_run,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one quota-bounded nightly training session.")
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--train-tasks-dir", type=Path, required=True)
    parser.add_argument("--train-vault-dir", type=Path, required=True)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--pairs-per-verdict", type=int, default=200)
    parser.add_argument("--min-pairs", type=int, default=20)
    parser.add_argument("--max-verdicts", type=int, default=2)
    parser.add_argument("--docker-image", type=str, default=None)
    parser.add_argument("--account-broker", type=Path, default=None)
    args = parser.parse_args(argv)

    executor = ClaudeCodeExecutor(
        args.repo_root,
        args.train_vault_dir,
        docker_image=args.docker_image,
        account_broker_script=args.account_broker,
    )
    summary = run_nightly_session(
        args.repo_root,
        args.train_tasks_dir,
        args.state_dir,
        executor,
        pairs_per_verdict=args.pairs_per_verdict,
        min_pairs=args.min_pairs,
        max_verdicts=args.max_verdicts,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
