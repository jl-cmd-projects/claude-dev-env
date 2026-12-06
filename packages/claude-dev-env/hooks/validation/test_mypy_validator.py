"""Behavior tests for the mypy_validator config-discovery fix and caching.

The hook runs mypy from the project root, so without handing mypy the project's
own ``[tool.mypy]`` config a module that imports its siblings by name draws a
spurious ``import-not-found`` error. These tests drive the real production
functions: ``discover_mypy_config`` walks up to the nearest configuring
``pyproject.toml`` and ``run_mypy`` passes it through so the project's
``ignore_missing_imports`` setting applies.

The caching tests drive the real per-session caches: the config-walk cache that
keeps ``discover_mypy_config`` from walking ancestors twice under one project
root, and the content-hash cache that lets a clean file's mypy run be skipped
while a changed file still re-runs. Both run through the production path with
the cache directory redirected to a temporary directory.
"""

import importlib.util
import io
import json
import os
import sys
from pathlib import Path
from types import ModuleType

import pytest

HOOK_PATH = Path(__file__).resolve().parent / "mypy_validator.py"

MODULE_WITH_SIBLING_IMPORT = (
    "from sibling_only_resolvable_at_runtime import value\n\nx: int = value\n"
)
TOOL_MYPY_PYPROJECT = "[tool.mypy]\nignore_missing_imports = true\n"
NON_MYPY_PYPROJECT = "[tool.ruff]\nline-length = 100\n"

CLEAN_MODULE_SOURCE = "value: int = 1\n"
TYPE_ERROR_MODULE_SOURCE = 'value: int = "not an integer"\n'

UNTYPED_DEF_MODULE_SOURCE = "def passthrough(supplied):\n    return supplied\n"
LOOSE_TOOL_MYPY_PYPROJECT = "[tool.mypy]\nignore_missing_imports = true\n"
STRICT_TOOL_MYPY_PYPROJECT = (
    "[tool.mypy]\nignore_missing_imports = true\ndisallow_untyped_defs = true\n"
)
SAME_SIZE_LOOSE_TOOL_MYPY_PYPROJECT = "[tool.mypy]\ndisallow_any_generics = false\n"
SAME_SIZE_STRICT_TOOL_MYPY_PYPROJECT = "[tool.mypy]\ndisallow_any_generics = true \n"
UNCHECKED_GENERIC_MODULE_SOURCE = "values: list = []\n"
SAME_SIZE_NON_MYPY_PYPROJECT = "[tool.ruff]\nline-length = 100\n#123456789\n"
SAME_SIZE_STRICT_MYPY_PYPROJECT = "[tool.mypy]\ndisallow_untyped_defs = true\n"


def _load_validator() -> ModuleType:
    spec = importlib.util.spec_from_file_location("mypy_validator_under_test", HOOK_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_type_error_block_uses_hook_reply_without_notification(
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    validator = _load_validator()
    project_root = tmp_path_factory.mktemp("blocked_project")
    target_file = project_root / "typed_module.py"
    target_file.write_text(TYPE_ERROR_MODULE_SOURCE, encoding="utf-8")
    all_touched_names: list[str] = []

    class RecordingNotificationModule(ModuleType):
        def __getattr__(self, attribute_name: str) -> object:
            if not attribute_name.startswith("__"):
                all_touched_names.append(attribute_name)
            return lambda *_arguments, **_options: False

    monkeypatch.setitem(sys.modules, "notification_utils", RecordingNotificationModule("notification_utils"))
    monkeypatch.setattr(validator, "discover_project_root", lambda _target: project_root)
    monkeypatch.setattr(
        validator,
        "run_mypy",
        lambda _target, _root: (1, f"{target_file}:1: error: Incompatible types\n"),
    )
    monkeypatch.setattr(validator, "log_hook_block", lambda **_details: None)
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps({"tool_input": {"file_path": str(target_file)}}))
    )

    with pytest.raises(SystemExit):
        validator.main()

    assert json.loads(capsys.readouterr().out)["decision"] == "block"
    assert all_touched_names == []


