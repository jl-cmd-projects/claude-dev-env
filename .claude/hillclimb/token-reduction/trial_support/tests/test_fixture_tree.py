"""Check the fixture hash, its guard, and the per-trial copy."""

from __future__ import annotations

import errno
import hashlib
import logging
import os
import shutil
import stat
from pathlib import Path

import pytest

from trial_support.definitions import TrialRunFatal
from trial_support.fixture_tree import (
    copy_fixture,
    fixture_hash_path,
    fixture_tree_hash,
    guard_fixture_hash,
    remove_workspace,
    store_fixture_hash,
)
from trial_support.tests.windows_emulation import emulate_crlf_text_writes


def _fixture(root: Path) -> Path:
    fixture = root / "fixture"
    (fixture / "pkg").mkdir(parents=True)
    (fixture / "pkg" / "a.py").write_bytes(b"A = 1\n")
    (fixture / "b.txt").write_bytes(b"bee")
    return fixture


def _length_prefixed(*all_fields: bytes) -> bytes:
    return b"".join(len(each).to_bytes(8, "big") + each for each in all_fields)


def test_hash_covers_sorted_paths_and_bytes(tmp_path: Path) -> None:
    fixture = _fixture(tmp_path)
    expected = hashlib.sha256(_length_prefixed(b"b.txt", b"bee", b"pkg/a.py", b"A = 1\n")).hexdigest()
    assert fixture_tree_hash(fixture) == expected


def test_hash_changes_with_content_or_name_and_ignores_caches(tmp_path: Path) -> None:
    fixture = _fixture(tmp_path)
    original = fixture_tree_hash(fixture)
    (fixture / "pkg" / "__pycache__").mkdir()
    (fixture / "pkg" / "__pycache__" / "a.cpython-313.pyc").write_bytes(b"cache")
    assert fixture_tree_hash(fixture) == original
    (fixture / "b.txt").write_bytes(b"bees")
    assert fixture_tree_hash(fixture) != original
    (fixture / "b.txt").write_bytes(b"bee")
    (fixture / "b.txt").rename(fixture / "c.txt")
    assert fixture_tree_hash(fixture) != original


def test_missing_fixture_and_symbolic_links_are_refused(tmp_path: Path, make_symlink) -> None:
    with pytest.raises(TrialRunFatal, match="missing"):
        fixture_tree_hash(tmp_path / "fixture")
    fixture = _fixture(tmp_path)
    make_symlink(fixture / "link.txt", fixture / "b.txt")
    with pytest.raises(TrialRunFatal, match="symbolic link"):
        fixture_tree_hash(fixture)


def test_guard_and_store(tmp_path: Path) -> None:
    guard_fixture_hash(tmp_path, "claude-code", "abc", has_earlier_trials=False)
    assert not fixture_hash_path(tmp_path, "claude-code").exists()
    with pytest.raises(TrialRunFatal, match="no fixture hash is stored"):
        guard_fixture_hash(tmp_path, "claude-code", "abc", has_earlier_trials=True)
    store_fixture_hash(tmp_path, "claude-code", "abc")
    store_fixture_hash(tmp_path, "claude-code", "abc")
    guard_fixture_hash(tmp_path, "claude-code", "abc", has_earlier_trials=True)
    with pytest.raises(TrialRunFatal, match="differs"):
        guard_fixture_hash(tmp_path, "claude-code", "def", has_earlier_trials=True)
    with pytest.raises(TrialRunFatal, match="differs"):
        store_fixture_hash(tmp_path, "claude-code", "def")
    guard_fixture_hash(tmp_path, "codex", "def", has_earlier_trials=False)


def test_copy_is_private_and_leaves_caches_out(tmp_path: Path) -> None:
    fixture = _fixture(tmp_path)
    (fixture / "__pycache__").mkdir()
    (fixture / "__pycache__" / "x.pyc").write_bytes(b"cache")
    first_copy = copy_fixture(fixture)
    second_copy = copy_fixture(fixture)
    try:
        assert first_copy != second_copy
        assert fixture_tree_hash(first_copy) == fixture_tree_hash(fixture)
        assert not (first_copy / "__pycache__").exists()
        (first_copy / "b.txt").write_bytes(b"edited")
        assert (second_copy / "b.txt").read_bytes() == b"bee" == (fixture / "b.txt").read_bytes()
    finally:
        shutil.rmtree(first_copy)
        shutil.rmtree(second_copy)


def test_remove_workspace_deletes_the_tree_and_logs_when_it_cannot(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    workspace = copy_fixture(_fixture(tmp_path))
    remove_workspace(workspace)
    assert not workspace.exists()
    with caplog.at_level(logging.WARNING):
        remove_workspace(workspace)
    assert "could not be removed" in caplog.text


def test_hash_reads_crlf_text_as_lf_and_keeps_binary_bytes(tmp_path: Path) -> None:
    fixture = _fixture(tmp_path)
    (fixture / "data.bin").write_bytes(b"\xff\r\n")
    (fixture / "logs.txt").write_bytes("caf\u00e9\nline\n".encode())
    lf_hash = fixture_tree_hash(fixture)
    (fixture / "pkg" / "a.py").write_bytes(b"A = 1\r\n")
    (fixture / "logs.txt").write_bytes("caf\u00e9\r\nline\r\n".encode())
    assert fixture_tree_hash(fixture) == lf_hash
    (fixture / "data.bin").write_bytes(b"\xff\n")
    assert fixture_tree_hash(fixture) != lf_hash
    assert "CRLF" in (fixture_tree_hash.__doc__ or "")


def test_stored_hash_ends_with_lf_under_windows_text_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    emulate_crlf_text_writes(monkeypatch)
    store_fixture_hash(tmp_path, "claude-code", "abc")
    assert fixture_hash_path(tmp_path, "claude-code").read_bytes() == b"abc\n"


def test_remove_workspace_clears_read_only_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace = copy_fixture(_fixture(tmp_path))
    (workspace / "b.txt").chmod(stat.S_IREAD)
    original_unlink = os.unlink

    def windows_unlink(path: str, *, dir_fd: int | None = None) -> None:
        if not os.stat(path, dir_fd=dir_fd, follow_symlinks=False).st_mode & stat.S_IWRITE:
            raise PermissionError(errno.EACCES, "read-only file", path)
        original_unlink(path, dir_fd=dir_fd)

    monkeypatch.setattr(os, "unlink", windows_unlink)
    remove_workspace(workspace)
    assert not workspace.exists()
