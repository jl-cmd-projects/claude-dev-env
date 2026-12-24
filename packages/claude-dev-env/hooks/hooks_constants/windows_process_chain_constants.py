"""Windows numbers and layouts for reading the programs above a process, on 64-bit Windows."""

from __future__ import annotations

import ctypes

SNAPSHOT_ALL_PROCESSES: int = 0x2
LIMITED_ACCESS: int = 0x1000
READ_ACCESS: int = 0x10
BASIC_INFORMATION_CLASS: int = 0
BASIC_INFORMATION_WORDS: int = 6
COMMAND_LINE_CLASS: int = 60
UNICODE_STRING_BYTES: int = 16
QUERY_BUFFER_BYTES: int = 70_000
MAXIMUM_PATH_CHARACTERS: int = 32_768
MAXIMUM_ENVIRONMENT_BYTES: int = 1_048_576
PARAMETERS_OFFSET: int = 0x20
ENVIRONMENT_OFFSET: int = 0x80
ENVIRONMENT_SIZE_OFFSET: int = 0x3F0
ALL_PROCESS_ENTRY_FIELDS: list[tuple[str, type]] = [
    ("size", ctypes.c_uint32),
    ("usage", ctypes.c_uint32),
    ("process_id", ctypes.c_uint32),
    ("heap", ctypes.c_void_p),
    ("module_id", ctypes.c_uint32),
    ("thread_count", ctypes.c_uint32),
    ("parent_id", ctypes.c_uint32),
    ("priority", ctypes.c_int32),
    ("flags", ctypes.c_uint32),
    ("name", ctypes.c_wchar * 260),
]
