"""Separate grader that verifies patches against sealed hidden tests.

The agent container never sees the grader vault. The grader constructs a fresh
clean-room checkout at base_commit, applies the agent's production patch,
applies the sealed test.patch after digest verification, and runs the hidden
test commands.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from models import HiddenTestBundle, TaskSpec, sha256_text
from sandbox import build_offline_env, materialize_clean_workspace, run_in_docker_sandbox


@dataclass(frozen=True)
class GradeResult:
    """Structured outcome of grading one production patch against hidden tests."""

    task_id: str
    passed: bool
    exit_code: int
    failed_command: tuple[str, ...] | None
    stderr_tail: str
    reason: str


def load_hidden_bundle(vault_dir: Path, task_id: str) -> tuple[HiddenTestBundle, str, str]:
    """Load and digest-verify a task's hidden test bundle from the separate vault."""
    task_vault = vault_dir / task_id
    hidden = HiddenTestBundle.from_dict(json.loads((task_vault / "hidden.json").read_text(encoding="utf-8")))
    test_patch = (task_vault / "test.patch").read_text(encoding="utf-8")
    gold_patch = (task_vault / "gold.patch").read_text(encoding="utf-8")
    if sha256_text(test_patch) != hidden.test_patch_sha256:
        raise ValueError(f"test.patch digest mismatch for {task_id}")
    if sha256_text(gold_patch) != hidden.gold_patch_sha256:
        raise ValueError(f"gold.patch digest mismatch for {task_id}")
    return hidden, test_patch, gold_patch


def _apply_patch(workspace: Path, patch_text: str) -> tuple[bool, str]:
    if not patch_text.strip():
        return True, ""
    patch_bytes = patch_text.encode("utf-8")
    result = subprocess.run(
        ["git", "apply", "--whitespace=nowarn", "-"],
        cwd=workspace,
        input=patch_bytes,
        capture_output=True,
        text=False,
        check=False,
    )
    if result.returncode != 0:
        fallback = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", "--ignore-whitespace", "-"],
            cwd=workspace,
            input=patch_bytes,
            capture_output=True,
            text=False,
            check=False,
        )
        if fallback.returncode == 0:
            return True, ""
    stderr_text = (result.stderr or b"").decode("utf-8", errors="replace").strip()
    return result.returncode == 0, stderr_text


def _resolve_local_command(cmd: tuple[str, ...]) -> list[str]:
    resolved = list(cmd)
    if resolved and resolved[0] == "python3":
        resolved[0] = sys.executable
    return resolved


def _run_hidden_commands(
    workspace: Path,
    task: TaskSpec,
    hidden: HiddenTestBundle,
    *,
    docker_image: str | None = None,
    timeout_seconds: int = 120,
) -> GradeResult:
    env = build_offline_env({"PYTHONPATH": str(workspace)})
    for cmd in hidden.test_commands:
        try:
            if docker_image:
                completed = run_in_docker_sandbox(
                    docker_image,
                    workspace,
                    list(cmd),
                    timeout_seconds=timeout_seconds,
                    env={"PYTHONPATH": "/workspace", "PYTHONDONTWRITEBYTECODE": "1"},
                )
            else:
                completed = subprocess.run(
                    _resolve_local_command(cmd),
                    cwd=workspace,
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout_seconds,
                    check=False,
                )
        except subprocess.TimeoutExpired:
            return GradeResult(
                task_id=task.task_id,
                passed=False,
                exit_code=124,
                failed_command=cmd,
                stderr_tail="timed out",
                reason=f"hidden test command timed out after {timeout_seconds}s",
            )
        if completed.returncode != 0:
            combined = ((completed.stdout or "") + "\n" + (completed.stderr or "")).strip()
            return GradeResult(
                task_id=task.task_id,
                passed=False,
                exit_code=completed.returncode,
                failed_command=cmd,
                stderr_tail=combined[-500:],
                reason="hidden tests failed",
            )

    return GradeResult(
        task_id=task.task_id,
        passed=True,
        exit_code=0,
        failed_command=None,
        stderr_tail="",
        reason="all hidden tests passed",
    )


