#!/usr/bin/env python3
"""Read the unattended instruction source, the local opt-in, and the session kind, and build the broker launch profile.

The instruction source is ``unattended.json`` beside this ``scripts`` folder.
It is the one file every harness adapter reads: the batching paragraph, the
parts an unattended run skips, the rule files only an attended session needs,
and the six built-in tools the pruning switch keeps.

One part acts unless the opt-in file turns it off: a ``claude`` print run the
broker launches leaves out the rule files only an attended session needs. The
rest waits for the opt-in file. The opt-in is the file
``OPT_IN_FILE_NAME`` in the managed root, the folder ``CLAUDE_CONFIG_DIR_ENVIRONMENT_VARIABLE``
names or else ``~/.claude``, or the file ``OPT_IN_FILE_ENVIRONMENT_VARIABLE``
names. No install writes it. Only a JSON ``true`` turns a switch on::

    no file, unreadable, or "enabled": "yes"   -> every switch off; the attended-only rule files still stay out
    {"enabled": false}                         -> nothing acts; the broker launches the child as written
    {"enabled": true}                          -> the adapter on; no batching paragraph, pruning off, CI jobs included
    {"enabled": true, "send_batching_paragraph": true, "prune_tools_and_mcp": true, "exempt_ci_jobs": true} -> every switch on

A session is unattended when the CLI says so through
``SESSION_ATTENDED_ENVIRONMENT_VARIABLE``, or when the CLI process that
``CLI_PROCESS_ENVIRONMENT_VARIABLE`` names was started with the print flag::

    attended variable "0"                         -> unattended, a cold print run
    attended variable "1", CLI argv carries -p    -> unattended, a print run an attended session started
    attended variable "1", no print flag          -> attended, a terminal or desktop session
    no signal readable                            -> attended

The adapter is active when the opt-in is on and the session is unattended,
unless ``exempt_ci_jobs`` is on and ``CI_JOB_ENVIRONMENT_VARIABLE`` reads
``CI_JOB_TEXT``.

The broker launch profile adds flags to a ``claude`` print command only, in
front of the child's own words, and leaves every other command untouched.
Pruning adds flags only while the opt-in is on::

    claude -p ... --allowedTools Bash   -> claude --settings <profile> -p ...
    pruning on, no child --tools, a mode that asks before tools -> claude --tools Read,Edit,Write,Glob,Grep,Bash --mcp-config <empty> --strict-mcp-config --settings <profile> ...
    child has --restricted or --bare    -> unchanged
    child has --settings                -> unchanged
    child has --tools                   -> no --tools
    child in bypassPermissions or auto mode, or --dangerously-skip-permissions, with no --allowedTools -> no --tools
    child has --allowedTools Skill,Agent, in any permission mode -> --tools Read,Edit,Write,Glob,Grep,Bash,Skill,Agent
    child has --disallowedTools only, a mode that asks before tools -> --tools with the six alone
    child has an MCP flag               -> no MCP flags
    codex, an interactive claude, or a print flag after "--"   -> unchanged
    CI exemption on and a GitHub Actions job    -> unchanged
    "enabled": false                    -> unchanged
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import NamedTuple

_scripts_directory = str(Path(__file__).resolve().parent)
if _scripts_directory not in sys.path:
    sys.path.insert(0, _scripts_directory)
_config_directory = str(Path(__file__).resolve().parent / "config")
if _config_directory not in sys.path:
    sys.path.insert(0, _config_directory)

from process_command_line import cli_process_arguments
from unattended_adapter_scripts_constants.unattended_adapter_constants import (
    ALL_ALLOWED_TOOLS_FLAGS,
    ALL_EVERY_TOOL_PERMISSION_MODES,
    ALL_FILES_GLOB,
    ALL_MCP_FLAGS,
    ALL_PRINT_FLAGS,
    ALL_PROFILE_SKIPPING_FLAGS,
    ALL_SKIP_PERMISSIONS_FLAGS,
    ALL_TOOL_FLAGS,
    ATTENDED_ONLY_RULE_FILES_KEY,
    BATCHING_PARAGRAPH_KEY,
    CI_JOB_ENVIRONMENT_VARIABLE,
    CI_JOB_TEXT,
    CLAUDE_CONFIG_DIR_ENVIRONMENT_VARIABLE,
    CLAUDE_MD_EXCLUDES_KEY,
    CLAUDE_PROGRAM_STEM,
    CLI_PROCESS_ENVIRONMENT_VARIABLE,
    DEFAULT_MANAGED_ROOT_NAME,
    EMPTY_MCP_CONFIG_TEXT,
    END_OF_OPTIONS_WORD,
    FLAG_VALUE_SEPARATOR,
    INSTRUCTION_SOURCE_FILE_NAME,
    MCP_CONFIG_FLAG,
    MCP_TOOL_PREFIX,
    OPT_IN_BATCHING_KEY,
    OPT_IN_ENABLED_KEY,
    OPT_IN_EXEMPT_CI_KEY,
    OPT_IN_FILE_ENVIRONMENT_VARIABLE,
    OPT_IN_FILE_NAME,
    OPT_IN_PRUNE_KEY,
    OPTION_PREFIX,
    PERMISSION_MODE_FLAG,
    PRUNED_BUILT_IN_TOOLS_KEY,
    SESSION_ATTENDED_ENVIRONMENT_VARIABLE,
    SETTINGS_ENVIRONMENT_KEY,
    SETTINGS_FLAG,
    SKIPPED_PART_ID_KEY,
    SKIPPED_PARTS_KEY,
    STRICT_MCP_CONFIG_FLAG,
    TOOL_NAME_PATTERN,
    TOOL_NAME_SEPARATOR,
    TOOL_PATTERN_CLOSING,
    TOOL_PATTERN_OPENING,
    TOOLS_FLAG,
    UNATTENDED_SESSION_TEXT,
    USER_CLAUDE_MD_FILE_NAME,
    USER_RULES_DIRECTORY_NAME,
)


class InstructionSource(NamedTuple):
    """The canonical unattended instructions every harness adapter reads."""

    batching_paragraph: str
    all_skipped_part_ids: tuple[str, ...]
    all_attended_only_rule_files: tuple[str, ...]
    all_pruned_built_in_tools: tuple[str, ...]


class OptIn(NamedTuple):
    """The local switches.

    Four are off unless the opt-in file sets them to JSON ``true``.
    ``is_switched_off`` is on when the file sets ``enabled`` to JSON ``false``.
    """

    is_enabled: bool
    should_prune_tools_and_mcp: bool
    should_exempt_ci_jobs: bool
    should_send_batching_paragraph: bool
    is_switched_off: bool = False


def instruction_source_path() -> Path:
    """Return the path of ``unattended.json``, the folder above this ``scripts`` folder.

    Returns:
        The instruction source path.
    """
    return Path(__file__).resolve().parent.parent / INSTRUCTION_SOURCE_FILE_NAME


def load_instruction_source() -> InstructionSource:
    """Return the batching paragraph, the skipped part ids, the attended-only rule files, and the pruned tool list from ``unattended.json``.

    Returns:
        The parsed instruction source.
    """
    all_fields = json.loads(instruction_source_path().read_text(encoding="utf-8"))
    return InstructionSource(
        all_fields[BATCHING_PARAGRAPH_KEY],
        tuple(each_skipped_part[SKIPPED_PART_ID_KEY] for each_skipped_part in all_fields[SKIPPED_PARTS_KEY]),
        tuple(all_fields[ATTENDED_ONLY_RULE_FILES_KEY]),
        tuple(all_fields[PRUNED_BUILT_IN_TOOLS_KEY]),
    )


def opt_in_file_path(all_environment: Mapping[str, str], home_directory: Path) -> Path:
    """Return the opt-in file: the named file, else the one in the configured root, else the one in ``~/.claude``.

    Args:
        all_environment: The environment that may name the file or the configured root.
        home_directory: The user's home folder.

    Returns:
        The path the opt-in is read from.
    """
    named_file = all_environment.get(OPT_IN_FILE_ENVIRONMENT_VARIABLE, "").strip()
    if named_file:
        return Path(named_file)
    configured_root = all_environment.get(CLAUDE_CONFIG_DIR_ENVIRONMENT_VARIABLE, "").strip()
    managed_root = Path(configured_root) if configured_root else home_directory / DEFAULT_MANAGED_ROOT_NAME
    return managed_root / OPT_IN_FILE_NAME


def read_opt_in(opt_in_path: Path) -> OptIn:
    """Return the switches the opt-in file sets.

    Args:
        opt_in_path: The opt-in file.

    Returns:
        The switches; every switch is off when the file is missing, unreadable, or not a JSON object.
    """
    try:
        all_fields = json.loads(opt_in_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return OptIn(False, False, False, False)
    if not isinstance(all_fields, dict):
        return OptIn(False, False, False, False)
    return OptIn(
        all_fields.get(OPT_IN_ENABLED_KEY) is True,
        all_fields.get(OPT_IN_PRUNE_KEY) is True,
        all_fields.get(OPT_IN_EXEMPT_CI_KEY) is True,
        all_fields.get(OPT_IN_BATCHING_KEY) is True,
        all_fields.get(OPT_IN_ENABLED_KEY) is False,
    )


def _option_words(all_arguments: Sequence[str]) -> list[str]:
    all_words = list(all_arguments[1:])
    if END_OF_OPTIONS_WORD in all_words:
        return all_words[: all_words.index(END_OF_OPTIONS_WORD)]
    return all_words


def _sets_flag(all_option_words: Sequence[str], all_flags: frozenset[str]) -> bool:
    return any(each_word.split(FLAG_VALUE_SEPARATOR, 1)[0] in all_flags for each_word in all_option_words)


def has_print_flag(all_arguments: Sequence[str]) -> bool:
    """Return True when a word after the program and before any ``--`` is ``-p`` or ``--print``, alone or with ``=<value>``.

    Args:
        all_arguments: A command, program first.

    Returns:
        Whether the command starts a print run.
    """
    return _sets_flag(_option_words(all_arguments), ALL_PRINT_FLAGS)


def is_unattended_session(
    all_environment: Mapping[str, str],
    read_process_arguments: Callable[[int], list[str] | None] = cli_process_arguments,
) -> bool:
    """Return True when the CLI reports an unattended session or its process carries the print flag.

    Args:
        all_environment: The hook's environment.
        read_process_arguments: Reads the argument words of a process id.

    Returns:
        Whether the session is unattended.
    """
    if all_environment.get(SESSION_ATTENDED_ENVIRONMENT_VARIABLE) == UNATTENDED_SESSION_TEXT:
        return True
    process_text = all_environment.get(CLI_PROCESS_ENVIRONMENT_VARIABLE, "").strip()
    if not process_text.isdigit():
        return False
    all_arguments = read_process_arguments(int(process_text))
    return all_arguments is not None and has_print_flag(all_arguments)


def is_ci_job(all_environment: Mapping[str, str]) -> bool:
    """Return True when the environment carries the variable GitHub sets in every job step.

    Args:
        all_environment: The environment to read.

    Returns:
        Whether the process runs inside a GitHub Actions job.
    """
    return all_environment.get(CI_JOB_ENVIRONMENT_VARIABLE) == CI_JOB_TEXT


def is_adapter_active(
    all_environment: Mapping[str, str],
    home_directory: Path,
    read_process_arguments: Callable[[int], list[str] | None] = cli_process_arguments,
) -> bool:
    """Return True when the opt-in is on, no CI exemption applies, and the session is unattended.

    Args:
        all_environment: The hook's environment.
        home_directory: The user's home folder.
        read_process_arguments: Reads the argument words of a process id.

    Returns:
        Whether the hooks act for the unattended adapter.
    """
    opt_in = read_opt_in(opt_in_file_path(all_environment, home_directory))
    if not opt_in.is_enabled:
        return False
    if opt_in.should_exempt_ci_jobs and is_ci_job(all_environment):
        return False
    return is_unattended_session(all_environment, read_process_arguments)


def adapter_batching_paragraph(all_environment: Mapping[str, str], home_directory: Path) -> str | None:
    """Return the batching paragraph when the opt-in turns its own switch on, else None.

    Args:
        all_environment: The hook's environment.
        home_directory: The user's home folder.

    Returns:
        The paragraph from the instruction source, or None while its switch is off.
    """
    if not read_opt_in(opt_in_file_path(all_environment, home_directory)).should_send_batching_paragraph:
        return None
    return load_instruction_source().batching_paragraph


def _is_claude_print_command(all_argv: Sequence[str]) -> bool:
    return bool(all_argv) and Path(all_argv[0]).stem.lower() == CLAUDE_PROGRAM_STEM and has_print_flag(all_argv)


def _top_level_entries(tool_list_text: str) -> list[str]:
    all_entries: list[str] = []
    entry_characters: list[str] = []
    pattern_depth = 0
    for each_character in tool_list_text:
        if each_character == TOOL_PATTERN_OPENING:
            pattern_depth += 1
        elif each_character == TOOL_PATTERN_CLOSING and pattern_depth:
            pattern_depth -= 1
        if not pattern_depth and (each_character == TOOL_NAME_SEPARATOR or each_character.isspace()):
            all_entries.append("".join(entry_characters))
            entry_characters = []
        else:
            entry_characters.append(each_character)
    all_entries.append("".join(entry_characters))
    return all_entries


def _tool_names_in(tool_list_text: str) -> list[str]:
    all_names = [each_entry.split(TOOL_PATTERN_OPENING, 1)[0] for each_entry in _top_level_entries(tool_list_text)]
    return [
        each_name
        for each_name in all_names
        if re.fullmatch(TOOL_NAME_PATTERN, each_name) and not each_name.startswith(MCP_TOOL_PREFIX)
    ]


def _allowed_tool_lists(all_option_words: Sequence[str]) -> list[str]:
    all_tool_lists: list[str] = []
    is_reading_allowed_tools = False
    for each_word in all_option_words:
        is_option = each_word.startswith(OPTION_PREFIX)
        if is_reading_allowed_tools and not is_option:
            all_tool_lists.append(each_word)
            continue
        flag, separator, joined_tool_list = each_word.partition(FLAG_VALUE_SEPARATOR)
        is_allowed_tools_flag = is_option and flag in ALL_ALLOWED_TOOLS_FLAGS
        is_reading_allowed_tools = is_allowed_tools_flag and not separator
        if is_allowed_tools_flag and separator:
            all_tool_lists.append(joined_tool_list)
    return all_tool_lists


def _allowed_tool_names(all_option_words: Sequence[str]) -> list[str]:
    return [
        each_name
        for each_tool_list in _allowed_tool_lists(all_option_words)
        for each_name in _tool_names_in(each_tool_list)
    ]


def _pruned_tool_names(all_option_words: Sequence[str]) -> list[str]:
    all_tool_names = list(load_instruction_source().all_pruned_built_in_tools)
    for each_name in _allowed_tool_names(all_option_words):
        if each_name not in all_tool_names:
            all_tool_names.append(each_name)
    return all_tool_names


def _permission_mode_at(all_option_words: Sequence[str], word_index: int) -> str | None:
    flag, separator, joined_mode = all_option_words[word_index].partition(FLAG_VALUE_SEPARATOR)
    if flag != PERMISSION_MODE_FLAG:
        return None
    if separator:
        return joined_mode
    all_following_words = all_option_words[word_index + 1 :]
    return all_following_words[0] if all_following_words else None


def _last_permission_mode(all_option_words: Sequence[str]) -> str | None:
    all_modes = [
        each_mode
        for each_index in range(len(all_option_words))
        if (each_mode := _permission_mode_at(all_option_words, each_index)) is not None
    ]
    return all_modes[-1] if all_modes else None


def _asks_for_every_tool(all_option_words: Sequence[str]) -> bool:
    if _sets_flag(all_option_words, ALL_ALLOWED_TOOLS_FLAGS):
        return False
    if _sets_flag(all_option_words, ALL_SKIP_PERMISSIONS_FLAGS):
        return True
    return _last_permission_mode(all_option_words) in ALL_EVERY_TOOL_PERMISSION_MODES


def _pruning_words(all_option_words: Sequence[str], mcp_config_path: Path) -> list[str]:
    all_pruning_words: list[str] = []
    if not _sets_flag(all_option_words, ALL_TOOL_FLAGS) and not _asks_for_every_tool(all_option_words):
        pruned_tools = TOOL_NAME_SEPARATOR.join(_pruned_tool_names(all_option_words))
        all_pruning_words.extend([TOOLS_FLAG, pruned_tools])
    if not _sets_flag(all_option_words, ALL_MCP_FLAGS):
        all_pruning_words.extend([MCP_CONFIG_FLAG, str(mcp_config_path), STRICT_MCP_CONFIG_FLAG])
    return all_pruning_words


def launch_profile_arguments(
    all_argv: Sequence[str],
    opt_in: OptIn,
    all_environment: Mapping[str, str],
    profile_path: Path,
    mcp_config_path: Path,
) -> list[str]:
    """Return the child command with the unattended profile flags in front of its own words.

    Args:
        all_argv: The child command, program first.
        opt_in: The local switches. A file that sets ``enabled`` to ``false``
            leaves the command as written. The CI exemption applies whether or
            not the adapter is on, and pruning only while it is on.
        all_environment: The broker's environment, read for the CI exemption.
        profile_path: The settings file the profile passes.
        mcp_config_path: The empty MCP config the pruning switch passes.

    Returns:
        The command to launch, equal to ``all_argv`` whenever no profile applies.
    """
    unchanged = list(all_argv)
    if opt_in.is_switched_off or not _is_claude_print_command(all_argv):
        return unchanged
    if opt_in.should_exempt_ci_jobs and is_ci_job(all_environment):
        return unchanged
    all_option_words = _option_words(all_argv)
    if _sets_flag(all_option_words, ALL_PROFILE_SKIPPING_FLAGS | {SETTINGS_FLAG}):
        return unchanged
    should_prune = opt_in.is_enabled and opt_in.should_prune_tools_and_mcp
    all_added_words = _pruning_words(all_option_words, mcp_config_path) if should_prune else []
    all_added_words.extend([SETTINGS_FLAG, str(profile_path)])
    return [unchanged[0], *all_added_words, *unchanged[1:]]


def _linked_form(written_path: Path) -> Path | None:
    if not written_path.exists():
        return None
    linked_path = written_path.resolve()
    return linked_path if linked_path != written_path.absolute() else None


def _written_and_linked_forms(written_path: Path) -> list[str]:
    all_paths = [written_path, _linked_form(written_path)]
    return [each_path.as_posix() for each_path in all_paths if each_path is not None]


def profile_settings(account_home: Path, opt_in_path: Path, opt_in: OptIn) -> dict[str, object]:
    """Return the settings the broker passes to a print run.

    ::

        opt-in off  -> the attended-only rule files excluded
        opt-in on   -> the user CLAUDE.md and every rule excluded, and the opt-in named

    Each path is written as the account home holds it, and again where a link
    on it leads, since the CLI reports a linked rules file by its target path.

    Args:
        account_home: The config folder the broker chose.
        opt_in_path: The opt-in file the child's hooks read.
        opt_in: The local switches.

    Returns:
        The settings object for ``--settings``.
    """
    rules_directory = account_home / USER_RULES_DIRECTORY_NAME
    if not opt_in.is_enabled:
        return {
            CLAUDE_MD_EXCLUDES_KEY: [
                each_pattern
                for each_file_name in load_instruction_source().all_attended_only_rule_files
                for each_pattern in _written_and_linked_forms(rules_directory / each_file_name)
            ]
        }
    return {
        CLAUDE_MD_EXCLUDES_KEY: [
            *_written_and_linked_forms(account_home / USER_CLAUDE_MD_FILE_NAME),
            *[f"{each_form}/{ALL_FILES_GLOB}" for each_form in _written_and_linked_forms(rules_directory)],
        ],
        SETTINGS_ENVIRONMENT_KEY: {OPT_IN_FILE_ENVIRONMENT_VARIABLE: str(opt_in_path)},
    }


def empty_mcp_config_text() -> str:
    """Return the MCP config text the pruning switch passes: no servers.

    Returns:
        The JSON text of an MCP config with no servers.
    """
    return EMPTY_MCP_CONFIG_TEXT
