"""Drives the PR babysit gate as each host does, with one payload per run on stdin."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOK_SCRIPT = Path(__file__).resolve().parent / "pr_babysit_model_gate.py"
WATCH_COMMAND = "gh pr checks 12 --watch"
GUIDE_PATH = "/root/.claude/plugins/pstack/skills/poteto-mode/playbooks/babysit.md"


def _deny_reason(
    tool_name: str, tool_input: dict[str, object], is_antigravity: bool = False, **fields: object
) -> str:
    environment = {**os.environ, "ANTIGRAVITY_HOOK_BRIDGE": "1" if is_antigravity else "0"}
    completed = subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)],
        input=json.dumps({"tool_name": tool_name, "tool_input": tool_input, **fields}),
        capture_output=True,
        text=True,
        check=True,
        env=environment,
    )
    if not completed.stdout:
        return ""
    decision = json.loads(completed.stdout)["hookSpecificOutput"]
    assert decision["permissionDecision"] == "deny"
    return decision["permissionDecisionReason"]


@pytest.mark.parametrize(
    ("tool_name", "tool_input"),
    [
        ("Skill", {"skill": "pstack:babysit"}),
        ("Read", {"file_path": GUIDE_PATH}),
        ("mcp__claude-code-remote__subscribe_pr_activity", {"pullNumber": 12}),
        ("Bash", {"command": f"cat {GUIDE_PATH}"}),
        ("Bash", {"command": f"sed -n 1,20p {GUIDE_PATH}"}),
        ("Bash", {"command": WATCH_COMMAND}),
        ("Bash", {"command": "/x/scripts/watch-pr/watch-pr 12"}),
        ("Bash", {"command": "bash /x/watch-pr 12"}),
        ("Bash", {"command": "sleep 240 && gh pr view 12 --json state"}),
        ("Bash", {"command": "while :; do gh api repos/o/r/pulls/12; sleep 60; done"}),
        ("Bash", {"command": "watch -n 60 gh pr checks 12"}),
        ("Monitor", {"command": "until gh pr checks 12; do sleep 60; done"}),
        ("Bash", {"command": "sleep 60; gh api -X GET repos/o/r/pulls/12"}),
        ("Bash", {"command": "bun /x/watch-pr 12"}),
        ("Bash", {"command": "bun run /x/watch-pr 12"}),
        ("Bash", {"command": "gh run watch 123"}),
        ("Bash", {"command": "while :; do gh api -X GET -F per_page=10 repos/o/r/pulls/12; sleep 60; done"}),
        ("Bash", {"command": "bash -c 'while :; do gh pr checks 12; done'"}),
        ("Bash", {"command": "bash -x /x/watch-pr 12"}),
        ("PowerShell", {"command": "C:/x/watch-pr.cmd 12"}),
        ("Bash", {"command": 'bash -c "sleep 60\ngh pr view 12"'}),
        ("Monitor", {"command": "until gh pr checks 12; do sleep 5; done"}),
        ("PowerShell", {"command": "while ($true) { gh pr checks 12; Start-Sleep -Seconds 60 }"}),
    ],
)
def test_should_send_babysitting_on_opus_to_a_sonnet_low_helper(
    tool_name: str, tool_input: dict[str, object]
) -> None:
    reason = _deny_reason(
        tool_name, tool_input, model="claude-opus-5-6", effort={"level": "medium"}
    )
    assert 'model "sonnet", effort "low"' in reason
    assert "claude-opus-5-6 at medium" in reason
    assert "end your turn" in reason
    assert (
        _deny_reason(tool_name, tool_input, model="claude-sonnet-5-6", effort={"level": "low"})
        == ""
    )


@pytest.mark.parametrize(
    ("tool_name", "tool_input"),
    [
        ("Skill", {"skill": "pstack:poteto-mode"}),
        ("Read", {"file_path": "/home/dev/pstack/skills/poteto-mode/playbooks/babysit.md"}),
        ("Bash", {"command": "gh pr view 12"}),
        ("Bash", {"command": "watch-pr 12 --status-only"}),
        ("Bash", {"command": f'echo "{WATCH_COMMAND}"'}),
        ("Read", {"file_path": "/home/dev/repo/.claude/skills/babysit/SKILL.md"}),
        ("Bash", {"command": "command -v watch-pr"}),
        ("Bash", {"command": f"sed -i s/a/b/ {GUIDE_PATH}"}),
        ("Bash", {"command": f"sed -n -i.bak s/a/b/ {GUIDE_PATH}"}),
        ("Bash", {"command": f"sed --in-place=.bak s/a/b/ {GUIDE_PATH}"}),
        ("Bash", {"command": 'git commit -m "docs\n\nwatch-pr 12\nsleep 60\ngh pr view 12\n"'}),
        ("Bash", {"command": "gh api repos/o/r/pulls/12/comments -f body=done; sleep 60"}),
        ("Bash", {"command": "sleep 60; curl localhost"}),
        ("Bash", {"command": "gh pr view 12; while :; do gh run view 1; sleep 60; done"}),
        ("Bash", {"command": "gh pr checks 12 --watch=false"}),
        ("Bash", {"command": "gh pr view 12; watch -n 60 date"}),
        ("Bash", {"command": "gh pr view 12; while :; do gh run view 1; done"}),
        ("Bash", {"command": "gh api repos/o/r/pulls/12/comments -fbody=done; sleep 30"}),
        ("Bash", {"command": 'echo x <<<y; git commit -m "a\n\nwatch-pr 12\n"'}),
        ("Bash", {"command": "gh api -X PATCH repos/o/r/pulls/12; sleep 30"}),
        (
            "Bash",
            {"command": "gh api --method=DELETE repos/o/r/pulls/12/requested_reviewers; sleep 30"},
        ),
        ("Bash", {"command": "while :; do gh run view 1; sleep 60; done"}),
    ],
)
def test_should_pass_work_that_is_not_babysitting(
    tool_name: str, tool_input: dict[str, object]
) -> None:
    assert _deny_reason(tool_name, tool_input, model="claude-opus-5-6") == ""


def test_should_refuse_a_guide_read_under_a_configured_install_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    guide = tmp_path / "plugins" / "pstack" / "playbooks" / "babysit.md"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    assert _deny_reason("Read", {"file_path": str(guide)}, model="claude-opus-5-6")
    assert _deny_reason("Bash", {"command": f"cat {guide}"}, model="claude-opus-5-6")


def test_should_refuse_opus_under_a_bedrock_model_id() -> None:
    reason = _deny_reason("Bash", {"command": WATCH_COMMAND}, model="us.anthropic.claude-opus-5-6")
    assert 'model "sonnet", effort "low"' in reason


def test_should_refuse_sonnet_above_low_and_pass_a_payload_without_a_model() -> None:
    tool_input = {"command": WATCH_COMMAND}
    assert _deny_reason("Bash", tool_input, model="claude-sonnet-5-6", effort={"level": "high"})
    assert _deny_reason("Bash", tool_input) == ""


@pytest.mark.parametrize(
    ("model", "effort", "is_refused"),
    [
        ("gpt-6.2-sol", "low", False),
        ("gpt-6.2-sol", "high", True),
        ("gpt-5.6-luna", "low", True),
        ("gpt-6.2-sol", None, False),
    ],
)
def test_should_read_the_codex_effort_from_the_rollout(
    tmp_path: Path, model: str, effort: str | None, is_refused: bool
) -> None:
    rollout = tmp_path / "rollout.jsonl"
    all_records = [
        {"type": "turn_context", "payload": {"turn_id": "t2", "effort": effort}},
        {"type": "turn_context", "payload": {"turn_id": "t3", "effort": "xhigh"}},
    ]
    rollout.write_text("\n".join(map(json.dumps, all_records)), encoding="utf-8")
    reason = _deny_reason(
        "exec_command",
        {"cmd": WATCH_COMMAND},
        model=model,
        turn_id="t2",
        transcript_path=str(rollout),
    )
    assert bool(reason) == is_refused
    assert not is_refused or 'model "gpt-6.2-sol" and reasoning_effort "low"' in reason


@pytest.mark.parametrize(
    ("model", "is_refused"),
    [("gemini-helium-high", False), ("gemini-helium-low", True), ("claude-opus-5-6", True)],
)
def test_should_keep_antigravity_babysitting_on_helium_high(model: str, is_refused: bool) -> None:
    reason = _deny_reason("Bash", {"command": WATCH_COMMAND}, is_antigravity=True, model=model)
    assert bool(reason) == is_refused
    assert not is_refused or "--model gemini-helium-high" in reason
