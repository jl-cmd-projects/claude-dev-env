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
from decimal import Decimal
from pathlib import Path
from typing import Sequence

from executor import (
    BudgetCapReachedError,
    ClaudeCodeExecutor,
    QuotaExhaustedError,
    TaskExecutor,
    TrialExecutionError,
    parse_stream_json_usage,
)
from models import PairedVerdict, ReasoningEffort, SetupConfig, TaskSpec, TrialOutcome, VALID_REASONING_EFFORTS
from paired_stats import evaluate_pair
from proposals import Proposal, generate_search_proposals
from setup_config import bare_install_setup, current_default_setup
from state import (
    DECISION_HEADER,
    PAUSE_FILENAME,
    REACTIONS_FILENAME,
    append_decision_row,
    build_status_report,
    load_reactions,
    load_recorded_outcomes,
    load_split_tasks,
    load_train_tasks,
    pause_loop,
    read_pause_state,
    record_outcome,
    record_reaction,
    resume_loop,
    write_json_atomic,
)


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


def _format_spend(spend_by_account: dict[str, Decimal]) -> dict[str, str]:
    return {k: f"{v:.6f}" for k, v in sorted(spend_by_account.items())}


def _log_pause_exception(decision_log: Path, phase: str, subject: str, exc: QuotaExhaustedError) -> tuple[bool, bool]:
    if isinstance(exc, BudgetCapReachedError):
        append_decision_row(decision_log, phase, f"paused {subject} at spend cap", str(exc), "trials.jsonl", "paused-budget")
        return False, True
    append_decision_row(
        decision_log,
        phase,
        f"paused {subject} due to account quota",
        str(exc) or "stop cleanly and resume remaining pairs on next nightly window",
        "trials.jsonl",
        "paused-quota",
    )
    return True, False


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
        append_decision_row(decision_log, "baseline-only", "skipped baseline run while paused", pause_state["reason"], PAUSE_FILENAME, "paused-user")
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
            except QuotaExhaustedError as exc:
                paused_for_quota, paused_for_budget = _log_pause_exception(decision_log, "baseline-only", f"baseline run on {task.task_id}", exc)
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
        "spend_by_account_usd": _format_spend(spend_by_account),
    }


def _next_untested_proposal(
    incumbent: SetupConfig,
    default_baseline: SetupConfig,
    bare_baseline: SetupConfig,
    tested_digests: set[str],
    state_dir: Path,
) -> Proposal | None:
    if bare_baseline.config_digest not in tested_digests:
        return Proposal(
            phase="baseline-calibration",
            hypothesis="measure overhead of full claude-dev-env against bare install",
            setup=bare_baseline,
            baseline=default_baseline,
        )
    reactions = load_reactions(state_dir)
    for proposal in generate_search_proposals(incumbent, reactions=reactions):
        if proposal.setup.config_digest not in tested_digests:
            return proposal
    return None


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
        write_json_atomic(incumbent_path, incumbent.to_dict())

    pause_state = read_pause_state(state_dir)
    if pause_state is not None:
        append_decision_row(decision_log, "session", "skipped nightly session while paused", pause_state["reason"], PAUSE_FILENAME, "paused-user")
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

    while len(verdicts_run) < max_verdicts:
        proposal = _next_untested_proposal(incumbent, default_baseline, bare_baseline, tested_digests, state_dir)
        if proposal is None:
            break
        baseline = proposal.baseline or incumbent
        try:
            verdict = run_paired_comparison(
                tasks,
                baseline,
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
        except QuotaExhaustedError as exc:
            paused_for_quota, paused_for_budget = _log_pause_exception(decision_log, proposal.phase, f"during {proposal.setup.name}", exc)
            break

        tested_digests.add(proposal.setup.config_digest)
        verdicts_run.append(verdict.to_dict())
        append_decision_row(
            decision_log,
            proposal.phase,
            f"tested {proposal.setup.name} against {baseline.name} on {verdict.n_pairs} pairs",
            proposal.hypothesis,
            f"trials.jsonl ({proposal.setup.config_digest})",
            f"{verdict.verdict} ({verdict.gain_ratio:.2f}x, 95% CI [{verdict.gain_ratio_ci_low:.2f}x,{verdict.gain_ratio_ci_high:.2f}x], pass {verdict.candidate_passes} vs {verdict.baseline_passes})",
        )
        if verdict.verdict == "keep":
            incumbent = proposal.setup
            write_json_atomic(incumbent_path, incumbent.to_dict())
        write_json_atomic(tested_path, sorted(tested_digests))

    return {
        "incumbent_name": incumbent.name,
        "incumbent_digest": incumbent.config_digest,
        "paused": False,
        "verdicts_completed": len(verdicts_run),
        "paused_for_quota": paused_for_quota,
        "paused_for_budget": paused_for_budget,
        "spend_by_account_usd": _format_spend(spend_by_account),
        "verdicts": verdicts_run,
    }


def _build_arg_parser() -> argparse.ArgumentParser:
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
    parser.add_argument("--model", type=str, default=None)
    parser.add_argument("--effort", type=str, choices=sorted(VALID_REASONING_EFFORTS), default=None)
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
    parser.add_argument("--max-total-spend-usd", type=Decimal, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    if args.pause:
        print(json.dumps({"paused": True, **pause_loop(args.state_dir, reason=args.reaction_note or "paused by user")}, indent=2))
        return 0
    if args.resume:
        print(json.dumps({"paused": False, "resumed": resume_loop(args.state_dir)}, indent=2))
        return 0
    if args.status:
        print(json.dumps(build_status_report(args.state_dir), indent=2))
        return 0
    if args.add_reaction:
        reaction = record_reaction(
            args.state_dir,
            note=args.reaction_note or "user reaction hypothesis",
            drop_hooks=args.drop_hook,
            drop_rules=args.drop_rule,
            drop_skills=args.drop_skill,
            drop_plugins=args.drop_plugin,
            model=args.model,
            reasoning_effort=args.effort,
        )
        print(json.dumps(reaction.to_dict(), indent=2))
        return 0

    if args.repo_root is None or args.train_tasks_dir is None or args.train_vault_dir is None:
        parser.error("--repo-root, --train-tasks-dir, and --train-vault-dir are required for training runs")

    run_model = args.model or "opus"
    run_effort: ReasoningEffort = args.effort or "high"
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
            model=run_model,
            reasoning_effort=run_effort,
            max_spend_per_account_usd=args.max_spend_per_account_usd,
            max_total_spend_usd=args.max_total_spend_usd,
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
            max_total_spend_usd=args.max_total_spend_usd,
            model=run_model,
            reasoning_effort=run_effort,
        )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
