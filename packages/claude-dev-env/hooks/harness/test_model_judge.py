"""The sign-in check for the judge, at the boundary where ``claude auth status`` answers."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from harness.model_judge import chosen_account_home, judge_child_environment, judge_executable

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
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "named-home"))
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


@pytest.mark.parametrize(
    ("decision_text", "expected_home"),
    [
        (json.dumps({"decision": {"action": "run", "home": "C:/picked"}}), "C:/picked"),
        (json.dumps({"decision": {"action": "wait", "home": "C:/spent"}}), None),
        ("picker broke", None),
    ],
)
def test_should_judge_only_on_the_account_the_picker_chooses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, decision_text: str, expected_home: str | None
) -> None:
    if sys.platform != "win32":
        pytest.skip("only a local Windows session picks an account")
    _put_claude_on_path(tmp_path, monkeypatch, '{"loggedIn": true}')
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    picker_path = tmp_path / ".claude" / "scripts" / "account_broker.py"
    picker_path.parent.mkdir(parents=True)
    picker_path.write_text(f"print({decision_text!r})", encoding="utf-8")
    chosen_account_home.cache_clear()
    try:
        assert judge_child_environment().get("CLAUDE_CONFIG_DIR") == expected_home
        assert (judge_executable() is not None) is (expected_home is not None)
    finally:
        chosen_account_home.cache_clear()
