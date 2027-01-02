"""Run the batch host as cde-hooks does and read the results it prints."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SAY_PAYLOAD = "import sys; sys.stdout.write(sys.stdin.buffer.read().decode('utf-8'))"
DENY = '{"hookSpecificOutput": {"permissionDecision": "deny", "permissionDecisionReason": "café"}}'


@pytest.mark.parametrize(
    ("stop_mode", "all_sources", "all_expected"),
    [
        ("run-all", [SAY_PAYLOAD, "raise ValueError", SAY_PAYLOAD], [[0, DENY], [1, ""], [0, DENY]]),
        ("stop-on-deny", [SAY_PAYLOAD, SAY_PAYLOAD], [[0, DENY]]),
        ("run-all", ["raise SystemExit(2)", SAY_PAYLOAD], [[2, ""]]),
    ],
)
def test_a_batch_runs_until_a_script_ends_it(
    tmp_path: Path, stop_mode: str, all_sources: list[str], all_expected: list[list[object]]
) -> None:
    command = [sys.executable, Path(__file__).with_name("hook_batch_host.py"), stop_mode]
    for each_index, each_source in enumerate(all_sources):
        command.append(tmp_path / f"probe_{each_index}.py")
        command[-1].write_text(each_source, encoding="utf-8")
    printed = subprocess.check_output(command, input=DENY.encode())
    assert [list(each.values()) for each in json.loads(printed)] == all_expected


@pytest.mark.parametrize(
    ("nested_source", "all_expected"),
    [
        (SAY_PAYLOAD, [[0, "first"], [0, DENY], [0, "last"]]),
        ("raise SystemExit(2)", [[0, "first"], [2, ""]]),
    ],
)
def test_nested_hooks_overlap_the_scripts_after_them_and_keep_their_place(
    tmp_path: Path, nested_source: str, all_expected: list[list[object]]
) -> None:
    hooks_root = Path(__file__).parent
    shutil.copy(hooks_root / "hook_batch_host.py", tmp_path)
    shutil.copytree(hooks_root / "hooks_constants", tmp_path / "hooks_constants")
    last_ran = tmp_path / "last_ran"
    nested_path = tmp_path / "lifecycle" / "nested_project_hooks.py"
    nested_path.parent.mkdir()
    wait_for_last = f"import pathlib, time\nwhile not pathlib.Path({str(last_ran)!r}).exists(): time.sleep(0.01)\n"
    nested_path.write_text(wait_for_last + nested_source, encoding="utf-8")
    (tmp_path / "first.py").write_text("print('first', end='')", encoding="utf-8")
    (tmp_path / "last.py").write_text(f"open({str(last_ran)!r}, 'w').close()\nprint('last', end='')", encoding="utf-8")
    command = [sys.executable, tmp_path / "hook_batch_host.py", "overlap-nested"]
    command += ["first.py", "lifecycle/nested_project_hooks.py", "last.py"]
    printed = subprocess.check_output(command, input=DENY.encode(), timeout=30)
    assert [list(each.values()) for each in json.loads(printed)] == all_expected
