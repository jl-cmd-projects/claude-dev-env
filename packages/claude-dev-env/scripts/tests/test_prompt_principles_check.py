"""End-to-end test for prompt-principles check."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from repository_checks.config.constants import CHECK_ID_PROMPT_PRINCIPLES, FINDINGS_EXIT_CODE
from repository_policy_test_support import commit_tracked_files, initialize_repository, run_policy, write_text

_PRINCIPLES = (Path(__file__).resolve().parents[2] / "_shared/prompt-principles/principles.md").read_text(encoding="utf-8")


def test_prompt_principles_repository_check(tmp_path: Path) -> None:
    initialize_repository(tmp_path)
    pkg = tmp_path / "packages/claude-dev-env"
    skills = pkg / ".agents/skills"
    write_text(pkg / "_shared/prompt-principles/principles.md", _PRINCIPLES)
    write_text(skills / "handoff/SKILL.md", "_shared/prompt-principles/principles.md\n")
    write_text(skills / "new-spawner/SKILL.md", "Write a worker brief.\n")
    write_text(skills / "other/SKILL.md", _PRINCIPLES)
    write_text(skills / "bad/SKILL.md", "Speed is settled. Make the smallest edit that passes.\n")
    commit_tracked_files(tmp_path)
    code, out, _ = run_policy(tmp_path)
    assert code == FINDINGS_EXIT_CODE and all(
        each in out
        for each in (
            CHECK_ID_PROMPT_PRINCIPLES,
            "new-spawner/SKILL.md",
            "duplicate copy of working principles",
            "opposite-teaching text (speed-is-settled)",
            "opposite-teaching text (stop-at-first-pass)",
        )
    ), out
    write_text(skills / "new-spawner/SKILL.md", "Write a worker brief with _shared/prompt-principles/principles.md.\n")
    write_text(skills / "other/SKILL.md", "ok\n")
    write_text(skills / "bad/SKILL.md", "ok\n")
    commit_tracked_files(tmp_path)
    code, out, _ = run_policy(tmp_path)
    assert code == 0, out
