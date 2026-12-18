"""The operator route check runs on a Duet message tool call before the message posts."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from hooks_constants.tool_names import ALL_USER_FACING_TOOL_NAMES, hook_matcher

GATE_PATH = Path(__file__).resolve().parent / "operator_route_message_gate.py"
HOOKS_MANIFEST_PATH = GATE_PATH.parent.parent / "hooks.json"
WORKER_REPLY = "Local worker: it uploads the 10 files from your PC, then I check the sizes."
SETTING_REPLY = "You allow two hosts in Network access. Right now this environment blocks both."


def _run_gate(tmp_path: Path, tool_name: str, all_tool_input_fields: dict[str, object]) -> dict[str, object]:
    payload = {
        "hook_event_name": "PreToolUse",
        "session_id": "duet-session",
        "tool_name": tool_name,
        "tool_input": all_tool_input_fields,
    }
    completed_process = subprocess.run(
        [sys.executable, str(GATE_PATH)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env={"PATH": "", "TMPDIR": str(tmp_path), "HOME": str(tmp_path)},
        check=False,
    )
    assert completed_process.returncode == 0, completed_process.stderr
    return json.loads(completed_process.stdout) if completed_process.stdout.strip() else {}


def test_should_deny_a_duet_reply_that_sends_work_to_the_users_pc_once(tmp_path: Path) -> None:
    first_output = _run_gate(tmp_path, "mcp__hearthbot__reply", {"text": WORKER_REPLY})
    decision = first_output["hookSpecificOutput"]
    assert decision["permissionDecision"] == "deny"
    assert '("Local worker")' in decision["permissionDecisionReason"]
    assert _run_gate(tmp_path, "mcp__hearthbot__reply", {"text": WORKER_REPLY}) == {}


@pytest.mark.parametrize(
    ("tool_name", "all_tool_input_fields"),
    [
        ("mcp__hearthbot__reply", {"text": SETTING_REPLY}),
        ("mcp__hearthbot__reply", {"text": "", "attached_outputs": [{"kind": "file", "ref": "Local worker"}]}),
    ],
)
def test_should_let_a_message_that_sends_no_work_outside_post(
    tmp_path: Path, tool_name: str, all_tool_input_fields: dict[str, object]
) -> None:
    assert _run_gate(tmp_path, tool_name, all_tool_input_fields) == {}


def test_should_run_for_every_user_facing_tool_in_the_hooks_manifest() -> None:
    all_pre_tool_use_groups = json.loads(HOOKS_MANIFEST_PATH.read_text())["hooks"]["PreToolUse"]
    all_gate_matchers = [
        each_group["matcher"]
        for each_group in all_pre_tool_use_groups
        for each_hook in each_group["hooks"]
        if str(each_hook.get("command", "")).endswith("/blocking/operator_route_message_gate.py")
    ]
    assert all_gate_matchers == [hook_matcher(ALL_USER_FACING_TOOL_NAMES)]
