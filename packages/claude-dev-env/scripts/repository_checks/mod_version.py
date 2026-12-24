"""Committed-tree check that one mod version number names one set of files."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

from policy_lint.config.constants import UTF8_ENCODING
from policy_lint.selection_git import git_bytes_for, head_revision, split_nul_tokens

from repository_checks.config import mod_version as version_constants
from repository_checks.config.constants import CHECK_ID_MOD_VERSION
from repository_checks.models import RepositoryFinding


def collect_mod_version_findings(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> list[RepositoryFinding]:
    """Report each mod whose version number an earlier commit gave to other files.

    The mods come from the current commit, because the tracked paths follow the
    index. The files of the current commit are compared with every commit it descends
    from and with every fetched commit of origin/main, so two commits of one
    branch cannot share a number either. A number the branch did not take over
    from origin/main is also compared with every fetched branch that has preview
    in its name, because people load those before they merge. Test files, the
    LICENSE and the README at the root of the mod are left out. A checkout with
    only part of the history is refused, because the earlier commit can be the
    part it lacks. A repository with no commit yet has nothing to compare.

    ::

        0.6.0 draws a gray mark, then 0.6.0 draws a green one   -> flag
        0.6.0 draws a gray mark, then 0.6.1 draws a green one   -> ok
        0.6.1 changes only packages/<mod>/e2e/                  -> ok

    Args:
        repository_root: Git repository root that holds the tracked files.

    Returns:
        One finding for each mod that reuses a version number or names none, or a
        single finding for a checkout with only part of the history.
    """
    if head_revision(repository_root) is None:
        return []
    all_head_files = split_nul_tokens(
        git_bytes_for(repository_root, version_constants.ALL_HEAD_FILES_ARGUMENTS)
    )
    all_matches = map(version_constants.MOD_MANIFEST_PATTERN.fullmatch, all_head_files)
    all_mods = [each_match[1] for each_match in all_matches if each_match]
    if all_mods and _git_lines(
        repository_root, version_constants.ALL_SHALLOW_ARGUMENTS
    ) == [version_constants.SHALLOW_ANSWER]:
        return [
            RepositoryFinding(
                CHECK_ID_MOD_VERSION,
                version_constants.MODS_FOLDER,
                version_constants.SHALLOW_MESSAGE,
            )
        ]
    return [
        finding
        for each_mod in all_mods
        if (finding := _find_reused_version(repository_root, each_mod)) is not None
    ]


def _find_reused_version(repository_root: Path, mod: str) -> RepositoryFinding | None:
    manifest_path = f"{mod}/{version_constants.MANIFEST_RELATIVE_PATH}"
    version = _version_at(
        repository_root, version_constants.HEAD_REVISION, manifest_path
    )
    if version is None:
        return RepositoryFinding(
            CHECK_ID_MOD_VERSION,
            manifest_path,
            version_constants.MISSING_VERSION_MESSAGE,
        )
    for each_commit in _earlier_commits(repository_root, mod, version):
        if _version_at(repository_root, each_commit, manifest_path) != version:
            continue
        all_changed_files = _changed_files(repository_root, each_commit, mod)
        if all_changed_files:
            return RepositoryFinding(
                CHECK_ID_MOD_VERSION,
                mod,
                version_constants.REUSED_VERSION_MESSAGE_TEMPLATE.format(
                    version=version,
                    commit=each_commit[: version_constants.SHORT_COMMIT_LENGTH],
                    changed_file=all_changed_files[0],
                    manifest=manifest_path,
                ),
            )
    return None


def _earlier_commits(repository_root: Path, mod: str, version: str) -> list[str]:
    manifest_path = f"{mod}/{version_constants.MANIFEST_RELATIVE_PATH}"
    main_branch = _git_lines(
        repository_root, version_constants.ALL_MAIN_BRANCH_ARGUMENTS
    )
    is_from_main = any(
        _version_at(repository_root, each_commit, manifest_path) == version
        for each_branch in main_branch
        for each_commit in _branch_points(repository_root, each_branch)[:1]
    )
    all_previews = (
        () if is_from_main else (version_constants.PREVIEW_BRANCHES_ARGUMENT,)
    )
    return _git_lines(
        repository_root,
        (
            *version_constants.ALL_MOD_HISTORY_ARGUMENTS,
            *main_branch,
            *all_previews,
            version_constants.PATHS_SEPARATOR,
            mod,
        ),
    )


def _branch_points(repository_root: Path, branch: str) -> list[str]:
    all_revisions = _git_lines(
        repository_root,
        (
            version_constants.REV_PARSE_ARGUMENT,
            version_constants.BRANCH_POINT_RANGE_TEMPLATE.format(branch=branch),
        ),
    )
    mark = version_constants.BRANCH_POINT_MARK
    return [
        each_revision.removeprefix(mark)
        for each_revision in all_revisions
        if each_revision.startswith(mark)
    ]


def _version_at(repository_root: Path, commit: str, manifest_path: str) -> str | None:
    if not _git_lines(
        repository_root,
        (*version_constants.ALL_LISTED_FILE_ARGUMENTS, commit, manifest_path),
    ):
        return None
    manifest_bytes = git_bytes_for(
        repository_root, (version_constants.SHOW_ARGUMENT, f"{commit}:{manifest_path}")
    )
    try:
        manifest = json.loads(manifest_bytes)
    except ValueError:
        return None
    if not isinstance(manifest, dict):
        return None
    version = manifest.get(version_constants.VERSION_KEY)
    return version if isinstance(version, str) and version.strip() else None


def _changed_files(repository_root: Path, commit: str, mod: str) -> tuple[str, ...]:
    return split_nul_tokens(
        git_bytes_for(
            repository_root,
            (
                *version_constants.ALL_CHANGED_FILES_ARGUMENTS,
                commit,
                version_constants.HEAD_REVISION,
                version_constants.PATHS_SEPARATOR,
                mod,
                *(
                    each_pathspec.format(mod=mod)
                    for each_pathspec in version_constants.ALL_UNSHIPPED_PATHSPECS
                ),
            ),
        )
    )


def _git_lines(repository_root: Path, all_arguments: tuple[str, ...]) -> list[str]:
    return git_bytes_for(repository_root, all_arguments).decode(UTF8_ENCODING).split()
