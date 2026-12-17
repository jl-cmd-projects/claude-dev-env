"""Block unsafe direct Bitwarden writes without logging their contents."""

import json
import sys
import uuid
from pathlib import Path

hooks_directory = str(Path(__file__).resolve().parent.parent)
if hooks_directory not in sys.path:
    sys.path.insert(0, hooks_directory)

from hooks_constants import secret_input_gate_constants as patterns
from hooks_constants.hook_block_logger import log_hook_block
from hooks_constants.piped_pytest_blocker_constants import WINDOWS_EXECUTABLE_SUFFIX
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.shell_command_pipeline import pipeline_segments_for_command
from hooks_constants.shell_command_wrappers import (
    all_wrapped_command_segments,
    all_wrapped_command_texts,
    quoted_line_breaks_joined,
    segment_program_and_arguments,
)


def _is_bws_write(all_arguments: list[str]) -> bool:
    if all_arguments[:-1] in patterns.ALL_BWS_WRITE_OPERATIONS and all_arguments[-1] in patterns.ALL_BWS_HELP_OPTIONS:
        return False
    all_positionals = []
    remaining_arguments = iter(all_arguments)
    for each_argument in remaining_arguments:
        if each_argument in patterns.ALL_BWS_OPTIONS_WITH_ARGUMENTS:
            next(remaining_arguments, None)
            continue
        if not each_argument.startswith("-"):
            all_positionals.append(each_argument)
    command_word_count = 2
    return all_positionals[:command_word_count] in patterns.ALL_BWS_WRITE_OPERATIONS


def _unused_marker(text: str) -> str:
    """Return the first private-use character the text does not hold, else a fresh token."""
    return next(
        (
            each_character
            for each_character in map(chr, patterns.ALL_MARKER_CODE_POINTS)
            if each_character not in text
        ),
        uuid.uuid4().hex,
    )


def _executed_segments(command: str) -> list[list[str]]:
    """Return each segment the shell may run, read both with and without quoted line breaks.

    The raw parse splits at every line break. The second walk keeps a quoted
    line break inside its argument, and the command string a wrapper runs gets
    its line breaks back before it is parsed in turn. The gate checks both, so
    a quote the line tracker misreads never hides a write. Each text gets a
    marker character it does not hold, so no input can turn a marker into a
    line break.
    """
    all_segments: list[list[str]] = all_wrapped_command_segments(command)
    all_seen_texts: set[str] = set()
    all_pending_texts = [command]
    while all_pending_texts:
        each_text = all_pending_texts.pop()
        if each_text in all_seen_texts:
            continue
        all_seen_texts.add(each_text)
        marker = _unused_marker(each_text)
        marked_text = quoted_line_breaks_joined(each_text, marker)
        all_segments.extend(
            each_segment for each_segment, _following_operator in pipeline_segments_for_command(marked_text)
        )
        all_pending_texts.extend(
            each_inner_text.replace(marker, "\n")
            for each_inner_text in all_wrapped_command_texts(marked_text)[1:]
        )
    return all_segments


def _requires_safe_write(command: str, shell_name: str) -> bool:
    if shell_name not in patterns.ALL_POSIX_SHELLS:
        command = patterns.POWERSHELL_CONTINUATION.sub("", command)
    writer = patterns.WRITERS.get(shell_name)
    if writer and writer.fullmatch(command.strip()):
        return False
    normalized = patterns.BWS_ASSIGNMENT_PREFIX.sub(r"\1;", command)
    return any(
        program == "bws" and _is_bws_write(all_arguments)
        for program, all_arguments in map(segment_program_and_arguments, _executed_segments(normalized))
    )


def main() -> None:
    """Read the hook payload and report a fixed reason for a denied write."""
    payload = read_hook_input_dictionary_from_stdin() or {}
    tool = payload.get("tool_name")
    fields = payload.get("tool_input")
    if not isinstance(tool, str) or not isinstance(fields, dict):
        return
    if tool not in (*patterns.ALL_NATIVE_SHELL_TOOLS, *patterns.ALL_GENERIC_SHELL_TOOLS):
        return
    command = fields.get("command") or fields.get("cmd")
    if not isinstance(command, str):
        return
    if (
        tool == "Bash"
        and "shell" not in fields
        and fields.get("command") == command
        and patterns.WINDOWS_WRITER.fullmatch(command.strip())
    ):
        return
    shell = tool if tool in patterns.ALL_NATIVE_SHELL_TOOLS else fields.get("shell", "")
    shell_name = Path(str(shell).replace("\\", "/")).name.lower().removesuffix(WINDOWS_EXECUTABLE_SUFFIX)
    if _requires_safe_write(command, shell_name):
        log_hook_block("secret_input_gate.py", "PreToolUse", patterns.DENY_REASON, tool)
        decision = {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": patterns.DENY_REASON,
        }
        sys.stdout.write(json.dumps({"hookSpecificOutput": decision}))


if __name__ == "__main__":
    main()
