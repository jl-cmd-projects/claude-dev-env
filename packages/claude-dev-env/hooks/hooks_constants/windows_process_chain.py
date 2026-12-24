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

from hooks_constants.windows_process_chain_constants import (
    ALL_PROCESS_ENTRY_FIELDS,
    BASIC_INFORMATION_CLASS,
    BASIC_INFORMATION_WORDS,
    COMMAND_LINE_CLASS,
    ENVIRONMENT_OFFSET,
    ENVIRONMENT_SIZE_OFFSET,
    LIMITED_ACCESS,
    MAXIMUM_ENVIRONMENT_BYTES,
    MAXIMUM_PATH_CHARACTERS,
    PARAMETERS_OFFSET,
    QUERY_BUFFER_BYTES,
    READ_ACCESS,
    SNAPSHOT_ALL_PROCESSES,
    UNICODE_STRING_BYTES,
)


class _ProcessEntry(ctypes.Structure):
    _fields_ = ALL_PROCESS_ENTRY_FIELDS


@dataclass(frozen=True)
class RunningProgram:
    """One program above this one. A part Windows would not show is empty."""

    path: str
    all_arguments: tuple[str, ...]
    all_variable_names: frozenset[str]


if sys.platform == "win32":
    _KERNEL = ctypes.WinDLL("kernel32", use_last_error=True)
    _NATIVE = ctypes.WinDLL("ntdll")
    _SHELL = ctypes.WinDLL("shell32")
    _KERNEL.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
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


def _all_parents() -> dict[int, tuple[int, str]]:
    snapshot = ctypes.c_void_p(_KERNEL.CreateToolhelp32Snapshot(SNAPSHOT_ALL_PROCESSES, 0))
    entry = _ProcessEntry()
    entry.size = ctypes.sizeof(entry)
    all_parents = {}
    is_found = _KERNEL.Process32FirstW(snapshot, ctypes.byref(entry))
    while is_found:
        all_parents[entry.process_id] = (entry.parent_id, entry.name)
        is_found = _KERNEL.Process32NextW(snapshot, ctypes.byref(entry))
    _KERNEL.CloseHandle(snapshot)
    return all_parents


def _start_time(process_id: int) -> int:
    with _opened(process_id, LIMITED_ACCESS) as handle:
        started, *all_others = (ctypes.c_ulonglong() for _ in range(4))
        if handle is None or not _KERNEL.GetProcessTimes(
            handle, *(ctypes.byref(each) for each in (started, *all_others))
        ):
            return 0
        return started.value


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
        all_lines = block.decode("utf-16-le", "replace").split("\0")
        return frozenset(each.partition("=")[0].upper() for each in all_lines if each)


def read_programs_above() -> list[RunningProgram]:
    """Return the programs above this process, nearest first.

    Returns:
        One entry for each program. The list ends where a parent has closed.
    """
    all_parents = _all_parents()
    process_id, started = os.getpid(), _start_time(os.getpid())
    all_programs: list[RunningProgram] = []
    while process_id in all_parents:
        process_id = all_parents[process_id][0]
        parent_started = _start_time(process_id)
        if not process_id or process_id not in all_parents or parent_started > started:
            break
        started = parent_started or started
        path, all_arguments = _path_and_arguments(process_id)
        all_programs.append(
            RunningProgram(
                path or all_parents[process_id][1], all_arguments, _all_variable_names(process_id)
            )
        )
    return all_programs