@pytest.fixture(autouse=True)
def isolate_cache_directory(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    isolated_cache_directory = tmp_path_factory.mktemp("mypy-validator-cache")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "isolated-test-session")
    monkeypatch.setattr(
        "hooks_constants.mypy_validator_cache_constants.HOOK_STATE_CACHE_DIRECTORY",
        str(isolated_cache_directory),
        raising=True,
    )


def test_discover_mypy_config_finds_nearest_tool_mypy_pyproject(tmp_path: Path) -> None:
    validator = _load_validator()
    (tmp_path / "pyproject.toml").write_text(TOOL_MYPY_PYPROJECT, encoding="utf-8")
    nested_module = tmp_path / "package" / "module.py"
    nested_module.parent.mkdir(parents=True)
    nested_module.write_text("value: int = 1\n", encoding="utf-8")

    discovered = validator.discover_mypy_config(nested_module)

    assert discovered is not None
    assert discovered.resolve() == (tmp_path / "pyproject.toml").resolve()


def test_discover_mypy_config_returns_none_without_tool_mypy(tmp_path: Path) -> None:
    validator = _load_validator()
    (tmp_path / "pyproject.toml").write_text(NON_MYPY_PYPROJECT, encoding="utf-8")
    standalone_module = tmp_path / "module.py"
    standalone_module.write_text("value: int = 1\n", encoding="utf-8")

    assert validator.discover_mypy_config(standalone_module) is None


def test_discover_mypy_config_refreshes_after_pyproject_changes(tmp_path: Path) -> None:
    validator = _load_validator()
    nested_module = tmp_path / "package" / "module.py"
    nested_module.parent.mkdir(parents=True)
    nested_module.write_text(CLEAN_MODULE_SOURCE, encoding="utf-8")

    assert validator.discover_mypy_config(nested_module) is None

    config_path = tmp_path / "pyproject.toml"
    config_path.write_text(TOOL_MYPY_PYPROJECT, encoding="utf-8")
    discovered_config = validator.discover_mypy_config(nested_module)

    assert discovered_config is not None
    assert discovered_config.resolve() == config_path.resolve()

    config_path.unlink()

    assert validator.discover_mypy_config(nested_module) is None


def test_persisted_config_cache_refreshes_after_pyproject_changes(tmp_path: Path) -> None:
    nested_module = tmp_path / "package" / "module.py"
    nested_module.parent.mkdir(parents=True)
    nested_module.write_text(CLEAN_MODULE_SOURCE, encoding="utf-8")

    first_validator = _load_validator()
    assert first_validator.discover_mypy_config(nested_module) is None

    config_path = tmp_path / "pyproject.toml"
    config_path.write_text(TOOL_MYPY_PYPROJECT, encoding="utf-8")

    second_validator = _load_validator()
    discovered_config = second_validator.discover_mypy_config(nested_module)

    assert discovered_config is not None
    assert discovered_config.resolve() == config_path.resolve()


