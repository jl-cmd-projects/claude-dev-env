"""Harvest merged fix commits into sealed train and holdout tasks with hidden tests.

Usage:
    python task_harvester.py --repo-root <repo> --out-dir <dir> --cutoff-date 2026-12-15T00:00:00Z
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from models import HiddenTestBundle, SplitName, TaskSpec, TestRunnerKind, canonical_json, sha256_text

FIX_SUBJECT_RE = re.compile(r"\bfix\b", re.IGNORECASE)
PR_NUMBER_RE = re.compile(r"\(#(\d+)\)")
RELEASE_SUBJECT_RE = re.compile(r"^chore\(main\):\s*release\b", re.IGNORECASE)
SHA_RE = re.compile(r"\b[0-9a-f]{7,40}\b")
GITHUB_URL_RE = re.compile(r"https?://github\.com/\S+")
PR_REF_RE = re.compile(r"\s*\(#\d+\)|\b#\d+\b")

CODE_EXTENSIONS = frozenset({".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".sh"})
EXCLUDED_PREFIXES = (
    ".claude/hillclimb/",
    "skill-archive/",
    "hooks-archived/",
    "rules-archived/",
    "audit-rubrics-archived/",
)


def is_test_path(path: str) -> bool:
    """Return True when a repository path belongs to a test file."""
    posix = path.replace("\\", "/")
    name = posix.rsplit("/", 1)[-1]
    if name.startswith("test_") and name.endswith(".py"):
        return True
    if name.endswith("_test.py"):
        return True
    if ".test." in name or ".spec." in name:
        return True
    parts = posix.split("/")
    if "tests" in parts and Path(name).suffix in CODE_EXTENSIONS:
        return True
    return False


def is_production_code_path(path: str) -> bool:
    """Return True when a repository path is non-test source code."""
    posix = path.replace("\\", "/")
    if any(posix.startswith(prefix) for prefix in EXCLUDED_PREFIXES):
        return False
    if is_test_path(posix):
        return False
    return Path(posix).suffix in CODE_EXTENSIONS


def infer_test_commands(test_files: tuple[str, ...]) -> tuple[TestRunnerKind, tuple[tuple[str, ...], ...]]:
    """Derive deterministic test commands from the PR's changed test files."""
    py_tests = [p for p in test_files if p.endswith(".py")]
    js_tests = [p for p in test_files if p.endswith((".js", ".mjs", ".cjs", ".ts", ".tsx"))]
    commands: list[tuple[str, ...]] = []
    if py_tests:
        commands.append(("python3", "-m", "pytest", "-q", "-p", "no:cacheprovider", *py_tests))
    if js_tests:
        commands.append(("node", "--test", *js_tests))
    if py_tests and js_tests:
        runner: TestRunnerKind = "mixed"
    elif py_tests:
        runner = "pytest"
    else:
        runner = "node"
    return runner, tuple(commands)


def sanitize_prompt(subject: str, body: str, production_paths: tuple[str, ...]) -> str:
    """Build a leak-free task prompt from a commit subject and body."""
    cleaned_subject = PR_REF_RE.sub("", subject).strip()
    cleaned_subject = re.sub(r"^fix(?:\([^)]*\))?:\s*", "", cleaned_subject, flags=re.IGNORECASE).strip()
    cleaned_subject = GITHUB_URL_RE.sub("", cleaned_subject)
    cleaned_subject = SHA_RE.sub("<commit>", cleaned_subject).strip()

    body_lines: list[str] = []
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.lower().startswith(("co-authored-by:", "signed-off-by:", "test:", "tests:")):
            continue
        if any(token in line for token in ("test_", "_test.py", ".test.", ".spec.", "```", "diff --git")):
            continue
        line = GITHUB_URL_RE.sub("", line)
        line = PR_REF_RE.sub("", line)
        line = SHA_RE.sub("<commit>", line).strip()
        if line:
            body_lines.append(line)
        if len(body_lines) >= 4:
            break

    top_dirs = sorted({p.split("/", 1)[0] if "/" in p else p for p in production_paths})
    area_hint = ", ".join(top_dirs)
    details = " ".join(body_lines)
    parts = [
        f"Fix the following defect in this repository: {cleaned_subject}.",
        f"Relevant repository area: {area_hint}.",
    ]
    if details and details.lower() != cleaned_subject.lower():
        parts.append(f"Context: {details}")
    parts.append(
        "Modify production code to resolve the defect. Do not modify or rely on test files from future commits. "
        "Run existing local tests to verify your fix before finishing."
    )
    return "\n\n".join(parts)


