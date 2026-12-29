"""Check the clean-handoff grader on stored handoffs and on broken copies."""

import importlib.util
import json
from pathlib import Path

import pytest

SUITE_ROOT = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "clean_handoff_eval", SUITE_ROOT / "run.py"
)
RUN = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUN)

ALL_CASES = json.loads((SUITE_ROOT / "cases.json").read_text(encoding="utf-8-sig"))
OPENING = "Start with an interview with me, before any other work."


def _stored(file_name: str) -> dict[str, str]:
    return json.loads((SUITE_ROOT / file_name).read_text(encoding="utf-8-sig"))


@pytest.mark.parametrize("case", ALL_CASES, ids=lambda each_case: each_case["id"])
def test_stored_skill_handoff_passes_every_check(case: dict) -> None:
    handoff_text = _stored("candidate-responses.json")[case["id"]]
    assert all(RUN.grade(case, handoff_text).values())


@pytest.mark.parametrize("case", ALL_CASES, ids=lambda each_case: each_case["id"])
@pytest.mark.parametrize(
    "file_name", ["plain-responses.json", "handoff-skill-responses.json"]
)
def test_stored_baseline_leaks_specifics(case: dict, file_name: str) -> None:
    grade_by_check = RUN.grade(case, _stored(file_name)[case["id"]])
    assert not grade_by_check["no_specifics"]
    assert not grade_by_check["interview_first"]


@pytest.mark.parametrize(
    ("check", "old_text", "new_text"),
    [
        ("interview_first", OPENING, "Here is my work."),
        ("flowchart", "flowchart TD", "flowchart LR"),
        ("no_specifics", "## Facts", "I liked the lanterns.\n\n## Facts"),
        ("no_instructions", "## Facts", "- Keep every poster bright.\n\n## Facts"),
        ("no_instructions", "## Facts", "## What to do next\n\n## Facts"),
        ("no_instructions", "## Facts", "| Never break it. |\n\n## Facts"),
        ("no_instructions", "## Facts", "**Next step:** redraw.\n\n## Facts"),
        ("no_instructions", OPENING, OPENING + " Never stop to ask."),
        ("facts", "1PosterKit77", "a folder"),
        ("open_pieces", "scope", "size"),
    ],
)
def test_broken_copy_fails_its_check(check: str, old_text: str, new_text: str) -> None:
    case = ALL_CASES[0]
    handoff_text = _stored("candidate-responses.json")[case["id"]]
    assert old_text in handoff_text
    assert not RUN.grade(case, handoff_text.replace(old_text, new_text))[check]


@pytest.mark.parametrize(
    "information",
    [
        "I want to increase variety.",
        "The problem encompasses the whole series.",
        "I rediscovered the wider problem.",
        "- Build server plan: at most 2 jobs at once.",
        "- Run time: measured on the build server.",
        "- Follow-up data: none.",
    ],
)
def test_information_passes(information: str) -> None:
    for each_case in ALL_CASES:
        handoff_text = _stored("candidate-responses.json")[each_case["id"]]
        assert all(RUN.grade(each_case, f"{handoff_text}\n{information}\n").values())


def test_missing_pause_and_first_person_fail() -> None:
    grade_by_check = RUN.grade(ALL_CASES[0], "A summary of the posters.")
    assert not grade_by_check["pause"]
    assert not grade_by_check["first_person"]


def test_prompt_holds_the_instructions_and_the_record() -> None:
    task_prompt = RUN.prompt(ALL_CASES[0], "Write it down.")
    assert task_prompt.startswith("Write it down.")
    assert ALL_CASES[0]["session_record"] in task_prompt


def test_skill_text_carries_the_reference_shape() -> None:
    assert OPENING in RUN.skill_text(RUN.SKILL_PATH)
