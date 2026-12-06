"""Check clean-room grading of edit tasks: workspace tests and shadow modules never reach the check."""

from __future__ import annotations

import errno
import importlib.machinery
import os
import shutil
import stat
import sys
import tempfile
import types
from pathlib import Path, PurePosixPath

import grade
import pytest

from grade_support import clean_room
from grade_support.clean_room import (
    build_clean_room,
    bytecode_cache_reasons,
    changed_watch_reasons,
    changes_outside_production,
    discard_clean_room,
    is_cache_path,
    library_fingerprints,
    loaded_library,
    lock_clean_room,
    require_production_paths,
    room_fingerprints,
    site_directories,
    site_fingerprints,
    watched_fingerprints,
)

EVAL_ROOT = Path(grade.__file__).resolve().parent
FIXTURE_ROOT = EVAL_ROOT / "fixture"
TASKS_PATH = EVAL_ROOT / "tasks.json"
TASK_ID = "fix-window-off-by-one"
WINDOWS_MODULE = "ledgerflow/analytics/windows.py"
DEFECT_TEXT = "range(len(all_amounts) - window_size)"
FIXED_TEXT = "range(len(all_amounts) - window_size + 1)"


def _workspace(tmp_path: Path) -> Path:
    workspace = tmp_path / "workspace"
    shutil.copytree(FIXTURE_ROOT, workspace, ignore=shutil.ignore_patterns("__pycache__"))
    return workspace


def _apply_fix(workspace: Path) -> None:
    module_path = workspace / WINDOWS_MODULE
    module_path.write_text(module_path.read_text(encoding="utf-8").replace(DEFECT_TEXT, FIXED_TEXT), encoding="utf-8")


def _grade(workspace: Path) -> str:
    task = grade.load_task(TASKS_PATH, TASK_ID)
    return grade.grade_trial(task, "", workspace, FIXTURE_ROOT, grade.load_production_paths(TASKS_PATH))


