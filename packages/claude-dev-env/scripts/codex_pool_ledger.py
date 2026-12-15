"""Keep the pooled Codex reservations in one ledger that concurrent processes share.

The ledger is one JSON document. It holds every live reservation and each
account's pool marks: a spent mark with its cause, a signed-out hold, a
throttle retry time, missing capabilities, and recent cost samples::

    {"reservations": {"res-1a2b...": {"job_id": "review-pr-41", "canonical_account": "team-mel", ...}},
     "accounts": {"codex-3": {"spent": {"until": 1900000000, "cause": "exhausted"}, ...}}}

A writer never overwrites a change it did not see. ``load`` returns the
document with a version, and ``compare_and_swap`` writes only while the file
still holds that version. The file backend guards the check and the write
with an operating-system lock and moves a staged file over the ledger with
``os.replace``, the same pattern the broker's own state file uses.

The file sits in one user's state directory on one host. It keeps that
user's processes on that host apart. A cross-host store can take its place
behind the same two calls.
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import platform
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

import account_broker_support as support
from account_broker_support import BrokerConfigurationError, broker_state_path
from dev_env_scripts_constants.codex_pool_constants import (
    JSON_READ_ENCODING,
    LEDGER_BUSY_MESSAGE,
    LEDGER_JSON_INDENT,
    LEDGER_SWAP_ATTEMPTS,
    LEDGER_TEMP_PREFIX,
    LEDGER_TEMP_SUFFIX,
    POOL_STATE_DIRECTORY_ENVIRONMENT_VARIABLE,
    RESERVATIONS_FILE_NAME,
    SELECTIONS_FILE_NAME,
    PROC_STAT_PATH_TEMPLATE,
    PROC_STAT_START_TIME_FIELD,
    TEXT_ENCODING,
    WINDOWS_EXECUTABLE_NAME_CHARACTERS,
    WINDOWS_FILETIME_TICKS_PER_SECOND,
    WINDOWS_PATH_CHARACTERS,
    WINDOWS_QUERY_LIMITED_INFORMATION,
    WINDOWS_SNAPSHOT_PROCESSES,
    WINDOWS_STILL_ACTIVE,
)

MutationReturn = TypeVar("MutationReturn")


def pool_state_directory() -> Path:
    """Locate the directory that holds the ledger, the job store and the selection record.

    Returns:
        The directory ``POOL_STATE_DIRECTORY_ENVIRONMENT_VARIABLE`` names, else
        the broker's state directory.
    """
    named_directory = os.environ.get(POOL_STATE_DIRECTORY_ENVIRONMENT_VARIABLE, "").strip()
    return Path(named_directory) if named_directory else broker_state_path().parent


def empty_ledger() -> dict[str, object]:
    """Return a ledger document with no reservations and no account marks."""
    return {"reservations": {}, "accounts": {}}


def _ledger_document(raw_text: str) -> dict[str, object]:
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError:
        return empty_ledger()
    if not isinstance(parsed, dict):
        return empty_ledger()
    all_document = empty_ledger()
    for each_key in all_document:
        if isinstance(parsed.get(each_key), dict):
            all_document[each_key] = parsed[each_key]
    return all_document


def _replace_file(path: Path, text: str) -> None:
    temporary_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding=TEXT_ENCODING, dir=path.parent, prefix=LEDGER_TEMP_PREFIX,
            suffix=LEDGER_TEMP_SUFFIX, delete=False, newline="\n",
        ) as stream:
            temporary_name = stream.name
            stream.write(text)
        support.retry_while_shared(path, lambda: os.replace(temporary_name, path))
    finally:
        if temporary_name is not None and os.path.exists(temporary_name):
            os.unlink(temporary_name)


class FileLedger:
    """The ledger kept in one file in the pool state directory, read with ``load`` and written with ``compare_and_swap``."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def _read_bytes(self) -> bytes:
        if not self.path.exists():
            return b""
        return support.retry_while_shared(self.path, self.path.read_bytes)

    def load(self) -> tuple[dict[str, object], str]:
        """Read the ledger and the version a later swap must match.

        Returns:
            The document, empty when the file is missing or unreadable, and
            the digest of the file's bytes as its version.
        """
        raw_bytes = self._read_bytes()
        all_document = _ledger_document(raw_bytes.decode(JSON_READ_ENCODING, errors="replace"))
        return all_document, hashlib.sha256(raw_bytes).hexdigest()

    def compare_and_swap(self, expected_version: str, all_document: dict[str, object]) -> bool:
        """Write *all_document* only while the file still holds *expected_version*.

        Args:
            expected_version: The version ``load`` returned.
            all_document: The new ledger document.

        Returns:
            True when the document was written, False when another writer
            changed the file first.
        """
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with support._state_lock(self.path):
            if hashlib.sha256(self._read_bytes()).hexdigest() != expected_version:
                return False
            _replace_file(self.path, json.dumps(all_document, indent=LEDGER_JSON_INDENT, sort_keys=True) + "\n")
        return True