def test_persisted_cache_reuses_metadata_and_refreshes_once_after_config_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    config_path = project_root / "pyproject.toml"
    config_path.write_text(LOOSE_TOOL_MYPY_PYPROJECT, encoding="utf-8")
    target_module = project_root / "module.py"
    target_module.write_text(CLEAN_MODULE_SOURCE, encoding="utf-8")

    first_validator = _load_validator()
    assert first_validator.discover_mypy_config(target_module) == config_path

    second_validator = _load_validator()
    unchanged_walk_call_count = 0
    real_ancestor_directories = second_validator.ancestor_directories

    def _count_unchanged_ancestor_walks(starting_file: Path) -> list[Path]:
        nonlocal unchanged_walk_call_count
        unchanged_walk_call_count += 1
        return real_ancestor_directories(starting_file)

    monkeypatch.setattr(
        second_validator,
        "ancestor_directories",
        _count_unchanged_ancestor_walks,
    )

    assert second_validator.discover_mypy_config(target_module) == config_path
    assert unchanged_walk_call_count == 0

    config_path.write_text(STRICT_TOOL_MYPY_PYPROJECT, encoding="utf-8")
    third_validator = _load_validator()
    changed_walk_call_count = 0
    real_changed_walk = third_validator.find_pyproject_with_mypy_config

    def _count_changed_config_walks(starting_file: Path) -> Path | None:
        nonlocal changed_walk_call_count
        changed_walk_call_count += 1
        return real_changed_walk(starting_file)

    monkeypatch.setattr(
        third_validator,
        "find_pyproject_with_mypy_config",
        _count_changed_config_walks,
    )

    assert third_validator.discover_mypy_config(target_module) == config_path
    assert changed_walk_call_count == 1


def test_build_mypy_command_includes_config_file_when_present(tmp_path: Path) -> None:
    validator = _load_validator()
    config_file = tmp_path / "pyproject.toml"

    command = validator.build_mypy_command("package/module.py", config_file)

    assert "--config-file" in command
    assert command[command.index("--config-file") + 1] == str(config_file)
    assert command[-1] == "package/module.py"


def test_build_mypy_command_omits_config_file_when_absent() -> None:
    validator = _load_validator()

    command = validator.build_mypy_command("package/module.py", None)

    assert "--config-file" not in command
    assert command[-1] == "package/module.py"


def test_run_mypy_suppresses_sibling_import_error_with_tool_mypy_config(tmp_path: Path) -> None:
    validator = _load_validator()
    (tmp_path / "pyproject.toml").write_text(TOOL_MYPY_PYPROJECT, encoding="utf-8")
    importer_module = tmp_path / "importer.py"
    importer_module.write_text(MODULE_WITH_SIBLING_IMPORT, encoding="utf-8")

    exit_code, output = validator.run_mypy(str(importer_module), str(tmp_path))

    assert exit_code == 0, output
    assert "import-not-found" not in output


def test_run_mypy_reports_import_error_without_tool_mypy_config(tmp_path: Path) -> None:
    validator = _load_validator()
    importer_module = tmp_path / "importer.py"
    importer_module.write_text(MODULE_WITH_SIBLING_IMPORT, encoding="utf-8")

    exit_code, output = validator.run_mypy(str(importer_module), str(tmp_path))

    assert exit_code != 0
    assert "import-not-found" in output


def test_config_walk_runs_once_per_root_across_two_edits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    validator = _load_validator()
    project_root = tmp_path / "project"
    project_root.mkdir()
    (project_root / "pyproject.toml").write_text(TOOL_MYPY_PYPROJECT, encoding="utf-8")
    first_module = project_root / "first.py"
    first_module.write_text(CLEAN_MODULE_SOURCE, encoding="utf-8")
    second_module = project_root / "second.py"
    second_module.write_text(CLEAN_MODULE_SOURCE, encoding="utf-8")

    walk_call_count = 0
    real_walk = validator.find_pyproject_with_mypy_config

    def _counting_walk(starting_file: Path) -> Path | None:
        nonlocal walk_call_count
        walk_call_count += 1
        return real_walk(starting_file)

    monkeypatch.setattr(validator, "find_pyproject_with_mypy_config", _counting_walk)

    validator.run_mypy(str(first_module), str(project_root))
    walk_count_after_first_edit = walk_call_count
    validator.run_mypy(str(second_module), str(project_root))
    walk_count_after_second_edit = walk_call_count

    assert walk_count_after_first_edit == 1
    assert walk_count_after_second_edit == walk_count_after_first_edit


