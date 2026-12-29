"""One-way sealed holdout evaluator for final 4x target verification.

Reads tasks and hidden tests only from holdout_vault/ (fixes merged after the
training cut-off date) and checks whether the winning setup finishes at least
as many tasks as today's setup at <= 0.25x the dollar cost per finished task.
"""

from __future__ import annotations

import argparse
import json
from decimal import Decimal
from pathlib import Path

from paired_stats import evaluate_holdout_target
from models import SetupConfig, TaskSpec
from nightly_loop import ClaudeCodeExecutor, TaskExecutor, load_recorded_outcomes, record_outcome
from setup_config import bare_install_setup, current_default_setup


def load_holdout_tasks(holdout_vault_dir: Path, limit: int | None = None) -> list[TaskSpec]:
    """Load sealed holdout tasks strictly from the separate holdout vault."""
    certified_path = holdout_vault_dir / "certified_manifest.json"
    manifest_path = certified_path if certified_path.is_file() else (holdout_vault_dir / "manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("split") != "holdout":
        raise ValueError(f"Expected holdout manifest, got {manifest.get('split')}")
    task_ids = list(manifest["task_ids"])
    if limit is not None:
        task_ids = task_ids[:limit]
    return [
        TaskSpec.from_dict(json.loads((holdout_vault_dir / tid / "task.json").read_text(encoding="utf-8")))
        for tid in task_ids
    ]


def run_holdout_evaluation(
    repo_root: Path,
    holdout_vault_dir: Path,
    candidate_setup: SetupConfig,
    out_dir: Path,
    executor: TaskExecutor,
    *,
    target_gain_ratio: Decimal = Decimal("4.0"),
    limit: int | None = None,
) -> dict[str, object]:
    """Evaluate candidate, current-default, and bare-install on sealed holdout tasks."""
    out_dir.mkdir(parents=True, exist_ok=True)
    trials_path = out_dir / "holdout_trials.jsonl"
    tasks = load_holdout_tasks(holdout_vault_dir, limit=limit)
    default_setup = current_default_setup(repo_root)
    bare_setup = bare_install_setup(model=default_setup.model, reasoning_effort=default_setup.reasoning_effort)

    recorded = load_recorded_outcomes(trials_path)
    for index, task in enumerate(tasks):
        setups = [default_setup, bare_setup, candidate_setup]
        rotated = setups[index % 3 :] + setups[: index % 3]
        for setup in rotated:
            key = (task.task_id, setup.config_digest)
            if key not in recorded:
                outcome = executor.run_task(task, setup)
                record_outcome(trials_path, outcome)
                recorded[key] = outcome

    default_outcomes = [recorded[(t.task_id, default_setup.config_digest)] for t in tasks]
    bare_outcomes = [recorded[(t.task_id, bare_setup.config_digest)] for t in tasks]
    cand_outcomes = [recorded[(t.task_id, candidate_setup.config_digest)] for t in tasks]

    vs_default = evaluate_holdout_target(default_outcomes, cand_outcomes, target_gain_ratio=target_gain_ratio)
    vs_bare = evaluate_holdout_target(bare_outcomes, cand_outcomes, target_gain_ratio=Decimal("1.0"))

    report = {
        "holdout_tasks_evaluated": len(tasks),
        "target_gain_ratio": str(target_gain_ratio),
        "vs_current_default": vs_default,
        "vs_bare_install": vs_bare,
    }
    (out_dir / "holdout_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run final sealed holdout check.")
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--holdout-vault-dir", type=Path, required=True)
    parser.add_argument("--candidate-config", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--target-gain", type=Decimal, default=Decimal("4.0"))
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--docker-image", type=str, default=None)
    parser.add_argument("--account-broker", type=Path, default=None)
    args = parser.parse_args(argv)

    candidate = SetupConfig.from_dict(json.loads(args.candidate_config.read_text(encoding="utf-8")))
    executor = ClaudeCodeExecutor(
        args.repo_root,
        args.holdout_vault_dir,
        docker_image=args.docker_image,
        account_broker_script=args.account_broker,
    )
    report = run_holdout_evaluation(
        args.repo_root,
        args.holdout_vault_dir,
        candidate,
        args.out_dir,
        executor,
        target_gain_ratio=args.target_gain,
        limit=args.limit,
    )
    print(json.dumps(report, indent=2))
    return 0 if report["vs_current_default"]["goal_met"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
