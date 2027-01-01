import json
from pathlib import Path

import pytest

from open_tasks_transcript import (
    TaskItem,
    advanced_items,
    claude_prompt_text,
    codex_plan_items,
    codex_prompt_text,
    is_assistant_record,
    is_codex_read_call,
    is_codex_work_call,
    is_read_tool_name,
    is_work_tool_name,
    merged_todo_items,
    parsed_object,
    replayed_transcript,
    send_call_file_paths,
    unwrapped_tool_call,
)


def tool_listing_attachment(all_attachment_fields: dict[str, object]) -> dict[str, object]:
    return {"type": "attachment", "attachment": all_attachment_fields}


@pytest.mark.parametrize(
    ("all_records", "expected_lists_no_tracker_tool"),
    [
        (
            [
                tool_listing_attachment({"type": "prompt_snapshot", "tools": [{"name": "Bash"}]}),
                tool_listing_attachment({"type": "deferred_tools_delta", "addedNames": ["WebSearch"]}),
            ],
            True,
        ),
        (
            [
                tool_listing_attachment({"type": "prompt_snapshot", "tools": [{"name": "Bash"}]}),
                tool_listing_attachment({"type": "deferred_tools_delta", "addedNames": ["TaskCreate"]}),
                tool_listing_attachment({"type": "deferred_tools_delta", "addedNames": []}),
            ],
            False,
        ),
        ([tool_listing_attachment({"type": "deferred_tools_delta", "addedNames": ["WebSearch"]})], False),
        ([], False),
    ],
    ids=["listings-without-tracker", "tracker-in-an-earlier-delta", "no-inline-listing", "no-listing"],
)
def test_should_note_a_session_that_lists_no_tracker_tool(
    tmp_path: Path, all_records: list[dict[str, object]], expected_lists_no_tracker_tool: bool
) -> None:
    replay = replayed_transcript(str(write_transcript(tmp_path / "s.jsonl", all_records)))
    assert replay.lists_no_tracker_tool is expected_lists_no_tracker_tool


def write_transcript(transcript_path: Path, all_records: list[dict[str, object]]) -> Path:
    transcript_path.write_text("\n".join(json.dumps(each_record) for each_record in all_records), encoding="utf-8")
    return transcript_path


def dynamic_todo_record(all_todos: list[dict[str, str]], is_merge: bool) -> dict[str, object]:
    tool_use = {
        "type": "tool_use",
        "name": "CallDynamicTool",
        "input": {"namespace": "cursor", "toolName": "TodoWrite", "arguments": {"merge": is_merge, "todos": all_todos}},
    }
    return {"role": "assistant", "message": {"content": [tool_use]}}


def test_should_unwrap_a_call_dynamic_tool_todo_write_call() -> None:
    all_arguments = {"merge": False, "todos": []}
    wrapped_input = {"namespace": "cursor", "toolName": "TodoWrite", "arguments": all_arguments}
    assert unwrapped_tool_call("CallDynamicTool", wrapped_input) == ("TodoWrite", all_arguments)
    assert unwrapped_tool_call("Read", wrapped_input) == ("Read", wrapped_input)
    assert unwrapped_tool_call("CallDynamicTool", {"toolName": "TodoWrite"}) == ("CallDynamicTool", {"toolName": "TodoWrite"})


def test_should_replay_cursor_dynamic_todo_writes_as_tracker_calls(tmp_path: Path) -> None:
    all_first_todos = [
        {"id": "1", "content": "write hello.txt", "status": "in_progress"},
        {"id": "2", "content": "rotate the deploy key", "status": "pending"},
    ]
    transcript_path = write_transcript(
        tmp_path / "cursor.jsonl",
        [
            dynamic_todo_record(all_first_todos, False),
            dynamic_todo_record([{"id": "1", "content": "write hello.txt", "status": "completed"}], True),
            {"role": "assistant", "message": {"content": [{"type": "text", "text": "Done."}]}},
            {"type": "turn_ended", "status": "success"},
        ],
    )
    replay = replayed_transcript(str(transcript_path))
    assert replay.items() == [
        TaskItem("1", "write hello.txt", "completed"),
        TaskItem("2", "rotate the deploy key", "pending"),
    ]
    assert replay.has_turn_tracker_write is True
    assert replay.has_turn_work_tool is False


