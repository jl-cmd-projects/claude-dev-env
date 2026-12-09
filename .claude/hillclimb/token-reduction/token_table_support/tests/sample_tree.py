"""Build sample eval roots and run the table command for the tests."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from token_table_support.config.constants import INVALID_INPUT_EXIT_CODE

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "build_table.py"

HEADER_LINE = (
    "| harness | arm | ladder step | model | reasoning effort | tasks | trials"
    " | requests per trial (mean) | first request input (mean)"
    " | uncached input per trial (mean) | cache write per trial (mean) | cache read per trial (mean)"
    " | cumulative input per trial (mean)"
    " | cumulative input per trial (range) | input reduction vs step baseline"
    " | output per trial (mean) | task success | accounts | graders |"
)


def make_record(
    message_id: str,
    *,
    model: str = "model-a",
    uncached: int = 0,
    write: int = 0,
    read: int = 0,
    output: int = 0,
) -> dict[str, object]:
    return {
        "message_id": message_id,
        "model": model,
        "input_tokens": uncached,
        "cache_creation_input_tokens": write,
        "cache_read_input_tokens": read,
        "output_tokens": output,
    }


def write_jsonl(target_path: Path, all_rows: list[dict[str, object]]) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_bytes("".join(json.dumps(each_row) + "\n" for each_row in all_rows).encode("utf-8"))


def manifest_row(
    *,
    harness: str = "h",
    arm: str = "a",
    task_id: str = "task",
    trial_id: str = "t1",
    model: str = "model-a",
    reasoning_effort: str | None = "high",
    outcome: str | None = None,
    has_final_usage: bool = True,
) -> dict[str, object]:
    return {
        "harness": harness,
        "arm": arm,
        "task_id": task_id,
        "trial_id": trial_id,
        "model": model,
        "reasoning_effort": reasoning_effort,
        "outcome": outcome,
        "output_tokens_final": has_final_usage,
        "usage_records": f"usage_records/{harness}/{arm}/{task_id}/{trial_id}.jsonl",
    }


def add_trial(
    root: Path,
    all_manifest_rows: list[dict[str, object]],
    all_records: list[dict[str, object]],
    **all_row_fields: object,
) -> str:
    row = manifest_row(**all_row_fields)
    relative_path = str(row["usage_records"])
    write_jsonl(root / relative_path, all_records)
    all_manifest_rows.append(row)
    return relative_path


def build_sample_root(root: Path) -> list[dict[str, object]]:
    all_manifest_rows: list[dict[str, object]] = []
    arm_one = {"harness": "harness-b", "arm": "arm-one"}
    add_trial(
        root,
        all_manifest_rows,
        [
            make_record("m1", uncached=2, write=1000, read=0, output=8),
            make_record("m2", uncached=3, write=200, read=1000, output=40),
        ],
        task_id="task-1",
        outcome="pass",
        **arm_one,
    )
    add_trial(
        root,
        all_manifest_rows,
        [make_record("m1", uncached=5, write=1500, read=0, output=11)],
        task_id="task-2",
        outcome="fail",
        **arm_one,
    )
    add_trial(
        root,
        all_manifest_rows,
        [
            make_record("m1", uncached=1, write=0, read=1500, output=3),
            make_record("m2", uncached=1, write=10, read=1500, output=4),
            make_record("m3", model="model-side", uncached=1, write=10, read=0),
        ],
        task_id="task-2",
        trial_id="t2",
        **arm_one,
    )
    add_trial(
        root,
        all_manifest_rows,
        [make_record("m1", model="model-z", uncached=7, write=3, read=1, output=1)],
        harness="harness-a",
        arm="arm-zero",
        task_id="task-1",
        model="model-z",
        reasoning_effort=None,
    )
    write_jsonl(root / "trials.jsonl", all_manifest_rows)
    return all_manifest_rows


def run_cli(root: Path, *all_flags: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--root", str(root), *all_flags],
        capture_output=True,
        text=True,
        check=False,
    )


def assert_fails_naming(root: Path, expected_path: str, expected_text: str = "", *all_flags: str) -> None:
    completed = run_cli(root, *all_flags)
    assert completed.returncode == INVALID_INPUT_EXIT_CODE, completed.stderr
    assert completed.stdout == ""
    assert expected_path in completed.stderr
    assert expected_text in completed.stderr
    assert "Traceback" not in completed.stderr
