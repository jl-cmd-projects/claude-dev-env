"""Committed-tree check that a mod's look is proven by the desktop app itself."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path, PurePosixPath

from policy_lint.config.constants import UTF8_ENCODING

from repository_checks.config import mod_screen_proof as screen_constants
from repository_checks.config.constants import CHECK_ID_MOD_SCREEN_PROOF
from repository_checks.models import RepositoryFinding


def collect_mod_screen_proof_findings(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> list[RepositoryFinding]:
    """Report drawing helpers, new stand-ins, and drawing mods the app never runs.

    A mod is a package whose ``hooks/hooks.json`` names hook modules.

    ::

        packages/<mod>/e2e/render.mjs builds HTML from the tree  -> flag
        packages/<mod>/e2e/server.mjs answers for a tool         -> flag
        packages/<mod>/hooks/register.tsx hooks ui.render,
            with no packages/<mod>/e2e/desktop-app.json          -> flag
        a stand-in named in ALL_EARLIER_STAND_IN_PATHS           -> ok

    Args:
        repository_root: Git repository root that holds the tracked files.
        all_tracked_paths: Tracked paths relative to the root.

    Returns:
        One finding for each file or mod that breaks the rule.
    """
    all_text_by_path = {
        each_path: _read_text(repository_root / each_path)
        for each_path in all_tracked_paths
        if PurePosixPath(each_path).suffix in screen_constants.ALL_SCANNED_SUFFIXES
        and (repository_root / each_path).is_file()
    }
    all_findings = _find_helpers(
        all_text_by_path, screen_constants.VERIFY_SCRIPTS_PREFIX
    )
    for each_mod in _mod_directories(repository_root, all_tracked_paths):
        all_findings.extend(_find_helpers(all_text_by_path, f"{each_mod}/"))
        calls_path = f"{each_mod}/{screen_constants.SCREEN_CALLS_RELATIVE_PATH}"
        if calls_path not in all_tracked_paths and any(
            screen_constants.DRAWING_HOOK_PATTERN.search(each_text)
            for each_path, each_text in all_text_by_path.items()
            if _is_shipped_hook(each_path, each_mod)
        ):
            all_findings.append(
                RepositoryFinding(
                    CHECK_ID_MOD_SCREEN_PROOF,
                    each_mod,
                    screen_constants.MISSING_SCREEN_CALLS_MESSAGE,
                )
            )
    return all_findings


def _read_text(file_path: Path) -> str:
    return file_path.read_text(encoding=UTF8_ENCODING, errors="replace")


def _mod_directories(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> list[str]:
    return [
        str(PurePosixPath(each_path).parent.parent)
        for each_path in all_tracked_paths
        if PurePosixPath(each_path).name == screen_constants.HOOKS_FILE_NAME
        and PurePosixPath(each_path).parent.name
        == screen_constants.HOOKS_DIRECTORY_NAME
        and screen_constants.MODULES_KEY
        in json.loads(_read_text(repository_root / each_path))
    ]


def _is_shipped_hook(relative_path: str, mod_directory: str) -> bool:
    hooks_prefix = f"{mod_directory}/{screen_constants.HOOKS_DIRECTORY_NAME}/"
    return (
        relative_path.startswith(hooks_prefix)
        and screen_constants.TEST_FILE_MARKER not in relative_path
    )


def _find_helpers(
    all_text_by_path: dict[str, str], directory_prefix: str
) -> list[RepositoryFinding]:
    return [
        RepositoryFinding(CHECK_ID_MOD_SCREEN_PROOF, each_path, message)
        for each_path, each_text in all_text_by_path.items()
        if each_path.startswith(directory_prefix)
        and not _is_shipped_hook(each_path, directory_prefix.rstrip("/"))
        and (message := _helper_message(each_path, each_text)) is not None
    ]


def _helper_message(relative_path: str, file_text: str) -> str | None:
    if screen_constants.DRAWING_HELPER_PATTERN.search(file_text):
        return screen_constants.DRAWING_HELPER_MESSAGE
    if relative_path in screen_constants.ALL_EARLIER_STAND_IN_PATHS:
        return None
    if screen_constants.STAND_IN_PATTERN.search(file_text):
        return screen_constants.STAND_IN_MESSAGE
    return None
