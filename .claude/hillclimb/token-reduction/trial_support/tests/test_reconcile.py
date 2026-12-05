"""Check stream reduction and per-model reconciliation against the result event."""

from __future__ import annotations

import pytest

from trial_support.definitions import TrialItemBlocked
from trial_support.reconcile import reduce_stream
from trial_support.tests.scripted_streams import (
    ANSWER_TEXT,
    BASELINE_MODEL,
    SIDECHAIN_MODEL,
    agreeing_stream,
    assistant_event,
    billed_usage,
    placeholder_event,
    stream_text,
    terminal_event,
    two_request_events,
)


def test_agreeing_stream_keeps_last_snapshots_and_final_message() -> None:
    reduction = reduce_stream(agreeing_stream(two_request_events()), BASELINE_MODEL)
    assert [each.generated_tokens for each in reduction.all_records] == [40, 25]
    assert reduction.final_message_text == ANSWER_TEXT
    assert reduction.has_final_generated_counts is True
    assert reduction.records_text.count("\n") == 2
    assert reduction.totals_by_model["records"][BASELINE_MODEL]["cache_read_input_tokens"] == 100


def test_sidechain_model_reconciles_separately() -> None:
    all_events = [*two_request_events(), assistant_event("msg_s", SIDECHAIN_MODEL, (1, 2, 3, 4), "toolu_1")]
    reduction = reduce_stream(agreeing_stream(all_events), BASELINE_MODEL)
    assert set(reduction.totals_by_model["modelUsage"]) == {BASELINE_MODEL, SIDECHAIN_MODEL}


def test_input_moved_between_models_is_a_mismatch_even_when_sums_agree() -> None:
    all_events = [*two_request_events(), assistant_event("msg_s", SIDECHAIN_MODEL, (1, 0, 0, 4), "toolu_1")]
    model_usage = billed_usage(all_events)
    model_usage[SIDECHAIN_MODEL]["inputTokens"] -= 1
    model_usage[BASELINE_MODEL]["inputTokens"] += 1
    with pytest.raises(TrialItemBlocked, match="input-mismatch"):
        reduce_stream(stream_text([*all_events, terminal_event(model_usage)]), BASELINE_MODEL)


def test_generated_mismatch_only_clears_the_final_flag() -> None:
    all_events = two_request_events()
    model_usage = billed_usage(all_events)
    model_usage[BASELINE_MODEL]["outputTokens"] = 1
    reduction = reduce_stream(stream_text([*all_events, terminal_event(model_usage)]), BASELINE_MODEL)
    assert reduction.has_final_generated_counts is False


@pytest.mark.parametrize(
    ("model_usage", "expected_text"),
    [
        (None, "no modelUsage"),
        ({BASELINE_MODEL: []}, "not an object"),
        ({BASELINE_MODEL: {"inputTokens": 1}}, "is not a count"),
        ({BASELINE_MODEL: {"inputTokens": True, "cacheCreationInputTokens": 0, "cacheReadInputTokens": 0, "outputTokens": 0}}, "is not a count"),
    ],
)
def test_unusable_model_usage_fails_closed(model_usage: object, expected_text: str) -> None:
    terminal = terminal_event({})
    terminal["modelUsage"] = model_usage
    with pytest.raises(TrialItemBlocked, match=expected_text):
        reduce_stream(stream_text([*two_request_events(), terminal]), BASELINE_MODEL)


def test_placeholders_beside_requests_are_dropped() -> None:
    all_events = [placeholder_event("msg_x"), *two_request_events()]
    reduction = reduce_stream(agreeing_stream(all_events), BASELINE_MODEL)
    assert [each.message_id for each in reduction.all_records] == ["msg_a", "msg_b"]


def test_error_max_turns_is_kept_and_missing_final_text_grades_as_empty() -> None:
    all_events = two_request_events()
    terminal = terminal_event(billed_usage(all_events), subtype="error_max_turns")
    terminal["is_error"] = False
    del terminal["result"]
    reduction = reduce_stream(stream_text([*all_events, terminal]), BASELINE_MODEL)
    assert reduction.final_message_text == ""
    assert reduction.terminal_subtype == "error_max_turns" and reduction.num_turns == 3


