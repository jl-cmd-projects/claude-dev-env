"""Check the Codex and Antigravity readers of the files a session said it edited."""

from __future__ import annotations

import json

from harness_extractors.edit_targets import antigravity_edit_targets, codex_edit_targets

NO_PATH = "<no path>"


def _jsonl(*all_events: object) -> str:
    return "".join(json.dumps(each_event) + "\n" for each_event in all_events)


def _file_change(event_type: str, all_changes: object) -> dict[str, object]:
    return {
        "type": event_type,
        "item": {"id": "item_1", "type": "file_change", "changes": all_changes},
    }


def should_list_every_codex_file_change_path_once() -> None:
    stream_text = _jsonl(
        _file_change("item.started", [{"path": "ledgerflow/a.py", "kind": "update"}]),
        _file_change(
            "item.completed",
            [
                {"path": "ledgerflow/a.py", "kind": "update"},
                {"path": "tests/check.py", "kind": "add"},
            ],
        ),
        {
            "type": "item.completed",
            "item": {"type": "command_execution", "command": "echo > x"},
        },
    )
    assert codex_edit_targets(stream_text) == ["ledgerflow/a.py", "tests/check.py"]


def should_read_an_empty_codex_changes_list_as_no_edit() -> None:
    assert codex_edit_targets(_jsonl(_file_change("item.completed", []))) == []


def should_name_no_path_for_a_codex_change_it_cannot_read() -> None:
    stream_text = _jsonl(
        _file_change("item.completed", None),
        _file_change("item.completed", [{"kind": "add"}, "x"]),
    )
    assert codex_edit_targets(stream_text) == [NO_PATH]


def should_skip_lines_that_are_not_json_objects() -> None:
    stream_text = "not json\n[1, 2]\n" + _jsonl(
        _file_change("item.completed", [{"path": "a.py"}])
    )
    assert codex_edit_targets(stream_text) == ["a.py"]


def _agy_step(tool_name: str, all_parameters: object) -> dict[str, object]:
    return {
        "event": "step_update",
        "step_update": {
            "step_index": 4,
            "tool_name": tool_name,
            "tool_info": {"name": tool_name, "parameters": all_parameters},
        },
    }


def should_list_the_path_parameters_of_every_antigravity_edit_tool() -> None:
    stream_text = _jsonl(
        _agy_step(
            "write_to_file", {"TargetFile": "C:/w/tests/check.py", "CodeContent": "x"}
        ),
        _agy_step("replace_file_content", {"TargetFile": "C:/w/ledgerflow/a.py"}),
        _agy_step("notebook_edit", {"AbsolutePath": "C:/w/n.ipynb"}),
        _agy_step("read_file", {"Path": "C:/w/README.md"}),
        _agy_step("run_command", {"CommandLine": "echo > C:/w/x"}),
    )
    assert antigravity_edit_targets(stream_text) == [
        "C:/w/tests/check.py",
        "C:/w/ledgerflow/a.py",
        "C:/w/n.ipynb",
    ]


def should_name_no_path_for_an_antigravity_edit_without_a_path_parameter() -> None:
    stream_text = _jsonl(
        _agy_step("sed_file", {"Expression": "s/a/b/"}),
        _agy_step("multi_replace_file_content", None),
    )
    assert antigravity_edit_targets(stream_text) == [NO_PATH]
