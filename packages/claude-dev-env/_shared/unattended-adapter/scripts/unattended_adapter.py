#!/usr/bin/env python3
"""Read the unattended instruction source, the local opt-in, and the session kind.

The instruction source is ``unattended.json`` beside this ``scripts`` folder.
It is the one file every harness adapter reads: the batching paragraph, the
parts an unattended run skips, and a list of six built-in tools.

Nothing here acts until the opt-in file says so. The opt-in is the file
``OPT_IN_FILE_NAME`` in the managed root, the folder ``CLAUDE_CONFIG_DIR_ENVIRONMENT_VARIABLE``
names or else ``~/.claude``, or the file ``OPT_IN_FILE_ENVIRONMENT_VARIABLE``
names. No install writes it. Only a JSON ``true`` turns a switch on::

    no file, unreadable, or "enabled": "yes"   -> every switch off
    {"enabled": true}                          -> the adapter on; no batching paragraph
    {"enabled": true, "send_batching_paragraph": true} -> the adapter on, with the batching paragraph

A session is unattended when the CLI says so through
``SESSION_ATTENDED_ENVIRONMENT_VARIABLE``, or when the CLI process that
``CLI_PROCESS_ENVIRONMENT_VARIABLE`` names was started with the print flag::

    attended variable "0"                         -> unattended, a cold print run
    attended variable "1", CLI argv carries -p    -> unattended, a print run an attended session started
    attended variable "1", no print flag          -> attended, a terminal or desktop session
    no signal readable                            -> attended

The adapter is active when the opt-in is on and the session is unattended.
"""

from __future__ import annotations

import json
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
    ALL_PRINT_FLAGS,
    BATCHING_PARAGRAPH_KEY,
    CLAUDE_CONFIG_DIR_ENVIRONMENT_VARIABLE,
    CLI_PROCESS_ENVIRONMENT_VARIABLE,
    DEFAULT_MANAGED_ROOT_NAME,
    END_OF_OPTIONS_WORD,
    FLAG_VALUE_SEPARATOR,
    INSTRUCTION_SOURCE_FILE_NAME,
    OPT_IN_BATCHING_KEY,
    OPT_IN_ENABLED_KEY,
    OPT_IN_FILE_ENVIRONMENT_VARIABLE,
    OPT_IN_FILE_NAME,
    PRUNED_BUILT_IN_TOOLS_KEY,
    SESSION_ATTENDED_ENVIRONMENT_VARIABLE,
    SKIPPED_PART_ID_KEY,
    SKIPPED_PARTS_KEY,
    UNATTENDED_SESSION_TEXT,
)


class InstructionSource(NamedTuple):
    """The canonical unattended instructions every harness adapter reads."""

    batching_paragraph: str
    all_skipped_part_ids: tuple[str, ...]
    all_pruned_built_in_tools: tuple[str, ...]


class OptIn(NamedTuple):
    """The two local switches; each is off unless the opt-in file sets it to JSON ``true``."""

    is_enabled: bool
    should_send_batching_paragraph: bool


def instruction_source_path() -> Path:
    """Return the path of ``unattended.json``, the folder above this ``scripts`` folder.

    Returns:
        The instruction source path.
    """
    return Path(__file__).resolve().parent.parent / INSTRUCTION_SOURCE_FILE_NAME


def load_instruction_source() -> InstructionSource:
    """Return the batching paragraph, the skipped part ids, and the pruned tool list from ``unattended.json``.

    Returns:
        The parsed instruction source.
    """
    all_fields = json.loads(instruction_source_path().read_text(encoding="utf-8"))
    return InstructionSource(
        all_fields[BATCHING_PARAGRAPH_KEY],
        tuple(each_skipped_part[SKIPPED_PART_ID_KEY] for each_skipped_part in all_fields[SKIPPED_PARTS_KEY]),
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
        return OptIn(False, False)
    if not isinstance(all_fields, dict):
        return OptIn(False, False)
    return OptIn(
        all_fields.get(OPT_IN_ENABLED_KEY) is True,
        all_fields.get(OPT_IN_BATCHING_KEY) is True,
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


def is_adapter_active(
    all_environment: Mapping[str, str],
    home_directory: Path,
    read_process_arguments: Callable[[int], list[str] | None] = cli_process_arguments,
) -> bool:
    """Return True when the opt-in is on and the session is unattended.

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
