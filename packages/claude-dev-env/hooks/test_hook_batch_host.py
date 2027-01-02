"""Run the batch host as cde-hooks does and read the results it prints."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

SAY_PAYLOAD = "import sys; sys.stdout.write(sys.stdin.buffer.read().decode('utf-8'))"
DENY_TEXT = '{"hookSpecificOutput": {"permissionDecision": "deny"}}'
DENY = f"print('{DENY_TEXT}', end='')"


@pytest.mark.parametrize(
    ("stop_mode", "all_sources", "all_expected"),
    [
        ("run-all", [SAY_PAYLOAD, "raise ValueError", SAY_PAYLOAD], [(0, "café"), (1, ""), (0, "café")]),
        ("stop-on-deny", [DENY, SAY_PAYLOAD], [(0, DENY_TEXT)]),
        ("run-all", [DENY, SAY_PAYLOAD], [(0, DENY_TEXT), (0, "café")]),
        ("run-all", ["raise SystemExit(2)", SAY_PAYLOAD], [(2, "")]),
    ],
)
def test_a_batch_runs_until_a_script_ends_it(
    tmp_path: Path, stop_mode: str, all_sources: list[str], all_expected: list[tuple[int, str]]
) -> None:
    all_paths = [tmp_path / f"probe_{each_index}.py" for each_index in range(len(all_sources))]
    for each_path, each_source in zip(all_paths, all_sources, strict=True):
        each_path.write_text(each_source, encoding="utf-8")
    command = [sys.executable, Path(__file__).with_name("hook_batch_host.py"), stop_mode, *all_paths]
    printed = subprocess.check_output(command, input="café".encode())
    assert [(each["exitCode"], each["stdout"]) for each in json.loads(printed)] == all_expected
