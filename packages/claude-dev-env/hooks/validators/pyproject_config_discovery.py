"""Resolve a validator's config file by walking up from an original path.

A staged temp copy has no config in its own ancestors, so ruff and mypy would
discover nothing there. This walk starts from the ORIGINAL target path and
resolves tool configs in standard precedence order:

- Mypy: ``mypy.ini`` > ``.mypy.ini`` > ``pyproject.toml`` with ``[tool.mypy]``
- Ruff: ``.ruff.toml`` > ``ruff.toml`` > ``pyproject.toml`` with ``[tool.ruff]``
"""

import configparser
import sys
import tomllib
from pathlib import Path

_validators_directory = str(Path(__file__).resolve().parent)
_hooks_directory = str(Path(__file__).resolve().parent.parent)

try:
    from system_temporary_roots import enclosing_system_temporary_root
except ModuleNotFoundError:
    if _validators_directory not in sys.path:
        sys.path.insert(0, _validators_directory)
    from system_temporary_roots import enclosing_system_temporary_root

try:
    from hooks_constants.mypy_integration_constants import (
        GIT_DIRECTORY_NAME,
        PYPROJECT_FILENAME,
    )
    from hooks_constants.pyproject_config_discovery_constants import (
        ALL_MYPY_INI_FILENAMES,
        ALL_RUFF_TOML_FILENAMES,
        CONFIG_FILE_ENCODING,
        MYPY_TOOL_TABLE_NAME,
        RUFF_TOOL_TABLE_NAME,
        TOOL_TABLE_KEY,
    )
except ModuleNotFoundError:
    if _hooks_directory not in sys.path:
        sys.path.insert(0, _hooks_directory)
    from hooks_constants.mypy_integration_constants import (
        GIT_DIRECTORY_NAME,
        PYPROJECT_FILENAME,
    )
    from hooks_constants.pyproject_config_discovery_constants import (
        ALL_MYPY_INI_FILENAMES,
        ALL_RUFF_TOML_FILENAMES,
        CONFIG_FILE_ENCODING,
        MYPY_TOOL_TABLE_NAME,
        RUFF_TOOL_TABLE_NAME,
        TOOL_TABLE_KEY,
    )


def ancestor_directories(starting_file: Path) -> list[Path]:
    """Return *starting_file*'s directory and every parent, nearest first.

    ::

        repo/pkg/mod.py -> [repo/pkg, repo, ... , filesystem root]
        repo/pkg/       -> [repo/pkg, repo, ... , filesystem root]

    A file resolves to its containing directory; a directory resolves to itself,
    so both callers start the walk from the same first candidate.

    Args:
        starting_file: The file (or directory) the walk begins from.

    Returns:
        The resolved starting directory followed by each of its parents.
    """
    resolved_starting_file = starting_file.resolve()
    walk_origin = (
        resolved_starting_file.parent
        if resolved_starting_file.is_file()
        else resolved_starting_file
    )
    return [walk_origin, *walk_origin.parents]


def _bounded_ancestor_directories(starting_file: Path, *, stops_at_git_root: bool) -> list[Path]:
    """Return ancestor directories up to the system temp boundary, and the git root when asked.

    ::

        stops_at_git_root=True,  repo/.git/ (directory)            -> the walk stops at repo
        stops_at_git_root=True,  mono/libs/x/.git (submodule file) -> the walk climbs on to mono
        stops_at_git_root=False, repo/.git/                         -> the walk climbs past repo

    Mypy reads no config above the project, so its walk stops at the git root.
    Ruff searches every parent directory, so its walk does not. A submodule or
    linked worktree keeps a ``.git`` file, so only a ``.git`` directory ends the walk.
    """
    enclosing_temporary_root = enclosing_system_temporary_root(starting_file)
    bounded: list[Path] = []
    for each_candidate_directory in ancestor_directories(starting_file):
        if enclosing_temporary_root is not None and each_candidate_directory == enclosing_temporary_root:
            break
        bounded.append(each_candidate_directory)
        if stops_at_git_root and (each_candidate_directory / GIT_DIRECTORY_NAME).is_dir():
            break
    return bounded


def _pyproject_configures_tool(pyproject_path: Path, tool_table_name: str) -> bool:
    """Return whether *pyproject_path* declares a ``[tool.<tool_table_name>]`` table.

    A malformed or unreadable file counts as no match, so a broken pyproject
    never shadows a valid config further up the tree.

    Args:
        pyproject_path: The candidate pyproject.toml to parse.
        tool_table_name: The tool's table name below ``[tool]`` (for example ``ruff``).

    Returns:
        Whether the parsed file holds ``[tool.<tool_table_name>]``.
    """
    try:
        raw_text = pyproject_path.read_text(encoding=CONFIG_FILE_ENCODING)
        parsed_toml = tomllib.loads(raw_text)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return False
    tool_table = parsed_toml.get(TOOL_TABLE_KEY, {})
    return isinstance(tool_table, dict) and tool_table_name in tool_table


