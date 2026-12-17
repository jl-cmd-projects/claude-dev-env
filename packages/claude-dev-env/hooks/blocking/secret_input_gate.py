"""Block unsafe direct Bitwarden writes without logging their contents."""

import json
import sys
from pathlib import Path

hooks_directory = str(Path(__file__).resolve().parent.parent)
if hooks_directory not in sys.path:
    sys.path.insert(0, hooks_directory)

from hooks_constants import secret_input_gate_constants as patterns
from hooks_constants.hook_block_logger import log_hook_block
from hooks_constants.piped_pytest_blocker_constants import WINDOWS_EXECUTABLE_SUFFIX
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.shell_command_wrappers import all_wrapped_command_segments, segment_program_and_arguments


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


def _requires_safe_write(command: str, shell_name: str) -> bool:
    if shell_name not in patterns.ALL_POSIX_SHELLS:
        command = patterns.POWERSHELL_CONTINUATION.sub("", command)
    if "bws" not in command.lower():
        return False
    writer = patterns.WRITERS.get(shell_name)
    if writer and writer.fullmatch(command.strip()):
        return False
    normalized = patterns.BWS_ASSIGNMENT_PREFIX.sub(r"\1;", command)
    return any(
        program == "bws" and _is_bws_write(all_arguments)
        for program, all_arguments in map(segment_program_and_arguments, all_wrapped_command_segments(normalized))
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
