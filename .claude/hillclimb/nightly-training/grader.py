"""Separate grader that verifies patches against sealed hidden tests."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

from config.nightly_training_constants import (
    ALL_GIT_APPLY_CMD,
    ALL_GIT_APPLY_FALLBACK_CMD,
    DEFAULT_GRADE_TIMEOUT_SECONDS,
    GRADER_STDERR_TAIL_LIMIT,
    JSON_INDENT,
    PATCH_APPLY_ERROR_EXIT_CODE,
    TEST_PATCH_APPLY_ERROR_EXIT_CODE,
    TIMEOUT_EXIT_CODE,
)
from models import HiddenTestBundle, TaskSpec, sha256_text
from sandbox import (
    build_offline_env,
    materialize_clean_workspace,
    run_in_docker_sandbox,
)


@dataclass(frozen=True)
class GradeVerdict:
    """Structured outcome of grading one production patch against hidden tests."""

    task_id: str
    passed: bool
    exit_code: int
    failed_command: tuple[str, ...] | None
    stderr_tail: str
    reason: str


def _fail_verdict(
    task_id: str,
    exit_code: int,
    reason: str,
    stderr_tail: str,
    all_failed_command: tuple[str, ...] | None,
) -> GradeVerdict:
    return GradeVerdict(
        task_id=task_id,
        passed=False,
        exit_code=exit_code,
        failed_command=all_failed_command,
        stderr_tail=stderr_tail[-GRADER_STDERR_TAIL_LIMIT:],
        reason=reason,
    )


def load_hidden_bundle(
    vault_dir: Path, task_id: str
) -> tuple[HiddenTestBundle, str, str]:
    """Load and digest-verify a task's hidden test bundle from the separate vault.

    Args:
        vault_dir: Root directory containing per-task sealed vault folders.
        task_id: Task identifier whose hidden tests to load.

    Returns:
        Tuple of ``(HiddenTestBundle, test_patch_text, gold_patch_text)``.

    Raises:
        ValueError: When ``test.patch`` or ``gold.patch`` fails SHA-256 verification.
    """
    task_vault = vault_dir / task_id
    hidden = HiddenTestBundle.from_dict(
        json.loads((task_vault / "hidden.json").read_text(encoding="utf-8"))
    )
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
    apply_proc = subprocess.run(
        list(ALL_GIT_APPLY_CMD),
        cwd=workspace,
        input=patch_bytes,
        capture_output=True,
        text=False,
        check=False,
    )
    if apply_proc.returncode != 0:
        fallback = subprocess.run(
            list(ALL_GIT_APPLY_FALLBACK_CMD),
            cwd=workspace,
            input=patch_bytes,
            capture_output=True,
            text=False,
            check=False,
        )
        if fallback.returncode == 0:
            return True, ""
    stderr_text = (apply_proc.stderr or b"").decode("utf-8", errors="replace").strip()
    return apply_proc.returncode == 0, stderr_text


def _execute_one_command(
    workspace: Path,
    all_cmd: tuple[str, ...],
    all_env: dict[str, str],
    *,
    docker_image: str | None,
    timeout_seconds: int,
) -> subprocess.CompletedProcess[str]:
    if docker_image:
        return run_in_docker_sandbox(
            docker_image,
            workspace,
            list(all_cmd),
            timeout_seconds=timeout_seconds,
            all_env={"PYTHONPATH": "/workspace", "PYTHONDONTWRITEBYTECODE": "1"},
        )
    resolved = list(all_cmd)
    if resolved and resolved[0] == "python3":
        resolved[0] = sys.executable
    return subprocess.run(
        resolved,
        cwd=workspace,
        env=all_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_seconds,
        check=False,
    )


def _run_hidden_commands(
    workspace: Path,
    task: TaskSpec,
    hidden: HiddenTestBundle,
    *,
    docker_image: str | None = None,
    timeout_seconds: int = DEFAULT_GRADE_TIMEOUT_SECONDS,
) -> GradeVerdict:
    env = build_offline_env({"PYTHONPATH": str(workspace)})
    for each_cmd in hidden.test_commands:
        try:
            completed = _execute_one_command(
                workspace,
                each_cmd,
                env,
                docker_image=docker_image,
                timeout_seconds=timeout_seconds,
            )
        except subprocess.TimeoutExpired:
            return _fail_verdict(
                task.task_id,
                TIMEOUT_EXIT_CODE,
                f"hidden test command timed out after {timeout_seconds}s",
                "timed out",
                each_cmd,
            )
        if completed.returncode != 0:
            combined = (
                (completed.stdout or "") + "\n" + (completed.stderr or "")
            ).strip()
            return _fail_verdict(
                task.task_id,
                completed.returncode,
                "hidden tests failed",
                combined,
                each_cmd,
            )
    return GradeVerdict(task.task_id, True, 0, None, "", "all hidden tests passed")


def grade_patch(
    repo_root: Path,
    vault_dir: Path,
    task: TaskSpec,
    production_patch: str,
    *,
    docker_image: str | None = None,
    timeout_seconds: int = DEFAULT_GRADE_TIMEOUT_SECONDS,
) -> GradeVerdict:
    """Grade one production patch against the task's sealed hidden tests.

    Args:
        repo_root: Source git repository containing ``task.base_commit``.
        vault_dir: Separate grader vault holding hidden tests.
        task: Public TaskSpec being graded.
        production_patch: Unified diff of candidate production edits.
        docker_image: Optional offline Docker image tag for sandboxed execution.
        timeout_seconds: Per-command timeout in seconds.

    Returns:
        GradeVerdict recording pass/fail status and diagnostic details.
    """
    hidden, test_patch, _ = load_hidden_bundle(vault_dir, task.task_id)
    with tempfile.TemporaryDirectory(prefix=f"grade-{task.task_id}-") as staging_dir:
        workspace = Path(staging_dir) / "repo"
        materialize_clean_workspace(
            repo_root, task.base_commit, workspace, is_git_init=False
        )
        ok_prod, err_prod = _apply_patch(workspace, production_patch)
        if not ok_prod:
            return _fail_verdict(
                task.task_id,
                PATCH_APPLY_ERROR_EXIT_CODE,
                "production patch failed to apply",
                err_prod,
                None,
            )
        ok_test, err_test = _apply_patch(workspace, test_patch)
        if not ok_test:
            return _fail_verdict(
                task.task_id,
                TEST_PATCH_APPLY_ERROR_EXIT_CODE,
                "hidden test.patch failed to apply",
                err_test,
                None,
            )
        return _run_hidden_commands(
            workspace,
            task,
            hidden,
            docker_image=docker_image,
            timeout_seconds=timeout_seconds,
        )


def _grade_base_and_gold(
    workspace: Path,
    task: TaskSpec,
    hidden: HiddenTestBundle,
    test_patch: str,
    gold_patch: str,
    *,
    docker_image: str | None,
    timeout_seconds: int,
) -> tuple[GradeVerdict, GradeVerdict]:
    ok_test, err_test = _apply_patch(workspace, test_patch)
    if not ok_test:
        failed = _fail_verdict(
            task.task_id,
            TEST_PATCH_APPLY_ERROR_EXIT_CODE,
            "hidden test.patch failed to apply",
            err_test,
            None,
        )
        return failed, failed
    base_grade = _run_hidden_commands(
        workspace,
        task,
        hidden,
        docker_image=docker_image,
        timeout_seconds=timeout_seconds,
    )
    ok_gold, err_gold = _apply_patch(workspace, gold_patch)
    if not ok_gold:
        return base_grade, _fail_verdict(
            task.task_id,
            PATCH_APPLY_ERROR_EXIT_CODE,
            "production patch failed to apply",
            err_gold,
            None,
        )
    gold_grade = _run_hidden_commands(
        workspace,
        task,
        hidden,
        docker_image=docker_image,
        timeout_seconds=timeout_seconds,
    )
    return base_grade, gold_grade


def verify_task_oracle(
    repo_root: Path,
    vault_dir: Path,
    task: TaskSpec,
    *,
    docker_image: str | None = None,
    timeout_seconds: int = DEFAULT_GRADE_TIMEOUT_SECONDS,
) -> dict[str, object]:
    """Prove that hidden tests fail at base_commit and pass with gold.patch.

    Args:
        repo_root: Source git repository containing ``task.base_commit``.
        vault_dir: Separate grader vault directory for this split.
        task: Public TaskSpec to certify.
        docker_image: Optional offline Docker image tag.
        timeout_seconds: Per-command timeout in seconds.

    Returns:
        Dictionary recording certification flags and base/gold diagnostic reasons.
    """
    hidden, test_patch, gold_patch = load_hidden_bundle(vault_dir, task.task_id)
    with tempfile.TemporaryDirectory(prefix=f"oracle-{task.task_id}-") as staging_dir:
        workspace = Path(staging_dir) / "repo"
        materialize_clean_workspace(
            repo_root, task.base_commit, workspace, is_git_init=False
        )
        base_grade, gold_grade = _grade_base_and_gold(
            workspace,
            task,
            hidden,
            test_patch,
            gold_patch,
            docker_image=docker_image,
            timeout_seconds=timeout_seconds,
        )
    updated = replace(
        hidden,
        verified_fail_at_base=not base_grade.passed,
        verified_pass_at_gold=gold_grade.passed,
    )
    (vault_dir / task.task_id / "hidden.json").write_text(
        json.dumps(updated.to_dict(), indent=JSON_INDENT) + "\n", encoding="utf-8"
    )
    return {
        "task_id": task.task_id,
        "certified": (not base_grade.passed) and gold_grade.passed,
        "fail_at_base": not base_grade.passed,
        "pass_at_gold": gold_grade.passed,
        "base_reason": base_grade.reason,
        "gold_reason": gold_grade.reason,
    }
