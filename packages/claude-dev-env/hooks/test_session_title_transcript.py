import json
from pathlib import Path

from session_title_transcript import read_transcript_entries

USER_ENTRY = {"type": "user"}


def test_should_read_object_lines_and_skip_the_rest(tmp_path: Path) -> None:
    transcript_path = tmp_path / "session.jsonl"
    transcript_path.write_text(json.dumps(USER_ENTRY) + "\nnot json\n[1, 2]\n", encoding="utf-8")
    assert read_transcript_entries(str(transcript_path)) == [USER_ENTRY]
    assert read_transcript_entries(str(tmp_path / "missing.jsonl")) == []
    assert read_transcript_entries(None) == []
