"""One-command host bootstrapper for the nightly setup training loop.

Checks prerequisites (git, claude sign-in, docker), builds the offline task
container image, harvests 300+ merged fix PRs into train and sealed holdout
vaults, and certifies harvested tasks in parallel (fail at base, pass at gold).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import shutil
import subprocess
import sys
from pathlib import Path

from grader import verify_task_oracle
from models import HiddenTestBundle, TaskSpec, canonical_json, sha256_text
from state import write_json_atomic
from task_harvester import harvest_tasks


def check_prerequisites(*, require_claude_auth: bool = True, require_docker: bool = True) -> dict[str, object]:
    """Verify host tools and authentication state before running live nightly trials."""
    checks: dict[str, dict[str, object]] = {}

    git_bin = shutil.which("git")
    checks["git"] = {"ok": git_bin is not None, "path": git_bin}

    py_bin = sys.executable
    checks["python"] = {"ok": bool(py_bin), "path": py_bin}

    claude_bin = shutil.which("claude")
    claude_logged_in = False
    claude_detail = "claude CLI not found on PATH"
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
            claude_logged_in = bool(parsed.get("loggedIn"))
            claude_detail = str(parsed.get("authMethod", "unknown"))
        except json.JSONDecodeError:
            claude_detail = raw[:200]
    checks["claude_auth"] = {
        "ok": (claude_logged_in or not require_claude_auth),
        "logged_in": claude_logged_in,
        "path": claude_bin,
        "detail": claude_detail,
    }

    docker_bin = shutil.which("docker")
    docker_ok = False
    docker_detail = "docker CLI not found on PATH"
    if docker_bin is not None:
        proc = subprocess.run(
            [docker_bin, "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        docker_ok = proc.returncode == 0
        docker_detail = ((proc.stdout or "").strip() or (proc.stderr or "").strip())[:200]
    checks["docker"] = {
        "ok": (docker_ok or not require_docker),
        "running": docker_ok,
        "path": docker_bin,
        "detail": docker_detail,
    }

    all_ok = all(bool(entry["ok"]) for entry in checks.values())
    return {"ready": all_ok, "checks": checks}


def build_task_docker_image(repo_root: Path, image_tag: str = "cde-sealed-task:latest") -> tuple[bool, str]:
    """Build the offline hermetic Docker image from docker/Dockerfile.task."""
    dockerfile = repo_root / ".claude" / "hillclimb" / "nightly-training" / "docker" / "Dockerfile.task"
    proc = subprocess.run(
        ["docker", "build", "-t", image_tag, "-f", str(dockerfile), str(dockerfile.parent)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    tail = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[-400:]
    return proc.returncode == 0, tail


def certify_split(
    repo_root: Path,
    tasks_dir: Path,
    vault_dir: Path,
    *,
    docker_image: str | None = None,
    timeout_seconds: int = 120,
    max_workers: int = 4,
    limit: int | None = None,
) -> dict[str, object]:
    """Certify tasks in a split (fail at base, pass at gold) and write a certified manifest."""
    manifest = json.loads((tasks_dir / "manifest.json").read_text(encoding="utf-8"))
    split = str(manifest["split"])
    task_ids = list(manifest["task_ids"])
    if limit is not None:
        task_ids = task_ids[:limit]

    specs_to_check: list[TaskSpec] = []
    certified_ids: list[str] = []
    failed_task_ids: list[str] = []
    skipped_cached = 0

    for tid in task_ids:
        spec = TaskSpec.from_dict(json.loads((tasks_dir / tid / "task.json").read_text(encoding="utf-8")))
        hidden_path = vault_dir / tid / "hidden.json"
        if hidden_path.is_file():
            hidden = HiddenTestBundle.from_dict(json.loads(hidden_path.read_text(encoding="utf-8")))
            if hidden.verified_fail_at_base and hidden.verified_pass_at_gold:
                certified_ids.append(tid)
                skipped_cached += 1
                continue
        specs_to_check.append(spec)

    if specs_to_check:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
            futures = {
                pool.submit(
                    verify_task_oracle,
                    repo_root,
                    vault_dir,
                    spec,
                    docker_image=docker_image,
                    timeout_seconds=timeout_seconds,
                ): spec.task_id
                for spec in specs_to_check
            }
            for future in concurrent.futures.as_completed(futures):
                tid = futures[future]
                try:
                    outcome = future.result()
                except Exception:
                    failed_task_ids.append(tid)
                    continue
                if outcome["certified"]:
                    certified_ids.append(str(outcome["task_id"]))

    ordered_certified = [tid for tid in task_ids if tid in set(certified_ids)]
    ordered_failed = [tid for tid in task_ids if tid in set(failed_task_ids)]
    certified_manifest = {
        "cutoff_date": manifest.get("cutoff_date"),
        "split": split,
        "count": len(ordered_certified),
        "task_ids": ordered_certified,
        "manifest_sha256": sha256_text(canonical_json(ordered_certified)),
    }
    certified_manifest_path = tasks_dir / "certified_manifest.json"
    write_json_atomic(certified_manifest_path, certified_manifest)

    return {
        "split": split,
        "checked_now": len(specs_to_check),
        "cached_certified": skipped_cached,
        "total_certified": len(ordered_certified),
        "total_candidates": len(task_ids),
        "failed_task_ids": ordered_failed,
        "certified_manifest": str(certified_manifest_path),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bootstrap a host for the nightly setup training loop.")
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, required=True, help="Directory outside ~/.claude for sealed tasks and state.")
    parser.add_argument("--cutoff-date", default="2026-12-18T00:00:00Z")
    parser.add_argument("--docker-image", default="cde-sealed-task:latest")
    parser.add_argument("--skip-docker", action="store_true")
    parser.add_argument("--skip-auth-check", action="store_true")
    parser.add_argument("--certify-limit", type=int, default=None, help="Optional cap on tasks to oracle-certify per split.")
    parser.add_argument("--certify-workers", type=int, default=4)
    parser.add_argument("--certify-timeout", type=int, default=120)
    args = parser.parse_args(argv)

    prereqs = check_prerequisites(
        require_claude_auth=not args.skip_auth_check,
        require_docker=not args.skip_docker,
    )
    if not prereqs["ready"]:
        print(json.dumps({"step": "prerequisites", **prereqs}, indent=2))
        return 2

    docker_built = False
    if not args.skip_docker:
        ok, tail = build_task_docker_image(args.repo_root, image_tag=args.docker_image)
        if not ok:
            print(json.dumps({"step": "docker_build", "ok": False, "tail": tail}, indent=2))
            return 3
        docker_built = True

    sealed_dir = args.data_dir / "sealed-tasks"
    harvest_summary = harvest_tasks(args.repo_root, sealed_dir, args.cutoff_date)

    image_for_cert = args.docker_image if docker_built else None
    train_cert = certify_split(
        args.repo_root,
        sealed_dir / "train_tasks",
        sealed_dir / "grader_vault" / "train",
        docker_image=image_for_cert,
        timeout_seconds=args.certify_timeout,
        max_workers=args.certify_workers,
        limit=args.certify_limit,
    )
    holdout_cert = certify_split(
        args.repo_root,
        sealed_dir / "holdout_vault",
        sealed_dir / "holdout_vault",
        docker_image=image_for_cert,
        timeout_seconds=args.certify_timeout,
        max_workers=args.certify_workers,
        limit=args.certify_limit,
    )

    report = {
        "ready": True,
        "docker_image": image_for_cert,
        "sealed_dir": str(sealed_dir),
        "state_dir": str(args.data_dir / "nightly-state"),
        "harvest": harvest_summary,
        "train_certification": train_cert,
        "holdout_certification": holdout_cert,
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
