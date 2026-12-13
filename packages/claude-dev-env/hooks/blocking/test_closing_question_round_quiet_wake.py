import json
import time
from pathlib import Path

import pytest

from closing_question_round_quiet_wake import (
    changes_task_state,
    is_monitor_wake,
    is_quiet_wake_reply,
    quiet_wake_reason,
)
from closing_question_round_transcript import records_with_wake_counts
from hooks_constants.closing_question_round_gate_constants import (
    CLOSING_ROUND_REASON_LEAD,
    FOOTER_MISSING_REASON_LEAD,
    QUIET_WAKE_REASON_LEAD,
    QUIET_WAKE_WORD_LIMIT,
)
from test_closing_question_round_gate import (
    held_reason,
    machine_prompt_record,
    reply_record,
    stop_feedback_record,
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
OTHER_GATE_FEEDBACK = (
    "Stop hook feedback:\nThe closing reply promises the user a later report, and no typed prompt"
    " in this turn asked for one."
)


def request_mirror_record(mirrored_text: str) -> dict[str, object]:
    return {
        "type": "api-request-blob",
        "sessionId": "session-1",
        "hash": "24a46e33",
        "message": {"role": "user", "content": [{"type": "text", "text": mirrored_text}]},
    }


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
    assert quiet_wake_reason(LONG_FINDINGS, all_records, [1, 1, 1], True, all_succeeded_ids) is None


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
    all_succeeded_ids = succeeded_ids_of(
        [turn_record, *all_result_records, reply_record(LONG_FINDINGS)]
    )
    reason = quiet_wake_reason(LONG_FINDINGS, all_records, [1, 1, 1], True, all_succeeded_ids)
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
    reason = quiet_wake_reason(LONG_FINDINGS, all_records, [1, 1, 2, 2], True, all_succeeded_ids)
    assert str(reason).startswith(QUIET_WAKE_REASON_LEAD)


def test_quiet_wake_reason_should_hold_an_in_progress_status_update() -> None:
    all_records = [task_update_record("in_progress"), reply_record(LONG_FINDINGS)]
    all_succeeded_ids = succeeded_ids_of(
        [all_records[0], task_update_result_record("in_progress"), all_records[1]]
    )
    reason = quiet_wake_reason(LONG_FINDINGS, all_records, [1, 1, 1], True, all_succeeded_ids)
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


def test_should_allow_a_long_reply_to_a_typed_prompt_after_another_gate_held_the_turn(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_records = [
        typed_prompt_record(),
        *agent_records(),
        reply_record(f"{LONG_FINDINGS}\n\n{FOOTER}"),
        stop_feedback_record(OTHER_GATE_FEEDBACK),
        request_mirror_record(f"<system-reminder>\n{OTHER_GATE_FEEDBACK}\n</system-reminder>"),
        reply_record(f"{LONG_FINDINGS}\n\n{FOOTER}"),
    ]
    assert held_reason(monkeypatch, capsys, tmp_path, all_records) is None


def test_records_with_wake_counts_should_not_count_a_request_mirror_record_as_a_prompt() -> None:
    all_lines = [
        json.dumps(each_record)
        for each_record in [
            request_mirror_record("<system-reminder>\nA hook wrote this.\n</system-reminder>"),
            reply_record(SHORT_NOTE),
            hand_back_record(),
            reply_record(SHORT_NOTE),
        ]
    ]
    assert records_with_wake_counts(all_lines, time.monotonic() + 60)[1] == [0, 1, 1]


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


MONITOR_RE_ARM_RECORDS = [
    tool_call_record("Monitor", {"description": "CI watch"}, tool_use_id="id-monitor"),
    tool_result_record("Monitor", "Monitor started.", tool_use_id="id-monitor"),
]


def started_worker_records() -> list[dict[str, object]]:
    return [typed_prompt_record(), *agent_records(), reply_record(f"I started the worker.\n\n{FOOTER}")]


def test_should_allow_a_short_status_line_that_names_a_wait_on_the_user_in_a_hand_back_turn(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_records = [
        *started_worker_records(),
        hand_back_record(),
        reply_record("Pull request 8801 needs your review."),
    ]
    assert held_reason(monkeypatch, capsys, tmp_path, all_records) is None


def test_should_hold_a_short_question_to_the_user_in_a_hand_back_turn(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_records = [
        *started_worker_records(),
        hand_back_record(),
        reply_record("Should I merge pull request 8801?"),
    ]
    reason = str(held_reason(monkeypatch, capsys, tmp_path, all_records))
    assert reason.startswith(CLOSING_ROUND_REASON_LEAD)
    assert '"Should I merge pull request 8801?"' in reason


def test_should_hold_a_short_reply_with_no_footer_when_the_hand_back_turn_changed_a_task(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    write_tasks(
        tmp_path,
        [
            {"id": "28", "subject": LIST_READER_SUBJECT, "status": "in_progress"},
            {"id": "29", "subject": "Run the nightly export rerun", "status": "in_progress"},
        ],
    )
    all_records = [
        *started_worker_records(),
        hand_back_record(),
        tool_call_record("TaskUpdate", {"taskId": "29", "status": "in_progress"}, tool_use_id="id-update-29"),
        tool_result_record("TaskUpdate", "Updated task #29.", tool_use_id="id-update-29"),
        reply_record("I started the export rerun."),
    ]
    reason = str(held_reason(monkeypatch, capsys, tmp_path, all_records))
    assert reason.startswith(FOOTER_MISSING_REASON_LEAD)


def test_should_hold_a_short_reply_after_work_in_a_typed_turn(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_records = [typed_prompt_record(), *MONITOR_RE_ARM_RECORDS, reply_record("No new runs yet.")]
    reason = str(held_reason(monkeypatch, capsys, tmp_path, all_records))
    assert reason.startswith(FOOTER_MISSING_REASON_LEAD)


@pytest.mark.parametrize(
    ("closing_reply", "all_wake_counts", "is_expected_quiet"),
    [
        ("No new runs yet.", [1, 1], True),
        ("", [1], True),
        (f"{SHORT_NOTE}\n\n{FOOTER}", [1, 1], False),
        ("No new runs yet.", [0, 0], False),
        (LONG_FINDINGS, [1, 1], False),
    ],
)
def test_is_quiet_wake_reply_should_name_a_short_footerless_reply_in_a_wake_turn(
    closing_reply: str, all_wake_counts: list[int], is_expected_quiet: bool
) -> None:
    assert is_quiet_wake_reply(closing_reply, all_wake_counts) is is_expected_quiet


@pytest.mark.parametrize(
    ("turn_record", "result_record", "is_expected_change"),
    [
        (task_update_record("in_progress"), task_update_result_record("in_progress"), True),
        (
            tool_call_record("TaskCreate", {"subject": "Rerun"}, tool_use_id="id-create"),
            tool_result_record("TaskCreate", "Task #30 created.", tool_use_id="id-create"),
            True,
        ),
        (
            tool_call_record("TaskUpdate", {"taskId": "28", "description": "New notes."}, tool_use_id="id-notes"),
            tool_result_record("TaskUpdate", "Updated task #28.", tool_use_id="id-notes"),
            False,
        ),
        (task_update_record("completed"), task_update_result_record("completed", is_error=True), False),
    ],
)
def test_changes_task_state_should_count_a_status_change_or_new_task_that_succeeded(
    turn_record: dict[str, object], result_record: dict[str, object], is_expected_change: bool
) -> None:
    all_records = [turn_record, reply_record(SHORT_NOTE)]
    all_succeeded_ids = succeeded_ids_of([turn_record, result_record, reply_record(SHORT_NOTE)])
    assert changes_task_state(all_records, [1, 1, 1], all_succeeded_ids) is is_expected_change


def test_changes_task_state_should_read_only_the_turn_after_the_last_wake() -> None:
    all_records = [task_update_record("in_progress"), reply_record(SHORT_NOTE)]
    all_succeeded_ids = succeeded_ids_of(
        [all_records[0], task_update_result_record("in_progress"), all_records[1]]
    )
    assert changes_task_state(all_records, [1, 2, 2], all_succeeded_ids) is False


@pytest.mark.parametrize(
    ("prompt_text", "is_expected_monitor"),
    [
        ('<task-notification>\n<summary>Monitor event: "CI watch"</summary>\n</task-notification>', True),
        ('<task-notification>\n<summary>Monitor "CI watch" stream ended</summary>\n</task-notification>', True),
        ('<task-notification>\n<summary>Agent "reader" completed</summary>\n</task-notification>', False),
        ('<agent-message from="a1"><summary>Monitor event: "CI watch"</summary></agent-message>', False),
        (
            '<task-notification>A</task-notification>\n<task-notification><summary>Monitor event: "x"</summary>'
            "</task-notification>",
            False,
        ),
    ],
)
def test_is_monitor_wake_should_name_a_monitor_notice(prompt_text: str, is_expected_monitor: bool) -> None:
    assert is_monitor_wake(prompt_text) is is_expected_monitor


def test_should_hold_a_question_written_earlier_in_a_hand_back_turn_that_ends_with_a_short_reply(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_records = [
        *started_worker_records(),
        hand_back_record(),
        reply_record("Should I force-push the rebased branch?"),
        tool_call_record("Bash", {"command": "git status"}, tool_use_id="id-status"),
        tool_result_record("Bash", "clean", tool_use_id="id-status"),
        reply_record("Done."),
    ]
    reason = str(held_reason(monkeypatch, capsys, tmp_path, all_records))
    assert reason.startswith(CLOSING_ROUND_REASON_LEAD)
    assert '"Should I force-push the rebased branch?"' in reason
