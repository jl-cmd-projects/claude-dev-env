"""Hermetic clean-room workspace builder and container runner.

Prevents answer leakage by exporting only base_commit (no future git history,
no remotes, no tags) and running commands with --network=none in Docker.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from models import TaskSpec

STRIPPED_ENV_KEYS = (
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "NPM_TOKEN",
    "PIP_INDEX_URL",
    "PIP_EXTRA_INDEX_URL",
)


def materialize_clean_workspace(repo_root: Path, base_commit: str, dest_dir: Path) -> Path:
    """Export base_commit into dest_dir as a single-commit git repo with no remotes or future history."""
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.NamedTemporaryFile(suffix=".tar", delete=False) as tmp_tar:
        tar_path = Path(tmp_tar.name)
    try:
        subprocess.run(
            ["git", "archive", "--format=tar", f"--output={tar_path}", base_commit],
            cwd=repo_root,
            check=True,
            capture_output=True,
        )
        with tarfile.open(tar_path, "r") as archive:
            archive.extractall(dest_dir, filter="data")
    finally:
        tar_path.unlink(missing_ok=True)

    git_env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "sealed-task",
        "GIT_AUTHOR_EMAIL": "sealed@local",
        "GIT_COMMITTER_NAME": "sealed-task",
        "GIT_COMMITTER_EMAIL": "sealed@local",
    }
    subprocess.run(["git", "init", "-q"], cwd=dest_dir, check=True, env=git_env)
    subprocess.run(["git", "add", "-A"], cwd=dest_dir, check=True, env=git_env)
    subprocess.run(["git", "commit", "-q", "-m", "base"], cwd=dest_dir, check=True, env=git_env)
    return dest_dir


def extract_production_patch(workspace: Path, task: TaskSpec) -> str:
    """Extract a unified diff restricted strictly to task.production_paths."""
    if not task.production_paths:
        return ""
    existing_or_tracked = [p for p in task.production_paths]
    result = subprocess.run(
        ["git", "diff", "--binary", "HEAD", "--", *existing_or_tracked],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return ""
    return result.stdout


def build_offline_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Return an environment stripped of forge tokens and package registry URLs."""
    env = {k: v for k, v in os.environ.items() if k not in STRIPPED_ENV_KEYS}
    env["PIP_NO_INDEX"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["NPM_CONFIG_OFFLINE"] = "true"
    env["GIT_TERMINAL_PROMPT"] = "0"
    if extra:
        env.update(extra)
    return env


def run_in_docker_sandbox(
    image: str,
    workspace: Path,
    command: list[str],
    *,
    config_dir: Path | None = None,
    timeout_seconds: int = 300,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a command inside a --network=none Docker container with only workspace mounted."""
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
    if config_dir is not None:
        docker_cmd.extend(["-v", f"{config_dir.resolve()}:/claude-config:ro", "-e", "CLAUDE_CONFIG_DIR=/claude-config"])
    for key, value in (env or {}).items():
        docker_cmd.extend(["-e", f"{key}={value}"])
    docker_cmd.append(image)
    docker_cmd.extend(command)

    return subprocess.run(
        docker_cmd,
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        check=False,
    )
