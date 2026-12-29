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

from models import TaskSpec

STRIPPED_ENV_KEYS = (
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "NPM_TOKEN",
    "PIP_INDEX_URL",
    "PIP_EXTRA_INDEX_URL",
)


def materialize_clean_workspace(
    repo_root: Path,
    base_commit: str,
    dest_dir: Path,
    *,
    init_git: bool = True,
) -> Path:
    """Export base_commit into dest_dir with no remotes or future history."""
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
        while proc.stdout.read(65536):
            pass
        proc.stdout.close()
        stderr_bytes = proc.stderr.read() if proc.stderr is not None else b""
        if proc.stderr is not None:
            proc.stderr.close()
        rc = proc.wait()
        if rc != 0:
            raise subprocess.CalledProcessError(rc, ["git", "archive", base_commit], stderr=stderr_bytes.decode("utf-8", errors="replace"))

    if init_git:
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
    """Extract a unified diff from the root base commit restricted to task.production_paths."""
    if not task.production_paths:
        return ""
    root_res = subprocess.run(
        ["git", "rev-list", "--max-parents=0", "HEAD"],
        cwd=workspace,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    root_lines = [line.strip() for line in (root_res.stdout or "").splitlines() if line.strip()]
    base_ref = root_lines[0] if root_res.returncode == 0 and root_lines else "HEAD"

    existing_paths = [p for p in task.production_paths if (workspace / p).exists()]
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

    result = subprocess.run(
        ["git", "diff", "--binary", base_ref, "--", *task.production_paths],
        cwd=workspace,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        return ""
    return result.stdout or ""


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
    for key, value in (env or {}).items():
        docker_cmd.extend(["-e", f"{key}={value}"])
    docker_cmd.append(image)
    docker_cmd.extend(command)

    return subprocess.run(
        docker_cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_seconds,
        check=False,
    )
