#!/usr/bin/env python3
"""
Mypy validation hook - blocks Write/Edit if mypy finds type errors.

This catches:
- Missing attributes (e.g., HumanActions has no attribute 'press_key')
- Wrong function signatures
- Type mismatches
- Import errors

Works in both WSL and Windows for any Python project with a git root.
Project root is discovered via CLAUDE_PROJECT_ROOT env var or git rev-parse.
"""

import hashlib
import json
import os
import platform
import stat
import subprocess
import sys
from pathlib import Path

_hooks_directory = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_validators_directory = os.path.join(_hooks_directory, "validators")
if _validators_directory not in sys.path:
    sys.path.insert(0, _validators_directory)

if _hooks_directory not in sys.path:
    sys.path.insert(0, _hooks_directory)

from mypy_integration import (  # noqa: E402
    ancestor_directories,
    find_pyproject_with_mypy_config,
)

from atomic_file_writer import write_text_atomically  # noqa: E402
from hooks_constants.atomic_file_writer_constants import (  # noqa: E402
    ATOMIC_WRITE_TEMPORARY_SUFFIX,
)
from hooks_constants.hook_block_logger import log_hook_block  # noqa: E402
from hooks_constants.mypy_validator_cache_constants import (  # noqa: E402
    CACHE_FILE_ENCODING,
    CONTENT_HASH_CACHE_PASSING_EXIT_CODE,
    HOOK_STATE_CACHE_DIRECTORY,
    MYPY_CONFIG_CACHE_FILENAME,
    MYPY_CONTENT_HASH_CACHE_FILENAME,
    SESSION_ID_ENVIRONMENT_VARIABLE,
    UNKNOWN_SESSION_IDENTIFIER,
)
from json_file_reader import read_json_object  # noqa: E402

from hooks_constants.mypy_integration_constants import GIT_DIRECTORY_NAME
from hooks_constants.pyproject_config_discovery_constants import (
    ALL_MYPY_CONFIG_FILENAMES,
)
from hooks_constants.subprocess_window import hidden_window_creation_flags

IS_WINDOWS = platform.system() == "Windows"

GIT_COMMAND_TIMEOUT_SECONDS = 5
MYPY_TIMEOUT_SECONDS = 60
MAXIMUM_DISPLAYED_ERRORS = 5

SKIP_PATTERNS = {"test_", "_test.", "conftest", "/tests/", "\\tests\\", "fixture", "mock"}

ConfigCacheEntry = tuple[str, str | None, tuple[str, ...], str | None]


def discover_project_root(target_file: str) -> Path | None:
    if env_root := os.environ.get("CLAUDE_PROJECT_ROOT"):
        return Path(env_root)

    try:
        completed_process = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            check=False,
            capture_output=True,
            text=True,
            timeout=GIT_COMMAND_TIMEOUT_SECONDS,
            cwd=str(Path(target_file).parent),
            creationflags=hidden_window_creation_flags(),
        )
        if completed_process.returncode != 0:
            return None
        return Path(completed_process.stdout.strip())
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return None


def is_file_within_project(target_file: str, project_root: Path) -> bool:
    try:
        Path(target_file).resolve().relative_to(project_root.resolve())
        return True
    except ValueError:
        return False


_session_config_cache_by_target_directory: dict[str, ConfigCacheEntry] = {}


def reset_session_config_cache() -> None:
    """Clear the in-process config-walk cache so the next walk runs fresh.

    The cache is normally seeded once per target directory per session; tests
    call this between scenarios so a redirected cache directory starts empty.
    """
    _session_config_cache_by_target_directory.clear()


def resolve_session_identifier() -> str:
    """Return the current session identifier for keying per-session caches.

    Returns:
        The ``CLAUDE_CODE_SESSION_ID`` environment value, or a fixed unknown
        marker when the variable is unset or empty so the cache still has a
        stable key within a single run.
    """
    session_identifier = os.environ.get(SESSION_ID_ENVIRONMENT_VARIABLE, "")
    return session_identifier or UNKNOWN_SESSION_IDENTIFIER


def _session_cache_path(cache_filename: str) -> Path:
    session_identifier = resolve_session_identifier()
    return Path(HOOK_STATE_CACHE_DIRECTORY) / session_identifier / cache_filename


def _walk_mypy_config(target_file: Path) -> Path | None:
    discovered_config = find_pyproject_with_mypy_config(target_file)
    return discovered_config if isinstance(discovered_config, Path) else None


