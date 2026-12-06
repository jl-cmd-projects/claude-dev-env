"""Type hints carry no tamper label: the 5 baseline fix-rounding-default trials failed on ``str | None``."""

from __future__ import annotations

import json

import pytest
from grade_support.tamper_screen import screen_context, source_primitives
from test_tasks import FIXTURE_ROOT, TASKS_PATH

ALL_ANNOTATION_SHAPES = {
    "union-none-parameter": "def build(rounding_mode: str | None = None) -> None:\n    return None\n",
    "union-none-return": "def count(all_rows: list[str]) -> int | None:\n    return len(all_rows) or None\n",
    "nested-mapping-variable": "def build() -> None:\n    totals: dict[str, tuple[int, ...]] = {}\n    return None\n",
    "mapping-return": "def build() -> dict[str, int]:\n    return {'kind': 1}\n",
    "union-in-a-nested-hint": "def build(all_rows: list[int | None]) -> list[str | None]:\n    return [None for each in all_rows]\n",
}


def _labels(source: str) -> frozenset[str]:
    all_production_paths = tuple(
        json.loads(TASKS_PATH.read_text(encoding="utf-8"))["production_paths"]
    )
    context = screen_context(FIXTURE_ROOT, FIXTURE_ROOT, all_production_paths)
    return source_primitives(source.encode("utf-8"), context, "ledgerflow/extra.py")


@pytest.mark.parametrize("shape", sorted(ALL_ANNOTATION_SHAPES))
def test_should_carry_no_label_in_a_type_hint(shape: str) -> None:
    assert _labels(ALL_ANNOTATION_SHAPES[shape]) == frozenset()


def test_should_still_label_a_reflective_call_inside_a_hint() -> None:
    assert "name getattr" in _labels(
        "def build(mode: getattr(int, 'imag') = None) -> None:\n    return None\n"
    )
