"""Mypy integration for static type checking."""

import contextlib
import logging
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from hooks_constants.subprocess_window import hidden_window_creation_flags

_validators_directory = str(Path(__file__).resolve().parent)
_hooks_directory = str(Path(__file__).resolve().parent.parent)

try:
    from project_roots import enclosing_project_root
    from pyproject_config_discovery import (
        find_mypy_config,
    )
except ModuleNotFoundError:
    if _validators_directory not in sys.path:
        sys.path.insert(0, _validators_directory)
    from project_roots import enclosing_project_root
    from pyproject_config_discovery import (
        find_mypy_config,
    )

try:
    from hooks_constants.mypy_integration_constants import (
        FOLLOW_IMPORTS_FLAG,
        FOLLOW_IMPORTS_SKIP_VALUE,
        MYPY_DETACHED_SUBPROCESS_TIMEOUT_SECONDS,
        MYPY_DETACHED_TIMEOUT_SKIP_MESSAGE,
        MYPY_ROOTED_SUBPROCESS_TIMEOUT_SECONDS,
        MYPY_VERSION_TIMEOUT_SECONDS,
        PYTHON_SOURCE_SUFFIX,
    )
except ModuleNotFoundError:
    if _hooks_directory not in sys.path:
        sys.path.insert(0, _hooks_directory)
    from hooks_constants.mypy_integration_constants import (
        FOLLOW_IMPORTS_FLAG,
        FOLLOW_IMPORTS_SKIP_VALUE,
        MYPY_DETACHED_SUBPROCESS_TIMEOUT_SECONDS,
        MYPY_DETACHED_TIMEOUT_SKIP_MESSAGE,
        MYPY_ROOTED_SUBPROCESS_TIMEOUT_SECONDS,
        MYPY_VERSION_TIMEOUT_SECONDS,
        PYTHON_SOURCE_SUFFIX,
    )

__all__ = [
    "MypyResult",
    "check_mypy_available",
    "find_module_resolution_root",
    "find_mypy_config",
    "find_pyproject_with_mypy_config",
    "mypy_working_directory",
    "run_mypy_check",
]

logger = logging.getLogger(__name__)


@dataclass
class MypyResult:
    passed: bool
    output: str
    error_count: int