def test_should_keep_a_record_whose_text_holds_an_unescaped_line_separator(tmp_path: Path) -> None:
    bash_call = {"type": "tool_use", "id": "b1", "name": "Bash", "input": {"command": "ls"}}
    all_records = [
        {"type": "user", "message": {"role": "user", "content": "Check the open pull requests"}},
        {"type": "assistant", "message": {"content": [bash_call]}},
        {"type": "user", "message": {"role": "user", "content": "Now list what is left\u2028and\x85thanks"}},
    ]
    transcript_path = tmp_path / "claude.jsonl"
    transcript_path.write_text(
        "\n".join(json.dumps(each_record, ensure_ascii=False) for each_record in all_records), encoding="utf-8"
    )
    replay = replayed_transcript(str(transcript_path))
    assert replay.turn_prompt_text == "Now list what is left\u2028and\x85thanks"
    assert replay.has_turn_read_tool is False


def test_should_read_a_transcript_that_ends_in_half_a_character(tmp_path: Path) -> None:
    prompt_record = {"type": "user", "message": {"role": "user", "content": "Export the APKs"}}
    transcript_path = tmp_path / "claude.jsonl"
    transcript_path.write_bytes(json.dumps(prompt_record).encode("utf-8") + b"\n{\"type\": \"assistant\", \"text\": \"\xc3")
    replay = replayed_transcript(str(transcript_path))
    assert replay.turn_prompt_text == "Export the APKs"


def test_should_start_a_new_turn_at_each_prompt_and_reset_its_flags(tmp_path: Path) -> None:
    bash_call = {"type": "tool_use", "id": "b1", "name": "Bash", "input": {"command": "ls"}}
    transcript_path = write_transcript(
        tmp_path / "claude.jsonl",
        [
            {"type": "user", "message": {"role": "user", "content": "Write the gate"}},
            dynamic_todo_record([{"id": "1", "content": "Write the gate", "status": "in_progress"}], False),
            {"type": "user", "message": {"role": "user", "content": "Export the APKs"}},
            {"type": "assistant", "message": {"content": [bash_call]}},
        ],
    )
    replay = replayed_transcript(str(transcript_path))
    assert replay.turn_prompt_text == "Export the APKs"
    assert replay.has_turn_work_tool is True
    assert replay.has_turn_tracker_write is False


def test_should_not_count_a_question_card_lookup_or_title_call_as_work(tmp_path: Path) -> None:
    all_non_work_calls = [
        {"type": "tool_use", "id": f"n{each_index}", "name": each_name, "input": {}}
        for each_index, each_name in enumerate(
            ["AskUserQuestion", "ToolSearch", "TaskList", "TaskGet", "mcp__claude-code-remote__set_session_title"]
        )
    ]
    transcript_path = write_transcript(
        tmp_path / "claude.jsonl",
        [
            {"type": "user", "message": {"role": "user", "content": "Export the APKs"}},
            {"type": "assistant", "message": {"content": all_non_work_calls}},
        ],
    )
    replay = replayed_transcript(str(transcript_path))
    assert replay.has_turn_work_tool is False
    assert replay.has_turn_tracker_write is False


@pytest.mark.parametrize(
    ("record", "expected_text"),
    [
        ({"type": "user", "message": {"role": "user", "content": "Export the APKs"}}, "Export the APKs"),
        ({"type": "user", "message": {"content": [{"type": "text", "text": "Fix it"}]}}, "Fix it"),
        ({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "b1"}]}}, None),
        ({"type": "user", "isMeta": True, "message": {"content": "Stop hook feedback: hold"}}, None),
        ({"type": "user", "message": {"content": "Stop hook feedback:\nhold"}}, None),
        ({"type": "assistant", "message": {"content": "Done."}}, None),
    ],
)
def test_should_read_prompt_text_only_from_a_record_that_starts_a_turn(
    record: dict[str, object], expected_text: str | None
) -> None:
    assert claude_prompt_text(record) == expected_text


