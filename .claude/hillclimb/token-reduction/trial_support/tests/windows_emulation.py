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
