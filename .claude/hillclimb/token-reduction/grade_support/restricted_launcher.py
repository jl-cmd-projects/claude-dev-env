"""Lower this process to Low integrity, wait until the grader has jailed it, then run one grading child and pass on its exit code.

The grader starts it as ``python -I -S -B restricted_launcher.py <child argv ...>``
with pipes on descriptors 0, 1 and 2::

    1. Windows: set this process token's integrity level to Low
       (S-1-16-4096) and read it back; any failure writes nothing, exits 1
       and starts no child. Other platforms: no change.
    2. write the one ready byte "+" to descriptor 1
    3. read exactly one byte, the go byte, from descriptor 0; the grader
       writes it only after this process sits in its Job object, so the
       child starts inside the job
    4. start the child with descriptors 0, 1 and 2 as its stdin, stdout
       and stderr; on Windows with the no-window creation flag, so it gets a hidden
       console of its own and shares no console with the grader
    5. wait, and exit with the child's exit code, a Windows crash code above
       0x7FFFFFFF included

A Low integrity token passes to every process the child starts. Windows
refuses a Low process every write to a file or folder labeled Medium, the
default label of every file the user owns::

    clean rooms, repository, interpreter, temporary folder, profile   write refused
    the grader's and this launcher's process handles                  open refused
    WMI Win32_Process.Create, explorer ShellWindows.ShellExecute      call refused

Lowering one's own token needs no privilege, and the token can never be
raised again. No production code runs in this process. It writes the ready
byte before the child exists, so the grader reads it as the first byte of
the pipe.
"""

from __future__ import annotations

import ctypes
import importlib.util
import os
import subprocess
import sys


def _load_constants() -> object:
    constants_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "launcher_constants.py")
    module_spec = importlib.util.spec_from_file_location("launcher_constants", constants_path)
    loaded_module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(loaded_module)
    return loaded_module


launcher_constants = _load_constants()


class _SidAndAttributes(ctypes.Structure):
    _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", ctypes.c_uint32)]


class _MandatoryLabel(ctypes.Structure):
    _fields_ = [("Label", _SidAndAttributes)]


def _token_library() -> ctypes.WinDLL:
    advapi32 = ctypes.WinDLL(launcher_constants.ADVAPI32_LIBRARY_NAME, use_last_error=True)
    advapi32.OpenProcessToken.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
    advapi32.ConvertStringSidToSidW.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_void_p)]
    advapi32.GetLengthSid.argtypes = [ctypes.c_void_p]
    advapi32.GetLengthSid.restype = ctypes.c_uint32
    advapi32.SetTokenInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
    advapi32.GetTokenInformation.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    advapi32.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
    advapi32.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
    advapi32.GetSidSubAuthority.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    advapi32.GetSidSubAuthority.restype = ctypes.POINTER(ctypes.c_uint32)
    return advapi32


def _process_library() -> ctypes.WinDLL:
    kernel32 = ctypes.WinDLL(launcher_constants.KERNEL32_LIBRARY_NAME, use_last_error=True)
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    return kernel32


def _integrity_rid(advapi32: ctypes.WinDLL, token_handle: ctypes.c_void_p) -> int:
    label_buffer = ctypes.create_string_buffer(launcher_constants.INTEGRITY_BUFFER_BYTES)
    returned_length = ctypes.c_uint32()
    has_read = advapi32.GetTokenInformation(
        token_handle,
        launcher_constants.TOKEN_INTEGRITY_LEVEL_CLASS,
        label_buffer,
        launcher_constants.INTEGRITY_BUFFER_BYTES,
        ctypes.byref(returned_length),
    )
    if not has_read:
        return -1
    label_sid = ctypes.cast(label_buffer, ctypes.POINTER(_MandatoryLabel)).contents.Label.Sid
    last_index = advapi32.GetSidSubAuthorityCount(label_sid).contents.value - 1
    return advapi32.GetSidSubAuthority(label_sid, last_index).contents.value


def _set_low_label(advapi32: ctypes.WinDLL, token_handle: ctypes.c_void_p) -> bool:
    low_sid = ctypes.c_void_p()
    if not advapi32.ConvertStringSidToSidW(launcher_constants.LOW_INTEGRITY_SID_TEXT, ctypes.byref(low_sid)):
        return False
    label = _MandatoryLabel(_SidAndAttributes(low_sid, launcher_constants.GROUP_INTEGRITY_ATTRIBUTE))
    label_size = ctypes.sizeof(label) + advapi32.GetLengthSid(low_sid)
    return bool(
        advapi32.SetTokenInformation(
            token_handle, launcher_constants.TOKEN_INTEGRITY_LEVEL_CLASS, ctypes.byref(label), label_size
        )
    )


def _lower_to_low_integrity() -> bool:
    advapi32 = _token_library()
    kernel32 = _process_library()
    token_handle = ctypes.c_void_p()
    token_access = launcher_constants.TOKEN_QUERY_ACCESS | launcher_constants.TOKEN_ADJUST_DEFAULT_ACCESS
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), token_access, ctypes.byref(token_handle)):
        return False
    try:
        is_lowered = _set_low_label(advapi32, token_handle)
        return is_lowered and _integrity_rid(advapi32, token_handle) == launcher_constants.LOW_INTEGRITY_RID
    finally:
        kernel32.CloseHandle(token_handle)


def _start_options() -> dict[str, object]:
    if sys.platform == launcher_constants.WINDOWS_PLATFORM:
        return {"creationflags": launcher_constants.CREATE_NO_WINDOW_FLAG}
    return {}


def _process_exit_code(child_exit_code: int) -> int:
    offset = launcher_constants.EXIT_CODE_SIGNED_OFFSET
    return (child_exit_code + offset) % launcher_constants.EXIT_CODE_MODULUS - offset


def main() -> int:
    """Restrict this process, signal ready, wait for the go byte and run the child.

    Returns:
        The child's exit code folded into a signed 32-bit int, so ``os._exit``
        takes a Windows crash code such as 0xC0000005 and the process ends
        with the same code; or 1 when the token could not be lowered or no go
        byte came.
    """
    if sys.platform == launcher_constants.WINDOWS_PLATFORM and not _lower_to_low_integrity():
        return launcher_constants.REFUSED_EXIT_CODE
    os.write(launcher_constants.STDOUT_DESCRIPTOR, launcher_constants.READY_BYTE)
    go_bytes = os.read(launcher_constants.STDIN_DESCRIPTOR, launcher_constants.GO_BYTE_COUNT)
    if len(go_bytes) != launcher_constants.GO_BYTE_COUNT:
        return launcher_constants.REFUSED_EXIT_CODE
    child = subprocess.Popen(
        sys.argv[1:],
        stdin=launcher_constants.STDIN_DESCRIPTOR,
        stdout=launcher_constants.STDOUT_DESCRIPTOR,
        stderr=launcher_constants.STDERR_DESCRIPTOR,
        **_start_options(),
    )
    return _process_exit_code(child.wait())


if __name__ == "__main__":
    os._exit(main())
