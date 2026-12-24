"""Prove the managed gate installer against a temporary Program Files folder."""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import install_managed_account_gate as installer


@pytest.fixture
def program_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "ClaudeCode"
    monkeypatch.setattr(installer, "PROGRAM_FOLDER", folder)
    monkeypatch.setattr(installer, "can_read_process_chain", lambda: True)
    monkeypatch.setattr(sys, "argv", ["install"])
    return folder


def _all_files(folder: Path) -> list[Path]:
    return [each for each in folder.rglob("*") if each.is_file()]


@pytest.mark.skipif(sys.platform != "win32", reason="the gate runs only on Windows")
def test_the_managed_command_runs_the_protected_copy(program_folder: Path) -> None:
    assert installer.main() == 0
    settings = json.loads((program_folder / installer.SETTINGS_PART).read_text(encoding="utf-8"))
    all_words = shlex.split(settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"])
    assert all_words[1:4] == ["-I", "-X", "utf8"]
    assert Path(all_words[4]).is_relative_to(program_folder)
    done = subprocess.run(all_words, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr


def test_it_refuses_when_the_gate_could_not_read_the_chain(
    program_folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(installer, "can_read_process_chain", lambda: False)
    assert installer.main() == 1
    assert "-s -m pip install psutil" in capsys.readouterr().err
    assert not program_folder.exists()


def test_it_refuses_when_the_copy_fails(program_folder: Path) -> None:
    program_folder.mkdir()
    (program_folder / "hooks").write_text("a file where the folder belongs", encoding="utf-8")
    assert installer.main() == 1
    assert not (program_folder / installer.SETTINGS_PART).exists()


def test_remove_deletes_only_what_it_installed(
    program_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert installer.main() == 0
    other_file = program_folder / "hooks" / "blocking" / "other.py"
    other_file.write_text("", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["install", "--remove"])
    assert installer.main() == 0
    assert _all_files(program_folder) == [other_file]
