"""Check the extractor's line framing, strict JSON, shared grammar and file mode."""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

import pytest

import extract_usage
from token_table_support.records import TableBuildRunFatal, load_records, load_trials
from token_table_support.tests.sample_tree import manifest_row, write_jsonl
from token_table_support.tests.transcript_lines import (
    assistant_line,
    invoke_extractor,
    run_extractor,
    run_extractor_lines,
    usage_block,
)

DEEPLY_NESTED_OBJECT = '{"type": "assistant", "n": ' + '{"a": ' * 100000 + "1" + "}" * 100000 + "}"
WINDOWS_WRITABLE_FILE_MODE = 0o666


def _builder_accepts(eval_root: Path, records_path: Path, model: str) -> bool:
    row = manifest_row(model=model)
    relative_path = str(row["usage_records"])
    (eval_root / relative_path).parent.mkdir(parents=True, exist_ok=True)
    (eval_root / relative_path).write_bytes(records_path.read_bytes())
    write_jsonl(eval_root / "trials.jsonl", [row])
    try:
        load_records(eval_root, load_trials(eval_root)[0])
    except TableBuildRunFatal:
        return False
    return True


@pytest.mark.parametrize("field_name", ["id", "model"])
@pytest.mark.parametrize("label", ["..", ".", "...", "a" * 129, "msg x|y", "msg a", "m\ud800"])
def test_label_the_builder_rejects_fails_extraction(tmp_path: Path, field_name: str, label: str) -> None:
    envelope = assistant_line("msg_a", usage_block())
    message = envelope["message"]
    assert isinstance(message, dict)
    message[field_name] = label
    completed, output_path = run_extractor_lines(tmp_path, [envelope])
    assert completed.returncode == 1
    assert f"message.{field_name}" in completed.stderr
    assert not output_path.exists()


@pytest.mark.parametrize("label", ["a" * 128, ".a", "a..", "msg_A.1-x"])
def test_every_extracted_record_loads_in_the_builder(tmp_path: Path, label: str) -> None:
    extraction_directory = tmp_path / "extraction"
    extraction_directory.mkdir()
    completed, output_path = run_extractor_lines(extraction_directory, [assistant_line(label, usage_block(), model=label)])
    assert completed.returncode == 0, completed.stderr
    assert _builder_accepts(tmp_path / "root", output_path, label)


@pytest.mark.parametrize(
    "duplicated_line",
    [
        '{"type": "assistant", "type": "user", "message": {}}',
        '{"type": "assistant", "message": {"id": "msg_b", "id": "msg_c", "model": "m",'
        ' "usage": {"input_tokens": 1, "cache_creation_input_tokens": 0,'
        ' "cache_read_input_tokens": 0, "output_tokens": 1}}}',
        '{"type": "assistant", "message": {"id": "msg_b", "model": "m",'
        ' "usage": {"input_tokens": 1, "input_tokens": 9, "cache_creation_input_tokens": 0,'
        ' "cache_read_input_tokens": 0, "output_tokens": 1}}}',
        '{"type": "user", "message": {"content": [{"text": "a", "text": "b"}]}}',
    ],
)
def test_fails_on_duplicate_object_key_at_any_depth(tmp_path: Path, duplicated_line: str) -> None:
    first_line = json.dumps(assistant_line("msg_a", usage_block()))
    completed, output_path = run_extractor(tmp_path, first_line + "\n" + duplicated_line + "\n")
    assert completed.returncode == 1
    assert "line 2" in completed.stderr
    assert "duplicate" in completed.stderr
    assert not output_path.exists()


def test_fails_cleanly_on_deeply_nested_json(tmp_path: Path) -> None:
    first_line = json.dumps(assistant_line("msg_a", usage_block()))
    completed, output_path = run_extractor(tmp_path, first_line + "\n" + DEEPLY_NESTED_OBJECT + "\n")
    assert completed.returncode == 1
    assert "line 2" in completed.stderr
    assert "Traceback" not in completed.stderr
    assert not output_path.exists()


def test_lone_carriage_return_does_not_split_a_line(tmp_path: Path) -> None:
    first_text = json.dumps(assistant_line("msg_a", usage_block()))
    second_text = json.dumps(assistant_line("msg_b", usage_block()))
    transcript_path = tmp_path / "transcript.jsonl"
    transcript_path.write_bytes((first_text + "\r" + second_text + "\n").encode("utf-8"))
    output_path = tmp_path / "records.jsonl"
    completed = invoke_extractor(transcript_path, output_path)
    assert completed.returncode == 1
    assert "line 1" in completed.stderr
    assert not output_path.exists()


def test_carriage_return_line_ending_is_stripped_once(tmp_path: Path) -> None:
    transcript_path = tmp_path / "transcript.jsonl"
    first_text = json.dumps(assistant_line("msg_a", usage_block()))
    transcript_path.write_bytes((first_text + "\r\n\r\n").encode("utf-8"))
    all_records = extract_usage.extract_records(extract_usage.read_transcript(transcript_path))
    assert [each_record.message_id for each_record in all_records] == ["msg_a"]


@pytest.mark.parametrize(("process_umask", "expected_mode"), [(0o022, 0o644), (0o077, 0o600), (0o002, 0o664)])
def test_records_file_takes_umask_derived_mode(tmp_path: Path, process_umask: int, expected_mode: int) -> None:
    output_path = tmp_path / "records.jsonl"
    prior_umask = os.umask(process_umask)
    try:
        extract_usage.write_records_file("line\n", output_path)
    finally:
        os.umask(prior_umask)
    platform_mode = WINDOWS_WRITABLE_FILE_MODE if sys.platform == "win32" else expected_mode
    assert stat.S_IMODE(output_path.stat().st_mode) == platform_mode
    assert output_path.read_bytes() == b"line\n"
