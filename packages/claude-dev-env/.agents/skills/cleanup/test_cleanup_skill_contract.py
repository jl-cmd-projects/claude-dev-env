"""Contract checks for the cleanup skill."""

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


def test_plain_cleanup_defaults_to_full_mode_first_shot() -> None:
    skill = (_SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert "Plain `/cleanup` defaults to **`full-mode`** on the first shot" in skill
    assert "over 400 lines" in skill


def test_full_mode_requires_structural_consolidation_and_pass2_stopping_gate() -> None:
    full = (_SKILL_DIR / "reference" / "full-mode.md").read_text(encoding="utf-8")
    assert "split into production vs tests" in full
    assert "Collapse fragmented single-caller modules" in full
    assert "Always run a fresh agent after Pass 1 or after any multi-agent speed graft" in full
    assert "Never stop while net lines grew or stayed near baseline." in full
    assert "formatter/AST statement floor" in full