def default_ledger() -> FileLedger:
    """Return the file ledger in the pool state directory."""
    return FileLedger(pool_state_directory() / RESERVATIONS_FILE_NAME)


def update_ledger(ledger: FileLedger, mutate: Callable[[dict[str, object]], MutationReturn]) -> MutationReturn:
    """Apply *mutate* to the newest ledger and save it, repeating when another writer got in first.

    ::

        two processes reserve at once  ->  one swap wins; the other re-reads,
                                           sees the first reservation, and decides again

    *mutate* changes the document in place and returns what the caller needs.
    It runs again on each retry, so it reads only the document and its own
    inputs. A mutation that leaves the document unchanged writes nothing.

    Args:
        ledger: The ledger backend.
        mutate: The change to apply.

    Returns:
        What *mutate* returned on the attempt that was saved.

    Raises:
        BrokerConfigurationError: Every attempt lost to another writer.
    """
    for _ in range(LEDGER_SWAP_ATTEMPTS):
        all_document, version = ledger.load()
        before = json.dumps(all_document, sort_keys=True)
        mutated_return = mutate(all_document)
        if json.dumps(all_document, sort_keys=True) == before or ledger.compare_and_swap(version, all_document):
            return mutated_return
    raise BrokerConfigurationError(LEDGER_BUSY_MESSAGE)


def append_record(all_record_fields: dict[str, object]) -> None:
    """Append one selection or release record to the selection record file.

    Args:
        all_record_fields: The JSON-compatible record; it holds no credential, home or account id.
    """
    records_path = pool_state_directory() / SELECTIONS_FILE_NAME
    records_path.parent.mkdir(parents=True, exist_ok=True)
    with support._state_lock(records_path):
        with records_path.open("a", encoding=TEXT_ENCODING, newline="\n") as stream:
            stream.write(json.dumps(all_record_fields, sort_keys=True) + "\n")


def _read_windows_start_time(process_id: int) -> int | None:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    kernel32.GetProcessTimes.argtypes = [ctypes.c_void_p, *[ctypes.POINTER(ctypes.c_ulonglong)] * 4]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel32.OpenProcess(WINDOWS_QUERY_LIMITED_INFORMATION, False, process_id)
    if not handle:
        return None
    try:
        exit_code = ctypes.c_ulong()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)) or exit_code.value != WINDOWS_STILL_ACTIVE:
            return None
        all_times = [ctypes.c_ulonglong() for _ in range(4)]
        if not kernel32.GetProcessTimes(handle, *[ctypes.byref(each_time) for each_time in all_times]):
            return None
        return all_times[0].value // WINDOWS_FILETIME_TICKS_PER_SECOND
    finally:
        kernel32.CloseHandle(handle)


def _read_posix_start_time(process_id: int) -> int | None:
    try:
        stat_text = Path(PROC_STAT_PATH_TEMPLATE.format(process_id=process_id)).read_text(encoding=TEXT_ENCODING)
    except OSError:
        return None
    all_fields = stat_text.rpartition(")")[2].split()
    if len(all_fields) <= PROC_STAT_START_TIME_FIELD or not all_fields[PROC_STAT_START_TIME_FIELD].isdigit():
        return None
    return int(all_fields[PROC_STAT_START_TIME_FIELD])


def read_process_start_time(process_id: int) -> int | None:
    """Return a running process's start time, so a reused process id never passes for the process that held a reservation.

    ::

        a running process on Windows   ->  its creation time, in whole seconds
        a running process on Linux     ->  its start time in clock ticks since boot
        an ended process, or no source ->  None

    Args:
        process_id: The process id.

    Returns:
        A start time that is stable while the process runs, or None.
    """
    if process_id <= 0:
        return None
    if sys.platform == "win32":
        return _read_windows_start_time(process_id)
    return _read_posix_start_time(process_id)


