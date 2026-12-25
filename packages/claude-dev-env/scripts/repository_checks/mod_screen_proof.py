"""Committed-tree check that a mod's look is proven by the desktop app itself."""

from __future__ import annotations

import json
import posixpath
from collections.abc import Iterable, Sequence
from pathlib import Path, PurePosixPath

from policy_lint.config.constants import UTF8_ENCODING

from repository_checks.config import mod_screen_proof as screen_constants
from repository_checks.config.constants import CHECK_ID_MOD_SCREEN_PROOF
from repository_checks.models import RepositoryFinding


def collect_mod_screen_proof_findings(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> list[RepositoryFinding]:
    """Report unreviewed files, drawings, stand-ins, and drawing mods the app never runs.

    A mod is the plugin folder around a JSON file under ``packages/`` that lists hook
    ``modules``. The files those modules import are left alone. Any other file is a
    test, plain text such as JSON, or a path that ALL_REVIEWED_PATHS names.
    A script of the verify skill counts as a helper when it names a mod.

    ::

        packages/<mod>/e2e/render.sh, a path no list names       -> flag
        packages/<mod>/hooks/look.test.ts saves strip.png        -> flag
        packages/<mod>/hooks/kit.test.ts answers for a tool      -> flag
        packages/<mod>/hooks/register.tsx hooks ui.render,
            with no packages/<mod>/e2e/desktop-app.json          -> flag
        a stand-in named in ALL_EARLIER_STAND_IN_PATHS           -> ok

    Args:
        repository_root: Git repository root that holds the tracked files.
        all_tracked_paths: Tracked paths relative to the root.

    Returns:
        One finding for each file or mod that breaks the rule.
    """
    modules_by_prefix = _modules_by_mod_prefix(repository_root, all_tracked_paths)
    all_findings: list[RepositoryFinding] = []
    for each_prefix, each_modules in {
        screen_constants.VERIFY_SCRIPTS_PREFIX: frozenset[str](),
        **modules_by_prefix,
    }.items():
        text_by_path = _text_by_path(repository_root, all_tracked_paths, each_prefix)
        if not each_modules:
            text_by_path = _naming_a_mod(text_by_path, modules_by_prefix)
        shipped_paths = _shipped_paths(text_by_path, each_modules)
        all_findings.extend(_find_helpers(text_by_path, shipped_paths))
        all_shipped_texts = [text_by_path[each] for each in shipped_paths]
        calls_path = f"{each_prefix}{screen_constants.SCREEN_CALLS_RELATIVE_PATH}"
        message = _app_run_message(
            each_prefix, all_shipped_texts, calls_path in all_tracked_paths
        )
        if message:
            all_findings.append(
                RepositoryFinding(
                    CHECK_ID_MOD_SCREEN_PROOF, each_prefix.rstrip("/"), message
                )
            )
    return all_findings


def _app_run_message(
    prefix: str, all_shipped_texts: Sequence[str], has_screen_calls: bool
) -> str | None:
    if not any(map(screen_constants.DRAWING_PATTERN.search, all_shipped_texts)):
        return None
    if not screen_constants.APP_JOB_FOLDER_PATTERN.fullmatch(prefix):
        return screen_constants.OUTSIDE_APP_JOB_MESSAGE
    if has_screen_calls:
        return None
    if any(map(screen_constants.READ_PLACE_PATTERN.search, all_shipped_texts)):
        return screen_constants.MISSING_SCREEN_CALLS_MESSAGE
    return screen_constants.UNREAD_PLACE_MESSAGE


def _text_by_path(
    repository_root: Path, all_tracked_paths: Sequence[str], prefix: str
) -> dict[str, str]:
    return {
        each_path: _read_text(repository_root / each_path)
        for each_path in all_tracked_paths
        if each_path.startswith(prefix)
        and not screen_constants.PLAIN_FILE_PATTERN.search(each_path)
        and (repository_root / each_path).is_file()
    }


def _naming_a_mod(
    text_by_path: dict[str, str], all_mod_prefixes: Iterable[str]
) -> dict[str, str]:
    all_names = {PurePosixPath(each_prefix).name for each_prefix in all_mod_prefixes}
    return {
        each_path: each_text
        for each_path, each_text in text_by_path.items()
        if screen_constants.MOD_MENTION_PATTERN.search(each_text)
        or not all_names.isdisjoint(screen_constants.NAME_PATTERN.findall(each_text))
    }


def _read_text(file_path: Path) -> str:
    return file_path.read_text(encoding=UTF8_ENCODING, errors="replace")


def _modules_by_mod_prefix(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> dict[str, frozenset[str]]:
    all_plugin_folders = {
        each_path.removesuffix(screen_constants.PLUGIN_MANIFEST_SUFFIX)
        for each_path in all_tracked_paths
        if each_path.endswith(screen_constants.PLUGIN_MANIFEST_SUFFIX)
    }
    modules_by_prefix: dict[str, frozenset[str]] = {}
    for each_path in all_tracked_paths:
        if (
            not each_path.startswith(screen_constants.PACKAGES_PREFIX)
            or not each_path.endswith(screen_constants.JSON_SUFFIX)
            or not (repository_root / each_path).is_file()
        ):
            continue
        modules = frozenset(
            _joined(each_path, each)
            for each in _listed_modules(_read_text(repository_root / each_path))
        )
        if modules:
            prefix = f"{_mod_folder(each_path, all_plugin_folders)}/"
            modules_by_prefix[prefix] = (
                modules_by_prefix.get(prefix, frozenset()) | modules
            )
    return modules_by_prefix


def _joined(from_path: str, relative_path: str) -> str:
    return posixpath.normpath(
        posixpath.join(posixpath.dirname(from_path), relative_path)
    )


def _mod_folder(settings_path: str, all_plugin_folders: set[str]) -> str:
    folder = PurePosixPath(settings_path).parent
    for each_folder in (folder, *folder.parents):
        if str(each_folder) in all_plugin_folders:
            return str(each_folder)
    is_package = f"{folder.parent}/" == screen_constants.PACKAGES_PREFIX
    return str(folder if is_package else folder.parent)


def _listed_modules(json_text: str) -> list[str]:
    try:
        settings = json.loads(json_text)
    except (ValueError, RecursionError):
        return []
    listed = (
        settings.get(screen_constants.MODULES_KEY)
        if isinstance(settings, dict)
        else None
    )
    if not isinstance(listed, list):
        return []
    return [
        each
        for each in listed
        if isinstance(each, str)
        and PurePosixPath(each).suffix in screen_constants.ALL_MODULE_SUFFIXES
    ]


def _find_helpers(
    text_by_path: dict[str, str], all_shipped_paths: set[str]
) -> list[RepositoryFinding]:
    return [
        RepositoryFinding(CHECK_ID_MOD_SCREEN_PROOF, each_path, message)
        for each_path, each_text in text_by_path.items()
        if each_path not in all_shipped_paths
        and (message := _helper_message(each_path, each_text))
    ]


def _shipped_paths(
    text_by_path: dict[str, str], all_modules: frozenset[str]
) -> set[str]:
    shipped_paths: set[str] = set()
    waiting_paths = list(all_modules)
    while waiting_paths:
        path = _imported_file(waiting_paths.pop(), text_by_path)
        if path is None or path in shipped_paths:
            continue
        shipped_paths.add(path)
        waiting_paths.extend(
            _joined(path, each)
            for each in screen_constants.OWN_IMPORT_PATTERN.findall(text_by_path[path])
        )
    return shipped_paths


def _imported_file(named_path: str, text_by_path: dict[str, str]) -> str | None:
    all_candidates = (
        f"{each_path}{each_ending}"
        for each_path in (
            named_path,
            named_path.removesuffix(screen_constants.BUILT_SUFFIX),
        )
        for each_ending in screen_constants.ALL_IMPORT_ENDINGS
    )
    return next((each for each in all_candidates if each in text_by_path), None)


def _helper_message(relative_path: str, file_text: str) -> str | None:
    if (
        relative_path not in screen_constants.ALL_REVIEWED_PATHS
        and not screen_constants.TEST_FILE_PATTERN.search(relative_path)
    ):
        return screen_constants.UNREVIEWED_FILE_MESSAGE
    is_saving_a_picture = screen_constants.PICTURE_FILE_PATTERN.search(
        file_text
    ) and screen_constants.SAVING_CALL_PATTERN.search(file_text)
    if (
        is_saving_a_picture
        or screen_constants.PICTURE_TOOL_PATTERN.search(file_text)
        or screen_constants.MARKUP_PATTERN.search(file_text)
    ):
        return screen_constants.DRAWING_HELPER_MESSAGE
    if (
        relative_path not in screen_constants.ALL_EARLIER_STAND_IN_PATHS
        and screen_constants.STAND_IN_PATTERN.search(file_text)
    ):
        return screen_constants.STAND_IN_MESSAGE
    return None
