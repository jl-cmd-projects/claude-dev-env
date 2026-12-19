import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

GATE_SCRIPT = Path(__file__).resolve().parent / "final_reply_gate.py"
REPORT_PROMPT = "open the PR for the sign-in handover fix"
REPORT_RECAP = "PR 12774 is open, the body copy is deleted, checks are not watched"
PULL_REQUEST_LINK = "https://github.com/Echo-Visuals-Inc/python-automation/pull/12774"
PAST_REPORT = (
    "PR 12774 is open on python-automation. It runs the NAS Codex sign-in handover with the"
    " theme pipeline Python, so the handover no longer fails on a missing module when the"
    " session starts. I deleted the body copy that repeated the change summary, because the"
    " PR template already holds that text and the reviewer would read it twice. The diff is"
    " one hook file and one test, both under the 400 line aim. I ran the hook in a fresh"
    " container and the sign-in step finished with exit code 0. Checks are not watched by"
    " this session, so nobody will fix a red check unless you ask me to. The merge queue will"
    " pick the PR up once a review round is clean. Tell me if you want me to watch it, or"
    " leave it for the morning coordinator run, which reads open PRs at nine."
)
SHORT_LINK_REPLY = f"[PR 12774]({PULL_REQUEST_LINK})"
CODE_SPAN_WORDS = ("`a`" + " plain") * 50
EXPLANATION_REPLY = " ".join(["The gate reads the transcript and compares each clause."] * 15)


def prompt_record(prompt_text: str) -> dict[str, object]:
    return {"type": "user", "message": {"role": "user", "content": prompt_text}}


def wrap_up_record(recap_text: str) -> dict[str, object]:
    tool_use = {
        "type": "tool_use",
        "id": "w1",
        "name": "mcp__ccd_turn__wrap_up",
        "input": {"recap": recap_text},
    }
    return {"type": "assistant", "message": {"role": "assistant", "content": [tool_use]}}


def run_gate_script(
    tmp_path: Path, reply_text: str, all_records: list[dict[str, object]], agent_id: str = ""
) -> subprocess.CompletedProcess[str]:
    transcript_path = tmp_path / "session.jsonl"
    transcript_path.write_text(
        "\n".join(json.dumps(each_record) for each_record in all_records), encoding="utf-8"
    )
    hook_input: dict[str, object] = {
        "hook_event_name": "Stop",
        "stop_hook_active": False,
        "last_assistant_message": reply_text,
        "transcript_path": str(transcript_path),
    }
    if agent_id:
        hook_input["agent_id"] = agent_id
    environment = {
        **os.environ,
        "HOME": str(tmp_path),
        "USERPROFILE": str(tmp_path),
        "CLAUDE_CODE_SESSION_ATTENDED": "0",
    }
    return subprocess.run(
        [sys.executable, str(GATE_SCRIPT)],
        input=json.dumps(hook_input),
        capture_output=True,
        text=True,
        env=environment,
        check=False,
    )


def test_should_refuse_the_past_report_for_repeating_the_recap(tmp_path: Path) -> None:
    gate_run = run_gate_script(
        tmp_path, PAST_REPORT, [prompt_record(REPORT_PROMPT), wrap_up_record(REPORT_RECAP)]
    )
    reason = json.loads(gate_run.stdout)["reason"]
    assert gate_run.returncode == 2
    assert reason.startswith('The closing reply repeats "PR 12774 is open on python-automation"')
    assert "words outside code" not in reason


def test_should_refuse_the_past_report_for_length_when_no_recap_was_sent(tmp_path: Path) -> None:
    gate_run = run_gate_script(tmp_path, PAST_REPORT, [prompt_record(REPORT_PROMPT)])
    reason = json.loads(gate_run.stdout)["reason"]
    assert gate_run.returncode == 2
    assert reason.startswith("The closing reply has 145 words outside code, and the cap is 80.")
    assert "repeats" not in reason


def test_should_count_each_code_span_as_one_word(tmp_path: Path) -> None:
    gate_run = run_gate_script(tmp_path, CODE_SPAN_WORDS, [prompt_record(REPORT_PROMPT)])
    assert "has 100 words" in json.loads(gate_run.stdout)["reason"]


@pytest.mark.parametrize(
    ("reply_text", "all_records", "agent_id"),
    [
        (SHORT_LINK_REPLY, [prompt_record(REPORT_PROMPT), wrap_up_record(REPORT_RECAP)], ""),
        (EXPLANATION_REPLY, [prompt_record("explain how the gate finds a repeated fact")], ""),
        (PAST_REPORT, [prompt_record(REPORT_PROMPT), wrap_up_record(REPORT_RECAP)], "a1b2c3"),
    ],
)
def test_should_allow_a_link_line_an_explanation_and_a_subagent_reply(
    tmp_path: Path, reply_text: str, all_records: list[dict[str, object]], agent_id: str
) -> None:
    gate_run = run_gate_script(tmp_path, reply_text, all_records, agent_id)
    assert (gate_run.returncode, gate_run.stdout) == (0, "")
