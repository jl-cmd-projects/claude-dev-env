"""End-to-end CLI tests exercising user entry points for the nightly training loop."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

NIGHTLY_ROOT = Path(__file__).resolve().parent.parent
if str(NIGHTLY_ROOT) not in sys.path:
    sys.path.insert(0, str(NIGHTLY_ROOT))

from setup_config import bare_install_setup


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
        env["GIT_AUTHOR_DATE"] = date
        env["GIT_COMMITTER_DATE"] = date
    proc = subprocess.run(
        ["git", *all_git_args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return proc.stdout


def _create_synthetic_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "synthetic-repo"
    repo.mkdir()
    _run_git(repo, "init", "-q")
    (repo / "calc.py").write_text(
        "def add(left, right):\n    return left - right\n", encoding="utf-8"
    )
    (repo / "test_calc.py").write_text(
        "from calc import add\n\ndef test_smoke():\n    assert callable(add)\n",
        encoding="utf-8",
    )
    _run_git(repo, "add", "-A")
    _run_git(
        repo,
        "commit",
        "-q",
        "-m",
        "chore: initial commit",
        date="2026-11-01T00:00:00Z",
    )

    (repo / "calc.py").write_text(
        "def add(left, right):\n    return left + right\n", encoding="utf-8"
    )
    (repo / "test_calc.py").write_text(
        "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n",
        encoding="utf-8",
    )
    _run_git(repo, "add", "-A")
    _run_git(
        repo,
        "commit",
        "-q",
        "-m",
        "fix(calc): add instead of subtract (#101)",
        date="2026-12-01T00:00:00Z",
    )

    (repo / "calc.py").write_text(
        "def add(left, right):\n    return left + right\n\ndef mul(left, right):\n    return left * right\n",
        encoding="utf-8",
    )
    (repo / "test_calc.py").write_text(
        "from calc import add, mul\n\ndef test_add():\n    assert add(2, 3) == 5\n\ndef test_mul():\n    assert mul(3, 4) == 12\n",
        encoding="utf-8",
    )
    _run_git(repo, "add", "-A")
    _run_git(
        repo,
        "commit",
        "-q",
        "-m",
        "fix(calc): support multiplication (#202)",
        date="2026-12-20T00:00:00Z",
    )
    return repo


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


def test_e2e_setup_host_nightly_control_and_holdout_cli(tmp_path: Path) -> None:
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
        "nightly_loop.py",
        ["--state-dir", str(state_dir), "--status"],
    )
    assert status_proc.returncode == 0, status_proc.stderr
    status_payload = json.loads(status_proc.stdout)
    assert status_payload["paused"] is True
    assert status_payload["recorded_reactions"] == 1

    resume_proc = _run_cli(
        "nightly_loop.py",
        ["--state-dir", str(state_dir), "--resume"],
    )
    assert resume_proc.returncode == 0, resume_proc.stderr
    assert json.loads(resume_proc.stdout)["resumed"] is True

    candidate_cfg = bare_install_setup(model="haiku", reasoning_effort="medium")
    candidate_path = tmp_path / "candidate.json"
    candidate_path.write_text(
        json.dumps(candidate_cfg.to_dict(), indent=2) + "\n", encoding="utf-8"
    )

    fake_broker = tmp_path / "fake_holdout_broker.py"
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
