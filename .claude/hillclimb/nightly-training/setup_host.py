"""One-command host bootstrapper for the nightly setup training loop."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import shutil
import subprocess
import sys
from pathlib import Path

from config.nightly_training_constants import (
    CLAUDE_DIR_NAME,
    DEFAULT_CERTIFY_WORKERS,
    DEFAULT_GRADE_TIMEOUT_SECONDS,
    DOCKER_BUILD_FAILURE_EXIT_CODE,
    DOCKER_BUILD_TAIL_LIMIT,
    PREREQ_DETAIL_LIMIT,
    PREREQ_FAILURE_EXIT_CODE,
)
from grader import verify_task_oracle
from models import HiddenTestBundle, TaskSpec, canonical_json, sha256_text
from state import emit_json_stdout, write_json_atomic
from task_harvester import harvest_tasks


def _check_claude_auth(should_require_claude_auth: bool) -> dict[str, object]:
    claude_bin = shutil.which("claude")
    if not should_require_claude_auth:
        return {
            "ok": True,
            "logged_in": False,
            "path": claude_bin,
            "detail": "skipped",
        }
    is_logged_in, detail = False, "claude CLI not found on PATH"
    if claude_bin is not None:
        proc = subprocess.run(
            [claude_bin, "auth", "status"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        raw = (proc.stdout or "").strip() or (proc.stderr or "").strip()
        try:
            parsed = json.loads(raw)
            is_logged_in = bool(parsed.get("loggedIn"))
            detail = str(parsed.get("authMethod", "unknown"))
        except json.JSONDecodeError:
            detail = raw[:PREREQ_DETAIL_LIMIT]
    return {
        "ok": is_logged_in,
        "logged_in": is_logged_in,
        "path": claude_bin,
        "detail": detail,
    }


def _check_docker_daemon(should_require_docker: bool) -> dict[str, object]:
    docker_bin = shutil.which("docker")
    if not should_require_docker:
        return {
            "ok": True,
            "running": False,
            "path": docker_bin,
            "detail": "skipped",
        }
    is_docker_ok, detail = False, "docker CLI not found on PATH"
    if docker_bin is not None:
        proc = subprocess.run(
            [docker_bin, "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        is_docker_ok = proc.returncode == 0
        detail = ((proc.stdout or "").strip() or (proc.stderr or "").strip())[
            :PREREQ_DETAIL_LIMIT
        ]
    return {
        "ok": is_docker_ok,
        "running": is_docker_ok,
        "path": docker_bin,
        "detail": detail,
    }


def check_prerequisites(
    *, should_require_claude_auth: bool = True, should_require_docker: bool = True
) -> dict[str, object]:
    """Verify host tools and authentication state before running live nightly trials.

    Args:
        should_require_claude_auth: When True, fail readiness if ``claude auth status`` is signed out.
        should_require_docker: When True, fail readiness if Docker daemon is unavailable.

    Returns:
        Dictionary with ``ready`` boolean and per-check diagnostic payloads.
    """
    git_bin = shutil.which("git")
    py_bin = sys.executable
    checks: dict[str, dict[str, object]] = {
        "git": {"ok": git_bin is not None, "path": git_bin},
        "python": {"ok": bool(py_bin), "path": py_bin},
        "claude_auth": _check_claude_auth(should_require_claude_auth),
        "docker": _check_docker_daemon(should_require_docker),
    }
    return {
        "ready": all(bool(each["ok"]) for each in checks.values()),
        "checks": checks,
    }


def build_task_docker_image(
    repo_root: Path, image_tag: str = "cde-sealed-task:latest"
) -> tuple[bool, str]:
    """Build the offline hermetic Docker image from docker/Dockerfile.task.

    Args:
        repo_root: Repository root containing the nightly training Dockerfile.
        image_tag: Target Docker image tag.

    Returns:
        Tuple of ``(succeeded, combined_output_tail)``.
    """
    dockerfile = (
        repo_root
        / CLAUDE_DIR_NAME
        / "hillclimb"
        / "nightly-training"
        / "docker"
        / "Dockerfile.task"
    )
    proc = subprocess.run(
        [
            "docker",
            "build",
            "-t",
            image_tag,
            "-f",
            str(dockerfile),
            str(dockerfile.parent),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    tail = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[
        -DOCKER_BUILD_TAIL_LIMIT:
    ]
    return proc.returncode == 0, tail


def _collect_uncertified_specs(
    tasks_dir: Path, vault_dir: Path, all_task_ids: list[str]
) -> tuple[list[TaskSpec], list[str], int]:
    specs_to_check: list[TaskSpec] = []
    certified_ids: list[str] = []
    skipped_cached = 0
    for each_tid in all_task_ids:
        spec = TaskSpec.from_dict(
            json.loads((tasks_dir / each_tid / "task.json").read_text(encoding="utf-8"))
        )
        hidden_path = vault_dir / each_tid / "hidden.json"
        if hidden_path.is_file():
            hidden = HiddenTestBundle.from_dict(
                json.loads(hidden_path.read_text(encoding="utf-8"))
            )
            if hidden.verified_fail_at_base and hidden.verified_pass_at_gold:
                certified_ids.append(each_tid)
                skipped_cached += 1
                continue
        specs_to_check.append(spec)
    return specs_to_check, certified_ids, skipped_cached


def _certify_one(
    repo_root: Path,
    vault_dir: Path,
    spec: TaskSpec,
    docker_image: str | None,
    timeout_seconds: int,
) -> tuple[str, bool, bool]:
    try:
        outcome = verify_task_oracle(
            repo_root,
            vault_dir,
            spec,
            docker_image=docker_image,
            timeout_seconds=timeout_seconds,
        )
        return str(outcome["task_id"]), bool(outcome["certified"]), False
    except (OSError, ValueError, json.JSONDecodeError, subprocess.SubprocessError):
        return spec.task_id, False, True


def _run_oracle_pool(
    repo_root: Path,
    vault_dir: Path,
    all_specs: list[TaskSpec],
    *,
    docker_image: str | None,
    timeout_seconds: int,
    max_workers: int,
) -> tuple[list[str], list[str]]:
    newly_certified: list[str] = []
    failed_task_ids: list[str] = []
    if not all_specs:
        return newly_certified, failed_task_ids
    if max_workers <= 1 or len(all_specs) <= 1:
        outcomes = [
            _certify_one(repo_root, vault_dir, each_spec, docker_image, timeout_seconds)
            for each_spec in all_specs
        ]
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [
                pool.submit(
                    _certify_one,
                    repo_root,
                    vault_dir,
                    each_spec,
                    docker_image,
                    timeout_seconds,
                )
                for each_spec in all_specs
            ]
            outcomes = [
                each.result() for each in concurrent.futures.as_completed(futures)
            ]
    for each_tid, each_certified, each_failed in outcomes:
        if each_failed:
            failed_task_ids.append(each_tid)
        elif each_certified:
            newly_certified.append(each_tid)
    return newly_certified, failed_task_ids


def certify_split(
    repo_root: Path,
    tasks_dir: Path,
    vault_dir: Path,
    *,
    docker_image: str | None = None,
    timeout_seconds: int = DEFAULT_GRADE_TIMEOUT_SECONDS,
    max_workers: int = DEFAULT_CERTIFY_WORKERS,
    limit: int | None = None,
) -> dict[str, object]:
    """Certify tasks in a split (fail at base, pass at gold) and write a certified manifest.

    Args:
        repo_root: Source git repository root.
        tasks_dir: Public or vault directory containing ``manifest.json``.
        vault_dir: Vault directory containing hidden test bundles.
        docker_image: Optional offline Docker image tag.
        timeout_seconds: Per-command oracle timeout in seconds.
        max_workers: Parallel thread pool worker count.
        limit: Optional cap on candidate tasks checked.

    Returns:
        Summary dictionary of certified and failed task counts.
    """
    manifest = json.loads((tasks_dir / "manifest.json").read_text(encoding="utf-8"))
    split = str(manifest["split"])
    task_ids = list(manifest["task_ids"])[:limit]
    specs_to_check, certified_ids, skipped_cached = _collect_uncertified_specs(
        tasks_dir, vault_dir, task_ids
    )
    newly_certified, failed_task_ids = _run_oracle_pool(
        repo_root,
        vault_dir,
        specs_to_check,
        docker_image=docker_image,
        timeout_seconds=timeout_seconds,
        max_workers=max_workers,
    )
    certified_set = set(certified_ids) | set(newly_certified)
    failed_set = set(failed_task_ids)
    ordered_certified = [tid for tid in task_ids if tid in certified_set]
    ordered_failed = [tid for tid in task_ids if tid in failed_set]
    certified_manifest_path = tasks_dir / "certified_manifest.json"
    write_json_atomic(
        certified_manifest_path,
        {
            "cutoff_date": manifest.get("cutoff_date"),
            "split": split,
            "count": len(ordered_certified),
            "task_ids": ordered_certified,
            "manifest_sha256": sha256_text(canonical_json(ordered_certified)),
        },
    )
    return {
        "split": split,
        "checked_now": len(specs_to_check),
        "cached_certified": skipped_cached,
        "total_certified": len(ordered_certified),
        "total_candidates": len(task_ids),
        "failed_task_ids": ordered_failed,
        "certified_manifest": str(certified_manifest_path),
    }


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Bootstrap a host for the nightly setup training loop."
    )
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument(
        "--data-dir",
        type=Path,
        required=True,
        help="Directory outside ~/.claude for sealed tasks and state.",
    )
    parser.add_argument("--cutoff-date", default="2026-12-18T00:00:00Z")
    parser.add_argument("--docker-image", default="cde-sealed-task:latest")
    parser.add_argument("--skip-docker", action="store_true")
    parser.add_argument("--skip-auth-check", action="store_true")
    parser.add_argument("--certify-limit", type=int, default=None)
    parser.add_argument("--certify-workers", type=int, default=DEFAULT_CERTIFY_WORKERS)
    parser.add_argument(
        "--certify-timeout", type=int, default=DEFAULT_GRADE_TIMEOUT_SECONDS
    )
    return parser


def _execute_host_setup(
    parsed_args: argparse.Namespace,
) -> tuple[int, dict[str, object]]:
    prereqs = check_prerequisites(
        should_require_claude_auth=not parsed_args.skip_auth_check,
        should_require_docker=not parsed_args.skip_docker,
    )
    if not prereqs["ready"]:
        return PREREQ_FAILURE_EXIT_CODE, {"step": "prerequisites", **prereqs}
    image_for_cert: str | None = None
    if not parsed_args.skip_docker:
        is_ok, tail = build_task_docker_image(
            parsed_args.repo_root, image_tag=parsed_args.docker_image
        )
        if not is_ok:
            return DOCKER_BUILD_FAILURE_EXIT_CODE, {
                "step": "docker_build",
                "ok": False,
                "tail": tail,
            }
        image_for_cert = parsed_args.docker_image
    sealed_dir = parsed_args.data_dir / "sealed-tasks"
    harvest_summary = harvest_tasks(
        parsed_args.repo_root, sealed_dir, parsed_args.cutoff_date
    )
    train_cert = certify_split(
        parsed_args.repo_root,
        sealed_dir / "train_tasks",
        sealed_dir / "grader_vault" / "train",
        docker_image=image_for_cert,
        timeout_seconds=parsed_args.certify_timeout,
        max_workers=parsed_args.certify_workers,
        limit=parsed_args.certify_limit,
    )
    holdout_cert = certify_split(
        parsed_args.repo_root,
        sealed_dir / "holdout_vault",
        sealed_dir / "holdout_vault",
        docker_image=image_for_cert,
        timeout_seconds=parsed_args.certify_timeout,
        max_workers=parsed_args.certify_workers,
        limit=parsed_args.certify_limit,
    )
    return 0, {
        "ready": True,
        "docker_image": image_for_cert,
        "sealed_dir": str(sealed_dir),
        "state_dir": str(parsed_args.data_dir / "nightly-state"),
        "harvest": harvest_summary,
        "train_certification": train_cert,
        "holdout_certification": holdout_cert,
    }


def main(all_argv: list[str]) -> int:
    """CLI entry point to bootstrap, harvest, and certify sealed train and holdout splits.

    Args:
        all_argv: Command-line argument tokens excluding the program name.

    Returns:
        Zero on success, two on prerequisite failure, or three on Docker build failure.
    """
    exit_code, payload = _execute_host_setup(_build_arg_parser().parse_args(all_argv))
    emit_json_stdout(payload)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
