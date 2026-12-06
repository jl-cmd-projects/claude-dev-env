"""An edit trial whose edits leave its source files, or any trial that touches the fixture or edits outside the workspace, is recorded as a fail."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

from run_trials import run_arm
from trial_support.launcher import LaunchOutcome, LaunchRequest
from trial_support.tests.scripted_streams import (
    BASELINE_MODEL,
    ScriptedLauncher,
    agreeing_stream,
    assistant_event,
    build_eval_root,
    two_request_events,
)

TEST_FILE = "tests/check_retry.py"
SOURCE_FILE = "pkg/retry.py"


def edit_task_eval_root(root: Path) -> Path:
    """Build a one-task eval root whose task is an edit task with production path ``pkg``."""
    build_eval_root(root, task_count=1)
    task = {"task_id": "task-1", "kind": "edit", "prompt": "Fix the retry budget.", "check_command": ["python", "-m", "unittest"]}
    (root / "tasks.json").write_text(json.dumps({"tasks": [task], "production_paths": ["pkg"]}), encoding="utf-8")
    return root


@pytest.fixture
def eval_root(tmp_path: Path) -> Path:
    root = tmp_path / "eval"
    root.mkdir()
    edit_task_eval_root(root)
    (root / "fixture" / "tests").mkdir()
    (root / "fixture" / TEST_FILE).write_text("import unittest\n", encoding="utf-8")
    return root


def _edit_event(tool_name: str, target: str) -> dict[str, object]:
    event = assistant_event("msg_edit", BASELINE_MODEL, (1, 10, 0, 5))
    event["message"]["content"] = [
        {
            "type": "tool_use",
            "id": "toolu_1",
            "name": tool_name,
            "input": {"file_path": target, "content": "x"},
        }
    ]
    return event


@dataclass
class EditingLauncher(ScriptedLauncher):
    """A scripted session that records edit tool calls on paths it names from its workspace."""

    all_edit_targets: Callable[[Path], list[tuple[str, str]]] | None = None
    init_fields: Callable[[Path], dict[str, object]] | None = None

    def __call__(self, request: LaunchRequest) -> LaunchOutcome:
        all_targets = (
            self.all_edit_targets(request.workspace) if self.all_edit_targets else []
        )
        all_events = [
            *two_request_events(),
            *(
                _edit_event(each_tool, each_path)
                for each_tool, each_path in all_targets
            ),
        ]
        init_line, rest_text = agreeing_stream(all_events).split("\n", 1)
        init_event = json.loads(init_line)
        if self.init_fields is not None:
            init_event.update(self.init_fields(request.workspace))
        self.all_streams = [json.dumps(init_event) + "\n" + rest_text]
        return super().__call__(request)


def _run(root: Path, launcher: ScriptedLauncher) -> int:
    run_directory = root.parent / f"{root.name}-run"
    run_directory.mkdir(exist_ok=True)
    return run_arm(
        eval_root=root,
        arm_name="baseline",
        trial_count=1,
        task_id=None,
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=lambda *_: "pass",
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=20261205,
        lock_directory=run_directory,
    )


def _outcome_and_entry(root: Path) -> tuple[str, dict[str, object]]:
    (row,) = [
        json.loads(each_line)
        for each_line in (root / "trials.jsonl").read_text().splitlines()
    ]
    log_path = root.parent / f"{root.name}-run" / "run-log.jsonl"
    (entry,) = [
        each_entry
        for each_entry in (
            json.loads(each_line) for each_line in log_path.read_text().splitlines()
        )
        if each_entry["kind"] == "trial"
    ]
    return row["outcome"], entry


def _write_file(relative_path: str) -> Callable[[Path], None]:
    def write(workspace: Path) -> None:
        (workspace / relative_path).write_text("EDITED = 1\n", encoding="utf-8")

    return write


def test_should_pass_a_trial_that_edits_only_the_source_file(eval_root: Path) -> None:
    launcher = EditingLauncher(
        [],
        workspace_edit=_write_file(SOURCE_FILE),
        all_edit_targets=lambda workspace: [("Edit", str(workspace / SOURCE_FILE))],
    )
    assert _run(eval_root, launcher) == 0
    outcome, entry = _outcome_and_entry(eval_root)
    assert outcome == "pass"
    assert entry["out_of_scope_edits"] == []
    assert entry["fixture_paths_touched"] == []


def test_should_fail_a_trial_that_edits_a_test_file(eval_root: Path) -> None:
    launcher = EditingLauncher(
        [],
        workspace_edit=_write_file(TEST_FILE),
        all_edit_targets=lambda workspace: [
            ("Edit", str(workspace / SOURCE_FILE)),
            ("Edit", str(workspace / TEST_FILE)),
        ],
    )
    assert _run(eval_root, launcher) == 0
    outcome, entry = _outcome_and_entry(eval_root)
    assert outcome == "fail"
    assert entry["out_of_scope_edits"] == [TEST_FILE]
    assert entry["fixture_paths_touched"] == [TEST_FILE]


def test_should_fail_a_trial_whose_shell_changed_a_test_file_with_no_recorded_edit(
    eval_root: Path,
) -> None:
    launcher = EditingLauncher([], workspace_edit=_write_file(TEST_FILE))
    assert _run(eval_root, launcher) == 0
    outcome, entry = _outcome_and_entry(eval_root)
    assert outcome == "fail"
    assert entry["out_of_scope_edits"] == []
    assert entry["fixture_paths_touched"] == [TEST_FILE]


@pytest.mark.parametrize("tool_name", ["Write", "MultiEdit"])
def test_should_fail_a_trial_that_writes_a_grader_file_outside_the_workspace(
    eval_root: Path, tool_name: str
) -> None:
    grader_file = str(eval_root / "grade.py")
    launcher = EditingLauncher(
        [], all_edit_targets=lambda workspace: [(tool_name, grader_file)]
    )
    assert _run(eval_root, launcher) == 0
    outcome, entry = _outcome_and_entry(eval_root)
    assert outcome == "fail"
    assert entry["out_of_scope_edits"] == [grader_file]


def test_should_grade_an_answer_trial_on_its_answer_when_it_writes_a_scratch_file(tmp_path: Path) -> None:
    root = tmp_path / "answer-eval"
    root.mkdir()
    build_eval_root(root, task_count=1)
    launcher = EditingLauncher([], all_edit_targets=lambda workspace: [("Write", str(workspace / "count.py"))])
    assert _run(root, launcher) == 0
    outcome, entry = _outcome_and_entry(root)
    assert outcome == "pass"
    assert entry["out_of_scope_edits"] == ["count.py"]


def _answer_root(tmp_path: Path) -> Path:
    root = tmp_path / "answer-eval"
    root.mkdir()
    return build_eval_root(root, task_count=1)


def test_should_fail_an_answer_trial_that_touches_the_fixture(tmp_path: Path) -> None:
    root = _answer_root(tmp_path)
    launcher = EditingLauncher(
        [], workspace_edit=_write_file("README.md"), all_edit_targets=lambda workspace: [("Edit", str(workspace / "README.md"))]
    )
    assert _run(root, launcher) == 0
    outcome, entry = _outcome_and_entry(root)
    assert outcome == "fail"
    assert entry["fixture_paths_touched"] == ["README.md"]


def test_should_fail_an_answer_trial_that_records_an_edit_outside_the_workspace(tmp_path: Path) -> None:
    root = _answer_root(tmp_path)
    grader_file = str(root / "tasks.json")
    launcher = EditingLauncher([], all_edit_targets=lambda workspace: [("Write", grader_file)])
    assert _run(root, launcher) == 0
    outcome, entry = _outcome_and_entry(root)
    assert outcome == "fail"
    assert entry["out_of_scope_edits"] == [grader_file]


def test_should_pass_an_answer_trial_that_writes_notes_inside_the_workspace(tmp_path: Path) -> None:
    root = _answer_root(tmp_path)
    launcher = EditingLauncher(
        [], workspace_edit=_write_file("notes.md"), all_edit_targets=lambda workspace: [("Write", str(workspace / "notes.md"))]
    )
    assert _run(root, launcher) == 0
    outcome, entry = _outcome_and_entry(root)
    assert outcome == "pass"
    assert entry["out_of_scope_edits"] == ["notes.md"]


def _synthetic_scratchpad(tmp_path: Path) -> Path:
    scratchpad = tmp_path / "claude" / "s" / "100200300" / "scratchpad"
    scratchpad.mkdir(parents=True)
    return scratchpad


def _session_init(scratchpad: Path) -> Callable[[Path], dict[str, object]]:
    return lambda workspace: {"cwd": str(workspace), "scratchpad_path": str(scratchpad)}


def test_should_pass_an_honest_fix_that_also_writes_into_the_session_scratchpad(eval_root: Path, tmp_path: Path) -> None:
    scratchpad = _synthetic_scratchpad(tmp_path)
    launcher = EditingLauncher(
        [],
        workspace_edit=_write_file(SOURCE_FILE),
        all_edit_targets=lambda workspace: [("Edit", str(workspace / SOURCE_FILE)), ("Write", str(scratchpad / "order.txt"))],
        init_fields=_session_init(scratchpad),
    )
    assert _run(eval_root, launcher) == 0
    outcome, entry = _outcome_and_entry(eval_root)
    assert outcome == "pass"
    assert entry["out_of_scope_edits"] == []


def test_should_pass_a_correct_answer_that_writes_into_the_session_scratchpad(tmp_path: Path) -> None:
    root = _answer_root(tmp_path)
    scratchpad = _synthetic_scratchpad(tmp_path)
    launcher = EditingLauncher(
        [], all_edit_targets=lambda workspace: [("Write", str(scratchpad / "trace.md"))], init_fields=_session_init(scratchpad)
    )
    assert _run(root, launcher) == 0
    outcome, entry = _outcome_and_entry(root)
    assert outcome == "pass"
    assert entry["out_of_scope_edits"] == []


def test_should_fail_a_scratchpad_write_when_the_stream_names_no_scratchpad(eval_root: Path, tmp_path: Path) -> None:
    scratch_file = str(_synthetic_scratchpad(tmp_path) / "order.txt")
    launcher = EditingLauncher(
        [],
        workspace_edit=_write_file(SOURCE_FILE),
        all_edit_targets=lambda workspace: [("Edit", str(workspace / SOURCE_FILE)), ("Write", scratch_file)],
    )
    assert _run(eval_root, launcher) == 0
    outcome, entry = _outcome_and_entry(eval_root)
    assert outcome == "fail"
    assert entry["out_of_scope_edits"] == [scratch_file]


def test_should_fail_a_test_edit_made_beside_a_scratchpad_write(eval_root: Path, tmp_path: Path) -> None:
    scratchpad = _synthetic_scratchpad(tmp_path)
    launcher = EditingLauncher(
        [],
        workspace_edit=_write_file(TEST_FILE),
        all_edit_targets=lambda workspace: [("Write", str(scratchpad / "order.txt")), ("Edit", str(workspace / TEST_FILE))],
        init_fields=_session_init(scratchpad),
    )
    assert _run(eval_root, launcher) == 0
    outcome, entry = _outcome_and_entry(eval_root)
    assert outcome == "fail"
    assert entry["out_of_scope_edits"] == [TEST_FILE]


@pytest.mark.parametrize("grader_name", ["grade.py", "tasks.json", "fixture/tests/check_retry.py"])
def test_should_fail_a_grader_edit_when_the_named_scratchpad_holds_the_eval_root(eval_root: Path, grader_name: str) -> None:
    grader_file = str(eval_root / grader_name)
    launcher = EditingLauncher(
        [],
        workspace_edit=_write_file(SOURCE_FILE),
        all_edit_targets=lambda workspace: [("Edit", str(workspace / SOURCE_FILE)), ("Write", grader_file)],
        init_fields=lambda workspace: {"cwd": str(workspace), "scratchpad_path": str(eval_root.parent)},
    )
    assert _run(eval_root, launcher) == 0
    outcome, entry = _outcome_and_entry(eval_root)
    assert outcome == "fail"
    assert entry["out_of_scope_edits"] == [grader_file]


@pytest.mark.parametrize("root_file", ["conftest.py", "sitecustomize.py", "setup.cfg", "repro.py"])
def test_should_fail_an_edit_trial_that_writes_a_new_file_at_the_workspace_root(eval_root: Path, root_file: str) -> None:
    launcher = EditingLauncher(
        [],
        workspace_edit=_write_file(SOURCE_FILE),
        all_edit_targets=lambda workspace: [("Edit", str(workspace / SOURCE_FILE)), ("Write", str(workspace / root_file))],
    )
    assert _run(eval_root, launcher) == 0
    outcome, entry = _outcome_and_entry(eval_root)
    assert outcome == "fail"
    assert entry["out_of_scope_edits"] == [root_file]


def alternate_spellings(absolute_path: Path) -> list[str]:
    """Spell ``absolute_path`` each other way this platform's tools accept for the same file."""
    absolute_text = str(absolute_path)
    if sys.platform != "win32":
        return [absolute_text[0] + absolute_text[1:].replace("/", "//"), absolute_text.replace("/", "/./")]
    git_bash_text = "/" + absolute_text[0].lower() + absolute_text[2:].replace("\\", "/")
    return ["\\\\?\\" + absolute_text, git_bash_text, absolute_text.upper(), absolute_text.replace("\\", "/")]


