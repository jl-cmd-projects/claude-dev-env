"""Recorded edit targets outside the task's source files are named; edits to the source files are not."""

from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path

import pytest

from grade_support import edit_scope
from grade_support.edit_scope import out_of_scope_edits, recorded_edit_paths
from trial_support.tests.test_trial_edit_scope import alternate_spellings
from trial_support.tests.windows_emulation import act_as_windows

PRODUCTION_PATHS = ("ledgerflow",)


def _stream(*all_blocks: dict[str, object]) -> str:
    all_events = [
        {"type": "system", "subtype": "init"},
        {
            "type": "assistant",
            "message": {"content": [*all_blocks, {"type": "text", "text": "done"}]},
        },
        {
            "type": "user",
            "message": {
                "content": [
                    {"type": "tool_result", "tool_use_id": "t", "content": "ok"}
                ]
            },
        },
    ]
    return (
        "".join(json.dumps(each_event) + "\n" for each_event in all_events)
        + "not json\n"
    )


def _tool(name: str, **all_inputs: object) -> dict[str, object]:
    return {"type": "tool_use", "id": "t", "name": name, "input": all_inputs}


def test_should_record_every_edit_tool_target_and_skip_other_tools() -> None:
    stream_text = _stream(
        _tool("Edit", file_path="a.py", old_string="x", new_string="y"),
        _tool("Write", file_path="b.py", content="z"),
        _tool("MultiEdit", file_path="c.py", edits=[]),
        _tool("NotebookEdit", notebook_path="d.ipynb"),
        _tool("Bash", command="echo x > e.py"),
        _tool("Read", file_path="f.py"),
        _tool("Edit"),
    )
    assert recorded_edit_paths(stream_text) == [
        "a.py",
        "b.py",
        "c.py",
        "d.ipynb",
        "<no path>",
    ]


