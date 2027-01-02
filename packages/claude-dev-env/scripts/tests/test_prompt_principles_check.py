"""End-to-end tests for the prompt-principles repository check."""

from __future__ import annotations

import sys
from pathlib import Path

_TESTS_DIRECTORY = Path(__file__).resolve().parent
if str(_TESTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIRECTORY))

from repository_checks.config.constants import CHECK_ID_PROMPT_PRINCIPLES, FINDINGS_EXIT_CODE
from repository_policy_test_support import commit_tracked_files, initialize_repository, run_policy, write_text

_LIVE_PRINCIPLES = (
    Path(__file__).resolve().parents[2] / "_shared" / "prompt-principles" / "principles.md"
).read_text(encoding="utf-8")


def _seed_package_repo(repository_root: Path) -> None:
    initialize_repository(repository_root)
    write_text(
        repository_root / "packages/claude-dev-env/_shared/prompt-principles/principles.md",
        _LIVE_PRINCIPLES,
    )
    write_text(
        repository_root / "packages/claude-dev-env/.agents/skills/handoff/SKILL.md",
        "# Handoff\n\nUse `~/.claude/_shared/prompt-principles/principles.md`.\n",
    )


def test_should_flag_a_new_prompt_generator_that_omits_principles(tmp_path: Path) -> None:
    repository_root = tmp_path / "repo"
    _seed_package_repo(repository_root)
    write_text(
        repository_root / "packages/claude-dev-env/.agents/skills/new-spawner/SKILL.md",
        "# New spawner\n\nWrite a worker brief for the helper.\n",
    )
    commit_tracked_files(repository_root)
    exit_code, stdout_text, _ = run_policy(repository_root)
    assert exit_code == FINDINGS_EXIT_CODE
    assert CHECK_ID_PROMPT_PRINCIPLES in stdout_text
    assert "new-spawner/SKILL.md" in stdout_text


def test_should_flag_a_pasted_duplicate_copy_of_principles(tmp_path: Path) -> None:
    repository_root = tmp_path / "repo"
    _seed_package_repo(repository_root)
    write_text(
        repository_root / "packages/claude-dev-env/.agents/skills/other/SKILL.md",
        "# Other\n\n" + _LIVE_PRINCIPLES,
    )
    commit_tracked_files(repository_root)
    exit_code, stdout_text, _ = run_policy(repository_root)
    assert exit_code == FINDINGS_EXIT_CODE
    assert "duplicate copy of working principles" in stdout_text


def test_should_flag_opposite_teaching_text(tmp_path: Path) -> None:
    repository_root = tmp_path / "repo"
    _seed_package_repo(repository_root)
    write_text(
        repository_root / "packages/claude-dev-env/.agents/skills/bad/SKILL.md",
        "# Bad\n\nSpeed is settled. Make the smallest edit that passes.\n",
    )
    commit_tracked_files(repository_root)
    exit_code, stdout_text, _ = run_policy(repository_root)
    assert exit_code == FINDINGS_EXIT_CODE
    assert "opposite-teaching text (speed-is-settled)" in stdout_text
    assert "opposite-teaching text (stop-at-first-pass)" in stdout_text


def test_should_pass_when_a_generator_references_the_single_source(tmp_path: Path) -> None:
    repository_root = tmp_path / "repo"
    _seed_package_repo(repository_root)
    write_text(
        repository_root / "packages/claude-dev-env/.agents/skills/new-spawner/SKILL.md",
        "# New spawner\n\nWrite a worker brief carrying `~/.claude/_shared/prompt-principles/principles.md`.\n",
    )
    commit_tracked_files(repository_root)
    exit_code, stdout_text, _ = run_policy(repository_root)
    assert exit_code == 0, stdout_text
