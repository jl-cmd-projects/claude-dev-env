"""Tell a hook whether the unattended adapter is on for this session, and hand it the batching paragraph.

The installer writes the adapter to ``_shared/unattended-adapter/scripts``
in the managed root, while ``hooks`` in that root is a link to the agents
home, so a hook module runs from the agents home. The folder is looked for
in this order, and the first one that holds the adapter module wins:

1. Beside the hooks folder of the running module (a source checkout).
2. In the managed root whose ``hooks`` link leads to the agents home the
   running module sits in: ``.agents`` pairs with ``.claude`` beside it, and
   ``<name>.agents`` pairs with ``<name>``. The broker's
   ``scripts/shared_tree_paths.py`` checks its own link the same way, in the
   same place in its order.
3. In the managed root: ``CLAUDE_CONFIG_DIR`` when set, else ``~/.claude``
   when the home folder can be read.
4. Beside the hooks folder a link leads to.

::

    ~/.claude/hooks -> ~/.agents/hooks, any CLAUDE_CONFIG_DIR -> ~/.claude/_shared/unattended-adapter/scripts
    <name>/hooks -> <name>.agents/hooks, any CLAUDE_CONFIG_DIR -> <name>/_shared/unattended-adapter/scripts
    hooks not linked, no adapter beside them, CLAUDE_CONFIG_DIR=<profile> -> <profile>/_shared/unattended-adapter/scripts
    packages/claude-dev-env/hooks                             -> packages/claude-dev-env/_shared/unattended-adapter/scripts

A hook that cannot load the adapter treats the session as attended, so a
missing or broken adapter leaves every hook as it was. An error of a type in
``ALL_ADAPTER_FAILURE_TYPES``, a copy of the broker's list that a test keeps in
step, raised while the adapter is looked for, imported, or called, counts as a
broken adapter.
"""

from __future__ import annotations

import importlib
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType

from hooks_constants.unattended_session_constants import (
    AGENTS_DIRECTORY_SUFFIX,
    ALL_ADAPTER_FAILURE_TYPES,
    CLAUDE_CONFIG_DIR_ENVIRONMENT_VARIABLE,
    DEFAULT_MANAGED_ROOT_NAME,
    HOOKS_DIRECTORY_NAME,
    INSTALL_ROOT_ANCHOR_DEPTH,
    SCRIPTS_DIRECTORY_NAME,
    SHARED_DIRECTORY_NAME,
    UNATTENDED_ADAPTER_DIRECTORY_NAME,
    UNATTENDED_ADAPTER_MODULE_FILE_NAME,
    UNATTENDED_ADAPTER_MODULE_NAME,
)


def _adapter_scripts_directory(install_root: Path) -> Path:
    return (
        install_root
        / SHARED_DIRECTORY_NAME
        / UNATTENDED_ADAPTER_DIRECTORY_NAME
        / SCRIPTS_DIRECTORY_NAME
    )


def _linked_managed_root(agents_root: Path) -> Path | None:
    if not agents_root.name.endswith(AGENTS_DIRECTORY_SUFFIX):
        return None
    managed_name = agents_root.name.removesuffix(AGENTS_DIRECTORY_SUFFIX) or DEFAULT_MANAGED_ROOT_NAME
    managed_root = agents_root.parent / managed_name
    linked_hooks = managed_root / HOOKS_DIRECTORY_NAME
    try:
        is_linked = linked_hooks.is_dir() and linked_hooks.resolve() == agents_root / HOOKS_DIRECTORY_NAME
    except (OSError, RuntimeError):
        return None
    return managed_root if is_linked else None


def _home_directory() -> Path | None:
    try:
        return Path.home()
    except RuntimeError:
        return None


def _managed_root(all_environment: Mapping[str, str]) -> Path | None:
    configured_root = all_environment.get(CLAUDE_CONFIG_DIR_ENVIRONMENT_VARIABLE, "").strip()
    if configured_root:
        return Path(configured_root)
    home_directory = _home_directory()
    return None if home_directory is None else home_directory / DEFAULT_MANAGED_ROOT_NAME


def adapter_scripts_directory(all_environment: Mapping[str, str]) -> Path | None:
    """Return the first adapter scripts directory that holds the adapter module, or None, in the module docstring's order."""
    module_path = Path(__file__)
    resolved_root = module_path.resolve().parents[INSTALL_ROOT_ANCHOR_DEPTH]
    all_roots = (
        module_path.absolute().parents[INSTALL_ROOT_ANCHOR_DEPTH],
        _linked_managed_root(resolved_root),
        _managed_root(all_environment),
        resolved_root,
    )
    all_candidates = [
        _adapter_scripts_directory(each_root) for each_root in all_roots if each_root is not None
    ]
    for each_candidate in all_candidates:
        if (each_candidate / UNATTENDED_ADAPTER_MODULE_FILE_NAME).is_file():
            return each_candidate
    return None


def _adapter_module(all_environment: Mapping[str, str]) -> ModuleType | None:
    try:
        scripts_directory = adapter_scripts_directory(all_environment)
        if scripts_directory is None:
            return None
        if str(scripts_directory) not in sys.path:
            sys.path.insert(0, str(scripts_directory))
        return importlib.import_module(UNATTENDED_ADAPTER_MODULE_NAME)
    except ALL_ADAPTER_FAILURE_TYPES:
        return None


def is_unattended_adapter_session(all_environment: Mapping[str, str] | None = None) -> bool:
    """Return True when the local opt-in is on and this session is an unattended run.

    ::

        no opt-in file (a fresh install)            -> False
        opt-in on, interactive terminal or desktop  -> False
        opt-in on, print run                        -> True
        opt-in on, CI exemption on, GitHub Actions job -> False
        adapter folder missing or broken            -> False
        home folder cannot be read                  -> False
    """
    environment = os.environ if all_environment is None else all_environment
    adapter = _adapter_module(environment)
    home_directory = _home_directory()
    if adapter is None or home_directory is None:
        return False
    try:
        return bool(adapter.is_adapter_active(environment, home_directory))
    except ALL_ADAPTER_FAILURE_TYPES:
        return False


def unattended_batching_paragraph(all_environment: Mapping[str, str] | None = None) -> str | None:
    """Return the batching paragraph when the opt-in turns its own switch on, else None.

    ::

        "send_batching_paragraph": true    -> the paragraph from the instruction source
        switch missing or off              -> None
        adapter directory missing or broken -> None
        home folder cannot be read          -> None
    """
    environment = os.environ if all_environment is None else all_environment
    adapter = _adapter_module(environment)
    home_directory = _home_directory()
    if adapter is None or home_directory is None:
        return None
    try:
        paragraph = adapter.adapter_batching_paragraph(environment, home_directory)
    except ALL_ADAPTER_FAILURE_TYPES:
        return None
    return paragraph if isinstance(paragraph, str) else None
