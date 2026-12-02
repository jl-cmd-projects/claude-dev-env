import json
import time
from pathlib import Path

import pytest

from closing_question_round_quiet_wake import quiet_wake_reason
from closing_question_round_transcript import records_with_wake_counts
from hooks_constants.closing_question_round_gate_constants import (
    FOOTER_MISSING_REASON_LEAD,
    QUIET_WAKE_REASON_LEAD,
    QUIET_WAKE_WORD_LIMIT,
)
from test_closing_question_round_gate import (
    held_reason,
    machine_prompt_record,
    reply_record,
    tool_call_record,
    tool_result_record,
    typed_prompt_record,
)
from test_closing_question_round_gate_work import write_tasks

LIST_READER_SUBJECT = "Fix list reader lint finding"
FOOTER = (
    "In progress:\n- I am fixing the list reader in pull request 8801, and its tests still run."
)
LONG_FINDINGS = " ".join(["The worker found one more case in the list reader."] * 4)
SHORT_NOTE = "The worker handed back its first part."
HAND_BACK_TEXT = "<task-notification>The worker finished.</task-notification>"


def succeeded_ids_of(all_records: list[dict[str, object]]) -> frozenset[str]:
    all_lines = [json.dumps(each_record) for each_record in all_records]
    return records_with_wake_counts(all_lines, time.monotonic() + 60)[2]


def hand_back_record() -> dict[str, object]:
    return machine_prompt_record("task_notification", HAND_BACK_TEXT)


def task_update_record(status: str) -> dict[str, object]:
    return tool_call_record(
        "TaskUpdate", {"taskId": "28", "status": status}, tool_use_id=f"id-update-{status}"
    )


def task_update_result_record(status: str, is_error: bool = False) -> dict[str, object]:
    return tool_result_record(
        "TaskUpdate", "Updated task #28.", is_error=is_error, tool_use_id=f"id-update-{status}"
    )


def card_record() -> dict[str, object]:
    return tool_call_record("AskUserQuestion", tool_use_id="id-card")


def card_result_record(is_error: bool = False) -> dict[str, object]:
    return tool_result_record(
        "AskUserQuestion", "The user picked Ship.", is_error=is_error, tool_use_id="id-card"
    )


def agent_records() -> list[dict[str, object]]:
    return [
        tool_call_record("Agent", {"prompt": "Fix the list reader."}, tool_use_id="id-agent"),
        tool_result_record("Agent", "The worker started.", tool_use_id="id-agent"),
    ]


@pytest.fixture(autouse=True)
def task_in_progress(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / ".claude"))
    monkeypatch.delenv("CLAUDE_CODE_TASK_LIST_ID", raising=False)
    write_tasks(tmp_path, [{"id": "28", "subject": LIST_READER_SUBJECT, "status": "in_progress"}])


def test_quiet_wake_reason_should_hold_a_long_reply_after_a_hand_back() -> None:
    reason = quiet_wake_reason(
        f"{LONG_FINDINGS}\n\n{FOOTER}",
        [reply_record(LONG_FINDINGS)],
        [1, 1],
        True,
        frozenset(),
    )
    assert str(reason).startswith(QUIET_WAKE_REASON_LEAD)
    assert f"has 40 words, and the limit is {QUIET_WAKE_WORD_LIMIT}." in str(reason)


@pytest.mark.parametrize(
    ("closing_reply", "all_wake_counts", "is_work_in_progress"),
    [
        (f"{LONG_FINDINGS}\n\n{FOOTER}", [0, 0], True),
        (f"{LONG_FINDINGS}\n\n{FOOTER}", [1, 1], False),
        (FOOTER, [1, 1], True),
        (f"{SHORT_NOTE}\n\n{FOOTER}", [1, 1], True),
        ("", [1, 1], True),
        (
            f"Milestone: the list reader pull request is open.\n{LONG_FINDINGS}\n\n{FOOTER}",
            [1, 1],
            True,
        ),
        (f"**Milestone:** the list reader shipped.\n{LONG_FINDINGS}", [1, 1], True),
        (
            f"{LONG_FINDINGS}\n\nNeeds you:\n- Approve the list reader pull request.\n\n{FOOTER}",
            [1, 1],
            True,
        ),
    ],
)
def test_quiet_wake_reason_should_allow_a_typed_turn_idle_work_a_short_reply_a_milestone_or_a_needs_you_list(
    closing_reply: str, all_wake_counts: list[int], is_work_in_progress: bool
) -> None:
    assert (
        quiet_wake_reason(
            closing_reply,
            [reply_record(closing_reply)],
            all_wake_counts,
            is_work_in_progress,
            frozenset(),
        )
        is None
    )


@pytest.mark.parametrize(
    ("turn_record", "result_record"),
    [
        (task_update_record("completed"), task_update_result_record("completed")),
        (task_update_record("deleted"), task_update_result_record("deleted")),
        (card_record(), card_result_record()),
    ],
)
def test_quiet_wake_reason_should_allow_a_turn_that_closed_a_task_or_sent_a_question_card(
    turn_record: dict[str, object], result_record: dict[str, object]
) -> None:
    all_records = [turn_record, reply_record(LONG_FINDINGS)]
    all_succeeded_ids = succeeded_ids_of([turn_record, result_record, reply_record(LONG_FINDINGS)])
    assert (
        quiet_wake_reason(LONG_FINDINGS, all_records, [1, 1, 1], True, all_succeeded_ids)
        is None
    )


