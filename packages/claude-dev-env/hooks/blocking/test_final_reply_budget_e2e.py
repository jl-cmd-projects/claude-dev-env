import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS_ROOT = Path(__file__).resolve().parent.parent
GATE_SCRIPT = HOOKS_ROOT / "blocking" / "final_reply_gate.py"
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
    }
    return subprocess.run(
        [sys.executable, str(script_path)],
        input=json.dumps(hook_input),
        capture_output=True,
        text=True,
        env=environment,
        check=False,
    )


def stop_then_next_prompt(
    tmp_path: Path, reply_text: str, all_records: list[dict[str, object]], agent_id: str = ""
) -> tuple[subprocess.CompletedProcess[str], str]:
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
    stop_run = run_hook(GATE_SCRIPT, stop_input, tmp_path)
    prompt_input = {
        "hook_event_name": "UserPromptSubmit",
        "session_id": SESSION_ID,
        "prompt": "ok",
        "transcript_path": str(transcript_path),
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
        (PAST_REPORT, [prompt_record(REPORT_PROMPT), wrap_up_record(REPORT_RECAP)], "a1b2c3"),
    ],
)
def test_should_leave_no_note_for_a_link_line_an_explanation_or_a_subagent_reply(
    tmp_path: Path, reply_text: str, all_records: list[dict[str, object]], agent_id: str
) -> None:
    stop_run, next_context = stop_then_next_prompt(tmp_path, reply_text, all_records, agent_id)
    assert (stop_run.returncode, stop_run.stdout) == (0, "")
    assert "Your last closing reply" not in next_context


def test_should_carry_only_the_other_check_finding_for_a_reply_it_catches(tmp_path: Path) -> None:
    garbled_path_report = PAST_REPORT + " The log is at D:\\Reports\\.claude now."
    stop_run, next_context = stop_then_next_prompt(tmp_path, garbled_path_report, [prompt_record(REPORT_PROMPT)])
    assert (stop_run.returncode, stop_run.stdout, stop_run.stderr) == (0, "", "")
    assert 'Path "D:\\Reports' in next_context
    assert "Your last closing reply" not in next_context
