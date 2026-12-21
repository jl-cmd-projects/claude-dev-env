"""End to end: the registered route hook, run as Claude Code runs it, sets each spawn's effort."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK_PATH = Path(__file__).resolve().parent / "subagent_effort_route_hook.py"


def _effort_the_spawn_runs_at(tool_input: dict[str, str]) -> str:
    payload = {
        "hook_event_name": "PreToolUse",
        "tool_name": "Agent",
        "session_id": "effort-e2e",
        "tool_input": {"description": "d", "prompt": "p", **tool_input},
    }
    completed = subprocess.run(
        [sys.executable, str(HOOK_PATH)],
        input=json.dumps(payload),
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    if not completed.stdout.strip():
        return tool_input["effort"]
    return json.loads(completed.stdout)["hookSpecificOutput"]["updatedInput"]["effort"]


@pytest.mark.parametrize(
    ("tool_input", "effort"),
    [
        ({"model": "opus"}, "low"),
        ({"model": "sonnet"}, "low"),
        ({"model": "sonnet", "effort": "medium"}, "medium"),
        ({"model": "opus", "effort": "high"}, "high"),
        ({"model": "fable", "effort": "high"}, "low"),
        ({"model": "haiku", "effort": "max"}, "low"),
    ],
)
def test_a_spawn_runs_at_the_default_or_the_allowed_effort_it_asked_for(
    tool_input: dict[str, str], effort: str
) -> None:
    assert _effort_the_spawn_runs_at(tool_input) == effort
