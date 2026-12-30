"""End-to-end and unit tests for the nightly training loop."""

from __future__ import annotations

import ast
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
from models import HiddenTestBundle, ReactionHypothesis, SetupConfig, TaskSpec, TrialOutcome
from nightly_loop import (
    BudgetCapReachedError,
    ClaudeCodeExecutor,
    QuotaExhaustedError,
    TrialExecutionError,
    generate_search_proposals,
    load_reactions,
    load_recorded_outcomes,
    load_train_tasks,
    main as nightly_main,
    parse_stream_json_usage,
    pause_loop,
    read_pause_state,
    record_reaction,
    resume_loop,
    run_baseline_only,
    run_nightly_session,
    run_paired_comparison,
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
from setup_host import certify_split, check_prerequisites, main as setup_main
from task_harvester import harvest_tasks, is_production_code_path, is_test_path, sanitize_prompt

REPO_ROOT = NIGHTLY_ROOT.parent.parent.parent


def _git(cwd: Path, *args: str, date: str | None = None) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "tester",
        "GIT_AUTHOR_EMAIL": "tester@local",
        "GIT_COMMITTER_NAME": "tester",
        "GIT_COMMITTER_EMAIL": "tester@local",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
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


@pytest.fixture(scope="module")
def synthetic_repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _build_synthetic_repo(tmp_path_factory.mktemp("synthetic-repo"))


@pytest.fixture(scope="module")
def harvested_synthetic_vault(
    tmp_path_factory: pytest.TempPathFactory, synthetic_repo: Path
) -> Path:
    out_dir = tmp_path_factory.mktemp("harvested-vault") / "sealed"
    harvest_tasks(synthetic_repo, out_dir, cutoff_date="2026-12-10T00:00:00Z")
    return out_dir


def test_pricing_reflects_cache_discount_and_reprices_committed_records() -> None:
    high_write = price_tokens("claude-sonnet-5-5", 100, 10_000, 40_000, 200)
    low_write = price_tokens("claude-sonnet-5-5", 100, 2_000, 60_000, 200)
    assert low_write.total_usd < high_write.total_usd

    token_reduction_dir = REPO_ROOT / ".claude" / "hillclimb" / "token-reduction"
    rows = summarize_token_reduction_dollars(token_reduction_dir)
    by_key = {(each_row["harness"], each_row["arm"]): each_row for each_row in rows}
    assert ("claude-code", "batched-turns-s1") in by_key
    assert ("claude-code", "tool-output-compaction-s1") in by_key
    assert Decimal(str(by_key[("claude-code", "tool-output-compaction-s1")]["total_usd"])) < Decimal(
        str(by_key[("claude-code", "batched-turns-s1")]["total_usd"])
    )


def test_harvester_splits_train_and_holdout_and_oracle_certifies(
    tmp_path: Path, synthetic_repo: Path
) -> None:
    repo = synthetic_repo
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


def test_clean_workspace_strips_history_and_extracts_only_production_paths(
    tmp_path: Path, synthetic_repo: Path, harvested_synthetic_vault: Path
) -> None:
    repo = synthetic_repo
    out_dir = harvested_synthetic_vault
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
    assert not (mat_dir / "hooks").exists()
    assert not (mat_dir / "rules").exists()
    assert not (mat_dir / "skills").exists()

    hooks_json = json.loads((mat_dir / "plugin" / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    all_cmds = [
        each_hook["command"]
        for matchers in hooks_json["hooks"].values()
        for entry in matchers
        for each_hook in entry["hooks"]
    ]
    assert len(all_cmds) >= 1
    expected_pkg_root = (REPO_ROOT / "packages" / "claude-dev-env").resolve().as_posix()
    assert all("${CLAUDE_PLUGIN_ROOT}" not in cmd for cmd in all_cmds)
    assert any(expected_pkg_root in cmd for cmd in all_cmds)
    assert (mat_dir / "rules_prompt.md").is_file()
    assert f"# Rule: {inv['rules'][0]}" in (mat_dir / "rules_prompt.md").read_text(encoding="utf-8")
    assert (mat_dir / "plugin" / "skills" / inv["skills"][0] / "SKILL.md").is_file()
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
    assert holdout_pass["cost_target_met"] is True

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
                completion_tokens=200,
                requests=4,
                duration_seconds=1.0,
                terminal_status="success",
            )

    state_dir = tmp_path / "state"
    exec1 = FakeExecutor(quota_after=10)
    res1 = run_nightly_session(
        REPO_ROOT,
        train_dir,
        state_dir,
        exec1,
        pairs_per_verdict=20,
        min_pairs=20,
        max_verdicts=2,
        max_spend_per_account_usd=None,
    )
    assert res1["paused_for_quota"] is True
    assert exec1.calls == 10

    exec2 = FakeExecutor(quota_after=None)
    res2 = run_nightly_session(
        REPO_ROOT,
        train_dir,
        state_dir,
        exec2,
        pairs_per_verdict=20,
        min_pairs=20,
        max_verdicts=2,
        max_spend_per_account_usd=None,
    )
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


def test_parse_stream_json_usage_and_prompt_sanitization() -> None:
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


def test_setup_host_bootstrap_and_certification(
    tmp_path: Path, synthetic_repo: Path
) -> None:
    prereqs = check_prerequisites(
        should_require_claude_auth=False, should_require_docker=False
    )
    assert prereqs["ready"] is True

    repo = synthetic_repo
    data_dir = tmp_path / "host-data"
    exit_code = setup_main(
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
            "1",
        ]
    )
    assert exit_code == 0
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


def test_lf_patches_and_single_workspace_oracle(
    tmp_path: Path, synthetic_repo: Path
) -> None:
    repo = synthetic_repo
    out_dir = tmp_path / "sealed"
    harvest_tasks(repo, out_dir, cutoff_date="2026-12-10T00:00:00Z")

    for split_vault, tid in (
        (out_dir / "grader_vault" / "train", "pr-101"),
        (out_dir / "holdout_vault", "pr-202"),
    ):
        test_bytes = (split_vault / tid / "test.patch").read_bytes()
        gold_bytes = (split_vault / tid / "gold.patch").read_bytes()
        assert b"\r\n" not in test_bytes
        assert b"\r\n" not in gold_bytes

    train_spec = TaskSpec.from_dict(json.loads((out_dir / "train_tasks" / "pr-101" / "task.json").read_text()))
    oracle = verify_task_oracle(repo, out_dir / "grader_vault" / "train", train_spec)
    assert oracle["certified"] is True
    assert oracle["fail_at_base"] is True
    assert oracle["pass_at_gold"] is True


def test_materialized_plugin_and_cli_args(tmp_path: Path) -> None:
    inv = discover_inventory(REPO_ROOT)
    default_cfg = current_default_setup(REPO_ROOT)
    bare_cfg = bare_install_setup()
    assert default_cfg.model == "opus"
    assert bare_cfg.model == "opus"

    candidate = SetupConfig(
        name="candidate-hermetic",
        model="sonnet",
        reasoning_effort="medium",
        built_in_tools=("Read", "Edit", "Bash"),
        mcp_servers="none",
        enabled_hooks=(inv["hooks"][0],),
        enabled_rules=(inv["rules"][0],),
        enabled_skills=(inv["skills"][0],),
        enabled_plugins=("lean-start",),
    )
    mat_dir = materialize_setup(REPO_ROOT, candidate, tmp_path / "mat")
    assert (mat_dir / "plugin" / ".claude-plugin" / "plugin.json").is_file()
    assert (mat_dir / "plugin" / "hooks" / "hooks.json").is_file()
    assert (mat_dir / "plugin" / "skills" / inv["skills"][0] / "SKILL.md").is_file()
    rules_prompt = mat_dir / "rules_prompt.md"
    assert rules_prompt.is_file()
    assert f"# Rule: {inv['rules'][0]}" in rules_prompt.read_text(encoding="utf-8")

    cli = build_claude_cli_args(candidate, "fix bug", materialized_dir=mat_dir)
    assert "--dangerously-skip-permissions" in cli
    ss_idx = cli.index("--setting-sources")
    assert cli[ss_idx + 1] == ""
    assert "--plugin-dir" in cli
    assert str(mat_dir / "plugin") in cli
    assert str(mat_dir / "plugins" / "lean-start") in cli
    assert "--append-system-prompt-file" in cli
    assert str(rules_prompt) in cli


def test_pricing_aliases_and_5_6_models() -> None:
    for model_id in ("opus", "sonnet", "haiku", "fable", "claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-6"):
        cost = price_tokens(model_id, 1000, 1000, 1000, 1000)
        assert cost.total_usd > Decimal("0")


def test_account_broker_command_and_report_parsing(
    tmp_path: Path, synthetic_repo: Path, harvested_synthetic_vault: Path
) -> None:
    repo = synthetic_repo
    out_dir = harvested_synthetic_vault
    spec = TaskSpec.from_dict(json.loads((out_dir / "train_tasks" / "pr-101" / "task.json").read_text()))
    setup = bare_install_setup(model="sonnet", reasoning_effort="medium")

    capture_path = tmp_path / "broker-capture.json"
    fake_broker = tmp_path / "fake_broker.py"
    fake_broker.write_text(
        "\n".join(
            [
                "import json, os, sys",
                "from pathlib import Path",
                "argv = sys.argv[1:]",
                "report_idx = argv.index('--report') + 1",
                "report_path = Path(argv[report_idx])",
                f"Path({str(capture_path)!r}).write_text(json.dumps({{'argv': argv, 'has_claude_config_dir': 'CLAUDE_CONFIG_DIR' in os.environ}}), encoding='utf-8')",
                "if os.environ.get('FAKE_BROKER_WAIT') == '1':",
                "    report_path.write_text(json.dumps({'status': 'wait', 'events': []}), encoding='utf-8')",
                "    raise SystemExit(3)",
                "Path('calc.py').write_text('def add(a, b):\\n    return a + b\\n', encoding='utf-8')",
                "report_path.write_text(json.dumps({'status': 'served', 'events': [{'type': 'pick', 'decision': {'account': 'acct-alpha'}}]}), encoding='utf-8')",
                "print(json.dumps({'type': 'assistant', 'message': {'id': 'm1', 'model': 'claude-sonnet-5-6', 'usage': {'input_tokens': 100, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 0, 'output_tokens': 50}}}))",
                "print(json.dumps({'type': 'result', 'subtype': 'success'}))",
            ]
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )

    executor = ClaudeCodeExecutor(
        repo,
        out_dir / "grader_vault" / "train",
        account_broker_script=fake_broker,
    )
    outcome = executor.run_task(spec, setup)
    assert outcome.passed is True
    assert outcome.account_name == "acct-alpha"
    assert outcome.cost_usd > Decimal("0")

    captured = json.loads(capture_path.read_text(encoding="utf-8"))
    assert captured["argv"][:4] == ["run", "--product", "claude", "--report"]
    assert "--" in captured["argv"]
    assert captured["has_claude_config_dir"] is False

    old_val = os.environ.get("FAKE_BROKER_WAIT")
    os.environ["FAKE_BROKER_WAIT"] = "1"
    try:
        with pytest.raises(QuotaExhaustedError):
            executor.run_task(spec, setup)
    finally:
        if old_val is None:
            os.environ.pop("FAKE_BROKER_WAIT", None)
        else:
            os.environ["FAKE_BROKER_WAIT"] = old_val


def test_max_pass_rate_drop_defaults_to_zero() -> None:
    base = [
        TrialOutcome(f"t-{i}", "base", "b1", "opus", i < 16, Decimal("1.00"), 0, 0, 0, 0, 5, 1.0, "success")
        for i in range(20)
    ]
    cand_one_fewer = [
        TrialOutcome(f"t-{i}", "cand", "c1", "sonnet", i < 15, Decimal("0.10"), 0, 0, 0, 0, 4, 0.8, "success")
        for i in range(20)
    ]
    verdict = evaluate_pair(base, cand_one_fewer, min_pairs=20)
    assert verdict.verdict == "revert"
    assert verdict.pass_rate_delta < 0


def test_pause_resume_spend_cap_and_reaction_hypotheses(tmp_path: Path) -> None:
    train_dir = tmp_path / "train_tasks"
    train_dir.mkdir()
    task_ids = [f"pr-{2000 + i}" for i in range(6)]
    for tid in task_ids:
        spec = TaskSpec(tid, int(tid.split("-")[1]), "2026-12-01T00:00:00Z", "train", "a" * 40, "fix", "pytest", ("x.py",))
        (train_dir / tid).mkdir()
        (train_dir / tid / "task.json").write_text(json.dumps(spec.to_dict()), encoding="utf-8")
    (train_dir / "manifest.json").write_text(
        json.dumps({"split": "train", "count": len(task_ids), "task_ids": task_ids}),
        encoding="utf-8",
    )

    state_dir = tmp_path / "state"
    pause_info = pause_loop(state_dir, reason="maintenance window")
    assert read_pause_state(state_dir)["reason"] == "maintenance window"
    assert pause_info["paused_at"]

    class CountingExecutor:
        def __init__(self) -> None:
            self.calls = 0

        def run_task(self, task: TaskSpec, setup: SetupConfig) -> TrialOutcome:
            self.calls += 1
            return TrialOutcome(
                task_id=task.task_id,
                setup_name=setup.name,
                setup_digest=setup.config_digest,
                model=setup.model,
                passed=True,
                cost_usd=Decimal("0.75"),
                uncached_input_tokens=100,
                cache_write_tokens=0,
                cache_read_tokens=0,
                completion_tokens=100,
                requests=2,
                duration_seconds=0.5,
                terminal_status="success",
                account_name="acct-1",
            )

    exec_paused = CountingExecutor()
    paused_res = run_nightly_session(REPO_ROOT, train_dir, state_dir, exec_paused, pairs_per_verdict=4, min_pairs=4)
    assert paused_res["paused"] is True
    assert paused_res["verdicts_completed"] == 0
    assert exec_paused.calls == 0

    assert resume_loop(state_dir) is True
    assert read_pause_state(state_dir) is None
    assert resume_loop(state_dir) is False

    exec_budget = CountingExecutor()
    budget_res = run_nightly_session(
        REPO_ROOT,
        train_dir,
        state_dir,
        exec_budget,
        pairs_per_verdict=6,
        min_pairs=4,
        max_spend_per_account_usd=Decimal("1.50"),
    )
    assert budget_res["paused_for_budget"] is True
    assert exec_budget.calls == 2
    assert "paused-budget" in (state_dir / "decision.tsv").read_text(encoding="utf-8")

    baseline_res = run_baseline_only(
        REPO_ROOT,
        train_dir,
        tmp_path / "baseline-state",
        CountingExecutor(),
        pairs_per_verdict=2,
        max_spend_per_account_usd=Decimal("5.00"),
    )
    assert baseline_res["tasks_evaluated"] == 2
    assert baseline_res["passes"] == 2

    inv = discover_inventory(REPO_ROOT)
    incumbent = current_default_setup(REPO_ROOT)
    reaction = record_reaction(
        state_dir,
        note="Drop noisy hook first",
        all_drop_hooks=(inv["hooks"][0],),
    )
    loaded = load_reactions(state_dir)
    assert len(loaded) == 1
    assert loaded[0] == ReactionHypothesis.from_dict(reaction.to_dict())

    proposals = generate_search_proposals(incumbent, all_reactions=loaded)
    assert proposals[0].phase == "reaction-hypothesis"
    assert proposals[0].hypothesis == "Drop noisy hook first"
    assert inv["hooks"][0] not in proposals[0].setup.enabled_hooks

    cli_state = tmp_path / "cli-state"
    assert nightly_main(["--state-dir", str(cli_state), "--pause", "--reaction-note", "cli pause"]) == 0
    assert read_pause_state(cli_state)["reason"] == "cli pause"
    assert nightly_main(["--state-dir", str(cli_state), "--status"]) == 0
    assert nightly_main(["--state-dir", str(cli_state), "--resume"]) == 0
    assert read_pause_state(cli_state) is None
    assert nightly_main(
        [
            "--state-dir",
            str(cli_state),
            "--add-reaction",
            "--reaction-note",
            "try dropping rule",
            "--drop-rule",
            inv["rules"][0],
        ]
    ) == 0
    assert len(load_reactions(cli_state)) == 1
    assert issubclass(BudgetCapReachedError, QuotaExhaustedError)


def test_broker_exit_codes_and_trial_execution_errors(
    tmp_path: Path, synthetic_repo: Path, harvested_synthetic_vault: Path
) -> None:
    repo = synthetic_repo
    out_dir = harvested_synthetic_vault
    spec = TaskSpec.from_dict(json.loads((out_dir / "train_tasks" / "pr-101" / "task.json").read_text()))
    setup = bare_install_setup(model="sonnet", reasoning_effort="medium")

    fake_broker = tmp_path / "fake_broker_modes.py"
    fake_broker.write_text(
        "\n".join(
            [
                "import json, os, sys",
                "from pathlib import Path",
                "argv = sys.argv[1:]",
                "report_path = Path(argv[argv.index('--report') + 1])",
                "mode = os.environ.get('BROKER_MODE', 'ok')",
                "if mode == 'exit4':",
                "    report_path.write_text(json.dumps({'status': 'no_usable_account', 'final_decision': {'action': 'wait', 'account': None}}), encoding='utf-8')",
                "    raise SystemExit(4)",
                "if mode == 'exit2':",
                "    sys.stderr.write('invalid broker config\\n')",
                "    raise SystemExit(2)",
                "if mode == 'cli_crash':",
                "    report_path.write_text(json.dumps({'status': 'command_failed', 'final_decision': {'action': 'run', 'account': 'acct-beta'}}), encoding='utf-8')",
                "    sys.stderr.write('cli crashed before response\\n')",
                "    raise SystemExit(5)",
                "Path('calc.py').write_text('def add(a, b):\\n    return a + b\\n', encoding='utf-8')",
                "report_path.write_text(json.dumps({'status': 'served', 'final_decision': {'action': 'run', 'account': 'acct-final'}}), encoding='utf-8')",
                "print(json.dumps({'type': 'assistant', 'message': {'id': 'm1', 'model': 'claude-sonnet-5-6', 'usage': {'input_tokens': 50, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 0, 'output_tokens': 20}}}))",
                "print(json.dumps({'type': 'result', 'subtype': 'success'}))",
            ]
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )

    executor = ClaudeCodeExecutor(repo, out_dir / "grader_vault" / "train", account_broker_script=fake_broker)

    old_mode = os.environ.get("BROKER_MODE")
    try:
        os.environ["BROKER_MODE"] = "ok"
        ok_outcome = executor.run_task(spec, setup)
        assert ok_outcome.account_name == "acct-final"

        os.environ["BROKER_MODE"] = "exit4"
        with pytest.raises(QuotaExhaustedError):
            executor.run_task(spec, setup)

        os.environ["BROKER_MODE"] = "exit2"
        trials_path = tmp_path / "trials.jsonl"
        with pytest.raises(TrialExecutionError):
            run_paired_comparison([spec], setup, bare_install_setup(model="haiku"), executor, trials_path, min_pairs=1)
        assert load_recorded_outcomes(trials_path) == {}

        os.environ["BROKER_MODE"] = "cli_crash"
        with pytest.raises(TrialExecutionError):
            executor.run_task(spec, setup)
    finally:
        if old_mode is None:
            os.environ.pop("BROKER_MODE", None)
        else:
            os.environ["BROKER_MODE"] = old_mode


def test_extract_production_patch_captures_untracked_files_and_commits(
    tmp_path: Path, synthetic_repo: Path, harvested_synthetic_vault: Path
) -> None:
    repo = synthetic_repo
    out_dir = harvested_synthetic_vault
    base_spec = TaskSpec.from_dict(json.loads((out_dir / "train_tasks" / "pr-101" / "task.json").read_text()))
    spec = TaskSpec(
        task_id=base_spec.task_id,
        pr_number=base_spec.pr_number,
        merged_at=base_spec.merged_at,
        split=base_spec.split,
        base_commit=base_spec.base_commit,
        prompt=base_spec.prompt,
        test_runner=base_spec.test_runner,
        production_paths=("calc.py", "helper.py"),
    )
    workspace = materialize_clean_workspace(repo, spec.base_commit, tmp_path / "clean-commits")

    (workspace / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    _git(workspace, "add", "calc.py")
    _git(workspace, "commit", "-q", "-m", "agent commit")

    (workspace / "helper.py").write_text("def double(x):\n    return x * 2\n", encoding="utf-8")
    (workspace / "test_calc.py").write_text("assert False\n", encoding="utf-8")

    patch = extract_production_patch(workspace, spec)
    assert "calc.py" in patch
    assert "return a + b" in patch
    assert "helper.py" in patch
    assert "def double(x):" in patch
    assert "test_calc.py" not in patch


def test_nightly_loop_regenerates_proposals_after_keep_verdict(tmp_path: Path) -> None:
    train_dir = tmp_path / "train_tasks"
    train_dir.mkdir()
    task_ids = [f"pr-{3000 + i}" for i in range(6)]
    for tid in task_ids:
        spec = TaskSpec(tid, int(tid.split("-")[1]), "2026-12-01T00:00:00Z", "train", "a" * 40, "fix", "pytest", ("x.py",))
        (train_dir / tid).mkdir()
        (train_dir / tid / "task.json").write_text(json.dumps(spec.to_dict()), encoding="utf-8")
    (train_dir / "manifest.json").write_text(
        json.dumps({"split": "train", "count": len(task_ids), "task_ids": task_ids}),
        encoding="utf-8",
    )

    seen_setups: list[SetupConfig] = []

    class CheaperBareThenSonnetExecutor:
        def run_task(self, task: TaskSpec, setup: SetupConfig) -> TrialOutcome:
            seen_setups.append(setup)
            if setup.name == "current-default":
                cost = Decimal("1.00")
            elif setup.name == "bare-install":
                cost = Decimal("0.20")
            elif setup.model == "sonnet":
                cost = Decimal("0.05")
            else:
                cost = Decimal("0.50")
            return TrialOutcome(
                task_id=task.task_id,
                setup_name=setup.name,
                setup_digest=setup.config_digest,
                model=setup.model,
                passed=True,
                cost_usd=cost,
                uncached_input_tokens=100,
                cache_write_tokens=0,
                cache_read_tokens=0,
                completion_tokens=100,
                requests=2,
                duration_seconds=0.2,
                terminal_status="success",
            )

    state_dir = tmp_path / "regen-state"
    summary = run_nightly_session(
        REPO_ROOT,
        train_dir,
        state_dir,
        CheaperBareThenSonnetExecutor(),
        pairs_per_verdict=6,
        min_pairs=6,
        max_verdicts=2,
        max_spend_per_account_usd=None,
    )
    assert summary["verdicts_completed"] == 2
    assert summary["verdicts"][0]["candidate_name"] == "bare-install"
    assert summary["verdicts"][0]["verdict"] == "keep"
    assert summary["verdicts"][1]["baseline_name"] == "bare-install"
    assert summary["verdicts"][1]["candidate_name"] == "sonnet-medium"
    winning = SetupConfig.from_dict(json.loads((state_dir / "incumbent.json").read_text(encoding="utf-8")))
    assert winning.model == "sonnet"
    assert winning.mcp_servers == "none"
    assert len(winning.enabled_hooks) == 0


def test_harvester_utc_offset_comparison_and_pr_deduplication(tmp_path: Path) -> None:
    repo = tmp_path / "tz-repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "app.py").write_text("VALUE = 0\n", encoding="utf-8")
    (repo / "test_app.py").write_text("from app import VALUE\n\ndef test_v():\n    assert VALUE == 0\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "chore: init", date="2026-11-01T00:00:00Z")

    (repo / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "test_app.py").write_text("from app import VALUE\n\ndef test_v():\n    assert VALUE == 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "fix(app): first attempt (#555)", date="2026-12-10T01:00:00+02:00")

    (repo / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    (repo / "test_app.py").write_text("from app import VALUE\n\ndef test_v():\n    assert VALUE == 2\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "fix(app): duplicate pr number (#555)", date="2026-12-10T00:30:00+02:00")

    (repo / "app.py").write_text("VALUE = 3\n", encoding="utf-8")
    (repo / "test_app.py").write_text("from app import VALUE\n\ndef test_v():\n    assert VALUE == 3\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "fix(app): after cutoff in utc (#556)", date="2026-12-09T23:30:00-02:00")

    out_dir = tmp_path / "tz-sealed"
    summary = harvest_tasks(repo, out_dir, cutoff_date="2026-12-10T00:00:00Z")
    assert summary["train_count"] == 1
    assert summary["holdout_count"] == 1
    train_manifest = json.loads((out_dir / "train_tasks" / "manifest.json").read_text(encoding="utf-8"))
    holdout_manifest = json.loads((out_dir / "holdout_vault" / "manifest.json").read_text(encoding="utf-8"))
    assert train_manifest["task_ids"] == ["pr-555"]
    assert holdout_manifest["task_ids"] == ["pr-556"]


def test_models_validate_literal_fields() -> None:
    with pytest.raises(ValueError, match="split"):
        TaskSpec.from_dict(
            {
                "task_id": "pr-1",
                "pr_number": 1,
                "merged_at": "2026-12-01T00:00:00Z",
                "split": "invalid",
                "base_commit": "a" * 40,
                "prompt": "fix",
                "test_runner": "pytest",
                "production_paths": ["a.py"],
            }
        )
    with pytest.raises(ValueError, match="test_runner"):
        TaskSpec.from_dict(
            {
                "task_id": "pr-1",
                "pr_number": 1,
                "merged_at": "2026-12-01T00:00:00Z",
                "split": "train",
                "base_commit": "a" * 40,
                "prompt": "fix",
                "test_runner": "cargo",
                "production_paths": ["a.py"],
            }
        )
    with pytest.raises(ValueError, match="split"):
        HiddenTestBundle.from_dict(
            {
                "task_id": "pr-1",
                "fix_commit": "b" * 40,
                "split": "bogus",
                "test_files": ["test_a.py"],
                "test_commands": [["pytest"]],
                "test_patch_sha256": "0",
                "gold_patch_sha256": "0",
                "verified_fail_at_base": False,
                "verified_pass_at_gold": False,
            }
        )
    with pytest.raises(ValueError, match="reasoning_effort"):
        SetupConfig.from_dict(
            {
                "name": "bad",
                "model": "opus",
                "reasoning_effort": "turbo",
                "built_in_tools": None,
                "mcp_servers": "none",
                "enabled_hooks": [],
                "enabled_rules": [],
                "enabled_skills": [],
                "enabled_plugins": [],
            }
        )
    with pytest.raises(ValueError, match="mcp_servers"):
        SetupConfig.from_dict(
            {
                "name": "bad",
                "model": "opus",
                "reasoning_effort": "high",
                "built_in_tools": None,
                "mcp_servers": "all",
                "enabled_hooks": [],
                "enabled_rules": [],
                "enabled_skills": [],
                "enabled_plugins": [],
            }
        )
    with pytest.raises(ValueError, match="reasoning_effort"):
        ReactionHypothesis.from_dict(
            {
                "reaction_id": "r1",
                "created_at": "2026-12-01T00:00:00Z",
                "note": "bad effort",
                "reasoning_effort": "ultra",
            }
        )


def test_cli_add_reaction_equals_syntax_and_defaults(tmp_path: Path) -> None:
    state_dir = tmp_path / "reaction-cli"
    exit_code = nightly_main(
        [
            "--state-dir",
            str(state_dir),
            "--add-reaction",
            "--reaction-note",
            "try sonnet medium",
            "--model=sonnet",
            "--effort=medium",
        ]
    )
    assert exit_code == 0
    reactions = load_reactions(state_dir)
    assert len(reactions) == 1
    assert reactions[0].model == "sonnet"
    assert reactions[0].reasoning_effort == "medium"

    second_exit_code = nightly_main(
        [
            "--state-dir",
            str(state_dir),
            "--add-reaction",
            "--reaction-note",
            "no model override",
        ]
    )
    assert second_exit_code == 0
    reactions = load_reactions(state_dir)
    assert len(reactions) == 2
    assert reactions[1].model is None
    assert reactions[1].reasoning_effort is None