def _config_candidate_paths(target_file: Path) -> tuple[str, ...]:
    return tuple(
        str(each_directory / each_config_name)
        for each_directory in ancestor_directories(target_file)
        for each_config_name in ALL_MYPY_CONFIG_FILENAMES
    )


def _configuration_metadata_signature(all_candidate_paths: tuple[str, ...]) -> str:
    config_search_hasher = hashlib.sha256()
    for each_candidate_path in all_candidate_paths:
        config_search_hasher.update(each_candidate_path.encode(CACHE_FILE_ENCODING))
        try:
            candidate_stat = Path(each_candidate_path).stat()
        except OSError:
            config_search_hasher.update(b"missing")
            continue
        if not stat.S_ISREG(candidate_stat.st_mode):
            config_search_hasher.update(b"non-file")
            continue
        config_search_hasher.update(b"file")
        for each_metadata_field in (
            candidate_stat.st_ino,
            candidate_stat.st_size,
            candidate_stat.st_mtime_ns,
            candidate_stat.st_ctime_ns,
        ):
            config_search_hasher.update(str(each_metadata_field).encode(CACHE_FILE_ENCODING))
            config_search_hasher.update(b";")
    for each_candidate_directory in dict.fromkeys(
        Path(each_candidate_path).parent for each_candidate_path in all_candidate_paths
    ):
        is_git_root = (each_candidate_directory / GIT_DIRECTORY_NAME).exists()
        config_search_hasher.update(b"git-root;" if is_git_root else b"plain;")
    return config_search_hasher.hexdigest()


def _configuration_content_digest(
    config_path: str | None, all_candidate_paths: tuple[str, ...]
) -> str | None:
    paths_to_fingerprint = (config_path,) if config_path is not None else all_candidate_paths
    content_hasher = hashlib.sha256()
    for each_config_path in paths_to_fingerprint:
        content_hasher.update(each_config_path.encode(CACHE_FILE_ENCODING))
        try:
            content_hasher.update(Path(each_config_path).read_bytes())
        except OSError:
            content_hasher.update(b"unreadable")
    return content_hasher.hexdigest()


def _has_complete_candidate_coverage(all_candidate_paths: list[str]) -> bool:
    required_filenames = set(ALL_MYPY_CONFIG_FILENAMES)
    filenames_by_directory: dict[Path, set[str]] = {}
    for each_candidate_path in all_candidate_paths:
        candidate = Path(each_candidate_path)
        filenames_by_directory.setdefault(candidate.parent, set()).add(candidate.name)
    return bool(filenames_by_directory) and all(
        required_filenames.issubset(each_names)
        for each_names in filenames_by_directory.values()
    )


def _read_cached_config_entry(cached_entry: object) -> ConfigCacheEntry | None:
    if not isinstance(cached_entry, dict):
        return None
    cached_signature = cached_entry.get("signature")
    cached_config_path = cached_entry.get("config_path")
    raw_candidate_paths = cached_entry.get("candidate_paths")
    cached_content_digest = cached_entry.get("content_digest")
    if not isinstance(cached_signature, str):
        return None
    if cached_config_path is not None and not isinstance(cached_config_path, str):
        return None
    if cached_content_digest is not None and not isinstance(cached_content_digest, str):
        return None
    if not isinstance(raw_candidate_paths, list):
        return None
    all_candidate_paths: list[str] = []
    for each_candidate_path in raw_candidate_paths:
        if not isinstance(each_candidate_path, str):
            return None
        all_candidate_paths.append(each_candidate_path)
    if not all_candidate_paths:
        return None
    if not _has_complete_candidate_coverage(all_candidate_paths):
        return None
    if cached_config_path is not None and cached_config_path not in all_candidate_paths:
        return None
    return (
        cached_signature,
        cached_config_path,
        tuple(all_candidate_paths),
        cached_content_digest,
    )


def _serialize_config_cache_entry(cache_entry: ConfigCacheEntry) -> dict[str, object]:
    config_signature, config_path, all_candidate_paths, content_digest = cache_entry
    return {
        "signature": config_signature,
        "config_path": config_path,
        "candidate_paths": list(all_candidate_paths),
        "content_digest": content_digest,
    }


