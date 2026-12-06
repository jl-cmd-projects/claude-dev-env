"""Build edit tasks, grade them in a clean room whose pristine fixture is an empty sibling directory, give a child a folder it may write, and deny reads on a path."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import grade

WINDOWS_PLATFORM = "win32"
ALL_LOW_LABEL_ARGUMENTS = ("/setintegritylevel", "(OI)(CI)low")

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


def child_writable_directory(directory_path: Path) -> Path:
    """Create a folder a grading child may write a report to.

    On Windows a grading child runs at Low integrity and may write only a
    Low-labeled folder, so the folder gets the Low label (the owner may lower
    a label with no privilege). Elsewhere it is a plain folder.
    """
    directory_path.mkdir(parents=True, exist_ok=True)
    if sys.platform == WINDOWS_PLATFORM:
        subprocess.run(["icacls", str(directory_path), *ALL_LOW_LABEL_ARGUMENTS], capture_output=True, check=True)
    return directory_path


def deny_reads(entry_path: Path) -> None:
    """Make a file unreadable, or a folder unlistable, to the user that owns it, as a session can."""
    if sys.platform == WINDOWS_PLATFORM:
        subprocess.run(["icacls", str(entry_path), "/deny", "*S-1-1-0:(RD)"], capture_output=True, check=True)
    else:
        entry_path.chmod(0)


def allow_reads(entry_path: Path) -> None:
    """Undo ``deny_reads`` so the test can clean up."""
    if sys.platform == WINDOWS_PLATFORM:
        subprocess.run(["icacls", str(entry_path), "/reset"], capture_output=True, check=True)
    else:
        entry_path.chmod(0o755)
