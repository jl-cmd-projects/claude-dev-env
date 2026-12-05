"""Check the transcript to usage-record reducer."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import extract_usage
from token_table_support.tests.transcript_lines import (
    TOKEN_FIELD_NAMES,
    assistant_line,
    invoke_extractor,
    read_records,
    run_extractor,
    run_extractor_lines,
    usage_block,
)


def test_writes_six_key_record_per_assistant_request(tmp_path: Path) -> None:
    completed, output_path = run_extractor_lines(
        tmp_path,
        [
            {"type": "system", "subtype": "init", "model": "claude-fable-5-2"},
            {"type": "user", "message": {"role": "user", "content": "hello"}},
            assistant_line("msg_a", usage_block(2, 104150, 0, 8)),
            {"type": "result", "usage": usage_block()},
        ],
    )
    assert completed.returncode == 0, completed.stderr
    assert output_path.read_bytes() == (
        b'{"message_id": "msg_a", "model": "claude-fable-5-2", "input_tokens": 2, '
        b'"cache_creation_input_tokens": 104150, "cache_read_input_tokens": 0, "output_tokens": 8}\n'
    )


def test_never_copies_message_content_or_envelope_fields(tmp_path: Path) -> None:
    completed, output_path = run_extractor_lines(tmp_path, [assistant_line("msg_a", usage_block(), isSidechain=False)])
    assert completed.returncode == 0, completed.stderr
    written_text = output_path.read_text(encoding="utf-8")
    assert "secret prompt words" not in written_text
    assert "session-1" not in written_text
    assert "service_tier" not in written_text
    assert list(read_records(output_path)[0]) == ["message_id", "model", *TOKEN_FIELD_NAMES]


def test_drops_synthetic_api_error_placeholder(tmp_path: Path) -> None:
    completed, output_path = run_extractor_lines(
        tmp_path,
        [
            assistant_line("4f0994ac-91d0-4d4a-a0d1-14d3af50d6e0", usage_block(0, 0, 0, 0), model="<synthetic>"),
            assistant_line("msg_a", usage_block()),
        ],
    )
    assert completed.returncode == 0, completed.stderr
    assert [each_record["message_id"] for each_record in read_records(output_path)] == ["msg_a"]


def test_keeps_sidechain_requests(tmp_path: Path) -> None:
    completed, output_path = run_extractor_lines(
        tmp_path,
        [
            assistant_line("msg_main", usage_block()),
            assistant_line("msg_side", usage_block(), model="claude-haiku-9", parent_tool_use_id="toolu_1"),
            assistant_line("msg_transcript_side", usage_block(), isSidechain=True),
        ],
    )
    assert completed.returncode == 0, completed.stderr
    all_records = read_records(output_path)
    assert [each_record["message_id"] for each_record in all_records] == [
        "msg_main",
        "msg_side",
        "msg_transcript_side",
    ]
    assert all_records[1]["model"] == "claude-haiku-9"


def test_deduplicates_keeping_last_snapshot_at_first_position(tmp_path: Path) -> None:
    completed, output_path = run_extractor_lines(
        tmp_path,
        [
            assistant_line("msg_a", usage_block(output_tokens=1)),
            assistant_line("msg_b", usage_block(output_tokens=5)),
            assistant_line("msg_a", usage_block(output_tokens=3)),
            assistant_line("msg_a", usage_block(output_tokens=40)),
        ],
    )
    assert completed.returncode == 0, completed.stderr
    all_records = read_records(output_path)
    assert [each_record["message_id"] for each_record in all_records] == ["msg_a", "msg_b"]
    assert [each_record["output_tokens"] for each_record in all_records] == [40, 5]


def test_output_is_deterministic_ascii_with_newline_endings(tmp_path: Path) -> None:
    all_lines = [assistant_line("msg_a.1-x", usage_block()), assistant_line("msg_b", usage_block())]
    first_completed, output_path = run_extractor_lines(tmp_path, all_lines)
    first_bytes = output_path.read_bytes()
    second_completed, _ = run_extractor_lines(tmp_path, all_lines)
    assert first_completed.returncode == 0 and second_completed.returncode == 0
    assert output_path.read_bytes() == first_bytes
    assert b"\r" not in first_bytes
    assert first_bytes.endswith(b"}\n")
    assert first_bytes.isascii()


def test_record_rendering_escapes_line_separators() -> None:
    record = extract_usage.UsageRecord("msg_a", "m\u2028\u2029", 1, 2, 3, 4)
    rendered = extract_usage.render_records([record])
    assert rendered.isascii()
    assert "\\u2028\\u2029" in rendered


def test_splits_only_on_newline_and_tolerates_carriage_return(tmp_path: Path) -> None:
    user_line = json.dumps({"type": "user", "message": {"content": "a\u2028b\u2029c\x85d"}}, ensure_ascii=False)
    assistant_text = json.dumps(assistant_line("msg_a", usage_block()))
    completed, output_path = run_extractor(tmp_path, user_line + "\r\n" + assistant_text + "\r\n")
    assert completed.returncode == 0, completed.stderr
    assert [each_record["message_id"] for each_record in read_records(output_path)] == ["msg_a"]


def test_fails_on_line_holding_only_a_line_separator(tmp_path: Path) -> None:
    completed, output_path = run_extractor(tmp_path, json.dumps(assistant_line("msg_a", usage_block())) + "\n\u2028\n")
    assert completed.returncode == 1
    assert "line 2" in completed.stderr
    assert not output_path.exists()


def test_skips_blank_lines(tmp_path: Path) -> None:
    completed, output_path = run_extractor(tmp_path, "\n" + json.dumps(assistant_line("msg_a", usage_block())) + "\n\n")
    assert completed.returncode == 0, completed.stderr
    assert len(read_records(output_path)) == 1


def test_fails_on_malformed_json(tmp_path: Path) -> None:
    completed, output_path = run_extractor(tmp_path, json.dumps(assistant_line("msg_a", usage_block())) + "\n{not json\n")
    assert completed.returncode != 0
    assert "line 2" in completed.stderr
    assert not output_path.exists()


def test_fails_on_non_object_line(tmp_path: Path) -> None:
    completed, output_path = run_extractor_lines(tmp_path, [["assistant"]])
    assert completed.returncode != 0
    assert not output_path.exists()


@pytest.mark.parametrize("usage", [None, "usage", [1, 2], 7])
def test_fails_on_non_object_usage(tmp_path: Path, usage: object) -> None:
    completed, output_path = run_extractor_lines(tmp_path, [assistant_line("msg_a", usage)])
    assert completed.returncode != 0
    assert "usage" in completed.stderr
    assert not output_path.exists()


def test_fails_on_missing_usage(tmp_path: Path) -> None:
    envelope = assistant_line("msg_a", usage_block())
    message = envelope["message"]
    assert isinstance(message, dict)
    del message["usage"]
    completed, output_path = run_extractor_lines(tmp_path, [envelope])
    assert completed.returncode != 0
    assert "usage" in completed.stderr
    assert not output_path.exists()


@pytest.mark.parametrize("field_name", TOKEN_FIELD_NAMES)
def test_fails_on_missing_token_field(tmp_path: Path, field_name: str) -> None:
    usage = usage_block()
    del usage[field_name]
    completed, output_path = run_extractor_lines(tmp_path, [assistant_line("msg_a", usage)])
    assert completed.returncode != 0
    assert field_name in completed.stderr
    assert not output_path.exists()


@pytest.mark.parametrize("bad_count", [-1, 1.5, 2.0, "3", True, None])
@pytest.mark.parametrize("field_name", TOKEN_FIELD_NAMES)
def test_fails_on_non_integer_or_negative_count(tmp_path: Path, field_name: str, bad_count: object) -> None:
    usage = usage_block()
    usage[field_name] = bad_count
    completed, output_path = run_extractor_lines(tmp_path, [assistant_line("msg_a", usage)])
    assert completed.returncode != 0
    assert field_name in completed.stderr
    assert not output_path.exists()


@pytest.mark.parametrize("message", [None, "text", ["msg_a"]])
def test_fails_on_non_object_message(tmp_path: Path, message: object) -> None:
    completed, output_path = run_extractor_lines(tmp_path, [{"type": "assistant", "message": message}])
    assert completed.returncode != 0
    assert "message" in completed.stderr
    assert not output_path.exists()


@pytest.mark.parametrize("field_name", ["id", "model"])
@pytest.mark.parametrize("bad_label", [None, "", 5])
def test_fails_on_missing_or_bad_message_label(tmp_path: Path, field_name: str, bad_label: object) -> None:
    envelope = assistant_line("msg_a", usage_block())
    message = envelope["message"]
    assert isinstance(message, dict)
    message[field_name] = bad_label
    completed, output_path = run_extractor_lines(tmp_path, [envelope])
    assert completed.returncode != 0
    assert field_name in completed.stderr
    assert not output_path.exists()


def test_fails_when_no_assistant_request_remains(tmp_path: Path) -> None:
    completed, output_path = run_extractor_lines(
        tmp_path,
        [
            {"type": "system", "subtype": "init"},
            assistant_line("4f0994ac-91d0-4d4a-a0d1-14d3af50d6e0", usage_block(0, 0, 0, 0), model="<synthetic>"),
        ],
    )
    assert completed.returncode != 0
    assert "no assistant" in completed.stderr
    assert not output_path.exists()


def test_fails_on_missing_transcript(tmp_path: Path) -> None:
    output_path = tmp_path / "records.jsonl"
    completed = invoke_extractor(tmp_path / "absent.jsonl", output_path)
    assert completed.returncode != 0
    assert not output_path.exists()


def test_fails_on_non_utf8_transcript(tmp_path: Path) -> None:
    transcript_path = tmp_path / "transcript.jsonl"
    transcript_path.write_bytes(b'{"type": "assistant\xff"}\n')
    output_path = tmp_path / "records.jsonl"
    completed = invoke_extractor(transcript_path, output_path)
    assert completed.returncode != 0
    assert not output_path.exists()


@pytest.mark.parametrize("output_spelling", ["transcript.jsonl", "sub/../transcript.jsonl"])
def test_refuses_output_that_is_the_transcript(tmp_path: Path, output_spelling: str) -> None:
    (tmp_path / "sub").mkdir()
    transcript_path = tmp_path / "transcript.jsonl"
    transcript_bytes = (json.dumps(assistant_line("msg_a", usage_block(), note="keep")) + "\n").encode("utf-8")
    transcript_path.write_bytes(transcript_bytes)
    completed = invoke_extractor(transcript_path, tmp_path / output_spelling)
    assert completed.returncode == 1
    assert "transcript" in completed.stderr
    assert transcript_path.read_bytes() == transcript_bytes


def test_failed_run_keeps_prior_output_and_leaves_no_temporary_file(tmp_path: Path) -> None:
    output_path = tmp_path / "records.jsonl"
    output_path.write_bytes(b"prior\n")
    completed, _ = run_extractor_lines(tmp_path, [assistant_line("msg_a", usage_block(), model="m\ud800")])
    assert completed.returncode == 1
    assert "model" in completed.stderr
    assert output_path.read_bytes() == b"prior\n"
    assert sorted(each_path.name for each_path in tmp_path.iterdir()) == ["records.jsonl", "transcript.jsonl"]


def test_failed_replace_keeps_prior_output_and_removes_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output_path = tmp_path / "records.jsonl"
    output_path.write_bytes(b"prior\n")

    def refuse_replace(source: object, destination: object) -> None:
        raise OSError("replace refused")

    monkeypatch.setattr(extract_usage.os, "replace", refuse_replace)
    with pytest.raises(extract_usage.UsageExtractionRunFatal, match="replace refused"):
        extract_usage.write_records_file("new\n", output_path)
    assert output_path.read_bytes() == b"prior\n"
    assert [each_path.name for each_path in tmp_path.iterdir()] == ["records.jsonl"]


def test_unwritable_output_exits_one_without_leftovers(tmp_path: Path) -> None:
    output_directory = tmp_path / "records.jsonl"
    output_directory.mkdir()
    transcript_path = tmp_path / "transcript.jsonl"
    transcript_path.write_text(json.dumps(assistant_line("msg_a", usage_block())) + "\n", encoding="utf-8")
    completed = invoke_extractor(transcript_path, output_directory)
    assert completed.returncode == 1
    assert "Traceback" not in completed.stderr
    assert sorted(each_path.name for each_path in tmp_path.iterdir()) == ["records.jsonl", "transcript.jsonl"]
    assert list(output_directory.iterdir()) == []


def test_fails_when_one_message_id_carries_two_models() -> None:
    all_lines = [assistant_line("msg_a", usage_block()), assistant_line("msg_a", usage_block(), model="claude-haiku-9")]
    transcript_text = "".join(json.dumps(each_line) + "\n" for each_line in all_lines)
    with pytest.raises(extract_usage.UsageExtractionRunFatal, match="line 2: message.id msg_a seen with models"):
        extract_usage.extract_records(transcript_text)


@pytest.mark.parametrize("field_name", ["id", "model"])
@pytest.mark.parametrize("bad_label", ["msg a", "msg/a", "msg_\u00e9", "msg_a\n", "msg\u2028a", "<x>"])
def test_fails_on_label_outside_grammar(tmp_path: Path, field_name: str, bad_label: str) -> None:
    envelope = assistant_line("msg_a", usage_block())
    message = envelope["message"]
    assert isinstance(message, dict)
    message[field_name] = bad_label
    completed, output_path = run_extractor_lines(tmp_path, [envelope])
    assert completed.returncode == 1
    assert f"message.{field_name}" in completed.stderr
    assert not output_path.exists()


def test_synthetic_filter_runs_before_id_grammar() -> None:
    synthetic_envelope = assistant_line("not an id!", usage_block(0, 0, 0, 0), model="<synthetic>")
    assert extract_usage.parse_record(synthetic_envelope, 1) is None


def test_fails_cleanly_on_oversized_integer_literal(tmp_path: Path) -> None:
    oversized_line = '{"type": "assistant", "n": ' + "9" * 5000 + "}"
    completed, output_path = run_extractor(tmp_path, json.dumps(assistant_line("msg_a", usage_block())) + "\n" + oversized_line + "\n")
    assert completed.returncode == 1
    assert "line 2" in completed.stderr
    assert "Traceback" not in completed.stderr
    assert not output_path.exists()


@pytest.mark.parametrize(("token_count", "expected_returncode"), [(10**15, 0), (10**15 + 1, 1)])
@pytest.mark.parametrize("field_name", TOKEN_FIELD_NAMES)
def test_bounds_token_counts(tmp_path: Path, field_name: str, token_count: int, expected_returncode: int) -> None:
    usage = usage_block()
    usage[field_name] = token_count
    completed, output_path = run_extractor_lines(tmp_path, [assistant_line("msg_a", usage)])
    assert completed.returncode == expected_returncode
    assert output_path.exists() == (expected_returncode == 0)
    assert (field_name in completed.stderr) == (expected_returncode == 1)
