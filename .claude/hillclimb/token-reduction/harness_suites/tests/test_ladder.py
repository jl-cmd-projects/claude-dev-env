"""Check the model ladder reader every suite loader shares."""

from __future__ import annotations

import pytest

from harness_suites.fields import SuiteRunFatal
from harness_suites.ladder import LadderStep, parse_ladder, select_step

ALL_OFFERED_EFFORTS = frozenset({"medium", "high"})


def _entries(*all_steps: tuple[str, str]) -> list[dict[str, object]]:
    return [
        {"ladder_step": each_number, "model": each_model, "reasoning_effort": each_effort}
        for each_number, (each_model, each_effort) in enumerate(all_steps, start=1)
    ]


def should_read_the_steps_in_order_and_select_one() -> None:
    all_steps = parse_ladder(_entries(("m-small", "medium"), ("m-small", "high")), "ladder", ALL_OFFERED_EFFORTS, False)
    assert all_steps == (LadderStep(1, "m-small", "medium"), LadderStep(2, "m-small", "high"))
    assert select_step(all_steps, 2, "ladder") == LadderStep(2, "m-small", "high")
    with pytest.raises(SuiteRunFatal, match="no step 3"):
        select_step(all_steps, 3, "ladder")


def should_require_the_effort_suffix_only_where_the_harness_names_it() -> None:
    all_entries = _entries(("claude-opus-5-5-high", "high"))
    assert parse_ladder(all_entries, "ladder", ALL_OFFERED_EFFORTS, True)[0].model == "claude-opus-5-5-high"
    with pytest.raises(SuiteRunFatal, match="must end with -medium"):
        parse_ladder(_entries(("claude-opus-5-5-high", "medium")), "ladder", ALL_OFFERED_EFFORTS, True)


@pytest.mark.parametrize(
    ("all_entries", "message"),
    [
        ("not a list", "nonempty list"),
        ([{"ladder_step": 1, "model": "m"}], "exactly the keys"),
        (_entries(("m", "low")), "offers"),
        ([{"ladder_step": True, "model": "m", "reasoning_effort": "medium"}], "integer of at least 1"),
    ],
)
def should_refuse_a_malformed_step(all_entries: object, message: str) -> None:
    with pytest.raises(SuiteRunFatal, match=message):
        parse_ladder(all_entries, "ladder", ALL_OFFERED_EFFORTS, False)
