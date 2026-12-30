"""Quota-aware, resumable nightly training loop for claude-dev-env setups."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from auto_publish import maybe_publish_winner
from config.nightly_training_constants import (
    ALL_VALID_REASONING_EFFORTS,
    DEFAULT_MAX_SPEND_PER_ACCOUNT_USD,
    DEFAULT_MAX_VERDICTS,
    DEFAULT_MIN_GAIN_RATIO,
    DEFAULT_MIN_PAIRS,
    DEFAULT_PAIRS_PER_VERDICT,
    DEFAULT_PUBLISH_MIN_GAIN,
    MODEL_OPUS,
    PAIR_ALTERNATION_MODULUS,
    PAUSE_FILENAME,
)
from executor import (
    BudgetCapReachedError,
    ClaudeCodeExecutor,
    QuotaExhaustedError,
    TaskExecutor,
)
from models import PairedVerdict, ReasoningEffort, SetupConfig, TaskSpec, TrialOutcome
from paired_stats import evaluate_pair
from proposals import Proposal, generate_search_proposals
from setup_config import bare_install_setup, current_default_setup
from state import (
    append_decision_row,
    build_status_report,
    emit_json_stdout,
    load_reactions,
    load_recorded_outcomes,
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
    spend_by_account[account_key] = (
        spend_by_account.get(account_key, Decimal(0)) + outcome.cost_usd
    )
    if (
        max_spend_per_account_usd is not None
        and spend_by_account[account_key] >= max_spend_per_account_usd
    ):
        raise BudgetCapReachedError(
            f"account '{account_key}' reached spend cap "
            f"(${spend_by_account[account_key]:.4f} >= ${max_spend_per_account_usd:.2f})"
        )
    if max_total_spend_usd is not None:
        total_spend = sum(spend_by_account.values(), Decimal(0))
        if total_spend >= max_total_spend_usd:
            raise BudgetCapReachedError(
                f"session reached total spend cap "
                f"(${total_spend:.4f} >= ${max_total_spend_usd:.2f})"
            )


def _format_spend(spend_by_account: dict[str, Decimal]) -> dict[str, str]:
    return {
        acct_key: f"{acct_val:.6f}"
        for acct_key, acct_val in sorted(spend_by_account.items())
    }


def _log_pause_exception(
    decision_log: Path, phase: str, subject: str, exc: QuotaExhaustedError
) -> tuple[bool, bool]:
    if isinstance(exc, BudgetCapReachedError):
        append_decision_row(
            decision_log,
            phase,
            f"paused {subject} at spend cap",
            str(exc),
            "trials.jsonl",
            "paused-budget",
        )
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
    all_tasks: Sequence[TaskSpec],
    baseline: SetupConfig,
    candidate: SetupConfig,
    executor: TaskExecutor,
    trials_path: Path,
    *,
    min_pairs: int = DEFAULT_MIN_PAIRS,
    min_gain_ratio: Decimal = DEFAULT_MIN_GAIN_RATIO,
    max_spend_per_account_usd: Decimal | None = DEFAULT_MAX_SPEND_PER_ACCOUNT_USD,
    max_total_spend_usd: Decimal | None = None,
    spend_by_account: dict[str, Decimal] | None = None,
) -> PairedVerdict:
    """Run interleaved paired trials for baseline and candidate with idempotent resume.

    Args:
        all_tasks: Ordered training TaskSpecs to compare on.
        baseline: Reference SetupConfig.
        candidate: Proposed SetupConfig to evaluate against ``baseline``.
        executor: TaskExecutor executing each uncached trial.
        trials_path: Path to the JSONL trial checkpoint file.
        min_pairs: Minimum shared pairs required for keep/revert verdicts.
        min_gain_ratio: Minimum tasks_per_dollar gain ratio required for keep.
        max_spend_per_account_usd: Optional per-account spend cap in USD.
        max_total_spend_usd: Optional total session spend cap in USD.
        spend_by_account: Optional mutable account spend accumulator.

    Returns:
        PairedVerdict summarizing the paired comparison.
    """
    recorded = load_recorded_outcomes(trials_path)
    tracker = spend_by_account if spend_by_account is not None else {}
    base_outcomes: list[TrialOutcome] = []
    cand_outcomes: list[TrialOutcome] = []

    for each_index, each_task in enumerate(all_tasks):
        order = (
            (baseline, candidate)
            if each_index % PAIR_ALTERNATION_MODULUS == 0
            else (candidate, baseline)
        )
        for each_setup in order:
            key = (each_task.task_id, each_setup.config_digest)
            if key not in recorded:
                outcome = executor.run_task(each_task, each_setup)
                record_outcome(trials_path, outcome)
                recorded[key] = outcome
                _track_and_enforce_budget(
                    tracker,
                    outcome,
                    max_spend_per_account_usd=max_spend_per_account_usd,
                    max_total_spend_usd=max_total_spend_usd,
                )
        base_outcomes.append(recorded[(each_task.task_id, baseline.config_digest)])
        cand_outcomes.append(recorded[(each_task.task_id, candidate.config_digest)])

    return evaluate_pair(
        base_outcomes,
        cand_outcomes,
        min_pairs=min_pairs,
        min_gain_ratio=min_gain_ratio,
    )


def _execute_baseline_tasks(
    all_tasks: Sequence[TaskSpec],
    baseline: SetupConfig,
    executor: TaskExecutor,
    trials_path: Path,
    decision_log: Path,
    *,
    max_spend_per_account_usd: Decimal | None,
    max_total_spend_usd: Decimal | None,
) -> tuple[list[TrialOutcome], dict[str, Decimal], bool, bool]:
    recorded = load_recorded_outcomes(trials_path)
    spend_by_account: dict[str, Decimal] = {}
    outcomes: list[TrialOutcome] = []
    is_paused_for_quota = is_paused_for_budget = False
    for each_task in all_tasks:
        key = (each_task.task_id, baseline.config_digest)
        if key in recorded:
            outcomes.append(recorded[key])
            continue
        try:
            outcome = executor.run_task(each_task, baseline)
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
            is_paused_for_quota, is_paused_for_budget = _log_pause_exception(
                decision_log,
                "baseline-only",
                f"baseline run on {each_task.task_id}",
                exc,
            )
            break
    return outcomes, spend_by_account, is_paused_for_quota, is_paused_for_budget


def _paused_baseline_summary(
    decision_log: Path, baseline: SetupConfig, reason: str
) -> dict[str, object]:
    append_decision_row(
        decision_log,
        "baseline-only",
        "skipped baseline run while paused",
        reason,
        PAUSE_FILENAME,
        "paused-user",
    )
    return {
        "setup_name": baseline.name,
        "setup_digest": baseline.config_digest,
        "paused": True,
        "pause_reason": reason,
        "paused_for_quota": False,
        "paused_for_budget": False,
        "tasks_evaluated": 0,
        "passes": 0,
        "total_cost_usd": "0",
        "cost_per_pass_usd": "0",
        "spend_by_account_usd": {},
    }


def _summarize_baseline_outcomes(
    decision_log: Path,
    baseline: SetupConfig,
    model: str,
    reasoning_effort: ReasoningEffort,
    all_outcomes: list[TrialOutcome],
    spend_by_account: dict[str, Decimal],
    *,
    is_paused_quota: bool,
    is_paused_budget: bool,
) -> dict[str, object]:
    passes = sum(1 for each in all_outcomes if each.passed)
    total_cost = sum((each.cost_usd for each in all_outcomes), Decimal(0))
    cost_per_pass = (total_cost / Decimal(passes)) if passes > 0 else Decimal(0)
    append_decision_row(
        decision_log,
        "baseline-only",
        f"evaluated {baseline.name} ({model}/{reasoning_effort}) on {len(all_outcomes)} tasks",
        "record baseline pass rate and plan dollar cost per passed task",
        f"trials.jsonl ({baseline.config_digest})",
        f"pass {passes}/{len(all_outcomes)}, cost ${total_cost:.4f}, $/pass ${cost_per_pass:.4f}",
    )
    return {
        "setup_name": baseline.name,
        "setup_digest": baseline.config_digest,
        "paused": False,
        "paused_for_quota": is_paused_quota,
        "paused_for_budget": is_paused_budget,
        "tasks_evaluated": len(all_outcomes),
        "passes": passes,
        "total_cost_usd": f"{total_cost:.6f}",
        "cost_per_pass_usd": f"{cost_per_pass:.6f}",
        "spend_by_account_usd": _format_spend(spend_by_account),
    }


def run_baseline_only(
    repo_root: Path,
    train_tasks_dir: Path,
    state_dir: Path,
    executor: TaskExecutor,
    *,
    pairs_per_verdict: int = DEFAULT_MIN_PAIRS,
    model: str = MODEL_OPUS,
    reasoning_effort: ReasoningEffort = "high",
    max_spend_per_account_usd: Decimal | None = DEFAULT_MAX_SPEND_PER_ACCOUNT_USD,
    max_total_spend_usd: Decimal | None = None,
) -> dict[str, object]:
    """Run only the current-default baseline setup on training tasks and log cost per pass.

    Args:
        repo_root: Repository root for baseline inventory discovery.
        train_tasks_dir: Public training task directory.
        state_dir: Persistent state directory for checkpoints and decision log.
        executor: TaskExecutor running each trial.
        pairs_per_verdict: Maximum number of training tasks to evaluate.
        model: Model identifier for the baseline setup.
        reasoning_effort: Reasoning effort level for the baseline setup.
        max_spend_per_account_usd: Optional per-account spend cap in USD.
        max_total_spend_usd: Optional total session spend cap in USD.

    Returns:
        Summary dictionary with pass count, total cost, and pause flags.
    """
    state_dir.mkdir(parents=True, exist_ok=True)
    decision_log = state_dir / "decision.tsv"
    baseline = current_default_setup(
        repo_root, model=model, reasoning_effort=reasoning_effort
    )
    pause_state = read_pause_state(state_dir)
    if pause_state is not None:
        return _paused_baseline_summary(decision_log, baseline, pause_state["reason"])
    tasks = load_train_tasks(train_tasks_dir, limit=pairs_per_verdict)
    outcomes, spend_by_account, paused_quota, paused_budget = _execute_baseline_tasks(
        tasks,
        baseline,
        executor,
        state_dir / "trials.jsonl",
        decision_log,
        max_spend_per_account_usd=max_spend_per_account_usd,
        max_total_spend_usd=max_total_spend_usd,
    )
    return _summarize_baseline_outcomes(
        decision_log,
        baseline,
        model,
        reasoning_effort,
        outcomes,
        spend_by_account,
        is_paused_quota=paused_quota,
        is_paused_budget=paused_budget,
    )


def _next_untested_proposal(
    incumbent: SetupConfig,
    default_baseline: SetupConfig,
    bare_baseline: SetupConfig,
    all_tested_digests: set[str],
    state_dir: Path,
) -> Proposal | None:
    if bare_baseline.config_digest not in all_tested_digests:
        return Proposal(
            phase="baseline-calibration",
            hypothesis="measure overhead of full claude-dev-env against bare install",
            setup=bare_baseline,
            baseline=default_baseline,
        )
    for each_proposal in generate_search_proposals(
        incumbent, all_reactions=load_reactions(state_dir)
    ):
        if each_proposal.setup.config_digest not in all_tested_digests:
            return each_proposal
    return None


def _record_proposal_verdict(
    state_dir: Path,
    proposal: Proposal,
    baseline: SetupConfig,
    verdict: PairedVerdict,
    incumbent: SetupConfig,
    all_tested_digests: set[str],
) -> SetupConfig:
    all_tested_digests.add(proposal.setup.config_digest)
    append_decision_row(
        state_dir / "decision.tsv",
        proposal.phase,
        f"tested {proposal.setup.name} against {baseline.name} on {verdict.n_pairs} pairs",
        proposal.hypothesis,
        f"trials.jsonl ({proposal.setup.config_digest})",
        (
            f"{verdict.verdict} ({verdict.gain_ratio:.2f}x, "
            f"95% CI [{verdict.gain_ratio_ci_low:.2f}x,{verdict.gain_ratio_ci_high:.2f}x], "
            f"pass {verdict.candidate_passes} vs {verdict.baseline_passes})"
        ),
    )
    next_incumbent = incumbent
    if verdict.verdict == "keep":
        next_incumbent = proposal.setup
        write_json_atomic(state_dir / "incumbent.json", next_incumbent.to_dict())
    write_json_atomic(state_dir / "tested_digests.json", sorted(all_tested_digests))
    return next_incumbent


def _run_session_verdicts(
    all_tasks: Sequence[TaskSpec],
    incumbent: SetupConfig,
    default_baseline: SetupConfig,
    bare_baseline: SetupConfig,
    all_tested_digests: set[str],
    state_dir: Path,
    executor: TaskExecutor,
    *,
    min_pairs: int,
    max_verdicts: int,
    min_gain_ratio: Decimal,
    max_spend_per_account_usd: Decimal | None,
    max_total_spend_usd: Decimal | None,
) -> tuple[SetupConfig, list[dict[str, object]], dict[str, Decimal], bool, bool]:
    verdicts_run: list[dict[str, object]] = []
    spend_by_account: dict[str, Decimal] = {}
    is_paused_for_quota = is_paused_for_budget = False
    while len(verdicts_run) < max_verdicts:
        proposal = _next_untested_proposal(
            incumbent, default_baseline, bare_baseline, all_tested_digests, state_dir
        )
        if proposal is None:
            break
        baseline = proposal.baseline or incumbent
        try:
            verdict = run_paired_comparison(
                all_tasks,
                baseline,
                proposal.setup,
                executor,
                state_dir / "trials.jsonl",
                min_pairs=min_pairs,
                min_gain_ratio=min_gain_ratio,
                max_spend_per_account_usd=max_spend_per_account_usd,
                max_total_spend_usd=max_total_spend_usd,
                spend_by_account=spend_by_account,
            )
        except QuotaExhaustedError as exc:
            is_paused_for_quota, is_paused_for_budget = _log_pause_exception(
                state_dir / "decision.tsv",
                proposal.phase,
                f"during {proposal.setup.name}",
                exc,
            )
            break
        verdicts_run.append(verdict.to_dict())
        incumbent = _record_proposal_verdict(
            state_dir, proposal, baseline, verdict, incumbent, all_tested_digests
        )
    return (
        incumbent,
        verdicts_run,
        spend_by_account,
        is_paused_for_quota,
        is_paused_for_budget,
    )


def _load_or_init_incumbent(
    state_dir: Path, default_baseline: SetupConfig
) -> SetupConfig:
    incumbent_path = state_dir / "incumbent.json"
    if incumbent_path.is_file():
        return SetupConfig.from_dict(
            json.loads(incumbent_path.read_text(encoding="utf-8"))
        )
    write_json_atomic(incumbent_path, default_baseline.to_dict())
    return default_baseline


def _paused_session_summary(
    state_dir: Path, incumbent: SetupConfig, reason: str
) -> dict[str, object]:
    append_decision_row(
        state_dir / "decision.tsv",
        "session",
        "skipped nightly session while paused",
        reason,
        PAUSE_FILENAME,
        "paused-user",
    )
    return {
        "incumbent_name": incumbent.name,
        "incumbent_digest": incumbent.config_digest,
        "paused": True,
        "pause_reason": reason,
        "verdicts_completed": 0,
        "paused_for_quota": False,
        "paused_for_budget": False,
        "spend_by_account_usd": {},
        "verdicts": [],
    }


def _load_tested_digests(state_dir: Path, incumbent: SetupConfig) -> set[str]:
    tested_path = state_dir / "tested_digests.json"
    if tested_path.is_file():
        return set(json.loads(tested_path.read_text(encoding="utf-8")))
    return {incumbent.config_digest}


def _format_session_summary(
    incumbent: SetupConfig,
    all_verdicts: list[dict[str, object]],
    spend_by_account: dict[str, Decimal],
    *,
    is_paused_quota: bool,
    is_paused_budget: bool,
) -> dict[str, object]:
    return {
        "incumbent_name": incumbent.name,
        "incumbent_digest": incumbent.config_digest,
        "paused": False,
        "verdicts_completed": len(all_verdicts),
        "paused_for_quota": is_paused_quota,
        "paused_for_budget": is_paused_budget,
        "spend_by_account_usd": _format_spend(spend_by_account),
        "verdicts": all_verdicts,
    }


@dataclass(frozen=True)
class _AutoPublishOptions:
    is_enabled: bool
    holdout_vault_dir: Path | None
    publish_min_gain: Decimal
    is_dry_run: bool
    holdout_executor: TaskExecutor | None


@dataclass(frozen=True)
class _VerdictBudget:
    pairs_per_verdict: int
    min_pairs: int
    max_verdicts: int
    min_gain_ratio: Decimal
    max_spend_per_account_usd: Decimal | None
    max_total_spend_usd: Decimal | None


def _find_winning_verdict(
    all_verdicts_run: Sequence[dict[str, object]], incumbent_name: str
) -> dict[str, object] | None:
    for each_verdict in reversed(all_verdicts_run):
        if (
            each_verdict.get("verdict") == "keep"
            and each_verdict.get("candidate_name") == incumbent_name
        ):
            return each_verdict
    return None


def _maybe_run_auto_publish(
    repo_root: Path,
    state_dir: Path,
    incumbent: SetupConfig,
    default_baseline: SetupConfig,
    executor: TaskExecutor,
    publish_opts: _AutoPublishOptions,
    all_verdicts_run: Sequence[dict[str, object]],
    *,
    is_paused_session: bool,
) -> dict[str, object] | None:
    if (
        not publish_opts.is_enabled
        or publish_opts.holdout_vault_dir is None
        or is_paused_session
        or incumbent.config_digest == default_baseline.config_digest
    ):
        return None
    try:
        return maybe_publish_winner(
            repo_root,
            state_dir,
            incumbent,
            publish_opts.holdout_vault_dir,
            publish_opts.holdout_executor or executor,
            publish_min_gain=publish_opts.publish_min_gain,
            is_dry_run=publish_opts.is_dry_run,
            all_train_verdict=_find_winning_verdict(all_verdicts_run, incumbent.name),
        )
    except QuotaExhaustedError:
        append_decision_row(
            state_dir / "decision.tsv",
            "auto-publish",
            f"paused holdout check for {incumbent.name} due to account quota",
            "stop cleanly and resume holdout verification on next nightly window",
            "holdout_trials.jsonl",
            "paused-quota",
        )
        return {
            "published": False,
            "paused_for_quota": True,
            "reason": "quota_exhausted",
            "setup_digest": incumbent.config_digest,
        }


def _run_unpaused_session(
    repo_root: Path,
    train_tasks_dir: Path,
    state_dir: Path,
    incumbent: SetupConfig,
    default_baseline: SetupConfig,
    executor: TaskExecutor,
    budget: _VerdictBudget,
    publish_opts: _AutoPublishOptions,
) -> dict[str, object]:
    bare_baseline = bare_install_setup(
        model=default_baseline.model, reasoning_effort=default_baseline.reasoning_effort
    )
    tasks = load_train_tasks(train_tasks_dir, limit=budget.pairs_per_verdict)
    incumbent, verdicts_run, spend, paused_q, paused_b = _run_session_verdicts(
        tasks, incumbent, default_baseline, bare_baseline,
        _load_tested_digests(state_dir, incumbent), state_dir, executor,
        min_pairs=budget.min_pairs, max_verdicts=budget.max_verdicts,
        min_gain_ratio=budget.min_gain_ratio,
        max_spend_per_account_usd=budget.max_spend_per_account_usd,
        max_total_spend_usd=budget.max_total_spend_usd,
    )
    summary = _format_session_summary(
        incumbent, verdicts_run, spend, is_paused_quota=paused_q, is_paused_budget=paused_b
    )
    publish_summary = _maybe_run_auto_publish(
        repo_root, state_dir, incumbent, default_baseline, executor,
        publish_opts, verdicts_run, is_paused_session=paused_q or paused_b,
    )
    if publish_summary is not None:
        summary["publish"] = publish_summary
    return summary


def run_nightly_session(
    repo_root: Path,
    train_tasks_dir: Path,
    state_dir: Path,
    executor: TaskExecutor,
    *,
    pairs_per_verdict: int = DEFAULT_PAIRS_PER_VERDICT,
    min_pairs: int = DEFAULT_MIN_PAIRS,
    max_verdicts: int = DEFAULT_MAX_VERDICTS,
    min_gain_ratio: Decimal = DEFAULT_MIN_GAIN_RATIO,
    max_spend_per_account_usd: Decimal | None = DEFAULT_MAX_SPEND_PER_ACCOUNT_USD,
    max_total_spend_usd: Decimal | None = None,
    model: str = MODEL_OPUS,
    reasoning_effort: ReasoningEffort = "high",
    is_auto_publish: bool = False,
    holdout_vault_dir: Path | None = None,
    publish_min_gain: Decimal = DEFAULT_PUBLISH_MIN_GAIN,
    is_dry_run_publish: bool = False,
    holdout_executor: TaskExecutor | None = None,
) -> dict[str, object]:
    """Execute one quota-bounded nightly training session and persist incumbent state.

    Args:
        repo_root: Repository root for baseline inventory discovery.
        train_tasks_dir: Public training task directory.
        state_dir: Persistent state directory for incumbent, checkpoints, and logs.
        executor: TaskExecutor running each trial.
        pairs_per_verdict: Maximum training tasks evaluated per paired comparison.
        min_pairs: Minimum shared pairs required before keep/revert verdicts.
        max_verdicts: Maximum candidate verdicts to complete in one session.
        min_gain_ratio: Minimum tasks_per_dollar gain ratio required for keep.
        max_spend_per_account_usd: Optional per-account spend cap in USD.
        max_total_spend_usd: Optional total session spend cap in USD.
        model: Baseline model identifier.
        reasoning_effort: Baseline reasoning effort level.
        is_auto_publish: When True, verify winning incumbents on holdout and publish.
        holdout_vault_dir: Separate sealed holdout vault directory for auto-publish.
        publish_min_gain: Minimum holdout efficiency multiple required to publish.
        is_dry_run_publish: When True, write the pull request draft locally only.
        holdout_executor: Optional TaskExecutor bound to ``holdout_vault_dir``.

    Returns:
        Session summary dictionary with incumbent info, verdicts, pause flags, and optional publish summary.
    """
    state_dir.mkdir(parents=True, exist_ok=True)
    default_baseline = current_default_setup(
        repo_root, model=model, reasoning_effort=reasoning_effort
    )
    incumbent = _load_or_init_incumbent(state_dir, default_baseline)
    pause_state = read_pause_state(state_dir)
    if pause_state is not None:
        return _paused_session_summary(state_dir, incumbent, pause_state["reason"])
    budget = _VerdictBudget(
        pairs_per_verdict=pairs_per_verdict,
        min_pairs=min_pairs,
        max_verdicts=max_verdicts,
        min_gain_ratio=min_gain_ratio,
        max_spend_per_account_usd=max_spend_per_account_usd,
        max_total_spend_usd=max_total_spend_usd,
    )
    publish_opts = _AutoPublishOptions(
        is_enabled=is_auto_publish,
        holdout_vault_dir=holdout_vault_dir,
        publish_min_gain=publish_min_gain,
        is_dry_run=is_dry_run_publish,
        holdout_executor=holdout_executor,
    )
    return _run_unpaused_session(
        repo_root, train_tasks_dir, state_dir, incumbent, default_baseline, executor, budget, publish_opts
    )


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run one quota-bounded nightly training session."
    )
    parser.add_argument("--repo-root", type=Path, default=None)
    parser.add_argument("--train-tasks-dir", type=Path, default=None)
    parser.add_argument("--train-vault-dir", type=Path, default=None)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument(
        "--pairs-per-verdict", type=int, default=DEFAULT_PAIRS_PER_VERDICT
    )
    parser.add_argument("--min-pairs", type=int, default=DEFAULT_MIN_PAIRS)
    parser.add_argument("--max-verdicts", type=int, default=DEFAULT_MAX_VERDICTS)
    parser.add_argument("--docker-image", type=str, default=None)
    parser.add_argument("--account-broker", type=Path, default=None)
    parser.add_argument("--baseline-only", action="store_true")
    parser.add_argument("--model", type=str, default=None)
    parser.add_argument(
        "--effort",
        type=str,
        choices=sorted(ALL_VALID_REASONING_EFFORTS),
        default=None,
    )
    parser.add_argument("--pause", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--add-reaction", action="store_true")
    parser.add_argument("--reaction-note", type=str, default="")
    parser.add_argument("--drop-hook", action="append", default=[])
    parser.add_argument("--drop-rule", action="append", default=[])
    parser.add_argument("--drop-skill", action="append", default=[])
    parser.add_argument("--drop-plugin", action="append", default=[])
    parser.add_argument(
        "--max-spend-per-account-usd",
        type=Decimal,
        default=DEFAULT_MAX_SPEND_PER_ACCOUNT_USD,
    )
    parser.add_argument("--max-total-spend-usd", type=Decimal, default=None)
    parser.add_argument("--auto-publish", action="store_true")
    parser.add_argument("--holdout-vault-dir", type=Path, default=None)
    parser.add_argument(
        "--publish-min-gain", type=Decimal, default=DEFAULT_PUBLISH_MIN_GAIN
    )
    parser.add_argument("--dry-run-publish", action="store_true")
    return parser


def _handle_control_command(
    parsed_args: argparse.Namespace,
) -> dict[str, object] | None:
    if parsed_args.pause:
        return {
            "paused": True,
            **pause_loop(
                parsed_args.state_dir,
                reason=parsed_args.reaction_note or "paused by user",
            ),
        }
    if parsed_args.resume:
        return {"paused": False, "resumed": resume_loop(parsed_args.state_dir)}
    if parsed_args.status:
        return build_status_report(parsed_args.state_dir)
    if parsed_args.add_reaction:
        return record_reaction(
            parsed_args.state_dir,
            note=parsed_args.reaction_note or "user reaction hypothesis",
            all_drop_hooks=parsed_args.drop_hook,
            all_drop_rules=parsed_args.drop_rule,
            all_drop_skills=parsed_args.drop_skill,
            all_drop_plugins=parsed_args.drop_plugin,
            model=parsed_args.model,
            reasoning_effort=parsed_args.effort,
        ).to_dict()
    return None


def _execute_training_cli(parsed_args: argparse.Namespace) -> dict[str, object]:
    run_model = parsed_args.model or MODEL_OPUS
    run_effort: ReasoningEffort = parsed_args.effort or "high"
    executor = ClaudeCodeExecutor(
        parsed_args.repo_root,
        parsed_args.train_vault_dir,
        docker_image=parsed_args.docker_image,
        account_broker_script=parsed_args.account_broker,
    )
    if parsed_args.baseline_only:
        return run_baseline_only(
            parsed_args.repo_root,
            parsed_args.train_tasks_dir,
            parsed_args.state_dir,
            executor,
            pairs_per_verdict=parsed_args.pairs_per_verdict,
            model=run_model,
            reasoning_effort=run_effort,
            max_spend_per_account_usd=parsed_args.max_spend_per_account_usd,
            max_total_spend_usd=parsed_args.max_total_spend_usd,
        )
    holdout_executor = (
        ClaudeCodeExecutor(
            parsed_args.repo_root,
            parsed_args.holdout_vault_dir,
            docker_image=parsed_args.docker_image,
            account_broker_script=parsed_args.account_broker,
        )
        if parsed_args.auto_publish and parsed_args.holdout_vault_dir is not None
        else None
    )
    return run_nightly_session(
        parsed_args.repo_root,
        parsed_args.train_tasks_dir,
        parsed_args.state_dir,
        executor,
        pairs_per_verdict=parsed_args.pairs_per_verdict,
        min_pairs=parsed_args.min_pairs,
        max_verdicts=parsed_args.max_verdicts,
        max_spend_per_account_usd=parsed_args.max_spend_per_account_usd,
        max_total_spend_usd=parsed_args.max_total_spend_usd,
        model=run_model,
        reasoning_effort=run_effort,
        is_auto_publish=parsed_args.auto_publish,
        holdout_vault_dir=parsed_args.holdout_vault_dir,
        publish_min_gain=parsed_args.publish_min_gain,
        is_dry_run_publish=parsed_args.dry_run_publish,
        holdout_executor=holdout_executor,
    )


def main(all_argv: list[str]) -> int:
    """CLI entry point for nightly training sessions and pause/resume/reaction control.

    Args:
        all_argv: Command-line argument tokens excluding the program name.

    Returns:
        Zero exit status after writing JSON output to stdout.
    """
    parser = _build_arg_parser()
    parsed_args = parser.parse_args(all_argv)
    control_payload = _handle_control_command(parsed_args)
    if control_payload is not None:
        emit_json_stdout(control_payload)
        return 0
    if (
        parsed_args.repo_root is None
        or parsed_args.train_tasks_dir is None
        or parsed_args.train_vault_dir is None
    ):
        parser.error(
            "--repo-root, --train-tasks-dir, and --train-vault-dir are required for training runs"
        )
    emit_json_stdout(_execute_training_cli(parsed_args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
