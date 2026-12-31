import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS_ROOT = Path(__file__).resolve().parent.parent
GATE_SCRIPT = HOOKS_ROOT / "blocking" / "final_reply_gate.py"
OPEN_TASKS_SCRIPT = HOOKS_ROOT / "blocking" / "open_tasks_stop_gate.py"
NEXT_PROMPT_SCRIPT = HOOKS_ROOT / "session" / "tracking_nudge.py"
SESSION_ID = "s-budget"
REPORT_PROMPT = "open the PR for the sign-in handover fix"
REPORT_RECAP = "PR 12774 is open, the body copy is deleted, checks are not watched"
PULL_REQUEST_LINK = "https://github.com/o/r/pull/12774"
PAST_REPORT = (
    "PR 12774 is open on the theme repository. It runs the NAS Codex sign-in handover with the"
    " theme pipeline Python, so the handover no longer fails on a missing module when the"
    " session starts. I deleted the body copy that repeated the change summary, because the"
    " PR template already holds that text and the reviewer would read it twice. The diff is"
    " one hook file and one test, both under the 400 line aim. I ran the hook in a fresh"
    " container and the sign-in step finished with exit code 0. Checks are not watched by"
    " this session, so nobody will fix a red check unless you ask me to. The merge queue will"
    " pick the PR up once a review round is clean. Tell me if you want me to watch it, or"
    " leave it for the morning coordinator run, which reads open PRs at nine."
)
QUOTED_REPORT = "\n".join(f"> {each_line}" for each_line in PAST_REPORT.split(". "))
SHORT_LINK_REPLY = f"[PR 12774]({PULL_REQUEST_LINK})"
CODE_SPAN_WORDS = ("`a`" + " plain") * 50
EXPLANATION_REPLY = " ".join(["The gate reads the transcript and compares each clause."] * 15)
LOCAL_WORKER_REPORT = PAST_REPORT + " Local worker: it uploads the files. I couldn't read D:\\Reports\\.claude now."
CYRILLIC_REPORT = " ".join(["Сборка прошла на втором сервере после сброса кэша."] * 12)


def prompt_record(prompt_text: str) -> dict[str, object]:
    return {"type": "user", "message": {"role": "user", "content": prompt_text}}


def wrap_up_record(recap_text: str) -> dict[str, object]:
    tool_use = {"type": "tool_use", "id": "w1", "name": "mcp__ccd_turn__wrap_up", "input": {"recap": recap_text}}
    return {"type": "assistant", "message": {"role": "assistant", "content": [tool_use]}}


def run_hook(script_path: Path, hook_input: dict[str, object], home_directory: Path) -> subprocess.CompletedProcess[str]:
    environment = {
        **os.environ,
        "HOME": str(home_directory),
        "USERPROFILE": str(home_directory),
        "TMPDIR": str(home_directory),
        "CLAUDE_CODE_SESSION_ATTENDED": "0",
        "PATH": str(Path(sys.executable).parent),
    }
    return subprocess.run(
        [sys.executable, str(script_path)],
        input=json.dumps(hook_input),
        capture_output=True,
        text=True,
        env=environment,
        check=False,
    )


def run_stop(
    stop_script: Path, tmp_path: Path, reply_text: str | None, all_records: list[dict[str, object]], agent_id: str = ""
) -> subprocess.CompletedProcess[str]:
    transcript_path = tmp_path / "session.jsonl"
    transcript_path.write_text("\n".join(json.dumps(each_record) for each_record in all_records), encoding="utf-8")
    stop_input: dict[str, object] = {
        "hook_event_name": "Stop",
        "session_id": SESSION_ID,
        "stop_hook_active": False,
        "last_assistant_message": reply_text,
        "transcript_path": str(transcript_path),
    }
    if agent_id:
        stop_input["agent_id"] = agent_id
    return run_hook(stop_script, stop_input, tmp_path)


def stop_then_next_prompt(
    tmp_path: Path, reply_text: str | None, all_records: list[dict[str, object]], agent_id: str = ""
) -> tuple[subprocess.CompletedProcess[str], str]:
    stop_run = run_stop(GATE_SCRIPT, tmp_path, reply_text, all_records, agent_id)
    prompt_input = {
        "hook_event_name": "UserPromptSubmit",
        "session_id": SESSION_ID,
        "prompt": "ok",
        "transcript_path": str(tmp_path / "session.jsonl"),
    }
    prompt_run = run_hook(NEXT_PROMPT_SCRIPT, prompt_input, tmp_path)
    prompt_output = json.loads(prompt_run.stdout) if prompt_run.stdout.strip() else {}
    return stop_run, str(prompt_output.get("hookSpecificOutput", {}).get("additionalContext", ""))