class _WindowsProcessEntry(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_ulong),
        ("cntUsage", ctypes.c_ulong),
        ("th32ProcessID", ctypes.c_ulong),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", ctypes.c_ulong),
        ("cntThreads", ctypes.c_ulong),
        ("th32ParentProcessID", ctypes.c_ulong),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", ctypes.c_ulong),
        ("szExeFile", ctypes.c_wchar * WINDOWS_EXECUTABLE_NAME_CHARACTERS),
    ]


def _read_windows_parent_id(process_id: int) -> int | None:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    kernel32.CreateToolhelp32Snapshot.argtypes = [ctypes.c_ulong, ctypes.c_ulong]
    kernel32.Process32FirstW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_WindowsProcessEntry)]
    kernel32.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_WindowsProcessEntry)]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    snapshot = kernel32.CreateToolhelp32Snapshot(WINDOWS_SNAPSHOT_PROCESSES, 0)
    if not snapshot or snapshot == ctypes.c_void_p(-1).value:
        return None
    try:
        entry = _WindowsProcessEntry()
        entry.dwSize = ctypes.sizeof(_WindowsProcessEntry)
        has_entry = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while has_entry:
            if entry.th32ProcessID == process_id:
                return int(entry.th32ParentProcessID)
            has_entry = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        return None
    finally:
        kernel32.CloseHandle(snapshot)


def _read_windows_image_path(process_id: int) -> str | None:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    kernel32.QueryFullProcessImageNameW.argtypes = [
        ctypes.c_void_p, ctypes.c_ulong, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_ulong)
    ]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel32.OpenProcess(WINDOWS_QUERY_LIMITED_INFORMATION, False, process_id)
    if not handle:
        return None
    try:
        path_buffer = ctypes.create_unicode_buffer(WINDOWS_PATH_CHARACTERS)
        path_length = ctypes.c_ulong(WINDOWS_PATH_CHARACTERS)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, path_buffer, ctypes.byref(path_length)):
            return None
        return path_buffer.value
    finally:
        kernel32.CloseHandle(handle)


def _owner_process_id() -> int:
    parent_id = os.getppid()
    base_executable = getattr(sys, "_base_executable", sys.executable)
    if sys.platform != "win32" or os.path.normcase(base_executable) == os.path.normcase(sys.executable):
        return parent_id
    parent_image = _read_windows_image_path(parent_id)
    if parent_image is None or os.path.normcase(parent_image) != os.path.normcase(sys.executable):
        return parent_id
    return _read_windows_parent_id(parent_id) or parent_id


def current_owner() -> dict[str, object]:
    """Name the process that asked for a reservation: this host, the caller's process, and its start time.

    ::

        caller -> python.exe broker                         ->  owner is the caller
        caller -> venv Scripts\\python.exe launcher -> broker  ->  owner is the caller, past the launcher

    On Windows a venv's ``python.exe`` is a launcher that starts the base
    interpreter as its child and ends with it, so the owner skips it.

    Returns:
        The owner fields; ``started`` is None where no start time can be read.
    """
    parent_id = _owner_process_id()
    return {"host": platform.node(), "pid": parent_id, "started": read_process_start_time(parent_id)}


def is_owner_running(owner: object) -> bool:
    """Tell whether a reservation's owner process still runs on this host.

    ::

        {"host": <this host>, "pid": 4242, "started": <4242's start time>}  ->  True
        {"host": <this host>, "pid": 4242, "started": <an earlier time>}    ->  False, the id was reused
        {"host": <this host>, "pid": <an ended process>, ...}                ->  False
        {"host": "other-host", "pid": 4242, ...}                             ->  False, this host cannot check it

    Args:
        owner: The reservation's ``owner`` field.

    Returns:
        True only when the owner is on this host, its process runs, and its
        start time matches the one recorded with the reservation.
    """
    if not isinstance(owner, dict):
        return False
    all_owner_fields: dict[str, object] = owner
    process_id = all_owner_fields.get("pid")
    recorded_start = all_owner_fields.get("started")
    if all_owner_fields.get("host") != platform.node() or not isinstance(process_id, int) or isinstance(process_id, bool):
        return False
    if not isinstance(recorded_start, int) or isinstance(recorded_start, bool):
        return False
    return read_process_start_time(process_id) == recorded_start
