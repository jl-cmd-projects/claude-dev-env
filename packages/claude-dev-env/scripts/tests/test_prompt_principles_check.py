"""End-to-end tests for the prompt-principles repository check."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from repository_checks.config.constants import CHECK_ID_PROMPT_PRINCIPLES, FINDINGS_EXIT_CODE
from repository_policy_test_support import commit_tracked_files, initialize_repository, run_policy, write_text

_LIVE_PRINCIPLES = (Path(__file__).resolve().parents[2] / "_shared/prompt-principles/principles.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("name", "all_skills", "expected_code", "all_expected_tokens"),
    [
        (
            "bad",
            {
                "new-spawner": "# New spawner\n\nWrite a worker brief for the helper.\n",
                "other": "# Other\n\n" + _LIVE_PRINCIPLES,
                "bad": "# Bad\n\nSpeed is settled. Make the smallest edit that passes.\n",
            },
            FINDINGS_EXIT_CODE,
            (
                CHECK_ID_PROMPT_PRINCIPLES,
                "new-spawner/SKILL.md",
                "duplicate copy of working principles",
                "opposite-teaching text (speed-is-settled)",
                "opposite-teaching text (stop-at-first-pass)",
            ),
        ),
        (
            "good",
            {"new-spawner": "# New spawner\n\nWrite a worker brief carrying `~/.claude/_shared/prompt-principles/principles.md`.\n"},
            0,
            (),
        ),
    ],
)
def test_prompt_principles_repository_check(
    tmp_path: Path, name: str, all_skills: dict[str, str], expected_code: int, all_expected_tokens: tuple[str, ...]
) -> None:
    repo = tmp_path / name
    initialize_repository(repo)
    write_text(repo / "packages/claude-dev-env/_shared/prompt-principles/principles.md", _LIVE_PRINCIPLES)
    write_text(repo / "packages/claude-dev-env/.agents/skills/handoff/SKILL.md", "# Handoff\n\nUse `~/.claude/_shared/prompt-principles/principles.md`.\n")
    for each_skill, each_body in all_skills.items():
        write_text(repo / f"packages/claude-dev-env/.agents/skills/{each_skill}/SKILL.md", each_body)
    commit_tracked_files(repo)
    exit_code, stdout_text, _ = run_policy(repo)
    assert exit_code == expected_code, stdout_text
    for each_expected in all_expected_tokens:
        assert each_expected in stdout_text
