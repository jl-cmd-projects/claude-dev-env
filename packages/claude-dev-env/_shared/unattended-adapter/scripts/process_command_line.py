#!/usr/bin/env python3
"""Read the argument words another running process was started with.

Windows asks the kernel for the process command line and splits it the way
the C runtime does. Linux reads ``/proc/<id>/cmdline``. Every other platform,
a process that is gone, and a process this user may not open give None::

    a live child started as python -c ... --flag   -> [..., "--flag"]
    a process id with no process                   -> None
"""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

_config_directory = str(Path(__file__).resolve().parent / "config")
if _config_directory not in sys.path:
    sys.path.insert(0, _config_directory)

from unattended_adapter_scripts_constants.unattended_adapter_constants import (
    PROC_ARGUMENT_SEPARATOR,
    PROC_COMMAND_LINE_TEMPLATE,
    WINDOWS_PLATFORM,
    WINDOWS_PROCESS_COMMAND_LINE_INFORMATION_CLASS,
    WINDOWS_PROCESS_QUERY_LIMITED_INFORMATION,
    WINDOWS_STATUS_SUCCESS,
    WINDOWS_WIDE_CHARACTER_BYTES,
)


class _CountedWideText(ctypes.Structure):
    _fields_ = [
        ("Length", ctypes.c_ushort),
        ("MaximumLength", ctypes.c_ushort),
        ("Buffer", ctypes.c_void_p),
    ]


def _windows_libraries() -> tuple[ctypes.CDLL, ctypes.CDLL, ctypes.CDLL]:
    library_loader = ctypes.WinDLL
    kernel32 = library_loader("kernel32", use_last_error=True)
    ntdll = library_loader("ntdll")
    shell32 = library_loader("shell32")
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    ntdll.NtQueryInformationProcess.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.POINTER(ctypes.c_ulong),
    ]
    shell32.CommandLineToArgvW.restype = ctypes.POINTER(ctypes.c_wchar_p)
    shell32.CommandLineToArgvW.argtypes = [
        ctypes.c_wchar_p,
        ctypes.POINTER(ctypes.c_int),
    ]
    return kernel32, ntdll, shell32


def _windows_command_text(ntdll: ctypes.CDLL, process_handle: int) -> str | None:
    needed_size = ctypes.c_ulong(0)
    information_class = WINDOWS_PROCESS_COMMAND_LINE_INFORMATION_CLASS
    ntdll.NtQueryInformationProcess(
        process_handle, information_class, None, 0, ctypes.byref(needed_size)
    )
    if needed_size.value == 0:
        return None
    information_buffer = ctypes.create_string_buffer(needed_size.value)
    query_status = ntdll.NtQueryInformationProcess(
        process_handle,
        information_class,
        information_buffer,
        needed_size,
        ctypes.byref(needed_size),
    )
    if query_status != WINDOWS_STATUS_SUCCESS:
        return None
    command_line = _CountedWideText.from_buffer(information_buffer)
    return ctypes.wstring_at(
        command_line.Buffer, command_line.Length // WINDOWS_WIDE_CHARACTER_BYTES
    )


def _windows_split_words(
    kernel32: ctypes.CDLL, shell32: ctypes.CDLL, command_text: str
) -> list[str] | None:
    word_count = ctypes.c_int(0)
    all_split_words = shell32.CommandLineToArgvW(command_text, ctypes.byref(word_count))
    if not all_split_words:
        return None
    try:
        return [all_split_words[each_index] for each_index in range(word_count.value)]
    finally:
        kernel32.LocalFree(all_split_words)


def _windows_process_arguments(process_identifier: int) -> list[str] | None:
    kernel32, ntdll, shell32 = _windows_libraries()
    process_handle = kernel32.OpenProcess(
        WINDOWS_PROCESS_QUERY_LIMITED_INFORMATION, False, process_identifier
    )
    if not process_handle:
        return None
    try:
        command_text = _windows_command_text(ntdll, process_handle)
    finally:
        kernel32.CloseHandle(process_handle)
    if command_text is None:
        return None
    return _windows_split_words(kernel32, shell32, command_text)


def _linux_process_arguments(process_identifier: int) -> list[str] | None:
    try:
        raw_text = Path(
            PROC_COMMAND_LINE_TEMPLATE.format(process_id=process_identifier)
        ).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    return [
        each_word for each_word in raw_text.split(PROC_ARGUMENT_SEPARATOR) if each_word
    ] or None


def cli_process_arguments(process_identifier: int) -> list[str] | None:
    """Return the argument words a running process was started with.

    Args:
        process_identifier: The id of the process to read.

    Returns:
        The words, program first, or None when the platform, the process, or
        the access rights do not let them be read.
    """
    try:
        if sys.platform == WINDOWS_PLATFORM:
            return _windows_process_arguments(process_identifier)
        return _linux_process_arguments(process_identifier)
    except (OSError, ValueError, AttributeError):
        return None