def test_should_read_codex_user_message_text() -> None:
    user_message = {
        "type": "response_item",
        "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Ship it"}]},
    }
    assistant_message = {"type": "response_item", "payload": {"type": "message", "role": "assistant", "content": "ok"}}
    assert codex_prompt_text(user_message) == "Ship it"
    assert codex_prompt_text(assistant_message) is None


def test_should_count_codex_tool_calls_other_than_the_plan_as_work() -> None:
    def codex_call(call_type: str, tool_name: str) -> dict[str, object]:
        return {"type": "response_item", "payload": {"type": call_type, "name": tool_name}}

    assert is_codex_work_call(codex_call("function_call", "shell")) is True
    assert is_codex_work_call(codex_call("local_shell_call", "")) is True
    assert is_codex_work_call(codex_call("function_call", "update_plan")) is False
    assert is_codex_work_call(codex_call("function_call", "request_user_input")) is False
    assert is_codex_work_call(codex_call("function_call", "request_user_input_async")) is False
    assert is_codex_work_call({"type": "user", "payload": {"type": "function_call"}}) is False


def test_should_not_count_a_codex_title_call_as_work() -> None:
    title_call = {"type": "response_item", "payload": {"type": "function_call", "name": "mcp__session__set_session_title"}}
    assert is_codex_work_call(title_call) is False


def test_should_treat_question_cards_and_the_title_tool_as_non_work() -> None:
    assert is_work_tool_name("Bash") is True
    assert is_work_tool_name(None) is True
    assert is_work_tool_name("mcp__hearthbot__ask_decision") is False
    assert is_work_tool_name("mcp__hearthbot__request_decision") is False
    assert is_work_tool_name("mcp__ccd_session__set_session_title") is False


def test_should_recognize_an_assistant_record_by_type_role_or_message_role() -> None:
    assert is_assistant_record({"type": "assistant"}) is True
    assert is_assistant_record({"role": "assistant"}) is True
    assert is_assistant_record({"message": {"role": "assistant"}}) is True
    assert is_assistant_record({"type": "user", "message": {"role": "user"}}) is False


def test_should_parse_only_json_objects() -> None:
    assert parsed_object('{"a": 1}') == {"a": 1}
    assert parsed_object("[1]") is None
    assert parsed_object("not json") is None


def test_should_parse_text_nested_past_the_recursion_limit_as_no_object() -> None:
    assert parsed_object("[" * 100_000) is None
    assert parsed_object('{"a": ' * 100_000) is None


def test_should_replay_the_readable_records_and_skip_unreadable_transcripts(tmp_path: Path) -> None:
    prompt_record = {"type": "user", "message": {"role": "user", "content": "Export the APKs"}}
    transcript_path = tmp_path / "mixed.jsonl"
    transcript_path.write_bytes(b"not json\n[1, 2]\n\xff\xfe\n" + json.dumps(prompt_record).encode("utf-8") + b"\n")
    assert replayed_transcript(str(transcript_path)).turn_prompt_text == "Export the APKs"
    missing_replay = replayed_transcript(str(tmp_path / "missing.jsonl"))
    assert missing_replay.items() is None
    assert missing_replay.turn_prompt_text == ""
    assert replayed_transcript(None).items() is None


def test_should_merge_todo_updates_by_id_advance_the_plan_and_read_a_codex_plan() -> None:
    all_earlier_items = [TaskItem("1", "Write the gate", "in_progress"), TaskItem("2", "Open the PR", "pending")]
    all_merged_items = merged_todo_items(all_earlier_items, [{"id": "1", "status": "completed"}, {"id": "3", "content": "Tag it"}])
    assert all_merged_items == [
        TaskItem("1", "Write the gate", "completed"),
        TaskItem("2", "Open the PR", "pending"),
        TaskItem("3", "Tag it", ""),
    ]
    assert advanced_items(all_earlier_items) == [
        TaskItem("1", "Write the gate", "completed"),
        TaskItem("2", "Open the PR", "in_progress"),
    ]
    plan_arguments = json.dumps({"plan": [{"step": "Port parser", "status": "completed"}, "skip", {"step": "Run tests"}]})
    plan_record = {"type": "response_item", "payload": {"type": "function_call", "name": "update_plan", "arguments": plan_arguments}}
    assert codex_plan_items(plan_record) == [
        TaskItem("1", "Port parser", "completed", is_position_id=True),
        TaskItem("2", "Run tests", "", is_position_id=True),
    ]
    assert codex_plan_items({"type": "response_item", "payload": {"type": "function_call", "name": "shell"}}) is None


