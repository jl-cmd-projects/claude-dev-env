"""Tests for the shared pyproject config-discovery walk-up primitive.

The primitive walks up from a starting path and returns the first pyproject.toml
whose ``[tool.<name>]`` table exists, so each tool matches only a config that
actually configures it — a mypy-only pyproject is no ruff config.
"""

from pathlib import Path

from hooks_constants.pyproject_config_discovery_constants import (
    MYPY_TOOL_TABLE_NAME,
    RUFF_TOOL_TABLE_NAME,
)

from .pyproject_config_discovery import (
    ancestor_directories,
    find_mypy_config,
    find_pyproject_configuring_tool,
    find_ruff_config,
)


def test_ancestor_directories_lists_directory_then_parents_nearest_first(
    tmp_path: Path,
) -> None:
    nested_directory = tmp_path / "outer" / "inner"
    nested_directory.mkdir(parents=True)
    nested_file = nested_directory / "module.py"
    nested_file.write_text("sample_number: int = 1\n", encoding="utf-8")

    walked = ancestor_directories(nested_file)

    assert walked[0] == nested_directory.resolve()
    assert walked[1] == (tmp_path / "outer").resolve()


def test_find_pyproject_configuring_tool_returns_table_owning_pyproject(
    tmp_path: Path,
) -> None:
    project_root = tmp_path / "project"
    nested_directory = project_root / "src" / "deep"
    nested_directory.mkdir(parents=True)
    owning_pyproject = project_root / "pyproject.toml"
    owning_pyproject.write_text("[tool.ruff.lint]\nselect = ['B']\n", encoding="utf-8")
    target_file = nested_directory / "module.py"

    found = find_pyproject_configuring_tool(target_file, RUFF_TOOL_TABLE_NAME)

    assert found == owning_pyproject


def test_find_pyproject_configuring_tool_skips_pyproject_without_the_table(
    tmp_path: Path,
) -> None:
    outer_root = tmp_path / "outer"
    inner_root = outer_root / "inner"
    inner_root.mkdir(parents=True)
    outer_pyproject = outer_root / "pyproject.toml"
    outer_pyproject.write_text("[tool.mypy]\nignore_missing_imports = true\n", encoding="utf-8")
    (inner_root / "pyproject.toml").write_text("[project]\nname = 'inner'\n", encoding="utf-8")
    target_file = inner_root / "module.py"

    found = find_pyproject_configuring_tool(target_file, MYPY_TOOL_TABLE_NAME)

    assert found == outer_pyproject


def test_find_pyproject_configuring_tool_is_table_specific(tmp_path: Path) -> None:
    project_root = tmp_path / "mypy_only"
    project_root.mkdir()
    (project_root / "pyproject.toml").write_text(
        "[tool.mypy]\nignore_missing_imports = true\n", encoding="utf-8"
    )
    target_file = project_root / "module.py"

    assert find_pyproject_configuring_tool(target_file, MYPY_TOOL_TABLE_NAME) is not None
    assert find_pyproject_configuring_tool(target_file, RUFF_TOOL_TABLE_NAME) is None


def test_find_pyproject_configuring_tool_returns_none_when_no_match(tmp_path: Path) -> None:
    isolated_directory = tmp_path / "isolated"
    isolated_directory.mkdir()
    target_file = isolated_directory / "module.py"

    assert find_pyproject_configuring_tool(target_file, RUFF_TOOL_TABLE_NAME) is None


def test_find_pyproject_configuring_tool_treats_malformed_toml_as_no_match(
    tmp_path: Path,
) -> None:
    project_root = tmp_path / "broken"
    project_root.mkdir()
    (project_root / "pyproject.toml").write_text("[tool.ruff\nbroken = true\n", encoding="utf-8")
    target_file = project_root / "module.py"

    assert find_pyproject_configuring_tool(target_file, RUFF_TOOL_TABLE_NAME) is None


def test_find_mypy_config_respects_precedence_mypy_ini_over_dot_mypy_ini_over_pyproject(
    tmp_path: Path,
) -> None:
    project_root = tmp_path / "mypy_precedence"
    nested_dir = project_root / "pkg"
    nested_dir.mkdir(parents=True)
    target_file = nested_dir / "module.py"
    pyproject = project_root / "pyproject.toml"
    dot_mypy_ini = project_root / ".mypy.ini"
    mypy_ini = project_root / "mypy.ini"

    pyproject.write_text("[tool.mypy]\npython_version = '3.12'\n", encoding="utf-8")
    assert find_mypy_config(target_file) == pyproject

    dot_mypy_ini.write_text("﻿[mypy]\npython_version = 3.12\n", encoding="utf-8")
    assert find_mypy_config(target_file) == dot_mypy_ini

    mypy_ini.write_text("[mypy]\npython_version = 3.12\n", encoding="utf-8")
    assert find_mypy_config(target_file) == mypy_ini


