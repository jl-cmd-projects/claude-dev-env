"""Load the synthetic telemetry fixtures, run an extractor command, and load its records in the table builder."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from token_table_support.records import TableBuildRunFatal, load_records, load_trials
from token_table_support.tests.sample_tree import manifest_row, write_jsonl

EVAL_ROOT = Path(__file__).resolve().parents[2]
FIXTURES_DIRECTORY = Path(__file__).resolve().parent / "fixtures"
CODEX_ROLLOUT_FIXTURE = FIXTURES_DIRECTORY / "codex_rollout.jsonl"
CODEX_EXEC_FIXTURE = FIXTURES_DIRECTORY / "codex_exec_events.jsonl"
ANTIGRAVITY_STREAM_FIXTURE = FIXTURES_DIRECTORY / "antigravity_stream.jsonl"


def fixture_objects(fixture_path: Path) -> list[dict[str, object]]:
    return [json.loads(each_line) for each_line in fixture_path.read_text(encoding="utf-8").splitlines()]


def jsonl_text(all_objects: list[dict[str, object]]) -> str:
    return "".join(json.dumps(each_object) + "\n" for each_object in all_objects)


def payload_of(all_line_fields: dict[str, object]) -> dict[str, object]:
    payload = all_line_fields["payload"]
    assert isinstance(payload, dict)
    return payload


def nested_object(all_fields: dict[str, object], *all_keys: str) -> dict[str, object]:
    current: object = all_fields
    for each_key in all_keys:
        assert isinstance(current, dict)
        current = current[each_key]
    assert isinstance(current, dict)
    return current


def run_extractor_module(module_name: str, *all_arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", f"harness_extractors.{module_name}", *all_arguments],
        cwd=EVAL_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def read_jsonl(file_path: Path) -> list[dict[str, object]]:
    file_bytes = file_path.read_bytes()
    assert b"\r" not in file_bytes
    return [json.loads(each_line) for each_line in file_bytes.decode("ascii").splitlines()]


def builder_loads(scratch_root: Path, records_path: Path, harness: str, model: str) -> bool:
    row = manifest_row(harness=harness, model=model)
    relative_path = str(row["usage_records"])
    (scratch_root / relative_path).parent.mkdir(parents=True, exist_ok=True)
    (scratch_root / relative_path).write_bytes(records_path.read_bytes())
    write_jsonl(scratch_root / "trials.jsonl", [row])
    try:
        load_records(scratch_root, load_trials(scratch_root)[0])
    except TableBuildRunFatal:
        return False
    return True
