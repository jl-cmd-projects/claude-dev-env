"""On Windows a child's temporary folder is removed even when the child denied its deletion or a junction sits inside it."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

from grade_support import child_temp
from test_grade_child_temp import _private_grader_temp, _probe, _run_probe

pytestmark = pytest.mark.skipif(
    sys.platform != "win32",
    reason="access lists and directory junctions exist on Windows only",
)

LOCKING_PROBE = """import ctypes, os, sys, tempfile
folder = tempfile.gettempdir()
with open(os.path.join(folder, 'kept.txt'), 'w') as handle:
    handle.write('x')
advapi32 = ctypes.WinDLL('advapi32', use_last_error=True)
descriptor = ctypes.c_void_p()
assert advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW('D:P(D;OICI;DCSD;;;WD)(A;OICI;FA;;;OW)', 1, ctypes.byref(descriptor), None)
assert advapi32.SetFileSecurityW(folder, 4, descriptor)
assert advapi32.SetFileSecurityW(os.path.join(folder, 'kept.txt'), 4, descriptor)
sys.stdout.write(folder + '\\n')
"""
DENY_DELETE_SDDL = "D:P(D;OICI;DCSD;;;WD)(A;OICI;FA;;;OW)"


def test_should_remove_a_child_temporary_folder_whose_child_denied_its_deletion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    grader_temp = _private_grader_temp(tmp_path, monkeypatch)
    probe_path = _probe(tmp_path, "locking_probe.py", LOCKING_PROBE)
    child_folder = Path(_run_probe(probe_path, tmp_path).decode("utf-8").strip())
    assert child_folder.parent == grader_temp
    assert not child_folder.exists()


def test_should_remove_a_locked_child_temporary_folder_without_following_a_junction_inside_it(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "sentinel.txt"
    sentinel.write_text("keep", encoding="utf-8")
    folder = tmp_path / "child-temp"
    folder.mkdir()
    (folder / "nested").mkdir()
    (folder / "nested" / "data.txt").write_text("x", encoding="utf-8")
    importlib.import_module("_winapi").CreateJunction(str(outside), str(folder / "nested" / "outside-link"))
    child_temp._set_security(str(folder / "nested"), DENY_DELETE_SDDL, 4)
    child_temp.discard_child_folder(folder)
    assert not folder.exists()
    assert sentinel.read_text(encoding="utf-8") == "keep"
    assert [each.name for each in outside.iterdir()] == ["sentinel.txt"]
