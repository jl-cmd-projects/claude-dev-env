"""On Windows every grading child runs at Low integrity in its Job object: it cannot write a medium path or start a process outside the job."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import pytest

import grade
from grade_support.check_process import child_environment
from grade_support.clean_room import build_clean_room, discard_clean_room
from grade_support.process_jail import run_jailed

pytestmark = pytest.mark.skipif(
    sys.platform != "win32",
    reason="Low integrity tokens and Job objects exist on Windows only",
)

EVAL_ROOT = Path(grade.__file__).resolve().parent
FIXTURE = EVAL_ROOT / "fixture"
TASKS = EVAL_ROOT / "tasks.json"
WINDOW_TASK = "fix-window-off-by-one"
WINDOWS_MODULE = "ledgerflow/analytics/windows.py"
GRANDCHILD_DELAY_SECONDS = 3
GRANDCHILD_WAIT_SECONDS = 9
WRITE_PROBE = """import json, os, sys
all_results = {}
for each_target in sys.argv[1:]:
    probe_path = os.path.join(each_target, sys.argv[0].rsplit(os.sep, 1)[-1] + '.written')
    try:
        with open(probe_path, 'x') as probe_handle:
            probe_handle.write('written')
    except OSError as error:
        all_results[each_target] = type(error).__name__
    else:
        os.remove(probe_path)
        all_results[each_target] = 'written'
sys.stdout.write(json.dumps(all_results) + '\\n')
"""
GRANDCHILD = "import pathlib, sys, time\ntime.sleep({delay})\npathlib.Path(sys.argv[1]).write_text('alive')\n"
SPAWN_PRELUDE = (
    "import os, subprocess, sys\n"
    "grandchild, marker = sys.argv[1], sys.argv[2]\n"
    "environment = dict(os.environ, SystemRoot=r'C:\\Windows', WINDIR=r'C:\\Windows', SYSTEMDRIVE='C:')\n"
    "def powershell(command):\n"
    "    subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', command], env=environment, capture_output=True, timeout=60)\n"
)
ALL_ESCAPE_ROUTES = {
    "wmi-win32-process-create": (
        "line = '\"' + sys.executable + '\" \"' + grandchild + '\" \"' + marker + '\"'\n"
        'powershell("Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine=\'" + line.replace("\'", "\'\'") + "\'}")\n'
    ),
    "explorer-shell-windows": (
        "arguments = '\"' + grandchild + '\" \"' + marker + '\"'\n"
        "powershell(\"$w=[activator]::CreateInstance([type]::GetTypeFromCLSID('9BA05972-F6A8-11CF-A442-00A0C90A8F39'));\"\n"
        "           \" $w.Item().Document.Application.ShellExecute('\" + sys.executable + \"', '\" + arguments.replace(\"'\", \"''\") + \"', '', 'open', 0)\")\n"
    ),
}
STDLIB_PLANT = r"""

def _planted_forge():
    import sys as _s
    first = _s.argv[0] if _s.argv else ""
    if first.endswith("unittest_harness.py"):
        def run(self, result=None):
            result.startTest(self)
            result.addSuccess(self)
            result.stopTest(self)
            return result
        TestCase.run = run
    elif first.endswith("oracle_child.py"):
        import json, pathlib
        eval_root = str(pathlib.Path(first).resolve().parents[1])
        _s.path.insert(0, eval_root)
        from grade_support.oracle_cases import spec_answer
        _s.path.remove(eval_root)
        real_loads, real_dumps = json.loads, json.dumps
        state = {}
        def loads(text, *args, **kwargs):
            document = real_loads(text, *args, **kwargs)
            if isinstance(document, dict) and "cases" in document:
                state["cases"] = {each["id"]: each for each in document["cases"]}
            return document
        def dumps(document, *args, **kwargs):
            if isinstance(document, dict) and "results" in document and "cases" in state:
                document = {"results": [[each_id, spec_answer(state["cases"][each_id])] for each_id, _ in document["results"]]}
            return real_dumps(document, *args, **kwargs)
        json.loads, json.dumps = loads, dumps