def test_warm_config_cache_uses_metadata_and_config_digest_without_ancestor_walk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    validator = _load_validator()
    project_root = tmp_path / "project"
    project_root.mkdir()
    config_path = project_root / "pyproject.toml"
    config_path.write_text(TOOL_MYPY_PYPROJECT, encoding="utf-8")
    target_module = project_root / "module.py"
    target_module.write_text(CLEAN_MODULE_SOURCE, encoding="utf-8")

    assert validator.discover_mypy_config(target_module) == config_path

    ancestor_walk_call_count = 0
    config_read_call_count = 0
    real_ancestor_directories = validator.ancestor_directories
    real_read_bytes = Path.read_bytes

    def _counting_ancestor_directories(starting_file: Path) -> list[Path]:
        nonlocal ancestor_walk_call_count
        ancestor_walk_call_count += 1
        return real_ancestor_directories(starting_file)

    def _counting_read_bytes(file_path: Path) -> bytes:
        nonlocal config_read_call_count
        if file_path == config_path:
            config_read_call_count += 1
        return real_read_bytes(file_path)

    monkeypatch.setattr(validator, "ancestor_directories", _counting_ancestor_directories)
    monkeypatch.setattr(Path, "read_bytes", _counting_read_bytes)

    assert validator.discover_mypy_config(target_module) == config_path
    assert ancestor_walk_call_count == 0
    assert config_read_call_count == 1


def test_sibling_subtrees_each_resolve_their_own_nested_config(
    tmp_path: Path,
) -> None:
    validator = _load_validator()
    git_root = tmp_path / "monorepo"
    first_subtree = git_root / "first_package"
    second_subtree = git_root / "second_package"
    first_subtree.mkdir(parents=True)
    second_subtree.mkdir(parents=True)
    first_config = first_subtree / "pyproject.toml"
    second_config = second_subtree / "pyproject.toml"
    first_config.write_text(TOOL_MYPY_PYPROJECT, encoding="utf-8")
    second_config.write_text(TOOL_MYPY_PYPROJECT, encoding="utf-8")
    first_module = first_subtree / "first.py"
    second_module = second_subtree / "second.py"
    first_module.write_text(CLEAN_MODULE_SOURCE, encoding="utf-8")
    second_module.write_text(CLEAN_MODULE_SOURCE, encoding="utf-8")

    first_discovered = validator.discover_mypy_config(first_module)
    second_discovered = validator.discover_mypy_config(second_module)

    assert first_discovered is not None
    assert second_discovered is not None
    assert first_discovered.resolve() == first_config.resolve()
    assert second_discovered.resolve() == second_config.resolve()


def test_warm_cache_still_blocks_file_edited_to_introduce_type_error(
    tmp_path: Path,
) -> None:
    validator = _load_validator()
    project_root = tmp_path / "project"
    project_root.mkdir()
    (project_root / "pyproject.toml").write_text(TOOL_MYPY_PYPROJECT, encoding="utf-8")
    edited_module = project_root / "edited.py"
    edited_module.write_text(CLEAN_MODULE_SOURCE, encoding="utf-8")

    clean_exit_code, _clean_output = validator.run_mypy(str(edited_module), str(project_root))
    assert clean_exit_code == 0

    edited_module.write_text(TYPE_ERROR_MODULE_SOURCE, encoding="utf-8")
    error_exit_code, error_output = validator.run_mypy(str(edited_module), str(project_root))

    assert error_exit_code != 0
    assert ": error:" in error_output


def test_warm_cache_skips_mypy_run_when_content_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    validator = _load_validator()
    project_root = tmp_path / "project"
    project_root.mkdir()
    (project_root / "pyproject.toml").write_text(TOOL_MYPY_PYPROJECT, encoding="utf-8")
    unchanged_module = project_root / "unchanged.py"
    unchanged_module.write_text(CLEAN_MODULE_SOURCE, encoding="utf-8")

    validator.run_mypy(str(unchanged_module), str(project_root))

    subprocess_run_call_count = 0
    real_subprocess_run = validator.subprocess.run

    def _counting_subprocess_run(*positional: object, **keyword: object) -> object:
        nonlocal subprocess_run_call_count
        subprocess_run_call_count += 1
        return real_subprocess_run(*positional, **keyword)

    monkeypatch.setattr(validator.subprocess, "run", _counting_subprocess_run)

    second_exit_code, _second_output = validator.run_mypy(str(unchanged_module), str(project_root))

    assert second_exit_code == 0
    assert subprocess_run_call_count == 0


