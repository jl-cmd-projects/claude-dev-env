from pathlib import Path

import pytest

import closing_question_round_gate
from closing_question_round_tasks import SessionTasks
from open_tasks_transcript import TaskItem
from hooks_constants.closing_question_round_gate_constants import (
    FOOTER_ENDED_LABEL,
    FOOTER_ENDED_UNNAMED_LINE,
    FOOTER_GAP_LABEL,
    FOOTER_GAP_REASON_LEAD,
    FOOTER_MISSING_REASON_LEAD,
    FOOTER_TASKS_LABEL,
    IN_PROGRESS_TASKS_REASON_LEAD,
)
from test_closing_question_round_gate import (
    held_reason,
    reply_record,
    stop_feedback_record,
    tool_call_record,
    tool_result_record,
    typed_prompt_record,
)
from test_closing_question_round_gate_work import LEDGER_SUBJECT, LIST_READER_SUBJECT, edit_records, write_tasks
from test_closing_question_round_quiet_wake import hand_back_record

pytestmark = pytest.mark.usefixtures("isolated_notes")

LIST_READER_TASK = {"id": "28", "subject": LIST_READER_SUBJECT, "status": "in_progress", "description": "Tests fail."}
LEDGER_TASK = {"id": "29", "subject": LEDGER_SUBJECT, "status": "in_progress", "description": "Waiting on the export."}
LIST_READER_LINE = "- I am fixing the list reader in pull request 8801."
LEDGER_LINE = "- I am watching the discount ledger so your prices stay current."
BOTH_FOOTER_REPLY = f"Both are under way.\n\nIn progress:\n{LIST_READER_LINE}\n{LEDGER_LINE}"


def first_footer_records(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path, footer_reply: str
) -> list[dict[str, object]]:
    all_records = [typed_prompt_record(), *edit_records(), reply_record(footer_reply)]
    assert held_reason(monkeypatch, capsys, tmp_path, all_records, {"last_assistant_message": footer_reply}) is None
    return all_records


def next_turn_reason(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    all_earlier_records: list[dict[str, object]],
    closing_reply: str,
) -> str | None:
    all_records = [*all_earlier_records, typed_prompt_record(), *edit_records(), reply_record(closing_reply)]
    return held_reason(monkeypatch, capsys, tmp_path, all_records, {"last_assistant_message": closing_reply})


@pytest.fixture(autouse=True)
def two_tasks_in_progress(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / ".claude"))
    monkeypatch.delenv("CLAUDE_CODE_TASK_LIST_ID", raising=False)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ATTENDED", "1")
    write_tasks(tmp_path, [LIST_READER_TASK, LEDGER_TASK])


def test_should_hold_a_first_footer_that_leaves_out_a_task_in_progress(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    footer_reply = f"Done.\n\nIn progress:\n{LIST_READER_LINE}"
    all_records = [typed_prompt_record(), *edit_records(), reply_record(footer_reply)]
    reason = str(held_reason(monkeypatch, capsys, tmp_path, all_records, {"last_assistant_message": footer_reply}))
    assert reason.startswith(FOOTER_GAP_REASON_LEAD)
    assert f"{FOOTER_GAP_LABEL}\n- {LEDGER_SUBJECT} [discount ledger]\n" in reason
    assert LIST_READER_SUBJECT not in reason


def test_should_allow_a_footer_that_names_only_the_task_that_changed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, BOTH_FOOTER_REPLY)
    write_tasks(tmp_path, [{**LEDGER_TASK, "description": "The export finished; checking prices."}])
    delta_reply = f"The export finished.\n\nIn progress:\n{LEDGER_LINE}"
    assert next_turn_reason(monkeypatch, capsys, tmp_path, all_footer_records, delta_reply) is None


def test_should_hold_a_footer_that_leaves_out_a_task_that_started_since_the_last_footer_and_name_only_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    write_tasks(tmp_path, [{**LEDGER_TASK, "status": "pending"}])
    reader_reply = f"Started.\n\nIn progress:\n{LIST_READER_LINE}"
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, reader_reply)
    write_tasks(tmp_path, [LEDGER_TASK, {**LIST_READER_TASK, "description": "One test left."}])
    reason = str(next_turn_reason(monkeypatch, capsys, tmp_path, all_footer_records, reader_reply))
    assert reason.startswith(FOOTER_GAP_REASON_LEAD)
    assert f"{FOOTER_GAP_LABEL}\n- {LEDGER_SUBJECT} [discount ledger]\n" in reason
    assert LIST_READER_SUBJECT not in reason


