"""Tests that the SessionStart notes go quiet, and the batching paragraph arrives on its own switch, only in an opted-in unattended run."""

from __future__ import annotations

import importlib
import io
import json
import sys
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import pytest

_SESSION_DIRECTORY = Path(__file__).resolve().parent
_HOOKS_ROOT = _SESSION_DIRECTORY.parent
for each_sys_path_entry in (str(_SESSION_DIRECTORY), str(_HOOKS_ROOT)):
    if each_sys_path_entry not in sys.path:
        sys.path.insert(0, each_sys_path_entry)

task_tool_prompt = importlib.import_module("task_tool_prompt")
working_style_prompt = importlib.import_module("working_style_prompt")
advisor_rules_prompt = importlib.import_module("advisor_rules_prompt")
orchestrator_auto_starter = importlib.import_module("orchestrator_auto_starter")
WORKING_STYLE_PROMPT = importlib.import_module(
    "hooks_constants.working_style_prompt_constants"
).WORKING_STYLE_PROMPT
TASK_TOOL_DIRECTIVE = importlib.import_module(
    "hooks_constants.task_tool_prompt_constants"
).TASK_TOOL_DIRECTIVE

RECORDED_BATCHING_PARAGRAPH = (
    "Plan every search and read first, issue them together as parallel tool calls in one response, "
    "do not re-run a search to double-check, answer once the evidence supports it."
)


def _write_opt_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, all_fields: dict[str, object]) -> None:
    opt_in_path = tmp_path / "unattended-adapter.json"
    opt_in_path.write_text(json.dumps(all_fields), encoding="utf-8")
    monkeypatch.setenv("CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE", str(opt_in_path))


@pytest.fixture
def opted_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_opt_in(tmp_path, monkeypatch, {"enabled": True})


@pytest.fixture
def opted_in_with_paragraph(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_opt_in(tmp_path, monkeypatch, {"enabled": True, "send_batching_paragraph": True})


@pytest.fixture
def unattended_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ATTENDED", "0")


@pytest.fixture
def attended_session(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ATTENDED", "1")
    monkeypatch.delenv("CLAUDE_PID", raising=False)


@pytest.fixture
def advisor_configured(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config_directory = tmp_path / "config"
    config_directory.mkdir()
    (config_directory / "settings.json").write_text(
        json.dumps({"advisorModel": "fable"}), encoding="utf-8"
    )
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config_directory))
    monkeypatch.delenv("CLAUDE_CODE_DISABLE_ADVISOR_TOOL", raising=False)
    monkeypatch.setenv("CLAUDE_ORCHESTRATOR_AUTO_STARTER_ENABLED", "1")


def _stdout_of(
    hook_main: Callable[[], object], stdin_payload: dict[str, object] | None = None
) -> str:
    captured_stdout = io.StringIO()
    stdin_text = json.dumps(
        stdin_payload or {"hook_event_name": "SessionStart", "source": "startup"}
    )
    with patch("sys.stdout", captured_stdout), patch("sys.stdin", io.StringIO(stdin_text)):
        hook_main()
    return captured_stdout.getvalue()


def _context_of(stdout_text: str) -> str:
    return str(json.loads(stdout_text)["hookSpecificOutput"]["additionalContext"])


@pytest.mark.usefixtures("opted_in", "unattended_run")
def test_working_style_hook_sends_nothing_while_the_paragraph_switch_is_off() -> None:
    assert _stdout_of(working_style_prompt.main) == ""


@pytest.mark.usefixtures("opted_in_with_paragraph", "unattended_run")
def test_working_style_hook_sends_only_the_batching_paragraph_once_its_switch_is_on() -> None:
    assert _context_of(_stdout_of(working_style_prompt.main)) == RECORDED_BATCHING_PARAGRAPH


@pytest.mark.usefixtures("opted_in", "unattended_run", "advisor_configured")
@pytest.mark.parametrize(
    "hook_name", ["task_tool_prompt", "advisor_rules_prompt", "orchestrator_auto_starter"]
)
def test_other_note_hooks_send_nothing_in_an_opted_in_unattended_run(hook_name: str) -> None:
    hook_module = {
        "task_tool_prompt": task_tool_prompt,
        "advisor_rules_prompt": advisor_rules_prompt,
        "orchestrator_auto_starter": orchestrator_auto_starter,
    }[hook_name]

    assert _stdout_of(hook_module.main) == ""


@pytest.mark.usefixtures("unattended_run")
def test_notes_stay_as_they_were_in_an_unattended_run_without_the_opt_in() -> None:
    assert _context_of(_stdout_of(working_style_prompt.main)) == WORKING_STYLE_PROMPT
    assert _context_of(_stdout_of(task_tool_prompt.main)) == TASK_TOOL_DIRECTIVE


@pytest.mark.usefixtures("opted_in_with_paragraph", "attended_session", "advisor_configured")
def test_notes_stay_as_they_were_in_an_attended_session_with_the_opt_in() -> None:
    assert _context_of(_stdout_of(working_style_prompt.main)) == WORKING_STYLE_PROMPT
    assert _context_of(_stdout_of(task_tool_prompt.main)) == TASK_TOOL_DIRECTIVE
    assert "fable" in _context_of(_stdout_of(advisor_rules_prompt.main))
    assert _stdout_of(orchestrator_auto_starter.main) != ""
