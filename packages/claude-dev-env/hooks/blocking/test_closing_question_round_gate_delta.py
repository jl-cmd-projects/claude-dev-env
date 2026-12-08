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
)
from test_closing_question_round_gate import held_reason, reply_record, stop_feedback_record, typed_prompt_record
from test_closing_question_round_gate_work import LEDGER_SUBJECT, LIST_READER_SUBJECT, edit_records, write_tasks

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


def plan_step_reason(all_steps_before: list[TaskItem], all_steps_after: list[TaskItem]) -> str:
    all_running_before = tuple(each for each in all_steps_before if each.status == "in_progress")
    tasks_before = SessionTasks(all_running_before, all_running_before, (), tuple(all_steps_before))
    footer_lines = ("I am fixing the list reader.", "I am watching the ledger.")
    snapshot = closing_question_round_gate.FooterSnapshot(
        "footer",
        closing_question_round_gate.jobs_key({}),
        closing_question_round_gate.shown_task_keys(footer_lines, tasks_before, None),
    )
    all_running_after = tuple(each for each in all_steps_after if each.status == "in_progress")
    tasks_after = SessionTasks(all_running_after, all_running_after, (), tuple(all_steps_after))
    return str(
        closing_question_round_gate.footer_hold_reason(
            {},
            "I fixed one more test.",
            True,
            float("inf"),
            closing_question_round_gate.FooterSeen(footer_lines, 1),
            tasks_after,
            snapshot,
        )
    )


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
