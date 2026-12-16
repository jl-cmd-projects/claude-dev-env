"""Tracked-secret checks for committed trees."""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

from policy_lint.config import constants as policy_constants
from policy_lint.selection_git import GitSelectionError, git_bytes_for

from repository_checks.config import constants as repository_constants
from repository_checks.hook_modules import load_hooks_module
from repository_checks.match_exemptions import load_all_match_exemptions
from repository_checks.models import RepositoryFinding
from repository_checks.path_exemptions import load_path_exemptions


def collect_tracked_secret_findings(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> list[RepositoryFinding]:
    """Return non-exempt secrets found in tracked UTF-8 files.

    Each file's scan result is kept in a store under the git common
    directory, keyed by the file's git blob id. A later run reads the
    result back for a file whose bytes and scanner code are unchanged.

    ::

        run 1: notes.md (blob 3f2a...)  ->  scanned, result stored
        run 2: notes.md (blob 3f2a...)  ->  result read from the store
        run 3: notes.md edited (blob 9c01...)  ->  scanned again

    A file whose text may hold a private IPv4 address is scanned every run,
    because its result also depends on the local identity file. Path
    exemptions and allowlists apply on every run.

    Args:
        repository_root: Git repository root.
        all_tracked_paths: Repository-relative tracked paths.

    Returns:
        Findings with redacted previews for non-exempt secrets.
    """
    scanner = load_hooks_module(repository_constants.PII_SCANNER_MODULE_NAME)
    exemption = load_hooks_module(repository_constants.REPOSITORY_EXEMPTION_MODULE_NAME)
    all_allowlisted_digests = frozenset(
        _secret_digest(each_literal)
        for each_literal in exemption.repository_allowlisted_values(repository_root)
    )
    all_exact_exemptions = load_all_match_exemptions(repository_root)
    all_exact_exemptions |= repository_constants.ALL_TRACKED_SECRET_EXACT_EXEMPTIONS
    all_path_exemptions = load_path_exemptions(repository_root)
    maybe_store_path = _match_store_path(repository_root)
    all_stored_matches = _load_match_store(maybe_store_path)
    all_kept_matches: dict[str, list[list[str]] | None] = {}
    all_findings: list[RepositoryFinding] = []
    for each_relative_path in all_tracked_paths:
        all_findings.extend(
            _find_secrets_for_path(
                repository_root,
                each_relative_path,
                scanner,
                (all_stored_matches, all_kept_matches),
                all_allowlisted_digests,
                all_exact_exemptions,
                all_path_exemptions,
            )
        )
    if maybe_store_path is not None and all_kept_matches != all_stored_matches:
        _save_match_store(maybe_store_path, all_kept_matches)
    return all_findings


def _find_secrets_for_path(
    repository_root: Path,
    relative_path: str,
    scanner: ModuleType,
    all_match_stores: tuple[
        dict[str, list[list[str]] | None], dict[str, list[list[str]] | None]
    ],
    all_allowlisted_digests: frozenset[str],
    all_exact_exemptions: frozenset[tuple[str, str, str]],
    all_path_exemptions: frozenset[tuple[str, str]],
) -> list[RepositoryFinding]:
    posix_relative_path = relative_path.replace(
        repository_constants.WINDOWS_PATH_SEPARATOR,
        policy_constants.PATH_SEPARATOR,
    )
    if scanner.is_path_exempt_from_pii_scan(posix_relative_path):
        return []
    absolute_path = repository_root / relative_path
    maybe_matches = _stored_or_scanned_matches(
        repository_root, absolute_path, scanner, *all_match_stores
    )
    if maybe_matches is None:
        return []
    if _is_frozen_file_exempt(absolute_path, posix_relative_path, all_path_exemptions):
        return []
    return [
        _build_finding(
            posix_relative_path, category=each_category, preview=each_preview
        )
        for each_category, each_preview, each_digest in maybe_matches
        if _should_report_match(
            posix_relative_path,
            each_category,
            each_digest,
            all_allowlisted_digests,
            all_exact_exemptions,
        )
    ]


def _stored_or_scanned_matches(
    repository_root: Path,
    absolute_path: Path,
    scanner: ModuleType,
    all_stored_matches: dict[str, list[list[str]] | None],
    all_kept_matches: dict[str, list[list[str]] | None],
) -> list[list[str]] | None:
    if not absolute_path.is_file():
        return None
    _require_path_inside_repository(repository_root, absolute_path)
    raw_bytes = absolute_path.read_bytes()
    blob_id = _git_blob_id(raw_bytes)
    if blob_id in all_stored_matches:
        all_kept_matches[blob_id] = all_stored_matches[blob_id]
        return all_stored_matches[blob_id]
    maybe_content = _utf8_text(raw_bytes)
    if maybe_content is None:
        all_kept_matches[blob_id] = None
        return None
    all_matches = [
        [
            each_match.category,
            each_match.preview,
            _secret_digest(each_match.matched_text),
        ]
        for each_match in scanner.scan_text_for_pii(maybe_content)
    ]
    if not _scan_reads_local_identity(scanner, maybe_content):
        all_kept_matches[blob_id] = all_matches
    return all_matches


def _git_blob_id(raw_bytes: bytes) -> str:
    return hashlib.sha1(
        repository_constants.GIT_BLOB_HEADER_TEMPLATE % len(raw_bytes) + raw_bytes,
        usedforsecurity=False,
    ).hexdigest()


def _utf8_text(raw_bytes: bytes) -> str | None:
    try:
        decoded_text = raw_bytes.decode(policy_constants.UTF8_ENCODING)
    except UnicodeDecodeError:
        return None
    return decoded_text.replace("\r\n", "\n").replace("\r", "\n")


def _scan_reads_local_identity(scanner: ModuleType, content: str) -> bool:
    all_markers = scanner._private_ip_markers(scanner.ALL_RFC1918_NETWORK_CIDRS)
    return _private_address_prefix_pattern(all_markers).search(content) is not None


@functools.cache
def _private_address_prefix_pattern(all_markers: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile(
        repository_constants.REGEX_ALTERNATION_SEPARATOR.join(
            re.escape(each_marker) + repository_constants.ADDRESS_TAIL_PATTERN_TEXT
            for each_marker in all_markers
        )
    )


def _match_store_path(repository_root: Path) -> Path | None:
    try:
        common_directory_text = git_bytes_for(
            repository_root, repository_constants.ALL_GIT_COMMON_DIRECTORY_ARGUMENTS
        ).decode(policy_constants.UTF8_ENCODING)
    except (GitSelectionError, OSError, UnicodeDecodeError):
        return None
    store_directory = (
        repository_root
        / common_directory_text.strip()
        / repository_constants.SCAN_STORE_DIRECTORY_NAME
    )
    return store_directory / (
        repository_constants.SCAN_STORE_FILE_PREFIX
        + _scanner_digest()[: repository_constants.SCAN_STORE_DIGEST_LENGTH]
        + repository_constants.SCAN_STORE_FILE_SUFFIX
    )


def _scanner_digest() -> str:
    package_root = Path(__file__).resolve().parents[2]
    all_source_paths = sorted(
        {
            each_path
            for each_module in list(sys.modules.values())
            if (each_file := getattr(each_module, "__file__", None))
            and (each_path := Path(each_file).resolve()).is_relative_to(package_root)
        }
    )
    hasher = hashlib.sha256(sys.version.encode(policy_constants.UTF8_ENCODING))
    for each_path in all_source_paths:
        hasher.update(each_path.relative_to(package_root).as_posix().encode())
        hasher.update(each_path.read_bytes())
    return hasher.hexdigest()


def _load_match_store(
    maybe_store_path: Path | None,
) -> dict[str, list[list[str]] | None]:
    if maybe_store_path is None:
        return {}
    try:
        loaded_store = json.loads(
            maybe_store_path.read_text(encoding=policy_constants.UTF8_ENCODING)
        )
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(loaded_store, dict):
        return {}
    return {
        each_blob_id: each_entry
        for each_blob_id, each_entry in loaded_store.items()
        if each_entry is None or _is_stored_match_list(each_entry)
    }


def _is_stored_match_list(entry: object) -> bool:
    return isinstance(entry, list) and all(
        isinstance(each_match, list)
        and len(each_match) == repository_constants.SCAN_STORE_MATCH_FIELD_COUNT
        and all(isinstance(each_field, str) for each_field in each_match)
        for each_match in entry
    )


def _save_match_store(
    store_path: Path, all_kept_matches: dict[str, list[list[str]] | None]
) -> None:
    all_old_store_paths = [
        each_path
        for each_path in store_path.parent.glob(
            repository_constants.SCAN_STORE_FILE_PREFIX
            + "*"
            + repository_constants.SCAN_STORE_FILE_SUFFIX
        )
        if each_path != store_path
    ]
    try:
        store_path.parent.mkdir(parents=True, exist_ok=True)
        _replace_file_text(store_path, json.dumps(all_kept_matches))
        for each_old_store_path in all_old_store_paths:
            each_old_store_path.unlink(missing_ok=True)
    except OSError:
        return


def _replace_file_text(target_path: Path, text: str) -> None:
    file_descriptor, temporary_name = tempfile.mkstemp(
        dir=target_path.parent, suffix=repository_constants.SCAN_STORE_TEMPORARY_SUFFIX
    )
    try:
        with os.fdopen(
            file_descriptor, "w", encoding=policy_constants.UTF8_ENCODING
        ) as target_file:
            target_file.write(text)
        os.replace(temporary_name, target_path)
    except OSError:
        Path(temporary_name).unlink(missing_ok=True)
        raise


def _require_path_inside_repository(repository_root: Path, absolute_path: Path) -> None:
    resolved_repository_root = repository_root.resolve(strict=True)
    resolved_absolute_path = absolute_path.resolve(strict=True)
    try:
        resolved_absolute_path.relative_to(resolved_repository_root)
    except ValueError as e:
        raise OSError(absolute_path) from e


def _build_finding(
    posix_relative_path: str, category: str, preview: str
) -> RepositoryFinding:
    return RepositoryFinding(
        repository_constants.CHECK_ID_TRACKED_PERSONAL_DATA,
        posix_relative_path,
        repository_constants.TRACKED_MATCH_MESSAGE_TEMPLATE.format(
            category=category,
            preview=preview,
        ),
    )


def _should_report_match(
    posix_relative_path: str,
    category: str,
    matched_text_digest: str,
    all_allowlisted_digests: frozenset[str],
    all_exact_exemptions: frozenset[tuple[str, str, str]],
) -> bool:
    exact_exemption_identity = (posix_relative_path, category, matched_text_digest)
    if exact_exemption_identity in all_exact_exemptions:
        return False
    return matched_text_digest not in all_allowlisted_digests


def _is_frozen_file_exempt(
    absolute_path: Path,
    posix_relative_path: str,
    all_path_exemptions: frozenset[tuple[str, str]],
) -> bool:
    all_recorded_digests = {
        each_digest
        for each_exempt_path, each_digest in all_path_exemptions
        if each_exempt_path == posix_relative_path
    }
    if not all_recorded_digests:
        return False
    return _file_digest(absolute_path) in all_recorded_digests


def _file_digest(absolute_path: Path) -> str:
    return hashlib.sha256(absolute_path.read_bytes()).hexdigest()


def _secret_digest(matched_text: str) -> str:
    return hashlib.sha256(
        matched_text.encode(policy_constants.UTF8_ENCODING)
    ).hexdigest()