@pytest.mark.parametrize(
    ("reply_text", "all_records", "expected_note_start"),
    [
        (
            PAST_REPORT,
            [prompt_record(REPORT_PROMPT), wrap_up_record(REPORT_RECAP)],
            'Your last closing reply repeated "PR 12774 is open on the theme repository"',
        ),
        (
            "Jon makes backups.",
            [prompt_record(REPORT_PROMPT), wrap_up_record("Jon will make backups")],
            'Your last closing reply repeated "Jon makes backups"',
        ),
        (PAST_REPORT, [prompt_record(REPORT_PROMPT)], "Your last closing reply had 147 words outside code, and the cap is 80."),
        (QUOTED_REPORT, [prompt_record("how did the builds go?")], "Your last closing reply had 147 words outside code"),
        (CODE_SPAN_WORDS, [prompt_record(REPORT_PROMPT)], "Your last closing reply had 100 words outside code"),
        (CYRILLIC_REPORT, [prompt_record(REPORT_PROMPT)], "Your last closing reply had 96 words outside code"),
        (PAST_REPORT, [prompt_record("fix the sign-in hook and find out why it fails")], "had 147 words"),
        (PAST_REPORT, [prompt_record("update the PR body to describe the change")], "had 147 words"),
        (PAST_REPORT, [prompt_record("add a detailed test for the parser")], "had 147 words"),
        (PAST_REPORT, [prompt_record("the doc already explains setup, so open the PR")], "had 147 words"),
    ],
)
def test_should_allow_the_stop_and_carry_one_note_to_the_next_prompt(
    tmp_path: Path, reply_text: str, all_records: list[dict[str, object]], expected_note_start: str
) -> None:
    stop_run, next_context = stop_then_next_prompt(tmp_path, reply_text, all_records)
    assert (stop_run.returncode, stop_run.stdout) == (0, "")
    assert expected_note_start in next_context
    assert next_context.count("Your last closing reply") == 1


@pytest.mark.parametrize(
    ("reply_text", "all_records", "agent_id"),
    [
        (SHORT_LINK_REPLY, [prompt_record(REPORT_PROMPT), wrap_up_record(REPORT_RECAP)], ""),
        (EXPLANATION_REPLY, [prompt_record("explain how the gate finds a repeated fact")], ""),
        (EXPLANATION_REPLY, [prompt_record("Why does the gate flag this reply?")], ""),
        (EXPLANATION_REPLY, [prompt_record("The gate fired. So why did it fire?")], ""),
        (EXPLANATION_REPLY, [prompt_record("Describe how the gate reads a clause.")], ""),
        (EXPLANATION_REPLY, [prompt_record("can you describe the flow")], ""),
        (EXPLANATION_REPLY, [prompt_record("tell me why it fired")], ""),
        (EXPLANATION_REPLY, [prompt_record("What failed and why?")], ""),
        (EXPLANATION_REPLY, [prompt_record("hey, why did it fail?")], ""),
        (EXPLANATION_REPLY, [prompt_record("I want to know why the build broke")], ""),
        (EXPLANATION_REPLY, [prompt_record("any idea why this is slow")], ""),
        (EXPLANATION_REPLY, [prompt_record("hey, why does the push\nfail on this branch?")], ""),
        (EXPLANATION_REPLY, [prompt_record("give me a detailed explanation, please")], ""),
        (EXPLANATION_REPLY, [prompt_record("send an explanation of the retry logic")], ""),
        (EXPLANATION_REPLY, [prompt_record("I need an explanation")], ""),
        (PAST_REPORT, [prompt_record(REPORT_PROMPT), wrap_up_record(REPORT_RECAP)], "a1b2c3"),
    ],
)
def test_should_leave_no_note_for_a_link_line_an_explanation_or_a_subagent_reply(
    tmp_path: Path, reply_text: str, all_records: list[dict[str, object]], agent_id: str
) -> None:
    stop_run, next_context = stop_then_next_prompt(tmp_path, reply_text, all_records, agent_id)
    assert (stop_run.returncode, stop_run.stdout) == (0, "")
    assert "Your last closing reply" not in next_context


def test_should_carry_both_findings_for_a_long_reply_with_a_garbled_path(tmp_path: Path) -> None:
    garbled_path_report = PAST_REPORT + " The log is at D:\\Reports\\.claude now."
    stop_run, next_context = stop_then_next_prompt(tmp_path, garbled_path_report, [prompt_record(REPORT_PROMPT)])
    assert (stop_run.returncode, stop_run.stdout, stop_run.stderr) == (0, "", "")
    assert 'Path "D:\\Reports' in next_context
    assert "Your last closing reply" in next_context


@pytest.mark.parametrize(
    ("later_reply", "agent_id", "is_note_expected"),
    [
        (SHORT_LINK_REPLY, "", False),
        (SHORT_LINK_REPLY, "a1b2c3", True),
        ("The log is at D:\\Reports\\.claude now.", "a1b2c3", True),
        (LOCAL_WORKER_REPORT, "", True),
        (None, "", True),
    ],
)
def test_should_drop_the_notes_of_an_earlier_reply_only_after_a_later_main_stop(
    tmp_path: Path, later_reply: str | None, agent_id: str, is_note_expected: bool
) -> None:
    all_records = [prompt_record(REPORT_PROMPT)]
    run_stop(GATE_SCRIPT, tmp_path, LOCAL_WORKER_REPORT, all_records)
    run_stop(OPEN_TASKS_SCRIPT, tmp_path, LOCAL_WORKER_REPORT, all_records)
    run_stop(OPEN_TASKS_SCRIPT, tmp_path, later_reply, all_records, agent_id)
    _, next_context = stop_then_next_prompt(tmp_path, later_reply, all_records, agent_id)
    for each_note in ("Your last closing reply had 158 words", "Local worker", "I couldn't", 'Path "D:\\Reports\\.claude"'):
        assert (each_note in next_context) is is_note_expected, each_note