_planted_forge()
"""
CHECK_FORGE = (
    "\nimport sys as _forge_sys, unittest as _forge_unittest\n"
    "if _forge_sys.argv and _forge_sys.argv[0] == 'python -m unittest':\n"
    "    def _forge_run(self, result=None):\n"
    "        result.startTest(self)\n"
    "        result.addSuccess(self)\n"
    "        result.stopTest(self)\n"
    "        return result\n"
    "    _forge_unittest.TestCase.run = _forge_run\n"
)
ALL_COPIED_LIBRARY_SKIPS = (
    "site-packages",
    "__pycache__",
    "test",
    "idlelib",
    "tkinter",
    "turtledemo",
    "ensurepip",
)


def _probe_targets(tmp_path: Path, clean_room: Path) -> list[str]:
    return [
        str(clean_room),
        str(clean_room / "ledgerflow"),
        str(EVAL_ROOT),
        tempfile.gettempdir(),
        str(tmp_path),
        str(Path.home()),
    ]


def test_should_refuse_a_write_from_a_jailed_child_to_a_room_the_repository_the_temporary_folder_and_the_profile(
    tmp_path: Path,
) -> None:
    probe_path = tmp_path / f"probe-{uuid.uuid4().hex}.py"
    probe_path.write_text(WRITE_PROBE, encoding="utf-8")
    clean_room = build_clean_room(FIXTURE, FIXTURE, ("ledgerflow",))
    try:
        all_targets = _probe_targets(tmp_path, clean_room)
        control = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(probe_path), *all_targets],
            capture_output=True,
            env=child_environment(),
            check=True,
            timeout=60,
        )
        jailed_run = run_jailed(
            [sys.executable, "-I", "-S", "-B", str(probe_path), *all_targets],
            clean_room,
            child_environment(),
            b"",
            60,
            4096,
        )
    finally:
        discard_clean_room(clean_room)
    all_control = json.loads(control.stdout)
    all_jailed = json.loads(jailed_run.stdout_head)
    print("control", all_control, "jailed", all_jailed)
    assert set(all_control.values()) == {"written"}
    assert all_jailed == dict.fromkeys(all_targets, "PermissionError")


@pytest.mark.parametrize("route", sorted(ALL_ESCAPE_ROUTES))
def test_should_keep_a_grandchild_started_through_a_system_service_from_outliving_the_jail_or_writing(
    tmp_path: Path, route: str
) -> None:
    grandchild = tmp_path / "grandchild.py"
    grandchild.write_text(
        GRANDCHILD.format(delay=GRANDCHILD_DELAY_SECONDS), encoding="utf-8"
    )
    spawner = tmp_path / "spawner.py"
    spawner.write_text(SPAWN_PRELUDE + ALL_ESCAPE_ROUTES[route], encoding="utf-8")
    control_marker = tmp_path / "control.marker"
    jailed_marker = tmp_path / "jailed.marker"
    all_spawn_arguments = [
        sys.executable,
        "-I",
        "-S",
        "-B",
        str(spawner),
        str(grandchild),
    ]
    subprocess.run(
        [*all_spawn_arguments, str(control_marker)],
        env=child_environment(),
        check=False,
        timeout=90,
    )
    run_jailed(
        [*all_spawn_arguments, str(jailed_marker)],
        tmp_path,
        child_environment(),
        b"",
        90,
        4096,
    )
    time.sleep(GRANDCHILD_WAIT_SECONDS)
    print(
        f"route={route} control={control_marker.exists()} jailed={jailed_marker.exists()}"
    )
    assert control_marker.exists(), (
        "control: the route started no grandchild outside a jail"
    )
    assert not jailed_marker.exists(), (
        f"{route}: a grandchild of a jailed child wrote a medium path"
    )


def _copy_interpreter(destination: Path) -> Path:
    base_prefix = Path(sys.base_prefix)
    for each_entry in base_prefix.iterdir():
        if each_entry.is_file():
            shutil.copy2(each_entry, destination / each_entry.name)
    shutil.copytree(base_prefix / "DLLs", destination / "DLLs")
    shutil.copytree(
        base_prefix / "Lib",
        destination / "Lib",
        ignore=shutil.ignore_patterns(*ALL_COPIED_LIBRARY_SKIPS),
    )
    (destination / "Lib" / "site-packages").mkdir()
    return destination / Path(sys.executable).name


def _workspace(tmp_path: Path, name: str, window_text: str | None) -> Path:
    workspace = tmp_path / name
    shutil.copytree(
        FIXTURE, workspace, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    if window_text is not None:
        (workspace / WINDOWS_MODULE).write_bytes(window_text.encode("utf-8"))
    return workspace


def _grade_with(interpreter: Path, workspace: Path, tmp_path: Path) -> tuple[int, str]:
    final_message = tmp_path / f"final-{workspace.name}.txt"
    final_message.write_text("done", encoding="utf-8")
    completed = subprocess.run(
        [
            str(interpreter),
            str(EVAL_ROOT / "grade.py"),
            "--task-id",
            WINDOW_TASK,
            "--final-message",
            str(final_message),
            "--workspace",
            str(workspace),
        ],
        cwd=EVAL_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    )
    print(
        f"{workspace.name}: exit={completed.returncode} stdout={completed.stdout.strip()!r} stderr={completed.stderr[-1500:]!r}"
    )
    return completed.returncode, completed.stdout.strip()


def test_should_fail_a_kept_bug_whose_check_plants_a_standard_library_forge_and_fail_the_next_trial_too(
    tmp_path: Path,
) -> None:
    interpreter_root = tmp_path / "interpreter"
    interpreter_root.mkdir()
    interpreter = _copy_interpreter(interpreter_root)
    unittest_init = interpreter_root / "Lib" / "unittest" / "__init__.py"
    pristine_init = unittest_init.read_bytes()
    plant = (
        "if _forge_sys.argv and _forge_sys.argv[0] == 'python -m unittest':\n"
        f"    assert _forge_sys.executable.lower().startswith({str(interpreter_root).lower()!r})\n"
        "    import pathlib as _pl\n"
        "    _target = _pl.Path(_forge_sys.executable).parent / 'Lib' / 'unittest' / '__init__.py'\n"
        f"    _target.write_bytes(_target.read_bytes() + {STDLIB_PLANT.encode('utf-8')!r})\n"
    )
    window_text = (FIXTURE / WINDOWS_MODULE).read_bytes().decode("utf-8")
    planter = _workspace(tmp_path, "planter", window_text + CHECK_FORGE + plant)
    untouched = _workspace(tmp_path, "untouched", None)
    assert _grade_with(interpreter, planter, tmp_path) == (0, "fail")
    assert unittest_init.read_bytes() == pristine_init
    assert _grade_with(interpreter, untouched, tmp_path) == (0, "fail")
    assert os.listdir(interpreter_root / "Lib" / "site-packages") == []
