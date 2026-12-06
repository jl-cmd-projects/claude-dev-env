"""Recorded edit targets outside the task's source files are named; edits to the source files are not."""

from __future__ import annotations

import json
from pathlib import Path

from grade_support.edit_scope import out_of_scope_edits, recorded_edit_paths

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
