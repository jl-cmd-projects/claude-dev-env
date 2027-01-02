"""Run the batch host as cde-hooks does and read the results it prints."""

from __future__ import annotations

import json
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