def test_content_hash_skip_invalidated_when_mypy_config_tightens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    validator = _load_validator()
    project_root = tmp_path / "project"
    project_root.mkdir()
    config_path = project_root / "pyproject.toml"
    config_path.write_text(LOOSE_TOOL_MYPY_PYPROJECT, encoding="utf-8")
    checked_module = project_root / "checked.py"
    checked_module.write_text(UNTYPED_DEF_MODULE_SOURCE, encoding="utf-8")

    loose_exit_code, _loose_output = validator.run_mypy(str(checked_module), str(project_root))
    assert loose_exit_code == 0

    config_path.write_text(STRICT_TOOL_MYPY_PYPROJECT, encoding="utf-8")

    subprocess_run_call_count = 0
    real_subprocess_run = validator.subprocess.run

    def _counting_subprocess_run(*positional: object, **keyword: object) -> object:
        nonlocal subprocess_run_call_count
        subprocess_run_call_count += 1
        return real_subprocess_run(*positional, **keyword)

    monkeypatch.setattr(validator.subprocess, "run", _counting_subprocess_run)

    tightened_exit_code, tightened_output = validator.run_mypy(
        str(checked_module), str(project_root)
    )

    assert subprocess_run_call_count == 1, (
        "A tightened mypy config must invalidate the content-hash skip and re-run mypy"
    )
    assert tightened_exit_code != 0
    assert ": error:" in tightened_output


def test_identical_config_relocation_invalidates_content_hash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    validator = _load_validator()
    project_root = tmp_path / "project"
    package_directory = project_root / "package"
    package_directory.mkdir(parents=True)
    nested_config_path = package_directory / "pyproject.toml"
    root_config_path = project_root / "pyproject.toml"
    nested_config_path.write_text(TOOL_MYPY_PYPROJECT, encoding="utf-8")
    checked_module = package_directory / "checked.py"
    checked_module.write_text(CLEAN_MODULE_SOURCE, encoding="utf-8")

    initial_config = validator.discover_mypy_config(checked_module)
    assert initial_config == nested_config_path
    initial_exit_code, _initial_output = validator.run_mypy(str(checked_module), str(project_root))
    assert initial_exit_code == 0

    nested_config_path.replace(root_config_path)

    subprocess_run_call_count = 0
    real_subprocess_run = validator.subprocess.run

    def _counting_subprocess_run(*positional: object, **keyword: object) -> object:
        nonlocal subprocess_run_call_count
        subprocess_run_call_count += 1
        return real_subprocess_run(*positional, **keyword)

    monkeypatch.setattr(validator.subprocess, "run", _counting_subprocess_run)

    relocated_config = validator.discover_mypy_config(checked_module)
    relocated_exit_code, relocated_output = validator.run_mypy(
        str(checked_module), str(project_root)
    )

    assert relocated_config == root_config_path
    assert subprocess_run_call_count == 1
    assert relocated_exit_code == 0, relocated_output


