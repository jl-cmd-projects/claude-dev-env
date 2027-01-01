#!/usr/bin/env python3
"""UserPromptSubmit hook that stops a local run whose account nobody chose.

A run with no ``CLAUDE_CONFIG_DIR`` signs in with the main home's account, whether or
not that account has usage left. Only these runs may do that::

    CLAUDE_CONFIG_DIR is set                       -> allowed, the picker or a profile chose
    cloud session                                  -> allowed
    desktop app -> its own claude.exe              -> allowed, the app supplies the sign-in
    claude.exe with --sdk-url                      -> allowed, a person drives it remotely
    explorer.exe -> terminal -> claude.exe         -> allowed, a person typed it
    the same after explorer.exe restarted          -> allowed, see ``is_account_chosen``
    claude --bg, whoever typed it                  -> blocked, its chain does not say who did
    any other start, from any shell, script or SDK -> blocked

The process chain decides, because a child inherits every environment mark of the
session that started it. Behind the hook daemon the chain is that of the session that
called it, as ``windows_process_chain.programs_above`` shows. When the chain cannot be read, only a run whose entrypoint
names an SDK or print mode is blocked, so a fault here never stops a person's session.
"""

from __future__ import annotations

import json
import os
import re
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
    CLAUDE_SCRIPT_ARGUMENT_LIMIT,
    CLAUDE_SCRIPT_PATTERN,
    CLAUDE_VERSIONS_FOLDER,
    DESKTOP_RUNTIME_PATTERN,
    ENTRYPOINT_VARIABLE,
    PERSON_ENTRYPOINT,
    PERSON_SHELL_NAME,
    PROMPT_EVENT_NAME,
    REMOTE_CONTROL_FLAG,
    SDK_ENTRYPOINT_PREFIX,
    SERVICE_ROOT_NAME,
    TERMINAL_WINDOW_NAME,
    SESSION_CHILD_VARIABLE,
)
from hooks_constants.cloud_session import is_cloud_session
from hooks_constants.hook_block_logger import log_hook_block
from hooks_constants.windows_process_chain import read_programs_above


@dataclass(frozen=True)
class Program:
    """One process: its path in lower case with forward slashes, and its arguments.

    ``is_session_child`` is True when its environment came from a Claude session's tool.
    """

    path: str
    all_arguments: tuple[str, ...] = ()
    is_session_child: bool = False

    @property
    def name(self) -> str:
        return self.path.rsplit("/", 1)[-1]

    @property
    def is_claude(self) -> bool:
        """Return True for claude.exe, a copy the updater renamed, a versioned copy, or cli.js."""
        return (
            self.name.startswith(CLAUDE_PROGRAM_NAME)
            or CLAUDE_VERSIONS_FOLDER in self.path
            or any(
                re.search(CLAUDE_SCRIPT_PATTERN, each)
                for each in self.all_arguments[:CLAUDE_SCRIPT_ARGUMENT_LIMIT]
            )
        )


def read_chain() -> list[Program]:
    """Return the programs above this hook, nearest first, or none when Windows will not list them."""
    try:
        all_running = read_programs_above()
    except OSError:
        return []
    return [
        Program(
            each.path.replace("\\", "/").casefold(),
            each.all_arguments,
            SESSION_CHILD_VARIABLE in each.all_variable_names,
        )
        for each in all_running
    ]


def _is_desktop_runtime(program: Program) -> bool:
    return re.search(DESKTOP_RUNTIME_PATTERN, program.path) is not None


def _is_desktop_app(program: Program) -> bool:
    return (
        program.name == CLAUDE_PROGRAM_NAME
        and not _is_desktop_runtime(program)
        and not any(each in program.path for each in ALL_TERMINAL_INSTALL_FOLDERS)
    )


def is_account_chosen(all_variables: Mapping[str, str], all_programs: Sequence[Program]) -> bool:
    """Return True when a person, the desktop app or the account picker decided this run's account.

    A restart of explorer.exe cuts it out of the chain of every open terminal. Such a run
    passes when it is interactive, no service started it, and no program in the chain
    carries the mark a session puts on the commands it runs. Windows itself can open a
    Windows Terminal window through a service, so a service above such a window is fine.
    A mark under a clean explorer.exe means a session opened that window. When a session
    restarted explorer.exe itself, every window carries the mark, so it says nothing.
    """
    if all_variables.get(ACCOUNT_HOME_VARIABLE, "").strip():
        return True
    entrypoint = all_variables.get(ENTRYPOINT_VARIABLE, "")
    own_index = next((i for i, each in enumerate(all_programs) if each.is_claude), None)
    if own_index is None:
        return not entrypoint.startswith(SDK_ENTRYPOINT_PREFIX)
    own, *all_above = all_programs[own_index:]
    all_flags = {each_argument.split("=", 1)[0] for each_argument in own.all_arguments}
    if REMOTE_CONTROL_FLAG in all_flags:
        return True
    if _is_desktop_runtime(own) and all_above and _is_desktop_app(all_above[0]):
        return True
    if all_flags & ALL_UNATTENDED_FLAGS or any(each.is_claude for each in all_above):
        return False
    all_names_above = [each.name for each in all_above]
    if PERSON_SHELL_NAME in all_names_above:
        shell_index = all_names_above.index(PERSON_SHELL_NAME)
        is_marked = any(each.is_session_child for each in (own, *all_above[:shell_index]))
        return all_above[shell_index].is_session_child or not is_marked
    return (
        entrypoint == PERSON_ENTRYPOINT
        and (TERMINAL_WINDOW_NAME in all_names_above or SERVICE_ROOT_NAME not in all_names_above)
        and not any(each.is_session_child for each in (own, *all_above))
    )


def main() -> None:
    if sys.platform != "win32" or is_cloud_session():
        return
    if not is_account_chosen(os.environ, read_chain()):
        log_hook_block(Path(__file__).name, PROMPT_EVENT_NAME, BLOCK_REASON)
        sys.stdout.write(json.dumps({"decision": "block", "reason": BLOCK_REASON}))


if __name__ == "__main__":
    main()
