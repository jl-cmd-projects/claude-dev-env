"""Exercise the screen-bound packets with the shared reply checker."""

import asyncio
from pathlib import Path

from codex_verified_display import ReplyFilter, check


def test_draft_has_no_display_packet_before_completion(tmp_path: Path) -> None:
    async def turn() -> None:
        reply = ReplyFilter(lambda text: check(tmp_path, text))
        assert await reply.forward({"method": "item/agentMessage/delta", "params": {"delta": "CPU"}}) is None
        started = {"method": "item/started", "params": {"item": {"type": "agentMessage", "text": "Draft"}}}
        assert await reply.forward(started) == {
            "method": "item/started", "params": {"item": {"type": "agentMessage", "text": ""}},
        }
        assert await reply.forward({"method": "rawResponseItem/completed", "params": {"text": "Draft"}}) is None
        item = {"type": "agentMessage", "text": "CPU reached 88 percent."}
        completed = {"method": "item/completed", "params": {"item": item}}
        assert await reply.forward(completed) == {
            "method": "item/completed",
            "params": {"item": {"type": "agentMessage", "text": "CPU reached 88 percent."}},
        }

    asyncio.run(turn())


def test_blocked_report_link_stays_out_of_completion_and_history(tmp_path: Path) -> None:
    async def turn() -> None:
        reply = ReplyFilter(lambda text: check(tmp_path, text))
        missing_report = "[Open report](absent.html)"
        for packet in (
            {"method": "item/completed", "params": {"item": {"type": "agentMessage", "text": missing_report}}},
            {"id": 1, "result": {"thread": {"turns": [{"items": [{"type": "agentMessage", "text": missing_report}]}]}}},
        ):
            forwarded = await reply.forward(packet)
            assert missing_report not in str(forwarded)
            assert "Reply withheld." in str(forwarded)

    asyncio.run(turn())