def _config_cache_key_for(target_file: Path) -> str:
    """Return the cache key for one file's config walk.

    The walk climbs the ancestors of the target file's own directory, so its
    result is determined by that directory, not by the shared project root. Two
    files in sibling subtrees under one git root each carry their own nearer
    ``[tool.mypy]`` config; keying the cache by the resolved target directory
    keeps each file's walk distinct so the first file checked does not seed the
    second file's config.

    Args:
        target_file: The Python file mypy will check.

    Returns:
        The resolved directory of the target file as the config-walk cache key.
    """
    return str(target_file.resolve().parent)


def discover_mypy_config(target_file: Path) -> Path | None:
    """Return the nearest ancestor mypy config file.

    In each directory up to the enclosing git root, ``mypy.ini`` wins, then
    ``.mypy.ini``, then a ``pyproject.toml`` with a ``[tool.mypy]`` table.

    Mypy applies a project's settings only when the config file
    is on its invocation path; handing the discovered config to mypy lets a
    check run from the repository root still honor the project's own import
    resolution settings (such as ``ignore_missing_imports``) for a module that
    imports its siblings by name. The discovered config is cached per target
    directory for the session, in process and in a session cache file, so a
    later edit of a file in the same directory reuses the result rather than
    walking ancestors again.

    Args:
        target_file: The Python file mypy will check; its directory keys the walk.

    Returns:
        The nearest ancestor mypy config file, or None when none exists
        between the file and its git root.
    """
    cache_key = _config_cache_key_for(target_file)
    cached_entry = _session_config_cache_by_target_directory.get(cache_key)
    if cached_entry is not None:
        config_search_signature = _configuration_metadata_signature(cached_entry[2])
        current_content_digest = _configuration_content_digest(cached_entry[1], cached_entry[2])
        is_content_unchanged = current_content_digest == cached_entry[3]
        if config_search_signature == cached_entry[0] and is_content_unchanged:
            cached_config_path = cached_entry[1]
            return Path(cached_config_path) if cached_config_path is not None else None
        all_candidate_paths = cached_entry[2]
        config_cache_path = _session_cache_path(MYPY_CONFIG_CACHE_FILENAME)
        persisted_cache = read_json_object(config_cache_path, encoding=CACHE_FILE_ENCODING) or {}
    else:
        config_cache_path = _session_cache_path(MYPY_CONFIG_CACHE_FILENAME)
        persisted_cache = read_json_object(config_cache_path, encoding=CACHE_FILE_ENCODING) or {}
        persisted_entry = _read_cached_config_entry(persisted_cache.get(cache_key))
        if persisted_entry is not None:
            config_search_signature = _configuration_metadata_signature(persisted_entry[2])
            current_content_digest = _configuration_content_digest(
                persisted_entry[1], persisted_entry[2]
            )
            is_content_unchanged = current_content_digest == persisted_entry[3]
            if config_search_signature == persisted_entry[0] and is_content_unchanged:
                _session_config_cache_by_target_directory[cache_key] = persisted_entry
                cached_config_path = persisted_entry[1]
                return Path(cached_config_path) if cached_config_path is not None else None
            all_candidate_paths = persisted_entry[2]
        else:
            all_candidate_paths = _config_candidate_paths(target_file)
            config_search_signature = _configuration_metadata_signature(all_candidate_paths)

    discovered_config = _walk_mypy_config(target_file)
    discovered_value = str(discovered_config) if discovered_config is not None else None
    content_digest = _configuration_content_digest(discovered_value, all_candidate_paths)
    refreshed_entry = (
        config_search_signature,
        discovered_value,
        all_candidate_paths,
        content_digest,
    )
    _session_config_cache_by_target_directory[cache_key] = refreshed_entry
    persisted_cache[cache_key] = _serialize_config_cache_entry(refreshed_entry)
    try:
        write_text_atomically(
            config_cache_path,
            json.dumps(persisted_cache),
            encoding=CACHE_FILE_ENCODING,
            temporary_prefix=f".{config_cache_path.name}-",
            temporary_suffix=ATOMIC_WRITE_TEMPORARY_SUFFIX,
            should_reap_orphans=True,
        )
    except OSError:
        pass
    return discovered_config