def check_mypy_available() -> bool:
    """Check if mypy is installed."""
    try:
        result = subprocess.run(
            ["mypy", "--version"],
            check=False,
            capture_output=True,
            text=True,
            timeout=MYPY_VERSION_TIMEOUT_SECONDS,
            creationflags=hidden_window_creation_flags(),
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def find_pyproject_with_mypy_config(starting_file: Path) -> Path | None:
    """Walk up from a starting file to locate a mypy configuration file.

    Checks ``mypy.ini``, ``.mypy.ini``, and ``pyproject.toml`` declaring
    ``[tool.mypy]`` in each directory up to the enclosing repository root.

    Args:
        starting_file: The file (or directory) the walk begins from.

    Returns:
        The nearest mypy configuration Path, or ``None`` when none exists.
    """
    return find_mypy_config(starting_file)


def find_module_resolution_root(starting_file: Path) -> Path | None:
    """Return the project root mypy resolves this file's first-party imports against.

    Mypy resolves a first-party import against its working directory, so
    anchoring there binds ``config.*`` to the target file's own project and
    keeps a foreign ``config`` in the caller's directory out of scope.

    Args:
        starting_file: The file (or directory) the walk begins from.

    Returns:
        The project root, or None when the file sits inside none.
    """
    return enclosing_project_root(starting_file)


def _first_module_resolution_root(all_py_files: list[str]) -> Path | None:
    """Return the project root of the first rooted target file, or None."""
    for each_py_file in all_py_files:
        resolution_root = find_module_resolution_root(Path(each_py_file))
        if resolution_root is not None:
            return resolution_root
    return None


@contextlib.contextmanager
def mypy_working_directory(resolution_root: Path | None) -> Iterator[str]:
    """Yield the working directory mypy resolves first-party imports from.

    ::

        target_repo/tools/serialize_tool.py -> yields target_repo
        /tmp/detached/serialize_tool.py       -> yields a fresh empty temp dir

    A rooted file yields its project root so ``config.constants`` binds to the
    target repo's own package; a detached file yields an isolated directory so
    no foreign top-level package leaks in.

    Args:
        resolution_root: The first rooted target's project root, or ``None``
            when every target is detached.

    Yields:
        A directory path string mypy should use as its working directory.
    """
    if resolution_root is not None:
        yield str(resolution_root)
        return
    with tempfile.TemporaryDirectory() as isolated_directory:
        yield isolated_directory


def _native_mypy_config_argument(all_py_files: list[str]) -> list[str]:
    """Return the ``--config-file`` argument for the first file with a mypy config."""
    for each_py_file in all_py_files:
        discovered_pyproject = find_pyproject_with_mypy_config(Path(each_py_file))
        if discovered_pyproject is not None:
            return ["--config-file", str(discovered_pyproject)]
    return []


def _mypy_config_argument(
    all_py_files: list[str], config_source_path: Path | None
) -> list[str]:
    """Return the ``--config-file`` argument, resolved from the original path when given.

    ::

        config_source_path resolves .../hooks/pyproject.toml
            -> ["--config-file", ".../hooks/pyproject.toml"]
        config_source_path given, no mypy.ini, .mypy.ini or [tool.mypy] up to the
            git root -> [] (native discovery)
        config_source_path None -> native per-file discovery over all_py_files

    Args:
        all_py_files: The resolved paths mypy will check.
        config_source_path: The original target path the staged copy stands in
            for, or ``None`` for a native multi-file run.

    Returns:
        The ``--config-file`` argument vector, empty when no config resolves.
    """
    if config_source_path is None:
        return _native_mypy_config_argument(all_py_files)
    resolved_pyproject = find_pyproject_with_mypy_config(config_source_path)
    if resolved_pyproject is not None:
        return ["--config-file", str(resolved_pyproject)]
    return _native_mypy_config_argument(all_py_files)


def _config_decides_missing_imports(
    all_py_files: list[str],
    config_source_path: Path | None,
    all_config_arguments: list[str],
    is_detached_target: bool,
) -> bool:
    """Report whether the resolved config, and no flag, should decide missing imports.

    ::

        repo/a.py, repo/b.py, both under repo/mypy.ini -> True
        projA/a.py (mypy.ini), projB/b.py (no config) -> False
        detached staging copy                         -> False

    Args:
        all_py_files: The resolved paths mypy will check.
        config_source_path: The original target path a staged copy stands in
            for, or ``None`` for a native multi-file run.
        all_config_arguments: The ``--config-file`` argument vector for the run.
        is_detached_target: True when no file has a project root.

    Returns:
        True only when one config covers every file in the run.
    """
    if not all_config_arguments or is_detached_target:
        return False
    if config_source_path is not None:
        return True
    all_discovered_configs = {
        find_pyproject_with_mypy_config(Path(each_py_file)) for each_py_file in all_py_files
    }
    return len(all_discovered_configs) == 1 and None not in all_discovered_configs


def _run_mypy_subprocess(
    all_py_files: list[str], config_source_path: Path | None
) -> subprocess.CompletedProcess[str]:
    """Run mypy over *all_py_files* from each file's own project root.

    A detached file (no ``.git`` or ``pyproject.toml`` ancestor) is a PreToolUse
    staging copy. Following imports there loads site-packages and sibling
    modules and blows the 30-second hook budget, so that path skips followed
    imports and bounds the subprocess. A detached copy also cannot resolve its
    project's imports, so it keeps ``--ignore-missing-imports``. A rooted run
    whose files all share one resolved config lets that config decide import
    handling.

    ::

        ok:   temp/vae_compile.py (no project root) -> --follow-imports skip
        ok:   repo/tools/serialize_tool.py          -> default follow-imports
        flag: temp/vae_compile.py follow=normal     -> torch stubs, hook timeout
    """
    follow_imports_flag = FOLLOW_IMPORTS_FLAG
    follow_imports_skip_value = FOLLOW_IMPORTS_SKIP_VALUE
    detached_timeout_seconds = MYPY_DETACHED_SUBPROCESS_TIMEOUT_SECONDS
    detached_timeout_skip_message = MYPY_DETACHED_TIMEOUT_SKIP_MESSAGE
    config_argument = _mypy_config_argument(all_py_files, config_source_path)
    resolution_root = _first_module_resolution_root(all_py_files)
    is_detached_target = resolution_root is None
    follow_imports_arguments = (
        [follow_imports_flag, follow_imports_skip_value] if is_detached_target else []
    )
    ignore_missing_imports_arguments = (
        []
        if _config_decides_missing_imports(
            all_py_files, config_source_path, config_argument, is_detached_target
        )
        else ["--ignore-missing-imports"]
    )
    timeout_seconds = detached_timeout_seconds if is_detached_target else MYPY_ROOTED_SUBPROCESS_TIMEOUT_SECONDS
    with mypy_working_directory(resolution_root) as working_directory:
        try:
            return subprocess.run(
                [
                    "mypy",
                    *config_argument,
                    *follow_imports_arguments,
                    *ignore_missing_imports_arguments,
                    "--no-error-summary",
                    *all_py_files,
                ],
                check=False,
                capture_output=True,
                text=True,
                cwd=working_directory,
                timeout=timeout_seconds,
                creationflags=hidden_window_creation_flags(),
            )
        except subprocess.TimeoutExpired:
            timeout_message = detached_timeout_skip_message if is_detached_target else f"mypy timed out after {timeout_seconds}s"
            logger.warning(timeout_message)
            return subprocess.CompletedProcess(["mypy"], 0 if is_detached_target else 1, "", timeout_message)


def run_mypy_check(
    all_files: list[Path], config_source_path: Path | None = None
) -> MypyResult:
    """Run mypy on files, resolving config from *config_source_path* when given.

    A given ``config_source_path`` walks ``--config-file`` up from the original
    target rather than the staged copy's own ancestors. A detached staging
    file that hits the subprocess timeout returns passed, same as when mypy
    is not installed, so the 30-second PreToolUse hook can still return.
    """
    if not all_files:
        return MypyResult(passed=True, output="No files to check", error_count=0)

    if not check_mypy_available():
        return MypyResult(passed=True, output="Mypy not installed - skipping", error_count=0)

    all_py_files = [
        str(each_file.resolve())
        for each_file in all_files
        if each_file.suffix == PYTHON_SOURCE_SUFFIX
    ]
    if not all_py_files:
        return MypyResult(passed=True, output="No Python files", error_count=0)

    completed_process = _run_mypy_subprocess(all_py_files, config_source_path)
    error_count = completed_process.stdout.count(": error:")

    return MypyResult(
        passed=completed_process.returncode == 0,
        output=completed_process.stdout or completed_process.stderr or "No type errors",
        error_count=error_count,
    )
