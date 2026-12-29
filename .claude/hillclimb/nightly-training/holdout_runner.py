"""One-way sealed holdout evaluator for final 4x target verification.

Reads tasks and hidden tests only from holdout_vault/ (fixes merged after the
training cut-off date) and checks whether the winning setup finishes at least
as many tasks as today's setup at <= 0.25x the dollar cost per finished task.
"""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

from config.nightly_training_constants import (
    DEFAULT_HOLDOUT_TARGET_GAIN,
    HOLDOUT_ROTATION_MODULUS,
)
from executor import ClaudeCodeExecutor, TaskExecutor
from models import SetupConfig, TaskSpec
from paired_stats import evaluate_holdout_target
from setup_config import bare_install_setup, current_default_setup
from state import (
    emit_json_stdout,
    load_recorded_outcomes,
    load_split_tasks,
    record_outcome,
    write_json_atomic,
)


def load_holdout_tasks(
    holdout_vault_dir: Path, limit: int | None = None
) -> list[TaskSpec]:
    """Load sealed holdout specs from the separate holdout vault.

    Args:
        holdout_vault_dir: Root directory of the sealed holdout vault.
        limit: Optional cap on the number of specs to load.

    Returns:
        Ordered list of holdout TaskSpec records.
    """
    return load_split_tasks(holdout_vault_dir, "holdout", limit=limit)


def run_holdout_evaluation(
    repo_root: Path,
    holdout_vault_dir: Path,
    candidate_setup: SetupConfig,
    out_dir: Path,
    executor: TaskExecutor,
    *,
    target_gain_ratio: Decimal = DEFAULT_HOLDOUT_TARGET_GAIN,
    limit: int | None = None,
) -> dict[str, object]:
    """Evaluate candidate, current-default, and bare-install on sealed holdout specs.

    Args:
        repo_root: Source git repository root.
        holdout_vault_dir: Separate holdout vault directory.
        candidate_setup: Winning candidate SetupConfig to verify.
        out_dir: Directory where ``holdout_trials.jsonl`` and ``holdout_report.json`` are written.
        executor: TaskExecutor running each trial.
        target_gain_ratio: Required cost-per-pass improvement multiple against ``current-default``.
        limit: Optional maximum number of holdout specs to evaluate.

    Returns:
        Holdout verification report dictionary.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    trials_path = out_dir / "holdout_trials.jsonl"
    tasks = load_holdout_tasks(holdout_vault_dir, limit=limit)
    default_setup = current_default_setup(repo_root)
    bare_setup = bare_install_setup(
        model=default_setup.model, reasoning_effort=default_setup.reasoning_effort
    )

    recorded = load_recorded_outcomes(trials_path)
    for each_index, each_task in enumerate(tasks):
        setups = [default_setup, bare_setup, candidate_setup]
        offset = each_index % HOLDOUT_ROTATION_MODULUS
        rotated = setups[offset:] + setups[:offset]
        for each_setup in rotated:
            key = (each_task.task_id, each_setup.config_digest)
            if key not in recorded:
                outcome = executor.run_task(each_task, each_setup)
                record_outcome(trials_path, outcome)
                recorded[key] = outcome

    default_outcomes = [
        recorded[(each_task.task_id, default_setup.config_digest)] for each_task in tasks
    ]
    bare_outcomes = [
        recorded[(each_task.task_id, bare_setup.config_digest)] for each_task in tasks
    ]
    cand_outcomes = [
        recorded[(each_task.task_id, candidate_setup.config_digest)]
        for each_task in tasks
    ]

    vs_default = evaluate_holdout_target(
        default_outcomes, cand_outcomes, target_gain_ratio=target_gain_ratio
    )
    vs_bare = evaluate_holdout_target(
        bare_outcomes, cand_outcomes, target_gain_ratio=Decimal("1.0")
    )

    report = {
        "holdout_tasks_evaluated": len(tasks),
        "target_gain_ratio": str(target_gain_ratio),
        "vs_current_default": vs_default,
        "vs_bare_install": vs_bare,
    }
    write_json_atomic(out_dir / "holdout_report.json", report)
    return report


def _run_holdout_cli(parsed_args: argparse.Namespace) -> dict[str, object]:
    candidate = SetupConfig.from_dict(
        json.loads(parsed_args.candidate_config.read_text(encoding="utf-8"))
    )
    executor = ClaudeCodeExecutor(
        parsed_args.repo_root,
        parsed_args.holdout_vault_dir,
        docker_image=parsed_args.docker_image,
        account_broker_script=parsed_args.account_broker,
    )
    return run_holdout_evaluation(
        parsed_args.repo_root,
        parsed_args.holdout_vault_dir,
        candidate,
        parsed_args.out_dir,
        executor,
        target_gain_ratio=parsed_args.target_gain,
        limit=parsed_args.limit,
    )


def main(all_argv: list[str]) -> int:
    """CLI entry point to evaluate a winning setup on sealed holdout specs.

    Args:
        all_argv: Command-line argument tokens excluding the program name.

    Returns:
        Zero when the holdout target is met, otherwise one.
    """
    parser = argparse.ArgumentParser(description="Run final sealed holdout check.")
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--holdout-vault-dir", type=Path, required=True)
    parser.add_argument("--candidate-config", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument(
        "--target-gain", type=Decimal, default=DEFAULT_HOLDOUT_TARGET_GAIN
    )
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--docker-image", type=str, default=None)
    parser.add_argument("--account-broker", type=Path, default=None)
    parsed_args = parser.parse_args(all_argv)

    report = _run_holdout_cli(parsed_args)
    emit_json_stdout(report)
    return 0 if report["vs_current_default"]["goal_met"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
