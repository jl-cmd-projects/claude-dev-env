"""Drive the text-art gate and the closing reply gate the way the host runs them."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

BLOCKING_DIRECTORY = Path(__file__).resolve().parent
REPLY_TOOL = "mcp__hearthbot__reply"
ALL_HOME_VARIABLES = ("HOME", "USERPROFILE", "TMPDIR", "TEMP", "TMP")
USER_EXAMPLE = """```
push ─▶ GitHub ─┬─▶ account EDITOR routine
                ├─▶ account REVIEW routine
                └─▶ account MERGE routine
                         │
                         ▼
                     report
```"""
TREE = "```\nsrc\n├── app.py\n└── util\n    └── paths.py\n```"
ALL_BLOCKED = {
    "user example": USER_EXAMPLE,
    "unfenced flow": "Build\n  |\n  v\nDeploy",
    "single down arrow": "Build\n  ↓\nDeploy",
    "ascii boxes": "```text\n+------+      +------+\n| api  | ---> |  db  |\n+------+      +------+\n```",
    "one ascii box": "+-------+\n| cache |\n+-------+",
    "glyph chain lines": "```\npush → build\nbuild → deploy\n```",
    "tight arrows": "```\n[A]-->[B]\n[B]-->[C]\n```",
    "tight tree": "```\nsrc\n|--app.py\n|--util\n```",
    "plus tree": "```\nsrc\n+-- app.py\n+-- util\n```",
    "thin arrows": "```\nA -> B -> C\n     C -> D\n```",
    "merging branches": "A   B\n \\ /\n  C",
    "typed tree": TREE,
}
ALL_ALLOWED = {
    "inline arrow": "```\nold → new\n```",
    "empty header": "| | |\n|---|---|\n| a | b |",
    "short separator": "| a | b |\n|-|-|\n| ↑ | ↓ |\n| | |",
    "card cells": "Users\n\n↑\n\nSales\n\n↓",
    "caret line": "```\n    x = (\n        ^\nSyntaxError\n```",
    "annotations": "```\ndef a() -> int\ndef b() -> str\n```",
    "menu path": "Open Settings -> Privacy, then Cookies --> Clear.",
    "arrow bullets": "- old → new\n- red → green",
    "markdown table": "| from | to |\n|------|----|\n| a → b | c |",
    "bare table": "from | to\n-----|----\na | b",
    "mermaid": "```mermaid\nflowchart TD\n  A --> B\n  B --> C\n```",
    "image": "![flow](https://example.com/flow.png)",
    "code": "```python\ndef first() -> int:\n    return 1\n\n\ndef second() -> int:\n    return 2\n```",
    "html comments": "```\n<!-- one -->\n<!-- two -->\n```",
    "separator": "Done.\n\n──────────\n\nNext.\n\n──────────",
    "inline code art": "The gate flags `+---+` here.\nIt flags `├─▶` too.",
}


def _run(
    script_name: str, all_payload_fields: dict[str, object], home: Path, **all_variables: str
) -> str:
    completed = subprocess.run(
        [sys.executable, str(BLOCKING_DIRECTORY / script_name)],
        input=json.dumps(all_payload_fields),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, **dict.fromkeys(ALL_HOME_VARIABLES, str(home)), **all_variables},
        check=True,
        timeout=60,
    )
    return completed.stdout


def _send(text: str, home: Path, transcript: Path | None = None, **all_variables: str) -> str:
    payload = {
        "tool_name": REPLY_TOOL,
        "tool_input": {"text": text},
        "session_id": "s-art",
        "transcript_path": str(transcript) if transcript else "",
    }
    return _run("text_art_gate.py", payload, home, **all_variables)


def _transcript(directory: Path, record: dict[str, object]) -> Path:
    path = directory / "transcript.jsonl"
    path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    return path


@pytest.mark.parametrize("case_name", sorted(ALL_BLOCKED))
def test_should_deny_a_message_that_draws_a_diagram(case_name: str, tmp_path: Path) -> None:
    decision = json.loads(_send(ALL_BLOCKED[case_name], tmp_path))["hookSpecificOutput"]

    assert decision["permissionDecision"] == "deny"
    assert "Mermaid" in decision["permissionDecisionReason"]


@pytest.mark.parametrize("case_name", sorted(ALL_ALLOWED))
def test_should_pass_a_message_with_no_drawn_diagram(case_name: str, tmp_path: Path) -> None:
    assert _send(ALL_ALLOWED[case_name], tmp_path) == ""


def _tool_result(content: object) -> dict[str, object]:
    return {"type": "user", "message": {"content": [{"type": "tool_result", "content": content}]}}


NUMBERED_TREE = "1\tsrc\n2\t├── app.py\n3\t└── util\n4\t    └── paths.py"
CODEX_OUTPUT = {"type": "function_call_output", "output": TREE}
TOOL_USE = {"content": [{"type": "tool_use", "input": {"command": TREE}}]}


@pytest.mark.parametrize(
    "record",
    [
        _tool_result(TREE),
        _tool_result([{"type": "text", "text": NUMBERED_TREE}]),
        {"type": "response_item", "payload": CODEX_OUTPUT},
    ],
)
def test_should_pass_lines_a_tool_printed(record: dict[str, object], tmp_path: Path) -> None:
    assert _send(TREE, tmp_path, _transcript(tmp_path, record)) == ""


@pytest.mark.parametrize(
    "record",
    [{"type": "assistant", "message": TOOL_USE}, {"schema": {"type": {"type": "string"}}}],
)
def test_should_deny_art_no_tool_printed(record: dict[str, object], tmp_path: Path) -> None:
    assert "deny" in _send(TREE, tmp_path, _transcript(tmp_path, record))


def test_should_deny_art_in_a_question_preview(tmp_path: Path) -> None:
    option = {"label": "Grid", "preview": ALL_BLOCKED["one ascii box"]}
    question = {"questions": [{"question": "Which?", "options": [option]}]}

    assert "deny" in _run("text_art_gate.py", {"tool_input": question}, tmp_path)


def test_should_log_a_static_reason_and_only_the_matched_line(tmp_path: Path) -> None:
    _send("private words first\n\n" + USER_EXAMPLE, tmp_path)

    log_text = (tmp_path / ".claude" / "logs" / "hook-blocks.log").read_text(encoding="utf-8")
    record = json.loads(log_text)

    assert record["preview"] == "push ─▶ GitHub ─┬─▶ account EDITOR routine"
    assert "push" not in record["reason"]
    assert "private words" not in log_text


def test_should_pass_everything_when_switched_off(tmp_path: Path) -> None:
    assert _send(USER_EXAMPLE, tmp_path, CLAUDE_TEXT_ART_GATE="off") == ""


def test_should_note_a_drawn_closing_reply_without_holding_the_turn(tmp_path: Path) -> None:
    payload = {
        "hook_event_name": "Stop",
        "session_id": "s-art",
        "last_assistant_message": USER_EXAMPLE,
    }

    assert _run("final_reply_gate.py", payload, tmp_path) == ""

    notes = "".join(each.read_text(encoding="utf-8") for each in tmp_path.glob("*s-art*"))
    log_text = (tmp_path / ".claude" / "logs" / "hook-blocks.log").read_text(encoding="utf-8")
    assert "text-art diagram" in notes
    assert json.loads(log_text)["preview"] == "push ─▶ GitHub ─┬─▶ account EDITOR routine"
