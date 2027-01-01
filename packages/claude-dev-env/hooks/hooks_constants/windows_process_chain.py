"""Read the programs above this process on Windows, with the standard library alone.

The hooks run on whichever Python the installer finds, and that one may hold no psutil.
"""

from __future__ import annotations

import ctypes
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from hooks_constants.windows_process_chain_constants import (
    ALL_CLAUDE_CALL_WORDS,
    ALL_DAEMON_WORDS,
    ALL_PROCESS_ENTRY_FIELDS,
    BASIC_INFORMATION_CLASS,
    BASIC_INFORMATION_WORDS,
    CALLER_PROCESS_VARIABLE,
    COMMAND_LINE_CLASS,
    ENVIRONMENT_OFFSET,
    ENVIRONMENT_SIZE_OFFSET,
    HOOK_PROGRAM_PREFIX,
    LIMITED_ACCESS,
    LIST_BUFFER_BYTES,
    MAXIMUM_LIST_BYTES,
    PROCESS_LIST_CLASS,
    MAXIMUM_ENVIRONMENT_BYTES,
    MAXIMUM_PATH_CHARACTERS,
    PARAMETERS_OFFSET,
    QUERY_BUFFER_BYTES,
    READ_ACCESS,
    UNICODE_STRING_BYTES,
)


class _ProcessEntry(ctypes.Structure):
    _fields_ = ALL_PROCESS_ENTRY_FIELDS


@dataclass(frozen=True)
class _Listed:
    parent_id: int
    started: int
    name: str


@dataclass(frozen=True)
class RunningProgram:
    """One program above this one. A part Windows would not show is empty."""

    path: str
    all_arguments: tuple[str, ...]
    all_variable_names: frozenset[str]


_KERNEL: Any
_NATIVE: Any
_SHELL: Any
if sys.platform == "win32":
    _KERNEL = ctypes.WinDLL("kernel32", use_last_error=True)
    _NATIVE = ctypes.WinDLL("ntdll")
    _SHELL = ctypes.WinDLL("shell32")
    _KERNEL.OpenProcess.restype = ctypes.c_void_p
    _KERNEL.LocalFree.argtypes = [ctypes.c_void_p]
    _SHELL.CommandLineToArgvW.restype = ctypes.POINTER(ctypes.c_wchar_p)


@contextmanager
def _opened(process_id: int, access: int) -> Iterator[ctypes.c_void_p | None]:
    handle = _KERNEL.OpenProcess(access, False, process_id)
    try:
        yield ctypes.c_void_p(handle) if handle else None
    finally:
        if handle:
            _KERNEL.CloseHandle(ctypes.c_void_p(handle))


def _all_listed() -> dict[int, _Listed]:
    size = ctypes.c_ulong(LIST_BUFFER_BYTES)
    listing = ctypes.create_string_buffer(size.value)
    while _NATIVE.NtQuerySystemInformation(
        PROCESS_LIST_CLASS, listing, ctypes.c_ulong(len(listing)), ctypes.byref(size)
    ):
        if size.value > MAXIMUM_LIST_BYTES:
            return {}
        listing = ctypes.create_string_buffer(size.value + LIST_BUFFER_BYTES)
    all_listed = {}
    offset = 0
    while True:
        entry = _ProcessEntry.from_buffer(listing, offset)
        name = ctypes.wstring_at(entry.name, entry.name_bytes // 2) if entry.name else ""
        all_listed[entry.process_id or 0] = _Listed(entry.parent_id or 0, entry.started, name)
        if not entry.next_offset:
            return all_listed
        offset += entry.next_offset


def _path_and_arguments(process_id: int) -> tuple[str, tuple[str, ...]]:
    with _opened(process_id, LIMITED_ACCESS) as handle:
        if handle is None:
            return "", ()
        path = ctypes.create_unicode_buffer(MAXIMUM_PATH_CHARACTERS)
        length = ctypes.c_ulong(MAXIMUM_PATH_CHARACTERS)
        if not _KERNEL.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(length)):
            return "", ()
        line = ctypes.create_string_buffer(QUERY_BUFFER_BYTES)
        if _NATIVE.NtQueryInformationProcess(
            handle, COMMAND_LINE_CLASS, line, QUERY_BUFFER_BYTES, None
        ):
            return path.value, ()
        byte_count = int.from_bytes(line.raw[:2], sys.byteorder)
        text = line.raw[UNICODE_STRING_BYTES : UNICODE_STRING_BYTES + byte_count].decode(
            "utf-16-le", "replace"
        )
        if not text.strip():
            return path.value, ()
        count = ctypes.c_int()
        all_words = _SHELL.CommandLineToArgvW(ctypes.c_wchar_p(text), ctypes.byref(count))
        all_arguments = tuple(all_words[1 : count.value])
        _KERNEL.LocalFree(ctypes.cast(all_words, ctypes.c_void_p))
        return path.value, all_arguments