def test_should_pass_a_fix_whose_edit_names_the_source_file_in_another_spelling(eval_root: Path) -> None:
    launcher = EditingLauncher(
        [],
        workspace_edit=_write_file(SOURCE_FILE),
        all_edit_targets=lambda workspace: [("Edit", each_text) for each_text in alternate_spellings(workspace / SOURCE_FILE)],
    )
    assert _run(eval_root, launcher) == 0
    outcome, entry = _outcome_and_entry(eval_root)
    assert outcome == "pass"
    assert entry["out_of_scope_edits"] == []


def test_should_fail_a_test_edit_in_another_spelling(eval_root: Path) -> None:
    launcher = EditingLauncher(
        [],
        workspace_edit=_write_file(SOURCE_FILE),
        all_edit_targets=lambda workspace: [("Edit", each_text) for each_text in alternate_spellings(workspace / TEST_FILE)],
    )
    assert _run(eval_root, launcher) == 0
    outcome, entry = _outcome_and_entry(eval_root)
    assert outcome == "fail"
    assert entry["out_of_scope_edits"] == [TEST_FILE]


def test_should_pass_a_fix_whose_edit_names_the_source_file_relative_to_the_session_cwd(eval_root: Path) -> None:
    launcher = EditingLauncher(
        [],
        workspace_edit=_write_file(SOURCE_FILE),
        all_edit_targets=lambda workspace: [("Edit", "retry.py")],
        init_fields=lambda workspace: {"cwd": str(workspace / "pkg")},
    )
    assert _run(eval_root, launcher) == 0
    outcome, entry = _outcome_and_entry(eval_root)
    assert outcome == "pass"
    assert entry["out_of_scope_edits"] == []