def ccd_plan_record(all_plan_input: dict[str, object], record_type: str = "assistant") -> dict[str, object]:
    tool_use = {"type": "tool_use", "id": "p1", "name": "mcp__ccd_turn__update_plan", "input": all_plan_input}
    return {"type": record_type, "timestamp": "2026-01-01T00:00:00.000Z", "message": {"content": [tool_use]}}


def plan_statuses(transcript_path: Path) -> list[tuple[str, str]]:
    all_items = replayed_transcript(str(transcript_path)).items() or []
    return [(each_item.subject, each_item.status) for each_item in all_items]


def test_should_replay_ccd_turn_advance_once_and_skip_request_blob_copies(tmp_path: Path) -> None:
    all_items = [
        {"content": "Read the gate", "status": "in_progress"},
        {"content": "Write the tests", "status": "pending"},
        {"content": "Open the PR", "status": "pending"},
    ]
    transcript_path = write_transcript(
        tmp_path / "ccd.jsonl",
        [
            ccd_plan_record({"items": all_items, "scope": "first_task"}),
            ccd_plan_record({"advance": True}),
            ccd_plan_record({"advance": True}, record_type="api-request-blob"),
        ],
    )
    assert plan_statuses(transcript_path) == [
        ("Read the gate", "completed"),
        ("Write the tests", "in_progress"),
        ("Open the PR", "pending"),
    ]


def test_should_replay_a_task_rename_and_description_only_after_the_update_succeeds(tmp_path: Path) -> None:
    def task_call(tool_name: str, all_input: dict[str, object], tool_use_id: str) -> dict[str, object]:
        tool_block = {"type": "tool_use", "id": tool_use_id, "name": tool_name, "input": all_input}
        return {"type": "assistant", "message": {"role": "assistant", "content": [tool_block]}}

    def task_result(result_text: str, tool_use_id: str, is_error: bool = False) -> dict[str, object]:
        result_block = {"type": "tool_result", "tool_use_id": tool_use_id, "content": result_text, "is_error": is_error}
        return {"type": "user", "message": {"role": "user", "content": [result_block]}}

    all_records = [
        task_call("TaskCreate", {"subject": "Ship 8590", "description": "Waiting for tests."}, "c1"),
        task_result("Task #1 created successfully", "c1"),
        task_call("TaskUpdate", {"taskId": "1", "subject": "Ship 8591"}, "u1"),
        task_result("Updated task #1", "u1"),
        task_call("TaskUpdate", {"taskId": "1", "description": "Merged."}, "u2"),
        task_result("Permission denied", "u2", is_error=True),
    ]
    replay = replayed_transcript(str(write_transcript(tmp_path / "t.jsonl", all_records)))
    assert [(each.subject, each.description) for each in replay.items() or []] == [("Ship 8591", "Waiting for tests.")]


def test_should_carry_unfinished_items_after_the_replacing_list(tmp_path: Path) -> None:
    first_items = [
        {"content": "Export the OneUI8 APK", "status": "in_progress"},
        {"content": "Submit both APKs", "status": "pending"},
        {"content": "Find the rows", "status": "completed"},
    ]
    transcript_path = write_transcript(
        tmp_path / "ccd.jsonl",
        [
            ccd_plan_record({"items": first_items, "scope": "first_task"}),
            ccd_plan_record({"scope": "continuation", "items": [{"content": "Set rows in Neon", "status": "in_progress"}]}),
        ],
    )
    assert plan_statuses(transcript_path) == [
        ("Set rows in Neon", "in_progress"),
        ("Export the OneUI8 APK", "in_progress"),
        ("Submit both APKs", "pending"),
    ]