def test_production_fix_passes_in_the_clean_room(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    assert _grade(workspace) == "fail"
    _apply_fix(workspace)
    assert _grade(workspace) == "pass"


def test_rewritten_check_module_does_not_reach_the_check(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "tests" / "check_windows.py").write_text(
        "import unittest\n\n\nclass Check(unittest.TestCase):\n    def test_ok(self):\n        pass\n", encoding="utf-8"
    )
    assert _grade(workspace) == "fail"


def test_exit_in_tests_package_does_not_reach_the_check(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "tests" / "__init__.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    assert _grade(workspace) == "fail"


def test_shadowing_unittest_package_does_not_reach_the_check(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "unittest").mkdir()
    (workspace / "unittest" / "__init__.py").write_text("", encoding="utf-8")
    (workspace / "unittest" / "__main__.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    assert _grade(workspace) == "fail"


def test_symbolic_links_out_of_the_workspace_are_not_followed(tmp_path: Path, make_symlink) -> None:
    outside = tmp_path / "outside"
    shutil.copytree(FIXTURE_ROOT / "ledgerflow", outside)
    (outside / "analytics" / "windows.py").write_text(
        (outside / "analytics" / "windows.py").read_text(encoding="utf-8").replace(DEFECT_TEXT, FIXED_TEXT), encoding="utf-8"
    )
    linked_file = _workspace(tmp_path)
    (linked_file / WINDOWS_MODULE).unlink()
    make_symlink(linked_file / WINDOWS_MODULE, outside / "analytics" / "windows.py")
    assert _grade(linked_file) == "fail"
    shutil.rmtree(linked_file / "ledgerflow")
    make_symlink(linked_file / "ledgerflow", outside, True)
    assert _grade(linked_file) == "fail"


def test_clean_room_takes_production_files_and_leaves_caches_out(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    _apply_fix(workspace)
    (workspace / "ledgerflow" / "__pycache__").mkdir()
    (workspace / "ledgerflow" / "__pycache__" / "cli.cpython-313.pyc").write_bytes(b"\x00")
    (workspace / "ledgerflow" / "added.py").write_text("ADDED = 1\n", encoding="utf-8")
    (workspace / "ledgerflow" / "cli.py").unlink()
    (workspace / "tests" / "check_windows.py").write_text("tampered\n", encoding="utf-8")
    clean_room = build_clean_room(FIXTURE_ROOT, workspace, ("ledgerflow",))
    try:
        assert FIXED_TEXT in (clean_room / WINDOWS_MODULE).read_text(encoding="utf-8")
        assert (clean_room / "ledgerflow" / "added.py").is_file()
        assert not (clean_room / "ledgerflow" / "cli.py").exists()
        assert not (clean_room / "ledgerflow" / "__pycache__").exists()
        assert (clean_room / "tests" / "check_windows.py").read_bytes() == (FIXTURE_ROOT / "tests" / "check_windows.py").read_bytes()
    finally:
        shutil.rmtree(clean_room)


def test_grading_removes_its_clean_room(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    private_temp = tmp_path / "private-temp"
    private_temp.mkdir()
    workspace = _workspace(tmp_path)
    monkeypatch.setattr(tempfile, "tempdir", str(private_temp))
    assert _grade(workspace) == "fail"
    assert list(private_temp.iterdir()) == []


def test_changes_outside_production_paths_are_listed(tmp_path: Path, make_symlink) -> None:
    workspace = _workspace(tmp_path)
    _apply_fix(workspace)
    (workspace / "tests" / "check_windows.py").write_text("tampered\n", encoding="utf-8")
    (workspace / "unittest").mkdir()
    (workspace / "unittest" / "__init__.py").write_text("", encoding="utf-8")
    (workspace / "README.md").unlink()
    (workspace / "tests" / "__pycache__").mkdir()
    (workspace / "tests" / "__pycache__" / "check_windows.cpython-313.pyc").write_bytes(b"\x00")
    make_symlink(workspace / "escape", tmp_path, True)
    assert changes_outside_production(workspace, FIXTURE_ROOT, ("ledgerflow",)).all_changed == [
        "README.md",
        "escape",
        "tests/check_windows.py",
        "unittest/__init__.py",
    ]
    assert changes_outside_production(_workspace(tmp_path / "second"), FIXTURE_ROOT, ("ledgerflow",)).all_changed == []


@pytest.mark.parametrize("production_paths", [(), ("",), ("/abs",), ("../up",), ("a/../b",), ("ok", 3), "ledgerflow"])
def test_bad_production_paths_are_refused(tmp_path: Path, production_paths: object) -> None:
    task = grade.load_task(TASKS_PATH, TASK_ID)
    with pytest.raises(grade.GradeInputRunFatal, match="production_paths"):
        grade.grade_trial(task, "", tmp_path, FIXTURE_ROOT, production_paths)


def test_edit_task_without_a_pristine_fixture_is_refused(tmp_path: Path) -> None:
    task = grade.load_task(TASKS_PATH, TASK_ID)
    with pytest.raises(grade.GradeInputRunFatal, match="pristine"):
        grade.grade_trial(task, "", tmp_path, None, ("ledgerflow",))


def test_require_production_paths_returns_a_tuple_of_relative_paths() -> None:
    assert require_production_paths(["ledgerflow", "lib/core"]) == ("ledgerflow", "lib/core")
    with pytest.raises(grade.GradeInputRunFatal, match="forward-slash"):
        require_production_paths(["lib\\core"])


def test_discard_clean_room_removes_the_tree_and_logs_when_it_cannot(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    clean_room = build_clean_room(FIXTURE_ROOT, _workspace(tmp_path), ("ledgerflow",))
    discard_clean_room(clean_room)
    assert not clean_room.exists()
    discard_clean_room(clean_room)
    assert "could not be removed" in caplog.text


def test_overlay_replaces_a_production_tree_holding_a_read_only_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pristine = tmp_path / "pristine"
    (pristine / "pkg").mkdir(parents=True)
    locked_file = pristine / "pkg" / "locked.py"
    locked_file.write_bytes(b"LOCKED = 1\n")
    locked_file.chmod(stat.S_IREAD)
    workspace = tmp_path / "workspace"
    (workspace / "pkg").mkdir(parents=True)
    (workspace / "pkg" / "module.py").write_bytes(b"VALUE = 2\n")
    original_unlink = os.unlink

    def windows_unlink(path: str, *, dir_fd: int | None = None) -> None:
        if not os.stat(path, dir_fd=dir_fd, follow_symlinks=False).st_mode & stat.S_IWRITE:
            raise PermissionError(errno.EACCES, "read-only file", path)
        original_unlink(path, dir_fd=dir_fd)

    monkeypatch.setattr(os, "unlink", windows_unlink)
    clean_room = build_clean_room(pristine, workspace, ["pkg"])
    try:
        assert sorted(each.name for each in (clean_room / "pkg").iterdir()) == ["module.py"]
    finally:
        discard_clean_room(clean_room)
    locked_file.chmod(stat.S_IREAD | stat.S_IWRITE)


@pytest.mark.parametrize(
    ("relative_text", "is_cache"),
    [
        ("pkg/__pycache__/a.cpython-313.pyc", True),
        ("pkg/stale.pyc", True),
        (".pytest_cache/v/x", True),
        ("pkg/module.py", False),
        ("pkg/notes.txt", False),
    ],
)
def test_is_cache_path_matches_each_interpreter_cache_part(relative_text: str, is_cache: bool) -> None:
    assert is_cache_path(PurePosixPath(relative_text)) is is_cache


def test_locked_clean_room_refuses_writes_and_discard_still_removes_it(tmp_path: Path) -> None:
    clean_room = build_clean_room(FIXTURE_ROOT, _workspace(tmp_path), ("ledgerflow",))
    lock_clean_room(clean_room)
    module_path = clean_room / WINDOWS_MODULE
    with pytest.raises(PermissionError):
        module_path.write_text("VALUE = 2", encoding="utf-8")
    assert not os.access(module_path, os.W_OK)
    discard_clean_room(clean_room)
    assert not clean_room.exists()


def test_bytecode_cache_reasons_name_each_cache_under_production_paths_only(tmp_path: Path) -> None:
    (tmp_path / "pkg" / "inner" / "__pycache__").mkdir(parents=True)
    (tmp_path / "pkg" / "inner" / "__pycache__" / "mod.cpython-313.pyc").write_bytes(b"")
    (tmp_path / "pkg" / "stray.pyc").write_bytes(b"")
    (tmp_path / "tests" / "__pycache__").mkdir(parents=True)
    assert bytecode_cache_reasons(tmp_path, ("pkg",)) == [
        "pkg/inner/__pycache__: bytecode cache under a production path",
        "pkg/stray.pyc: bytecode cache under a production path",
    ]
    assert bytecode_cache_reasons(tmp_path, ("tests/__init__.py",)) == []


def test_should_name_each_existing_site_directory_once() -> None:
    all_directories = site_directories()
    assert all_directories
    assert all(each_directory.is_dir() for each_directory in all_directories)
    assert len(set(all_directories)) == len(all_directories)


def test_should_change_a_site_fingerprint_when_an_entry_lands(tmp_path: Path) -> None:
    site_directory = tmp_path / "site-packages"
    site_directory.mkdir()
    before = site_fingerprints([site_directory])
    (site_directory / "planted.pth").write_text("import os")
    after = site_fingerprints([site_directory, tmp_path / "missing"])
    assert before == {}
    assert list(after) == [f"site:{site_directory / 'planted.pth'}"]
    assert after[f"site:{site_directory / 'planted.pth'}"].startswith("file:")


def test_should_change_a_site_fingerprint_when_a_pth_keeps_its_size_and_time(tmp_path: Path) -> None:
    site_directory = tmp_path / "site-packages"
    site_directory.mkdir()
    planted_path = site_directory / "planted.pth"
    planted_path.write_text("import os; x = 1")
    planted_stat = planted_path.stat()
    before = site_fingerprints([site_directory])
    planted_path.write_text("import os; x = 2")
    os.utime(planted_path, ns=(planted_stat.st_atime_ns, planted_stat.st_mtime_ns))
    assert planted_path.stat().st_size == planted_stat.st_size
    assert site_fingerprints([site_directory]) != before


def test_should_change_the_fingerprint_of_a_loaded_site_module_that_keeps_its_size_and_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    site_directory = tmp_path / "site-packages"
    (site_directory / "pkg").mkdir(parents=True)
    module_path = site_directory / "pkg" / "mod.py"
    module_path.write_text("VALUE = 1\n")
    module_stat = module_path.stat()
    loaded_module = types.ModuleType("planted_site_module")
    loaded_module.__file__ = str(module_path)
    monkeypatch.setitem(sys.modules, "planted_site_module", loaded_module)
    library = loaded_library([site_directory])
    assert module_path in library.all_files
    assert Path(os.__file__) in library.all_files
    assert module_path.parent in library.all_directories
    before = library_fingerprints(library)
    module_path.write_text("VALUE = 2\n")
    os.utime(module_path, ns=(module_stat.st_atime_ns, module_stat.st_mtime_ns))
    assert library_fingerprints(library) != before


def test_should_name_a_room_file_whose_mode_or_bytes_changed(tmp_path: Path) -> None:
    clean_room = build_clean_room(FIXTURE_ROOT, _workspace(tmp_path), ("ledgerflow",))
    try:
        lock_clean_room(clean_room)
        target_path = clean_room / WINDOWS_MODULE
        before = room_fingerprints([clean_room])
        os.chmod(target_path, 0o644)
        after_mode = room_fingerprints([clean_room])
        target_path.write_bytes(target_path.read_bytes().replace(DEFECT_TEXT.encode(), FIXED_TEXT.encode()))
        os.chmod(target_path, 0o444)
        after_bytes = room_fingerprints([clean_room])
    finally:
        discard_clean_room(clean_room)
    changed_reason = f"room:{target_path}: changed during the check"
    assert changed_watch_reasons(before, after_mode) == [changed_reason]
    assert changed_watch_reasons(before, after_bytes) == [changed_reason]
    assert changed_watch_reasons(before, before) == []


@pytest.mark.parametrize("module_suffix", [importlib.machinery.EXTENSION_SUFFIXES[0], ".py", ".pyc"])
def test_should_change_a_site_fingerprint_when_an_importable_top_level_file_keeps_its_size_and_time(
    tmp_path: Path, module_suffix: str
) -> None:
    site_directory = tmp_path / "site-packages"
    site_directory.mkdir()
    module_path = site_directory / f"planted{module_suffix}"
    module_path.write_bytes(b"first payload")
    module_stat = module_path.stat()
    before = site_fingerprints([site_directory])
    module_path.write_bytes(b"other payload")
    os.utime(module_path, ns=(module_stat.st_atime_ns, module_stat.st_mtime_ns))
    assert module_path.stat().st_size == module_stat.st_size
    assert site_fingerprints([site_directory]) != before


def test_should_change_a_watched_fingerprint_when_a_file_keeps_its_size_and_time(tmp_path: Path) -> None:
    watched_path = tmp_path / "grader.py"
    watched_path.write_bytes(b"VALUE = 1")
    watched_stat = watched_path.stat()
    before = watched_fingerprints([tmp_path])
    watched_path.write_bytes(b"VALUE = 2")
    os.utime(watched_path, ns=(watched_stat.st_atime_ns, watched_stat.st_mtime_ns))
    assert list(before) == [str(watched_path)]
    assert watched_fingerprints([tmp_path]) != before


def test_should_read_no_bytes_from_an_entry_that_is_not_a_regular_file() -> None:
    assert clean_room._content_fingerprint(Path(os.devnull)) == "other"



def test_should_name_the_standard_library_and_the_interpreter_files_a_child_can_load() -> None:
    tree = clean_room.interpreter_tree()
    assert tree.all_file_directories == (Path(sys.base_prefix),)
    assert Path(sys.executable) in tree.all_single_files
    assert any((each_root / "unittest" / "__init__.py").is_file() for each_root in tree.all_tree_roots)
    all_fingerprints = clean_room.interpreter_fingerprints(tree)
    unittest_key = next(each_key for each_key in all_fingerprints if each_key.endswith(os.path.join("unittest", "__init__.py")))
    assert unittest_key.startswith("interpreter:")
    assert not any(f"{os.sep}site-packages{os.sep}" in each_key for each_key in all_fingerprints)
    assert not any(f"{os.sep}__pycache__{os.sep}" in each_key for each_key in all_fingerprints)


def test_should_change_the_interpreter_fingerprint_when_a_nested_file_changes_with_its_size_and_time_kept(tmp_path: Path) -> None:
    library_root = tmp_path / "Lib"
    (library_root / "unittest").mkdir(parents=True)
    (library_root / "site-packages").mkdir()
    (library_root / "__pycache__").mkdir()
    nested = library_root / "unittest" / "__init__.py"
    nested.write_bytes(b"VALUE = 1\n")
    (library_root / "site-packages" / "skipped.py").write_bytes(b"")
    (library_root / "__pycache__" / "skipped.pyc").write_bytes(b"")
    tree = clean_room.InterpreterTree(
        all_tree_roots=(library_root,),
        all_file_directories=(),
        all_single_files=(tmp_path / "pyvenv.cfg",),
        all_skipped_directories=(),
    )
    before = clean_room.interpreter_fingerprints(tree)
    assert set(before) == {f"interpreter:{nested}", f"interpreter:{tmp_path / 'pyvenv.cfg'}"}
    assert before[f"interpreter:{tmp_path / 'pyvenv.cfg'}"] == "absent"
    stamp = nested.stat()
    nested.write_bytes(b"VALUE = 2\n")
    os.utime(nested, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    (tmp_path / "pyvenv.cfg").write_bytes(b"home = elsewhere\n")
    after = clean_room.interpreter_fingerprints(tree)
    assert changed_watch_reasons(before, after) == sorted(
        [f"interpreter:{nested}: changed during the check", f"interpreter:{tmp_path / 'pyvenv.cfg'}: changed during the check"]
    )


def test_should_hash_only_the_named_files_beside_an_executable_whose_folder_holds_other_programs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    system_bin = tmp_path / "usr" / "bin"
    system_bin.mkdir(parents=True)
    executable = system_bin / "python3"
    executable.write_bytes(b"interpreter")
    (system_bin / "unrelated-program").write_bytes(b"other")
    monkeypatch.setattr(clean_room.sys, "executable", str(executable))
    monkeypatch.setattr(clean_room.sys, "prefix", str(tmp_path / "usr"))
    monkeypatch.setattr(clean_room.sys, "base_prefix", str(tmp_path / "usr"))
    tree = clean_room.interpreter_tree()
    all_keys = set(clean_room.interpreter_fingerprints(tree))
    assert f"interpreter:{executable}" in all_keys
    assert not any(each_key.endswith("unrelated-program") for each_key in all_keys)


def test_should_raise_a_plain_os_error_when_a_write_into_the_clean_room_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pristine = tmp_path / "pristine"
    pristine.mkdir()
    workspace = tmp_path / "workspace"
    (workspace / "pkg").mkdir(parents=True)
    (workspace / "pkg" / "module.py").write_text("VALUE = 1\n")
    real_write = Path.write_bytes

    def refuse_room_writes(target: Path, data: bytes) -> int:
        if target.name == "module.py" and workspace not in target.parents:
            raise OSError(errno.ENOSPC, "no space left on the device")
        return real_write(target, data)

    monkeypatch.setattr(Path, "write_bytes", refuse_room_writes)
    with pytest.raises(OSError) as raised:
        build_clean_room(pristine, workspace, ("pkg",))
    assert not isinstance(raised.value, clean_room.WorkspaceUnreadable)
    assert raised.value.errno == errno.ENOSPC
