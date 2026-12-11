"""Check which client events qualify a reply for verification."""

import pytest
from verified_reply import closing_reply


@pytest.mark.parametrize(
    ("host", "events"),
    [
        ("claude", [{"type": "result", "subtype": "error_during_execution", "result": "Draft"}]),
        ("codex", [
            {"type": "turn.started"},
            {"type": "item.completed", "item": {"type": "agent_message", "text": "Draft"}},
            {"type": "turn.failed"},
        ]),
        ("omp", [{"type": "agent_end", "messages": [
            {"role": "assistant", "stopReason": "aborted", "content": [{"type": "text", "text": "Draft"}]},
        ]}]),
    ],
)
def test_an_interrupted_turn_cannot_release_its_text(host, events):
    with pytest.raises(ValueError, match="completed text reply"):
        closing_reply(host, events)


def test_codex_releases_the_last_message_after_the_turn_completes():
    records = [
        {"type": "turn.started"},
        {"type": "item.completed", "item": {"type": "agent_message", "text": "I will check the counters."}},
        {"type": "item.completed", "item": {"type": "agent_message", "text": "CPU reached 88 percent."}},
        {"type": "turn.completed"},
    ]
    assert closing_reply("codex", records) == "CPU reached 88 percent."
