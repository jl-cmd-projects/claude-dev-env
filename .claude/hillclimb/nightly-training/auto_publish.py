"""Automatic holdout verification and draft pull request publishing for winning setups."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from decimal import Decimal
from pathlib import Path

from config.nightly_training_constants import (
    AGENTS_DIR_NAME,
    ALL_GIT_ADD_ALL_CMD,
    ALL_GIT_ORIGIN_URL_CMD,
    ALL_GIT_PUSH_PREFIX,
    ALL_GIT_WORKTREE_ADD_PREFIX,
    ALL_GIT_WORKTREE_REMOVE_PREFIX,
    ALL_PR_LIFECYCLE_SCRIPT_PARTS,
    ALL_REMOVAL_LABELS,
    ALL_REMOVAL_NOUNS,
    ALL_SETTING_CHANGE_LABELS,
    ALL_SETTING_CHANGE_PHRASES,
    ALL_WINNERS_RELATIVE_PARTS,
    CHANGE_KEY_EFFORT,
    CHANGE_KEY_MCP,
    CHANGE_KEY_MODEL,
    CHANGE_KEY_TOOLS,
    COMMA_SPACE_SEPARATOR,
    DEFAULT_PR_BASE_BRANCH,
    DEFAULT_PUBLISH_MIN_GAIN,
    GAIN_DISPLAY_DECIMALS,
    GITHUB_REPO_SLUG_RE,
    HOLDOUT_PUBLISH_DIRNAME,
    HOLDOUT_REPORT_FILENAME,
    NEWLINE_SEPARATOR,
    PR_BRANCH_PREFIX,
    PR_DRAFT_FILENAME_PREFIX,
    PUBLISH_STATUS_ALREADY_PROCESSED,
    PUBLISH_STATUS_HOLDOUT_REJECTED,
    PUBLISH_STATUS_MATCHES_DEFAULT,
    PUBLISH_STATUS_PUBLISHED,
    PUBLISHED_DIGESTS_FILENAME,
    REMOVAL_KEY_HOOKS,
    REMOVAL_KEY_PLUGINS,
    REMOVAL_KEY_RULES,
    REMOVAL_KEY_SKILLS,
)
from executor import TaskExecutor
from holdout_runner import run_holdout_evaluation
from models import SetupConfig
from setup_config import current_default_setup, filter_hooks_json
from state import append_decision_row, write_json_atomic


def compute_setup_removals(
    default_setup: SetupConfig, winner_setup: SetupConfig
) -> dict[str, object]:
    """Compute structured component removals and configuration diffs against default_setup.

    Args:
        default_setup: Baseline ``current-default`` SetupConfig.
        winner_setup: Winning candidate SetupConfig to diff against baseline.

    Returns:
        Dictionary of removed hooks, rules, skills, plugins, and setting changes.
    """
    winner_hooks = set(winner_setup.enabled_hooks)
    winner_rules = set(winner_setup.enabled_rules)
    winner_skills = set(winner_setup.enabled_skills)
    winner_plugins = set(winner_setup.enabled_plugins)
    return {
        REMOVAL_KEY_HOOKS: sorted(
            each for each in default_setup.enabled_hooks if each not in winner_hooks
        ),
        REMOVAL_KEY_RULES: sorted(
            each for each in default_setup.enabled_rules if each not in winner_rules
        ),
        REMOVAL_KEY_SKILLS: sorted(
            each for each in default_setup.enabled_skills if each not in winner_skills
        ),
        REMOVAL_KEY_PLUGINS: sorted(
            each for each in default_setup.enabled_plugins if each not in winner_plugins
        ),
        CHANGE_KEY_MODEL: (
            {"from": default_setup.model, "to": winner_setup.model}
            if default_setup.model != winner_setup.model
            else None
        ),
        CHANGE_KEY_EFFORT: (
            {
                "from": default_setup.reasoning_effort,
                "to": winner_setup.reasoning_effort,
            }
            if default_setup.reasoning_effort != winner_setup.reasoning_effort
            else None
        ),
        CHANGE_KEY_MCP: (
            {"from": default_setup.mcp_servers, "to": winner_setup.mcp_servers}
            if default_setup.mcp_servers != winner_setup.mcp_servers
            else None
        ),
        CHANGE_KEY_TOOLS: (
            {
                "from": list(default_setup.built_in_tools)
                if default_setup.built_in_tools is not None
                else None,
                "to": list(winner_setup.built_in_tools)
                if winner_setup.built_in_tools is not None
                else None,
            }
            if default_setup.built_in_tools != winner_setup.built_in_tools
            else None
        ),
    }


def apply_setup_removals(
    worktree_root: Path,
    winner_setup: SetupConfig,
    all_removals: dict[str, object],
    *,
    all_holdout_report: dict[str, object] | None = None,
    all_train_verdict: dict[str, object] | None = None,
) -> list[str]:
    """Apply proven component removals and write a winner artifact inside a worktree.

    Args:
        worktree_root: Isolated git worktree checkout root.
        winner_setup: Verified winning SetupConfig.
        all_removals: Removal mapping returned by ``compute_setup_removals``.
        all_holdout_report: Optional holdout verification report to record.
        all_train_verdict: Optional training verdict dictionary to record.

    Returns:
        Sorted list of repository-relative POSIX paths modified, removed, or created.
    """
    pkg_root = worktree_root / "packages" / "claude-dev-env"
    all_changed: list[str] = []

    hooks_path = pkg_root / "hooks" / "hooks.json"
    if list(all_removals.get(REMOVAL_KEY_HOOKS, ())) and hooks_path.is_file():
        hooks_spec = json.loads(hooks_path.read_text(encoding="utf-8"))
        filtered = filter_hooks_json(
            hooks_spec, set(winner_setup.enabled_hooks), plugin_root_replacement=None
        )
        write_json_atomic(hooks_path, filtered)
        all_changed.append(hooks_path.relative_to(worktree_root).as_posix())

    for each_rule in all_removals.get(REMOVAL_KEY_RULES, ()):
        rule_path = pkg_root / "rules" / str(each_rule)
        if rule_path.is_file():
            rule_path.unlink()
            all_changed.append(rule_path.relative_to(worktree_root).as_posix())

    for each_skill in all_removals.get(REMOVAL_KEY_SKILLS, ()):
        skill_dir = pkg_root / AGENTS_DIR_NAME / "skills" / str(each_skill)
        if skill_dir.is_dir():
            shutil.rmtree(skill_dir)
            all_changed.append(skill_dir.relative_to(worktree_root).as_posix())

    winner_record_path = worktree_root.joinpath(
        *ALL_WINNERS_RELATIVE_PARTS, f"{winner_setup.config_digest}.json"
    )
    write_json_atomic(
        winner_record_path,
        {
            "winner_setup": winner_setup.to_dict(),
            "removals": all_removals,
            "train_verdict": all_train_verdict,
            "holdout_report": all_holdout_report,
        },
    )
    all_changed.append(winner_record_path.relative_to(worktree_root).as_posix())
    return sorted(all_changed)


def _format_gain_text(all_holdout_report: dict[str, object]) -> str:
    vs_default = all_holdout_report.get("vs_current_default", {})
    raw_gain = (
        vs_default.get("gain_ratio", "1.00") if isinstance(vs_default, dict) else "1.00"
    )
    return f"{Decimal(str(raw_gain)):.{GAIN_DISPLAY_DECIMALS}f}"


def _format_removal_counts_plain(all_removals: dict[str, object]) -> str:
    parts: list[str] = []
    for each_key, each_singular, each_plural in ALL_REMOVAL_NOUNS:
        count = len(list(all_removals.get(each_key, ())))
        if count:
            parts.append(f"{count} {each_singular if count == 1 else each_plural}")
    for each_key, each_phrase in ALL_SETTING_CHANGE_PHRASES:
        if all_removals.get(each_key):
            parts.append(each_phrase)
    return COMMA_SPACE_SEPARATOR.join(parts) if parts else "recorded setup settings"


def build_optimization_pr_title(
    winner_setup: SetupConfig, all_holdout_report: dict[str, object]
) -> str:
    """Build a plain-language pull request title for a holdout-verified setup improvement.

    Args:
        winner_setup: Verified winning SetupConfig.
        all_holdout_report: Holdout evaluation report dictionary.

    Returns:
        Single-line plain-language pull request title.
    """
    gain_text = _format_gain_text(all_holdout_report)
    if winner_setup.config_digest:
        return f"Apply verified nightly setup update achieving {gain_text} times cost efficiency"
    return "Apply verified nightly setup update"


def _render_detail_changes(
    winner_setup: SetupConfig, all_removals: dict[str, object]
) -> list[str]:
    all_lines: list[str] = []
    for each_key, each_label in ALL_REMOVAL_LABELS:
        all_removed_names = list(all_removals.get(each_key, ()))
        if all_removed_names:
            formatted = COMMA_SPACE_SEPARATOR.join(
                f"`{each}`" for each in all_removed_names
            )
            all_lines.append(f"- {each_label}: {formatted}")
    for each_key, each_label in ALL_SETTING_CHANGE_LABELS:
        change = all_removals.get(each_key)
        if isinstance(change, dict):
            all_lines.append(
                f"- {each_label}: `{change.get('from')}` -> `{change.get('to')}`"
            )
    winner_rel = Path(
        *ALL_WINNERS_RELATIVE_PARTS, f"{winner_setup.config_digest}.json"
    ).as_posix()
    all_lines.append(
        f"- Winner record: `{winner_rel}` (`{winner_setup.name}`, digest `{winner_setup.config_digest}`)"
    )
    return all_lines


def _extract_holdout_summary(
    all_holdout_report: dict[str, object],
) -> tuple[int, object, object, object, object]:
    task_count = int(all_holdout_report.get("holdout_tasks_evaluated", 0))
    vs_default = all_holdout_report.get("vs_current_default", {})
    if not isinstance(vs_default, dict):
        return task_count, 0, 0, "0", "0"
    return (
        task_count,
        vs_default.get("candidate_passes", 0),
        vs_default.get("baseline_passes", 0),
        vs_default.get("candidate_cost_usd", "0"),
        vs_default.get("baseline_cost_usd", "0"),
    )


def _render_detail_fold(
    winner_setup: SetupConfig,
    all_removals: dict[str, object],
    all_holdout_report: dict[str, object],
    gain_text: str,
) -> list[str]:
    task_count, cand_passes, base_passes, cand_cost, base_cost = (
        _extract_holdout_summary(all_holdout_report)
    )
    detail_lines = NEWLINE_SEPARATOR.join(
        _render_detail_changes(winner_setup, all_removals)
    )
    return [
        "<details><summary>Full detail</summary>",
        "",
        "## What changed",
        "",
        detail_lines,
        "",
        "## Existing work",
        "",
        "Built on the nightly training loop and one-way sealed holdout evaluator under `.claude/hillclimb/nightly-training/`.",
        "",
        "## Proof in practice",
        "",
        f"- Holdout tasks evaluated: `{task_count}`",
        f"- Pass count: `{cand_passes}` candidate vs `{base_passes}` current default",
        f"- Plan cost in dollars: `${cand_cost}` candidate vs `${base_cost}` current default (`{gain_text}x` gain)",
        "",
        "## Risk",
        "",
        "Low risk. One-way holdout evaluation confirmed zero pass-rate drop on unseen fixes before opening this draft pull request.",
        "",
        "## How to revert",
        "",
        "Revert this merge commit to restore the previous hooks, rules, skills, and remove the winner record.",
        "",
        "</details>",
    ]


def build_optimization_pr_body(
    winner_setup: SetupConfig,
    all_removals: dict[str, object],
    all_holdout_report: dict[str, object],
) -> str:
    """Build a pull request body matching repository template markers and plain prose rules.

    Args:
        winner_setup: Verified winning SetupConfig.
        all_removals: Structured removal summary from ``compute_setup_removals``.
        all_holdout_report: One-way holdout evaluation report dictionary.

    Returns:
        Formatted markdown pull request body.
    """
    gain_text = _format_gain_text(all_holdout_report)
    summary_changes = _format_removal_counts_plain(all_removals)
    task_count = int(all_holdout_report.get("holdout_tasks_evaluated", 0))
    all_sections = [
        "## What this does",
        "",
        (
            f"This draft pull request applies a verified nightly training update adjusting {summary_changes}. "
            f"Sealed holdout verification across {task_count} unseen fixes achieved {gain_text} times "
            "cost efficiency while preserving pass rate."
        ),
        "",
        "```mermaid",
        "flowchart LR",
        "  A[Nightly Training Winner] --> B[Sealed Holdout Check]",
        "  B --> C[Isolated Worktree Patch]",
        "  C --> D[Automated Draft Pull Request]",
        "```",
        "",
        *_render_detail_fold(winner_setup, all_removals, all_holdout_report, gain_text),
        "",
        "## Request",
        "",
        "Please review the trimmed setup and merge once required checks pass.",
        "",
    ]
    return NEWLINE_SEPARATOR.join(all_sections)


def _load_published_records(published_path: Path) -> dict[str, dict[str, object]]:
    if not published_path.is_file():
        return {}
    raw = json.loads(published_path.read_text(encoding="utf-8"))
    return raw if isinstance(raw, dict) else {}


def _run_subprocess(
    all_cmd: Sequence[str], cwd: Path, *, is_checked: bool = True
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(all_cmd),
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=is_checked,
    )


def _detect_github_repo_slug(repo_root: Path) -> str | None:
    proc = _run_subprocess(ALL_GIT_ORIGIN_URL_CMD, repo_root, is_checked=False)
    if proc.returncode != 0:
        return None
    match = GITHUB_REPO_SLUG_RE.search(proc.stdout.strip())
    return match.group("slug") if match else None


def _resolve_pr_publisher_cmd(
    repo_root: Path,
    base_branch: str,
    branch_name: str,
    title: str,
    body_file: Path,
    all_pr_publisher_cmd: Sequence[str] | None,
) -> list[str]:
    common_flags = [
        "--base",
        base_branch,
        "--head",
        branch_name,
        "--title",
        title,
        "--body-file",
        str(body_file),
    ]
    if all_pr_publisher_cmd is not None:
        return [*all_pr_publisher_cmd, *common_flags]
    lifecycle_script = Path.home().joinpath(*ALL_PR_LIFECYCLE_SCRIPT_PARTS)
    repo_slug = _detect_github_repo_slug(repo_root)
    if lifecycle_script.is_file() and repo_slug:
        return [
            sys.executable,
            str(lifecycle_script),
            "create",
            "--draft",
            "--repo",
            repo_slug,
            *common_flags,
        ]
    return ["gh", "pr", "create", "--draft", *common_flags]


def _clear_readonly_and_retry(
    func: Callable[[str], object], path: str, _exc: BaseException
) -> None:
    os.chmod(path, stat.S_IWRITE)
    func(path)


def _publish_in_isolated_worktree(
    repo_root: Path,
    winner_setup: SetupConfig,
    all_removals: dict[str, object],
    all_holdout_report: dict[str, object],
    all_train_verdict: dict[str, object] | None,
    *,
    branch_name: str,
    base_branch: str,
    title: str,
    body_file: Path,
    all_pr_publisher_cmd: Sequence[str] | None,
) -> tuple[list[str], str]:
    tmp_parent = Path(
        tempfile.mkdtemp(prefix=f"nightly-publish-{winner_setup.config_digest}-")
    )
    worktree_path = tmp_parent / "worktree"
    try:
        _run_subprocess(
            [*ALL_GIT_WORKTREE_ADD_PREFIX, branch_name, str(worktree_path), "HEAD"],
            repo_root,
        )
        all_changed = apply_setup_removals(
            worktree_path,
            winner_setup,
            all_removals,
            all_holdout_report=all_holdout_report,
            all_train_verdict=all_train_verdict,
        )
        _run_subprocess(ALL_GIT_ADD_ALL_CMD, worktree_path)
        _run_subprocess(["git", "commit", "-q", "-m", title], worktree_path)
        _run_subprocess([*ALL_GIT_PUSH_PREFIX, branch_name], worktree_path)
        cmd = _resolve_pr_publisher_cmd(
            repo_root, base_branch, branch_name, title, body_file, all_pr_publisher_cmd
        )
        proc = _run_subprocess(cmd, worktree_path)
        lines = [each.strip() for each in proc.stdout.splitlines() if each.strip()]
        return all_changed, (lines[-1] if lines else "")
    finally:
        _run_subprocess(
            [*ALL_GIT_WORKTREE_REMOVE_PREFIX, str(worktree_path)],
            repo_root,
            is_checked=False,
        )
        if tmp_parent.exists():
            with contextlib.suppress(OSError):
                shutil.rmtree(tmp_parent, onexc=_clear_readonly_and_retry)


def _record_holdout_rejection(
    state_dir: Path,
    published_path: Path,
    all_records: dict[str, dict[str, object]],
    winner_setup: SetupConfig,
    all_holdout_report: dict[str, object],
    publish_min_gain: Decimal,
) -> dict[str, object]:
    digest = winner_setup.config_digest
    all_records[digest] = {
        "status": PUBLISH_STATUS_HOLDOUT_REJECTED,
        "setup_name": winner_setup.name,
        "holdout_report": all_holdout_report,
    }
    write_json_atomic(published_path, all_records)
    evidence_path = Path(
        HOLDOUT_PUBLISH_DIRNAME, digest, HOLDOUT_REPORT_FILENAME
    ).as_posix()
    append_decision_row(
        state_dir / "decision.tsv",
        "auto-publish",
        f"rejected {winner_setup.name} on holdout",
        f"holdout gain below {publish_min_gain}x or pass-rate drop",
        evidence_path,
        "holdout-rejected",
    )
    return {
        "published": False,
        "reason": PUBLISH_STATUS_HOLDOUT_REJECTED,
        "winner_digest": digest,
        "holdout_report": all_holdout_report,
    }


def _record_published_pr(
    state_dir: Path,
    published_path: Path,
    all_records: dict[str, dict[str, object]],
    winner_setup: SetupConfig,
    all_removals: dict[str, object],
    all_holdout_report: dict[str, object],
    *,
    branch_name: str,
    pr_url: str,
    title: str,
    all_changed: list[str],
) -> dict[str, object]:
    digest = winner_setup.config_digest
    all_records[digest] = {
        "status": PUBLISH_STATUS_PUBLISHED,
        "setup_name": winner_setup.name,
        "branch": branch_name,
        "pr_url": pr_url,
        "title": title,
        "changed_paths": all_changed,
    }
    write_json_atomic(published_path, all_records)
    append_decision_row(
        state_dir / "decision.tsv",
        "auto-publish",
        f"opened draft pull request for {winner_setup.name}",
        f"holdout verified at {_format_gain_text(all_holdout_report)}x gain",
        pr_url or branch_name,
        "published-pr",
    )
    return {
        "published": True,
        "winner_digest": digest,
        "branch": branch_name,
        "pr_url": pr_url,
        "title": title,
        "changed_paths": all_changed,
        "removals": all_removals,
        "holdout_report": all_holdout_report,
    }


def _publish_verified_winner(
    repo_root: Path,
    state_dir: Path,
    published_path: Path,
    all_records: dict[str, dict[str, object]],
    winner_setup: SetupConfig,
    all_removals: dict[str, object],
    all_holdout_report: dict[str, object],
    *,
    is_dry_run: bool,
    base_branch: str,
    all_pr_publisher_cmd: Sequence[str] | None,
    all_train_verdict: dict[str, object] | None,
) -> dict[str, object]:
    digest = winner_setup.config_digest
    title = build_optimization_pr_title(winner_setup, all_holdout_report)
    body = build_optimization_pr_body(winner_setup, all_removals, all_holdout_report)
    draft_path = state_dir / f"{PR_DRAFT_FILENAME_PREFIX}{digest}.md"
    if is_dry_run:
        draft_path.write_text(f"# {title}\n\n{body}", encoding="utf-8", newline="\n")
        return {
            "published": False,
            "dry_run": True,
            "winner_digest": digest,
            "title": title,
            "draft_path": str(draft_path),
            "removals": all_removals,
            "holdout_report": all_holdout_report,
        }
    draft_path.write_text(body, encoding="utf-8", newline="\n")
    branch_name = f"{PR_BRANCH_PREFIX}{digest}"
    all_changed, pr_url = _publish_in_isolated_worktree(
        repo_root,
        winner_setup,
        all_removals,
        all_holdout_report,
        all_train_verdict,
        branch_name=branch_name,
        base_branch=base_branch,
        title=title,
        body_file=draft_path,
        all_pr_publisher_cmd=all_pr_publisher_cmd,
    )
    return _record_published_pr(
        state_dir,
        published_path,
        all_records,
        winner_setup,
        all_removals,
        all_holdout_report,
        branch_name=branch_name,
        pr_url=pr_url,
        title=title,
        all_changed=all_changed,
    )


def _evaluate_and_publish(
    repo_root: Path,
    state_dir: Path,
    published_path: Path,
    all_records: dict[str, dict[str, object]],
    default_setup: SetupConfig,
    winner_setup: SetupConfig,
    holdout_vault_dir: Path,
    executor: TaskExecutor,
    *,
    publish_min_gain: Decimal,
    is_dry_run: bool,
    base_branch: str,
    all_pr_publisher_cmd: Sequence[str] | None,
    all_train_verdict: dict[str, object] | None,
) -> dict[str, object]:
    holdout_dir = state_dir / HOLDOUT_PUBLISH_DIRNAME / winner_setup.config_digest
    holdout_report = run_holdout_evaluation(
        repo_root,
        holdout_vault_dir,
        winner_setup,
        holdout_dir,
        executor,
        target_gain_ratio=publish_min_gain,
    )
    if not holdout_report["vs_current_default"]["goal_met"]:
        return _record_holdout_rejection(
            state_dir,
            published_path,
            all_records,
            winner_setup,
            holdout_report,
            publish_min_gain,
        )
    all_removals = compute_setup_removals(default_setup, winner_setup)
    return _publish_verified_winner(
        repo_root,
        state_dir,
        published_path,
        all_records,
        winner_setup,
        all_removals,
        holdout_report,
        is_dry_run=is_dry_run,
        base_branch=base_branch,
        all_pr_publisher_cmd=all_pr_publisher_cmd,
        all_train_verdict=all_train_verdict,
    )


def maybe_publish_winner(
    repo_root: Path,
    state_dir: Path,
    winner_setup: SetupConfig,
    holdout_vault_dir: Path,
    executor: TaskExecutor,
    *,
    publish_min_gain: Decimal = DEFAULT_PUBLISH_MIN_GAIN,
    is_dry_run: bool = False,
    all_pr_publisher_cmd: Sequence[str] | None = None,
    all_train_verdict: dict[str, object] | None = None,
    base_branch: str = DEFAULT_PR_BASE_BRANCH,
) -> dict[str, object]:
    """Verify a winning setup on sealed holdout tasks and publish a draft pull request when it passes.

    Args:
        repo_root: Source repository root.
        state_dir: Persistent nightly training state directory.
        winner_setup: Winning candidate SetupConfig from training.
        holdout_vault_dir: Separate sealed holdout vault directory.
        executor: TaskExecutor running holdout trials.
        publish_min_gain: Minimum holdout efficiency multiple required to publish.
        is_dry_run: When True, write the pull request draft locally without git or GitHub writes.
        all_pr_publisher_cmd: Optional command prefix overriding the default pull request publisher.
        all_train_verdict: Optional training verdict metadata stored in the winner record.
        base_branch: Target base branch for the pull request.

    Returns:
        Summary dictionary describing skip, rejection, dry-run, or published draft pull request.
    """
    state_dir.mkdir(parents=True, exist_ok=True)
    default_setup = current_default_setup(repo_root)
    digest = winner_setup.config_digest
    if digest == default_setup.config_digest:
        return {
            "published": False,
            "reason": PUBLISH_STATUS_MATCHES_DEFAULT,
            "winner_digest": digest,
        }
    published_path = state_dir / PUBLISHED_DIGESTS_FILENAME
    all_records = _load_published_records(published_path)
    if digest in all_records:
        return {
            "published": False,
            "reason": PUBLISH_STATUS_ALREADY_PROCESSED,
            "winner_digest": digest,
            "previous": all_records[digest],
        }
    return _evaluate_and_publish(
        repo_root,
        state_dir,
        published_path,
        all_records,
        default_setup,
        winner_setup,
        holdout_vault_dir,
        executor,
        publish_min_gain=publish_min_gain,
        is_dry_run=is_dry_run,
        base_branch=base_branch,
        all_pr_publisher_cmd=all_pr_publisher_cmd,
        all_train_verdict=all_train_verdict,
    )
