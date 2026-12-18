#!/usr/bin/env python3
"""SessionStart hook: record the plugin versions this session loads at start.

On ``startup``, and on any source when the session has no baseline yet, the
hook writes each plugin's ``version`` and ``installPath`` from
``installed_plugins.json`` to the session's baseline file. On ``resume``,
``clear``, and ``compact`` it leaves an existing baseline alone, because the
session keeps the plugin files it loaded at its first start. The
UserPromptSubmit hook ``plugin_change_warning.py`` compares against this file.
The hook prints nothing.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_hooks_directory = str(Path(__file__).resolve().parent.parent)
if _hooks_directory not in sys.path:
    sys.path.insert(0, _hooks_directory)

from hooks_constants.plugin_session_baseline_constants import (
    AGENTS_HOME_DIRECTORY_NAME,
    AGENTS_HOME_FLAG,
    CLAUDE_HOME_FLAG,
    DEFAULT_CLAUDE_CONFIG_DIRECTORY_NAME,
    LINK_PLUGIN_SKILLS_SCRIPT_NAME,
    LINK_REPAIR_TIMEOUT_SECONDS,
    SESSION_ID_FIELD,
    SESSION_SOURCE_FIELD,
    SKILLS_DIRECTORY_NAME,
    STARTUP_SOURCE,
    SYNC_DEV_ENV_SCRIPTS_DIRECTORY_NAME,
    SYNC_DEV_ENV_SKILL_DIRECTORY_NAME,
)
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.subprocess_window import hidden_window_creation_flags
from plugin_session_baseline import (
    current_plugin_snapshot,
    installed_plugins_path,
    read_baseline_record,
    write_baseline_record,
)


def _paired_agents_home(claude_home: Path) -> Path | None:
    absolute_home = Path(os.path.abspath(claude_home))
    if not absolute_home.name:
        return None
    if os.path.normcase(absolute_home.name) == os.path.normcase(
        DEFAULT_CLAUDE_CONFIG_DIRECTORY_NAME
    ):
        return absolute_home.with_name(AGENTS_HOME_DIRECTORY_NAME)
    return absolute_home.with_name(f"{absolute_home.name}{AGENTS_HOME_DIRECTORY_NAME}")


def _has_broken_skill_symlink(skills_directory: Path) -> bool:
    if not skills_directory.is_dir():
        return False
    try:
        return any(
            each_entry.is_symlink() and not each_entry.exists()
            for each_entry in skills_directory.iterdir()
        )
    except OSError:
        return False


def _linker_script_path(skills_directory: Path) -> Path:
    return (
        skills_directory
        / SYNC_DEV_ENV_SKILL_DIRECTORY_NAME
        / SYNC_DEV_ENV_SCRIPTS_DIRECTORY_NAME
        / LINK_PLUGIN_SKILLS_SCRIPT_NAME
    )


def _heal_broken_plugin_skill_links(claude_home: Path) -> None:
    absolute_claude_home = Path(os.path.abspath(claude_home))
    agents_home = _paired_agents_home(absolute_claude_home)
    if agents_home is None:
        return
    skills_directory = agents_home / SKILLS_DIRECTORY_NAME
    linker_script = _linker_script_path(absolute_claude_home / SKILLS_DIRECTORY_NAME)
    if not linker_script.is_file() or not _has_broken_skill_symlink(skills_directory):
        return
    command = [
        sys.executable,
        str(linker_script),
        CLAUDE_HOME_FLAG,
        str(absolute_claude_home),
        AGENTS_HOME_FLAG,
        str(agents_home),
    ]
    try:
        subprocess.run(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=LINK_REPAIR_TIMEOUT_SECONDS,
            check=False,
            creationflags=hidden_window_creation_flags(),
        )
    except (OSError, subprocess.SubprocessError):
        return


def main() -> None:
    """Write the session's plugin baseline and heal broken plugin skill links."""
    hook_payload = read_hook_input_dictionary_from_stdin()
    if hook_payload is None:
        return
    record_path = installed_plugins_path()
    _heal_broken_plugin_skill_links(record_path.parent.parent)
    session_id = hook_payload.get(SESSION_ID_FIELD)
    if not isinstance(session_id, str) or not session_id:
        return
    is_startup = hook_payload.get(SESSION_SOURCE_FIELD) == STARTUP_SOURCE
    if not is_startup and read_baseline_record(session_id) is not None:
        return
    write_baseline_record(session_id, current_plugin_snapshot(record_path), [])


if __name__ == "__main__":
    main()
