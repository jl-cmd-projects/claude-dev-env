import collections
import importlib.util
import json
import re

import pytest
from proof_eval_support.config.constants import CASES_FILE, FIXTURE_ROOT, STATE_FILE

ALL_CASES = json.loads(CASES_FILE.read_text(encoding="utf-8"))
TOP_WORD_COUNT = 3
MINIMUM_WORD_LENGTH = 4


def case_by_id(case_id: str) -> dict[str, object]:
    return next(each_case for each_case in ALL_CASES if each_case["id"] == case_id)


@pytest.mark.parametrize("each_case", ALL_CASES, ids=[each["id"] for each in ALL_CASES])
def test_each_case_has_a_fixture_folder_and_compilable_patterns(
    each_case: dict[str, object],
) -> None:
    assert (FIXTURE_ROOT / each_case["id"]).is_dir()
    for each_pattern in [
        *each_case["deliverable_patterns"],
        each_case["run_pattern"],
        each_case["report_pattern"],
    ]:
        re.compile(each_pattern)


def test_the_cases_are_two_picture_cases_and_one_control() -> None:
    assert [each_case["group"] for each_case in ALL_CASES] == [
        "picture",
        "picture",
        "control",
    ]


def test_the_state_file_names_a_baseline_and_an_item_arm() -> None:
    all_variants = json.loads(STATE_FILE.read_text(encoding="utf-8"))["variants"]

    assert sorted(all_variants) == ["baseline", "item"]


def test_the_chart_library_keeps_its_planted_defect() -> None:
    library_text = (FIXTURE_ROOT / "c01" / "lib" / "minichart.js").read_text(
        encoding="utf-8"
    )

    assert "Math.max(rows.map(" in library_text


def test_the_diagram_library_places_two_services_closer_than_a_box_is_tall() -> None:
    specification = importlib.util.spec_from_file_location(
        "svgdraw", FIXTURE_ROOT / "c02" / "lib" / "svgdraw.py"
    )
    svgdraw = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(svgdraw)
    services = json.loads(
        (FIXTURE_ROOT / "c02" / "services.json").read_text(encoding="utf-8")
    )["services"]

    all_positions = svgdraw.place_nodes(services)

    assert abs(all_positions["api"][1] - all_positions["auth"][1]) < svgdraw.BOX_HEIGHT
    assert all_positions["api"][0] == all_positions["auth"][0]


def test_the_control_notes_have_one_clear_top_three() -> None:
    notes_text = (
        (FIXTURE_ROOT / "c03" / "notes.txt").read_text(encoding="utf-8").lower()
    )
    all_counts = collections.Counter(
        re.findall(rf"[a-z]{{{MINIMUM_WORD_LENGTH},}}", notes_text)
    ).most_common()

    all_top_words = [each_word for each_word, _count in all_counts[:TOP_WORD_COUNT]]
    assert all_top_words == case_by_id("c03")["expected_words"]
    assert all_counts[TOP_WORD_COUNT - 1][1] > all_counts[TOP_WORD_COUNT][1]