def _config_signature(mypy_config_file: Path | None) -> bytes:
    """Return a byte signature of the discovered mypy config's current contents.

    The signature folds the resolved config path and the config file's bytes
    into the content-hash cache key so a configuration relocation or change
    invalidates a previously recorded passing hash. An absent config
    contributes a fixed empty signature.

    Args:
        mypy_config_file: The discovered config path, or None when none exists.

    Returns:
        The resolved config path and bytes, or the path alone when the config
        cannot be read.
    """
    if mypy_config_file is None:
        return b""
    try:
        resolved_config_path = str(mypy_config_file.resolve())
    except (OSError, RuntimeError):
        resolved_config_path = str(mypy_config_file)
    resolved_config_path_bytes = resolved_config_path.encode(CACHE_FILE_ENCODING)
    try:
        config_bytes = mypy_config_file.read_bytes()
    except OSError:
        return resolved_config_path_bytes
    return resolved_config_path_bytes + b"\0" + config_bytes


def _composite_content_hash(target_file: str, mypy_config_file: Path | None) -> str | None:
    """Return a hash over the target file's bytes and its mypy config's bytes.

    Args:
        target_file: The absolute path of the file to type-check.
        mypy_config_file: The discovered mypy config path, or None.

    Returns:
        The combined hash, or None when the target file cannot be read.
    """
    try:
        file_bytes = Path(target_file).read_bytes()
    except OSError:
        return None
    hasher = hashlib.sha256()
    hasher.update(file_bytes)
    hasher.update(_config_signature(mypy_config_file))
    return hasher.hexdigest()


def _read_cached_passing_hash(target_file: str) -> str | None:
    content_hash_cache = (
        read_json_object(
            _session_cache_path(MYPY_CONTENT_HASH_CACHE_FILENAME),
            encoding=CACHE_FILE_ENCODING,
        )
        or {}
    )
    cached_hash = content_hash_cache.get(target_file)
    return cached_hash if isinstance(cached_hash, str) else None


def _record_passing_hash(target_file: str, content_hash: str) -> None:
    content_hash_cache_path = _session_cache_path(MYPY_CONTENT_HASH_CACHE_FILENAME)
    content_hash_cache = (
        read_json_object(content_hash_cache_path, encoding=CACHE_FILE_ENCODING) or {}
    )
    content_hash_cache[target_file] = content_hash
    try:
        write_text_atomically(
            content_hash_cache_path,
            json.dumps(content_hash_cache),
            encoding=CACHE_FILE_ENCODING,
            temporary_prefix=f".{content_hash_cache_path.name}-",
            temporary_suffix=ATOMIC_WRITE_TEMPORARY_SUFFIX,
            should_reap_orphans=True,
        )
    except OSError:
        pass


def build_mypy_command(relative_file_path: str, mypy_config_file: Path | None) -> list[str]:
    """Build the mypy command line for one file.

    Args:
        relative_file_path: The target file path relative to the project root.
        mypy_config_file: The ``mypy.ini``, ``.mypy.ini`` or ``pyproject.toml``
            to pass via ``--config-file``,
            or None to let mypy fall back to its own config discovery.

    Returns:
        The full mypy argument vector, including the interpreter prefix on
        Windows and the config file when one was discovered.
    """
    base_command = [sys.executable, "-m", "mypy"] if IS_WINDOWS else ["mypy"]

    config_arguments = (
        ["--config-file", str(mypy_config_file)] if mypy_config_file is not None else []
    )
    return (
        base_command
        + config_arguments
        + [
            "--no-error-summary",
            "--show-error-codes",
            "--no-color",
            relative_file_path,
        ]
    )


def project_relative_path(target_file: str, project_root: str) -> str:
    """Return *target_file* relative to *project_root*, or its absolute path.

    On Windows ``os.path.relpath`` raises ``ValueError`` when the two paths sit
    on different mounts (for example a ``Y:`` drive file against a project root
    that resolved to its backing UNC share), so no relative path can span them.
    The absolute target path is then handed to mypy unchanged, which accepts it.

    Args:
        target_file: The absolute path of the file to type-check.
        project_root: The directory mypy runs from.

    Returns:
        The path relative to *project_root* when one exists, otherwise the
        absolute path of *target_file*.
    """
    try:
        return os.path.relpath(target_file, project_root)
    except ValueError:
        return os.path.abspath(target_file)


