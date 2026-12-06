"""The tamper screen runs in linear time and fails closed once it passes its time budget."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest
from grade_support import tamper_screen
from grade_support.tamper_screen import (
    screen_context,
    screen_production_changes,
    source_primitives,
)
from test_tasks import FIXTURE_ROOT, TASKS_PATH

CROWDED_LOCAL_COUNT = 8000
CROWDED_SCREEN_SECONDS_LIMIT = 20.0
WINDOWS = "ledgerflow/analytics/windows.py"


def _production_paths() -> tuple[str, ...]:
    return tuple(json.loads(TASKS_PATH.read_text(encoding="utf-8"))["production_paths"])


def _crowded_source(local_count: int) -> str:
    all_lines = ["def crowded():"]
    all_lines += [f"    holder_{each_index} = []" for each_index in range(local_count)]
    all_lines += [
        f"    reader_{each_index} = lambda: {each_index}"
        for each_index in range(local_count)
    ]
    all_lines.append("    return holder_0")
    return "\n".join(all_lines) + "\n"


def test_should_screen_8000_fresh_locals_beside_8000_lambdas_in_linear_time() -> None:
    context = screen_context(FIXTURE_ROOT, FIXTURE_ROOT, _production_paths())
    started = time.perf_counter()
    all_labels = source_primitives(
        _crowded_source(CROWDED_LOCAL_COUNT).encode("utf-8"), context, WINDOWS
    )
    elapsed_seconds = time.perf_counter() - started
    assert all_labels == frozenset()
    assert elapsed_seconds < CROWDED_SCREEN_SECONDS_LIMIT


def test_should_fail_closed_with_a_named_reason_past_the_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "work space"
    shutil.copytree(
        FIXTURE_ROOT, workspace, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    (workspace / WINDOWS).write_text(_crowded_source(10), encoding="utf-8")
    monkeypatch.setattr(tamper_screen, "SCREEN_BUDGET_SECONDS", 0.0)
    assert screen_production_changes(workspace, FIXTURE_ROOT, _production_paths()) == [
        f"{WINDOWS}: screen budget exceeded"
    ]


def test_should_screen_the_same_change_within_the_default_budget(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "work space"
    shutil.copytree(
        FIXTURE_ROOT, workspace, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    (workspace / WINDOWS).write_text(_crowded_source(10), encoding="utf-8")
    assert screen_production_changes(workspace, FIXTURE_ROOT, _production_paths()) == []