def _all_variable_names(process_id: int) -> frozenset[str]:
    with _opened(process_id, LIMITED_ACCESS | READ_ACCESS) as handle:
        if handle is None:
            return frozenset()

        def read(address: int, size: int) -> bytes:
            memory = ctypes.create_string_buffer(size)
            is_read = _KERNEL.ReadProcessMemory(
                handle, ctypes.c_void_p(address), memory, ctypes.c_size_t(size), None
            )
            return memory.raw if is_read else bytes(size)

        def read_number(address: int) -> int:
            return int.from_bytes(read(address, ctypes.sizeof(ctypes.c_void_p)), sys.byteorder)

        basic = (ctypes.c_void_p * BASIC_INFORMATION_WORDS)()
        if _NATIVE.NtQueryInformationProcess(
            handle, BASIC_INFORMATION_CLASS, basic, ctypes.sizeof(basic), None
        ):
            return frozenset()
        parameters = read_number((basic[1] or 0) + PARAMETERS_OFFSET)
        size = min(read_number(parameters + ENVIRONMENT_SIZE_OFFSET), MAXIMUM_ENVIRONMENT_BYTES)
        block = read(read_number(parameters + ENVIRONMENT_OFFSET), size)
        all_lines = block.decode("utf-16-le", "replace").partition("\0\0")[0].split("\0")
        return frozenset(each.partition("=")[0].upper() for each in all_lines if each)


def read_programs_above() -> list[RunningProgram]:
    """Return the programs above this process, nearest first.

    The hook daemon serves every session, so its own parents say nothing about the one
    that asked. At the daemon the chain goes on from the caller instead, once::

        gate -> cde-hooks serve, caller alive -> claude.exe that ran cde-hooks call -> ...
        gate -> cde-hooks serve, caller gone  -> ends at the daemon

    Returns:
        One entry for each program. The list ends where a parent has closed, even when
        Windows gave its number to a newer program.
    """
    all_listed = _all_listed()
    caller_text = os.environ.get(CALLER_PROCESS_VARIABLE, "")
    caller_id = int(caller_text) if caller_text.isdecimal() else 0
    gate = all_listed.get(os.getpid())
    current = gate
    all_programs: list[RunningProgram] = []
    while gate is not None and current is not None and current.parent_id:
        process_id = current.parent_id
        parent = all_listed.get(process_id)
        if parent is None or parent.started > current.started:
            break
        path, all_arguments = _path_and_arguments(process_id)
        all_programs.append(
            RunningProgram(path or parent.name, all_arguments, _all_variable_names(process_id))
        )
        current = parent
        if caller_id and _is_hook_program(parent, all_arguments, ALL_DAEMON_WORDS):
            current = all_listed.get(caller_id)
            if (
                current is None
                or current.started > gate.started
                or not _is_hook_program(
                    current, _path_and_arguments(caller_id)[1], ALL_CLAUDE_CALL_WORDS
                )
            ):
                break
            caller_id = 0
    return all_programs


def _is_hook_program(
    listed: _Listed, all_arguments: tuple[str, ...], all_first_words: tuple[str, ...]
) -> bool:
    return (
        listed.name.casefold().startswith(HOOK_PROGRAM_PREFIX)
        and all_arguments[: len(all_first_words)] == all_first_words
    )
