"""Tracked-file check for private organization names."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from dev_env_scripts_constants.private_term_constants import (
    ALL_PRIVATE_TERM_DIGESTS,
    PRIVATE_TERM_MESSAGE_TEMPLATE,
)
from policy_lint.config import constants as policy_constants
from policy_lint.selection_git import (
    GitSelectionError,
    git_bytes_for,
    head_revision,
    split_nul_tokens,
)
from private_terms import private_term_line_numbers

from repository_checks.config import constants as repository_constants
from repository_checks.hook_modules import load_hooks_module
from repository_checks.models import RepositoryFinding


def _read_text_or_none(absolute_path: Path) -> str | None:
    if not absolute_path.is_file():
        return None
    try:
        return absolute_path.read_text(encoding=policy_constants.UTF8_ENCODING)
    except UnicodeDecodeError:
        return None


def _is_owned_by_private_organization(repository_root: Path) -> bool:
    exemption = load_hooks_module(repository_constants.REPOSITORY_EXEMPTION_MODULE_NAME)
    origin_slug = exemption.repository_origin_slug(repository_root)
    if origin_slug is None:
        return False
    owner_name = origin_slug.split(policy_constants.PATH_SEPARATOR)[0]
    return bool(private_term_line_numbers(owner_name, ALL_PRIVATE_TERM_DIGESTS))


def _paths_main_has_not_checked(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> Sequence[str]:
    """Return the tracked paths this check has still to read.

    A branch leaves a file it did not touch as main holds it, and the run on
    main reads every file, so a branch reads only what it changed::

        branch that edits docs/notes.md             -> docs/notes.md
        branch that edits this check or its digests -> every path
        main itself, or no fetched origin/main      -> every path

    Args:
        repository_root: Git repository root.
        all_tracked_paths: Repository-relative tracked paths.

    Returns:
        The paths to read, in the given order.
    """
    try:
        branch_point = git_bytes_for(
            repository_root, repository_constants.ALL_MAIN_BRANCH_POINT_ARGUMENTS
        ).decode(policy_constants.UTF8_ENCODING).strip()
    except GitSelectionError:
        return all_tracked_paths
    if branch_point == head_revision(repository_root):
        return all_tracked_paths
    all_changed_paths = frozenset(
        split_nul_tokens(
            git_bytes_for(
                repository_root,
                (*repository_constants.ALL_CHANGED_PATHS_ARGUMENTS, branch_point),
            )
        )
    )
    if any(
        each_path.endswith(repository_constants.ALL_PRIVATE_TERMS_CHECK_FILE_NAMES)
        for each_path in all_changed_paths
    ):
        return all_tracked_paths
    return [
        each_path for each_path in all_tracked_paths if each_path in all_changed_paths
    ]


def collect_tracked_private_term_findings(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> list[RepositoryFinding]:
    """Return one finding for each line of a file to check that names a private organization.

    Args:
        repository_root: Git repository root.
        all_tracked_paths: Repository-relative tracked paths.

    Returns:
        Findings that carry the path and line number, never the name. A
        repository whose github.com origin owner is itself a private
        organization returns none, since that organization may name itself.
        A file named CHANGELOG.md is skipped, since release automation writes
        it from commit subjects and history keeps it.
    """
    if _is_owned_by_private_organization(repository_root):
        return []
    all_findings: list[RepositoryFinding] = []
    for each_relative_path in _paths_main_has_not_checked(
        repository_root, all_tracked_paths
    ):
        if (
            Path(each_relative_path).name
            == repository_constants.PRIVATE_TERMS_SKIPPED_FILE_NAME
        ):
            continue
        if (content := _read_text_or_none(repository_root / each_relative_path)) is None:
            continue
        posix_relative_path = each_relative_path.replace(
            repository_constants.WINDOWS_PATH_SEPARATOR, policy_constants.PATH_SEPARATOR
        )
        all_findings.extend(
            RepositoryFinding(
                repository_constants.CHECK_ID_TRACKED_PRIVATE_TERMS,
                posix_relative_path,
                PRIVATE_TERM_MESSAGE_TEMPLATE.format(line_number=each_line_number),
            )
            for each_line_number in private_term_line_numbers(
                content, ALL_PRIVATE_TERM_DIGESTS
            )
        )
    return all_findings
