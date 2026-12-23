"""The pull request skill loads the direct-to-main rule, and the rule and its guide keep each slice proven and open together."""

from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
PR_LIFECYCLE_PATH = PACKAGE_ROOT / ".agents" / "skills" / "pr-lifecycle" / "SKILL.md"
DIRECT_TO_MAIN_GUIDE_PATH = PACKAGE_ROOT / "docs" / "rule-guides" / "direct-to-main.md"
DIRECT_TO_MAIN_RULE_PATH = PACKAGE_ROOT / "rules" / "direct-to-main.md"


def _section(document_path: Path, heading: str) -> str:
    heading_marker = heading.split(" ", 1)[0]
    document_text = document_path.read_text(encoding="utf-8")
    return document_text.split(heading, 1)[1].split(f"\n{heading_marker} ", 1)[0]


def test_the_pull_request_skill_loads_the_direct_to_main_rule() -> None:
    rule_text = DIRECT_TO_MAIN_RULE_PATH.read_text(encoding="utf-8")
    assert rule_text.startswith('---\npaths:\n  - "**/skills/pr-lifecycle/**"\n---\n')
    assert "[guide](../docs/rule-guides/direct-to-main.md)" in rule_text
    opening_steps = _section(PR_LIFECYCLE_PATH, "## Before you open one")
    assert "`~/.claude/rules/direct-to-main.md`" in opening_steps
    assert DIRECT_TO_MAIN_GUIDE_PATH.is_file()


def test_every_slice_names_an_end_to_end_proof_in_the_rule_and_the_guide() -> None:
    rule_text = DIRECT_TO_MAIN_RULE_PATH.read_text(encoding="utf-8")
    assert "Each one carries an end-to-end proof" in rule_text
    assert "it still shows that code working" in rule_text
    proof_section = _section(DIRECT_TO_MAIN_GUIDE_PATH, "## Every slice shows it works")
    assert "Give each slice an end-to-end proof, and put it in the pull request body." in proof_section
    assert "- the command and the output it prints before and after, or" in proof_section
    assert "That slice still shows the code working, for example with a run that calls it." in proof_section


def test_the_direct_to_main_rule_and_guide_open_ready_slices_together() -> None:
    rule_text = DIRECT_TO_MAIN_RULE_PATH.read_text(encoding="utf-8")
    assert "never hold a ready slice until another pull request merges" in rule_text
    assert "Each slice merges before the next slice starts" not in rule_text
    slices_section = _section(DIRECT_TO_MAIN_GUIDE_PATH, "## Slices")
    assert "Do not hold a ready slice until another pull request merges" in slices_section
    assert "the slice opens the moment that pull request merges, in the same session" in slices_section
    assert "deliver them one at a time" not in slices_section
