"""Harvest merged fix commits into sealed train and holdout tasks with hidden tests.

Usage:
    python task_harvester.py --repo-root <repo> --out-dir <dir> --cutoff-date 2026-12-15T00:00:00Z
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from config.nightly_training_constants import (
    ALL_CODE_EXTENSIONS,
    ALL_EXCLUDED_PREFIXES,
    ALL_JS_EXTENSIONS,
    COMMA_SPACE_SEPARATOR,
    DOUBLE_NEWLINE_SEPARATOR,
    FIX_PREFIX_RE,
    FIX_SUBJECT_RE,
    GITHUB_URL_RE,
    JSON_INDENT,
    MAX_PROMPT_BODY_LINES,
    MIN_LOG_ENTRY_FIELDS,
    PR_NUMBER_RE,
    PR_REF_RE,
    PYTHON_EXTENSION,
    RELEASE_SUBJECT_RE,
    SHA_RE,
    SPACE_SEPARATOR,
)
from models import (
    HiddenTestBundle,
    SplitName,
    TaskSpec,
    TestRunnerKind,
    canonical_json,
    sha256_text,
)
from state import emit_json_stdout


def is_test_path(path: str) -> bool:
    """Return True when a repository path belongs to a test file.

    Args:
        path: Repository-relative file path.

    Returns:
        True when the path matches Python or JS test file conventions.
    """
    posix = path.replace("\\", "/")
    name = posix.rsplit("/", 1)[-1]
    if name.startswith("test_") and name.endswith(PYTHON_EXTENSION):
        return True
    if name.endswith("_test.py"):
        return True
    if ".test." in name or ".spec." in name:
        return True
    parts = posix.split("/")
    if "tests" in parts and Path(name).suffix in ALL_CODE_EXTENSIONS:
        return True
    return False


def is_production_code_path(path: str) -> bool:
    """Return True when a repository path is non-test source code.

    Args:
        path: Repository-relative file path.

    Returns:
        True when the path is a source file outside archived and test locations.
    """
    posix = path.replace("\\", "/")
    if any(posix.startswith(each_prefix) for each_prefix in ALL_EXCLUDED_PREFIXES):
        return False
    if is_test_path(posix):
        return False
    return Path(posix).suffix in ALL_CODE_EXTENSIONS


def infer_test_commands(
    all_test_files: tuple[str, ...],
) -> tuple[TestRunnerKind, tuple[tuple[str, ...], ...]]:
    """Derive deterministic test commands from the PR's changed test files.

    Args:
        all_test_files: Sorted tuple of changed test file paths.

    Returns:
        Tuple of ``(runner_kind, command_tuples)``.
    """
    py_tests = [
        each_path for each_path in all_test_files if each_path.endswith(PYTHON_EXTENSION)
    ]
    js_tests = [
        each_path
        for each_path in all_test_files
        if each_path.endswith(ALL_JS_EXTENSIONS)
    ]
    commands: list[tuple[str, ...]] = []
    if py_tests:
        commands.append(
            ("python3", "-m", "pytest", "-q", "-p", "no:cacheprovider", *py_tests)
        )
    if js_tests:
        commands.append(("node", "--test", *js_tests))
    if py_tests and js_tests:
        runner: TestRunnerKind = "mixed"
    elif py_tests:
        runner = "pytest"
    else:
        runner = "node"
    return runner, tuple(commands)


def sanitize_prompt(
    subject: str, body: str, all_production_paths: tuple[str, ...]
) -> str:
    """Build a leak-free task prompt from a commit subject and body.

    Args:
        subject: Git commit subject line.
        body: Git commit message body.
        all_production_paths: Production file paths touched by the fix.

    Returns:
        Sanitized task prompt stripped of PR numbers, SHAs, URLs, and test names.
    """
    cleaned_subject = PR_REF_RE.sub("", subject).strip()
    cleaned_subject = FIX_PREFIX_RE.sub("", cleaned_subject).strip()
    cleaned_subject = GITHUB_URL_RE.sub("", cleaned_subject)
    cleaned_subject = SHA_RE.sub("<commit>", cleaned_subject).strip()

    body_lines: list[str] = []
    for each_raw_line in body.splitlines():
        line = each_raw_line.strip()
        if not line:
            continue
        if line.lower().startswith(
            ("co-authored-by:", "signed-off-by:", "test:", "tests:")
        ):
            continue
        if any(
            each_token in line
            for each_token in (
                "test_",
                "_test.py",
                ".test.",
                ".spec.",
                "```",
                "diff --git",
            )
        ):
            continue
        line = GITHUB_URL_RE.sub("", line)
        line = PR_REF_RE.sub("", line)
        line = SHA_RE.sub("<commit>", line).strip()
        if line:
            body_lines.append(line)
        if len(body_lines) >= MAX_PROMPT_BODY_LINES:
            break

    top_dirs = sorted(
        {
            each_path.split("/", 1)[0] if "/" in each_path else each_path
            for each_path in all_production_paths
        }
    )
    area_hint = COMMA_SPACE_SEPARATOR.join(top_dirs)
    details = SPACE_SEPARATOR.join(body_lines)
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
    return DOUBLE_NEWLINE_SEPARATOR.join(parts)


def _git(repo_root: Path, *all_git_args: str) -> str:
    git_proc = subprocess.run(
        ["git", *all_git_args],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return git_proc.stdout or ""


def _git_optional_parent(repo_root: Path, commit: str) -> str | None:
    git_proc = subprocess.run(
        ["git", "rev-parse", "--verify", f"{commit}^1"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if git_proc.returncode != 0:
        return None
    return (git_proc.stdout or "").strip()


def _parse_utc_timestamp(raw_timestamp: str) -> datetime:
    parsed = datetime.fromisoformat(raw_timestamp)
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
    (task_dir / "task.json").write_text(
        json.dumps(spec.to_dict(), indent=JSON_INDENT) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (vault_dir / "hidden.json").write_text(
        json.dumps(hidden.to_dict(), indent=JSON_INDENT) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (vault_dir / "test.patch").write_text(test_patch, encoding="utf-8", newline="\n")
    (vault_dir / "gold.patch").write_text(gold_patch, encoding="utf-8", newline="\n")


def _extract_commit_patches(
    repo_root: Path, base_commit: str, fix_commit: str
) -> tuple[tuple[str, ...], tuple[str, ...], TestRunnerKind, tuple[tuple[str, ...], ...], str, str] | None:
    changed = [
        each_line.strip()
        for each_line in _git(
            repo_root, "diff", "--name-only", base_commit, fix_commit
        ).splitlines()
        if each_line.strip()
    ]
    test_files = tuple(
        sorted(each_path for each_path in changed if is_test_path(each_path))
    )
    prod_files = tuple(
        sorted(each_path for each_path in changed if is_production_code_path(each_path))
    )
    if not test_files or not prod_files:
        return None
    runner, test_commands = infer_test_commands(test_files)
    if not test_commands:
        return None
    test_patch = _git(
        repo_root, "diff", "--binary", base_commit, fix_commit, "--", *test_files
    )
    gold_patch = _git(
        repo_root, "diff", "--binary", base_commit, fix_commit, "--", *prod_files
    )
    if not test_patch.strip() or not gold_patch.strip():
        return None
    return test_files, prod_files, runner, test_commands, test_patch, gold_patch


def _build_harvested_entry(
    repo_root: Path,
    raw_entry: str,
    cutoff_utc: datetime,
    all_seen_task_ids: set[str],
) -> tuple[TaskSpec, HiddenTestBundle, str, str] | None:
    fields = raw_entry.split("\x1f")
    if len(fields) < MIN_LOG_ENTRY_FIELDS:
        return None
    fix_commit, merged_at, subject, body = (
        fields[0].strip(),
        fields[1].strip(),
        fields[2].strip(),
        fields[3].strip(),
    )
    if RELEASE_SUBJECT_RE.search(subject) or not FIX_SUBJECT_RE.search(subject):
        return None
    pr_match = PR_NUMBER_RE.search(subject)
    if pr_match is None:
        return None
    pr_number = int(pr_match.group(1))
    task_id = f"pr-{pr_number}"
    if task_id in all_seen_task_ids:
        return None
    base_commit = _git_optional_parent(repo_root, fix_commit)
    if base_commit is None:
        return None
    extracted = _extract_commit_patches(repo_root, base_commit, fix_commit)
    if extracted is None:
        return None
    test_files, prod_files, runner, test_commands, test_patch, gold_patch = extracted
    split: SplitName = (
        "holdout" if _parse_utc_timestamp(merged_at) >= cutoff_utc else "train"
    )
    spec = TaskSpec(
        task_id=task_id,
        pr_number=pr_number,
        merged_at=merged_at,
        split=split,
        base_commit=base_commit,
        prompt=sanitize_prompt(subject, body, prod_files),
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
    return spec, hidden, test_patch, gold_patch


def _store_harvested_entry(
    spec: TaskSpec,
    hidden: HiddenTestBundle,
    test_patch: str,
    gold_patch: str,
    train_public_dir: Path,
    train_vault_dir: Path,
    holdout_vault_dir: Path,
    all_train_specs: list[TaskSpec],
    all_holdout_specs: list[TaskSpec],
) -> None:
    if spec.split == "train":
        _write_harvested_task(
            spec,
            hidden,
            test_patch,
            gold_patch,
            task_dir=train_public_dir / spec.task_id,
            vault_dir=train_vault_dir / spec.task_id,
        )
        all_train_specs.append(spec)
    else:
        _write_harvested_task(
            spec,
            hidden,
            test_patch,
            gold_patch,
            task_dir=holdout_vault_dir / spec.task_id,
            vault_dir=holdout_vault_dir / spec.task_id,
        )
        all_holdout_specs.append(spec)


def _write_split_manifest(
    target_dir: Path, cutoff_date: str, split: SplitName, all_specs: list[TaskSpec]
) -> dict[str, object]:
    manifest = {
        "cutoff_date": cutoff_date,
        "split": split,
        "count": len(all_specs),
        "task_ids": [each_spec.task_id for each_spec in all_specs],
        "manifest_sha256": sha256_text(
            canonical_json([each_spec.to_dict() for each_spec in all_specs])
        ),
    }
    (target_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=JSON_INDENT) + "\n", encoding="utf-8"
    )
    return manifest


def _collect_harvested_splits(
    repo_root: Path,
    raw_log: str,
    cutoff_utc: datetime,
    train_public_dir: Path,
    train_vault_dir: Path,
    holdout_vault_dir: Path,
    limit: int | None,
) -> tuple[list[TaskSpec], list[TaskSpec], int]:
    train_specs: list[TaskSpec] = []
    holdout_specs: list[TaskSpec] = []
    seen_task_ids: set[str] = set()
    skipped = 0
    for each_entry in raw_log.split("\x1e"):
        stripped = each_entry.strip("\r\n")
        if not stripped:
            continue
        harvested = _build_harvested_entry(repo_root, stripped, cutoff_utc, seen_task_ids)
        if harvested is None:
            skipped += 1
            continue
        spec, hidden, test_patch, gold_patch = harvested
        _store_harvested_entry(
            spec,
            hidden,
            test_patch,
            gold_patch,
            train_public_dir,
            train_vault_dir,
            holdout_vault_dir,
            train_specs,
            holdout_specs,
        )
        seen_task_ids.add(spec.task_id)
        if limit is not None and (len(train_specs) + len(holdout_specs)) >= limit:
            break
    return train_specs, holdout_specs, skipped


def harvest_tasks(
    repo_root: Path,
    out_dir: Path,
    cutoff_date: str,
    limit: int | None = None,
) -> dict[str, object]:
    """Harvest merged fix commits into separate train and sealed holdout directories.

    Args:
        repo_root: Source git repository root.
        out_dir: Root directory where ``train_tasks``, ``grader_vault``, and ``holdout_vault`` are written.
        cutoff_date: ISO-8601 UTC timestamp separating train (< cutoff) from holdout (>= cutoff).
        limit: Optional maximum total number of tasks to harvest.

    Returns:
        Summary dictionary with split counts, skipped count, and manifest SHA-256 digests.
    """
    cutoff_utc = _parse_utc_timestamp(cutoff_date)
    raw_log = _git(
        repo_root, "log", "--first-parent", "--format=%H\x1f%cI\x1f%s\x1f%b\x1e", "HEAD"
    )
    train_public_dir = out_dir / "train_tasks"
    train_vault_dir = out_dir / "grader_vault" / "train"
    holdout_vault_dir = out_dir / "holdout_vault"
    for each_directory in (train_public_dir, train_vault_dir, holdout_vault_dir):
        each_directory.mkdir(parents=True, exist_ok=True)

    train_specs, holdout_specs, skipped = _collect_harvested_splits(
        repo_root,
        raw_log,
        cutoff_utc,
        train_public_dir,
        train_vault_dir,
        holdout_vault_dir,
        limit,
    )
    train_manifest = _write_split_manifest(
        train_public_dir, cutoff_date, "train", train_specs
    )
    holdout_manifest = _write_split_manifest(
        holdout_vault_dir, cutoff_date, "holdout", holdout_specs
    )
    return {
        "cutoff_date": cutoff_date,
        "train_count": len(train_specs),
        "holdout_count": len(holdout_specs),
        "total_count": len(train_specs) + len(holdout_specs),
        "skipped": skipped,
        "train_manifest_sha256": train_manifest["manifest_sha256"],
        "holdout_manifest_sha256": holdout_manifest["manifest_sha256"],
    }


def _run_harvest_cli(parsed_args: argparse.Namespace) -> dict[str, object]:
    return harvest_tasks(
        parsed_args.repo_root,
        parsed_args.out_dir,
        parsed_args.cutoff_date,
        limit=parsed_args.limit,
    )


def main(all_argv: list[str]) -> int:
    """CLI entry point to harvest merged fix commits into sealed task vaults.

    Args:
        all_argv: Command-line argument tokens excluding the program name.

    Returns:
        Zero exit status after writing JSON summary to stdout.
    """
    parser = argparse.ArgumentParser(
        description="Harvest merged fix PRs into sealed train and holdout tasks."
    )
    parser.add_argument(
        "--repo-root", type=Path, required=True, help="Path to git repository root."
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        required=True,
        help="Output directory for sealed task stores.",
    )
    parser.add_argument(
        "--cutoff-date",
        required=True,
        help="ISO-8601 UTC timestamp separating train (< cutoff) from holdout (>= cutoff).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional maximum number of tasks to harvest.",
    )
    parsed_args = parser.parse_args(all_argv)
    summary = _run_harvest_cli(parsed_args)
    emit_json_stdout(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
