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

from executor import (
    BudgetCapReachedError,
    ClaudeCodeExecutor,
    QuotaExhaustedError,
    TrialExecutionError,
    parse_stream_json_usage,
)
from grader import grade_patch, verify_task_oracle
from holdout_runner import run_holdout_evaluation
from models import HiddenTestBundle, ReactionHypothesis, SetupConfig, TaskSpec, TrialOutcome
from nightly_loop import main as nightly_main, run_baseline_only, run_nightly_session, run_paired_comparison
from paired_stats import evaluate_holdout_target, evaluate_pair, exact_mcnemar_two_sided_p
from pricing import price_tokens, summarize_token_reduction_dollars
from proposals import generate_search_proposals
from sandbox import extract_production_patch, materialize_clean_workspace
from setup_config import (
    bare_install_setup,
    build_claude_cli_args,
    current_default_setup,
    discover_inventory,
    materialize_setup,
)
from setup_host import certify_split, check_prerequisites, main as setup_main
from state import (
    load_reactions,
    load_recorded_outcomes,
    load_train_tasks,
    pause_loop,
    read_pause_state,
    record_reaction,
    resume_loop,
)
from task_harvester import harvest_tasks, is_production_code_path, is_test_path, sanitize_prompt

REPO_ROOT = NIGHTLY_ROOT.parent.parent.parent


