"""End-to-end and unit tests for the nightly training loop."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

NIGHTLY_ROOT = Path(__file__).resolve().parent.parent
if str(NIGHTLY_ROOT) not in sys.path:
    sys.path.insert(0, str(NIGHTLY_ROOT))

from holdout_runner import run_holdout_evaluation
from paired_stats import evaluate_holdout_target, evaluate_pair, exact_mcnemar_two_sided_p
from grader import grade_patch, verify_task_oracle
from models import SetupConfig, TaskSpec, TrialOutcome
from nightly_loop import (
    QuotaExhaustedError,
    load_train_tasks,
    parse_stream_json_usage,
    run_nightly_session,
)
from pricing import price_tokens, summarize_token_reduction_dollars
from sandbox import extract_production_patch, materialize_clean_workspace
from setup_config import (
    bare_install_setup,
    build_claude_cli_args,
    current_default_setup,
    discover_inventory,
    materialize_setup,
)
from task_harvester import harvest_tasks, is_production_code_path, is_test_path, sanitize_prompt

REPO_ROOT = NIGHTLY_ROOT.parent.parent.parent


def _git(cwd: Path, *args: str, date: str | None = None) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "tester",
        "GIT_AUTHOR_EMAIL": "tester@local",
        "GIT_COMMITTER_NAME": "tester",
        "GIT_COMMITTER_EMAIL": "tester@local",
    }
    if date is not None:
        env["GIT_AUTHOR_DATE"] = date
        env["GIT_COMMITTER_DATE"] = date
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    ).stdout


def _build_synthetic_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    (repo / "test_calc.py").write_text("from calc import add\n\ndef test_smoke():\n    assert callable(add)\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "chore: initial commit", date="2026-11-01T00:00:00Z")

    (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (repo / "test_calc.py").write_text(
        "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n",
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "fix(calc): add instead of subtract (#101)", date="2026-12-01T00:00:00Z")

    (repo / "calc.py").write_text(
        "def add(a, b):\n    return a + b\n\ndef mul(a, b):\n    return a * b\n",
        encoding="utf-8",
    )
    (repo / "test_calc.py").write_text(
        "from calc import add, mul\n\ndef test_add():\n    assert add(2, 3) == 5\n\ndef test_mul():\n    assert mul(3, 4) == 12\n",
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "fix(calc): support multiplication (#202)", date="2026-12-20T00:00:00Z")
    return repo


def test_pricing_reflects_cache_discount_and_reprices_committed_records() -> None:
    high_write = price_tokens("claude-sonnet-5-5", 100, 10_000, 40_000, 200)
    low_write = price_tokens("claude-sonnet-5-5", 100, 2_000, 60_000, 200)
    assert low_write.total_usd < high_write.total_usd

    token_reduction_dir = REPO_ROOT / ".claude" / "hillclimb" / "token-reduction"
    rows = summarize_token_reduction_dollars(token_reduction_dir)
    by_key = {(r["harness"], r["arm"]): r for r in rows}
    assert ("claude-code", "batched-turns-s1") in by_key
    assert ("claude-code", "tool-output-compaction-s1") in by_key
    assert Decimal(str(by_key[("claude-code", "tool-output-compaction-s1")]["total_usd"])) < Decimal(
        str(by_key[("claude-code", "batched-turns-s1")]["total_usd"])
    )


def test_harvester_splits_train_and_holdout_and_oracle_certifies(tmp_path: Path) -> None:
    repo = _build_synthetic_repo(tmp_path)
    out_dir = tmp_path / "sealed"
    summary = harvest_tasks(repo, out_dir, cutoff_date="2026-12-10T00:00:00Z")
    assert summary["train_count"] == 1
    assert summary["holdout_count"] == 1
    assert (out_dir / "train_tasks" / "pr-101" / "task.json").is_file()
    assert not (out_dir / "train_tasks" / "pr-202").exists()
    assert (out_dir / "holdout_vault" / "pr-202" / "task.json").is_file()

    train_spec = TaskSpec.from_dict(json.loads((out_dir / "train_tasks" / "pr-101" / "task.json").read_text()))
    assert "#101" not in train_spec.prompt
    oracle = verify_task_oracle(repo, out_dir / "grader_vault" / "train", train_spec)
    assert oracle["certified"] is True
    assert oracle["fail_at_base"] is True
    assert oracle["pass_at_gold"] is True

    test_patch_path = out_dir / "grader_vault" / "train" / "pr-101" / "test.patch"
    test_patch_path.write_text("tampered\n", encoding="utf-8")
    with pytest.raises(ValueError, match="digest mismatch"):
        grade_patch(repo, out_dir / "grader_vault" / "train", train_spec, "")


def test_clean_workspace_strips_history_and_extracts_only_production_paths(tmp_path: Path) -> None:
    repo = _build_synthetic_repo(tmp_path)
    out_dir = tmp_path / "sealed"
    harvest_tasks(repo, out_dir, cutoff_date="2026-12-10T00:00:00Z")
    spec = TaskSpec.from_dict(json.loads((out_dir / "train_tasks" / "pr-101" / "task.json").read_text()))

    workspace = materialize_clean_workspace(repo, spec.base_commit, tmp_path / "clean")
    commit_count = _git(workspace, "rev-list", "--count", "HEAD").strip()
    remotes = _git(workspace, "remote").strip()
    assert commit_count == "1"
    assert remotes == ""

    (workspace / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (workspace / "test_calc.py").write_text("assert False\n", encoding="utf-8")
    patch = extract_production_patch(workspace, spec)
    assert "calc.py" in patch
    assert "test_calc.py" not in patch


def test_setup_inventory_and_materializer(tmp_path: Path) -> None:
    inv = discover_inventory(REPO_ROOT)
    assert len(inv["hooks"]) >= 10
    assert len(inv["rules"]) >= 10
    assert len(inv["skills"]) >= 10
    assert "lean-start" in inv["plugins"]

    default_cfg = current_default_setup(REPO_ROOT)
    bare_cfg = bare_install_setup()
    assert default_cfg.config_digest != bare_cfg.config_digest
    assert len(bare_cfg.enabled_hooks) == 0

    pruned = SetupConfig(
        name="pruned",
        model="claude-sonnet-5-5",
        reasoning_effort="medium",
        built_in_tools=("Read", "Edit", "Bash"),
        mcp_servers="none",
        enabled_hooks=(inv["hooks"][0],),
        enabled_rules=(inv["rules"][0],),
        enabled_skills=(inv["skills"][0],),
        enabled_plugins=("lean-start",),
    )
    mat_dir = materialize_setup(REPO_ROOT, pruned, tmp_path / "cfg")
    hooks_json = json.loads((mat_dir / "hooks" / "hooks.json").read_text())
    all_cmds = [
        h["command"]
        for matchers in hooks_json["hooks"].values()
        for entry in matchers
        for h in entry["hooks"]
    ]
    assert len(all_cmds) >= 1
    assert list((mat_dir / "rules").iterdir()) == [mat_dir / "rules" / inv["rules"][0]]
    assert (mat_dir / "skills" / inv["skills"][0] / "SKILL.md").is_file()
    assert (mat_dir / "plugins" / "lean-start").is_dir()

    cli = build_claude_cli_args(pruned, "fix bug")
    assert "--strict-mcp-config" in cli
    assert "--tools" in cli


def test_evaluator_paired_verdicts_and_holdout_target() -> None:
    assert abs(exact_mcnemar_two_sided_p(10, 0) - (2 / 1024)) < 1e-9
    base = [
        TrialOutcome(f"t-{i}", "base", "b1", "claude-opus-5-5", i < 16, Decimal("1.00"), 0, 0, 0, 0, 5, 1.0, "success")
        for i in range(20)
    ]
    cand_4x = [
        TrialOutcome(f"t-{i}", "cand", "c1", "claude-sonnet-5-5", i < 16, Decimal("0.25"), 0, 0, 0, 0, 4, 0.8, "success")
        for i in range(20)
    ]
    verdict = evaluate_pair(base, cand_4x, min_pairs=20)
    assert verdict.verdict == "keep"
    assert verdict.gain_ratio == Decimal("4")

    holdout_pass = evaluate_holdout_target(base, cand_4x, target_gain_ratio=Decimal("4.0"))
    assert holdout_pass["goal_met"] is True

    cand_worse_passes = [
        TrialOutcome(f"t-{i}", "cand-bad", "c2", "claude-haiku-5-5", i < 10, Decimal("0.10"), 0, 0, 0, 0, 4, 0.5, "success")
        for i in range(20)
    ]
    revert_verdict = evaluate_pair(base, cand_worse_passes, min_pairs=20)
    assert revert_verdict.verdict == "revert"
    holdout_fail = evaluate_holdout_target(base, cand_worse_passes, target_gain_ratio=Decimal("4.0"))
    assert holdout_fail["goal_met"] is False


def test_nightly_loop_resumes_after_quota_and_respects_holdout_firewall(tmp_path: Path) -> None:
    train_dir = tmp_path / "train_tasks"
    holdout_dir = tmp_path / "holdout_vault"
    train_dir.mkdir()
    holdout_dir.mkdir()

    task_ids = [f"pr-{1000 + i}" for i in range(25)]
    for tid in task_ids:
        spec = TaskSpec(tid, int(tid.split("-")[1]), "2026-12-01T00:00:00Z", "train", "a" * 40, "fix", "pytest", ("x.py",))
        (train_dir / tid).mkdir()
        (train_dir / tid / "task.json").write_text(json.dumps(spec.to_dict()), encoding="utf-8")
    (train_dir / "manifest.json").write_text(
        json.dumps({"split": "train", "count": len(task_ids), "task_ids": task_ids}),
        encoding="utf-8",
    )

    holdout_ids = ["pr-9001", "pr-9002", "pr-9003", "pr-9004"]
    for tid in holdout_ids:
        spec = TaskSpec(tid, int(tid.split("-")[1]), "2026-12-25T00:00:00Z", "holdout", "b" * 40, "fix", "pytest", ("x.py",))
        (holdout_dir / tid).mkdir()
        (holdout_dir / tid / "task.json").write_text(json.dumps(spec.to_dict()), encoding="utf-8")
    (holdout_dir / "manifest.json").write_text(
        json.dumps({"split": "holdout", "count": len(holdout_ids), "task_ids": holdout_ids}),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="non-train"):
        load_train_tasks(holdout_dir)

    class FakeExecutor:
        def __init__(self, quota_after: int | None = None) -> None:
            self.calls = 0
            self.quota_after = quota_after

        def run_task(self, task: TaskSpec, setup: SetupConfig) -> TrialOutcome:
            if self.quota_after is not None and self.calls >= self.quota_after:
                raise QuotaExhaustedError("quota reached")
            self.calls += 1
            cost = Decimal("0.20") if setup.mcp_servers == "none" else Decimal("1.00")
            if "sonnet" in setup.model:
                cost = cost * Decimal("0.50")
            return TrialOutcome(
                task_id=task.task_id,
                setup_name=setup.name,
                setup_digest=setup.config_digest,
                model=setup.model,
                passed=True,
                cost_usd=cost,
                uncached_input_tokens=100,
                cache_write_tokens=1000,
                cache_read_tokens=5000,
                output_tokens=200,
                requests=4,
                duration_seconds=1.0,
                terminal_status="success",
            )

    state_dir = tmp_path / "state"
    exec1 = FakeExecutor(quota_after=10)
    res1 = run_nightly_session(REPO_ROOT, train_dir, state_dir, exec1, pairs_per_verdict=20, min_pairs=20, max_verdicts=2)
    assert res1["paused_for_quota"] is True
    assert exec1.calls == 10

    exec2 = FakeExecutor(quota_after=None)
    res2 = run_nightly_session(REPO_ROOT, train_dir, state_dir, exec2, pairs_per_verdict=20, min_pairs=20, max_verdicts=2)
    assert res2["paused_for_quota"] is False
    assert res2["verdicts_completed"] == 2
    assert (state_dir / "decision.tsv").is_file()
    assert exec2.calls < 80

    winning_cfg = SetupConfig.from_dict(json.loads((state_dir / "incumbent.json").read_text()))
    holdout_report = run_holdout_evaluation(
        REPO_ROOT,
        holdout_dir,
        winning_cfg,
        tmp_path / "holdout-out",
        FakeExecutor(),
        target_gain_ratio=Decimal("4.0"),
    )
    assert holdout_report["holdout_tasks_evaluated"] == 4
    assert holdout_report["vs_current_default"]["goal_met"] is True


def test_parse_stream_json_and_prompt_sanitization() -> None:
    stream = "\n".join(
        [
            json.dumps(
                {
                    "type": "assistant",
                    "message": {
                        "id": "m1",
                        "model": "claude-sonnet-5-5",
                        "usage": {
                            "input_tokens": 10,
                            "cache_creation_input_tokens": 1000,
                            "cache_read_input_tokens": 5000,
                            "output_tokens": 50,
                        },
                    },
                }
            ),
            json.dumps({"type": "result", "subtype": "success"}),
        ]
    )
    parsed = parse_stream_json_usage(stream, fallback_model="claude-opus-5-5")
    assert parsed["requests"] == 1
    assert parsed["cache_read"] == 5000
    assert parsed["terminal_status"] == "success"

    prompt = sanitize_prompt(
        "fix(hooks): stop crash on abcdef1 (#3398)",
        "See https://github.com/jl-cmd-projects/claude-dev-env/pull/3398\nUpdated test_hooks.py",
        ("packages/claude-dev-env/hooks/foo.py",),
    )
    assert "3398" not in prompt
    assert "abcdef1" not in prompt
    assert "github.com" not in prompt
    assert "test_hooks.py" not in prompt
    assert is_test_path("packages/claude-dev-env/hooks/test_foo.py")
    assert is_production_code_path("packages/claude-dev-env/hooks/foo.py")


def test_setup_host_bootstrap_and_certification(tmp_path: Path) -> None:
    from setup_host import certify_split, check_prerequisites, main as setup_main

    prereqs = check_prerequisites(require_claude_auth=False, require_docker=False)
    assert prereqs["ready"] is True

    repo = _build_synthetic_repo(tmp_path)
    data_dir = tmp_path / "host-data"
    rc = setup_main(
        [
            "--repo-root",
            str(repo),
            "--data-dir",
            str(data_dir),
            "--cutoff-date",
            "2026-12-10T00:00:00Z",
            "--skip-docker",
            "--skip-auth-check",
            "--certify-workers",
            "2",
        ]
    )
    assert rc == 0
    train_cert = json.loads((data_dir / "sealed-tasks" / "train_tasks" / "certified_manifest.json").read_text())
    holdout_cert = json.loads((data_dir / "sealed-tasks" / "holdout_vault" / "certified_manifest.json").read_text())
    assert train_cert["task_ids"] == ["pr-101"]
    assert holdout_cert["task_ids"] == ["pr-202"]

    second_pass = certify_split(
        repo,
        data_dir / "sealed-tasks" / "train_tasks",
        data_dir / "sealed-tasks" / "grader_vault" / "train",
    )
    assert second_pass["checked_now"] == 0
    assert second_pass["cached_certified"] == 1


def test_all_text_subprocesses_specify_utf8_encoding() -> None:
    import ast

    for py_file in NIGHTLY_ROOT.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr == "run":
                kw = {k.arg: k.value for k in node.keywords if k.arg is not None}
                if isinstance(kw.get("text"), ast.Constant) and kw["text"].value is True:
                    enc = kw.get("encoding")
                    assert isinstance(enc, ast.Constant) and enc.value == "utf-8", (
                        f"{py_file.name}:{node.lineno} calls subprocess.run(text=True) without encoding='utf-8'"
                    )


