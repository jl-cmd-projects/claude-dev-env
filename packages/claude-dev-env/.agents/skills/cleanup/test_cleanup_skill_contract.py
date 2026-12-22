"""Contract checks for the rule that a cleanup pushes its fixes."""

from pathlib import Path

_SKILL_DIR = Path(__file__).resolve().parent


def test_skill_fixes_and_pushes_valid_findings_in_the_same_run() -> None:
    text = (_SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    section = text.partition("## Fix findings\n")[2].partition("\n## ")[0]
    assert "Deletion commits keep behavior the same." in section
    assert "Fix every valid finding, at any severity, in its own commit with a test" in section
    assert "Push it in the same run" in section
    assert "A note, an issue, or a follow-up does not close a valid finding." in section


def test_report_asks_for_the_pushed_fix_of_each_finding() -> None:
    text = (_SKILL_DIR / "reference" / "output.md").read_text(encoding="utf-8")
    assert "with its pushed fix commit and test" in text


def test_a_finding_filed_under_the_review_round_cap_stays_filed() -> None:
    text = (_SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert "stays in that issue" in text
    assert "](../pr-lifecycle/reference/review-loop-before-merge.md)" in text
    assert (_SKILL_DIR.parent / "pr-lifecycle/reference/review-loop-before-merge.md").is_file()
    report = (_SKILL_DIR / "reference" / "output.md").read_text(encoding="utf-8")
    assert "the link to the issue that holds it under the review round cap" in report