def test_should_owe_no_footer_after_a_typed_prompt_and_work_when_nothing_changed_since_the_last_footer(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, BOTH_FOOTER_REPLY)
    assert next_turn_reason(monkeypatch, capsys, tmp_path, all_footer_records, "I read the ledger; nothing moved.") is None


def test_should_owe_a_footer_naming_only_the_task_that_changed_since_the_last_footer(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, BOTH_FOOTER_REPLY)
    write_tasks(tmp_path, [{**LIST_READER_TASK, "description": "One test left."}])
    reason = str(next_turn_reason(monkeypatch, capsys, tmp_path, all_footer_records, "I fixed one more test."))
    assert reason.startswith(FOOTER_MISSING_REASON_LEAD)
    assert f"{FOOTER_TASKS_LABEL}\n- {LIST_READER_SUBJECT} [list reader]\n" in reason
    assert LEDGER_SUBJECT not in reason


def test_should_allow_a_footer_that_names_only_the_changed_task_before_the_transcript_holds_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, BOTH_FOOTER_REPLY)
    write_tasks(tmp_path, [{**LEDGER_TASK, "description": "The export finished; checking prices."}])
    delta_reply = f"The export finished.\n\nIn progress:\n{LEDGER_LINE}"
    all_records = [*all_footer_records, typed_prompt_record(), *edit_records()]
    assert held_reason(monkeypatch, capsys, tmp_path, all_records, {"last_assistant_message": delta_reply}) is None


def test_should_name_the_task_that_finished_since_the_last_footer_in_the_reason(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, BOTH_FOOTER_REPLY)
    write_tasks(tmp_path, [{**LEDGER_TASK, "status": "completed"}])
    reason = str(next_turn_reason(monkeypatch, capsys, tmp_path, all_footer_records, "The ledger check is done."))
    assert reason.startswith(FOOTER_MISSING_REASON_LEAD)
    assert f"{FOOTER_ENDED_LABEL}\n- {LEDGER_SUBJECT}\n" in reason
    assert LIST_READER_SUBJECT not in reason
    assert FOOTER_TASKS_LABEL not in reason


def test_should_owe_no_footer_when_a_shown_task_only_paused_after_a_typed_prompt_and_work(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, BOTH_FOOTER_REPLY)
    write_tasks(tmp_path, [{**LEDGER_TASK, "status": "pending"}])
    paused_reply = "The task list is updated."
    assert next_turn_reason(monkeypatch, capsys, tmp_path, all_footer_records, paused_reply) is None


@pytest.mark.parametrize("closing_reply", ["", "The ledger check is done."])
def test_should_owe_the_footer_in_a_hand_back_turn_when_a_shown_task_finished_with_no_task_update_call(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path, closing_reply: str
) -> None:
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, BOTH_FOOTER_REPLY)
    write_tasks(tmp_path, [{**LEDGER_TASK, "status": "completed"}])
    all_records = [
        *all_footer_records,
        hand_back_record(),
        *edit_records(),
        *([reply_record(closing_reply)] if closing_reply else []),
    ]
    reason = str(held_reason(monkeypatch, capsys, tmp_path, all_records, {"last_assistant_message": closing_reply}))
    assert reason.startswith(FOOTER_MISSING_REASON_LEAD)
    assert f"{FOOTER_ENDED_LABEL}\n- {LEDGER_SUBJECT}\n" in reason


def test_should_point_a_long_hand_back_reply_at_the_footer_when_a_shown_task_finished_with_no_task_update_call(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, BOTH_FOOTER_REPLY)
    write_tasks(tmp_path, [{**LEDGER_TASK, "status": "completed"}])
    long_report = " ".join(["The ledger watch found one more stale price."] * 5)
    closing_reply = f"{long_report}\n\nIn progress:\n{LIST_READER_LINE}"
    all_records = [*all_footer_records, hand_back_record(), *edit_records(), reply_record(closing_reply)]
    reason = str(held_reason(monkeypatch, capsys, tmp_path, all_records, {"last_assistant_message": closing_reply}))
    assert "When a task the last footer showed has finished, end it with at most 25 words and the In progress footer." in reason


