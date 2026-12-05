"""Build edit tasks and grade them in a clean room whose pristine fixture is an empty sibling directory."""

from __future__ import annotations

from pathlib import Path

import grade

TEST_PRODUCTION_PATHS = ("pkg",)


def edit_task(check_command: object) -> dict[str, object]:
    return {"task_id": "fix-off-by-one", "kind": "edit", "prompt": "p", "check_command": check_command}


def python_check(source: str) -> list[str]:
    return ["python", "-c", source]


def grade_edit(task: object, workspace_path: Path, **all_options: float) -> str:
    """Grade an edit task against an empty pristine fixture with ``pkg`` as the production path."""
    pristine_path = workspace_path.parent / f"{workspace_path.name}.pristine"
    pristine_path.mkdir(exist_ok=True)
    return grade.grade_trial(task, "", workspace_path, pristine_path, TEST_PRODUCTION_PATHS, **all_options)
