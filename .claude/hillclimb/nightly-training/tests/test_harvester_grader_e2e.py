"""Unit and CLI end-to-end tests for task harvester, sandbox, and grader."""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

NIGHTLY_ROOT = Path(__file__).resolve().parent.parent
if str(NIGHTLY_ROOT) not in sys.path:
    sys.path.insert(0, str(NIGHTLY_ROOT))

from grader import grade_patch, verify_task_oracle
from models import HiddenTestBundle, TaskSpec
from sandbox import (
    build_offline_env,
    extract_production_patch,
    materialize_clean_workspace,
)
from task_harvester import (
    harvest_tasks,
    is_production_code_path,
    is_test_path,
    sanitize_prompt,
)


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
            "test_calc.py": (
                "from calc import add, mul\n\n"
                "def test_add():\n    assert add(2, 3) == 5\n\n"
                "def test_mul():\n    assert mul(3, 4) == 12\n"
            ),
        },
        "fix(calc): support multiplication (#202)",
        "2026-12-20T00:00:00Z",
    )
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


def test_harvester_splits_train_and_holdout_and_oracle_certifies(
    tmp_path: Path, synthetic_repo: Path
) -> None:
    out_dir = tmp_path / "sealed"
    summary = harvest_tasks(synthetic_repo, out_dir, cutoff_date="2026-12-10T00:00:00Z")
    assert summary["train_count"] == 1
    assert summary["holdout_count"] == 1
    assert (out_dir / "train_tasks" / "pr-101" / "task.json").is_file()
    assert not (out_dir / "train_tasks" / "pr-202").exists()
    assert (out_dir / "holdout_vault" / "pr-202" / "task.json").is_file()

    train_spec = TaskSpec.from_dict(
        json.loads(
            (out_dir / "train_tasks" / "pr-101" / "task.json").read_text(
                encoding="utf-8"
            )
        )
    )
    assert "#101" not in train_spec.prompt
    oracle = verify_task_oracle(
        synthetic_repo, out_dir / "grader_vault" / "train", train_spec
    )
    assert oracle["certified"] is True
    assert oracle["fail_at_base"] is True
    assert oracle["pass_at_gold"] is True

    updated_hidden = HiddenTestBundle.from_dict(
        json.loads(
            (out_dir / "grader_vault" / "train" / "pr-101" / "hidden.json").read_text(
                encoding="utf-8"
            )
        )
    )
    assert updated_hidden.verified_fail_at_base is True
    assert updated_hidden.verified_pass_at_gold is True

    (out_dir / "grader_vault" / "train" / "pr-101" / "test.patch").write_text(
        "tampered\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="digest mismatch"):
        grade_patch(synthetic_repo, out_dir / "grader_vault" / "train", train_spec, "")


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
    assert json.loads(
        (out_dir / "train_tasks" / "manifest.json").read_text(encoding="utf-8")
    )["task_ids"] == ["pr-555"]
    assert json.loads(
        (out_dir / "holdout_vault" / "manifest.json").read_text(encoding="utf-8")
    )["task_ids"] == ["pr-556"]


def test_prompt_sanitization_and_path_classification() -> None:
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
    assert not is_production_code_path(".claude/hillclimb/nightly-training/foo.py")


def test_lf_patches_and_single_workspace_oracle(
    tmp_path: Path, synthetic_repo: Path
) -> None:
    out_dir = tmp_path / "sealed"
    harvest_tasks(synthetic_repo, out_dir, cutoff_date="2026-12-10T00:00:00Z")
    for each_vault, each_tid in (
        (out_dir / "grader_vault" / "train", "pr-101"),
        (out_dir / "holdout_vault", "pr-202"),
    ):
        assert b"\r\n" not in (each_vault / each_tid / "test.patch").read_bytes()
        assert b"\r\n" not in (each_vault / each_tid / "gold.patch").read_bytes()
    train_spec = TaskSpec.from_dict(
        json.loads(
            (out_dir / "train_tasks" / "pr-101" / "task.json").read_text(
                encoding="utf-8"
            )
        )
    )
    oracle = verify_task_oracle(
        synthetic_repo, out_dir / "grader_vault" / "train", train_spec
    )
    assert oracle["certified"] is True
    assert oracle["fail_at_base"] is True
    assert oracle["pass_at_gold"] is True


def test_clean_workspace_strips_history_and_extracts_commits_and_untracked_files(
    tmp_path: Path, synthetic_repo: Path, harvested_synthetic_vault: Path
) -> None:
    base_spec = TaskSpec.from_dict(
        json.loads(
            (
                harvested_synthetic_vault / "train_tasks" / "pr-101" / "task.json"
            ).read_text(encoding="utf-8")
        )
    )
    spec = TaskSpec(
        base_spec.task_id,
        base_spec.pr_number,
        base_spec.merged_at,
        base_spec.split,
        base_spec.base_commit,
        base_spec.prompt,
        base_spec.test_runner,
        ("calc.py", "helper.py"),
    )
    workspace = materialize_clean_workspace(
        synthetic_repo, spec.base_commit, tmp_path / "clean-commits"
    )
    assert _git(workspace, "rev-list", "--count", "HEAD").strip() == "1"
    assert _git(workspace, "remote").strip() == ""

    (workspace / "calc.py").write_text(
        "def add(a, b):\n    return a + b\n", encoding="utf-8"
    )
    _git(workspace, "add", "calc.py")
    _git(workspace, "commit", "-q", "-m", "agent commit")
    (workspace / "helper.py").write_text(
        "def double(x):\n    return x * 2\n", encoding="utf-8"
    )
    (workspace / "test_calc.py").write_text("assert False\n", encoding="utf-8")

    patch = extract_production_patch(workspace, spec)
    assert "calc.py" in patch
    assert "return a + b" in patch
    assert "helper.py" in patch
    assert "def double(x):" in patch
    assert "test_calc.py" not in patch

    verdict_pass = grade_patch(
        synthetic_repo,
        harvested_synthetic_vault / "grader_vault" / "train",
        base_spec,
        patch,
    )
    assert verdict_pass.passed is True
    verdict_fail = grade_patch(
        synthetic_repo,
        harvested_synthetic_vault / "grader_vault" / "train",
        base_spec,
        "",
    )
    assert verdict_fail.passed is False


def test_offline_env_strips_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GH_TOKEN", "secret-token")
    monkeypatch.setenv("GITHUB_TOKEN", "secret-gh")
    env = build_offline_env({"CUSTOM_VAR": "1"})
    assert "GH_TOKEN" not in env
    assert "GITHUB_TOKEN" not in env
    assert env["PIP_NO_INDEX"] == "1"
    assert env["CUSTOM_VAR"] == "1"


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


def test_cli_task_harvester_e2e(tmp_path: Path, synthetic_repo: Path) -> None:
    out_dir = tmp_path / "cli-sealed"
    proc = subprocess.run(
        [
            sys.executable,
            str(NIGHTLY_ROOT / "task_harvester.py"),
            "--repo-root",
            str(synthetic_repo),
            "--out-dir",
            str(out_dir),
            "--cutoff-date",
            "2026-12-10T00:00:00Z",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(proc.stdout)
    assert summary["train_count"] == 1
    assert summary["holdout_count"] == 1
    assert summary["total_count"] == 2
    assert (out_dir / "train_tasks" / "pr-101" / "task.json").is_file()
    assert (out_dir / "holdout_vault" / "pr-202" / "task.json").is_file()

    train_spec = TaskSpec.from_dict(
        json.loads(
            (out_dir / "train_tasks" / "pr-101" / "task.json").read_text(
                encoding="utf-8"
            )
        )
    )
    oracle = verify_task_oracle(
        synthetic_repo, out_dir / "grader_vault" / "train", train_spec
    )
    assert oracle["certified"] is True