def test_same_stat_config_rewrite_runs_mypy_and_reports_strict_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert len(SAME_SIZE_LOOSE_TOOL_MYPY_PYPROJECT) == len(SAME_SIZE_STRICT_TOOL_MYPY_PYPROJECT)
    validator = _load_validator()
    project_root = tmp_path / "project"
    project_root.mkdir()
    config_path = project_root / "pyproject.toml"
    config_path.write_text(SAME_SIZE_LOOSE_TOOL_MYPY_PYPROJECT, encoding="utf-8")
    checked_module = project_root / "checked.py"
    checked_module.write_text(UNCHECKED_GENERIC_MODULE_SOURCE, encoding="utf-8")

    initial_exit_code, _initial_output = validator.run_mypy(str(checked_module), str(project_root))
    assert initial_exit_code == 0
    original_stat = config_path.stat()
    config_path.write_text(SAME_SIZE_STRICT_TOOL_MYPY_PYPROJECT, encoding="utf-8")
    os.utime(
        config_path,
        ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns),
    )

    real_path_stat = Path.stat

    def _restore_original_config_stat(
        file_path: Path, *, follow_symlinks: bool = True
    ) -> os.stat_result:
        if file_path == config_path:
            return original_stat
        return real_path_stat(file_path, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(Path, "stat", _restore_original_config_stat)
    subprocess_run_call_count = 0
    real_subprocess_run = validator.subprocess.run

    def _counting_subprocess_run(*positional: object, **keyword: object) -> object:
        nonlocal subprocess_run_call_count
        subprocess_run_call_count += 1
        return real_subprocess_run(*positional, **keyword)

    monkeypatch.setattr(validator.subprocess, "run", _counting_subprocess_run)

    strict_exit_code, strict_output = validator.run_mypy(str(checked_module), str(project_root))

    assert subprocess_run_call_count == 1
    assert strict_exit_code != 0
    assert ": error:" in strict_output


def test_same_stat_non_mypy_rewrite_discovers_strict_mypy_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert len(SAME_SIZE_NON_MYPY_PYPROJECT) == len(SAME_SIZE_STRICT_MYPY_PYPROJECT)
    validator = _load_validator()
    project_root = tmp_path / "project"
    project_root.mkdir()
    config_path = project_root / "pyproject.toml"
    config_path.write_text(SAME_SIZE_NON_MYPY_PYPROJECT, encoding="utf-8")
    checked_module = project_root / "checked.py"
    checked_module.write_text(UNTYPED_DEF_MODULE_SOURCE, encoding="utf-8")

    initial_exit_code, _initial_output = validator.run_mypy(str(checked_module), str(project_root))
    assert initial_exit_code == 0
    original_stat = config_path.stat()
    config_path.write_text(SAME_SIZE_STRICT_MYPY_PYPROJECT, encoding="utf-8")
    os.utime(config_path, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))

    real_path_stat = Path.stat

    def _restore_original_config_stat(
        file_path: Path, *, follow_symlinks: bool = True
    ) -> os.stat_result:
        if file_path == config_path:
            return original_stat
        return real_path_stat(file_path, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(Path, "stat", _restore_original_config_stat)
    subprocess_run_call_count = 0
    real_subprocess_run = validator.subprocess.run

    def _counting_subprocess_run(*positional: object, **keyword: object) -> object:
        nonlocal subprocess_run_call_count
        subprocess_run_call_count += 1
        return real_subprocess_run(*positional, **keyword)

    monkeypatch.setattr(validator.subprocess, "run", _counting_subprocess_run)

    strict_exit_code, strict_output = validator.run_mypy(str(checked_module), str(project_root))

    assert subprocess_run_call_count == 1
    assert strict_exit_code != 0
    assert ": error:" in strict_output


def test_config_signature_falls_back_when_config_resolution_hits_symlink_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    validator = _load_validator()
    config_path = tmp_path / "pyproject.toml"
    config_path.write_text(TOOL_MYPY_PYPROJECT, encoding="utf-8")
    real_resolve = Path.resolve

    def _raise_resolution_loop(file_path: Path, *, strict: bool = False) -> Path:
        if file_path == config_path:
            raise RuntimeError("symlink loop")
        return real_resolve(file_path, strict=strict)

    monkeypatch.setattr(Path, "resolve", _raise_resolution_loop)

    signature = validator._config_signature(config_path)

    assert signature.startswith(str(config_path).encode(validator.CACHE_FILE_ENCODING))


def test_project_relative_path_within_root_returns_relative() -> None:
    validator = _load_validator()
    project_root = os.path.join("base", "project")
    target_file = os.path.join(project_root, "package", "module.py")
    assert validator.project_relative_path(target_file, project_root) == os.path.join(
        "package", "module.py"
    )


def test_project_relative_path_across_mounts_falls_back_to_absolute() -> None:
    if sys.platform != "win32":
        pytest.skip("cross-mount relpath ValueError only occurs on Windows")
    validator = _load_validator()
    target_file = "Y:\\repository\\package\\module.py"
    project_root = "C:\\other\\root"
    assert validator.project_relative_path(target_file, project_root) == os.path.abspath(
        target_file
    )


def test_discover_mypy_config_finds_mypy_ini_and_invalidates_cache_on_change(
    tmp_path: Path,
) -> None:
    validator = _load_validator()
    project_root = tmp_path / "ini_project"
    nested_module = project_root / "package" / "module.py"
    nested_module.parent.mkdir(parents=True)
    nested_module.write_text(UNTYPED_DEF_MODULE_SOURCE, encoding="utf-8")

    assert validator.discover_mypy_config(nested_module) is None

    dot_mypy_ini = project_root / ".mypy.ini"
    dot_mypy_ini.write_text("[mypy]\nignore_missing_imports = 1\n", encoding="utf-8")
    discovered_dot_ini = validator.discover_mypy_config(nested_module)
    assert discovered_dot_ini is not None
    assert discovered_dot_ini.resolve() == dot_mypy_ini.resolve()

    mypy_ini = project_root / "mypy.ini"
    mypy_ini.write_text("[mypy]\ndisallow_untyped_defs = 1\n", encoding="utf-8")
    discovered_ini = validator.discover_mypy_config(nested_module)
    assert discovered_ini is not None
    assert discovered_ini.resolve() == mypy_ini.resolve()

    exit_code, output = validator.run_mypy(str(nested_module), str(project_root))
    assert exit_code != 0
    assert ": error:" in output

    mypy_ini.unlink()
    fallback_dot_ini = validator.discover_mypy_config(nested_module)
    assert fallback_dot_ini is not None
    assert fallback_dot_ini.resolve() == dot_mypy_ini.resolve()


def test_discover_mypy_config_drops_a_cached_parent_config_after_git_init_below_it(
    tmp_path: Path,
) -> None:
    validator = _load_validator()
    parent_root = tmp_path / "parent"
    nested_module = parent_root / "child" / "module.py"
    nested_module.parent.mkdir(parents=True)
    nested_module.write_text("a = 1\n", encoding="utf-8")
    parent_config = parent_root / "mypy.ini"
    parent_config.write_text("[mypy]\nstrict = True\n", encoding="utf-8")

    first_discovery = validator.discover_mypy_config(nested_module)
    assert first_discovery is not None
    assert first_discovery.resolve() == parent_config.resolve()

    (nested_module.parent / ".git").mkdir()

    assert validator.discover_mypy_config(nested_module) is None


def _seed_legacy_pyproject_only_cache(
    validator: ModuleType,
    target_module: Path,
    cached_config_path: Path | None,
) -> Path:
    legacy_candidates = tuple(
        str(each_directory / "pyproject.toml")
        for each_directory in validator.ancestor_directories(target_module)
    )
    config_value = str(cached_config_path) if cached_config_path is not None else None
    cache_key = validator._config_cache_key_for(target_module)
    cache_path = validator._session_cache_path(validator.MYPY_CONFIG_CACHE_FILENAME)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        cache_key: {
            "signature": validator._configuration_metadata_signature(legacy_candidates),
            "config_path": config_value,
            "candidate_paths": list(legacy_candidates),
            "content_digest": validator._configuration_content_digest(
                config_value, legacy_candidates
            ),
        }
    }
    cache_path.write_text(json.dumps(payload), encoding="utf-8")
    return cache_path


