"""Read the finding a Stop gate saved for the next prompt, and keep each test's notes apart."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from hooks_constants.reply_findings_constants import FINDINGS_FILE_TEMPLATE, NOTE_KEY, RULE_KEY
from hooks_constants.session_file_id import session_file_id

__all__ = ["keep_notes_in", "take_stop_finding"]

ALL_TEMP_DIRECTORY_VARIABLES = ("TMPDIR", "TEMP", "TMP")


def keep_notes_in(monkeypatch: pytest.MonkeyPatch, notes_directory: Path) -> None:
    """Make this process and each child it starts save notes under one folder.

    Args:
        monkeypatch: Pytest's patcher, torn down after the test.
        notes_directory: The folder to create and use as the temp folder.
    """
    notes_directory.mkdir(parents=True, exist_ok=True)
    for each_variable in ALL_TEMP_DIRECTORY_VARIABLES:
        monkeypatch.setenv(each_variable, str(notes_directory))
    monkeypatch.setattr(tempfile, "tempdir", str(notes_directory))


def take_stop_finding(
    session_id: str, gate_rule: str, notes_directory: Path | str | None = None
) -> str | None:
    """Return the finding one gate saved for a session and remove it.

    Args:
        session_id: The session id the Stop payload carried.
        gate_rule: The stem of the gate's file name.
        notes_directory: The temp folder the gate ran with, or this process's own.

    Returns:
        The saved finding, or None when the gate saved none. Notes other rules
        saved stay for the next prompt.
    """
    findings_path = Path(notes_directory or tempfile.gettempdir()) / FINDINGS_FILE_TEMPLATE.format(
        session=session_file_id(session_id)
    )
    if not findings_path.is_file():
        return None
    all_gate_notes: list[str] = []
    all_other_lines: list[str] = []
    for each_line in findings_path.read_text(encoding="utf-8").splitlines(keepends=True):
        record = json.loads(each_line)
        if record.get(RULE_KEY) == gate_rule:
            all_gate_notes.append(record[NOTE_KEY])
        else:
            all_other_lines.append(each_line)
    if all_other_lines:
        findings_path.write_text("".join(all_other_lines), encoding="utf-8")
    else:
        findings_path.unlink()
    assert len(all_gate_notes) <= 1, all_gate_notes
    return all_gate_notes[0] if all_gate_notes else None