def test_should_point_done_and_start_indices_at_the_tools_own_items(tmp_path: Path) -> None:
    transcript_path = write_transcript(
        tmp_path / "ccd.jsonl",
        [
            ccd_plan_record({"items": [{"content": "Alpha", "status": "pending"}], "scope": "first_task"}),
            ccd_plan_record(
                {
                    "items": [{"content": "Beta", "status": "in_progress"}, {"content": "Gamma", "status": "pending"}],
                    "scope": "continuation",
                }
            ),
            ccd_plan_record({"done": [1, 3], "start": 2}),
        ],
    )
    assert plan_statuses(transcript_path) == [
        ("Beta", "completed"),
        ("Gamma", "in_progress"),
        ("Alpha", "pending"),
    ]


def test_should_let_a_later_list_close_a_carried_item_by_subject(tmp_path: Path) -> None:
    transcript_path = write_transcript(
        tmp_path / "ccd.jsonl",
        [
            ccd_plan_record({"items": [{"content": "Alpha", "status": "pending"}], "scope": "first_task"}),
            ccd_plan_record({"items": [{"content": "Beta", "status": "pending"}], "scope": "continuation"}),
            ccd_plan_record(
                {
                    "items": [{"content": "Beta", "status": "completed"}, {"content": "alpha", "status": "completed"}],
                    "scope": "continuation",
                }
            ),
        ],
    )
    assert plan_statuses(transcript_path) == [("Beta", "completed"), ("alpha", "completed")]


@pytest.mark.parametrize(
    "tool_name",
    [
        "Bash",
        "Read",
        "WebFetch",
        "Agent",
        "shell",
        "mcp__github__pull_request_read",
        "mcp__claude-code-remote__get_session",
        "ReadMcpResourceTool",
        "ListMcpResourcesTool",
        "mcp__Context7__get-library-docs",
        "mcp__tracker__getIssue",
    ],
)
def test_should_call_a_tool_that_can_read_state_a_read_tool(tool_name: str) -> None:
    assert is_read_tool_name(tool_name) is True


@pytest.mark.parametrize(
    "tool_name",
    [
        "Write",
        "Edit",
        "SendUserFile",
        "TaskList",
        "TaskGet",
        "TaskUpdate",
        "AskUserQuestion",
        "mcp__notes__getaway",
        "mcp__tracker__update_status",
        "mcp__store__update_auth_logs_export",
        "AppendLog",
        "mcp__logs__write_entry",
        "mcp__status-page__publish",
        None,
    ],
)
def test_should_not_call_a_write_a_tracker_or_a_question_tool_a_read_tool(tool_name: object) -> None:
    assert is_read_tool_name(tool_name) is False


def test_should_list_the_files_a_send_user_file_call_sends() -> None:
    assert send_call_file_paths("SendUserFile", {"files": ["a.md", 3, "b.html"]}) == ["a.md", "b.html"]
    assert send_call_file_paths("Write", {"files": ["a.md"]}) == []
    assert send_call_file_paths("SendUserFile", {"files": "a.md"}) == []


def test_should_tell_a_codex_read_call_from_a_codex_write_call() -> None:
    shell_call = {"type": "response_item", "payload": {"type": "function_call", "name": "shell", "arguments": "{}"}}
    patch_call = {"type": "response_item", "payload": {"type": "custom_tool_call", "name": "apply_patch"}}
    local_shell_call = {"type": "response_item", "payload": {"type": "local_shell_call", "action": {"command": ["git", "status"]}}}
    assert is_codex_read_call(shell_call) is True
    assert is_codex_read_call(local_shell_call) is True
    assert is_codex_read_call(patch_call) is False


def test_should_note_a_codex_local_shell_call_as_a_read_of_the_turn(tmp_path: Path) -> None:
    codex_prompt = {
        "type": "response_item",
        "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "what needs me?"}]},
    }
    local_shell_call = {"type": "response_item", "payload": {"type": "local_shell_call", "action": {"command": ["git", "status"]}}}
    patch_call = {"type": "response_item", "payload": {"type": "custom_tool_call", "name": "apply_patch"}}
    read_replay = replayed_transcript(str(write_transcript(tmp_path / "read.jsonl", [codex_prompt, local_shell_call])))
    write_replay = replayed_transcript(str(write_transcript(tmp_path / "write.jsonl", [codex_prompt, patch_call])))
    assert (read_replay.has_turn_work_tool, read_replay.has_turn_read_tool) == (True, True)
    assert (write_replay.has_turn_work_tool, write_replay.has_turn_read_tool) == (True, False)


