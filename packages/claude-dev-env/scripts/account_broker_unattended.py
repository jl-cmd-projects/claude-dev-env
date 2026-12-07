"""Add the unattended launch profile to a broker child that is a ``claude`` print run, when the local opt-in is on.

The rules live in ``_shared/unattended-adapter/scripts/unattended_adapter.py``.
This module finds that file, reads the opt-in the broker's own environment
names, and writes the two files a profile points at, beside the broker state::

    ~/.claude/account-broker/unattended-profiles/<digest of the account home>.json
    ~/.claude/account-broker/unattended-profiles/empty-mcp-config.json

Every other case launches the child exactly as the caller wrote it::

    no opt-in file (a fresh install)              -> unchanged
    a codex child, an interactive claude          -> unchanged
    --restricted, --bare, or the child's own --settings -> unchanged
    the adapter folder cannot be found or read    -> unchanged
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
    except (ImportError, OSError, ValueError):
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
    os.replace(staging_path, target_path)


def unattended_launch_arguments(all_argv: Sequence[str], account_home: Path, state_directory: Path) -> list[str]:
    """Return the child command with the unattended profile flags added, or the command unchanged.

    Args:
        all_argv: The child command the caller asked the broker to run.
        account_home: The config folder the broker chose for this attempt.
        state_directory: The broker state folder, which holds the profile files.

    Returns:
        The command to launch for this attempt.
    """
    unchanged = list(all_argv)
    adapter = _adapter_module(os.environ)
    if adapter is None:
        return unchanged
    opt_in_path = adapter.opt_in_file_path(os.environ, Path.home())
    opt_in = adapter.read_opt_in(opt_in_path)
    profile_directory = state_directory / PROFILE_DIRECTORY_NAME
    home_digest = hashlib.sha256(str(account_home).encode("utf-8")).hexdigest()[:PROFILE_NAME_DIGEST_LENGTH]
    profile_path = profile_directory / f"{home_digest}{PROFILE_FILE_SUFFIX}"
    mcp_config_path = profile_directory / EMPTY_MCP_CONFIG_FILE_NAME
    launch_arguments = list(
        adapter.launch_profile_arguments(all_argv, opt_in, os.environ, profile_path, mcp_config_path)
    )
    if launch_arguments == unchanged:
        return unchanged
    try:
        profile_text = json.dumps(adapter.profile_settings(account_home, opt_in_path), indent=PROFILE_JSON_INDENT) + "\n"
        _write_if_changed(profile_path, profile_text)
        _write_if_changed(mcp_config_path, adapter.empty_mcp_config_text() + "\n")
    except OSError:
        return unchanged
    return launch_arguments
