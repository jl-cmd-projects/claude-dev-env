"""The pr-lifecycle skill points at the slice rule and compares test counts before push, and the reference carries the four tests, the size bar, and the retro-split steps."""

from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
SKILL_DIRECTORY = PACKAGE_ROOT / ".agents" / "skills" / "pr-lifecycle"
PR_LIFECYCLE_PATH = SKILL_DIRECTORY / "SKILL.md"
SLICE_REFERENCE_PATH = SKILL_DIRECTORY / "reference" / "split-a-pull-request.md"


def _decision_tree(skill_text: str) -> str:
    return skill_text.split("### Workflow decision tree", 1)[1].split("\n### ", 1)[0]


def test_the_decision_tree_points_at_the_slice_reference() -> None:
    decision_tree = _decision_tree(PR_LIFECYCLE_PATH.read_text(encoding="utf-8"))
    assert "(reference/split-a-pull-request.md)" in decision_tree


def test_the_reference_lists_the_four_slice_tests_in_order() -> None:
    reference_text = SLICE_REFERENCE_PATH.read_text(encoding="utf-8")
    all_test_markers = (
        "1. It merges alone and leaves the trunk working.",
        "2. It has its own proof. A slice that changes behaviour has an end-to-end test or command that fails without it and passes with it,",
        "3. It reverts alone.",
        "4. One sentence states its purpose, and a reviewer can judge it without reading later levels.",
    )
    all_positions = [
        reference_text.index(each_marker) for each_marker in all_test_markers
    ]
    assert all_positions == sorted(all_positions)
    assert "A slice that needs two sentences is usually two slices." in reference_text


def test_the_reference_merges_cosmetic_cuts_back_and_allows_one_pull_request() -> None:
    reference_text = SLICE_REFERENCE_PATH.read_text(encoding="utf-8")
    assert (
        "A cut by folder, file count, or line cap that fails these tests is cosmetic, and the [size bar](#size-bar) only says when to look for a seam. Merge it back."
        in reference_text
    )
    assert (
        "Fewer slices is a valid answer, and so is one pull request with a stated reason."
        in reference_text
    )


def test_the_reference_says_when_to_split_and_what_to_try_first() -> None:
    reference_text = SLICE_REFERENCE_PATH.read_text(encoding="utf-8")
    assert "the change carries more than one purpose" in reference_text
    assert (
        "Isolate the part that switches the behaviour on, so its revert is small."
        in reference_text
    )
    assert "`linguist-generated`" in reference_text
    assert "Decide the slices when you write the plan." in reference_text


def test_the_retro_split_pins_the_head_and_posts_the_plan_before_building() -> None:
    reference_text = SLICE_REFERENCE_PATH.read_text(encoding="utf-8")
    assert "## Split a pull request that is already open" in reference_text
    assert "Pin the head SHA" in reference_text
    assert (
        "Never rewrite or push to a branch another session or person owns."
        in reference_text
    )
    assert "map each open finding to the slice it lands in" in reference_text
    plan_position = reference_text.index(
        "Post the plan as a comment on the original pull request"
    )
    build_position = reference_text.index("Then build without waiting for a reply.")
    assert plan_position < build_position
    assert "owner's go" not in reference_text
    no_code_position = reference_text.index("Change no code during the split.")
    assert plan_position < no_code_position


def test_the_retro_split_keeps_the_tree_and_names_the_approvals_each_slice_needs() -> (
    None
):
    reference_text = SLICE_REFERENCE_PATH.read_text(encoding="utf-8")
    assert "merge every slice branch onto `origin/main` in a scratch worktree, then `git diff HEAD $(git merge-tree --write-tree -X theirs origin/main <pinned-sha>) --stat` there prints nothing" in reference_text
    assert "Approvals do not carry over" in reference_text
    assert "links the original pull request" in reference_text


def test_the_retro_split_links_the_stack_level_proof_and_does_not_copy_it() -> None:
    reference_text = SLICE_REFERENCE_PATH.read_text(encoding="utf-8")
    assert "(../SKILL.md#each-stack-level-stands-on-its-own)" in reference_text
    assert "A symbol belongs at the level that first" not in reference_text
    assert "CI runs only on the stack tip" in reference_text


