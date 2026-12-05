"""Emulate Windows behaviour on Linux through the platform seam, a fake ``msvcrt`` and CRLF text writes."""

from __future__ import annotations

import builtins
import errno
import io
import os
import sys
import types
from dataclasses import dataclass, field

import pytest

WINDOWS_NEWLINE = "\r\n"
EMULATED_BINARY_FLAG = 0x40000000


@dataclass
class FakeLockingModule:
    """Record ``msvcrt.locking`` calls and refuse the first ``busy_count`` lock attempts."""

    busy_count: int = 0
    refusal_errno: int = errno.EACCES
    all_calls: list[tuple[int, int, int]] = field(default_factory=list)
    LK_UNLCK: int = 0
    LK_LOCK: int = 1
    LK_NBLCK: int = 2

    def locking(self, descriptor: int, mode: int, byte_count: int) -> None:
        self.all_calls.append((os.lseek(descriptor, 0, os.SEEK_CUR), mode, byte_count))
        if mode != self.LK_UNLCK and self.busy_count:
            self.busy_count -= 1
            raise OSError(self.refusal_errno, "region is locked")


def install_fake_msvcrt(monkeypatch: pytest.MonkeyPatch, fake_module: FakeLockingModule) -> None:
    """Put ``fake_module`` in ``sys.modules`` as ``msvcrt``."""
    module = types.ModuleType("msvcrt")
    for each_name in ("locking", "LK_UNLCK", "LK_LOCK", "LK_NBLCK"):
        setattr(module, each_name, getattr(fake_module, each_name))
    monkeypatch.setitem(sys.modules, "msvcrt", module)


def act_as_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the trial runner's platform seam report Windows."""
    monkeypatch.setattr("trial_support.platform_seam.is_windows", lambda: True)


def emulate_crt_text_descriptors(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int]]:
    """Make ``os.write`` translate LF to CRLF on descriptors opened without ``os.O_BINARY``, as the Windows C runtime does.

    ``os.O_BINARY`` becomes ``EMULATED_BINARY_FLAG``. Each ``os.open`` passes the
    platform's own binary flag in its place, so a Windows host still opens in
    binary mode.

    Returns:
        The file name and flags of every ``os.open`` call, in call order.
    """
    platform_binary_flag = getattr(os, "O_BINARY", 0)
    original_open = os.open
    original_write = os.write
    all_binary_descriptors: set[int] = set()
    all_opened: list[tuple[str, int]] = []

    def crt_open(path: object, flags: int, mode: int = 0o777, **all_options: object) -> int:
        all_opened.append((os.path.basename(os.fsdecode(path)), flags))
        is_binary = bool(flags & EMULATED_BINARY_FLAG)
        platform_flags = (flags & ~EMULATED_BINARY_FLAG) | (platform_binary_flag if is_binary else 0)
        descriptor = original_open(path, platform_flags, mode, **all_options)
        if is_binary or flags & platform_binary_flag:
            all_binary_descriptors.add(descriptor)
        else:
            all_binary_descriptors.discard(descriptor)
        return descriptor

    def crt_write(descriptor: int, data: bytes) -> int:
        if descriptor in all_binary_descriptors:
            return original_write(descriptor, data)
        original_write(descriptor, bytes(data).replace(b"\n", WINDOWS_NEWLINE.encode()))
        return len(data)

    monkeypatch.setattr(os, "O_BINARY", EMULATED_BINARY_FLAG, raising=False)
    monkeypatch.setattr(os, "open", crt_open)
    monkeypatch.setattr(os, "write", crt_write)
    return all_opened


def emulate_crlf_text_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make text-mode writes that leave ``newline`` unset emit CRLF, as Windows does."""
    original_open = io.open

    def windows_open(file: object, mode: str = "r", *all_arguments: object, **all_options: object) -> object:
        is_text_write = "b" not in mode and any(each_letter in mode for each_letter in "wax+")
        positional_newline = all_arguments[3] if len(all_arguments) > 3 else None
        if is_text_write and positional_newline is None and all_options.get("newline") is None:
            all_options["newline"] = WINDOWS_NEWLINE
            all_arguments = all_arguments[:3]
        return original_open(file, mode, *all_arguments, **all_options)

    monkeypatch.setattr(io, "open", windows_open)
    monkeypatch.setattr(builtins, "open", windows_open)
