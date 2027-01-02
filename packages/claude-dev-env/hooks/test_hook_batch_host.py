"""Run the batch host as cde-hooks does and read the results it prints."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HOST_PATH = Path(__file__).resolve().parent / "hook_batch_host.py"
SAY_PAYLOAD = "import sys; sys.stdout.write(sys.stdin.buffer.read().decode('utf-8'))"
DENY = """print('{"hookSpecificOutput": {"permissionDecision": "deny"}}')"""


def _batch(tmp_path: Path, stop_mode: str, *all_sources: str) -> list[dict[str, object]]:
    all_paths = []
    for each_index, each_source in enumerate(all_sources):
        script_path = tmp_path / f"probe_{each_index}.py"
        script_path.write_text(each_source, encoding="utf-8")
        all_paths.append(str(script_path))
    completed = subprocess.run(
        [sys.executable, str(HOST_PATH), stop_mode, *all_paths],
        input="café".encode(),
        capture_output=True,
        check=True,
    )
    return json.loads(completed.stdout)


def test_each_script_reads_the_whole_payload_and_a_crash_stops_nothing(tmp_path: Path) -> None:
    assert _batch(tmp_path, "run-all", SAY_PAYLOAD, "raise ValueError", SAY_PAYLOAD) == [
        {"exit": 0, "stdout": "café"},
        {"exit": 1, "stdout": ""},
        {"exit": 0, "stdout": "café"},
    ]


def test_a_deny_ends_only_a_stop_on_deny_batch(tmp_path: Path) -> None:
    assert len(_batch(tmp_path, "stop-on-deny", DENY, SAY_PAYLOAD)) == 1
    assert len(_batch(tmp_path, "run-all", DENY, SAY_PAYLOAD)) == 2


def test_exit_two_ends_every_batch(tmp_path: Path) -> None:
    assert _batch(tmp_path, "run-all", "raise SystemExit(2)", SAY_PAYLOAD) == [
        {"exit": 2, "stdout": ""}
    ]
