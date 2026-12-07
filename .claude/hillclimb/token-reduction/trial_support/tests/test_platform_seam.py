"""Check the platform seam: manifest locking, launcher resolution and read-only tree removal."""

from __future__ import annotations

import errno
import os
import stat
import sys
import types
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from trial_support import platform_seam
from trial_support.config.constants import WINDOWS_LOCK_OFFSET
from trial_support.tests.windows_emulation import (
    FakeLockingModule,
    act_as_windows,
    install_fake_msvcrt,
)


@pytest.fixture
def manifest_descriptor(tmp_path: Path) -> Iterator[int]:
    descriptor = os.open(tmp_path / "trials.jsonl", os.O_WRONLY | os.O_APPEND | os.O_CREAT | platform_seam.binary_open_flag())
    yield descriptor
    os.close(descriptor)


FAKE_LOCK_EX = 2
FAKE_LOCK_NB = 4
FAKE_LOCK_UN = 8


def _install_fake_fcntl(monkeypatch: pytest.MonkeyPatch, flock: Callable[[int, int], None]) -> None:
    module = types.ModuleType("fcntl")
    module.LOCK_EX = FAKE_LOCK_EX
    module.LOCK_NB = FAKE_LOCK_NB
    module.LOCK_UN = FAKE_LOCK_UN
    module.flock = flock
    monkeypatch.setitem(sys.modules, "fcntl", module)


def _refuse_flock(*all_arguments: object) -> None:
    raise AssertionError("fcntl.flock must not run on Windows")


def test_posix_lock_uses_flock(monkeypatch: pytest.MonkeyPatch, manifest_descriptor: int) -> None:
    all_calls: list[tuple[int, int]] = []
    _install_fake_fcntl(monkeypatch, lambda descriptor, operation: all_calls.append((descriptor, operation)))
    monkeypatch.setattr(platform_seam, "is_windows", lambda: False)
    platform_seam.lock_exclusive(manifest_descriptor)
    platform_seam.unlock(manifest_descriptor)
    assert all_calls == [(manifest_descriptor, FAKE_LOCK_EX), (manifest_descriptor, FAKE_LOCK_UN)]


def test_windows_lock_retries_one_byte_past_the_manifest_data(monkeypatch: pytest.MonkeyPatch, manifest_descriptor: int) -> None:
    fake_module = FakeLockingModule(busy_count=2)
    install_fake_msvcrt(monkeypatch, fake_module)
    act_as_windows(monkeypatch)
    _install_fake_fcntl(monkeypatch, _refuse_flock)
    monkeypatch.setattr("trial_support.platform_seam.time.sleep", lambda seconds: None)
    platform_seam.lock_exclusive(manifest_descriptor)
    platform_seam.unlock(manifest_descriptor)
    assert fake_module.all_calls == [
        (WINDOWS_LOCK_OFFSET, fake_module.LK_NBLCK, 1),
        (WINDOWS_LOCK_OFFSET, fake_module.LK_NBLCK, 1),
        (WINDOWS_LOCK_OFFSET, fake_module.LK_NBLCK, 1),
        (WINDOWS_LOCK_OFFSET, fake_module.LK_UNLCK, 1),
    ]


def test_windows_lock_raises_errors_other_than_contention(monkeypatch: pytest.MonkeyPatch, manifest_descriptor: int) -> None:
    install_fake_msvcrt(monkeypatch, FakeLockingModule(busy_count=1, refusal_errno=errno.EBADF))
    act_as_windows(monkeypatch)
    with pytest.raises(OSError, match="region is locked"):
        platform_seam.lock_exclusive(manifest_descriptor)


def test_binary_open_flag_is_used_where_the_platform_has_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(os, "O_BINARY", raising=False)
    assert platform_seam.binary_open_flag() == 0
    monkeypatch.setattr(os, "O_BINARY", 0x8000, raising=False)
    assert platform_seam.binary_open_flag() == 0x8000


def _which_finding(monkeypatch: pytest.MonkeyPatch, *all_names: str) -> None:
    all_paths = {each_name: f"C:\\npm\\{each_name}" for each_name in all_names}
    monkeypatch.setattr(platform_seam.shutil, "which", all_paths.get)


