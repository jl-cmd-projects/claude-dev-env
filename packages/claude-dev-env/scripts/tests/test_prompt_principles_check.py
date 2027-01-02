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


def _run_with_skills(repository_root: Path, all_skills: dict[str, str]) -> tuple[int, str]:
    initialize_repository(repository_root)
    write_text(repository_root / "packages/claude-dev-env/_shared/prompt-principles/principles.md", _LIVE_PRINCIPLES)
    write_text(
        repository_root / "packages/claude-dev-env/.agents/skills/handoff/SKILL.md",
        "# Handoff\n\nUse `~/.claude/_shared/prompt-principles/principles.md`.\n",
    )
    for each_skill, each_body in all_skills.items():
        write_text(repository_root / f"packages/claude-dev-env/.agents/skills/{each_skill}/SKILL.md", each_body)
    commit_tracked_files(repository_root)
    exit_code, stdout_text, _ = run_policy(repository_root)
    return exit_code, stdout_text


def test_should_flag_omitted_principles_duplicates_and_opposite_teaching(tmp_path: Path) -> None:
    exit_code, stdout_text = _run_with_skills(
        tmp_path / "bad",
        {
            "new-spawner": "# New spawner\n\nWrite a worker brief for the helper.\n",
            "other": "# Other\n\n" + _LIVE_PRINCIPLES,
            "bad": "# Bad\n\nSpeed is settled. Make the smallest edit that passes.\n",
        },
    )
    assert exit_code == FINDINGS_EXIT_CODE
    for each_expected in (
        CHECK_ID_PROMPT_PRINCIPLES,
        "new-spawner/SKILL.md",
        "duplicate copy of working principles",
        "opposite-teaching text (speed-is-settled)",
        "opposite-teaching text (stop-at-first-pass)",
    ):
        assert each_expected in stdout_text


def test_should_pass_when_a_generator_references_the_single_source(tmp_path: Path) -> None:
    exit_code, stdout_text = _run_with_skills(
        tmp_path / "good",
        {"new-spawner": "# New spawner\n\nWrite a worker brief carrying `~/.claude/_shared/prompt-principles/principles.md`.\n"},
    )
    assert exit_code == 0, stdout_text
