#!/usr/bin/env python3

"""Format eligible newly written source files without blocking the write."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

_subprocess_window_hooks_directory = str(Path(__file__).resolve().parents[2] / "hooks")
if _subprocess_window_hooks_directory not in sys.path:
    sys.path.append(_subprocess_window_hooks_directory)

from hooks_constants.post_tool_use_context import write_post_tool_use_context_to_stdout
from hooks_constants.subprocess_window import hidden_window_creation_flags

PYTHON_EXTENSIONS = frozenset({".py"})
JS_EXTENSIONS = frozenset({".js", ".ts", ".tsx", ".jsx", ".mjs", ".cjs"})
JSON_EXTENSIONS = frozenset({".json"})
PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOKS_DIR = os.path.join(PLUGIN_ROOT, "hooks") + os.sep
PYTHON_FORMAT_TIMEOUT_SECONDS = 12
JS_FORMAT_TIMEOUT_SECONDS = 30
GIT_LS_FILES_TIMEOUT_SECONDS = 15
GIT_LS_FILES_UNTRACKED_EXIT_CODE = 1
REPOSITORY_ENTRY_NAME = ".git"
PRETTIER_IGNORE_NAME = ".prettierignore"
WRITE_TOOL_NAME = "Write"
PYTHON_FORMATTER_NAME = "python"
PRETTIER_FORMATTER_NAME = "prettier"
NPX_EXECUTABLE = "npx.cmd" if os.name == "nt" else "npx"
FORMATTER_DIAGNOSTIC_TEMPLATE = "auto-formatter: %s: %s\n"
FORMATTER_DIAGNOSTIC_SEPARATOR = "\n"
FORMATTER_TIMEOUT_DIAGNOSTIC_TEMPLATE = "auto-formatter: %s timed out after %d seconds\n"
REFORMATTED_FILE_NOTE = (
    "The auto-formatter changed {file} after your Write. Its layout may differ from "
    "what you wrote, and unused Python imports may be gone. Read the file before you edit it."
)
PRETTIER_CONFIG_NAMES = frozenset(
    {
        ".prettierrc",
        ".prettierrc.json",
        ".prettierrc.yml",
        ".prettierrc.yaml",
        ".prettierrc.js",
        ".prettierrc.cjs",
        ".prettierrc.mjs",
        ".prettierrc.toml",
        "prettier.config.js",
        "prettier.config.cjs",
        "prettier.config.mjs",
    }
)


def _holds_prettier_config(folder: Path) -> bool:
    return any((folder / each_config_name).exists() for each_config_name in PRETTIER_CONFIG_NAMES)


def has_prettier_config(file_path: str) -> bool:
    return any(map(_holds_prettier_config, Path(file_path).resolve().parents))


def prettier_working_directory(file_path: str) -> Path:
    """Return the folder prettier runs from for one file.

    Prettier reads ``.prettierignore`` from its working folder, and npx looks for
    the project's own prettier from there upward. The search stops at the
    repository root::

        repo/.prettierignore, repo/web/.prettierrc  ->  repo
        repo/web/.prettierrc, no ignore file        ->  repo/web
        a config above repo, no ignore file         ->  repo

    Args:
        file_path: The file prettier formats.

    Returns:
        The nearest folder with an ignore file, else the nearest with a prettier
        config, else the repository root. Outside a repository with neither, the
        file's own folder.
    """
    all_folders = Path(file_path).resolve().parents
    config_folder: Path | None = None
    for each_folder in all_folders:
        if (each_folder / PRETTIER_IGNORE_NAME).exists():
            return each_folder
        if config_folder is None and _holds_prettier_config(each_folder):
            config_folder = each_folder
        if (each_folder / REPOSITORY_ENTRY_NAME).exists():
            return config_folder or each_folder
    return config_folder or all_folders[0]


def budgeted_python_format_seconds() -> int:
    """Return the wall-clock budget for the two-subprocess happy path.

    The fix loop breaks on the first command that runs — whether it returns zero
    or non-zero — or on a timeout, and continues to the next command only when a
    command is missing (FileNotFoundError). The format loop breaks only on a
    returncode of zero or on a timeout, and continues on a non-zero return or a
    missing command. The common case spends one fix subprocess plus one format
    subprocess. This is a budget for that assumed path, not a guaranteed upper
    bound: when commands are missing or time out the loops can spend more than
    this budget.
    """
    return PYTHON_FORMAT_TIMEOUT_SECONDS * 2


def is_untracked_in_git(file_path: str) -> bool:
    """Check if file is untracked (brand new) by git.

    A folder outside any repository makes git exit 128, which is not untracked.
    """
    containing_directory = str(Path(file_path).parent)
    try:
        git_check = subprocess.run(
            ["git", "ls-files", "--error-unmatch", file_path],
            check=False,
            capture_output=True,
            text=True,
            cwd=containing_directory,
            timeout=GIT_LS_FILES_TIMEOUT_SECONDS,
            env=_build_git_command_environment(),
            creationflags=hidden_window_creation_flags(),
        )
        return git_check.returncode == GIT_LS_FILES_UNTRACKED_EXIT_CODE
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def _build_git_command_environment() -> dict[str, str]:
    return {
        each_name: each_value
        for each_name, each_value in os.environ.items()
        if not each_name.upper().startswith("GIT_")
    }


def _is_path_under_directory(candidate_path: str, directory_path: str) -> bool:
    try:
        return os.path.commonpath((candidate_path, directory_path)) == directory_path
    except ValueError:
        return False


def is_protected_path(file_path: str) -> bool:
    lexical_hooks_directory = os.path.normcase(os.path.abspath(HOOKS_DIR))
    lexical_candidate_path = os.path.normcase(os.path.abspath(file_path))
    resolved_hooks_directory = os.path.normcase(os.path.realpath(HOOKS_DIR))
    resolved_candidate_path = os.path.normcase(os.path.realpath(file_path))
    return _is_path_under_directory(
        lexical_candidate_path, lexical_hooks_directory
    ) or _is_path_under_directory(resolved_candidate_path, resolved_hooks_directory)


def formatter_name_for_path(file_path: str) -> str | None:
    suffix = Path(file_path).suffix.lower()
    if suffix in PYTHON_EXTENSIONS:
        return PYTHON_FORMATTER_NAME
    if suffix in JS_EXTENSIONS or suffix in JSON_EXTENSIONS:
        if has_prettier_config(file_path):
            return PRETTIER_FORMATTER_NAME
    return None


def is_formatter_eligible(tool_name: str, file_path: str) -> bool:
    if tool_name != WRITE_TOOL_NAME or not file_path:
        return False
    if is_protected_path(file_path) or not is_untracked_in_git(file_path):
        return False
    return formatter_name_for_path(file_path) is not None


def _write_command_diagnostic(file_path: str, command: list[str], diagnostic_text: str) -> None:
    normalized_diagnostic = diagnostic_text.strip()
    if not normalized_diagnostic:
        return
    command_text = " ".join(command)
    sys.stderr.write(
        FORMATTER_DIAGNOSTIC_TEMPLATE % (file_path, f"{command_text}: {normalized_diagnostic}")
    )


def _combine_command_diagnostics(
    completed_process: subprocess.CompletedProcess[str],
) -> str:
    all_diagnostics = [
        each_stream.strip()
        for each_stream in (completed_process.stdout, completed_process.stderr)
        if each_stream
    ]
    return FORMATTER_DIAGNOSTIC_SEPARATOR.join(all_diagnostics)


def _run_command(
    command: list[str],
    file_path: str,
    timeout_seconds: int,
    working_directory: Path | None = None,
) -> tuple[subprocess.CompletedProcess[str] | None, bool]:
    try:
        completed_process = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            cwd=working_directory,
            creationflags=hidden_window_creation_flags(),
        )
    except FileNotFoundError:
        return None, False
    except subprocess.TimeoutExpired:
        sys.stderr.write(FORMATTER_TIMEOUT_DIAGNOSTIC_TEMPLATE % (file_path, timeout_seconds))
        return None, True

    if completed_process.returncode != 0:
        _write_command_diagnostic(
            file_path,
            command,
            _combine_command_diagnostics(completed_process),
        )
    return completed_process, False


def _run_python_fix_commands(file_path: str) -> None:
    all_fix_commands = [
        ["ruff", "check", "--fix", file_path],
        [sys.executable, "-m", "ruff", "check", "--fix", file_path],
    ]
    for each_command in all_fix_commands:
        completed_process, did_timeout = _run_command(
            each_command, file_path, PYTHON_FORMAT_TIMEOUT_SECONDS
        )
        if did_timeout or completed_process is not None:
            return


def _run_python_format_commands(file_path: str) -> None:
    all_format_commands = [
        ["ruff", "format", file_path],
        [sys.executable, "-m", "ruff", "format", file_path],
        ["black", file_path],
        [sys.executable, "-m", "black", file_path],
    ]
    for each_command in all_format_commands:
        completed_process, did_timeout = _run_command(
            each_command, file_path, PYTHON_FORMAT_TIMEOUT_SECONDS
        )
        if did_timeout:
            return
        if completed_process is not None and completed_process.returncode == 0:
            return


def _run_prettier(file_path: str) -> None:
    prettier_command = [
        NPX_EXECUTABLE,
        "--yes",
        "prettier",
        "--write",
        os.path.realpath(file_path),
    ]
    _run_command(
        prettier_command,
        file_path,
        JS_FORMAT_TIMEOUT_SECONDS,
        working_directory=prettier_working_directory(file_path),
    )


def run_eligible_formatter(file_path: str) -> None:
    formatter_name = formatter_name_for_path(file_path)
    if formatter_name == PYTHON_FORMATTER_NAME:
        _run_python_fix_commands(file_path)
        _run_python_format_commands(file_path)
        return
    if formatter_name == PRETTIER_FORMATTER_NAME:
        _run_prettier(file_path)


def _read_hook_input() -> dict[str, object] | None:
    try:
        parsed_input = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(parsed_input, dict):
        return None
    return parsed_input


def _read_string_field(field_source: Mapping[str, object], field_name: str) -> str:
    field_value = field_source.get(field_name)
    return field_value if isinstance(field_value, str) else ""


def _read_hook_file_path(hook_input: Mapping[str, object]) -> str:
    tool_input = hook_input.get("tool_input")
    if not isinstance(tool_input, dict):
        return ""
    return _read_string_field(tool_input, "file_path")


def _read_file_bytes(file_path: str) -> bytes | None:
    try:
        return Path(file_path).read_bytes()
    except OSError:
        return None


def main() -> None:
    hook_input = _read_hook_input()
    if hook_input is None:
        return

    tool_name = _read_string_field(hook_input, "tool_name")
    file_path = _read_hook_file_path(hook_input)
    if not is_formatter_eligible(tool_name, file_path):
        return
    written_bytes = _read_file_bytes(file_path)
    run_eligible_formatter(file_path)
    if _read_file_bytes(file_path) != written_bytes:
        write_post_tool_use_context_to_stdout(REFORMATTED_FILE_NOTE.format(file=file_path))


if __name__ == "__main__":
    main()