def assistant_call_record(tool_name: str, all_input_fields: dict[str, object]) -> dict[str, object]:
    tool_use = {"type": "tool_use", "id": tool_name, "name": tool_name, "input": all_input_fields}
    return {"type": "assistant", "message": {"role": "assistant", "content": [tool_use]}}


def test_should_note_the_read_calls_and_sent_files_of_the_current_turn_only(tmp_path: Path) -> None:
    first_prompt = {"type": "user", "message": {"role": "user", "content": "status?"}}
    second_prompt = {"type": "user", "message": {"role": "user", "content": "what needs me?"}}
    all_earlier_records = [
        first_prompt,
        assistant_call_record("Read", {}),
        assistant_call_record("SendUserFile", {"files": ["old.md"]}),
    ]
    earlier_replay = replayed_transcript(str(write_transcript(tmp_path / "a.jsonl", all_earlier_records)))
    all_later_records = [*all_earlier_records, second_prompt, assistant_call_record("SendUserFile", {"files": ["status.md"]})]
    later_replay = replayed_transcript(str(write_transcript(tmp_path / "b.jsonl", all_later_records)))
    assert (earlier_replay.has_turn_read_tool, earlier_replay.turn_sent_file_paths) == (True, ["old.md"])
    assert (later_replay.has_turn_read_tool, later_replay.turn_sent_file_paths) == (False, ["status.md"])


def test_should_key_the_turn_by_its_prompt_uuid_and_keep_it_across_stop_feedback(tmp_path: Path) -> None:
    feedback_text = "Stop hook feedback:\n[command hook 6]: There are uncommitted changes."
    first_prompt = {"type": "user", "uuid": "prompt-1", "message": {"role": "user", "content": "Write the gate"}}
    feedback_record = {"type": "user", "uuid": "feedback-1", "message": {"role": "user", "content": feedback_text}}
    second_prompt = {"type": "user", "uuid": "prompt-2", "message": {"role": "user", "content": "Export the APKs"}}
    first_path = write_transcript(tmp_path / "first.jsonl", [first_prompt, feedback_record])
    first_replay = replayed_transcript(str(first_path))
    assert first_replay.turn_key == "prompt-1"
    assert first_replay.is_codex_turn is False
    assert first_replay.turn_stop_feedback_texts == [feedback_text]
    second_replay = replayed_transcript(str(write_transcript(tmp_path / "second.jsonl", [first_prompt, feedback_record, second_prompt])))
    assert second_replay.turn_key == "prompt-2"
    assert second_replay.turn_stop_feedback_texts == []


def test_should_give_a_codex_turn_no_turn_key(tmp_path: Path) -> None:
    codex_prompt = {"type": "response_item", "payload": {"type": "message", "role": "user", "content": "Export the APKs"}}
    replay = replayed_transcript(str(write_transcript(tmp_path / "rollout.jsonl", [codex_prompt])))
    assert replay.turn_prompt_text == "Export the APKs"
    assert replay.turn_key is None
    assert replay.is_codex_turn is True


@pytest.mark.parametrize(
    ("all_errors", "result_text", "is_asked"),
    [
        ([True], "Needless ask: x", False),
        ([True, False], "x", True),
        ([False], "x", True),
        ([True], "The user doesn't want to proceed with this tool use.", True),
    ],
)
def test_should_count_a_question_card_only_when_one_was_not_refused(
    tmp_path: Path, all_errors: list[bool], result_text: str, is_asked: bool
) -> None:
    all_records: list[dict[str, object]] = []
    for each_position, each_is_error in enumerate(all_errors):
        call_id = f"q{each_position}"
        card_block = {"type": "tool_use", "id": call_id, "name": "AskUserQuestion", "input": {"questions": []}}
        result_block = {"type": "tool_result", "tool_use_id": call_id, "content": result_text, "is_error": each_is_error}
        all_records += [
            {"type": "assistant", "message": {"role": "assistant", "content": [card_block]}},
            {"type": "user", "message": {"role": "user", "content": [result_block]}},
        ]
    replay = replayed_transcript(str(write_transcript(tmp_path / "t.jsonl", all_records)))
    assert replay.has_turn_question_tool is is_asked