@pytest.mark.parametrize(
    ("turn_record", "all_result_records"),
    [
        (task_update_record("completed"), [task_update_result_record("completed", is_error=True)]),
        (card_record(), [card_result_record(is_error=True)]),
        (card_record(), []),
    ],
)
def test_quiet_wake_reason_should_hold_a_turn_whose_closing_or_question_call_failed(
    turn_record: dict[str, object], all_result_records: list[dict[str, object]]
) -> None:
    all_records = [turn_record, reply_record(LONG_FINDINGS)]
    all_succeeded_ids = succeeded_ids_of([turn_record, *all_result_records, reply_record(LONG_FINDINGS)])
    reason = quiet_wake_reason(
        LONG_FINDINGS, all_records, [1, 1, 1], True, all_succeeded_ids
    )
    assert str(reason).startswith(QUIET_WAKE_REASON_LEAD)


def test_quiet_wake_reason_should_read_only_the_records_after_the_last_hand_back() -> None:
    all_records = [
        task_update_record("completed"),
        reply_record("Done."),
        reply_record(LONG_FINDINGS),
    ]
    all_succeeded_ids = succeeded_ids_of(
        [*all_records[:1], task_update_result_record("completed"), *all_records[1:]]
    )
    reason = quiet_wake_reason(
        LONG_FINDINGS, all_records, [1, 1, 2, 2], True, all_succeeded_ids
    )
    assert str(reason).startswith(QUIET_WAKE_REASON_LEAD)


def test_quiet_wake_reason_should_hold_an_in_progress_status_update() -> None:
    all_records = [task_update_record("in_progress"), reply_record(LONG_FINDINGS)]
    all_succeeded_ids = succeeded_ids_of(
        [all_records[0], task_update_result_record("in_progress"), all_records[1]]
    )
    reason = quiet_wake_reason(
        LONG_FINDINGS, all_records, [1, 1, 1], True, all_succeeded_ids
    )
    assert str(reason).startswith(QUIET_WAKE_REASON_LEAD)


def test_should_hold_a_long_hand_back_reply_through_the_gate(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_records = [
        typed_prompt_record(),
        *agent_records(),
        reply_record(f"I started the worker.\n\n{FOOTER}"),
        hand_back_record(),
        reply_record(f"{LONG_FINDINGS}\n\n{FOOTER}"),
    ]
    reason = str(held_reason(monkeypatch, capsys, tmp_path, all_records))
    assert reason.startswith(QUIET_WAKE_REASON_LEAD)


def test_should_hold_a_long_hand_back_reply_while_only_background_work_runs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    write_tasks(tmp_path, [{"id": "28", "subject": LIST_READER_SUBJECT, "status": "completed"}])
    background_fields = {
        "background_tasks": [{"id": "ledger"}],
        "last_assistant_message": LONG_FINDINGS,
    }
    all_records = [typed_prompt_record(), hand_back_record(), reply_record(LONG_FINDINGS)]
    reason = str(held_reason(monkeypatch, capsys, tmp_path, all_records, background_fields))
    assert reason.startswith(QUIET_WAKE_REASON_LEAD)


@pytest.mark.parametrize(
    "all_turn_records",
    [
        [reply_record(FOOTER)],
        [reply_record(f"{SHORT_NOTE}\n\n{FOOTER}")],
        [
            task_update_record("completed"),
            task_update_result_record("completed"),
            reply_record(f"{LONG_FINDINGS}\n\n{FOOTER}"),
        ],
        [
            reply_record(
                f"Milestone: the list reader pull request is open.\n{LONG_FINDINGS}\n\n{FOOTER}"
            )
        ],
    ],
)
def test_should_allow_a_quiet_or_milestone_hand_back_reply_through_the_gate(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    all_turn_records: list[dict[str, object]],
) -> None:
    all_records = [
        typed_prompt_record(),
        *agent_records(),
        reply_record(f"I started the worker.\n\n{FOOTER}"),
        hand_back_record(),
        *all_turn_records,
    ]
    assert held_reason(monkeypatch, capsys, tmp_path, all_records) is None


def test_should_allow_a_long_reply_to_a_typed_prompt_through_the_gate(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_records = [
        typed_prompt_record(),
        *agent_records(),
        reply_record(f"{LONG_FINDINGS}\n\n{FOOTER}"),
    ]
    assert held_reason(monkeypatch, capsys, tmp_path, all_records) is None


def test_should_give_the_footer_reason_first_when_a_hand_back_reply_after_work_has_no_footer(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_records = [
        typed_prompt_record(),
        hand_back_record(),
        *agent_records(),
        reply_record(LONG_FINDINGS),
    ]
    reason = str(held_reason(monkeypatch, capsys, tmp_path, all_records))
    assert reason.startswith(FOOTER_MISSING_REASON_LEAD)


@pytest.mark.parametrize(
    "all_turn_records",
    [
        [
            task_update_record("completed"),
            task_update_result_record("completed", is_error=True),
            reply_record(f"{LONG_FINDINGS}\n\n{FOOTER}"),
        ],
        [
            card_record(),
            card_result_record(is_error=True),
            reply_record(f"{LONG_FINDINGS}\n\n{FOOTER}"),
        ],
    ],
)
def test_should_hold_a_long_hand_back_reply_after_a_failed_task_close_or_refused_card_through_the_gate(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    all_turn_records: list[dict[str, object]],
) -> None:
    all_records = [
        typed_prompt_record(),
        *agent_records(),
        reply_record(f"I started the worker.\n\n{FOOTER}"),
        hand_back_record(),
        *all_turn_records,
    ]
    reason = str(held_reason(monkeypatch, capsys, tmp_path, all_records))
    assert reason.startswith(QUIET_WAKE_REASON_LEAD)