def test_find_mypy_config_stops_at_git_root_and_does_not_leak_parent_dot_mypy_ini(
    tmp_path: Path,
) -> None:
    parent_home = tmp_path / "home"
    repo_root = parent_home / "repo"
    (repo_root / ".git").mkdir(parents=True)
    (parent_home / ".mypy.ini").write_text("[mypy]\nmypy_path = .\n", encoding="utf-8")
    target_file = repo_root / "pkg" / "module.py"
    target_file.parent.mkdir(parents=True)

    assert find_mypy_config(target_file) is None

    repo_ini = repo_root / "mypy.ini"
    repo_ini.write_text("[mypy]\ndisallow_untyped_defs = 1\n", encoding="utf-8")
    assert find_mypy_config(target_file) == repo_ini


def test_find_ruff_config_respects_precedence_dot_ruff_toml_over_ruff_toml_over_pyproject(
    tmp_path: Path,
) -> None:
    project_root = tmp_path / "ruff_precedence"
    nested_dir = project_root / "pkg"
    nested_dir.mkdir(parents=True)
    target_file = nested_dir / "module.py"
    pyproject = project_root / "pyproject.toml"
    ruff_toml = project_root / "ruff.toml"
    dot_ruff_toml = project_root / ".ruff.toml"

    pyproject.write_text("[tool.ruff.lint]\nselect = ['B']\n", encoding="utf-8")
    assert find_ruff_config(target_file) == pyproject

    ruff_toml.write_text("[lint]\nselect = ['B']\n", encoding="utf-8")
    assert find_ruff_config(target_file) == ruff_toml

    dot_ruff_toml.write_text("﻿[lint]\nselect = ['B']\n", encoding="utf-8")
    assert find_ruff_config(target_file) == dot_ruff_toml


def test_find_ruff_config_skips_malformed_ruff_toml_and_falls_back_to_ancestor(
    tmp_path: Path,
) -> None:
    outer_root = tmp_path / "outer"
    inner_root = outer_root / "inner"
    inner_root.mkdir(parents=True)
    outer_ruff = outer_root / "ruff.toml"
    outer_ruff.write_text("[lint]\nselect = ['B']\n", encoding="utf-8")
    (inner_root / "ruff.toml").write_text("[lint\nbroken = 1\n", encoding="utf-8")
    target_file = inner_root / "module.py"

    assert find_ruff_config(target_file) == outer_ruff


def test_find_mypy_config_stops_at_a_worktree_git_file_but_ruff_climbs_on(tmp_path: Path) -> None:
    parent_root = tmp_path / "parent"
    parent_root.mkdir()
    (parent_root / "mypy.ini").write_text("[mypy]\nstrict = True\n", encoding="utf-8")
    parent_ruff = parent_root / "ruff.toml"
    parent_ruff.write_text("line-length = 120\n", encoding="utf-8")
    worktree_root = parent_root / "worktrees" / "feat"
    worktree_root.mkdir(parents=True)
    (worktree_root / ".git").write_text("gitdir: ../../.git/worktrees/feat\n", encoding="utf-8")
    target_file = worktree_root / "a.py"

    assert find_mypy_config(target_file) is None
    assert find_ruff_config(target_file) == parent_ruff


def test_find_mypy_config_takes_an_ini_with_only_module_sections(tmp_path: Path) -> None:
    project_root = tmp_path / "module_sections_only"
    project_root.mkdir()
    (project_root / "mypy.ini").write_text(
        "[mypy-requests.*]\nignore_missing_imports = True\n", encoding="utf-8"
    )
    (project_root / "pyproject.toml").write_text("[tool.mypy]\nstrict = true\n", encoding="utf-8")

    assert find_mypy_config(project_root / "module.py") == project_root / "mypy.ini"


def test_find_ruff_config_climbs_past_the_git_root_like_ruff(tmp_path: Path) -> None:
    workspace = tmp_path / "work"
    repo_root = workspace / "proj"
    (repo_root / ".git").mkdir(parents=True)
    workspace_ruff = workspace / "ruff.toml"
    workspace_ruff.write_text("line-length = 120\n", encoding="utf-8")

    assert find_ruff_config(repo_root / "pkg" / "module.py") == workspace_ruff