def test_sidechain_requests_on_another_model_may_outnumber_the_main_thread() -> None:
    all_sidechain = [assistant_event(f"msg_s{each}", SIDECHAIN_MODEL, (1, 1, 1, 1), "toolu_1") for each in range(5)]
    reduction = reduce_stream(agreeing_stream([*two_request_events(), *all_sidechain]), BASELINE_MODEL)
    assert len(reduction.all_records) == 7


def test_main_thread_request_on_another_model_is_a_mismatch() -> None:
    all_events = [*two_request_events(), assistant_event("msg_o", SIDECHAIN_MODEL, (1, 1, 1, 1))]
    with pytest.raises(TrialItemBlocked, match="served-model-mismatch"):
        reduce_stream(agreeing_stream(all_events), BASELINE_MODEL)


def test_model_billed_without_stream_requests_becomes_one_aggregate_record() -> None:
    all_events = two_request_events()
    model_usage = billed_usage(all_events)
    model_usage[SIDECHAIN_MODEL] = {"inputTokens": 410, "cacheCreationInputTokens": 7, "cacheReadInputTokens": 9, "outputTokens": 33}
    reduction = reduce_stream(stream_text([*all_events, terminal_event(model_usage)]), BASELINE_MODEL)
    assert [each.message_id for each in reduction.all_records] == ["msg_a", "msg_b", f"modelusage.{SIDECHAIN_MODEL}"]
    aggregate = reduction.all_records[-1]
    assert (aggregate.model, aggregate.uncached_input_tokens, aggregate.cache_write_tokens) == (SIDECHAIN_MODEL, 410, 7)
    assert (aggregate.cache_read_tokens, aggregate.generated_tokens) == (9, 33)
    assert reduction.all_aggregate_models == [SIDECHAIN_MODEL]
    assert reduction.request_count == 2 and reduction.first_context_length == 103
    assert reduction.has_final_generated_counts is True


def test_generated_mismatch_on_any_stream_model_clears_the_final_flag() -> None:
    all_events = [*two_request_events(), assistant_event("msg_s", SIDECHAIN_MODEL, (1, 2, 3, 4), "toolu_1")]
    model_usage = billed_usage(all_events)
    model_usage[SIDECHAIN_MODEL]["outputTokens"] += 1
    assert reduce_stream(stream_text([*all_events, terminal_event(model_usage)]), BASELINE_MODEL).has_final_generated_counts is False


@pytest.mark.parametrize(
    ("subtype", "is_error", "has_placeholder", "expected_label"),
    [
        ("error_during_execution", True, False, "unscorable-terminal-subtype"),
        ("error_max_budget_usd", True, False, "unscorable-terminal-subtype"),
        (None, False, False, "unscorable-terminal-subtype"),
        ("success", True, False, "api-error"),
        ("error_max_turns", True, True, "api-error"),
    ],
)
def test_terminal_events_that_are_not_scored_are_discarded(
    subtype: object, is_error: bool, has_placeholder: bool, expected_label: str
) -> None:
    all_events = [*([placeholder_event("msg_x")] if has_placeholder else []), *two_request_events()]
    terminal = terminal_event(billed_usage(two_request_events()))
    terminal["subtype"], terminal["is_error"] = subtype, is_error
    with pytest.raises(TrialItemBlocked, match=expected_label):
        reduce_stream(stream_text([*all_events, terminal]), BASELINE_MODEL)


def test_max_turns_counts_regardless_of_is_error() -> None:
    all_events = two_request_events()
    terminal = terminal_event(billed_usage(all_events), subtype="error_max_turns")
    assert terminal["is_error"] is True
    assert reduce_stream(stream_text([*all_events, terminal]), BASELINE_MODEL).terminal_subtype == "error_max_turns"


def test_malformed_usage_inside_an_assistant_event_is_unusable() -> None:
    broken_event = assistant_event("msg_a", BASELINE_MODEL, (1, 1, 1, 1))
    del broken_event["message"]["usage"]["output_tokens"]
    with pytest.raises(TrialItemBlocked, match="unusable-stream"):
        reduce_stream(stream_text([broken_event, terminal_event({})]), BASELINE_MODEL)
