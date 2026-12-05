"""Build transcript lines and run the extractor command for the tests."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "extract_usage.py"
TOKEN_FIELD_NAMES = (
    "input_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
    "output_tokens",
)


def usage_block(
    input_tokens: int = 2,
    cache_creation_input_tokens: int = 100,
    cache_read_input_tokens: int = 50,
    output_tokens: int = 8,
) -> dict[str, object]:
    return {
        "input_tokens": input_tokens,
        "cache_creation_input_tokens": cache_creation_input_tokens,
        "cache_read_input_tokens": cache_read_input_tokens,
        "output_tokens": output_tokens,
        "service_tier": "standard",
        "server_tool_use": {"web_search_requests": 0},
    }


def assistant_line(
    message_id: str,
    usage: object,
    model: str = "claude-fable-5-2",
    **envelope_fields: object,
) -> dict[str, object]:
    return {
        "type": "assistant",
        "message": {
            "id": message_id,
            "model": model,
            "content": [{"type": "text", "text": "secret prompt words"}],
            "usage": usage,
        },
        "session_id": "session-1",
        **envelope_fields,
    }


def invoke_extractor(transcript_path: Path, output_path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), str(transcript_path), "--output", str(output_path)],
        capture_output=True,
        text=True,
        check=False,
    )


def run_extractor(tmp_path: Path, transcript_text: str) -> tuple[subprocess.CompletedProcess[str], Path]:
    transcript_path = tmp_path / "transcript.jsonl"
    transcript_path.write_text(transcript_text, encoding="utf-8", newline="\n")
    output_path = tmp_path / "records.jsonl"
    return invoke_extractor(transcript_path, output_path), output_path


def run_extractor_lines(tmp_path: Path, all_lines: list[object]) -> tuple[subprocess.CompletedProcess[str], Path]:
    return run_extractor(tmp_path, "".join(json.dumps(each_line) + "\n" for each_line in all_lines))


def read_records(output_path: Path) -> list[dict[str, object]]:
    return [json.loads(each_line) for each_line in output_path.read_text(encoding="utf-8").splitlines()]
