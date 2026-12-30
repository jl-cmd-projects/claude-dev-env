"""Hermetic clean-room workspace builder and container runner.

Prevents answer leakage by exporting only base_commit (no future git history,
no remotes, no tags) and running commands with --network=none in Docker.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
from pathlib import Path

from config.nightly_training_constants import (
    ALL_GIT_ADD_ALL_CMD,
    ALL_GIT_COMMIT_BASE_CMD,
    ALL_GIT_INIT_CMD,
    ALL_GIT_ROOT_REV_CMD,
    ALL_STRIPPED_ENV_KEYS,
    DEFAULT_TRIAL_TIMEOUT_SECONDS,
    GIT_AUTHOR_EMAIL_ENV_KEY,
    GIT_AUTHOR_NAME_ENV_KEY,
    GIT_COMMITTER_EMAIL_ENV_KEY,
    GIT_COMMITTER_NAME_ENV_KEY,
    GIT_CONFIG_GLOBAL_ENV_KEY,
    GIT_CONFIG_NOSYSTEM_ENV_KEY,
    GIT_TERMINAL_PROMPT_ENV_KEY,
    NPM_CONFIG_OFFLINE_ENV_KEY,
    PIP_NO_INDEX_ENV_KEY,
    PYTEST_DISABLE_PLUGIN_AUTOLOAD_ENV_KEY,
    PYTHONDONTWRITEBYTECODE_ENV_KEY,
    TAR_DRAIN_CHUNK_BYTES,
)
from models import TaskSpec


def materialize_clean_workspace(
    repo_root: Path,
    base_commit: str,
    dest_dir: Path,
    *,
    is_git_init: bool = True,
) -> Path:
    """Export base_commit into dest_dir with no remotes or future history.

    Args:
        repo_root: Source git repository containing ``base_commit``.
        base_commit: Commit SHA to export via ``git archive``.
        dest_dir: Destination directory created fresh for the checkout.
        is_git_init: Whether to initialize a single-commit local git repository.

    Returns:
        Path to the materialized workspace directory.

    Raises:
        subprocess.CalledProcessError: When ``git archive`` or git setup fails.
    """
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    proc = subprocess.Popen(
        ["git", "archive", "--format=tar", base_commit],
        cwd=repo_root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert proc.stdout is not None
    try:
        with tarfile.open(fileobj=proc.stdout, mode="r|") as archive:
            archive.extractall(dest_dir, filter="data")
    finally:
        while proc.stdout.read(TAR_DRAIN_CHUNK_BYTES):
            pass
        proc.stdout.close()
        stderr_bytes = proc.stderr.read() if proc.stderr is not None else b""
        if proc.stderr is not None:
            proc.stderr.close()
        exit_code = proc.wait()
        if exit_code != 0:
            raise subprocess.CalledProcessError(
                exit_code,
                ["git", "archive", base_commit],
                stderr=stderr_bytes.decode("utf-8", errors="replace"),
            )

    if is_git_init:
        git_env = {
            **os.environ,
            GIT_AUTHOR_NAME_ENV_KEY: "sealed-task",
            GIT_AUTHOR_EMAIL_ENV_KEY: "sealed@local",
            GIT_COMMITTER_NAME_ENV_KEY: "sealed-task",
            GIT_COMMITTER_EMAIL_ENV_KEY: "sealed@local",
            GIT_CONFIG_NOSYSTEM_ENV_KEY: "1",
            GIT_CONFIG_GLOBAL_ENV_KEY: os.devnull,
        }
        subprocess.run(list(ALL_GIT_INIT_CMD), cwd=dest_dir, check=True, env=git_env)
        subprocess.run(list(ALL_GIT_ADD_ALL_CMD), cwd=dest_dir, check=True, env=git_env)
        subprocess.run(
            list(ALL_GIT_COMMIT_BASE_CMD), cwd=dest_dir, check=True, env=git_env
        )
    return dest_dir


def extract_production_patch(workspace: Path, task: TaskSpec) -> str:
    """Extract a unified diff from the root base commit restricted to task.production_paths.

    Args:
        workspace: Clean-room git workspace modified by the agent.
        task: TaskSpec naming allowed production paths.

    Returns:
        Unified git diff text, or an empty string when no diff applies.
    """
    if not task.production_paths:
        return ""
    root_res = subprocess.run(
        list(ALL_GIT_ROOT_REV_CMD),
        cwd=workspace,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    root_lines = [
        each_line.strip()
        for each_line in (root_res.stdout or "").splitlines()
        if each_line.strip()
    ]
    base_ref = root_lines[0] if root_res.returncode == 0 and root_lines else "HEAD"

    existing_paths = [
        each_path
        for each_path in task.production_paths
        if (workspace / each_path).exists()
    ]
    if existing_paths:
        subprocess.run(
            ["git", "add", "-N", "--", *existing_paths],
            cwd=workspace,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )

    diff_proc = subprocess.run(
        ["git", "diff", "--binary", base_ref, "--", *task.production_paths],
        cwd=workspace,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if diff_proc.returncode != 0:
        return ""
    return diff_proc.stdout or ""


def build_offline_env(all_extra: dict[str, str] | None = None) -> dict[str, str]:
    """Return an environment stripped of forge tokens and package registry URLs.

    Args:
        all_extra: Optional extra environment variables merged on top.

    Returns:
        Sanitized environment mapping for offline subprocess execution.
    """
    env = {
        env_key: env_val
        for env_key, env_val in os.environ.items()
        if env_key not in ALL_STRIPPED_ENV_KEYS
    }
    env[PIP_NO_INDEX_ENV_KEY] = "1"
    env[PYTHONDONTWRITEBYTECODE_ENV_KEY] = "1"
    env[PYTEST_DISABLE_PLUGIN_AUTOLOAD_ENV_KEY] = "1"
    env[NPM_CONFIG_OFFLINE_ENV_KEY] = "true"
    env[GIT_TERMINAL_PROMPT_ENV_KEY] = "0"
    if all_extra:
        env.update(all_extra)
    return env


def run_in_docker_sandbox(
    image: str,
    workspace: Path,
    all_command: list[str],
    *,
    timeout_seconds: int = DEFAULT_TRIAL_TIMEOUT_SECONDS,
    all_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a command inside a --network=none Docker container with only workspace mounted.

    Args:
        image: Docker image tag to run.
        workspace: Host directory bind-mounted to ``/workspace``.
        all_command: Command and arguments executed inside the container.
        timeout_seconds: Subprocess timeout in seconds.
        all_env: Optional environment variables passed via ``-e``.

    Returns:
        CompletedProcess containing captured stdout, stderr, and return code.
    """
    docker_cmd = [
        "docker",
        "run",
        "--rm",
        "--network=none",
        "--pids-limit=256",
        "--memory=4g",
        "-v",
        f"{workspace.resolve()}:/workspace",
        "-w",
        "/workspace",
    ]
    for each_key, each_env_val in (all_env or {}).items():
        docker_cmd.extend(["-e", f"{each_key}={each_env_val}"])
    docker_cmd.append(image)
    docker_cmd.extend(all_command)

    return subprocess.run(
        docker_cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_seconds,
        check=False,
    )
