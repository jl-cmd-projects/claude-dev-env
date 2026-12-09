"""Digest the Claude Code configuration a run's trials load, for the pre-registration pin and each trial's provenance.

::

    account   the Claude home the child runs under (its CLAUDE_CONFIG_DIR): the broker
              roster home of the pinned account, or for a --direct run the runner's
              CLAUDE_CONFIG_DIR, else ~/.claude. The child's hooks read the opt-in
              file and the installed adapter from here.
    opt-in    the opt-in file the broker reads in the runner's process:
              CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE, else unattended-adapter.json in
              the runner's own Claude home (CLAUDE_CONFIG_DIR, else ~/.claude). No
              other file of the runner's home counts, since the child never loads it.
    repository  the unattended adapter this checkout's broker loads: the instruction
              source unattended.json, the adapter rules (unattended_adapter.py, which
              holds the tool limit, and process_command_line.py) with their constants,
              and the broker's account_broker_unattended module with its constants

The account home adds the ``claude`` files ``trial_support.user_config`` lists,
named under ``account/``, among them each existing program or script a hook
command in its ``settings.json`` names by path, wherever it sits, such as
``<home>/.claude/bin/cde-hooks.exe`` of the main home or a skill sync script on
another drive (``account/hooks-named/<path>``). A memory file (a listed ``.md`` file outside
``skills/``) also adds each file its ``@path`` imports name, as Claude Code
expands them, five levels deep, from the folder the memory file's link points
into. Each plugin ``settings.json`` enables adds the session-shaping files of
its ``user``-scope install that ``plugins/installed_plugins.json`` records,
each install folder once (``user_config.plugin_folder_files``). A ``project``
or ``local`` record names another folder's install: a trial's child works in a
fresh temporary fixture copy, so no such record applies to it, and Claude
Code adding one when a session opens elsewhere leaves the digest alone::

    account/CLAUDE.md holds @../.agents/AGENTS.md   ->  account/CLAUDE.md@../.agents/AGENTS.md
    an @name that names no file                     ->  nothing
    a project record for another folder             ->  nothing
    two records with one installPath                ->  that folder's files once

The digest is the first 12 hex digits of
``provenance.framed_sha256`` over every file, so turning the adapter on,
editing a hook or updating the adapter code each changes it. It names no path
or account.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from token_table_support.config.constants import TEXT_ENCODING
from trial_support.config.constants import PACKAGE_ROOT
from trial_support.config.suite_constants import CLAUDE_BROKER_PRODUCT
from trial_support.config.user_config_constants import (
    ACCOUNT_FILE_PREFIX,
    ALL_REPOSITORY_ADAPTER_SOURCES,
    CLAUDE_ENABLED_PLUGINS_KEY,
    CLAUDE_INSTALLED_PLUGINS_KEY,
    CLAUDE_MCP_SERVERS_KEY,
    CLAUDE_MCP_SERVERS_LABEL,
    CLAUDE_STATE_FILE_NAME,
    CLAUDE_INSTALLED_PLUGINS_PATH,
    CLAUDE_PLUGIN_FILE_PREFIX,
    CLAUDE_PLUGIN_INSTALL_PATH_KEY,
    CLAUDE_PLUGIN_SCOPE_KEY,
    CLAUDE_SETTINGS_FILE_NAME,
    CLAUDE_USER_PLUGIN_SCOPE,
    CLAUDE_CODE_CLI,
    CLAUDE_CONFIG_DIR_VARIABLE,
    CLAUDE_USER_HOME_NAME,
    MEMORY_FILE_SUFFIX,
    MEMORY_IMPORT_MAX_DEPTH,
    MEMORY_IMPORT_NAME_SEPARATOR,
    MEMORY_IMPORT_PATTERN,
    OPT_IN_FILE_LABEL,
    REPOSITORY_FILE_PREFIX,
    SKILL_TREE_NAME_SEGMENT,
    UNATTENDED_OPT_IN_FILE_NAME,
    UNATTENDED_OPT_IN_FILE_VARIABLE,
    USER_HOME_IMPORT_PREFIX,
    USER_CONFIG_DIGEST_LENGTH,
)
from trial_support.definitions import TrialRunFatal
from trial_support.provenance import framed_sha256
from trial_support.user_config import broker_account_home, plugin_folder_files, user_config_files


def managed_claude_home() -> Path:
    """Return the runner's own Claude home.

    Returns:
        ``CLAUDE_CONFIG_DIR`` when it is set, else ``~/.claude``.
    """
    configured = os.environ.get(CLAUDE_CONFIG_DIR_VARIABLE)
    return Path(configured) if configured else Path.home() / CLAUDE_USER_HOME_NAME


def _opt_in_path(managed_home: Path) -> Path:
    configured = os.environ.get(UNATTENDED_OPT_IN_FILE_VARIABLE)
    return (
        Path(configured) if configured else managed_home / UNATTENDED_OPT_IN_FILE_NAME
    )


def _import_path(memory_path: Path, import_text: str) -> Path:
    if import_text.startswith(USER_HOME_IMPORT_PREFIX):
        return Path.home() / import_text.removeprefix(USER_HOME_IMPORT_PREFIX)
    return memory_path.resolve().parent / import_text


def _imported_files(memory_name: str, memory_path: Path, depth: int) -> list[tuple[str, Path]]:
    if depth >= MEMORY_IMPORT_MAX_DEPTH:
        return []
    all_imported: list[tuple[str, Path]] = []
    memory_text = memory_path.read_bytes().decode(TEXT_ENCODING, "replace")
    for each_import_text in dict.fromkeys(MEMORY_IMPORT_PATTERN.findall(memory_text)):
        imported_path = _import_path(memory_path, each_import_text)
        if not imported_path.is_file():
            continue
        imported_name = memory_name + MEMORY_IMPORT_NAME_SEPARATOR + each_import_text
        all_imported.append((imported_name, imported_path))
        all_imported.extend(_imported_files(imported_name, imported_path, depth + 1))
    return all_imported


def _with_imports(all_files: list[tuple[str, Path]]) -> list[tuple[str, Path]]:
    return [
        *all_files,
        *(
            each_import
            for each_name, each_path in all_files
            if each_name.endswith(MEMORY_FILE_SUFFIX) and SKILL_TREE_NAME_SEGMENT not in each_name
            for each_import in _imported_files(each_name, each_path, 0)
        ),
    ]


def _json_document(json_path: Path) -> dict[str, object]:
    try:
        decoded = json.loads(json_path.read_bytes().decode(TEXT_ENCODING))
    except (OSError, UnicodeDecodeError, ValueError):
        return {}
    return decoded if isinstance(decoded, dict) else {}


def _user_install_paths(all_installs: object) -> list[str]:
    return list(
        dict.fromkeys(
            each_install[CLAUDE_PLUGIN_INSTALL_PATH_KEY]
            for each_install in (all_installs if isinstance(all_installs, list) else [])
            if isinstance(each_install, dict)
            and each_install.get(CLAUDE_PLUGIN_SCOPE_KEY) == CLAUDE_USER_PLUGIN_SCOPE
            and isinstance(each_install.get(CLAUDE_PLUGIN_INSTALL_PATH_KEY), str)
        )
    )


def _enabled_plugin_files(account_home: Path) -> list[tuple[str, Path]]:
    all_enabled = _json_document(account_home / CLAUDE_SETTINGS_FILE_NAME).get(CLAUDE_ENABLED_PLUGINS_KEY)
    all_installed = _json_document(account_home / CLAUDE_INSTALLED_PLUGINS_PATH).get(CLAUDE_INSTALLED_PLUGINS_KEY)
    if not isinstance(all_enabled, dict) or not isinstance(all_installed, dict):
        return []
    all_files: list[tuple[str, Path]] = []
    for each_plugin_key in sorted(each_key for each_key, is_enabled in all_enabled.items() if is_enabled is True):
        for each_install_text in _user_install_paths(all_installed.get(each_plugin_key)):
            if not Path(each_install_text).is_dir():
                continue
            all_files.extend(
                (f"{CLAUDE_PLUGIN_FILE_PREFIX}{each_plugin_key}/{each_name}", each_path)
                for each_name, each_path in plugin_folder_files(Path(each_install_text))
            )
    return all_files


def claude_config_files(
    account_home: Path, managed_home: Path, package_root: Path
) -> list[tuple[str, Path]]:
    """List every file the Claude Code configuration digest reads, with its framed name.

    Args:
        account_home: The Claude home the child runs under.
        managed_home: The runner's own Claude home, read only for the broker's opt-in file.
        package_root: The ``packages/claude-dev-env`` folder of this checkout.

    Returns:
        ``(name, path)`` pairs sorted by name; a missing home file adds nothing.

    Raises:
        TrialRunFatal: A repository adapter file is missing; the message names
            each missing path under ``packages/claude-dev-env``.
    """
    all_missing = [
        each_relative for each_relative in ALL_REPOSITORY_ADAPTER_SOURCES if not (package_root / each_relative).is_file()
    ]
    if all_missing:
        raise TrialRunFatal(
            f"the unattended adapter files {all_missing} are missing under packages/claude-dev-env;"
            " the Claude Code configuration digest reads each one"
        )
    all_files = _with_imports(
        [
            (ACCOUNT_FILE_PREFIX + each_name, each_path)
            for each_name, each_path in user_config_files(CLAUDE_CODE_CLI, account_home)
        ]
    )
    all_files.extend(_enabled_plugin_files(account_home))
    opt_in_path = _opt_in_path(managed_home)
    if opt_in_path.is_file():
        all_files.append((OPT_IN_FILE_LABEL, opt_in_path))
    all_files.extend(
        (REPOSITORY_FILE_PREFIX + each_relative, package_root / each_relative)
        for each_relative in ALL_REPOSITORY_ADAPTER_SOURCES
    )
    return sorted(all_files)


def _user_mcp_servers_input(state_path: Path) -> list[tuple[str, bytes]]:
    all_servers = _json_document(state_path).get(CLAUDE_MCP_SERVERS_KEY)
    if not isinstance(all_servers, dict):
        return []
    canonical_text = json.dumps(all_servers, sort_keys=True, separators=(",", ":"))
    return [(CLAUDE_MCP_SERVERS_LABEL, canonical_text.encode(TEXT_ENCODING))]


def claude_config_digest(
    account_home: Path,
    managed_home: Path,
    package_root: Path,
    state_path: Path,
) -> str:
    """Return the first 12 hex digits of the framed SHA-256 over ``claude_config_files``.

    The input also holds the ``mcpServers`` member of the Claude state file the
    child loads, as canonical JSON; the rest of that file changes on every
    session and stays out.

    Args:
        account_home: The Claude home the trials run under.
        managed_home: The runner's own Claude home.
        package_root: The ``packages/claude-dev-env`` folder of this checkout.
        state_path: The ``.claude.json`` the child loads:
            ``<account_home>/.claude.json`` for a child with ``CLAUDE_CONFIG_DIR``
            set to that home, else ``~/.claude.json``.

    Returns:
        The digest.

    Raises:
        TrialRunFatal: A repository adapter file is missing.
        OSError: A listed file cannot be read.
    """
    all_inputs = [
        (each_name, each_path.read_bytes())
        for each_name, each_path in claude_config_files(
            account_home, managed_home, package_root
        )
    ]
    all_inputs.extend(
        _user_mcp_servers_input(state_path)
    )
    return framed_sha256(sorted(all_inputs))[:USER_CONFIG_DIGEST_LENGTH]


def live_claude_config_digest(
    all_broker_words: tuple[str, ...], account_digest: str | None, is_direct: bool
) -> str | None:
    """Return the configuration digest of the run's account, as the runner's probe.

    Args:
        all_broker_words: The interpreter and broker script, such as ``(python, account_broker.py)``.
        account_digest: The pinned account, or None.
        is_direct: Whether the trials run on the runner's own account.

    Returns:
        The digest, or None when a brokered run names no account, the broker
        does not list exactly one account with that digest, or a file cannot be read.

    Raises:
        TrialRunFatal: A repository adapter file is missing.
    """
    managed_home = managed_claude_home()
    is_home_state = is_direct and not os.environ.get(CLAUDE_CONFIG_DIR_VARIABLE)
    if is_direct:
        account_home: Path | None = managed_home
    elif account_digest is None:
        return None
    else:
        account_home = broker_account_home(
            CLAUDE_BROKER_PRODUCT, account_digest, all_broker_words
        )
    if account_home is None:
        return None
    state_path = (
        Path.home() / CLAUDE_STATE_FILE_NAME
        if is_home_state
        else account_home / CLAUDE_STATE_FILE_NAME
    )
    try:
        return claude_config_digest(account_home, managed_home, PACKAGE_ROOT, state_path)
    except OSError:
        return None