def _ini_file_is_readable(ini_path: Path) -> bool:
    """Return whether *ini_path* parses as an INI file.

    Mypy uses a ``mypy.ini`` or ``.mypy.ini`` whatever its sections hold, so a
    file with only ``[mypy-<module>]`` sections still counts.
    """
    parser = configparser.ConfigParser(interpolation=None)
    try:
        raw_text = ini_path.read_text(encoding=CONFIG_FILE_ENCODING)
        parser.read_string(raw_text)
    except (OSError, UnicodeDecodeError, configparser.Error):
        return False
    return True


def _toml_file_is_readable(toml_path: Path) -> bool:
    """Return whether *toml_path* is a readable, syntactically valid TOML document."""
    try:
        raw_text = toml_path.read_text(encoding=CONFIG_FILE_ENCODING)
        tomllib.loads(raw_text)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return False
    return True


def find_pyproject_configuring_tool(starting_file: Path, tool_table_name: str) -> Path | None:
    """Walk up from *starting_file* to the first pyproject.toml configuring a tool.

    The walk skips a pyproject.toml that does not declare the tool's table, so an
    unrelated package config does not shadow a config that configures the tool
    further up the tree.

    Args:
        starting_file: The file (or directory) the walk begins from — the
            original target path, not the staged temp copy.
        tool_table_name: The tool's table name below ``[tool]`` (for example ``ruff``).

    Returns:
        The first ``pyproject.toml`` Path that declares ``[tool.<tool_table_name>]``,
        or ``None`` when no such file exists up to the system temp boundary.
    """
    for each_candidate_directory in _bounded_ancestor_directories(starting_file, stops_at_git_root=False):
        candidate_pyproject = each_candidate_directory / PYPROJECT_FILENAME
        if candidate_pyproject.is_file() and _pyproject_configures_tool(
            candidate_pyproject, tool_table_name
        ):
            return candidate_pyproject
    return None


def _mypy_config_in_directory(candidate_directory: Path) -> Path | None:
    """Return the highest-precedence mypy config inside *candidate_directory*."""
    for each_ini_name in ALL_MYPY_INI_FILENAMES:
        candidate_ini = candidate_directory / each_ini_name
        if candidate_ini.is_file() and _ini_file_is_readable(candidate_ini):
            return candidate_ini
    candidate_pyproject = candidate_directory / PYPROJECT_FILENAME
    if candidate_pyproject.is_file() and _pyproject_configures_tool(
        candidate_pyproject, MYPY_TOOL_TABLE_NAME
    ):
        return candidate_pyproject
    return None


def find_mypy_config(starting_file: Path) -> Path | None:
    """Walk up from *starting_file* to the nearest mypy configuration file.

    In each directory up to the enclosing git root (or temp boundary), checks
    ``mypy.ini``, then ``.mypy.ini``, then ``pyproject.toml`` declaring
    ``[tool.mypy]``.
    """
    for each_candidate_directory in _bounded_ancestor_directories(starting_file, stops_at_git_root=True):
        discovered = _mypy_config_in_directory(each_candidate_directory)
        if discovered is not None:
            return discovered
    return None


def _ruff_config_in_directory(candidate_directory: Path) -> Path | None:
    """Return the highest-precedence ruff config inside *candidate_directory*."""
    for each_ruff_name in ALL_RUFF_TOML_FILENAMES:
        candidate_ruff = candidate_directory / each_ruff_name
        if candidate_ruff.is_file() and _toml_file_is_readable(candidate_ruff):
            return candidate_ruff
    candidate_pyproject = candidate_directory / PYPROJECT_FILENAME
    if candidate_pyproject.is_file() and _pyproject_configures_tool(
        candidate_pyproject, RUFF_TOOL_TABLE_NAME
    ):
        return candidate_pyproject
    return None


def find_ruff_config(starting_file: Path) -> Path | None:
    """Walk up from *starting_file* to the nearest ruff configuration file.

    In each directory up to the system temp boundary, checks ``.ruff.toml``,
    then ``ruff.toml``, then ``pyproject.toml`` declaring ``[tool.ruff]``.
    Ruff itself searches past the git root, so this walk does too.
    """
    for each_candidate_directory in _bounded_ancestor_directories(starting_file, stops_at_git_root=False):
        discovered = _ruff_config_in_directory(each_candidate_directory)
        if discovered is not None:
            return discovered
    return None
