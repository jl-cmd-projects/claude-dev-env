"""Unit and end-to-end CLI tests for the nightly training loop, holdout runner, and host bootstrapper."""

from __future__ import annotations

import ast
import json
import logging
import os
import subprocess
import sys
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest

NIGHTLY_ROOT = Path(__file__).resolve().parent.parent
if str(NIGHTLY_ROOT) not in sys.path:
    sys.path.insert(0, str(NIGHTLY_ROOT))

from executor import (
    BudgetCapReachedError,
    QuotaExhaustedError,
    TrialExecutionError,
)
from holdout_runner import run_holdout_evaluation
from models import ReactionHypothesis, SetupConfig, TaskSpec, TrialOutcome
from nightly_loop import (
    main as nightly_main,
)
from nightly_loop import (
    run_baseline_only,
    run_nightly_session,
    run_paired_comparison,
)
from proposals import generate_search_proposals
from setup_config import (
    bare_install_setup,
    current_default_setup,
    discover_inventory,
)
from setup_host import certify_split, check_prerequisites
from setup_host import main as setup_main
from state import (
    SplitMismatchRunFatal,
    load_reactions,
    load_recorded_outcomes,
    load_train_tasks,
    pause_loop,
    read_pause_state,
    record_reaction,
    resume_loop,
)

REPO_ROOT = NIGHTLY_ROOT.parent.parent.parent


