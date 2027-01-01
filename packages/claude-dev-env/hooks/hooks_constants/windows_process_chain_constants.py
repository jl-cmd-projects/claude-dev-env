"""Windows numbers and layouts for reading the programs above a process, on 64-bit Windows."""

from __future__ import annotations

import ctypes

HOOK_DAEMON_PROGRAM_PREFIX: str = "cde-hooks"
ALL_HOOK_DAEMON_SERVE_WORDS: tuple[str, ...] = ("serve",)
ALL_CLAUDE_CALL_WORDS: tuple[str, ...] = ("call", "claude")
CALLER_PROCESS_VARIABLE: str = "CDE_HOOKS_CALLER_PID"
PROCESS_LIST_CLASS: int = 5
LIST_BUFFER_BYTES: int = 1_048_576
MAXIMUM_LIST_BYTES: int = 67_108_864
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
    ("next_offset", ctypes.c_uint32),
    ("thread_count", ctypes.c_uint32),
    ("all_counters", ctypes.c_int64 * 3),
    ("started", ctypes.c_int64),
    ("user_time", ctypes.c_int64),
    ("kernel_time", ctypes.c_int64),
    ("name_bytes", ctypes.c_uint16),
    ("name_capacity", ctypes.c_uint16),
    ("name", ctypes.c_void_p),
    ("priority", ctypes.c_int32),
    ("process_id", ctypes.c_void_p),
    ("parent_id", ctypes.c_void_p),
]
