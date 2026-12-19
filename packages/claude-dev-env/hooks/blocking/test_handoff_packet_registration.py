"""End to end: the plugin's PreToolUse registrations send each handoff to the gate.

Each case picks the hooks.json entries whose matcher takes the tool name, as
Claude Code picks them, runs their commands with the plugin root filled in and
the tool call as JSON on standard input, and reads the deny decisions they
print. A handoff that names a local file without its contents must come back
denied by the handoff gate. The same handoff built with ``handoff_packet.py
build``, and a reply that only mentions a file, must come back with no deny
from it.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from hooks_constants.handoff_packet_constants import DENY_REASON_TEMPLATE

HOOKS_DIRECTORY = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = HOOKS_DIRECTORY.parent
BUILD_SCRIPT = HOOKS_DIRECTORY / "blocking" / "handoff_packet.py"
ALL_MATCH_EVERY_TOOL = ("", "*")
HANDOFF_DENY_OPENING = DENY_REASON_TEMPLATE.split("{", 1)[0]
DEFAULT_HOOK_TIMEOUT_SECONDS = 60
BLOCKING_EXIT_CODE = 2


def _registered_commands(tool_name: str) -> list[tuple[str, int]]:
    registrations = json.loads((HOOKS_DIRECTORY / "hooks.json").read_text(encoding="utf-8"))
    all_groups = [
        each_group
        for each_group in registrations["hooks"]["PreToolUse"]
        if each_group.get("matcher", "") in ALL_MATCH_EVERY_TOOL
        or re.fullmatch(each_group["matcher"], tool_name)
    ]
    return [
        (each_hook["command"], each_hook.get("timeout", DEFAULT_HOOK_TIMEOUT_SECONDS))
        for each_group in all_groups
        for each_hook in each_group["hooks"]
        if each_hook.get("type") == "command"
    ]


def _deny_reasons(completed: subprocess.CompletedProcess[str]) -> list[str]:
    if completed.returncode == BLOCKING_EXIT_CODE:
        return [completed.stderr]
    all_reasons = []
    for each_line in completed.stdout.splitlines():
        try:
            decision = json.loads(each_line).get("hookSpecificOutput", {})
        except (json.JSONDecodeError, AttributeError):
            continue
        if decision.get("permissionDecision") == "deny":
            all_reasons.append(decision.get("permissionDecisionReason", ""))
    return all_reasons


def handoff_denials(
    tool_name: str, tool_input: dict[str, object], working_directory: Path
) -> list[str]:
    """Run every registered PreToolUse hook for the call and return the handoff gate's denials."""
    payload = json.dumps(
        {
            "hook_event_name": "PreToolUse",
            "session_id": "handoff-registration-test",
            "cwd": str(working_directory),
            "tool_name": tool_name,
            "tool_input": tool_input,
        }
    )
    hook_environment = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_ROOT),
        "HOME": str(working_directory / "home"),
    }
    all_reasons = []
    for each_command, each_timeout in _registered_commands(tool_name):
        completed = subprocess.run(
            ["bash", "-c", each_command],
            input=payload,
            capture_output=True,
            text=True,
            cwd=working_directory,
            env=hook_environment,
            timeout=each_timeout,
            check=False,
        )
        all_reasons.extend(_deny_reasons(completed))
    return [each_reason for each_reason in all_reasons if HANDOFF_DENY_OPENING in each_reason]


@pytest.fixture
def local_notes(tmp_path: Path) -> Path:
    (tmp_path / "home").mkdir()
    notes = tmp_path / "work" / "notes.md"
    notes.parent.mkdir()
    notes.write_text("Run session setup first.\nPull request 12644 next.\n", encoding="utf-8")
    return notes


def folded_handoff(notes: Path) -> str:
    return "\n".join(
        (
            "## What this does",
            "",
            "The next session picks up the check work.",
            "",
            "<details><summary>Full detail</summary>",
            "",
            f"Read {notes.as_posix()} before you start.",
            "",
            "</details>",
            "",
        )
    )


def built_handoff(draft_text: str, folder: Path) -> str:
    draft = folder / "draft.md"
    built = folder / "built.md"
    draft.write_text(draft_text, encoding="utf-8")
    subprocess.run(
        ["python3", str(BUILD_SCRIPT), "build", str(draft), "-o", str(built)],
        capture_output=True,
        text=True,
        check=True,
    )
    return built.read_text(encoding="utf-8")


def test_should_deny_a_reply_carrying_a_handoff_that_names_a_local_file(
    tmp_path: Path, local_notes: Path
) -> None:
    reasons = handoff_denials(
        "mcp__hearthbot__reply", {"text": folded_handoff(local_notes)}, tmp_path
    )
    assert reasons
    assert local_notes.as_posix() in reasons[0]


def test_should_deny_writing_a_handoff_file_that_names_a_local_file(
    tmp_path: Path, local_notes: Path
) -> None:
    tool_input = {
        "file_path": str(tmp_path / "out" / "handoff.md"),
        "content": f"# Handoff\n\nRead {local_notes.as_posix()} first.\n",
    }
    assert handoff_denials("Write", tool_input, tmp_path)


def test_should_deny_sending_a_handoff_file_that_names_a_local_file(
    tmp_path: Path, local_notes: Path
) -> None:
    sent = tmp_path / "out" / "handoff.md"
    sent.parent.mkdir()
    sent.write_text(folded_handoff(local_notes), encoding="utf-8")
    assert handoff_denials("SendUserFile", {"files": [{"file_path": str(sent)}]}, tmp_path)


def test_should_allow_the_built_handoff_as_a_reply_and_as_a_file(
    tmp_path: Path, local_notes: Path
) -> None:
    packet = built_handoff(folded_handoff(local_notes), tmp_path)
    assert local_notes.read_text(encoding="utf-8").strip() in packet
    assert handoff_denials("mcp__hearthbot__reply", {"text": packet}, tmp_path) == []
    write_input = {"file_path": str(tmp_path / "out" / "handoff.md"), "content": packet}
    assert handoff_denials("Write", write_input, tmp_path) == []


def test_should_allow_a_reply_that_only_mentions_a_local_file(
    tmp_path: Path, local_notes: Path
) -> None:
    reply = {"text": f"I updated {local_notes.as_posix()}."}
    assert handoff_denials("mcp__hearthbot__reply", reply, tmp_path) == []