def _git(repo_root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return result.stdout or ""


def _git_optional_parent(repo_root: Path, commit: str) -> str | None:
    result = subprocess.run(
        ["git", "rev-parse", "--verify", f"{commit}^1"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        return None
    return (result.stdout or "").strip()


def _parse_utc_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _write_harvested_task(
    spec: TaskSpec,
    hidden: HiddenTestBundle,
    test_patch: str,
    gold_patch: str,
    *,
    task_dir: Path,
    vault_dir: Path,
) -> None:
    task_dir.mkdir(parents=True, exist_ok=True)
    vault_dir.mkdir(parents=True, exist_ok=True)
    (task_dir / "task.json").write_text(json.dumps(spec.to_dict(), indent=2) + "\n", encoding="utf-8", newline="\n")
    (vault_dir / "hidden.json").write_text(json.dumps(hidden.to_dict(), indent=2) + "\n", encoding="utf-8", newline="\n")
    (vault_dir / "test.patch").write_text(test_patch, encoding="utf-8", newline="\n")
    (vault_dir / "gold.patch").write_text(gold_patch, encoding="utf-8", newline="\n")


def harvest_tasks(
    repo_root: Path,
    out_dir: Path,
    cutoff_date: str,
    limit: int | None = None,
) -> dict[str, object]:
    """Harvest merged fix commits into separate train and sealed holdout directories."""
    cutoff_utc = _parse_utc_timestamp(cutoff_date)
    raw_log = _git(
        repo_root,
        "log",
        "--first-parent",
        "--format=%H\x1f%cI\x1f%s\x1f%b\x1e",
        "HEAD",
    )

    train_public_dir = out_dir / "train_tasks"
    train_vault_dir = out_dir / "grader_vault" / "train"
    holdout_vault_dir = out_dir / "holdout_vault"
    for directory in (train_public_dir, train_vault_dir, holdout_vault_dir):
        directory.mkdir(parents=True, exist_ok=True)

    train_specs: list[TaskSpec] = []
    holdout_specs: list[TaskSpec] = []
    seen_task_ids: set[str] = set()
    skipped = 0

    for entry in raw_log.split("\x1e"):
        entry = entry.strip("\r\n")
        if not entry:
            continue
        fields = entry.split("\x1f")
        if len(fields) < 4:
            continue
        fix_commit, merged_at, subject, body = fields[0].strip(), fields[1].strip(), fields[2].strip(), fields[3].strip()
        if RELEASE_SUBJECT_RE.search(subject):
            continue
        if not FIX_SUBJECT_RE.search(subject):
            continue
        pr_match = PR_NUMBER_RE.search(subject)
        if pr_match is None:
            continue
        pr_number = int(pr_match.group(1))
        task_id = f"pr-{pr_number}"
        if task_id in seen_task_ids:
            skipped += 1
            continue
        base_commit = _git_optional_parent(repo_root, fix_commit)
        if base_commit is None:
            skipped += 1
            continue

        changed = [
            line.strip()
            for line in _git(repo_root, "diff", "--name-only", base_commit, fix_commit).splitlines()
            if line.strip()
        ]
        test_files = tuple(sorted(p for p in changed if is_test_path(p)))
        prod_files = tuple(sorted(p for p in changed if is_production_code_path(p)))
        if not test_files or not prod_files:
            skipped += 1
            continue

        runner, test_commands = infer_test_commands(test_files)
        if not test_commands:
            skipped += 1
            continue

        test_patch = _git(repo_root, "diff", "--binary", base_commit, fix_commit, "--", *test_files)
        gold_patch = _git(repo_root, "diff", "--binary", base_commit, fix_commit, "--", *prod_files)
        if not test_patch.strip() or not gold_patch.strip():
            skipped += 1
            continue

        merged_utc = _parse_utc_timestamp(merged_at)
        split: SplitName = "holdout" if merged_utc >= cutoff_utc else "train"
        prompt = sanitize_prompt(subject, body, prod_files)

        spec = TaskSpec(
            task_id=task_id,
            pr_number=pr_number,
            merged_at=merged_at,
            split=split,
            base_commit=base_commit,
            prompt=prompt,
            test_runner=runner,
            production_paths=prod_files,
        )
        hidden = HiddenTestBundle(
            task_id=task_id,
            fix_commit=fix_commit,
            split=split,
            test_files=test_files,
            test_commands=test_commands,
            test_patch_sha256=sha256_text(test_patch),
            gold_patch_sha256=sha256_text(gold_patch),
            verified_fail_at_base=False,
            verified_pass_at_gold=False,
        )

        if split == "train":
            _write_harvested_task(
                spec,
                hidden,
                test_patch,
                gold_patch,
                task_dir=train_public_dir / task_id,
                vault_dir=train_vault_dir / task_id,
            )
            train_specs.append(spec)
        else:
            _write_harvested_task(
                spec,
                hidden,
                test_patch,
                gold_patch,
                task_dir=holdout_vault_dir / task_id,
                vault_dir=holdout_vault_dir / task_id,
            )
            holdout_specs.append(spec)
        seen_task_ids.add(task_id)

        if limit is not None and (len(train_specs) + len(holdout_specs)) >= limit:
            break

    train_manifest = {
        "cutoff_date": cutoff_date,
        "split": "train",
        "count": len(train_specs),
        "task_ids": [spec.task_id for spec in train_specs],
        "manifest_sha256": sha256_text(canonical_json([spec.to_dict() for spec in train_specs])),
    }
    holdout_manifest = {
        "cutoff_date": cutoff_date,
        "split": "holdout",
        "count": len(holdout_specs),
        "task_ids": [spec.task_id for spec in holdout_specs],
        "manifest_sha256": sha256_text(canonical_json([spec.to_dict() for spec in holdout_specs])),
    }
    (train_public_dir / "manifest.json").write_text(json.dumps(train_manifest, indent=2) + "\n", encoding="utf-8")
    (holdout_vault_dir / "manifest.json").write_text(json.dumps(holdout_manifest, indent=2) + "\n", encoding="utf-8")

    return {
        "cutoff_date": cutoff_date,
        "train_count": len(train_specs),
        "holdout_count": len(holdout_specs),
        "total_count": len(train_specs) + len(holdout_specs),
        "skipped": skipped,
        "train_manifest_sha256": train_manifest["manifest_sha256"],
        "holdout_manifest_sha256": holdout_manifest["manifest_sha256"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Harvest merged fix PRs into sealed train and holdout tasks.")
    parser.add_argument("--repo-root", type=Path, required=True, help="Path to git repository root.")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory for sealed task stores.")
    parser.add_argument(
        "--cutoff-date",
        required=True,
        help="ISO-8601 UTC timestamp separating train (< cutoff) from holdout (>= cutoff).",
    )
    parser.add_argument("--limit", type=int, default=None, help="Optional maximum number of tasks to harvest.")
    args = parser.parse_args(argv)

    summary = harvest_tasks(args.repo_root, args.out_dir, args.cutoff_date, limit=args.limit)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
