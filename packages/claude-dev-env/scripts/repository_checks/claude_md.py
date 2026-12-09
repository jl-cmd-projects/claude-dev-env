"""CLAUDE.md reference checks for committed trees."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path, PurePosixPath
from types import ModuleType

from policy_lint.config.constants import PATH_SEPARATOR, UTF8_ENCODING

from repository_checks.config.constants import (
    CHECK_ID_CLAUDE_MD_ORPHANS,
    CLAUDE_MD_CONSTANTS_MODULE_NAME,
    CLAUDE_MD_MISSING_FILE_MESSAGE_TEMPLATE,
    CLAUDE_MD_REFERENCES_MODULE_NAME,
    WINDOWS_PATH_SEPARATOR,
)
from repository_checks.hook_modules import load_hooks_module
from repository_checks.models import RepositoryFinding


def collect_claude_md_orphan_findings(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> list[RepositoryFinding]:
    """Return missing CLAUDE.md references in the tracked tree.

    A CLAUDE.md file may name a file in its own folder, a folder below it, or a
    sibling folder. The names are matched against the tracked paths, so a file
    that exists only outside the repository, or only in another checkout, does
    not count::

        notes/CLAUDE.md names helper.py, tools/helper.py is tracked -> no finding
        CLAUDE.md names helper.py, only ../other/helper.py exists  -> finding

    Args:
        repository_root: Git repository root.
        all_tracked_paths: Repository-relative tracked paths.

    Returns:
        Findings for references whose files are absent.
    """
    references = load_hooks_module(CLAUDE_MD_REFERENCES_MODULE_NAME)
    claude_md_constants = load_hooks_module(CLAUDE_MD_CONSTANTS_MODULE_NAME)
    all_posix_paths = tuple(
        PurePosixPath(each_path.replace(WINDOWS_PATH_SEPARATOR, PATH_SEPARATOR))
        for each_path in all_tracked_paths
    )
    all_findings: list[RepositoryFinding] = []
    for each_posix_path in all_posix_paths:
        if each_posix_path.name != claude_md_constants.CLAUDE_MD_FILENAME:
            continue
        absolute_path = repository_root / each_posix_path
        if not absolute_path.is_file():
            continue
        content = absolute_path.read_text(encoding=UTF8_ENCODING)
        all_missing_filenames = find_missing_tracked_filenames(
            content,
            each_posix_path,
            all_posix_paths,
            references,
            claude_md_constants,
        )
        all_findings.extend(
            _build_findings(each_posix_path.as_posix(), all_missing_filenames)
        )
    return all_findings


def find_missing_tracked_filenames(
    content: str,
    claude_md_path: PurePosixPath,
    all_posix_paths: Sequence[PurePosixPath],
    references: ModuleType,
    claude_md_constants: ModuleType,
) -> list[str]:
    """Return the filenames one CLAUDE.md names that no tracked file under its scan root has.

    The scan root is the parent of the CLAUDE.md folder, and the repository root
    for a CLAUDE.md at the top::

        tools/sub/CLAUDE.md -> scan root tools/
        CLAUDE.md           -> scan root is the whole repository

    Args:
        content: The CLAUDE.md text.
        claude_md_path: Repository-relative path of the CLAUDE.md.
        all_posix_paths: Every tracked path, repository-relative.
        references: The hook module that finds the named filenames.
        claude_md_constants: The hook constants module.

    Returns:
        Each named filename with no tracked match, in order, without repeats,
        capped at the hook's issue limit.
    """
    all_referenced_filenames = references.find_referenced_filenames(
        content
    ) + references.find_run_command_filenames(content)
    if not all_referenced_filenames:
        return []
    present_basenames = _tracked_basenames_under(
        claude_md_path.parent.parent,
        all_posix_paths,
        claude_md_constants.ALL_NOISE_DIRECTORY_NAMES,
    )
    all_missing_filenames: list[str] = []
    for each_filename in all_referenced_filenames:
        if each_filename in present_basenames:
            continue
        if each_filename in all_missing_filenames:
            continue
        all_missing_filenames.append(each_filename)
        if len(all_missing_filenames) >= claude_md_constants.MAX_ORPHAN_FILE_ISSUES:
            break
    return all_missing_filenames


def _tracked_basenames_under(
    scan_root: PurePosixPath,
    all_posix_paths: Sequence[PurePosixPath],
    all_noise_directory_names: frozenset[str],
) -> set[str]:
    root_part_count = len(scan_root.parts)
    return {
        each_path.name
        for each_path in all_posix_paths
        if each_path.parts[:root_part_count] == scan_root.parts[:root_part_count]
        and not any(
            each_part in all_noise_directory_names
            for each_part in each_path.parts[root_part_count:-1]
        )
    }


def _build_findings(
    relative_path: str, all_missing_filenames: Sequence[str]
) -> list[RepositoryFinding]:
    return [
        RepositoryFinding(
            CHECK_ID_CLAUDE_MD_ORPHANS,
            relative_path,
            CLAUDE_MD_MISSING_FILE_MESSAGE_TEMPLATE.format(filename=each_filename),
        )
        for each_filename in all_missing_filenames
    ]