@pytest.mark.parametrize("report", ["The ledger watch is done.", "Milestone: the ledger watch is done. " * 8])
def test_should_pass_a_short_or_milestone_reply_with_its_footer_when_a_shown_task_finished_with_no_task_update_call(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path, report: str
) -> None:
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, BOTH_FOOTER_REPLY)
    write_tasks(tmp_path, [{**LEDGER_TASK, "status": "completed"}])
    closing_reply = f"{report.strip()}\n\nIn progress:\n{LIST_READER_LINE}"
    all_records = [*all_footer_records, hand_back_record(), *edit_records(), reply_record(closing_reply)]
    assert held_reason(monkeypatch, capsys, tmp_path, all_records, {"last_assistant_message": closing_reply}) is None


def test_should_owe_no_footer_in_a_hand_back_turn_when_a_shown_task_only_paused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, BOTH_FOOTER_REPLY)
    write_tasks(tmp_path, [{**LEDGER_TASK, "status": "pending"}])
    all_records = [*all_footer_records, hand_back_record(), *edit_records()]
    assert held_reason(monkeypatch, capsys, tmp_path, all_records, {"last_assistant_message": ""}) is None


def test_should_hold_a_no_open_items_line_in_a_hand_back_turn_while_a_task_is_in_progress(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, BOTH_FOOTER_REPLY)
    declared_reply = "Open items: none."
    all_records = [*all_footer_records, hand_back_record(), *edit_records(), reply_record(declared_reply)]
    reason = str(held_reason(monkeypatch, capsys, tmp_path, all_records, {"last_assistant_message": declared_reply}))
    assert reason.startswith(IN_PROGRESS_TASKS_REASON_LEAD)


def test_should_say_a_shown_task_finished_when_the_list_no_longer_holds_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, BOTH_FOOTER_REPLY)
    (tmp_path / ".claude" / "tasks" / "s-123" / "29.json").unlink()
    reason = str(next_turn_reason(monkeypatch, capsys, tmp_path, all_footer_records, "The ledger check is done."))
    assert reason.startswith(FOOTER_MISSING_REASON_LEAD)
    assert f"{FOOTER_ENDED_LABEL}\n{FOOTER_ENDED_UNNAMED_LINE}\n" in reason


def test_should_keep_a_footer_sent_past_the_hold_cap_as_the_last_footer_the_user_saw(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, BOTH_FOOTER_REPLY)
    write_tasks(tmp_path, [{**LEDGER_TASK, "description": "The export finished; checking prices."}])
    delta_reply = f"The export finished.\n\nIn progress:\n{LEDGER_LINE}"
    all_capped_records = [
        *all_footer_records,
        typed_prompt_record(),
        *edit_records(),
        reply_record("Checked the export."),
        stop_feedback_record(),
        reply_record("Still checking."),
        stop_feedback_record(),
        reply_record(delta_reply),
    ]
    assert held_reason(monkeypatch, capsys, tmp_path, all_capped_records, {"last_assistant_message": delta_reply}) is None
    assert next_turn_reason(monkeypatch, capsys, tmp_path, all_capped_records, "Nothing moved.") is None


def test_should_check_a_footer_the_gate_cannot_place_against_the_last_footer_the_user_saw(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, BOTH_FOOTER_REPLY)
    write_tasks(tmp_path, [{**LEDGER_TASK, "description": "The export finished; checking prices."}])
    delta_reply = f"The export finished.\n\nIn progress:\n{LEDGER_LINE}"
    delta_with_card_record = reply_record(delta_reply)
    delta_with_card_record["message"]["content"].append(
        {"type": "tool_use", "id": "id-card", "name": "AskUserQuestion", "input": {}}
    )
    all_records = [*all_footer_records, typed_prompt_record(), *edit_records(), delta_with_card_record]
    assert held_reason(monkeypatch, capsys, tmp_path, all_records, {"last_assistant_message": delta_reply}) is None


def test_should_keep_the_tasks_a_footer_the_gate_cannot_place_named_as_seen(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, BOTH_FOOTER_REPLY)
    write_tasks(tmp_path, [{**LEDGER_TASK, "description": "The export finished; checking prices."}])
    delta_reply = f"The export finished.\n\nIn progress:\n{LEDGER_LINE}"
    delta_with_card_record = reply_record(delta_reply)
    delta_with_card_record["message"]["content"].append(
        {"type": "tool_use", "id": "id-card", "name": "AskUserQuestion", "input": {}}
    )
    all_records = [*all_footer_records, typed_prompt_record(), *edit_records(), delta_with_card_record]
    assert held_reason(monkeypatch, capsys, tmp_path, all_records, {"last_assistant_message": delta_reply}) is None
    assert next_turn_reason(monkeypatch, capsys, tmp_path, all_records, "I read the prices; nothing moved.") is None