def test_windows_resolution_finds_the_npm_command_shim(monkeypatch: pytest.MonkeyPatch) -> None:
    _which_finding(monkeypatch, "claude.cmd")
    monkeypatch.setattr(platform_seam, "is_windows", lambda: False)
    assert platform_seam.resolve_claude() is None
    act_as_windows(monkeypatch)
    assert platform_seam.resolve_claude() == "C:\\npm\\claude.cmd"


def test_resolution_prefers_the_plain_name(monkeypatch: pytest.MonkeyPatch) -> None:
    _which_finding(monkeypatch, "claude", "claude.cmd", "claude.exe")
    act_as_windows(monkeypatch)
    assert platform_seam.resolve_claude() == "C:\\npm\\claude"


def test_windows_lock_and_unlock_leave_the_descriptor_at_its_append_position(
    monkeypatch: pytest.MonkeyPatch, manifest_descriptor: int
) -> None:
    os.write(manifest_descriptor, b"row\n")
    fake_module = FakeLockingModule()
    install_fake_msvcrt(monkeypatch, fake_module)
    act_as_windows(monkeypatch)
    platform_seam.lock_exclusive(manifest_descriptor)
    assert os.lseek(manifest_descriptor, 0, os.SEEK_CUR) == len(b"row\n")
    platform_seam.unlock(manifest_descriptor)
    assert os.lseek(manifest_descriptor, 0, os.SEEK_CUR) == len(b"row\n")
    assert [each_call[0] for each_call in fake_module.all_calls] == [WINDOWS_LOCK_OFFSET, WINDOWS_LOCK_OFFSET]


def test_tree_removal_clears_read_only_entries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    original_unlink = os.unlink

    def windows_unlink(path: str, *, dir_fd: int | None = None) -> None:
        if not os.stat(path, dir_fd=dir_fd, follow_symlinks=False).st_mode & stat.S_IWRITE:
            raise PermissionError(errno.EACCES, "read-only file", path)
        original_unlink(path, dir_fd=dir_fd)

    monkeypatch.setattr(os, "unlink", windows_unlink)
    tree = tmp_path / "workspace"
    (tree / ".git" / "objects").mkdir(parents=True)
    pack_file = tree / ".git" / "objects" / "pack.idx"
    pack_file.write_bytes(b"pack")
    pack_file.chmod(stat.S_IREAD)
    platform_seam.remove_tree(tree)
    assert not tree.exists()


def test_tree_removal_raises_for_a_missing_tree(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        platform_seam.remove_tree(tmp_path / "missing")


def test_seam_reads_the_interpreter_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    assert platform_seam.is_windows()
    monkeypatch.setattr(sys, "platform", "linux")
    assert not platform_seam.is_windows()


def test_host_try_lock_does_not_block_and_reports_a_held_lock(tmp_path: Path) -> None:
    lock_flags = os.O_RDWR | os.O_CREAT | platform_seam.binary_open_flag()
    first_descriptor = os.open(tmp_path / "run.lock", lock_flags)
    second_descriptor = os.open(tmp_path / "run.lock", lock_flags)
    try:
        assert platform_seam.try_lock_exclusive(first_descriptor) is True
        assert platform_seam.try_lock_exclusive(second_descriptor) is False
        platform_seam.unlock(first_descriptor)
        assert platform_seam.try_lock_exclusive(second_descriptor) is True
    finally:
        os.close(first_descriptor)
        os.close(second_descriptor)


def test_windows_try_lock_makes_one_attempt(monkeypatch: pytest.MonkeyPatch, manifest_descriptor: int) -> None:
    fake_module = FakeLockingModule(busy_count=1)
    install_fake_msvcrt(monkeypatch, fake_module)
    act_as_windows(monkeypatch)
    _install_fake_fcntl(monkeypatch, _refuse_flock)
    assert platform_seam.try_lock_exclusive(manifest_descriptor) is False
    assert platform_seam.try_lock_exclusive(manifest_descriptor) is True
    assert fake_module.all_calls == [(WINDOWS_LOCK_OFFSET, fake_module.LK_NBLCK, 1)] * 2