def _run_git(cwd: Path, *all_git_args: str, date: str | None = None) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "e2e-tester",
        "GIT_AUTHOR_EMAIL": "e2e@local",
        "GIT_COMMITTER_NAME": "e2e-tester",
        "GIT_COMMITTER_EMAIL": "e2e@local",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
    }
    if date is not None:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = date
    return subprocess.run(
        ["git", *all_git_args],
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
    _run_git(repo, "add", "-A")
    _run_git(repo, "commit", "-q", "-m", message, date=date)


def _create_synthetic_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "synthetic-repo"
    repo.mkdir()
    _run_git(repo, "init", "-q")
    _commit(
        repo,
        {
            "calc.py": "def add(left, right):\n    return left - right\n",
            "test_calc.py": "from calc import add\n\ndef test_smoke():\n    assert callable(add)\n",
        },
        "chore: initial commit",
        "2026-11-01T00:00:00Z",
    )
    _commit(
        repo,
        {
            "calc.py": "def add(left, right):\n    return left + right\n",
            "test_calc.py": "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n",
        },
        "fix(calc): add instead of subtract (#101)",
        "2026-12-01T00:00:00Z",
    )
    _commit(
        repo,
        {
            "calc.py": "def add(left, right):\n    return left + right\n\ndef mul(left, right):\n    return left * right\n",
            "test_calc.py": "from calc import add, mul\n\ndef test_add():\n    assert add(2, 3) == 5\n\ndef test_mul():\n    assert mul(3, 4) == 12\n",
        },
        "fix(calc): support multiplication (#202)",
        "2026-12-20T00:00:00Z",
    )
    return repo


def _write_task_split(
    split_dir: Path, split: str, task_ids: list[str], merged_at: str, commit_char: str
) -> None:
    split_dir.mkdir(parents=True, exist_ok=True)
    for each_tid in task_ids:
        spec = TaskSpec(
            each_tid,
            int(each_tid.split("-")[1]),
            merged_at,
            split,
            commit_char * 40,
            "fix",
            "pytest",
            ("x.py",),
        )
        (split_dir / each_tid).mkdir()
        (split_dir / each_tid / "task.json").write_text(
            json.dumps(spec.to_dict()), encoding="utf-8"
        )
    (split_dir / "manifest.json").write_text(
        json.dumps({"split": split, "count": len(task_ids), "task_ids": task_ids}),
        encoding="utf-8",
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
        task_id,
        setup_name,
        setup_digest,
        model,
        passed,
        cost_usd,
        100,
        0,
        0,
        100,
        requests,
        duration_seconds,
        "success",
        None,
        account_name,
    )


def _run_cli(
    script_name: str, all_cli_args: list[str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(NIGHTLY_ROOT / script_name), *all_cli_args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


@pytest.fixture(autouse=True)
def _reset_cli_logger_handlers() -> Iterator[None]:
    yield
    cli_logger = logging.getLogger("nightly_training.cli")
    cli_logger.handlers.clear()
    cli_logger.propagate = True


@pytest.fixture(scope="module")
def synthetic_repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _create_synthetic_repo(tmp_path_factory.mktemp("slice04-repo"))


def test_nightly_loop_resumes_after_quota_and_respects_holdout_firewall(
    tmp_path: Path,
) -> None:
    train_dir = tmp_path / "train_tasks"
    holdout_dir = tmp_path / "holdout_vault"
    _write_task_split(
        train_dir,
        "train",
        [f"pr-{1000 + i}" for i in range(25)],
        "2026-12-01T00:00:00Z",
        "a",
    )
    _write_task_split(
        holdout_dir,
        "holdout",
        ["pr-9001", "pr-9002", "pr-9003", "pr-9004"],
        "2026-12-25T00:00:00Z",
        "b",
    )

    with pytest.raises(SplitMismatchRunFatal, match="non-train"):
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
            return _make_outcome(
                task.task_id, setup.name, setup.config_digest, setup.model, True, cost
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

    exec2 = FakeExecutor()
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

    winning_cfg = SetupConfig.from_dict(
        json.loads((state_dir / "incumbent.json").read_text(encoding="utf-8"))
    )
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


def test_pause_resume_spend_cap_baseline_only_and_reactions(tmp_path: Path) -> None:
    train_dir = tmp_path / "train_tasks"
    _write_task_split(
        train_dir,
        "train",
        [f"pr-{2000 + i}" for i in range(6)],
        "2026-12-01T00:00:00Z",
        "a",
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
            return _make_outcome(
                task.task_id,
                setup.name,
                setup.config_digest,
                setup.model,
                True,
                Decimal("0.75"),
                account_name="acct-1",
            )

    exec_paused = CountingExecutor()
    paused_res = run_nightly_session(
        REPO_ROOT, train_dir, state_dir, exec_paused, pairs_per_verdict=4, min_pairs=4
    )
    assert paused_res["paused"] is True
    assert paused_res["verdicts_completed"] == 0
    assert exec_paused.calls == 0

    paused_baseline = run_baseline_only(
        REPO_ROOT, train_dir, state_dir, exec_paused, pairs_per_verdict=2
    )
    assert paused_baseline["paused"] is True
    assert paused_baseline["tasks_evaluated"] == 0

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

    baseline_state = tmp_path / "baseline-state"
    baseline_res = run_baseline_only(
        REPO_ROOT,
        train_dir,
        baseline_state,
        CountingExecutor(),
        pairs_per_verdict=2,
        max_spend_per_account_usd=Decimal("5.00"),
    )
    assert baseline_res["tasks_evaluated"] == 2
    assert baseline_res["passes"] == 2
    assert baseline_res["paused"] is False

    inv = discover_inventory(REPO_ROOT)
    incumbent = current_default_setup(REPO_ROOT)
    reaction = record_reaction(
        state_dir, note="Drop noisy hook first", all_drop_hooks=(inv["hooks"][0],)
    )
    loaded = load_reactions(state_dir)
    assert len(loaded) == 1
    assert loaded[0] == ReactionHypothesis.from_dict(reaction.to_dict())

    proposals = generate_search_proposals(incumbent, all_reactions=loaded)
    assert proposals[0].phase == "reaction-hypothesis"
    assert proposals[0].hypothesis == "Drop noisy hook first"
    assert inv["hooks"][0] not in proposals[0].setup.enabled_hooks

    cli_state = tmp_path / "cli-state"
    assert (
        nightly_main(
            ["--state-dir", str(cli_state), "--pause", "--reaction-note", "cli pause"]
        )
        == 0
    )
    assert read_pause_state(cli_state)["reason"] == "cli pause"
    assert nightly_main(["--state-dir", str(cli_state), "--status"]) == 0
    assert nightly_main(["--state-dir", str(cli_state), "--resume"]) == 0
    assert read_pause_state(cli_state) is None
    assert (
        nightly_main(
            [
                "--state-dir",
                str(cli_state),
                "--add-reaction",
                "--reaction-note",
                "try dropping rule",
                "--drop-rule",
                inv["rules"][0],
            ]
        )
        == 0
    )
    assert len(load_reactions(cli_state)) == 1
    assert issubclass(BudgetCapReachedError, QuotaExhaustedError)


def test_nightly_loop_regenerates_proposals_after_keep_verdict(tmp_path: Path) -> None:
    train_dir = tmp_path / "train_tasks"
    _write_task_split(
        train_dir,
        "train",
        [f"pr-{3000 + i}" for i in range(6)],
        "2026-12-01T00:00:00Z",
        "a",
    )

    class CheaperBareThenSonnetExecutor:
        def run_task(self, task: TaskSpec, setup: SetupConfig) -> TrialOutcome:
            costs = {
                "current-default": Decimal("1.00"),
                "bare-install": Decimal("0.20"),
            }
            cost = costs.get(
                setup.name,
                Decimal("0.05") if setup.model == "sonnet" else Decimal("0.50"),
            )
            return _make_outcome(
                task.task_id, setup.name, setup.config_digest, setup.model, True, cost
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
    winning = SetupConfig.from_dict(
        json.loads((state_dir / "incumbent.json").read_text(encoding="utf-8"))
    )
    assert winning.model == "sonnet"
    assert winning.mcp_servers == "none"
    assert len(winning.enabled_hooks) == 0


def test_paired_comparison_does_not_checkpoint_trial_execution_error(
    tmp_path: Path,
) -> None:
    spec = TaskSpec(
        "pr-101",
        101,
        "2026-12-01T00:00:00Z",
        "train",
        "a" * 40,
        "fix",
        "pytest",
        ("x.py",),
    )

    class FailingExecutor:
        def run_task(self, task: TaskSpec, setup: SetupConfig) -> TrialOutcome:
            raise TrialExecutionError("broker config invalid")

    trials_path = tmp_path / "trials.jsonl"
    with pytest.raises(TrialExecutionError):
        run_paired_comparison(
            [spec],
            bare_install_setup(model="sonnet"),
            bare_install_setup(model="haiku"),
            FailingExecutor(),
            trials_path,
            min_pairs=1,
        )
    assert load_recorded_outcomes(trials_path) == {}


def test_cli_add_reaction_equals_syntax_and_defaults(tmp_path: Path) -> None:
    state_dir = tmp_path / "reaction-cli"
    assert (
        nightly_main(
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
        == 0
    )
    reactions = load_reactions(state_dir)
    assert len(reactions) == 1
    assert reactions[0].model == "sonnet"
    assert reactions[0].reasoning_effort == "medium"

    assert (
        nightly_main(
            [
                "--state-dir",
                str(state_dir),
                "--add-reaction",
                "--reaction-note",
                "no model override",
            ]
        )
        == 0
    )
    reactions = load_reactions(state_dir)
    assert len(reactions) == 2
    assert reactions[1].model is None
    assert reactions[1].reasoning_effort is None


def test_setup_host_bootstrap_and_certification_caching(
    tmp_path: Path, synthetic_repo: Path
) -> None:
    assert (
        check_prerequisites(
            should_require_claude_auth=False, should_require_docker=False
        )["ready"]
        is True
    )
    data_dir = tmp_path / "host-data"
    exit_code = setup_main(
        [
            "--repo-root",
            str(synthetic_repo),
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
    assert json.loads(
        (
            data_dir / "sealed-tasks" / "train_tasks" / "certified_manifest.json"
        ).read_text(encoding="utf-8")
    )["task_ids"] == ["pr-101"]
    assert json.loads(
        (
            data_dir / "sealed-tasks" / "holdout_vault" / "certified_manifest.json"
        ).read_text(encoding="utf-8")
    )["task_ids"] == ["pr-202"]

    second_pass = certify_split(
        synthetic_repo,
        data_dir / "sealed-tasks" / "train_tasks",
        data_dir / "sealed-tasks" / "grader_vault" / "train",
    )
    assert second_pass["checked_now"] == 0
    assert second_pass["cached_certified"] == 1


def test_all_text_subprocesses_specify_utf8_encoding() -> None:
    for each_py_file in NIGHTLY_ROOT.rglob("*.py"):
        tree = ast.parse(each_py_file.read_text(encoding="utf-8"))
        for each_node in ast.walk(tree):
            if not (
                isinstance(each_node, ast.Call)
                and isinstance(each_node.func, ast.Attribute)
                and each_node.func.attr == "run"
            ):
                continue
            kw = {
                each_kw.arg: each_kw.value
                for each_kw in each_node.keywords
                if each_kw.arg is not None
            }
            if isinstance(kw.get("text"), ast.Constant) and kw["text"].value is True:
                enc = kw.get("encoding")
                assert isinstance(enc, ast.Constant) and enc.value == "utf-8", (
                    f"{each_py_file.name}:{each_node.lineno} calls subprocess.run(text=True) without encoding='utf-8'"
                )


def test_e2e_setup_host_nightly_loop_and_holdout_runner_cli(tmp_path: Path) -> None:
    repo = _create_synthetic_repo(tmp_path)
    data_dir = tmp_path / "nightly-data"

    bootstrap_proc = _run_cli(
        "setup_host.py",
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
        ],
    )
    assert bootstrap_proc.returncode == 0, bootstrap_proc.stderr
    bootstrap_report = json.loads(bootstrap_proc.stdout)
    assert bootstrap_report["ready"] is True
    assert bootstrap_report["train_certification"]["total_certified"] == 1
    assert bootstrap_report["holdout_certification"]["total_certified"] == 1

    state_dir = data_dir / "nightly-state"
    pause_proc = _run_cli(
        "nightly_loop.py",
        [
            "--state-dir",
            str(state_dir),
            "--pause",
            "--reaction-note",
            "e2e pause check",
        ],
    )
    assert pause_proc.returncode == 0, pause_proc.stderr
    assert json.loads(pause_proc.stdout)["paused"] is True

    reaction_proc = _run_cli(
        "nightly_loop.py",
        [
            "--state-dir",
            str(state_dir),
            "--add-reaction",
            "--reaction-note",
            "drop verbose rule",
            "--drop-rule",
            "sample-rule.md",
            "--model",
            "sonnet",
            "--effort",
            "medium",
        ],
    )
    assert reaction_proc.returncode == 0, reaction_proc.stderr
    assert json.loads(reaction_proc.stdout)["model"] == "sonnet"

    status_proc = _run_cli(
        "nightly_loop.py", ["--state-dir", str(state_dir), "--status"]
    )
    assert status_proc.returncode == 0, status_proc.stderr
    status_payload = json.loads(status_proc.stdout)
    assert status_payload["paused"] is True
    assert status_payload["recorded_reactions"] == 1

    resume_proc = _run_cli(
        "nightly_loop.py", ["--state-dir", str(state_dir), "--resume"]
    )
    assert resume_proc.returncode == 0, resume_proc.stderr
    assert json.loads(resume_proc.stdout)["resumed"] is True

    fake_broker = tmp_path / "fake_cli_broker.py"
    fake_broker.write_text(
        "\n".join(
            [
                "import json, sys",
                "from pathlib import Path",
                "argv = sys.argv[1:]",
                "report_path = Path(argv[argv.index('--report') + 1])",
                "model = argv[argv.index('--model') + 1]",
                "Path('calc.py').write_text('def add(left, right):\\n    return left + right\\n\\ndef mul(left, right):\\n    return left * right\\n', encoding='utf-8')",
                "report_path.write_text(json.dumps({'status': 'served', 'final_decision': {'action': 'run', 'account': 'acct-e2e'}}), encoding='utf-8')",
                "tokens = 100 if 'haiku' in model else 1000",
                "sys.stdout.write(json.dumps({'type': 'assistant', 'message': {'id': 'm1', 'model': model, 'usage': {'input_tokens': tokens, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 0, 'output_tokens': tokens}}}) + '\\n')",
                "sys.stdout.write(json.dumps({'type': 'result', 'subtype': 'success'}) + '\\n')",
            ]
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )

    baseline_proc = _run_cli(
        "nightly_loop.py",
        [
            "--repo-root",
            str(repo),
            "--train-tasks-dir",
            str(data_dir / "sealed-tasks" / "train_tasks"),
            "--train-vault-dir",
            str(data_dir / "sealed-tasks" / "grader_vault" / "train"),
            "--state-dir",
            str(state_dir),
            "--baseline-only",
            "--pairs-per-verdict",
            "1",
            "--max-spend-per-account-usd",
            "5.00",
            "--account-broker",
            str(fake_broker),
        ],
    )
    assert baseline_proc.returncode == 0, baseline_proc.stderr
    baseline_report = json.loads(baseline_proc.stdout)
    assert baseline_report["tasks_evaluated"] == 1
    assert baseline_report["passes"] == 1
    assert baseline_report["paused"] is False

    candidate_path = tmp_path / "candidate.json"
    candidate_path.write_text(
        json.dumps(
            bare_install_setup(model="haiku", reasoning_effort="medium").to_dict(),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    holdout_out = tmp_path / "holdout-report"
    holdout_proc = _run_cli(
        "holdout_runner.py",
        [
            "--repo-root",
            str(repo),
            "--holdout-vault-dir",
            str(data_dir / "sealed-tasks" / "holdout_vault"),
            "--candidate-config",
            str(candidate_path),
            "--out-dir",
            str(holdout_out),
            "--account-broker",
            str(fake_broker),
        ],
    )
    assert holdout_proc.returncode == 0, holdout_proc.stderr
    holdout_report = json.loads(holdout_proc.stdout)
    assert holdout_report["holdout_tasks_evaluated"] == 1
    assert holdout_report["vs_current_default"]["goal_met"] is True
    assert (holdout_out / "holdout_report.json").is_file()
