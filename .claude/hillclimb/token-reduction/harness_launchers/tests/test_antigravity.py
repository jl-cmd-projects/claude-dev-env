"""Check the Antigravity command words, turn counting and result reading."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from harness_launchers.antigravity import (
    AntigravitySessionEnd,
    antigravity_account_digest,
    antigravity_session_end,
    antigravity_turn_key,
    antigravity_words,
)
from harness_launchers.tests.fake_runs import (
    ANTIGRAVITY_STREAM_FIXTURE,
    SYNTHETIC_SIGNED_IN_ACCOUNT,
    agy_log_text,
    antigravity_suite,
)


@pytest.mark.parametrize(
    ("ladder_step", "model", "effort"),
    [(1, "claude-sonnet-5-5-medium", "medium"), (3, "claude-opus-5-5-high", "high")],
)
def should_fix_the_step_model_and_effort_name_the_log_and_end_with_the_prompt(
    ladder_step: int, model: str, effort: str
) -> None:
    suite = antigravity_suite(ladder_step)
    all_words = antigravity_words(
        suite, suite.arm_named("baseline"), 'Say "ok".', Path("run/t1.harness.log"), ("agy",)
    )
    assert all_words == [
        "agy",
        "--output-format",
        "stream-json",
        "--model",
        model,
        "--effort",
        effort,
        "--dangerously-skip-permissions",
        "--log-file",
        str(Path("run/t1.harness.log")),
        "--print",
        'Say "ok".',
    ]


def should_carry_the_prefix_inside_the_prompt_word() -> None:
    suite = antigravity_suite()
    arm = suite.arm_named("request-compression")
    all_words = antigravity_words(
        suite, arm, arm.prompt_prefix + "Count them.", Path("t1.harness.log"), ("agy",)
    )
    assert all_words[-1].startswith("Use as few model requests")
    assert all_words[-1].endswith("\n\nCount them.")


@pytest.mark.parametrize(
    ("line_fields", "expected_key"),
    [
        (
            {
                "event": "step_update",
                "step_update": {"step_index": 3, "usage": {"input_tokens": 1}},
            },
            "3",
        ),
        (
            {
                "event": "step_update",
                "step_update": {"step_index": 2, "step_type": "tool"},
            },
            None,
        ),
        (
            {"event": "step_update", "step_update": {"step_index": True, "usage": {}}},
            None,
        ),
        ({"event": "result", "result": {"usage": {}}}, None),
    ],
)
def should_count_a_turn_per_step_with_usage(
    line_fields: dict[str, object], expected_key: str | None
) -> None:
    assert antigravity_turn_key(line_fields) == expected_key


def should_read_the_status_and_response_of_the_result_event() -> None:
    assert antigravity_session_end(ANTIGRAVITY_STREAM_FIXTURE) == AntigravitySessionEnd(
        "SUCCESS", "ANSWER: 7\n"
    )


def should_return_nothing_for_a_stream_without_a_result(tmp_path: Path) -> None:
    stream_path = tmp_path / "stream.jsonl"
    stream_path.write_text(
        json.dumps({"event": "init"}) + "\nnot json\n", encoding="utf-8"
    )
    assert antigravity_session_end(stream_path) is None
    assert antigravity_session_end(tmp_path / "absent.jsonl") is None


def should_digest_the_one_account_the_agy_log_names(tmp_path: Path) -> None:
    log_path = tmp_path / "t1.harness.log"
    log_path.write_text(agy_log_text(SYNTHETIC_SIGNED_IN_ACCOUNT), encoding="utf-8")
    expected_digest = hashlib.sha256(SYNTHETIC_SIGNED_IN_ACCOUNT.encode("utf-8")).hexdigest()[:12]
    assert antigravity_account_digest(log_path) == expected_digest


def should_name_no_account_for_a_missing_log_a_log_without_sign_in_or_two_accounts(tmp_path: Path) -> None:
    log_path = tmp_path / "t1.harness.log"
    assert antigravity_account_digest(log_path) is None
    log_path.write_text("I1206 starting\n", encoding="utf-8")
    assert antigravity_account_digest(log_path) is None
    log_path.write_text(agy_log_text("first@example.invalid") + agy_log_text("second@example.invalid"), encoding="utf-8")
    assert antigravity_account_digest(log_path) is None
