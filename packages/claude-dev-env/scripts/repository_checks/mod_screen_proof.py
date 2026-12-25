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

    A mod is a plugin folder under ``packages/`` whose hook file lists ``modules``. The
    files those modules import above their other code are left alone, except a test; an
    import of types alone loads nothing. Any other file is a test, plain text such as
    JSON, or a path that ALL_REVIEWED_PATHS names.
    A script of the verify skill, or of the skill that drives the desktop app, counts
    as a helper when it names a mod. The driver's own plugin is one of its scripts.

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
        **dict.fromkeys(screen_constants.ALL_DRIVER_PREFIXES, frozenset[str]()),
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
    all_names = [PurePosixPath(each_prefix).name for each_prefix in all_mod_prefixes]
    return {
        each_path: each_text
        for each_path, each_text in text_by_path.items()
        if screen_constants.MOD_MENTION_PATTERN.search(each_text)
        or any(each_name in each_text for each_name in all_names)
    }


def _read_text(file_path: Path) -> str:
    return file_path.read_text(encoding=UTF8_ENCODING, errors="replace")


def _modules_by_mod_prefix(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> dict[str, frozenset[str]]:
    all_tracked = frozenset(all_tracked_paths)
    all_folders = {
        each_path.removesuffix(each_suffix)
        for each_suffix in screen_constants.ALL_PLUGIN_FILE_SUFFIXES
        for each_path in all_tracked_paths
        if each_path.startswith(screen_constants.PACKAGES_PREFIX)
        and each_path.endswith(each_suffix)
        and not each_path.startswith(screen_constants.DRIVER_SCRIPTS_PREFIX)
    }
    modules_by_prefix = {
        f"{each_folder}/": frozenset(
            _joined(each_path, each_module)
            for each_path in _hook_files(repository_root, each_folder)
            if each_path in all_tracked
            for each_module in _listed_modules(repository_root / each_path)
        )
        for each_folder in sorted(all_folders)
    }
    return {each: modules for each, modules in modules_by_prefix.items() if modules}


def _hook_files(repository_root: Path, plugin_folder: str) -> list[str]:
    """Name the files Claude Code reads a plugin's hook modules from.

    ::

        <plugin>/hooks/hooks.json                     -> read
        a path under "hooks" in the plugin's manifest -> read
        <plugin>/tests/fixture.json                   -> not read
    """
    named = _json_field(
        repository_root / f"{plugin_folder}{screen_constants.PLUGIN_MANIFEST_SUFFIX}",
        screen_constants.HOOKS_KEY,
    )
    return [
        f"{plugin_folder}{screen_constants.HOOK_FILE_SUFFIX}",
        *(
            posixpath.normpath(f"{plugin_folder}/{each}")
            for each in (named if isinstance(named, list) else [named])
            if isinstance(each, str)
        ),
    ]


def _joined(from_path: str, relative_path: str) -> str:
    return posixpath.normpath(
        posixpath.join(posixpath.dirname(from_path), relative_path)
    )


def _json_field(file_path: Path, key: str) -> object:
    if not file_path.is_file():
        return None
    try:
        settings = json.loads(_read_text(file_path))
    except (ValueError, RecursionError):
        return None
    return settings.get(key) if isinstance(settings, dict) else None


def _listed_modules(hook_file: Path) -> list[str]:
    listed = _json_field(hook_file, screen_constants.MODULES_KEY)
    return [
        each
        for each in (listed if isinstance(listed, list) else [])
        if isinstance(each, str)
        and PurePosixPath(each).suffix in screen_constants.ALL_MODULE_SUFFIXES
    ]


def _find_helpers(
    text_by_path: dict[str, str], all_shipped_paths: set[str]
) -> list[RepositoryFinding]:
    return [
        RepositoryFinding(CHECK_ID_MOD_SCREEN_PROOF, each_path, message)
        for each_path, each_text in text_by_path.items()
        if (
            each_path not in all_shipped_paths
            or screen_constants.TEST_FILE_PATTERN.search(each_path)
        )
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
        if PurePosixPath(path).suffix in screen_constants.ALL_MODULE_SUFFIXES:
            waiting_paths.extend(
                _joined(path, each) for each in _leading_imports(text_by_path[path])
            )
    return shipped_paths


def _leading_imports(file_text: str) -> list[str]:
    """Name the mod's own files that a file imports above any other code.

    ::

        import { draw } from './draw.ts'                      -> ./draw.ts
        import type { Row } from './rows.ts'                  -> nothing
        // import './look.ts'                                 -> nothing
        const row = 1, and every import below it              -> nothing
    """
    all_names: list[str] = []
    position = 0
    while piece := screen_constants.LEADING_PIECE_PATTERN.match(file_text, position):
        position = piece.end()
        path = piece["path"] or ""
        if _is_plain_path(path) and not piece["types"]:
            all_names.append(path)
    return all_names


def _is_plain_path(path: str) -> bool:
    """Tell whether every loader finds the same file of the mod at a path.

    ::

        ./rows/draw.ts, ./rows//draw.ts, ./rows//b/../draw.ts -> True
        ./rows//../draw.ts, which Node reads as rows/draw.ts  -> False
        ./rows/a.ts?b/../../draw.ts                           -> False
        node:path                                             -> False
    """
    if not screen_constants.PLAIN_PATH_PATTERN.fullmatch(path):
        return False
    all_folders: list[str] = []
    for each_folder in path.split("/"):
        if each_folder not in (".", ".."):
            all_folders.append(each_folder)
        elif each_folder == ".." and all_folders and not all_folders.pop():
            return False
    return True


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
    if (
        _is_saving_a_picture(file_text)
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


def _is_saving_a_picture(file_text: str) -> bool:
    """Tell whether a call in a file that names a picture may save it.

    ::

        writeFileSync('strip.png', rows)                       -> True
        writeFileSync(target, rows)                            -> True
        writeFileSync('manifest.json', '{"icon": "logo.png"}') -> False
    """
    if not screen_constants.PICTURE_FILE_PATTERN.search(file_text):
        return False
    if screen_constants.SAVING_CALL_PATTERN.search(file_text):
        return True
    return any(
        screen_constants.PICTURE_FILE_PATTERN.search(each_target)
        or not screen_constants.PLAIN_TARGET_PATTERN.fullmatch(each_target)
        for each_target in screen_constants.WRITE_TARGET_PATTERN.findall(file_text)
    )