def test_should_hold_a_footer_the_gate_cannot_place_that_leaves_out_a_changed_task(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, BOTH_FOOTER_REPLY)
    write_tasks(tmp_path, [{**LEDGER_TASK, "description": "The export finished; checking prices."}])
    reader_reply = f"The export finished.\n\nIn progress:\n{LIST_READER_LINE}"
    reader_with_card_record = reply_record(reader_reply)
    reader_with_card_record["message"]["content"].append(
        {"type": "tool_use", "id": "id-card", "name": "AskUserQuestion", "input": {}}
    )
    all_records = [*all_footer_records, typed_prompt_record(), *edit_records(), reader_with_card_record]
    reason = str(held_reason(monkeypatch, capsys, tmp_path, all_records, {"last_assistant_message": reader_reply}))
    assert reason.startswith(FOOTER_GAP_REASON_LEAD)
    assert f"{FOOTER_GAP_LABEL}\n- {LEDGER_SUBJECT} [discount ledger]\n" in reason


def test_should_name_a_task_that_finished_with_new_words_while_another_task_changed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, BOTH_FOOTER_REPLY)
    write_tasks(
        tmp_path,
        [
            {**LEDGER_TASK, "status": "completed", "description": "Prices match the export."},
            {**LIST_READER_TASK, "description": "One test left."},
        ],
    )
    reason = str(next_turn_reason(monkeypatch, capsys, tmp_path, all_footer_records, "The ledger check is done."))
    assert reason.startswith(FOOTER_MISSING_REASON_LEAD)
    assert f"{FOOTER_TASKS_LABEL}\n- {LIST_READER_SUBJECT} [list reader]\n" in reason
    assert f"{FOOTER_ENDED_LABEL}\n- {LEDGER_SUBJECT}\n" in reason
    assert FOOTER_ENDED_UNNAMED_LINE not in reason


def test_should_not_call_a_shown_task_finished_when_only_its_words_changed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_footer_records = first_footer_records(monkeypatch, capsys, tmp_path, BOTH_FOOTER_REPLY)
    write_tasks(tmp_path, [{**LIST_READER_TASK, "description": "One test left."}])
    reason = str(next_turn_reason(monkeypatch, capsys, tmp_path, all_footer_records, "I fixed one more test."))
    assert FOOTER_ENDED_LABEL not in reason


def plan_step(subject: str, status: str, place: int) -> TaskItem:
    return TaskItem(f"plan-{place}", subject, status, is_position_id=True)


PLAN_FOOTER_LINES = ("I am fixing the list reader.", "I am watching the ledger.")


def plan_tasks(all_steps: list[TaskItem]) -> SessionTasks:
    all_running = tuple(each for each in all_steps if each.status == "in_progress")
    all_open = tuple(each for each in all_steps if each.status in ("in_progress", "pending"))
    return SessionTasks(all_running, all_open, (), tuple(all_steps))


def plan_snapshot(all_steps_before: list[TaskItem]) -> closing_question_round_gate.FooterSnapshot:
    return closing_question_round_gate.FooterSnapshot(
        "footer",
        closing_question_round_gate.jobs_key({}),
        closing_question_round_gate.shown_task_keys(PLAN_FOOTER_LINES, plan_tasks(all_steps_before), None),
    )


def plan_step_reason(all_steps_before: list[TaskItem], all_steps_after: list[TaskItem]) -> str:
    return str(
        closing_question_round_gate.footer_hold_reason(
            {},
            "I fixed one more test.",
            True,
            float("inf"),
            closing_question_round_gate.FooterSeen(PLAN_FOOTER_LINES, 1),
            plan_tasks(all_steps_after),
            plan_snapshot(all_steps_before),
        )
    )


def test_has_finished_shown_task_should_not_count_a_reworded_plan_step_that_still_runs() -> None:
    all_steps_before = [plan_step("Fix the list reader", "in_progress", 1)]
    all_steps_after = [plan_step("Fix the list reader and its tests", "in_progress", 1)]
    assert not closing_question_round_gate.has_finished_shown_task(
        plan_tasks(all_steps_after), plan_snapshot(all_steps_before)
    )


def test_has_finished_shown_task_should_count_a_completed_plan_step_beside_a_newly_started_one() -> None:
    all_steps_before = [plan_step("Fix the list reader", "in_progress", 1)]
    all_steps_after = [
        plan_step("Fix the list reader", "completed", 1),
        plan_step("Check the build", "in_progress", 2),
    ]
    assert closing_question_round_gate.has_finished_shown_task(
        plan_tasks(all_steps_after), plan_snapshot(all_steps_before)
    )


