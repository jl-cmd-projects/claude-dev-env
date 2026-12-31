"""Cross-harness skill invocation parity and Antigravity manifest owner checks."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path, PurePosixPath

from policy_lint.config import constants as policy_constants

from repository_checks.config import constants as repository_constants
from repository_checks.config import cross_harness_skill_policy as skill_constants
from repository_checks.models import RepositoryFinding


def collect_cross_harness_skill_policy_findings(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> list[RepositoryFinding]:
    """Check shipped skill invocation parity and Antigravity manifest ownership.

    Args:
        repository_root: Git repository root whose tracked files are scanned.
        all_tracked_paths: Repository-relative tracked paths.

    Returns:
        Findings for invocation drift or unauthorized Antigravity writes.
    """
    all_normalized_paths = tuple(
        each_path.replace(
            repository_constants.WINDOWS_PATH_SEPARATOR, policy_constants.PATH_SEPARATOR
        )
        for each_path in all_tracked_paths
    )
    all_findings = _collect_skill_parity_findings(repository_root, all_normalized_paths)
    all_findings.extend(
        _collect_antigravity_writer_findings(repository_root, all_normalized_paths)
    )
    return all_findings


def _collect_skill_parity_findings(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> list[RepositoryFinding]:
    all_skill_dirs = sorted(
        {
            maybe_dir
            for each_path in all_tracked_paths
            if (maybe_dir := _extract_shipped_skill_directory(each_path)) is not None
        }
    )
    all_findings: list[RepositoryFinding] = []
    for each_skill_dir in all_skill_dirs:
        maybe_finding = _check_skill_directory_parity(repository_root, each_skill_dir)
        if maybe_finding is not None:
            all_findings.append(maybe_finding)
    return all_findings


def _extract_shipped_skill_directory(relative_path: str) -> str | None:
    all_parts = PurePosixPath(relative_path).parts
    if skill_constants.ALL_EXCLUDED_SKILL_SEGMENTS.intersection(all_parts):
        return None
    if len(all_parts) >= skill_constants.CDE_SKILL_MIN_PARTS and all_parts[
        : skill_constants.CDE_SKILL_NAME_INDEX
    ] == (
        skill_constants.PACKAGE_ROOT_SEGMENT,
        skill_constants.CDE_PACKAGE_SEGMENT,
        skill_constants.AGENTS_SEGMENT,
        skill_constants.SKILLS_SEGMENT,
    ):
        name_index = skill_constants.CDE_SKILL_NAME_INDEX
    elif (
        len(all_parts) >= skill_constants.PACKAGE_SKILL_MIN_PARTS
        and all_parts[0] == skill_constants.PACKAGE_ROOT_SEGMENT
        and all_parts[skill_constants.PACKAGE_SKILL_DIR_INDEX]
        == skill_constants.SKILLS_SEGMENT
    ):
        name_index = skill_constants.PACKAGE_SKILL_NAME_INDEX
    else:
        return None
    all_tail = all_parts[name_index + 1 :]
    if all_tail in {
        (skill_constants.SKILL_MANIFEST_NAME,),
        skill_constants.ALL_CODEX_POLICY_RELATIVE_PARTS,
    }:
        return policy_constants.PATH_SEPARATOR.join(all_parts[: name_index + 1])
    return None


def _check_skill_directory_parity(
    repository_root: Path, skill_dir: str
) -> RepositoryFinding | None:
    skill_path = repository_root / skill_dir
    manifest_off = _has_model_invocation_disabled(
        skill_path / skill_constants.SKILL_MANIFEST_NAME
    )
    policy_text = _read_normalized_text(
        skill_path.joinpath(*skill_constants.ALL_CODEX_POLICY_RELATIVE_PARTS)
    )
    if manifest_off and policy_text != skill_constants.CODEX_POLICY_CONTENT:
        return RepositoryFinding(
            repository_constants.CHECK_ID_CROSS_HARNESS_SKILL_POLICY,
            f"{skill_dir}{policy_constants.PATH_SEPARATOR}{skill_constants.CODEX_POLICY_RELATIVE_PATH}",
            skill_constants.MISSING_CODEX_POLICY_MESSAGE,
        )
    if not manifest_off and policy_text and (
        skill_constants.ALLOW_IMPLICIT_INVOCATION_OFF_PATTERN.search(policy_text)
    ):
        return RepositoryFinding(
            repository_constants.CHECK_ID_CROSS_HARNESS_SKILL_POLICY,
            f"{skill_dir}{policy_constants.PATH_SEPARATOR}{skill_constants.SKILL_MANIFEST_NAME}",
            skill_constants.REVERSE_DRIFT_MESSAGE,
        )
    return None


def _has_model_invocation_disabled(manifest_path: Path) -> bool:
    manifest_text = _read_normalized_text(manifest_path)
    if manifest_text is None:
        return False
    all_lines = manifest_text.split(skill_constants.LF_NEWLINE)
    if not all_lines or all_lines[0].strip() != skill_constants.FRONTMATTER_FENCE:
        return False
    closing_index = next(
        (
            each_index
            for each_index in range(1, len(all_lines))
            if all_lines[each_index] == skill_constants.FRONTMATTER_FENCE
        ),
        None,
    )
    if closing_index is None:
        return False
    return any(
        skill_constants.MODEL_INVOCATION_OFF_PATTERN.match(each_line.rstrip())
        for each_line in all_lines[1:closing_index]
    )


def _read_normalized_text(file_path: Path) -> str | None:
    if not file_path.is_file():
        return None
    raw_text = file_path.read_text(encoding=policy_constants.UTF8_ENCODING)
    return raw_text.replace(
        skill_constants.CRLF_NEWLINE, skill_constants.LF_NEWLINE
    ).replace(skill_constants.CR_NEWLINE, skill_constants.LF_NEWLINE)


def _collect_antigravity_writer_findings(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> list[RepositoryFinding]:
    all_findings: list[RepositoryFinding] = []
    for each_relative_path in all_tracked_paths:
        if not _is_scanned_production_source(each_relative_path):
            continue
        source_path = repository_root / each_relative_path
        if not source_path.is_file():
            continue
        source_text = source_path.read_text(
            encoding=policy_constants.UTF8_ENCODING, errors="replace"
        )
        if _has_direct_antigravity_write(source_text):
            all_findings.append(
                RepositoryFinding(
                    repository_constants.CHECK_ID_CROSS_HARNESS_SKILL_POLICY,
                    each_relative_path,
                    skill_constants.DIRECT_ANTIGRAVITY_WRITE_MESSAGE,
                )
            )
    return all_findings


def _is_scanned_production_source(relative_path: str) -> bool:
    if relative_path in skill_constants.ALL_ALLOWED_ANTIGRAVITY_WRITER_PATHS:
        return False
    if relative_path.startswith(skill_constants.EXCLUDED_SOURCE_PREFIX):
        return False
    posix_path = PurePosixPath(relative_path)
    if posix_path.suffix.lower() not in skill_constants.ALL_SCANNED_SOURCE_SUFFIXES:
        return False
    if skill_constants.ALL_EXCLUDED_SOURCE_SEGMENTS.intersection(posix_path.parts):
        return False
    return not any(
        each_pattern.match(posix_path.name)
        for each_pattern in skill_constants.ALL_TEST_FILE_PATTERNS
    )


def _has_direct_antigravity_write(source_text: str) -> bool:
    """Tell whether six nearby lines both name an Antigravity target and write.

    Each window is a run of whole lines of the joined text, so a pattern the
    joined text lacks matches in no window. Every target names skills in some
    letter case, so a source without that word needs no pattern at all.
    """
    if skill_constants.ANTIGRAVITY_TARGET_WORD not in source_text.casefold():
        return False
    all_lines = [
        each_line
        for each_line in source_text.splitlines()
        if not skill_constants.LINE_COMMENT_PATTERN.match(each_line)
    ]
    joined_text = skill_constants.LF_NEWLINE.join(all_lines)
    if not (
        skill_constants.ANTIGRAVITY_TARGET_PATTERN.search(joined_text)
        and skill_constants.DIRECT_WRITE_OR_LINK_PATTERN.search(joined_text)
    ):
        return False
    window_size = skill_constants.STATEMENT_WINDOW_LINES
    return any(
        skill_constants.ANTIGRAVITY_TARGET_PATTERN.search(window_text)
        and skill_constants.DIRECT_WRITE_OR_LINK_PATTERN.search(window_text)
        for each_start in range(len(all_lines))
        if (
            window_text := skill_constants.LF_NEWLINE.join(
                all_lines[each_start : each_start + window_size]
            )
        )
    )
