"""Unit and CLI end-to-end tests for automatic holdout verification and draft PR publishing."""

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

from auto_publish import (
    _resolve_pr_publisher_cmd,
    apply_setup_removals,
    build_optimization_pr_body,
    build_optimization_pr_title,
    compute_setup_removals,
    maybe_publish_winner,
)
from models import SetupConfig, TaskSpec, TrialOutcome
from nightly_loop import run_nightly_session
from setup_config import current_default_setup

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


def _build_mini_cde_repo(repo_dir: Path) -> Path:
    repo_dir.mkdir(parents=True, exist_ok=True)
    _run_git(repo_dir, "init", "-q")
    pkg = repo_dir / "packages" / "claude-dev-env"
    (pkg / "hooks").mkdir(parents=True)
    (pkg / "rules").mkdir(parents=True)
    (pkg / ".agents" / "skills" / "keep-skill").mkdir(parents=True)
    (pkg / ".agents" / "skills" / "drop-skill").mkdir(parents=True)
    hooks_payload = {
        "description": "Mini hooks",
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash",
                    "hooks": [
                        {
                            "type": "command",
                            "command": "python ${CLAUDE_PLUGIN_ROOT}/hooks/keep_hook.py",
                        },
                        {
                            "type": "command",
                            "command": "python ${CLAUDE_PLUGIN_ROOT}/hooks/drop_hook.py",
                        },
                    ],
                }
            ]
        },
    }
    (pkg / "hooks" / "hooks.json").write_text(
        json.dumps(hooks_payload, indent=2) + "\n", encoding="utf-8"
    )
    (pkg / "rules" / "keep-rule.md").write_text("# Keep\n", encoding="utf-8")
    (pkg / "rules" / "drop-rule.md").write_text("# Drop\n", encoding="utf-8")
    (pkg / ".agents" / "skills" / "keep-skill" / "SKILL.md").write_text(
        "# Keep skill\n", encoding="utf-8"
    )
    (pkg / ".agents" / "skills" / "drop-skill" / "SKILL.md").write_text(
        "# Drop skill\n", encoding="utf-8"
    )
    _run_git(repo_dir, "add", "-A")
    _run_git(
        repo_dir,
        "commit",
        "-q",
        "-m",
        "chore: seed mini cde repo",
        date="2026-11-01T00:00:00Z",
    )
    return repo_dir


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


