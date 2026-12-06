"""Give one grading child a temporary folder of its own, writable at Low integrity, and remove it when the child is done.

A Low integrity child cannot write the user's temporary folder, so without a
folder of its own ``tempfile.gettempdir()`` raises in the child and an honest
fix that uses ``tempfile`` fails its grade. Each child gets one::

    before the child   mkdtemp under the grader's temporary folder
                       Windows: label it Low (S:(ML;OICI;NW;;;LW)), inherited by
                       what the child creates; every other Medium path stays refused
    the child          TEMP and TMP name the folder
    after the jail     remove it, read-only folders inside included; a link or junction
                       inside is unlinked, never followed; a folder the child already
                       removed needs nothing;
    stopped            on Windows a refused removal gives the owner full access to
                       each entry that is not a link and removes again; any refused
                       removal is tried again
                       up to 20 times 0.25 s apart while a dying process holds a file

A new folder per child means nothing one child writes there reaches the
check, the oracle, the reference child or another trial. The folder sits
outside every clean room, so room fingerprints never cover it. A folder that
cannot be labeled or removed raises ``GradeIntegrityRunStop``: a child with no
usable temporary folder would grade an honest fix as a fail, and a folder
left behind could carry data to a later child.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import stat
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

from grade_support.config.constants import (
    ADVAPI32_LIBRARY_NAME,
    CHILD_TEMP_PREFIX,
    CHILD_TEMP_REMOVAL_ATTEMPTS,
    CHILD_TEMP_REMOVAL_DELAY_SECONDS,
    DACL_SECURITY_INFORMATION,
    LABEL_SECURITY_INFORMATION,
    LOW_LABEL_SDDL,
    OWNER_FULL_ACCESS_SDDL,
    SDDL_REVISION,
)
from grade_support.input_errors import GradeIntegrityRunStop
from trial_support.platform_seam import is_windows


def _security_library() -> ctypes.WinDLL:
    advapi32 = ctypes.WinDLL(ADVAPI32_LIBRARY_NAME, use_last_error=True)
    advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_void_p,
    ]
    advapi32.SetFileSecurityW.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_uint32,
        ctypes.c_void_p,
    ]
    return advapi32


def _set_security(entry_path: str, descriptor_text: str, information_flag: int) -> None:
    advapi32 = _security_library()
    descriptor = ctypes.c_void_p()
    if not advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
        descriptor_text, SDDL_REVISION, ctypes.byref(descriptor), None
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    if not advapi32.SetFileSecurityW(entry_path, information_flag, descriptor):
        raise ctypes.WinError(ctypes.get_last_error())


def _is_link(entry: os.DirEntry[str]) -> bool:
    return entry.is_symlink() or entry.is_junction()


def _remove_folder(folder: str) -> None:
    os.chmod(folder, stat.S_IREAD | stat.S_IWRITE | stat.S_IEXEC)
    with os.scandir(folder) as all_entries:
        for each_entry in all_entries:
            if _is_link(each_entry):
                os.unlink(each_entry.path)
            elif each_entry.is_dir(follow_symlinks=False):
                _remove_folder(each_entry.path)
            else:
                os.chmod(each_entry.path, stat.S_IWRITE)
                os.unlink(each_entry.path)
    os.rmdir(folder)


def _grant_owner_full_access(folder: str) -> None:
    _set_security(folder, OWNER_FULL_ACCESS_SDDL, DACL_SECURITY_INFORMATION)
    with os.scandir(folder) as all_entries:
        for each_entry in all_entries:
            if _is_link(each_entry):
                continue
            if each_entry.is_dir(follow_symlinks=False):
                _grant_owner_full_access(each_entry.path)
            else:
                _set_security(
                    each_entry.path, OWNER_FULL_ACCESS_SDDL, DACL_SECURITY_INFORMATION
                )


def _removal_error(folder: Path) -> OSError | None:
    if not os.path.lexists(folder):
        return None
    try:
        _remove_folder(str(folder))
    except OSError as error:
        if not is_windows():
            return error
    else:
        return None
    try:
        _grant_owner_full_access(str(folder))
        _remove_folder(str(folder))
    except OSError as error:
        return error
    return None


def discard_child_folder(folder: Path) -> None:
    """Remove a child's temporary folder without following any link or junction inside it.

    A process of the stopped jail can hold a file open for a moment after
    ``TerminateJobObject`` returns, so a refused removal is tried again, up to
    ``CHILD_TEMP_REMOVAL_ATTEMPTS`` times, ``CHILD_TEMP_REMOVAL_DELAY_SECONDS``
    apart. On Windows each attempt gives the owner full access to every entry
    that is not a link and removes again after a plain removal is refused.

    Args:
        folder: A folder from ``child_temporary_folder``.

    Raises:
        GradeIntegrityRunStop: The folder could not be removed on any attempt.
    """
    last_error: OSError | None = None
    for each_attempt in range(CHILD_TEMP_REMOVAL_ATTEMPTS):
        if each_attempt:
            time.sleep(CHILD_TEMP_REMOVAL_DELAY_SECONDS)
        last_error = _removal_error(folder)
        if last_error is None:
            return
    raise GradeIntegrityRunStop(
        [f"{folder}: a grading child's temporary folder could not be removed ({last_error})"]
    ) from last_error


@contextlib.contextmanager
def child_temporary_folder() -> Iterator[Path]:
    """Create one child's temporary folder, Low-labeled on Windows, and remove it on exit.

    Yields:
        The new, empty folder; the caller sets ``TEMP`` and ``TMP`` to it and
        exits only after the child and its descendants have ended.

    Raises:
        GradeIntegrityRunStop: The folder could not be created, labeled Low or removed.
    """
    try:
        folder = Path(tempfile.mkdtemp(prefix=CHILD_TEMP_PREFIX))
    except OSError as error:
        raise GradeIntegrityRunStop(
            [f"a grading child's temporary folder could not be created ({error})"]
        ) from error
    try:
        if is_windows():
            try:
                _set_security(str(folder), LOW_LABEL_SDDL, LABEL_SECURITY_INFORMATION)
            except OSError as error:
                raise GradeIntegrityRunStop(
                    [
                        f"{folder}: a grading child's temporary folder could not be labeled Low ({error})"
                    ]
                ) from error
        yield folder
    finally:
        discard_child_folder(folder)
