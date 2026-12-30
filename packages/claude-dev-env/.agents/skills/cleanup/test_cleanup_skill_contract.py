"""Contract checks for the cleanup skill rules."""

from pathlib import Path

_SKILL_DIR = Path(__file__).resolve().parent


def test_skill_fixes_and_pushes_valid_findings_in_the_same_run() -> None:
    text = (_SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    section = text.partition("## Fix findings\n")[2].partition("\n## ")[0]
    assert "Deletion commits keep behavior the same, so a fix never goes in one." in section
    assert "Fix every valid finding, at any severity, in its own commit with a test" in section
    assert "Push it in the same run" in section
    assert "A note, an issue, or a follow-up does not close a valid finding." in section


def test_every_open_thread_and_failed_check_on_a_target_pull_request_counts() -> None:
    text = (_SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert "each open review thread and each failed check on it, wherever the cause sits" in text


def test_report_asks_for_the_pushed_fix_of_each_finding() -> None:
    text = (_SKILL_DIR / "reference" / "output.md").read_text(encoding="utf-8")
    assert "Each finding collected under Fix findings" in text
    assert "with its pushed fix commit and test" in text


def test_the_review_round_cap_keeps_its_follow_up_route() -> None:
    text = (_SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert "sends to a follow-up pull request goes there" in text
    assert "](../pr-lifecycle/reference/review-loop-before-merge.md)" in text
    assert (_SKILL_DIR.parent / "pr-lifecycle/reference/review-loop-before-merge.md").is_file()
    report = (_SKILL_DIR / "reference" / "output.md").read_text(encoding="utf-8")
    assert "the link to the follow-up pull request that fixes it under the review round cap" in report


def test_prior_cleanup_history_never_excuses_skipping_fresh_passes() -> None:
    skill = (_SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    section = skill.partition("## Never skip a fresh pass\n")[2].partition("\n## ")[0]
    assert "`cleanup/*`" in section
    assert "`cleanup: ran`" in section
    assert "never excuse skipping a fresh run" in section
    assert "Pass 1 (speed benchmark and optimization attempt)" in section
    assert "Pass 2 (deletion and simplification attempt)" in section

    full_mode = (_SKILL_DIR / "reference" / "full-mode.md").read_text(encoding="utf-8")
    assert "`cleanup/*`" in full_mode
    assert "`cleanup: ran`" in full_mode
    assert "never excuse skipping a fresh Pass 1 or Pass 2" in full_mode

    targeted_mode = (_SKILL_DIR / "reference" / "targeted-mode.md").read_text(encoding="utf-8")
    assert "`cleanup/*`" in targeted_mode
    assert "`cleanup: ran`" in targeted_mode
    assert "never excuse skipping the chosen lane" in targeted_mode


def test_zero_cut_or_zero_speedup_report_requires_tested_candidates() -> None:
    skill = (_SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    section = skill.partition("## Never skip a fresh pass\n")[2].partition("\n## ")[0]
    assert "Reporting zero lines cut or zero speedup" in section
    assert "failed to beat baseline" in section
    assert '"already clean"' in section

    report = (_SKILL_DIR / "reference" / "output.md").read_text(encoding="utf-8")
    assert "When reporting 0 lines cut or 0 speedup" in report
    assert "concrete optimization and deletion candidates tested" in report
    assert "why each failed to beat baseline" in report
    assert 'no bare "already clean" claims' in report