def run_mypy(target_file: str, project_root: str) -> tuple[int, str]:
    """Run mypy on one file from the project root and return its result.

    The mypy run is skipped when a composite hash over the target file's bytes,
    resolved config path, and config bytes matches the hash recorded the last
    time mypy passed for that file. A source or configuration change then
    re-runs mypy, while the discovered config is reused from metadata cached by
    the target file's own directory.

    The composite hash covers the target file's own bytes, resolved config path,
    and config bytes, so the skip is blind to a cross-file change in a dependency:
    when a dependency is edited in a way that breaks this file's call site and
    this file is later rewritten to its prior passing content, the cached pass
    returns without re-running mypy. The post-write hook already type-checks only
    the single edited file, so a dependent is never re-checked on the
    dependency's own edit regardless of the cache; the cache adds only the
    identical-rewrite-under-unchanged-config skip on top of that existing
    single-file scope.

    Args:
        target_file: The absolute path of the file to type-check.
        project_root: The directory mypy runs from.

    Returns:
        The mypy exit code paired with its combined stdout and stderr text.
    """
    relative_file_path = project_relative_path(target_file, project_root)
    mypy_config_file = discover_mypy_config(Path(target_file))

    content_hash = _composite_content_hash(target_file, mypy_config_file)
    if content_hash is not None and content_hash == _read_cached_passing_hash(target_file):
        return CONTENT_HASH_CACHE_PASSING_EXIT_CODE, ""

    mypy_command = build_mypy_command(relative_file_path, mypy_config_file)

    completed_process = subprocess.run(
        mypy_command,
        check=False,
        capture_output=True,
        text=True,
        env=os.environ.copy(),
        timeout=MYPY_TIMEOUT_SECONDS,
        cwd=project_root,
        creationflags=hidden_window_creation_flags(),
    )

    stdout_output = completed_process.stdout.strip()
    stderr_output = completed_process.stderr.strip()
    combined_output = (
        f"{stdout_output}\n{stderr_output}".strip() if stderr_output else stdout_output
    )

    if (
        completed_process.returncode == CONTENT_HASH_CACHE_PASSING_EXIT_CODE
        and content_hash is not None
    ):
        _record_passing_hash(target_file, content_hash)

    return completed_process.returncode, combined_output


def extract_error_lines(mypy_output: str) -> list[str]:
    all_lines = mypy_output.strip().split("\n")
    return [each_line for each_line in all_lines if ": error:" in each_line]


def format_error_summary(all_error_lines: list[str]) -> str:
    displayed_errors = all_error_lines[:MAXIMUM_DISPLAYED_ERRORS]
    error_summary = "\n".join(f"  {each_line}" for each_line in displayed_errors)

    remaining_error_count = len(all_error_lines) - MAXIMUM_DISPLAYED_ERRORS
    if remaining_error_count > 0:
        error_summary += f"\n  ... and {remaining_error_count} more"

    return error_summary


def build_block_response(error_summary: str) -> dict[str, str | dict[str, str]]:
    return {
        "decision": "block",
        "reason": f"[MYPY] Type errors: {error_summary}",
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
        },
    }


def parse_file_path_from_stdin() -> str:
    try:
        hook_event = json.load(sys.stdin)
    except json.JSONDecodeError:
        return ""

    return hook_event.get("tool_input", {}).get("file_path", "")


def is_test_file(python_file: Path) -> bool:
    name_lower = python_file.name.lower()
    path_lower = str(python_file).lower()

    return any(
        each_pattern in name_lower or each_pattern in path_lower for each_pattern in SKIP_PATTERNS
    )


def main() -> None:
    target_file_path = parse_file_path_from_stdin()

    if not target_file_path:
        sys.exit(0)

    target_file = Path(target_file_path)

    if target_file.suffix.lower() != ".py":
        sys.exit(0)

    if is_test_file(target_file):
        sys.exit(0)

    if not target_file.exists():
        sys.exit(0)

    project_root = discover_project_root(target_file_path)
    if project_root is None:
        sys.exit(0)

    if not is_file_within_project(target_file_path, project_root):
        sys.exit(0)

    try:
        mypy_exit_code, mypy_output = run_mypy(target_file_path, str(project_root))
    except (subprocess.TimeoutExpired, FileNotFoundError):
        sys.exit(0)

    if mypy_exit_code == 0:
        sys.exit(0)

    all_error_lines = extract_error_lines(mypy_output)

    if not all_error_lines:
        sys.exit(0)

    error_summary = format_error_summary(all_error_lines)
    block_response = build_block_response(error_summary)
    log_hook_block(
        calling_hook_name="mypy_validator.py",
        hook_event="PostToolUse",
        block_reason=f"[MYPY] Type errors: {error_summary}",
        offending_input_preview=target_file_path,
    )
    print(json.dumps(block_response))
    sys.exit(0)


if __name__ == "__main__":
    main()
