"""The always-loaded rules index points at the verified-work guide, and the guide carries the flow and spells out every step."""

from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
INDEX_PATH = PACKAGE_ROOT / "rules" / "index.md"
GUIDE_PATH = PACKAGE_ROOT / "docs" / "rule-guides" / "verified-work.md"
PR_LIFECYCLE_PATH = PACKAGE_ROOT / ".agents" / "skills" / "pr-lifecycle" / "SKILL.md"
DIRECT_TO_MAIN_GUIDE_PATH = PACKAGE_ROOT / "docs" / "rule-guides" / "direct-to-main.md"
DIRECT_TO_MAIN_RULE_PATH = PACKAGE_ROOT / "rules" / "direct-to-main.md"


def test_the_index_points_every_session_at_the_verified_work_guide() -> None:
    index_text = INDEX_PATH.read_text(encoding="utf-8")
    assert "- **Verified work** ([guide](../docs/rule-guides/verified-work.md))." in index_text


def test_the_guide_opens_with_the_flow_in_brief() -> None:
    guide_text = GUIDE_PATH.read_text(encoding="utf-8")
    assert "reproduces the issue before it confirms the fix" in guide_text
    assert "Ask before new scope." in guide_text


def test_the_guide_runs_six_steps_in_order() -> None:
    guide_text = GUIDE_PATH.read_text(encoding="utf-8")
    all_step_markers = (
        "1. **Research.**",
        "2. **Verify the research.**",
        "3. **Plan.**",
        "4. **Verify the plan.**",
        "5. **Implement.**",
        "6. **Verify the fix.**",
    )
    all_positions = [guide_text.index(each_marker) for each_marker in all_step_markers]
    assert all_positions == sorted(all_positions)


def test_the_guide_keeps_the_verifier_apart_and_asks_before_new_scope() -> None:
    guide_text = GUIDE_PATH.read_text(encoding="utf-8")
    assert "The verifier is never the agent that did the work." in guide_text
    assert "A fix whose issue did not reproduce does not pass." in guide_text
    assert "New scope goes to the user as one question before any of it is built" in guide_text
    assert "In-scope work runs with no ask." in guide_text


def _delivery_section(guide_text: str) -> str:
    return guide_text.split("## Delivery", 1)[1].split("\n## ", 1)[0]


def test_the_guide_delivers_each_passed_piece_as_its_own_pull_request_onto_main() -> None:
    delivery_text = _delivery_section(GUIDE_PATH.read_text(encoding="utf-8"))
    assert (
        "When a piece's verifier passes, commit that piece alone and open it as its own pull request based on `main`."
        in delivery_text
    )
    assert "The subject names that one behaviour." in delivery_text
    assert "Open each verified piece as soon as it passes; do not hold it until another piece's pull request merges." in delivery_text
    assert "after that pull request merges" not in delivery_text
    assert "A shared helper lands first as its own piece. Later pieces import it and never copy it." in delivery_text


def test_the_guide_stacks_only_as_the_last_resort_the_direct_to_main_rule_names() -> None:
    delivery_text = _delivery_section(GUIDE_PATH.read_text(encoding="utf-8"))
    assert "[`direct-to-main.md`](direct-to-main.md)" in delivery_text
    assert "stack level" not in delivery_text
    assert "`gt create`" not in delivery_text
    assert "a plain branch from the previous level" not in delivery_text
    assert "Start the next piece on top of it." not in delivery_text


def test_the_brief_and_the_enforcement_section_name_one_pull_request_per_piece() -> None:
    guide_text = GUIDE_PATH.read_text(encoding="utf-8")
    in_brief_text = guide_text.split("## In brief", 1)[1].split("\n## ", 1)[0]
    enforcement_text = guide_text.split("## Enforcement", 1)[1]
    assert "Each piece a verifier passes is committed alone, as its own pull request onto `main`." in in_brief_text
    assert "the one-piece-per-pull-request delivery where the brief allows commits" in enforcement_text
    assert "one-piece-per-level" not in guide_text


def test_the_pull_request_skill_loads_the_direct_to_main_rule() -> None:
    rule_text = DIRECT_TO_MAIN_RULE_PATH.read_text(encoding="utf-8")
    assert rule_text.startswith('---\npaths:\n  - "**/skills/pr-lifecycle/**"\n---\n')
    assert "[guide](../docs/rule-guides/direct-to-main.md)" in rule_text
    skill_text = PR_LIFECYCLE_PATH.read_text(encoding="utf-8")
    decision_tree = skill_text.split("### Workflow decision tree", 1)[1].split("\n### ", 1)[0]
    assert "`~/.claude/rules/direct-to-main.md`" in decision_tree
    assert DIRECT_TO_MAIN_GUIDE_PATH.is_file()