def _git(cwd: Path, *all_args: str, date: str | None = None) -> str:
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
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = date
    return subprocess.run(
        ["git", *all_args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    ).stdout


def _commit(repo: Path, files: dict[str, str], message: str, date: str) -> None:
    for each_name, each_body in files.items():
        (repo / each_name).write_text(each_body, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message, date=date)


def _write_task_split(split_dir: Path, split: str, task_ids: list[str], merged_at: str, commit_char: str) -> None:
    split_dir.mkdir(parents=True, exist_ok=True)
    for each_tid in task_ids:
        spec = TaskSpec(each_tid, int(each_tid.split("-")[1]), merged_at, split, commit_char * 40, "fix", "pytest", ("x.py",))
        (split_dir / each_tid).mkdir()
        (split_dir / each_tid / "task.json").write_text(json.dumps(spec.to_dict()), encoding="utf-8")
    (split_dir / "manifest.json").write_text(
        json.dumps({"split": split, "count": len(task_ids), "task_ids": task_ids}), encoding="utf-8"
    )


def _make_outcome(
    task_id: str,
    setup_name: str,
    setup_digest: str,
    model: str,
    passed: bool,
    cost_usd: Decimal,
    *,
    requests: int = 4,
    duration_seconds: float = 1.0,
    account_name: str | None = None,
) -> TrialOutcome:
    return TrialOutcome(
        task_id, setup_name, setup_digest, model, passed, cost_usd,
        100, 0, 0, 100, requests, duration_seconds, "success", None, account_name,
    )


def _build_synthetic_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _commit(
        repo,
        {
            "calc.py": "def add(a, b):\n    return a - b\n",
            "test_calc.py": "from calc import add\n\ndef test_smoke():\n    assert callable(add)\n",
        },
        "chore: initial commit",
        "2026-11-01T00:00:00Z",
    )
    _commit(
        repo,
        {
            "calc.py": "def add(a, b):\n    return a + b\n",
            "test_calc.py": "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n",
        },
        "fix(calc): add instead of subtract (#101)",
        "2026-12-01T00:00:00Z",
    )
    _commit(
        repo,
        {
            "calc.py": "def add(a, b):\n    return a + b\n\ndef mul(a, b):\n    return a * b\n",
            "test_calc.py": "from calc import add, mul\n\ndef test_add():\n    assert add(2, 3) == 5\n\ndef test_mul():\n    assert mul(3, 4) == 12\n",
        },
        "fix(calc): support multiplication (#202)",
        "2026-12-20T00:00:00Z",
    )
    return repo


@pytest.fixture(scope="module")
def synthetic_repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _build_synthetic_repo(tmp_path_factory.mktemp("synthetic-repo"))


@pytest.fixture(scope="module")
def harvested_synthetic_vault(tmp_path_factory: pytest.TempPathFactory, synthetic_repo: Path) -> Path:
    out_dir = tmp_path_factory.mktemp("harvested-vault") / "sealed"
    harvest_tasks(synthetic_repo, out_dir, cutoff_date="2026-12-10T00:00:00Z")
    return out_dir


def test_pricing_reflects_cache_discount_and_reprices_committed_records() -> None:
    high_write = price_tokens("claude-sonnet-5-5", 100, 10_000, 40_000, 200)
    low_write = price_tokens("claude-sonnet-5-5", 100, 2_000, 60_000, 200)
    assert low_write.total_usd < high_write.total_usd

    rows = summarize_token_reduction_dollars(REPO_ROOT / ".claude" / "hillclimb" / "token-reduction")
    by_key = {(each_row["harness"], each_row["arm"]): each_row for each_row in rows}
    assert ("claude-code", "batched-turns-s1") in by_key
    assert ("claude-code", "tool-output-compaction-s1") in by_key
    assert Decimal(str(by_key[("claude-code", "tool-output-compaction-s1")]["total_usd"])) < Decimal(
        str(by_key[("claude-code", "batched-turns-s1")]["total_usd"])
    )


def test_harvester_splits_train_and_holdout_and_oracle_certifies(tmp_path: Path, synthetic_repo: Path) -> None:
    out_dir = tmp_path / "sealed"
    summary = harvest_tasks(synthetic_repo, out_dir, cutoff_date="2026-12-10T00:00:00Z")
    assert summary["train_count"] == 1
    assert summary["holdout_count"] == 1
    assert (out_dir / "train_tasks" / "pr-101" / "task.json").is_file()
    assert not (out_dir / "train_tasks" / "pr-202").exists()
    assert (out_dir / "holdout_vault" / "pr-202" / "task.json").is_file()

    train_spec = TaskSpec.from_dict(json.loads((out_dir / "train_tasks" / "pr-101" / "task.json").read_text()))
    assert "#101" not in train_spec.prompt
    oracle = verify_task_oracle(synthetic_repo, out_dir / "grader_vault" / "train", train_spec)
    assert oracle["certified"] is True
    assert oracle["fail_at_base"] is True
    assert oracle["pass_at_gold"] is True

    (out_dir / "grader_vault" / "train" / "pr-101" / "test.patch").write_text("tampered\n", encoding="utf-8")
    with pytest.raises(ValueError, match="digest mismatch"):
        grade_patch(synthetic_repo, out_dir / "grader_vault" / "train", train_spec, "")


def test_clean_workspace_strips_history_and_extracts_only_production_paths(
    tmp_path: Path, synthetic_repo: Path, harvested_synthetic_vault: Path
) -> None:
    spec = TaskSpec.from_dict(json.loads((harvested_synthetic_vault / "train_tasks" / "pr-101" / "task.json").read_text()))
    workspace = materialize_clean_workspace(synthetic_repo, spec.base_commit, tmp_path / "clean")
    assert _git(workspace, "rev-list", "--count", "HEAD").strip() == "1"
    assert _git(workspace, "remote").strip() == ""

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
        "pruned", "claude-sonnet-5-5", "medium", ("Read", "Edit", "Bash"), "none",
        (inv["hooks"][0],), (inv["rules"][0],), (inv["skills"][0],), ("lean-start",),
    )
    mat_dir = materialize_setup(REPO_ROOT, pruned, tmp_path / "cfg")
    assert not (mat_dir / "hooks").exists()
    assert not (mat_dir / "rules").exists()
    assert not (mat_dir / "skills").exists()

    hooks_json = json.loads((mat_dir / "plugin" / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    all_cmds = [
        each_hook["command"]
        for each_matchers in hooks_json["hooks"].values()
        for each_entry in each_matchers
        for each_hook in each_entry["hooks"]
    ]
    assert len(all_cmds) >= 1
    expected_pkg_root = (REPO_ROOT / "packages" / "claude-dev-env").resolve().as_posix()
    assert all("${CLAUDE_PLUGIN_ROOT}" not in each_cmd for each_cmd in all_cmds)
    assert any(expected_pkg_root in each_cmd for each_cmd in all_cmds)
    assert (mat_dir / "rules_prompt.md").is_file()
    assert f"# Rule: {inv['rules'][0]}" in (mat_dir / "rules_prompt.md").read_text(encoding="utf-8")
    assert (mat_dir / "plugin" / "skills" / inv["skills"][0] / "SKILL.md").is_file()
    assert (mat_dir / "plugins" / "lean-start").is_dir()

    cli = build_claude_cli_args(pruned, "fix bug")
    assert "--strict-mcp-config" in cli
    assert "--tools" in cli


def test_evaluator_paired_verdicts_and_holdout_target() -> None:
    assert abs(exact_mcnemar_two_sided_p(10, 0) - (2 / 1024)) < 1e-9
    base = [_make_outcome(f"t-{i}", "base", "b1", "claude-opus-5-5", i < 16, Decimal("1.00")) for i in range(20)]
    cand_4x = [_make_outcome(f"t-{i}", "cand", "c1", "claude-sonnet-5-5", i < 16, Decimal("0.25")) for i in range(20)]
    verdict = evaluate_pair(base, cand_4x, min_pairs=20)
    assert verdict.verdict == "keep"
    assert verdict.gain_ratio == Decimal("4")

    holdout_pass = evaluate_holdout_target(base, cand_4x, target_gain_ratio=Decimal("4.0"))
    assert holdout_pass["goal_met"] is True
    assert holdout_pass["cost_target_met"] is True

    cand_worse = [_make_outcome(f"t-{i}", "cand-bad", "c2", "claude-haiku-5-5", i < 10, Decimal("0.10")) for i in range(20)]
    assert evaluate_pair(base, cand_worse, min_pairs=20).verdict == "revert"
    assert evaluate_holdout_target(base, cand_worse, target_gain_ratio=Decimal("4.0"))["goal_met"] is False


def test_nightly_loop_resumes_after_quota_and_respects_holdout_firewall(tmp_path: Path) -> None:
    train_dir = tmp_path / "train_tasks"
    holdout_dir = tmp_path / "holdout_vault"
    _write_task_split(train_dir, "train", [f"pr-{1000 + i}" for i in range(25)], "2026-12-01T00:00:00Z", "a")
    _write_task_split(holdout_dir, "holdout", ["pr-9001", "pr-9002", "pr-9003", "pr-9004"], "2026-12-25T00:00:00Z", "b")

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
                cost *= Decimal("0.50")
            return _make_outcome(task.task_id, setup.name, setup.config_digest, setup.model, True, cost)

    state_dir = tmp_path / "state"
    exec1 = FakeExecutor(quota_after=10)
    res1 = run_nightly_session(
        REPO_ROOT, train_dir, state_dir, exec1,
        pairs_per_verdict=20, min_pairs=20, max_verdicts=2, max_spend_per_account_usd=None,
    )
    assert res1["paused_for_quota"] is True
    assert exec1.calls == 10

    exec2 = FakeExecutor()
    res2 = run_nightly_session(
        REPO_ROOT, train_dir, state_dir, exec2,
        pairs_per_verdict=20, min_pairs=20, max_verdicts=2, max_spend_per_account_usd=None,
    )
    assert res2["paused_for_quota"] is False
    assert res2["verdicts_completed"] == 2
    assert (state_dir / "decision.tsv").is_file()
    assert exec2.calls < 80

    winning_cfg = SetupConfig.from_dict(json.loads((state_dir / "incumbent.json").read_text()))
    holdout_report = run_holdout_evaluation(
        REPO_ROOT, holdout_dir, winning_cfg, tmp_path / "holdout-out", FakeExecutor(), target_gain_ratio=Decimal("4.0")
    )
    assert holdout_report["holdout_tasks_evaluated"] == 4
    assert holdout_report["vs_current_default"]["goal_met"] is True


def test_parse_stream_json_usage_and_prompt_sanitization() -> None:
    stream = "\n".join([
        json.dumps({
            "type": "assistant",
            "message": {
                "id": "m1",
                "model": "claude-sonnet-5-5",
                "usage": {"input_tokens": 10, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 5000, "output_tokens": 50},
            },
        }),
        json.dumps({"type": "result", "subtype": "success"}),
    ])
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


def test_setup_host_bootstrap_and_certification(tmp_path: Path, synthetic_repo: Path) -> None:
    assert check_prerequisites(should_require_claude_auth=False, should_require_docker=False)["ready"] is True
    data_dir = tmp_path / "host-data"
    exit_code = setup_main([
        "--repo-root", str(synthetic_repo), "--data-dir", str(data_dir),
        "--cutoff-date", "2026-12-10T00:00:00Z", "--skip-docker", "--skip-auth-check", "--certify-workers", "1",
    ])
    assert exit_code == 0
    assert json.loads((data_dir / "sealed-tasks" / "train_tasks" / "certified_manifest.json").read_text())["task_ids"] == ["pr-101"]
    assert json.loads((data_dir / "sealed-tasks" / "holdout_vault" / "certified_manifest.json").read_text())["task_ids"] == ["pr-202"]

    second_pass = certify_split(
        synthetic_repo, data_dir / "sealed-tasks" / "train_tasks", data_dir / "sealed-tasks" / "grader_vault" / "train"
    )
    assert second_pass["checked_now"] == 0
    assert second_pass["cached_certified"] == 1


def test_all_text_subprocesses_specify_utf8_encoding() -> None:
    for each_py_file in NIGHTLY_ROOT.rglob("*.py"):
        tree = ast.parse(each_py_file.read_text(encoding="utf-8"))
        for each_node in ast.walk(tree):
            if not (isinstance(each_node, ast.Call) and isinstance(each_node.func, ast.Attribute) and each_node.func.attr == "run"):
                continue
            kw = {each_kw.arg: each_kw.value for each_kw in each_node.keywords if each_kw.arg is not None}
            if isinstance(kw.get("text"), ast.Constant) and kw["text"].value is True:
                enc = kw.get("encoding")
                assert isinstance(enc, ast.Constant) and enc.value == "utf-8", (
                    f"{each_py_file.name}:{each_node.lineno} calls subprocess.run(text=True) without encoding='utf-8'"
                )


def test_lf_patches_and_single_workspace_oracle(tmp_path: Path, synthetic_repo: Path) -> None:
    out_dir = tmp_path / "sealed"
    harvest_tasks(synthetic_repo, out_dir, cutoff_date="2026-12-10T00:00:00Z")
    for each_vault, each_tid in ((out_dir / "grader_vault" / "train", "pr-101"), (out_dir / "holdout_vault", "pr-202")):
        assert b"\r\n" not in (each_vault / each_tid / "test.patch").read_bytes()
        assert b"\r\n" not in (each_vault / each_tid / "gold.patch").read_bytes()
    train_spec = TaskSpec.from_dict(json.loads((out_dir / "train_tasks" / "pr-101" / "task.json").read_text()))
    oracle = verify_task_oracle(synthetic_repo, out_dir / "grader_vault" / "train", train_spec)
    assert oracle["certified"] is True
    assert oracle["fail_at_base"] is True
    assert oracle["pass_at_gold"] is True


def test_materialized_plugin_and_cli_args(tmp_path: Path) -> None:
    inv = discover_inventory(REPO_ROOT)
    assert current_default_setup(REPO_ROOT).model == "opus"
    assert bare_install_setup().model == "opus"

    candidate = SetupConfig(
        "candidate-hermetic", "sonnet", "medium", ("Read", "Edit", "Bash"), "none",
        (inv["hooks"][0],), (inv["rules"][0],), (inv["skills"][0],), ("lean-start",),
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
    assert cli[cli.index("--setting-sources") + 1] == ""
    assert "--plugin-dir" in cli
    assert str(mat_dir / "plugin") in cli
    assert str(mat_dir / "plugins" / "lean-start") in cli
    assert "--append-system-prompt-file" in cli
    assert str(rules_prompt) in cli


def test_pricing_aliases_and_5_6_models() -> None:
    for each_model in ("opus", "sonnet", "haiku", "fable", "claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-6"):
        assert price_tokens(each_model, 1000, 1000, 1000, 1000).total_usd > Decimal("0")


def test_account_broker_command_and_report_parsing(
    tmp_path: Path, synthetic_repo: Path, harvested_synthetic_vault: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = TaskSpec.from_dict(json.loads((harvested_synthetic_vault / "train_tasks" / "pr-101" / "task.json").read_text()))
    setup = bare_install_setup(model="sonnet", reasoning_effort="medium")
    capture_path = tmp_path / "broker-capture.json"
    fake_broker = tmp_path / "fake_broker.py"
    fake_broker.write_text(
        "\n".join([
            "import json, os, sys",
            "from pathlib import Path",
            "argv = sys.argv[1:]",
            "report_path = Path(argv[argv.index('--report') + 1])",
            f"Path({str(capture_path)!r}).write_text(json.dumps({{'argv': argv, 'has_claude_config_dir': 'CLAUDE_CONFIG_DIR' in os.environ}}), encoding='utf-8')",
            "if os.environ.get('FAKE_BROKER_WAIT') == '1':",
            "    report_path.write_text(json.dumps({'status': 'wait', 'events': []}), encoding='utf-8')",
            "    raise SystemExit(3)",
            "Path('calc.py').write_text('def add(a, b):\\n    return a + b\\n', encoding='utf-8')",
            "report_path.write_text(json.dumps({'status': 'served', 'events': [{'type': 'pick', 'decision': {'account': 'acct-alpha'}}]}), encoding='utf-8')",
            "print(json.dumps({'type': 'assistant', 'message': {'id': 'm1', 'model': 'claude-sonnet-5-6', 'usage': {'input_tokens': 100, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 0, 'output_tokens': 50}}}))",
            "print(json.dumps({'type': 'result', 'subtype': 'success'}))",
        ]) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    executor = ClaudeCodeExecutor(synthetic_repo, harvested_synthetic_vault / "grader_vault" / "train", account_broker_script=fake_broker)
    outcome = executor.run_task(spec, setup)
    assert outcome.passed is True
    assert outcome.account_name == "acct-alpha"
    assert outcome.cost_usd > Decimal("0")

    captured = json.loads(capture_path.read_text(encoding="utf-8"))
    assert captured["argv"][:4] == ["run", "--product", "claude", "--report"]
    assert "--" in captured["argv"]
    assert captured["has_claude_config_dir"] is False

    monkeypatch.setenv("FAKE_BROKER_WAIT", "1")
    with pytest.raises(QuotaExhaustedError):
        executor.run_task(spec, setup)


def test_max_pass_rate_drop_defaults_to_zero() -> None:
    base = [_make_outcome(f"t-{i}", "base", "b1", "opus", i < 16, Decimal("1.00")) for i in range(20)]
    cand = [_make_outcome(f"t-{i}", "cand", "c1", "sonnet", i < 15, Decimal("0.10")) for i in range(20)]
    verdict = evaluate_pair(base, cand, min_pairs=20)
    assert verdict.verdict == "revert"
    assert verdict.pass_rate_delta < 0


def test_pause_resume_spend_cap_and_reaction_hypotheses(tmp_path: Path) -> None:
    train_dir = tmp_path / "train_tasks"
    _write_task_split(train_dir, "train", [f"pr-{2000 + i}" for i in range(6)], "2026-12-01T00:00:00Z", "a")

    state_dir = tmp_path / "state"
    pause_info = pause_loop(state_dir, reason="maintenance window")
    assert read_pause_state(state_dir)["reason"] == "maintenance window"
    assert pause_info["paused_at"]

    class CountingExecutor:
        def __init__(self) -> None:
            self.calls = 0

        def run_task(self, task: TaskSpec, setup: SetupConfig) -> TrialOutcome:
            self.calls += 1
            return _make_outcome(
                task.task_id, setup.name, setup.config_digest, setup.model, True, Decimal("0.75"), account_name="acct-1"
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
        REPO_ROOT, train_dir, state_dir, exec_budget,
        pairs_per_verdict=6, min_pairs=4, max_spend_per_account_usd=Decimal("1.50"),
    )
    assert budget_res["paused_for_budget"] is True
    assert exec_budget.calls == 2
    assert "paused-budget" in (state_dir / "decision.tsv").read_text(encoding="utf-8")

    baseline_res = run_baseline_only(
        REPO_ROOT, train_dir, tmp_path / "baseline-state", CountingExecutor(),
        pairs_per_verdict=2, max_spend_per_account_usd=Decimal("5.00"),
    )
    assert baseline_res["tasks_evaluated"] == 2
    assert baseline_res["passes"] == 2

    inv = discover_inventory(REPO_ROOT)
    incumbent = current_default_setup(REPO_ROOT)
    reaction = record_reaction(state_dir, note="Drop noisy hook first", all_drop_hooks=(inv["hooks"][0],))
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
    assert nightly_main([
        "--state-dir", str(cli_state), "--add-reaction",
        "--reaction-note", "try dropping rule", "--drop-rule", inv["rules"][0],
    ]) == 0
    assert len(load_reactions(cli_state)) == 1
    assert issubclass(BudgetCapReachedError, QuotaExhaustedError)


def test_broker_exit_codes_and_trial_execution_errors(
    tmp_path: Path, synthetic_repo: Path, harvested_synthetic_vault: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = TaskSpec.from_dict(json.loads((harvested_synthetic_vault / "train_tasks" / "pr-101" / "task.json").read_text()))
    setup = bare_install_setup(model="sonnet", reasoning_effort="medium")
    fake_broker = tmp_path / "fake_broker_modes.py"
    fake_broker.write_text(
        "\n".join([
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
        ]) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    executor = ClaudeCodeExecutor(synthetic_repo, harvested_synthetic_vault / "grader_vault" / "train", account_broker_script=fake_broker)
    monkeypatch.setenv("BROKER_MODE", "ok")
    assert executor.run_task(spec, setup).account_name == "acct-final"

    monkeypatch.setenv("BROKER_MODE", "exit4")
    with pytest.raises(QuotaExhaustedError):
        executor.run_task(spec, setup)

    monkeypatch.setenv("BROKER_MODE", "exit2")
    trials_path = tmp_path / "trials.jsonl"
    with pytest.raises(TrialExecutionError):
        run_paired_comparison([spec], setup, bare_install_setup(model="haiku"), executor, trials_path, min_pairs=1)
    assert load_recorded_outcomes(trials_path) == {}

    monkeypatch.setenv("BROKER_MODE", "cli_crash")
    with pytest.raises(TrialExecutionError):
        executor.run_task(spec, setup)


def test_extract_production_patch_captures_untracked_files_and_commits(
    tmp_path: Path, synthetic_repo: Path, harvested_synthetic_vault: Path
) -> None:
    base_spec = TaskSpec.from_dict(json.loads((harvested_synthetic_vault / "train_tasks" / "pr-101" / "task.json").read_text()))
    spec = TaskSpec(
        base_spec.task_id, base_spec.pr_number, base_spec.merged_at, base_spec.split,
        base_spec.base_commit, base_spec.prompt, base_spec.test_runner, ("calc.py", "helper.py"),
    )
    workspace = materialize_clean_workspace(synthetic_repo, spec.base_commit, tmp_path / "clean-commits")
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
    _write_task_split(train_dir, "train", [f"pr-{3000 + i}" for i in range(6)], "2026-12-01T00:00:00Z", "a")

    class CheaperBareThenSonnetExecutor:
        def run_task(self, task: TaskSpec, setup: SetupConfig) -> TrialOutcome:
            costs = {"current-default": Decimal("1.00"), "bare-install": Decimal("0.20")}
            cost = costs.get(setup.name, Decimal("0.05") if setup.model == "sonnet" else Decimal("0.50"))
            return _make_outcome(task.task_id, setup.name, setup.config_digest, setup.model, True, cost)

    state_dir = tmp_path / "regen-state"
    summary = run_nightly_session(
        REPO_ROOT, train_dir, state_dir, CheaperBareThenSonnetExecutor(),
        pairs_per_verdict=6, min_pairs=6, max_verdicts=2, max_spend_per_account_usd=None,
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
    for each_val, each_msg, each_date in (
        (0, "chore: init", "2026-11-01T00:00:00Z"),
        (1, "fix(app): first attempt (#555)", "2026-12-10T01:00:00+02:00"),
        (2, "fix(app): duplicate pr number (#555)", "2026-12-10T00:30:00+02:00"),
        (3, "fix(app): after cutoff in utc (#556)", "2026-12-09T23:30:00-02:00"),
    ):
        _commit(
            repo,
            {
                "app.py": f"VALUE = {each_val}\n",
                "test_app.py": f"from app import VALUE\n\ndef test_v():\n    assert VALUE == {each_val}\n",
            },
            each_msg,
            each_date,
        )

    out_dir = tmp_path / "tz-sealed"
    summary = harvest_tasks(repo, out_dir, cutoff_date="2026-12-10T00:00:00Z")
    assert summary["train_count"] == 1
    assert summary["holdout_count"] == 1
    assert json.loads((out_dir / "train_tasks" / "manifest.json").read_text(encoding="utf-8"))["task_ids"] == ["pr-555"]
    assert json.loads((out_dir / "holdout_vault" / "manifest.json").read_text(encoding="utf-8"))["task_ids"] == ["pr-556"]


def test_models_validate_literal_fields() -> None:
    base_spec = {
        "task_id": "pr-1", "pr_number": 1, "merged_at": "2026-12-01T00:00:00Z", "split": "train",
        "base_commit": "a" * 40, "prompt": "fix", "test_runner": "pytest", "production_paths": ["a.py"],
    }
    with pytest.raises(ValueError, match="split"):
        TaskSpec.from_dict({**base_spec, "split": "invalid"})
    with pytest.raises(ValueError, match="test_runner"):
        TaskSpec.from_dict({**base_spec, "test_runner": "cargo"})
    with pytest.raises(ValueError, match="split"):
        HiddenTestBundle.from_dict({
            "task_id": "pr-1", "fix_commit": "b" * 40, "split": "bogus", "test_files": ["test_a.py"],
            "test_commands": [["pytest"]], "test_patch_sha256": "0", "gold_patch_sha256": "0",
            "verified_fail_at_base": False, "verified_pass_at_gold": False,
        })
    base_setup = {
        "name": "bad", "model": "opus", "reasoning_effort": "high", "built_in_tools": None,
        "mcp_servers": "none", "enabled_hooks": [], "enabled_rules": [], "enabled_skills": [], "enabled_plugins": [],
    }
    with pytest.raises(ValueError, match="reasoning_effort"):
        SetupConfig.from_dict({**base_setup, "reasoning_effort": "turbo"})
    with pytest.raises(ValueError, match="mcp_servers"):
        SetupConfig.from_dict({**base_setup, "mcp_servers": "all"})
    with pytest.raises(ValueError, match="reasoning_effort"):
        ReactionHypothesis.from_dict({
            "reaction_id": "r1", "created_at": "2026-12-01T00:00:00Z", "note": "bad effort", "reasoning_effort": "ultra"
        })


def test_cli_add_reaction_equals_syntax_and_defaults(tmp_path: Path) -> None:
    state_dir = tmp_path / "reaction-cli"
    assert nightly_main([
        "--state-dir", str(state_dir), "--add-reaction",
        "--reaction-note", "try sonnet medium", "--model=sonnet", "--effort=medium",
    ]) == 0
    reactions = load_reactions(state_dir)
    assert len(reactions) == 1
    assert reactions[0].model == "sonnet"
    assert reactions[0].reasoning_effort == "medium"

    assert nightly_main(["--state-dir", str(state_dir), "--add-reaction", "--reaction-note", "no model override"]) == 0
    reactions = load_reactions(state_dir)
    assert len(reactions) == 2
    assert reactions[1].model is None
    assert reactions[1].reasoning_effort is None
