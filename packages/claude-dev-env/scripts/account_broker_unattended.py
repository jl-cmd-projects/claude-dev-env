"""Add the unattended launch profile to a broker child that is a ``claude`` print run.

The rules live in ``_shared/unattended-adapter/scripts/unattended_adapter.py``.
This module finds that file and reads the opt-in the broker's own environment
names. It then writes the files a profile points at, beside the broker state.
The empty MCP config is written only when the pruning switch passes it::

    ~/.claude/account-broker/unattended-profiles/<digest of the profile text>.json
    ~/.claude/account-broker/unattended-profiles/empty-mcp-config.json

The opt-in decides what the profile leaves out::

    no opt-in file, as on a fresh install -> the rule files only an attended session needs
    opt-in on                             -> every rule; the user CLAUDE.md still loads

Every other case launches the child exactly as the caller wrote it::

    a codex child, an interactive claude          -> unchanged
    a claude command whose -p comes after "--"     -> unchanged
    --restricted, --bare, or the child's own --settings -> unchanged
    the adapter folder cannot be found or read    -> unchanged
    the adapter import, an adapter call, or a profile write raises -> unchanged
    a profile folder path with a cmd.exe metacharacter -> unchanged
    CI exemption on and a GitHub Actions job      -> unchanged
    the opt-in file sets "enabled" to false       -> unchanged
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import ModuleType

from dev_env_scripts_constants.account_broker_constants import ALL_ADAPTER_FAILURE_TYPES, CMD_SHELL_METACHARACTERS
from dev_env_scripts_constants.account_broker_unattended_constants import (
    EMPTY_MCP_CONFIG_FILE_NAME,
    PROFILE_DIRECTORY_NAME,
    PROFILE_FILE_SUFFIX,
    PROFILE_JSON_INDENT,
    PROFILE_NAME_DIGEST_LENGTH,
    SCRIPTS_PARENT_ANCHOR_DEPTH,
    UNATTENDED_ADAPTER_DIRECTORY_NAME,
    UNATTENDED_ADAPTER_MODULE_FILE_NAME,
    UNATTENDED_ADAPTER_MODULE_NAME,
)
from shared_tree_paths import resolve_shared_scripts_directory


def _adapter_module(all_environment: Mapping[str, str]) -> ModuleType | None:
    scripts_directory = resolve_shared_scripts_directory(
        __file__,
        all_environment,
        UNATTENDED_ADAPTER_DIRECTORY_NAME,
        UNATTENDED_ADAPTER_MODULE_FILE_NAME,
        SCRIPTS_PARENT_ANCHOR_DEPTH,
    )
    if not (scripts_directory / UNATTENDED_ADAPTER_MODULE_FILE_NAME).is_file():
        return None
    if str(scripts_directory) not in sys.path:
        sys.path.insert(0, str(scripts_directory))
    try:
        return importlib.import_module(UNATTENDED_ADAPTER_MODULE_NAME)
    except ALL_ADAPTER_FAILURE_TYPES:
        return None


def _write_if_changed(target_path: Path, file_text: str) -> None:
    try:
        if target_path.read_text(encoding="utf-8") == file_text:
            return
    except OSError:
        pass
    target_path.parent.mkdir(parents=True, exist_ok=True)
    staging_path = target_path.with_name(f"{target_path.name}.{os.getpid()}.tmp")
    staging_path.write_text(file_text, encoding="utf-8", newline="\n")
    try:
        os.replace(staging_path, target_path)
    except OSError:
        staging_path.unlink(missing_ok=True)
        if target_path.read_text(encoding="utf-8") != file_text:
            raise


def _profiled_arguments(adapter: ModuleType, all_argv: Sequence[str], account_home: Path, state_directory: Path) -> list[str]:
    opt_in_path = adapter.opt_in_file_path(os.environ, Path.home())
    opt_in = adapter.read_opt_in(opt_in_path)
    profile_fields = adapter.profile_settings(account_home, opt_in_path, opt_in)
    profile_text = json.dumps(profile_fields, indent=PROFILE_JSON_INDENT) + "\n"
    profile_directory = state_directory / PROFILE_DIRECTORY_NAME
    if any(each_character in str(profile_directory) for each_character in CMD_SHELL_METACHARACTERS):
        return list(all_argv)
    profile_digest = hashlib.sha256(profile_text.encode("utf-8")).hexdigest()[:PROFILE_NAME_DIGEST_LENGTH]
    profile_path = profile_directory / f"{profile_digest}{PROFILE_FILE_SUFFIX}"
    mcp_config_path = profile_directory / EMPTY_MCP_CONFIG_FILE_NAME
    launch_arguments = list(
        adapter.launch_profile_arguments(all_argv, opt_in, os.environ, profile_path, mcp_config_path)
    )
    if launch_arguments == list(all_argv):
        return launch_arguments
    _write_if_changed(profile_path, profile_text)
    if str(mcp_config_path) in launch_arguments:
        _write_if_changed(mcp_config_path, adapter.empty_mcp_config_text() + "\n")
    return launch_arguments


def unattended_launch_arguments(all_argv: Sequence[str], account_home: Path, state_directory: Path) -> list[str]:
    """Return the child command with the unattended profile flags added, or the command unchanged.

    Args:
        all_argv: The child command the caller asked the broker to run.
        account_home: The config folder the broker chose for this attempt.
        state_directory: The broker state folder, which holds the profile files.

    Returns:
        The command to launch for this attempt, unchanged when the adapter
        raises while it loads, reads its files, or writes the profile.
    """
    adapter = _adapter_module(os.environ)
    if adapter is None:
        return list(all_argv)
    try:
        return _profiled_arguments(adapter, all_argv, account_home, state_directory)
    except ALL_ADAPTER_FAILURE_TYPES:
        return list(all_argv)
