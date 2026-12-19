"""End to end: the plugin's PreToolUse registrations send each handoff to the gate.

Each case picks the hooks.json entries whose matcher takes the tool name, using
Claude Code's matcher rules, runs each picked command hook with the plugin root
and project folder set and the tool call as JSON on standard input, and reads
the deny decisions they print. A picked command hook whose script is not
there, or that crashes, exits with an unexpected code or runs past its
timeout, fails the case. A handoff that names
a local file without its contents must come back denied by the handoff gate.
The same handoff built with ``handoff_packet.py build``, and a reply that only
mentions a file, must come back with no deny or block from any picked hook.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from hooks_constants.handoff_packet_constants import DENY_REASON_TEMPLATE, GIT_DIRECTORY_NAME

HOOKS_DIRECTORY = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = HOOKS_DIRECTORY.parent
BUILD_SCRIPT = HOOKS_DIRECTORY / "blocking" / "handoff_packet.py"
ALL_MATCH_EVERY_TOOL = ("", "*")
EXACT_NAMES_MATCHER = re.compile(r"[A-Za-z0-9_|]+")
PLUGIN_ROOT_SCRIPT_PATTERN = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/(?P<script>[^\s\"']+)")
HANDOFF_DENY_OPENING = DENY_REASON_TEMPLATE.split("{", 1)[0]
DEFAULT_HOOK_TIMEOUT_SECONDS = 60
SWITCH_ENVIRONMENT_NAME = "CI_TESTS_DISABLED"
SWITCH_TEST_NAME = "handoff-packet-registration"
ALL_PASSED_ENVIRONMENT_NAMES = ("PATH", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT")
ALLOW_EXIT_CODE = 0
BLOCKING_EXIT_CODE = 2
TRACEBACK_MARKER = "Traceback (most recent call last)"
ALL_MESSAGE_TOOLS_WITH_TEXT_KEY = (
    ("mcp__hearthbot__reply", "text"),
    ("mcp__hearthbot__post_message", "text"),
    ("mcp__hearthbot__update_message", "text"),
    ("mcp__hearthbot__start_thread_session", "instructions"),
    ("mcp__hearthbot__message_thread", "message"),
    ("mcp__claude-code-remote__send_message", "message"),
)


pytestmark = pytest.mark.skipif(
    SWITCH_TEST_NAME in re.split(r"[\s,]+", os.environ.get(SWITCH_ENVIRONMENT_NAME, "")),
    reason=f"{SWITCH_ENVIRONMENT_NAME} lists {SWITCH_TEST_NAME}",
)


def matcher_takes(matcher: str, tool_name: str) -> bool:
    """Return whether Claude Code runs a PreToolUse group with this matcher for the tool.

    An empty matcher or ``*`` takes every tool. A matcher of only letters,
    digits, underscores and bars names tools exactly. Any other matcher is a
    pattern searched anywhere in the tool name, and an invalid pattern takes
    no tool.
    """
    if matcher in ALL_MATCH_EVERY_TOOL:
        return True
    if EXACT_NAMES_MATCHER.fullmatch(matcher):
        return tool_name in matcher.split("|")
    try:
        return re.search(matcher, tool_name) is not None
    except re.error:
        return False


def _registered_commands(tool_name: str) -> list[tuple[str, int]]:
    registrations = json.loads((HOOKS_DIRECTORY / "hooks.json").read_text(encoding="utf-8"))
    all_groups = [
        each_group
        for each_group in registrations["hooks"]["PreToolUse"]
        if matcher_takes(each_group.get("matcher", ""), tool_name)
    ]
    all_commands = [
        (each_hook["command"], each_hook.get("timeout", DEFAULT_HOOK_TIMEOUT_SECONDS))
        for each_group in all_groups
        for each_hook in each_group["hooks"]
        if each_hook.get("type") == "command"
    ]
    all_missing_scripts = [
        each_match.group("script")
        for each_command, _ in all_commands
        for each_match in PLUGIN_ROOT_SCRIPT_PATTERN.finditer(each_command)
        if not (PLUGIN_ROOT / each_match.group("script")).is_file()
    ]
    assert all_missing_scripts == [], (
        f"{tool_name} picks hooks with no script: {all_missing_scripts}"
    )
    return all_commands


def _deny_reasons(command: str, completed: subprocess.CompletedProcess[str]) -> list[str]:
    assert completed.returncode in (ALLOW_EXIT_CODE, BLOCKING_EXIT_CODE), (
        f"{command} exited {completed.returncode}: {completed.stderr}"
    )
    assert TRACEBACK_MARKER not in completed.stderr, f"{command} crashed: {completed.stderr}"
    if completed.returncode == BLOCKING_EXIT_CODE:
        return [completed.stderr]
    all_reasons = []
    for each_line in completed.stdout.splitlines():
        try:
            hook_output = json.loads(each_line)
            decision = hook_output.get("hookSpecificOutput", {})
        except (json.JSONDecodeError, AttributeError):
            continue
        if hook_output.get("decision") == "block":
            all_reasons.append(hook_output.get("reason", ""))
        if decision.get("permissionDecision") == "deny":
            all_reasons.append(decision.get("permissionDecisionReason", ""))
    return all_reasons


def registered_hook_denials(
    tool_name: str, tool_input: dict[str, object], working_directory: Path
) -> list[str]:
    """Run each registered PreToolUse command hook for the call and return every deny or block reason.

    The hooks get only the plugin root, the project folder, a fresh home and
    the basic shell variables, so no session sign-in reaches them.
    """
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
        **{
            each_name: os.environ[each_name]
            for each_name in ALL_PASSED_ENVIRONMENT_NAMES
            if each_name in os.environ
        },
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_ROOT),
        "CLAUDE_PROJECT_DIR": str(working_directory),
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
        all_reasons.extend(_deny_reasons(each_command, completed))
    return all_reasons


def handoff_denials_naming(all_reasons: list[str], local_file: Path) -> list[str]:
    return [
        each_reason
        for each_reason in all_reasons
        if HANDOFF_DENY_OPENING in each_reason and local_file.as_posix() in each_reason
    ]


@pytest.fixture
def work_folder() -> Iterator[Path]:
    with tempfile.TemporaryDirectory() as folder_text:
        folder = Path(folder_text).resolve()
        assert not any(
            (each_directory / GIT_DIRECTORY_NAME).exists() for each_directory in folder.parents
        ), f"{folder} sits inside a git checkout, where the gate treats files differently"
        (folder / "home").mkdir()
        yield folder


@pytest.fixture
def local_notes(work_folder: Path) -> Path:
    notes = work_folder / "work" / "notes.md"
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


@pytest.mark.parametrize(("tool_name", "text_key"), ALL_MESSAGE_TOOLS_WITH_TEXT_KEY)
def test_should_deny_a_message_carrying_a_handoff_that_names_a_local_file(
    work_folder: Path, local_notes: Path, tool_name: str, text_key: str
) -> None:
    reasons = registered_hook_denials(
        tool_name, {text_key: folded_handoff(local_notes)}, work_folder
    )
    assert handoff_denials_naming(reasons, local_notes)


def test_should_deny_writing_a_handoff_file_that_names_a_local_file(
    work_folder: Path, local_notes: Path
) -> None:
    tool_input = {
        "file_path": str(work_folder / "out" / "handoff.md"),
        "content": f"# Handoff\n\nRead {local_notes.as_posix()} first.\n",
    }
    reasons = registered_hook_denials("Write", tool_input, work_folder)
    assert handoff_denials_naming(reasons, local_notes)


def test_should_deny_an_edit_that_names_a_local_file_in_a_handoff_file(
    work_folder: Path, local_notes: Path
) -> None:
    handoff_file = work_folder / "out" / "handoff.md"
    handoff_file.parent.mkdir()
    handoff_file.write_text("# Handoff\n\nStart from main.\n", encoding="utf-8")
    tool_input = {
        "file_path": str(handoff_file),
        "old_string": "Start from main.",
        "new_string": f"Start from main and read {local_notes.as_posix()}.",
    }
    reasons = registered_hook_denials("Edit", tool_input, work_folder)
    assert handoff_denials_naming(reasons, local_notes)


def test_should_deny_sending_a_handoff_file_that_names_a_local_file(
    work_folder: Path, local_notes: Path
) -> None:
    sent = work_folder / "out" / "handoff.md"
    sent.parent.mkdir()
    sent.write_text(folded_handoff(local_notes), encoding="utf-8")
    reasons = registered_hook_denials(
        "SendUserFile", {"files": [{"file_path": str(sent)}]}, work_folder
    )
    assert handoff_denials_naming(reasons, local_notes)


def test_should_allow_the_built_handoff_as_a_reply_and_as_a_file(
    work_folder: Path, local_notes: Path
) -> None:
    packet = built_handoff(folded_handoff(local_notes), work_folder)
    assert local_notes.read_text(encoding="utf-8").strip() in packet
    assert registered_hook_denials("mcp__hearthbot__reply", {"text": packet}, work_folder) == []
    write_input = {"file_path": str(work_folder / "out" / "handoff.md"), "content": packet}
    assert registered_hook_denials("Write", write_input, work_folder) == []


def test_should_allow_a_reply_that_only_mentions_a_local_file(
    work_folder: Path, local_notes: Path
) -> None:
    reply = {"text": f"I updated this file:\n\n```\n{local_notes.as_posix()}\n```\n"}
    assert registered_hook_denials("mcp__hearthbot__reply", reply, work_folder) == []