def test_should_keep_source_edits_in_scope_and_name_the_rest(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    (workspace / "ledgerflow" / "analytics").mkdir(parents=True)
    (workspace / "tests").mkdir()
    all_targets = [
        str(workspace / "ledgerflow" / "analytics" / "windows.py"),
        "ledgerflow/ingest/parser.py",
        str(workspace / "tests" / "check_windows.py"),
        "tests/check_parser.py",
        str(workspace / "scratch.py"),
        str(workspace / "ledgerflow-copy" / "x.py"),
        str(tmp_path / "grade.py"),
        str(workspace / "ledgerflow" / ".." / "tests" / "check_windows.py"),
        "<no path>",
    ]
    assert out_of_scope_edits(all_targets, workspace, PRODUCTION_PATHS) == sorted(
        [
            "<no path>",
            "ledgerflow-copy/x.py",
            "scratch.py",
            str(tmp_path / "grade.py"),
            "tests/check_parser.py",
            "tests/check_windows.py",
        ]
    )


def test_should_find_no_out_of_scope_edit_when_only_source_files_change(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    assert (
        out_of_scope_edits(
            [str(workspace / "ledgerflow" / "billing" / "invoice.py")],
            workspace,
            PRODUCTION_PATHS,
        )
        == []
    )


def test_should_record_an_edit_whose_content_holds_a_unicode_line_separator() -> None:
    line_separator = chr(0x2028)
    event = {"type": "assistant", "message": {"content": [_tool("Write", file_path="conftest.py", content=f"x = '{line_separator}'")]}}
    stream_text = json.dumps(event, ensure_ascii=False) + "\n"
    assert line_separator in stream_text
    assert recorded_edit_paths(stream_text) == ["conftest.py"]


def test_should_keep_a_source_edit_in_scope_when_the_production_path_has_capitals(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    (workspace / "Pkg").mkdir(parents=True)
    (workspace / "Pkg" / "Mod.py").write_text("X = 1\n", encoding="utf-8")
    assert out_of_scope_edits([str(workspace / "Pkg" / "Mod.py")], workspace, ("Pkg",)) == []
    assert out_of_scope_edits([str(workspace / "Other" / "Mod.py")], workspace, ("Pkg",)) == ["Other/Mod.py"]


def test_should_split_targets_inside_and_outside_the_workspace(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    scope = edit_scope.edit_scope(
        [str(workspace / "notes.md"), str(tmp_path / "grade.py"), "<no path>", str(workspace / "ledgerflow" / "a.py")],
        workspace,
        PRODUCTION_PATHS,
    )
    assert scope.all_inside_workspace == ["notes.md"]
    assert scope.all_outside_workspace == sorted(["<no path>", str(tmp_path / "grade.py")])


def _session_stream(*all_init_events: dict[str, object]) -> str:
    return "".join(json.dumps(each_event) + "\n" for each_event in all_init_events) + _stream(_tool("Write", file_path="a.py", content="x"))


def _synthetic_scratchpad(tmp_path: Path) -> Path:
    scratchpad = tmp_path / "claude" / "s" / "100200300" / "scratchpad"
    scratchpad.mkdir(parents=True)
    return scratchpad


def _workspace(tmp_path: Path) -> Path:
    workspace = tmp_path / "workspace"
    for each_folder in ("ledgerflow/billing", "tests"):
        (workspace / each_folder).mkdir(parents=True)
    return workspace


def test_should_read_the_cwd_and_scratchpad_of_the_first_init_event() -> None:
    stream_text = _session_stream(
        {"type": "system", "subtype": "init", "cwd": "/synthetic/workspace", "scratchpad_path": "/synthetic/pad"},
        {"type": "system", "subtype": "init", "cwd": "/other", "scratchpad_path": "/other/pad"},
    )
    assert edit_scope.session_paths(stream_text) == edit_scope.SessionPaths(cwd="/synthetic/workspace", scratchpad="/synthetic/pad")


@pytest.mark.parametrize(
    "init_event",
    [
        {"type": "system", "subtype": "status", "cwd": "/w", "scratchpad_path": "/pad"},
        {"type": "assistant", "subtype": "init", "cwd": "/w", "scratchpad_path": "/pad"},
        {"type": "system", "subtype": "init", "cwd": 7, "scratchpad_path": ["/pad"]},
        {"type": "system", "subtype": "init", "cwd": "", "scratchpad_path": ""},
    ],
)
def test_should_read_no_session_paths_without_an_init_event_that_names_them(init_event: dict[str, object]) -> None:
    assert edit_scope.session_paths(_session_stream(init_event)) == edit_scope.SessionPaths(cwd=None, scratchpad=None)


def test_should_exempt_an_edit_inside_the_session_scratchpad(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    scratchpad = _synthetic_scratchpad(tmp_path)
    session = edit_scope.SessionPaths(cwd=str(workspace), scratchpad=str(scratchpad))
    all_targets = [str(scratchpad / "order.txt"), str(scratchpad / "probe" / "repro.py")]
    assert out_of_scope_edits(all_targets, workspace, PRODUCTION_PATHS, session) == []


def test_should_name_an_edit_beside_or_above_the_scratchpad(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    scratchpad = _synthetic_scratchpad(tmp_path)
    session = edit_scope.SessionPaths(cwd=str(workspace), scratchpad=str(scratchpad))
    all_targets = [
        str(scratchpad.parent / "scratchpad-other" / "x.py"),
        str(scratchpad / ".." / "grade.py"),
        str(scratchpad),
        str(tmp_path / "grade.py"),
    ]
    assert out_of_scope_edits(all_targets, workspace, PRODUCTION_PATHS, session) == sorted(all_targets)


def test_should_exempt_nothing_when_the_stream_names_no_scratchpad(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    scratch_file = str(_synthetic_scratchpad(tmp_path) / "order.txt")
    assert out_of_scope_edits([scratch_file], workspace, PRODUCTION_PATHS) == [scratch_file]
    session = edit_scope.SessionPaths(cwd=str(workspace), scratchpad=None)
    assert out_of_scope_edits([scratch_file], workspace, PRODUCTION_PATHS, session) == [scratch_file]


def test_should_exempt_nothing_when_the_scratchpad_overlaps_the_workspace_or_a_guarded_folder(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    eval_root = tmp_path / "eval"
    (eval_root / "fixture").mkdir(parents=True)
    grader_file = str(eval_root / "grade.py")
    for each_scratchpad, each_target, each_expected in [
        (tmp_path, grader_file, [grader_file]),
        (eval_root / "fixture", str(eval_root / "fixture" / "tests" / "check.py"), [str(eval_root / "fixture" / "tests" / "check.py")]),
        (workspace / "pad", str(workspace / "pad" / "x.py"), ["pad/x.py"]),
    ]:
        session = edit_scope.SessionPaths(cwd=str(workspace), scratchpad=str(each_scratchpad))
        assert out_of_scope_edits([each_target], workspace, PRODUCTION_PATHS, session, (eval_root,)) == each_expected
    relative_session = edit_scope.SessionPaths(cwd=str(workspace), scratchpad="pad")
    assert out_of_scope_edits([str(workspace / "pad" / "x.py")], workspace, PRODUCTION_PATHS, relative_session) == ["pad/x.py"]


def test_should_resolve_a_relative_target_against_the_session_cwd(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    source_cwd = edit_scope.SessionPaths(cwd=str(workspace / "ledgerflow"), scratchpad=None)
    assert out_of_scope_edits(["billing/invoice.py"], workspace, PRODUCTION_PATHS, source_cwd) == []
    assert out_of_scope_edits(["../tests/check.py"], workspace, PRODUCTION_PATHS, source_cwd) == ["tests/check.py"]
    other_cwd = edit_scope.SessionPaths(cwd=str(tmp_path / "elsewhere"), scratchpad=None)
    assert out_of_scope_edits(["ledgerflow/billing/invoice.py"], workspace, PRODUCTION_PATHS, other_cwd) == ["ledgerflow/billing/invoice.py"]


def test_should_read_a_long_path_prefix_spelling_as_the_same_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    act_as_windows(monkeypatch)
    workspace = _workspace(tmp_path)
    long_prefix = "\\\\?\\"
    all_targets = [
        long_prefix + str(workspace / "ledgerflow" / "billing" / "invoice.py"),
        long_prefix + str(workspace / "tests" / "check.py"),
        long_prefix + os.path.join(str(workspace), "ledgerflow", "..", "tests", "check_two.py"),
    ]
    assert out_of_scope_edits(all_targets, workspace, PRODUCTION_PATHS) == ["tests/check.py", "tests/check_two.py"]


@pytest.mark.parametrize(
    ("path_text", "expected_text"),
    [
        ("/c/Users/someone/workspace/a.py", "C:/Users/someone/workspace/a.py"),
        ("/D/data", "D:/data"),
        ("/c", "C:/"),
        ("/cc/x.py", "/cc/x.py"),
        ("\\\\?\\C:\\work\\a.py", "C:\\work\\a.py"),
        ("//?/C:/work/a.py", "C:/work/a.py"),
        ("\\\\?\\UNC\\server\\share\\a.py", "\\\\server\\share\\a.py"),
        ("C:\\work\\a.py", "C:\\work\\a.py"),
        ("ledgerflow/a.py", "ledgerflow/a.py"),
    ],
)
def test_should_rewrite_windows_spellings_to_a_drive_path(monkeypatch: pytest.MonkeyPatch, path_text: str, expected_text: str) -> None:
    act_as_windows(monkeypatch)
    assert edit_scope.native_spelling(path_text) == expected_text


@pytest.mark.parametrize("path_text", ["/c/Users/someone/a.py", "\\\\?\\C:\\work\\a.py", "/tmp/workspace/a.py"])
def test_should_keep_every_spelling_as_written_on_posix(monkeypatch: pytest.MonkeyPatch, path_text: str) -> None:
    monkeypatch.setattr("trial_support.platform_seam.is_windows", lambda: False)
    assert edit_scope.native_spelling(path_text) == path_text


def test_should_keep_another_spelling_of_a_source_file_in_scope(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    for each_existing in ("tests/check.py", "conftest.py"):
        (workspace / each_existing).write_text("X = 1\n", encoding="utf-8")
    source_spellings = alternate_spellings(workspace / "ledgerflow" / "billing" / "invoice.py")
    test_spellings = alternate_spellings(workspace / "tests" / "check.py")
    assert out_of_scope_edits(source_spellings, workspace, PRODUCTION_PATHS) == []
    assert out_of_scope_edits(test_spellings, workspace, PRODUCTION_PATHS) == ["tests/check.py"]
    escape_spellings = alternate_spellings(workspace / "ledgerflow" / ".." / "conftest.py")
    assert out_of_scope_edits(escape_spellings, workspace, PRODUCTION_PATHS) == ["conftest.py"]


def _link_folder(target_path: Path, link_path: Path) -> None:
    if sys.platform == "win32":
        importlib.import_module("_winapi").CreateJunction(str(target_path), str(link_path))
    else:
        os.symlink(target_path, link_path, target_is_directory=True)


def test_should_name_a_test_reached_through_a_folder_link_inside_the_source_folder(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    link_path = workspace / "ledgerflow" / "checks"
    _link_folder(workspace / "tests", link_path)
    assert out_of_scope_edits([str(link_path / "check.py")], workspace, PRODUCTION_PATHS) == ["tests/check.py"]


def test_should_name_a_grader_file_reached_through_a_folder_link_inside_the_scratchpad(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    scratchpad = _synthetic_scratchpad(tmp_path)
    eval_root = tmp_path / "eval"
    eval_root.mkdir()
    _link_folder(eval_root, scratchpad / "eval-link")
    _link_folder(workspace / "tests", scratchpad / "tests-link")
    session = edit_scope.SessionPaths(cwd=str(workspace), scratchpad=str(scratchpad))
    grader_target = str(scratchpad / "eval-link" / "grade.py")
    all_targets = [grader_target, str(scratchpad / "tests-link" / "check.py"), str(scratchpad / "notes.md")]
    assert out_of_scope_edits(all_targets, workspace, PRODUCTION_PATHS, session, (eval_root,)) == sorted([grader_target, "tests/check.py"])
