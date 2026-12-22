"""Run every hooks.json command hook a question starts on a question that follows a long brief."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent.parent.parent
HOOKS_JSON_PATH = PACKAGE_ROOT / "hooks" / "hooks.json"
QUESTION_TOOL_NAME = "AskUserQuestion"
QUESTION_TOOL_USE_ID = "toolu_long_brief_question"
LONG_BRIEF = " ".join(["The release plan moves the parser and the writer into one module."] * 60)
LIST_BRIEF = "\n".join(
    f"- Option {each_number} keeps the parser apart." for each_number in range(1, 21)
)
QUESTION_INPUT = {
    "questions": [
        {
            "question": "Which layout should the parser use?",
            "header": "Layout",
            "multiSelect": False,
            "options": [
                {"label": "One module", "description": "The parser and writer share one file."},
                {"label": "Two modules", "description": "The parser and writer stay apart."},
            ],
        }
    ]
}


MODEL_JUDGE_SCRIPT = "ask_judge.py"


def question_command_hooks() -> list[str]:
    hook_settings = json.loads(HOOKS_JSON_PATH.read_text(encoding="utf-8-sig"))
    command_lines = []
    for each_group in hook_settings["hooks"]["PreToolUse"]:
        matcher_text = each_group.get("matcher", "")
        matches_every_tool = matcher_text in ("", "*")
        if not matches_every_tool and QUESTION_TOOL_NAME not in matcher_text.split("|"):
            continue
        for each_hook in each_group["hooks"]:
            if each_hook["type"] == "command" and MODEL_JUDGE_SCRIPT not in each_hook["command"]:
                command_lines.append(each_hook["command"])
    return command_lines


def write_transcript(transcript_path: Path, brief_text: str) -> None:
    prompt_record = {
        "type": "user",
        "message": {"role": "user", "content": "Plan the parser layout."},
    }
    question_call = {
        "type": "tool_use",
        "id": QUESTION_TOOL_USE_ID,
        "name": QUESTION_TOOL_NAME,
        "input": QUESTION_INPUT,
    }
    assistant_record = {
        "type": "assistant",
        "message": {
            "role": "assistant",
            "content": [{"type": "text", "text": brief_text}, question_call],
        },
    }
    transcript_path.write_text(
        "\n".join(json.dumps(each_record) for each_record in (prompt_record, assistant_record))
        + "\n",
        encoding="utf-8",
    )


def run_command_hook(
    command_line: str, transcript_path: Path, home_directory: Path
) -> subprocess.CompletedProcess[str]:
    script_text = command_line.replace("${CLAUDE_PLUGIN_ROOT}", str(PACKAGE_ROOT))
    script_path = re.sub(r"^python3?\s+", "", script_text)
    hook_input = {
        "hook_event_name": "PreToolUse",
        "session_id": "s-long-brief",
        "tool_name": QUESTION_TOOL_NAME,
        "tool_use_id": QUESTION_TOOL_USE_ID,
        "tool_input": QUESTION_INPUT,
        "transcript_path": str(transcript_path),
        "cwd": str(home_directory),
    }
    environment = {
        **os.environ,
        "HOME": str(home_directory),
        "USERPROFILE": str(home_directory),
        "TMPDIR": str(home_directory),
        "CLAUDE_PROJECT_DIR": str(home_directory / "project"),
    }
    return subprocess.run(
        [sys.executable, script_path],
        input=json.dumps(hook_input),
        capture_output=True,
        text=True,
        env=environment,
        cwd=home_directory,
        check=False,
        timeout=60,
    )


def assert_no_hook_refuses(brief_text: str, tmp_path: Path) -> None:
    transcript_path = tmp_path / "session.jsonl"
    write_transcript(transcript_path, brief_text)
    (tmp_path / "project").mkdir()
    step_notes_flag = tmp_path / ".claude" / ".step-notes-on"
    step_notes_flag.parent.mkdir()
    step_notes_flag.touch()
    command_lines = question_command_hooks()
    for each_wildcard_script in ("nested_project_hooks.py", "step_note_gate.py"):
        assert any(each_wildcard_script in each_command for each_command in command_lines)
    for each_command in command_lines:
        completed = run_command_hook(each_command, transcript_path, tmp_path)
        assert completed.returncode == 0, (each_command, completed.stderr)
        for each_refusal_token in ('"deny"', '"block"'):
            assert each_refusal_token not in completed.stdout, (each_command, completed.stdout)


def test_question_after_a_720_word_brief_reaches_the_user(tmp_path: Path) -> None:
    assert_no_hook_refuses(LONG_BRIEF, tmp_path)


def test_question_after_a_20_item_list_reaches_the_user(tmp_path: Path) -> None:
    assert_no_hook_refuses(LIST_BRIEF, tmp_path)
