#!/usr/bin/env python3
"""UserPromptSubmit hook that stops a local run whose account nobody chose.

A run with no ``CLAUDE_CONFIG_DIR`` signs in with the main home's account, whether or
not that account has usage left. Only these runs may do that::

    CLAUDE_CONFIG_DIR is set                       -> allowed, the picker or a profile chose
    cloud session                                  -> allowed
    desktop app -> its own claude.exe              -> allowed, the app supplies the sign-in
    claude.exe with --sdk-url                      -> allowed, a person drives it remotely
    explorer.exe -> terminal -> claude.exe         -> allowed, a person typed it
    any other start, from any shell, script or SDK -> blocked

The process chain decides, because a child inherits every environment mark of the
session that started it. When the chain cannot be read, only a run whose entrypoint
names an SDK or print mode is blocked, so a fault here never stops a person's session.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)

from hooks_constants.chosen_account_gate_constants import (
    ACCOUNT_HOME_VARIABLE,
    ALL_TERMINAL_INSTALL_FOLDERS,
    ALL_UNATTENDED_FLAGS,
    BLOCK_REASON,
    CLAUDE_PROGRAM_NAME,
    DESKTOP_RUNTIME_FOLDER,
    ENTRYPOINT_VARIABLE,
    PERSON_SHELL_NAME,
    REMOTE_CONTROL_FLAG,
    SDK_ENTRYPOINT_PREFIX,
)
from hooks_constants.cloud_session import is_cloud_session


@dataclass(frozen=True)
class Program:
    """One process: its path in lower case with forward slashes, and its arguments."""

    path: str
    all_arguments: tuple[str, ...] = ()

    @property
    def name(self) -> str:
        return self.path.rsplit("/", 1)[-1]


def read_chain() -> list[Program]:
    """Return the programs above this hook, nearest first, or an empty list when they cannot be read."""
    try:
        import psutil
    except ImportError:
        return []
    all_programs = []
    try:
        for each_process in psutil.Process().parents():
            try:
                path, all_arguments = each_process.exe(), tuple(each_process.cmdline()[1:])
            except psutil.AccessDenied:
                path, all_arguments = each_process.name(), ()
            all_programs.append(Program(path.replace("\\", "/").casefold(), all_arguments))
    except (OSError, psutil.Error):
        return []
    return all_programs


def _is_desktop_app(program: Program) -> bool:
    all_other_folders = (DESKTOP_RUNTIME_FOLDER, *ALL_TERMINAL_INSTALL_FOLDERS)
    return program.name == CLAUDE_PROGRAM_NAME and not any(
        each in program.path for each in all_other_folders
    )


def is_account_chosen(all_variables: Mapping[str, str], all_programs: Sequence[Program]) -> bool:
    """Return True when a person, the desktop app or the account picker decided this run's account."""
    if all_variables.get(ACCOUNT_HOME_VARIABLE, "").strip():
        return True
    all_names = [each_program.name for each_program in all_programs]
    if CLAUDE_PROGRAM_NAME not in all_names:
        return not all_variables.get(ENTRYPOINT_VARIABLE, "").startswith(SDK_ENTRYPOINT_PREFIX)
    own_index = all_names.index(CLAUDE_PROGRAM_NAME)
    own = all_programs[own_index]
    all_above = all_programs[own_index + 1 :]
    all_flags = {each_argument.split("=", 1)[0] for each_argument in own.all_arguments}
    if REMOTE_CONTROL_FLAG in all_flags:
        return True
    if DESKTOP_RUNTIME_FOLDER in own.path and all_above and _is_desktop_app(all_above[0]):
        return True
    all_names_above = all_names[own_index + 1 :]
    return (
        not all_flags & ALL_UNATTENDED_FLAGS
        and PERSON_SHELL_NAME in all_names_above
        and CLAUDE_PROGRAM_NAME not in all_names_above
    )


def main() -> None:
    if sys.platform != "win32" or is_cloud_session():
        return
    if not is_account_chosen(os.environ, read_chain()):
        print(json.dumps({"decision": "block", "reason": BLOCK_REASON}))


if __name__ == "__main__":
    main()
