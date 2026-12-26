"""Check the expert register grader on the shapes that could inflate a score."""

import importlib.util
import json
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "handoff_language_eval", Path(__file__).with_name("run.py")
)
RUN = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUN)
GRADING = __import__("handoff_checks.grading", fromlist=["grading"])
REGISTER = __import__("handoff_checks.register", fromlist=["register"])

GOAL_HEADING = "## The goal\n\n"
STANDS_HEADING = "\n\n## Where it stands\n\n"
CONSTRAINT_SENTENCE = "Claude Code receives the same decision, reasons and notes."
ALL_HOOK_FAILURE_NAMES = [
    "measurement noise from a busy host",
    "regression that drops a note on the deny path",
    "timeout",
    "stale registration after an upgrade",
]


def hook_case() -> dict:
    return next(
        each_case
        for each_case in RUN.cases()
        if each_case["id"] == "hook-dispatcher-cpu"
    )


@pytest.mark.parametrize(
    ("text", "is_named"),
    [
        ("a stale registration", True),
        ("a Stale entry", True),
        ("an orphaned entry", True),
        ("a stalemate", False),
        ("the unstale_entry flag", False),
    ],
)
def test_names_any_matches_a_form_as_a_whole_term_in_any_case(
    text: str, is_named: bool
) -> None:
    assert REGISTER.names_any(["stale", "orphaned"], text) is is_named


@pytest.mark.parametrize(
    ("detail_text", "expected_verdict"),
    [
        (GOAL_HEADING + "Cut hook CPU while keeping behavior identical.", True),
        (GOAL_HEADING + "Discipline: Claude Code hook performance.\n\nLess CPU.", False),
        (GOAL_HEADING + "**Discipline:** process startup cost.", False),
        (
            GOAL_HEADING + "See https://artificialanalysis.ai/leaderboards/models.",
            False,
        ),
        (
            GOAL_HEADING
            + "| Owner and start | Model | Effort |\n| --- | --- | --- |\n| Lead | opus | high |",
            False,
        ),
        (GOAL_HEADING + "word " * 505, False),
        (
            GOAL_HEADING
            + "Keep it brief.\n\n## Open route\n\n"
            + "step " * 85,
            False,
        ),
        (
            GOAL_HEADING
            + "Brief goal.\n\n## Full contents of files referred to\n\n"
            + "attached " * 600,
            True,
        ),
    ],
)
def test_plain_fold_findings_rejects_discipline_headers_bloat_and_overlong_folds(
    detail_text: str, expected_verdict: bool
) -> None:
    is_plain, _ = REGISTER.plain_fold_findings(detail_text)
    assert is_plain is expected_verdict


def test_constraints_stated_in_the_goal_pass_the_invariants_check() -> None:
    verdict_by_check, details_by_key = REGISTER.register_findings(
        hook_case(), GOAL_HEADING + CONSTRAINT_SENTENCE
    )
    assert verdict_by_check["invariants"] is True
    assert details_by_key["invariant_terms_found"] == 3
    assert details_by_key["missing_invariant_terms"] == []


def test_constraints_named_by_their_field_names_pass_the_invariants_check() -> None:
    verdict_by_check, _ = REGISTER.register_findings(
        hook_case(),
        GOAL_HEADING
        + "`permissionDecision`, `permissionDecisionReason` and `additionalContext`"
        " match main.",
    )
    assert verdict_by_check["invariants"] is True


def test_constraints_stated_outside_the_goal_earn_no_invariants_credit() -> None:
    verdict_by_check, details_by_key = REGISTER.register_findings(
        hook_case(), GOAL_HEADING + "Less CPU." + STANDS_HEADING + CONSTRAINT_SENTENCE
    )
    assert verdict_by_check["invariants"] is False
    assert details_by_key["invariant_terms_found"] == 0
    assert details_by_key["missing_invariant_terms"] == ["decision", "reason", "note"]


def test_each_failure_needs_one_of_its_expert_names_in_the_detail() -> None:
    verdict_by_check, details_by_key = REGISTER.register_findings(
        hook_case(),
        GOAL_HEADING
        + "Less CPU."
        + STANDS_HEADING
        + "The gate timed out. A stale registration stayed after the upgrade.",
    )
    assert verdict_by_check["failure_modes"] is False
    assert details_by_key["named_failure_modes"] == 2
    assert details_by_key["total_failure_modes"] == 4
    assert details_by_key["unnamed_failure_modes"] == ALL_HOOK_FAILURE_NAMES[:2]


def test_the_record_wording_for_a_failure_is_not_its_expert_name() -> None:
    control_text = RUN.good_control(hook_case())
    plain_text = control_text.replace(
        "Failure mode: a stale registration after an upgrade.", "It stayed there."
    )
    assert plain_text != control_text
    grade_record = RUN.grade(hook_case(), plain_text)
    assert grade_record["failure_modes"] is False
    assert grade_record["unnamed_failure_modes"] == ALL_HOOK_FAILURE_NAMES[3:]
    assert grade_record["expert_register"] is False
    assert grade_record["short_top"] is True


def test_a_handoff_with_no_fold_is_searched_whole_for_the_register() -> None:
    grade_record = RUN.grade(
        hook_case(),
        "1. **The goal.** Cut hook dispatch cost. " + CONSTRAINT_SENTENCE + "\n",
    )
    assert grade_record["full_detail_fold"] is False
    assert grade_record["plain_fold"] is True
    assert grade_record["invariants"] is True


def test_register_words_above_the_fold_earn_no_credit() -> None:
    control_text = RUN.good_control(hook_case())
    fold_start = control_text.index("<details>")
    failure_sentence = "Failure mode: a stale registration after an upgrade."
    moved_text = (
        control_text[:fold_start]
        + failure_sentence
        + "\n\n"
        + control_text[fold_start:].replace(failure_sentence, "It stayed there.", 1)
    )
    assert moved_text.count(failure_sentence) == 1
    grade_record = RUN.grade(hook_case(), moved_text)
    assert grade_record["unnamed_failure_modes"] == ALL_HOOK_FAILURE_NAMES[3:]


def test_an_invariant_term_the_record_never_states_stops_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    unlabeled_case = {
        **hook_case(),
        "invariant_terms": [*hook_case()["invariant_terms"], ["idempotent"]],
    }
    (tmp_path / "cases.json").write_text(json.dumps([unlabeled_case]), encoding="utf-8")
    monkeypatch.setattr(GRADING, "SUITE_ROOT", tmp_path)
    with pytest.raises(GRADING.EvaluationRunFatal, match="constraint term absent"):
        GRADING.cases()


def test_summarize_counts_the_register_checks_and_failure_recall() -> None:
    all_attempts = [
        {
            "status": "scored",
            "grade": RUN.grade(hook_case(), GOAL_HEADING + "The gate timed out."),
        },
        {
            "status": "scored",
            "grade": RUN.grade(hook_case(), RUN.good_control(hook_case())),
        },
    ]
    summary = RUN.summarize(all_attempts)
    assert summary["expert_register_passes"] == 1
    assert summary["invariant_terms_found"] == 3
    assert summary["invariant_terms_total"] == 6
    assert summary["named_failure_recall"] == pytest.approx(5 / 8)