def test_compute_and_apply_setup_removals_preserves_plugin_root(tmp_path: Path) -> None:
    repo = _build_mini_cde_repo(tmp_path / "mini-cde")
    default_setup = current_default_setup(repo)
    winner = SetupConfig(
        name="trimmed-winner",
        model="sonnet",
        reasoning_effort="medium",
        built_in_tools=("Read", "Edit", "Bash"),
        mcp_servers="none",
        enabled_hooks=("PreToolUse:keep_hook.py",),
        enabled_rules=("keep-rule.md",),
        enabled_skills=("keep-skill",),
        enabled_plugins=(),
    )
    removals = compute_setup_removals(default_setup, winner)
    assert removals["removed_hooks"] == ["PreToolUse:drop_hook.py"]
    assert removals["removed_rules"] == ["drop-rule.md"]
    assert removals["removed_skills"] == ["drop-skill"]
    assert removals["model_change"] == {"from": "opus", "to": "sonnet"}
    assert removals["effort_change"] == {"from": "high", "to": "medium"}
    assert removals["mcp_change"] == {"from": "default", "to": "none"}
    assert removals["tools_change"] == {"from": None, "to": ["Read", "Edit", "Bash"]}

    changed = apply_setup_removals(
        repo, winner, removals, all_holdout_report={"holdout_tasks_evaluated": 2}
    )
    pkg = repo / "packages" / "claude-dev-env"
    hooks_after = json.loads((pkg / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    cmds = [
        each_hook["command"]
        for each_matchers in hooks_after["hooks"].values()
        for each_entry in each_matchers
        for each_hook in each_entry["hooks"]
    ]
    assert cmds == ["python ${CLAUDE_PLUGIN_ROOT}/hooks/keep_hook.py"]
    assert (pkg / "rules" / "keep-rule.md").is_file()
    assert not (pkg / "rules" / "drop-rule.md").exists()
    assert (pkg / ".agents" / "skills" / "keep-skill" / "SKILL.md").is_file()
    assert not (pkg / ".agents" / "skills" / "drop-skill").exists()
    winner_json = (
        repo
        / ".claude"
        / "hillclimb"
        / "nightly-training"
        / "winners"
        / f"{winner.config_digest}.json"
    )
    assert winner_json.is_file()
    assert (
        f".claude/hillclimb/nightly-training/winners/{winner.config_digest}.json"
        in changed
    )


def test_optimization_pr_title_and_body_pass_prose_and_template_checks() -> None:
    winner = SetupConfig(
        name="trimmed-winner",
        model="sonnet",
        reasoning_effort="medium",
        built_in_tools=None,
        mcp_servers="none",
        enabled_hooks=("PreToolUse:keep_hook.py",),
        enabled_rules=("keep-rule.md",),
        enabled_skills=("keep-skill",),
        enabled_plugins=(),
    )
    removals: dict[str, object] = {
        "removed_hooks": ["PreToolUse:drop_hook.py"],
        "removed_rules": ["drop-rule.md"],
        "removed_skills": ["drop-skill"],
        "removed_plugins": [],
        "model_change": {"from": "opus", "to": "sonnet"},
        "effort_change": None,
        "mcp_change": {"from": "default", "to": "none"},
        "tools_change": None,
    }
    holdout_report: dict[str, object] = {
        "holdout_tasks_evaluated": 12,
        "vs_current_default": {
            "goal_met": True,
            "gain_ratio": "2.45",
            "candidate_passes": 12,
            "baseline_passes": 12,
            "candidate_cost_usd": "1.20",
            "baseline_cost_usd": "2.94",
        },
    }
    title = build_optimization_pr_title(winner, holdout_report)
    body = build_optimization_pr_body(winner, removals, holdout_report)

    prose_script = (
        REPO_ROOT / "packages" / "claude-dev-env" / "scripts" / "reply_prose_check.py"
    )
    template_script = REPO_ROOT / "scripts" / "check_pr_description.py"
    for each_label, each_text in (("title", title), ("body", body)):
        prose_proc = subprocess.run(
            [sys.executable, str(prose_script)],
            input=each_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        assert prose_proc.returncode == 0, (
            f"{each_label} prose findings: {prose_proc.stdout}{prose_proc.stderr}"
        )

    template_proc = subprocess.run(
        [sys.executable, str(template_script)],
        input=body,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert template_proc.returncode == 0, template_proc.stderr


def test_default_pr_publisher_cmd_always_requests_draft(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _build_mini_cde_repo(tmp_path / "draft-repo")
    _run_git(
        repo,
        "remote",
        "add",
        "origin",
        "https://github.com/Echo-Visuals-Inc/agent-channels.git",
    )
    body_file = tmp_path / "body.md"
    body_file.write_text("body\n", encoding="utf-8")

    fake_home = tmp_path / "home-with-script"
    script_path = (
        fake_home
        / ".agents"
        / "skills"
        / "pr-lifecycle"
        / "scripts"
        / "pull_request.py"
    )
    script_path.parent.mkdir(parents=True)
    script_path.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))

    lifecycle_cmd = _resolve_pr_publisher_cmd(
        repo, "main", "chore/nightly-trim-abc", "Apply update", body_file, None
    )
    assert "create" in lifecycle_cmd
    assert "--draft" in lifecycle_cmd
    assert str(script_path) in lifecycle_cmd

    empty_home = tmp_path / "home-without-script"
    empty_home.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: empty_home))
    gh_cmd = _resolve_pr_publisher_cmd(
        repo, "main", "chore/nightly-trim-abc", "Apply update", body_file, None
    )
    assert gh_cmd[:4] == ["gh", "pr", "create", "--draft"]


def test_maybe_publish_winner_rejects_dry_runs_and_publishes_isolated_worktree(
    tmp_path: Path,
) -> None:
    bare_remote = tmp_path / "origin.git"
    bare_remote.mkdir()
    _run_git(bare_remote, "init", "--bare", "-q")

    repo = _build_mini_cde_repo(tmp_path / "work-repo")
    _run_git(repo, "remote", "add", "origin", str(bare_remote))
    _run_git(repo, "push", "-q", "-u", "origin", "HEAD:main")

    holdout_dir = tmp_path / "holdout_vault"
    _write_task_split(
        holdout_dir, "holdout", ["pr-901", "pr-902"], "2026-12-20T00:00:00Z", "b"
    )

    winner = SetupConfig(
        name="trimmed-winner",
        model="sonnet",
        reasoning_effort="medium",
        built_in_tools=None,
        mcp_servers="none",
        enabled_hooks=("PreToolUse:keep_hook.py",),
        enabled_rules=("keep-rule.md",),
        enabled_skills=("keep-skill",),
        enabled_plugins=(),
    )

    class RejectingExecutor:
        def run_task(self, task: TaskSpec, setup: SetupConfig) -> TrialOutcome:
            cost = (
                Decimal("1.00") if setup.name == "current-default" else Decimal("1.50")
            )
            return _make_outcome(
                task.task_id, setup.name, setup.config_digest, setup.model, True, cost
            )

    reject_state = tmp_path / "reject-state"
    rejected = maybe_publish_winner(
        repo, reject_state, winner, holdout_dir, RejectingExecutor()
    )
    assert rejected["published"] is False
    assert rejected["reason"] == "holdout_rejected"
    assert "holdout-rejected" in (reject_state / "decision.tsv").read_text(
        encoding="utf-8"
    )

    repeat_reject = maybe_publish_winner(
        repo, reject_state, winner, holdout_dir, RejectingExecutor()
    )
    assert repeat_reject["published"] is False
    assert repeat_reject["reason"] == "already_processed"

    class PassingExecutor:
        def run_task(self, task: TaskSpec, setup: SetupConfig) -> TrialOutcome:
            cost = (
                Decimal("1.00") if setup.name == "current-default" else Decimal("0.20")
            )
            return _make_outcome(
                task.task_id, setup.name, setup.config_digest, setup.model, True, cost
            )

    dry_state = tmp_path / "dry-state"
    dry_result = maybe_publish_winner(
        repo, dry_state, winner, holdout_dir, PassingExecutor(), is_dry_run=True
    )
    assert dry_result["published"] is False
    assert dry_result["dry_run"] is True
    assert Path(str(dry_result["draft_path"])).is_file()
    assert _run_git(repo, "status", "--porcelain").strip() == ""

    captured_file = tmp_path / "pr_args.json"
    fake_pr_script = tmp_path / "fake_pr_publisher.py"
    fake_pr_script.write_text(
        "\n".join(
            [
                "import json, sys",
                "from pathlib import Path",
                f"Path({str(captured_file)!r}).write_text(json.dumps(sys.argv[1:]), encoding='utf-8')",
                "print('https://github.com/example/repo/pull/42')",
            ]
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )

    live_state = tmp_path / "live-state"
    published = maybe_publish_winner(
        repo,
        live_state,
        winner,
        holdout_dir,
        PassingExecutor(),
        all_pr_publisher_cmd=[sys.executable, str(fake_pr_script)],
    )
    assert published["published"] is True
    assert published["pr_url"] == "https://github.com/example/repo/pull/42"
    assert published["branch"] == f"chore/nightly-trim-{winner.config_digest}"
    assert _run_git(repo, "status", "--porcelain").strip() == ""
    assert f"refs/heads/chore/nightly-trim-{winner.config_digest}" in _run_git(
        bare_remote, "show-ref"
    )
    assert "published-pr" in (live_state / "decision.tsv").read_text(encoding="utf-8")
    captured_args = json.loads(captured_file.read_text(encoding="utf-8"))
    assert "--head" in captured_args
    assert f"chore/nightly-trim-{winner.config_digest}" in captured_args


def test_nightly_session_wires_auto_publish_on_winner(tmp_path: Path) -> None:
    repo = _build_mini_cde_repo(tmp_path / "session-repo")
    train_dir = tmp_path / "train_tasks"
    holdout_dir = tmp_path / "holdout_vault"
    _write_task_split(
        train_dir,
        "train",
        [f"pr-{4000 + i}" for i in range(6)],
        "2026-12-01T00:00:00Z",
        "a",
    )
    _write_task_split(
        holdout_dir, "holdout", ["pr-4101", "pr-4102"], "2026-12-20T00:00:00Z", "b"
    )

    class BareWinsExecutor:
        def run_task(self, task: TaskSpec, setup: SetupConfig) -> TrialOutcome:
            cost = (
                Decimal("1.00") if setup.name == "current-default" else Decimal("0.20")
            )
            return _make_outcome(
                task.task_id, setup.name, setup.config_digest, setup.model, True, cost
            )

    state_dir = tmp_path / "session-state"
    summary = run_nightly_session(
        repo,
        train_dir,
        state_dir,
        BareWinsExecutor(),
        pairs_per_verdict=6,
        min_pairs=6,
        max_verdicts=1,
        max_spend_per_account_usd=None,
        is_auto_publish=True,
        holdout_vault_dir=holdout_dir,
        is_dry_run_publish=True,
    )
    assert "publish" in summary
    assert summary["publish"]["dry_run"] is True
    assert Path(str(summary["publish"]["draft_path"])).is_file()


def test_e2e_nightly_loop_cli_auto_publish_dry_run(tmp_path: Path) -> None:
    repo = _create_synthetic_repo(tmp_path)
    data_dir = tmp_path / "nightly-auto-data"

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

    fake_broker = tmp_path / "fake_auto_publish_broker.py"
    fake_broker.write_text(
        "\n".join(
            [
                "import json, sys",
                "from pathlib import Path",
                "argv = sys.argv[1:]",
                "report_path = Path(argv[argv.index('--report') + 1])",
                "model = argv[argv.index('--model') + 1]",
                "is_bare = '--strict-mcp-config' in argv",
                "Path('calc.py').write_text('def add(left, right):\\n    return left + right\\n\\ndef mul(left, right):\\n    return left * right\\n', encoding='utf-8')",
                "report_path.write_text(json.dumps({'status': 'served', 'final_decision': {'action': 'run', 'account': 'acct-e2e'}}), encoding='utf-8')",
                "tokens = 100 if is_bare else 1000",
                "sys.stdout.write(json.dumps({'type': 'assistant', 'message': {'id': 'm1', 'model': model, 'usage': {'input_tokens': tokens, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 0, 'output_tokens': tokens}}}) + '\\n')",
                "sys.stdout.write(json.dumps({'type': 'result', 'subtype': 'success'}) + '\\n')",
            ]
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )

    state_dir = data_dir / "nightly-state"
    nightly_proc = _run_cli(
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
            "--pairs-per-verdict",
            "1",
            "--min-pairs",
            "1",
            "--max-verdicts",
            "1",
            "--account-broker",
            str(fake_broker),
            "--auto-publish",
            "--holdout-vault-dir",
            str(data_dir / "sealed-tasks" / "holdout_vault"),
            "--publish-min-gain",
            "1.10",
            "--dry-run-publish",
        ],
    )
    assert nightly_proc.returncode == 0, nightly_proc.stderr
    summary = json.loads(nightly_proc.stdout)
    assert "publish" in summary
    assert summary["publish"]["dry_run"] is True
    draft_path = Path(str(summary["publish"]["draft_path"]))
    assert draft_path.is_file()
    assert "## What this does" in draft_path.read_text(encoding="utf-8")