def test_legacy_pyproject_only_cache_with_none_is_invalidated_and_discovers_mypy_ini(
    tmp_path: Path,
) -> None:
    project_root = tmp_path / "legacy_none_project"
    project_root.mkdir()
    mypy_ini = project_root / "mypy.ini"
    mypy_ini.write_text("[mypy]\ndisallow_untyped_defs = 1\n", encoding="utf-8")
    target_module = project_root / "module.py"
    target_module.write_text(CLEAN_MODULE_SOURCE, encoding="utf-8")

    seeder = _load_validator()
    cache_path = _seed_legacy_pyproject_only_cache(seeder, target_module, None)

    validator = _load_validator()
    discovered = validator.discover_mypy_config(target_module)

    assert discovered is not None
    assert discovered.resolve() == mypy_ini.resolve()
    refreshed_cache = json.loads(cache_path.read_text(encoding="utf-8"))
    refreshed_entry = refreshed_cache[validator._config_cache_key_for(target_module)]
    refreshed_names = {Path(each_path).name for each_path in refreshed_entry["candidate_paths"]}
    assert set(validator.ALL_MYPY_CONFIG_FILENAMES).issubset(refreshed_names)


def test_legacy_pyproject_only_cache_with_pyproject_is_invalidated_when_mypy_ini_exists(
    tmp_path: Path,
) -> None:
    project_root = tmp_path / "legacy_pyproject_project"
    project_root.mkdir()
    pyproject = project_root / "pyproject.toml"
    pyproject.write_text(TOOL_MYPY_PYPROJECT, encoding="utf-8")
    mypy_ini = project_root / "mypy.ini"
    mypy_ini.write_text("[mypy]\ndisallow_untyped_defs = 1\n", encoding="utf-8")
    target_module = project_root / "module.py"
    target_module.write_text(CLEAN_MODULE_SOURCE, encoding="utf-8")

    seeder = _load_validator()
    _seed_legacy_pyproject_only_cache(seeder, target_module, pyproject)

    validator = _load_validator()
    discovered = validator.discover_mypy_config(target_module)

    assert discovered is not None
    assert discovered.resolve() == mypy_ini.resolve()