def test_the_decision_tree_points_every_pull_request_at_the_size_bar() -> None:
    decision_tree = _decision_tree(PR_LIFECYCLE_PATH.read_text(encoding="utf-8"))
    assert (
        "Every PR, stacked or not, checks [the size bar](reference/split-a-pull-request.md#size-bar)."
        in decision_tree
    )


def test_the_reference_sets_a_size_bar_after_the_four_tests() -> None:
    reference_text = SLICE_REFERENCE_PATH.read_text(encoding="utf-8")
    fourth_test_position = reference_text.index("4. One sentence states its purpose")
    size_bar_position = reference_text.index("## Size bar")
    assert fourth_test_position < size_bar_position
    retro_split_position = reference_text.index(
        "## Split a pull request that is already open"
    )
    assert size_bar_position < retro_split_position
    size_bar = reference_text[size_bar_position:retro_split_position]
    all_required_phrases = (
        "Apply the bar to each pull request, including each stack level.",
        "A renamed or moved file counts only its edited lines.",
        "Count against the merge base with the target branch, which for a stack level is the branch below it.",
        "Every cut still passes the four tests.",
        "Count added plus deleted lines, tests included, without lockfiles",
        "without files marked `linguist-generated`",
        "Up to 400 lines fits one review, and about 100 lines reads best.",
        "Over 400 lines, look for a seam that passes the four tests.",
        "When none passes, keep the slice whole and write `Over 400 lines because <reason>` in the pull request body.",
        "Over 1,000 lines, split first. Keep it whole only when no seam passes the four tests.",
        "google.github.io/eng-practices/review/developer/small-cls.html",
        "smartbear.com/learn/code-review/best-practices-for-peer-code-review",
    )
    for each_phrase in all_required_phrases:
        assert each_phrase in size_bar, each_phrase
    all_bullet_positions = [
        size_bar.index("- Up to 400 lines"),
        size_bar.index("- Over 400 lines"),
        size_bar.index("- Over 1,000 lines"),
    ]
    assert all_bullet_positions == sorted(all_bullet_positions)


def test_the_submission_rules_compare_the_test_count_before_push() -> None:
    skill_text = PR_LIFECYCLE_PATH.read_text(encoding="utf-8")
    all_required_phrases = (
        "**Compare the test count before you push.**",
        "`python -m pytest --collect-only -q` once for each pytest command CI runs",
        "`git worktree add <scratch folder> $(git merge-base HEAD origin/<default branch>)`",
        "For a stack level, the base is the level below it.",
        "When the head collects fewer tests, restore them, or name each removed test in the pull request body with the reason it went.",
    )
    for each_phrase in all_required_phrases:
        assert each_phrase in skill_text, each_phrase


def test_the_proof_test_lets_a_preparatory_slice_stand_without_a_new_failing_test() -> None:
    reference_text = SLICE_REFERENCE_PATH.read_text(encoding="utf-8")
    proof_test = reference_text.split("2. It has its own proof", 1)[1].split("\n", 1)[0]
    assert (
        "A refactor, scaffolding, types, harness, vendored library, data, docs, or rename slice changes no behaviour and keeps every existing check green."
        in proof_test
    )


def test_the_proof_test_lands_a_proof_harness_on_main_before_the_change_it_proves() -> None:
    reference_text = SLICE_REFERENCE_PATH.read_text(encoding="utf-8")
    proof_test = reference_text.split("2. It has its own proof", 1)[1].split("\n", 1)[0]
    assert "A proof harness lands on `main` first, as its own pull request" in proof_test


def test_the_proof_test_requires_a_scaffolding_or_types_slice_to_have_a_caller_at_its_level() -> None:
    reference_text = SLICE_REFERENCE_PATH.read_text(encoding="utf-8")
    proof_test = reference_text.split("2. It has its own proof", 1)[1].split("\n", 1)[0]
    assert "A scaffolding or types slice must already have a caller at its own level" in proof_test
    assert "(../SKILL.md#each-stack-level-stands-on-its-own)" in proof_test


def test_the_proof_harness_level_holds_only_support_code_and_the_failing_test_rides_with_the_change() -> None:
    reference_text = SLICE_REFERENCE_PATH.read_text(encoding="utf-8")
    proof_test = reference_text.split("2. It has its own proof", 1)[1].split("\n", 1)[0]
    assert "That slice holds only support code, such as fixtures, drivers, and helpers, and stays green alone." in proof_test
    assert "The test that fails without the change lands in the same pull request as the change." in proof_test
