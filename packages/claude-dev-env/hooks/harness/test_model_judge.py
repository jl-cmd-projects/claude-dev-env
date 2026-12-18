"""The sign-in check for the judge, at the boundary where ``claude auth status`` answers."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from harness.model_judge import judge_executable

STATUS_STUB_TEMPLATE = """#!{python}
import sys
sys.stdout.write({status_text!r})
"""


def _put_claude_on_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status_text: str) -> Path:
    executable_folder = tmp_path / "bin"
    executable_folder.mkdir()
    stub_path = executable_folder / "claude"
    stub_path.write_text(STATUS_STUB_TEMPLATE.format(python=sys.executable, status_text=status_text))
    stub_path.chmod(0o755)
    (executable_folder / "claude.cmd").write_text(f'@"{sys.executable}" "%~dp0claude" %*\r\n')
    monkeypatch.setenv("PATH", str(executable_folder))
    return stub_path


@pytest.mark.parametrize(
    ("status_text", "is_ready"),
    [
        ('{"loggedIn": true, "authMethod": "claude.ai"}', True),
        ('{"loggedIn": false, "authMethod": "none"}', False),
        ("error: unknown command 'auth'", True),
    ],
)
def test_should_report_the_judge_only_when_its_sign_in_status_allows_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status_text: str, is_ready: bool
) -> None:
    _put_claude_on_path(tmp_path, monkeypatch, status_text)
    assert (judge_executable() is not None) is is_ready


def test_should_report_no_judge_when_claude_is_not_on_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path / "absent"))
    assert judge_executable() is None