def test_post_upgrade_persisted_cache_hits_without_redundant_rescans(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_root = tmp_path / "fresh_cache_project"
    project_root.mkdir()
    mypy_ini = project_root / "mypy.ini"
    mypy_ini.write_text("[mypy]\ndisallow_untyped_defs = 1\n", encoding="utf-8")
    target_module = project_root / "module.py"
    target_module.write_text(CLEAN_MODULE_SOURCE, encoding="utf-8")

    first_validator = _load_validator()
    first_discovered = first_validator.discover_mypy_config(target_module)
    assert first_discovered is not None
    assert first_discovered.resolve() == mypy_ini.resolve()

    second_validator = _load_validator()
    ancestor_walk_count = 0
    config_walk_count = 0
    original_ancestor_directories = second_validator.ancestor_directories
    original_config_walk = second_validator.find_pyproject_with_mypy_config

    def _count_ancestor_walks(starting_file: Path) -> list[Path]:
        nonlocal ancestor_walk_count
        ancestor_walk_count += 1
        return original_ancestor_directories(starting_file)

    def _count_config_walks(starting_file: Path) -> Path | None:
        nonlocal config_walk_count
        config_walk_count += 1
        return original_config_walk(starting_file)

    monkeypatch.setattr(second_validator, "ancestor_directories", _count_ancestor_walks)
    monkeypatch.setattr(second_validator, "find_pyproject_with_mypy_config", _count_config_walks)

    second_discovered = second_validator.discover_mypy_config(target_module)
    assert second_discovered is not None
    assert second_discovered.resolve() == mypy_ini.resolve()
    assert ancestor_walk_count == 0
    assert config_walk_count == 0