def test_has_finished_shown_task_should_count_a_step_the_list_dropped_and_not_a_paused_one() -> None:
    all_steps_before = [
        plan_step("Fix the list reader", "in_progress", 1),
        plan_step("Watch the ledger", "in_progress", 2),
    ]
    snapshot = plan_snapshot(all_steps_before)
    all_dropped_steps = [plan_step("Watch the ledger", "in_progress", 1)]
    all_paused_steps = [
        plan_step("Fix the list reader", "pending", 1),
        plan_step("Watch the ledger", "in_progress", 2),
    ]
    assert closing_question_round_gate.has_finished_shown_task(plan_tasks(all_dropped_steps), snapshot)
    assert not closing_question_round_gate.has_finished_shown_task(plan_tasks(all_paused_steps), snapshot)
    assert not closing_question_round_gate.has_finished_shown_task(plan_tasks(all_paused_steps), None)


def todo_write_records(reader_status: str, tool_use_id: str) -> list[dict[str, object]]:
    all_todos = [
        {"content": LIST_READER_SUBJECT, "status": reader_status, "activeForm": "Fixing the list reader"},
        {"content": LEDGER_SUBJECT, "status": "in_progress", "activeForm": "Watching the ledger"},
    ]
    return [
        tool_call_record("TodoWrite", {"todos": all_todos}, tool_use_id=tool_use_id),
        tool_result_record("TodoWrite", "Todos have been modified.", tool_use_id=tool_use_id),
    ]


def test_should_owe_the_footer_in_a_hand_back_turn_that_rewrote_the_todo_list_when_no_footer_snapshot_is_left(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    task_directory = tmp_path / ".claude" / "tasks" / "s-123"
    for each_task_path in task_directory.iterdir():
        each_task_path.unlink()
    task_directory.rmdir()
    all_footer_records = [
        typed_prompt_record(),
        *todo_write_records("in_progress", "id-todo-start"),
        *edit_records(),
        reply_record(BOTH_FOOTER_REPLY),
    ]
    all_ledger_fields = {"last_assistant_message": BOTH_FOOTER_REPLY}
    assert held_reason(monkeypatch, capsys, tmp_path, all_footer_records, all_ledger_fields) is None
    all_finish_records = [
        *all_footer_records,
        hand_back_record(),
        *todo_write_records("completed", "id-todo-finish"),
    ]
    all_stop_fields = {"last_assistant_message": ""}
    reason_with_snapshot = held_reason(monkeypatch, capsys, tmp_path, all_finish_records, all_stop_fields)
    assert str(reason_with_snapshot).startswith(FOOTER_MISSING_REASON_LEAD)
    snapshot_path = closing_question_round_gate._snapshot_path({"session_id": "s-123"})
    assert snapshot_path is not None
    snapshot_path.unlink()
    reason_without_snapshot = held_reason(monkeypatch, capsys, tmp_path, all_finish_records, all_stop_fields)
    assert str(reason_without_snapshot).startswith(FOOTER_MISSING_REASON_LEAD)


def test_should_not_call_a_reworded_plan_step_that_still_runs_finished() -> None:
    reason = plan_step_reason(
        [plan_step("Fix the list reader", "in_progress", 1)],
        [plan_step("Fix the list reader and its tests", "in_progress", 1)],
    )
    assert reason.startswith(FOOTER_MISSING_REASON_LEAD)
    assert f"{FOOTER_TASKS_LABEL}\n- Fix the list reader and its tests" in reason
    assert FOOTER_ENDED_UNNAMED_LINE not in reason


def test_should_not_call_a_running_plan_step_finished_when_a_same_worded_step_above_it_is_removed() -> None:
    reason = plan_step_reason(
        [plan_step("Fix the list reader", "pending", 1), plan_step("Fix the list reader", "in_progress", 2)],
        [plan_step("Fix the list reader", "in_progress", 1)],
    )
    assert FOOTER_ENDED_UNNAMED_LINE not in reason


def test_should_still_say_a_plan_step_finished_when_fewer_plan_steps_run() -> None:
    reason = plan_step_reason(
        [plan_step("Fix the list reader", "in_progress", 1), plan_step("Watch the ledger", "in_progress", 2)],
        [plan_step("Fix the list writer", "in_progress", 1)],
    )
    assert f"{FOOTER_ENDED_LABEL}\n{FOOTER_ENDED_UNNAMED_LINE}\n" in reason