def grade_patch(
    repo_root: Path,
    vault_dir: Path,
    task: TaskSpec,
    production_patch: str,
    *,
    docker_image: str | None = None,
    timeout_seconds: int = 120,
) -> GradeResult:
    """Grade one production patch against the task's sealed hidden tests."""
    hidden, test_patch, _ = load_hidden_bundle(vault_dir, task.task_id)

    with tempfile.TemporaryDirectory(prefix=f"grade-{task.task_id}-") as tmp:
        workspace = Path(tmp) / "repo"
        materialize_clean_workspace(repo_root, task.base_commit, workspace, init_git=False)

        ok_prod, err_prod = _apply_patch(workspace, production_patch)
        if not ok_prod:
            return GradeResult(
                task_id=task.task_id,
                passed=False,
                exit_code=2,
                failed_command=None,
                stderr_tail=err_prod[-500:],
                reason="production patch failed to apply",
            )

        ok_test, err_test = _apply_patch(workspace, test_patch)
        if not ok_test:
            return GradeResult(
                task_id=task.task_id,
                passed=False,
                exit_code=3,
                failed_command=None,
                stderr_tail=err_test[-500:],
                reason="hidden test.patch failed to apply",
            )

        return _run_hidden_commands(
            workspace,
            task,
            hidden,
            docker_image=docker_image,
            timeout_seconds=timeout_seconds,
        )


def verify_task_oracle(
    repo_root: Path,
    vault_dir: Path,
    task: TaskSpec,
    *,
    docker_image: str | None = None,
    timeout_seconds: int = 120,
) -> dict[str, object]:
    """Prove that hidden tests fail at base_commit and pass with gold.patch."""
    hidden, test_patch, gold_patch = load_hidden_bundle(vault_dir, task.task_id)

    with tempfile.TemporaryDirectory(prefix=f"oracle-{task.task_id}-") as tmp:
        workspace = Path(tmp) / "repo"
        materialize_clean_workspace(repo_root, task.base_commit, workspace, init_git=False)

        ok_test, err_test = _apply_patch(workspace, test_patch)
        if not ok_test:
            base_grade = GradeResult(
                task_id=task.task_id,
                passed=False,
                exit_code=3,
                failed_command=None,
                stderr_tail=err_test[-500:],
                reason="hidden test.patch failed to apply",
            )
            gold_grade = base_grade
        else:
            base_grade = _run_hidden_commands(
                workspace,
                task,
                hidden,
                docker_image=docker_image,
                timeout_seconds=timeout_seconds,
            )
            ok_gold, err_gold = _apply_patch(workspace, gold_patch)
            if not ok_gold:
                gold_grade = GradeResult(
                    task_id=task.task_id,
                    passed=False,
                    exit_code=2,
                    failed_command=None,
                    stderr_tail=err_gold[-500:],
                    reason="production patch failed to apply",
                )
            else:
                gold_grade = _run_hidden_commands(
                    workspace,
                    task,
                    hidden,
                    docker_image=docker_image,
                    timeout_seconds=timeout_seconds,
                )

    certified = (not base_grade.passed) and gold_grade.passed

    updated = HiddenTestBundle(
        task_id=hidden.task_id,
        fix_commit=hidden.fix_commit,
        split=hidden.split,
        test_files=hidden.test_files,
        test_commands=hidden.test_commands,
        test_patch_sha256=hidden.test_patch_sha256,
        gold_patch_sha256=hidden.gold_patch_sha256,
        verified_fail_at_base=not base_grade.passed,
        verified_pass_at_gold=gold_grade.passed,
    )
    (vault_dir / task.task_id / "hidden.json").write_text(
        json.dumps(updated.to_dict(), indent=2) + "\n",
        encoding="utf-8",
    )
    return {
        "task_id": task.task_id,
        "certified": certified,
        "fail_at_base": not base_grade.passed,
        "pass_at_gold": gold_grade.passed,
        "base_reason": base_grade.reason,
        "gold_reason": gold_grade.reason,
    }