def test_every_slice_names_an_end_to_end_proof_in_the_rule_and_the_guide() -> None:
    rule_text = DIRECT_TO_MAIN_RULE_PATH.read_text(encoding="utf-8")
    assert "Each one carries an end-to-end proof" in rule_text
    assert "it still shows that code working" in rule_text
    guide_text = DIRECT_TO_MAIN_GUIDE_PATH.read_text(encoding="utf-8")
    proof_section = guide_text.split("## Every slice shows it works", 1)[1].split("\n## ", 1)[0]
    assert "Give each slice an end-to-end proof, and put it in the pull request body." in proof_section
    assert "- the command and the output it prints before and after, or" in proof_section
    assert "That slice still shows the code working, for example with a run that calls it." in proof_section


def test_the_guide_keeps_six_steps_and_sets_delivery_after_them() -> None:
    guide_text = GUIDE_PATH.read_text(encoding="utf-8")
    assert "## The six steps" in guide_text
    assert guide_text.index("6. **Verify the fix.**") < guide_text.index("## Delivery")
    assert guide_text.index("## Delivery") < guide_text.index("## The verifier")


def test_the_guide_sets_no_line_or_file_count_on_a_level() -> None:
    delivery_text = _delivery_section(GUIDE_PATH.read_text(encoding="utf-8")).lower()
    assert "lines" not in delivery_text
    assert "files" not in delivery_text


def test_the_guide_limits_delivery_commits_to_where_the_brief_and_user_allow_them() -> None:
    delivery_text = _delivery_section(GUIDE_PATH.read_text(encoding="utf-8"))
    assert "This applies where the brief and the user allow commits." in delivery_text
    assert "A worker whose brief bars git writes hands the piece back uncommitted and says so." in delivery_text


def test_the_pull_request_skill_points_its_decision_tree_at_the_delivery_section() -> None:
    skill_text = PR_LIFECYCLE_PATH.read_text(encoding="utf-8")
    decision_tree = skill_text.split("### Workflow decision tree", 1)[1].split("\n### ", 1)[0]
    assert "Never hold a ready pull request until another one merges." in decision_tree
    assert "**When Feature B calls code only Feature A adds:**" in decision_tree
    assert "**When Feature B depends on Feature A:**" not in decision_tree
    assert "`~/.claude/docs/rule-guides/direct-to-main.md`" in decision_tree
    assert "Delivery section of `~/.claude/docs/rule-guides/verified-work.md`" in decision_tree
    assert "When to use stacked PRs" not in decision_tree
    assert "Feature B depends on Feature A's implementation." not in decision_tree
    assert "its own stack level" not in decision_tree
    assert "independent piece" not in decision_tree
    assert "`gt create`" not in decision_tree
    assert "a plain branch from the previous level" not in decision_tree


def test_the_enforcement_section_names_the_note_and_keeps_it_non_blocking() -> None:
    enforcement_text = GUIDE_PATH.read_text(encoding="utf-8").split("## Enforcement", 1)[1]
    assert "hooks/advisory/pieces_per_level_note.py" in enforcement_text
    assert "it never denies or exits non-zero" in enforcement_text


def test_the_enforcement_section_points_to_the_feature_page_for_the_note_details() -> None:
    enforcement_text = GUIDE_PATH.read_text(encoding="utf-8").split("## Enforcement", 1)[1]
    assert "(../../hooks/features/session-context.md)" in enforcement_text
    assert "wall-clock deadline" not in enforcement_text
    assert "split the commit or the pull request" not in enforcement_text


def test_the_fix_check_passes_a_preparatory_piece_on_green_existing_checks() -> None:
    guide_text = GUIDE_PATH.read_text(encoding="utf-8")
    fix_step = guide_text.split("6. **Verify the fix.**", 1)[1].split("\n", 1)[0]
    assert (
        "A refactor, scaffolding, types, harness, vendored library, data, docs, or rename piece changes no behaviour, so it has no issue to reproduce: it passes when the verifier confirms from the diff that no behaviour changed and every existing check stays green."
        in fix_step
    )


def test_the_direct_to_main_rule_and_guide_open_ready_slices_together() -> None:
    rule_text = DIRECT_TO_MAIN_RULE_PATH.read_text(encoding="utf-8")
    assert "never hold a ready slice until another pull request merges" in rule_text
    assert "Each slice merges before the next slice starts" not in rule_text
    guide_text = DIRECT_TO_MAIN_GUIDE_PATH.read_text(encoding="utf-8")
    slices_section = guide_text.split("## Slices", 1)[1].split("\n## ", 1)[0]
    assert "Do not hold a ready slice until another pull request merges" in slices_section
    assert "the slice opens the moment that pull request merges, in the same session" in slices_section
    assert "deliver them one at a time" not in slices_section
