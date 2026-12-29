import io
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest

import verify_before_acting

ACTING_MESSAGE_ID = "msg_acting"
EARLIER_MESSAGE_ID = "msg_earlier"
TOOL_USE_ID = "toolu_target"
HEDGED_SENTENCE = "The config probably lives in settings.json."
CLEAN_SENTENCE = "The config lives in settings.json, as the read above showed."
LOG_RELATIVE_PATH = Path(".claude") / "logs" / "verify-before-acting.jsonl"
WRITE_INPUT = {"file_path": "settings.json", "content": "{}"}


def thinking_record(message_id: str, thinking_text: str) -> dict[str, object]:
    return {
        "type": "assistant",
        "message": {
            "id": message_id,
            "role": "assistant",
            "content": [{"type": "thinking", "thinking": thinking_text, "signature": "sig"}],
        },
    }


def tool_use_record(
    message_id: str, tool_use_id: str, tool_name: str, tool_input: dict[str, object]
) -> dict[str, object]:
    return {
        "type": "assistant",
        "message": {
            "id": message_id,
            "role": "assistant",
            "content": [
                {"type": "tool_use", "id": tool_use_id, "name": tool_name, "input": tool_input}
            ],
        },
    }


def tool_result_record(tool_use_id: str) -> dict[str, object]:
    return {
        "type": "user",
        "message": {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": tool_use_id, "content": "ok"}],
        },
    }


def write_transcript(directory: Path, all_lines: list[object]) -> Path:
    transcript_path = directory / "transcript.jsonl"
    all_texts = [
        each_line if isinstance(each_line, str) else json.dumps(each_line)
        for each_line in all_lines
    ]
    transcript_path.write_text("\n".join(all_texts) + "\n", encoding="utf-8")
    return transcript_path


def acting_transcript(
    directory: Path, thinking_text: str, tool_name: str, tool_input: dict[str, object]
) -> Path:
    return write_transcript(
        directory,
        [
            thinking_record(ACTING_MESSAGE_ID, thinking_text),
            tool_use_record(ACTING_MESSAGE_ID, TOOL_USE_ID, tool_name, tool_input),
        ],
    )


def run_hook(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tool_name: str,
    tool_input: dict[str, object],
    transcript_path: Path,
) -> tuple[int, str]:
    hook_input = {
        "hook_event_name": "PostToolUse",
        "tool_name": tool_name,
        "tool_input": tool_input,
        "tool_use_id": TOOL_USE_ID,
        "transcript_path": str(transcript_path),
    }
    monkeypatch.setattr(
        "sys.stdin", io.TextIOWrapper(io.BytesIO(json.dumps(hook_input).encode("utf-8")))
    )
    exit_code = verify_before_acting.main()
    return exit_code, capsys.readouterr().out


def logged_outcomes(home_directory: Path) -> list[str]:
    log_path = home_directory / LOG_RELATIVE_PATH
    if not log_path.exists():
        return []
    all_records = [
        json.loads(each_line)
        for each_line in log_path.read_text(encoding="utf-8").splitlines()
        if each_line
    ]
    return [each_record["outcome"] for each_record in all_records]


def expected_block(tool_name: str) -> dict[str, object]:
    return {
        "decision": "block",
        "reason": (
            f"This {tool_name} call ran with an unchecked claim behind it. "
            "Check the claims it rests on now with a read-only tool, then continue. "
            "If a check contradicts the call, undo this change first."
        ),
        "hookSpecificOutput": {"hookEventName": "PostToolUse"},
    }


def expected_advisory(tool_name: str) -> dict[str, object]:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": (
                f"This {tool_name} call started with an unchecked claim behind it. "
                "Check the claims it rests on with a read-only tool before you act on the "
                "agent's result. If one is wrong, send the agent a correction or stop it."
            ),
        }
    }


@pytest.fixture(autouse=True)
def isolated_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(verify_before_acting, "TRANSCRIPT_POLL_LIMIT_SECONDS", 0.3)


def test_should_block_a_hedged_write_whose_record_lands_after_the_hook_starts(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = write_transcript(tmp_path, [thinking_record(EARLIER_MESSAGE_ID, "Start.")])
    late_lines = "".join(
        json.dumps(each_record) + "\n"
        for each_record in (
            thinking_record(ACTING_MESSAGE_ID, HEDGED_SENTENCE),
            tool_use_record(ACTING_MESSAGE_ID, TOOL_USE_ID, "Write", WRITE_INPUT),
        )
    )

    def append_late_lines() -> None:
        with transcript_path.open("a", encoding="utf-8") as transcript_file:
            transcript_file.write(late_lines)

    writer = threading.Timer(0.15, append_late_lines)
    writer.start()
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Write", WRITE_INPUT, transcript_path)
    writer.join()

    assert exit_code == 0
    assert json.loads(stdout_text) == expected_block("Write")
    assert logged_outcomes(tmp_path) == ["blocked"]


def test_should_allow_and_log_unseen_when_the_record_never_lands(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = write_transcript(tmp_path, [thinking_record(EARLIER_MESSAGE_ID, "Start.")])
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Write", WRITE_INPUT, transcript_path)
    assert (exit_code, stdout_text) == (0, "")
    assert logged_outcomes(tmp_path) == ["reasoning_unseen"]


def test_should_block_a_write_after_hedged_reasoning(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = acting_transcript(
        tmp_path, f"I need the config.\n{HEDGED_SENTENCE} Writing it now.", "Write", WRITE_INPUT
    )
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Write", WRITE_INPUT, transcript_path)
    assert exit_code == 0
    assert json.loads(stdout_text) == expected_block("Write")
    assert logged_outcomes(tmp_path) == ["blocked"]


def test_should_log_the_matched_hedge_phrase_and_no_sentence_on_a_block(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = acting_transcript(tmp_path, HEDGED_SENTENCE, "Write", WRITE_INPUT)
    run_hook(monkeypatch, capsys, "Write", WRITE_INPUT, transcript_path)
    log_text = (tmp_path / LOG_RELATIVE_PATH).read_text(encoding="utf-8")
    log_record = json.loads(log_text.splitlines()[0])
    assert log_record["tool_name"] == "Write"
    assert log_record["tool_use_id"] == TOOL_USE_ID
    assert log_record["hedge_phrase"] == "probably"
    assert log_record["timestamp"]
    assert HEDGED_SENTENCE not in log_text
    assert "lives in settings.json" not in log_text


@pytest.mark.parametrize("tool_name", ["Write", "Agent"])
def test_should_send_no_text_from_the_thinking(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    tool_name: str,
) -> None:
    tool_input = WRITE_INPUT if tool_name == "Write" else AGENT_INPUT
    transcript_path = acting_transcript(
        tmp_path, f"I need the config.\n{HEDGED_SENTENCE} Writing it now.", tool_name, tool_input
    )
    exit_code, stdout_text = run_hook(monkeypatch, capsys, tool_name, tool_input, transcript_path)
    assert exit_code == 0
    assert stdout_text
    assert HEDGED_SENTENCE not in stdout_text
    for each_word in ("config", "settings.json", "Writing it now", "probably", "lives"):
        assert each_word not in stdout_text
    hook_blocks_log = tmp_path / ".claude" / "logs" / "hook-blocks.log"
    if hook_blocks_log.exists():
        assert HEDGED_SENTENCE not in hook_blocks_log.read_text(encoding="utf-8")


def test_should_send_one_message_when_the_hook_runs_twice_for_one_call(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = acting_transcript(tmp_path, HEDGED_SENTENCE, "Write", WRITE_INPUT)
    first_exit_code, first_output = run_hook(
        monkeypatch, capsys, "Write", WRITE_INPUT, transcript_path
    )
    second_exit_code, second_output = run_hook(
        monkeypatch, capsys, "Write", WRITE_INPUT, transcript_path
    )
    assert first_exit_code == second_exit_code == 0
    assert json.loads(first_output) == expected_block("Write")
    assert second_output == ""
    assert logged_outcomes(tmp_path) == ["blocked"]


def test_should_claim_a_call_once_across_concurrent_threads() -> None:
    all_results: list[bool] = []
    all_threads = [
        threading.Thread(target=lambda: all_results.append(verify_before_acting.claim_call("toolu_race")))
        for _ in range(8)
    ]
    for each_thread in all_threads:
        each_thread.start()
    for each_thread in all_threads:
        each_thread.join()
    assert sorted(all_results) == [False] * 7 + [True]


def test_should_still_message_a_later_call_after_an_earlier_call_was_claimed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert verify_before_acting.claim_call("toolu_earlier") is True
    transcript_path = acting_transcript(tmp_path, HEDGED_SENTENCE, "Write", WRITE_INPUT)
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Write", WRITE_INPUT, transcript_path)
    assert exit_code == 0
    assert json.loads(stdout_text) == expected_block("Write")


def old_claim_marker(marker_directory: Path) -> Path:
    old_marker = next(
        each_marker
        for each_marker in marker_directory.iterdir()
        if each_marker.name != ".swept"
    )
    two_days_ago = old_marker.stat().st_mtime - 2 * 86400
    os.utime(old_marker, (two_days_ago, two_days_ago))
    return old_marker


def test_should_drop_claim_markers_older_than_a_day_once_the_sweep_is_due(tmp_path: Path) -> None:
    marker_directory = tmp_path / ".claude" / "state" / "verify-before-acting"
    assert verify_before_acting.claim_call("toolu_old") is True
    old_marker = old_claim_marker(marker_directory)
    assert verify_before_acting.claim_call("toolu_old") is False
    stamp_path = marker_directory / ".swept"
    stamp_age = old_marker.stat().st_mtime
    os.utime(stamp_path, (stamp_age, stamp_age))
    assert verify_before_acting.claim_call("toolu_new") is True
    assert verify_before_acting.claim_call("toolu_old") is True


def test_should_not_sweep_again_inside_the_sweep_interval(tmp_path: Path) -> None:
    marker_directory = tmp_path / ".claude" / "state" / "verify-before-acting"
    assert verify_before_acting.claim_call("toolu_old") is True
    old_marker = old_claim_marker(marker_directory)
    assert verify_before_acting.claim_call("toolu_other") is True
    assert old_marker.exists()


def test_should_keep_calls_whose_ids_differ_only_in_punctuation_apart() -> None:
    assert verify_before_acting.claim_call("call.1") is True
    assert verify_before_acting.claim_call("call_1") is True
    assert verify_before_acting.claim_call("call.1") is False


def test_should_leave_the_call_to_another_registration_when_the_record_is_unseen(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    empty_transcript = write_transcript(tmp_path, [thinking_record(EARLIER_MESSAGE_ID, "Start.")])
    run_hook(monkeypatch, capsys, "Write", WRITE_INPUT, empty_transcript)
    full_transcript = acting_transcript(tmp_path, HEDGED_SENTENCE, "Write", WRITE_INPUT)
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Write", WRITE_INPUT, full_transcript)
    assert exit_code == 0
    assert json.loads(stdout_text) == expected_block("Write")
    assert logged_outcomes(tmp_path) == ["reasoning_unseen", "blocked"]


@pytest.mark.parametrize(
    ("reasoning", "expected_phrase"),
    [
        (HEDGED_SENTENCE, "probably"),
        ("The cause might\n  be the stale cache.", "might be"),
        ("Maybe the cache is stale. It is probably old.", "maybe"),
        (CLEAN_SENTENCE, None),
        ("", None),
    ],
)
def test_first_hedge_phrase_returns_the_lowercased_phrase_or_none(
    reasoning: str, expected_phrase: str | None
) -> None:
    assert verify_before_acting.first_hedge_phrase(reasoning) == expected_phrase


def test_should_allow_a_write_after_clean_reasoning(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = acting_transcript(tmp_path, CLEAN_SENTENCE, "Write", WRITE_INPUT)
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Write", WRITE_INPUT, transcript_path)
    assert (exit_code, stdout_text) == (0, "")
    assert logged_outcomes(tmp_path) == ["allowed_clean"]


@pytest.mark.parametrize(
    ("tool_name", "command"),
    [
        ("Bash", "gh pr view 12 --json state"),
        ("PowerShell", "Get-Content settings.json"),
        ("PowerShell", "Test-Path settings.json"),
        ("Bash", "gh api repos/o/r/pulls/12"),
        ("Bash", "git status 2>&1"),
        ("Bash", "git log --oneline > /dev/null"),
        ("Bash", "cat notes.txt"),
        ("Bash", "cat touch.txt"),
        ("Bash", "ls -la"),
        ("Bash", "ls mkdir_notes"),
        ("Bash", "grep -rn rm src"),
        ("Bash", 'grep -n "cp " notes.md'),
        ("Bash", "git status"),
        ("Bash", "git diff"),
        ("Bash", "git diff -- cp.py"),
        ("Bash", "gh pr view 12"),
        ("Bash", "sed -n 1,5p notes.txt"),
        ("Bash", "sed --silent 1p notes.txt"),
        ("Bash", "git log --oneline -- rm.py"),
        ("Bash", "python pull_request.py --help"),
        ("Bash", "awk '$1 > 5' notes.txt"),
        ("Bash", "jq '.count > 3' data.json"),
        ("Bash", "gh pr list --json number --jq 'map(select(.number > 5))'"),
        ("Bash", 'python -c "print(1 > 0)"'),
        ("Bash", "grep -c '>' notes.txt"),
        ("Bash", "git log --format='%h > %s'"),
        ("Bash", "gh api -X GET search/issues -f q=repo:o/r"),
        ("Bash", "gh api --method GET repos/o/r/pulls -f state=open"),
        ("Bash", "git --no-pager log"),
        ("Bash", "git --git-dir=/repo/.git log --oneline"),
        ("Bash", "git -C /repo stash list"),
        ("Bash", "git -c core.pager=cat diff"),
        ("Bash", 'pwsh -NoProfile -Command "git status"'),
        ("PowerShell", "Get-Content x.txt > $null"),
        ("Bash", "rg 'gh pr merge' docs"),
        ("Bash", 'grep -rn "gh issue comment" docs'),
        ("Bash", "rg 'gh api repos/o/r/issues -f title=x' docs"),
        ("Bash", "rg 'gh workflow run' .github"),
        ("Bash", "rg 'Remove-Item' docs"),
        ("PowerShell", "Select-String -Pattern 'Set-Content' -Path notes.md"),
        ("Bash", 'grep "a|cp b" notes.md'),
        ("Bash", "grep 'x; rm y' notes.md"),
        ("Bash", "rg 'sed -i' docs"),
        ("Bash", "rg 'pull_request.py create' docs"),
        ("Bash", "sudo cat notes.txt"),
        ("Bash", 'bash -c "git status"'),
        ("Bash", "sh -c ls"),
        ("Bash", "bash -lc 'git log --oneline'"),
        ("Bash", "env VAR=x git status"),
        ("Bash", "echo HEAD | xargs git show"),
        ("Bash", "pwsh -Command git status"),
        ("Bash", "pwsh -Command Get-Content notes.md"),
        ("Bash", "env -u HOME git status"),
        ("Bash", "timeout --signal KILL 5 git status"),
        ("Bash", "printf x | xargs -I {} cat {}"),
        ("Bash", "printf x | xargs -n 1 git show"),
        ("PowerShell", "Get-Command Remove-Item"),
        ("PowerShell", "Get-Help Set-Content -Full"),
        ("Bash", "echo hi >&-"),
        ("Bash", "echo hi 1>&2"),
        ("Bash", "git.exe status"),
        ("Bash", "gh pr view 8 --json reviews"),
        ("Bash", "gh api graphql -f query='query{viewer{login}}' --jq .data"),
        ("Bash", "gh api graphql -F number=\"${PR}\" -f query='{ viewer { login } }'"),
        ("Bash", "gh api graphql -f search_query='is:pr' -f query='{ viewer { login } }'"),
        ("Bash", "gh api graphql --raw-field='query={\n viewer { login }\n}'"),
        ("Bash", "gh api graphql -F o='x' \\\n -f query='query($n: Int!) {\n  node(n: $n) { id }\n}' -F n=12"),
        ("Bash", "gh api --paginate graphql -f query='\n  query { viewer { login } }\n'"),
    ],
)
def test_should_pass_a_read_only_command_untouched(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    tool_name: str,
    command: str,
) -> None:
    tool_input = {"command": command}
    transcript_path = acting_transcript(tmp_path, HEDGED_SENTENCE, tool_name, tool_input)
    exit_code, stdout_text = run_hook(monkeypatch, capsys, tool_name, tool_input, transcript_path)
    assert (exit_code, stdout_text) == (0, "")
    assert not (tmp_path / LOG_RELATIVE_PATH).exists()


@pytest.mark.parametrize(
    ("tool_name", "command"),
    [
        ("Bash", "git push origin feat/x"),
        ("Bash", 'git -C "C:/repo dir" commit -F message.txt'),
        ("Bash", "gh pr merge 12 --squash"),
        ("Bash", "gh issue comment 4 --body-file body.md"),
        ("Bash", "gh api repos/o/r/issues/4/comments -X POST"),
        ("Bash", "gh api repos/o/r/pulls/12 --method PATCH"),
        ("Bash", "gh api repos/o/r/issues -f title=x"),
        ("Bash", "gh run rerun 99"),
        ("Bash", "gh workflow run ci.yml"),
        ("PowerShell", "Remove-Item -Force C:/scratch/x.txt"),
        ("PowerShell", "set-content x.txt 'y'"),
        ("Bash", "echo hi > notes.txt"),
        ("Bash", "rm notes.txt"),
        ("Bash", "rm -rf build"),
        ("Bash", "rmdir out"),
        ("Bash", "unlink link.txt"),
        ("Bash", "touch notes.txt"),
        ("Bash", "cp source.txt notes.txt"),
        ("Bash", "mv old.txt new.txt"),
        ("Bash", "mkdir -p out"),
        ("Bash", "echo hi | tee notes.txt"),
        ("Bash", "sed -i 's/a/b/' notes.txt"),
        ("Bash", "sed -i.bak 's/a/b/' notes.txt"),
        ("Bash", "sed -e 's/a/b/' -i notes.txt"),
        ("Bash", "sed --in-place 's/a/b/' notes.txt"),
        ("Bash", "ln notes.txt link.txt"),
        ("Bash", "ln -s target link"),
        ("Bash", "ln -sf target link"),
        ("Bash", "git status && rm notes.txt"),
        ("Bash", "sudo rm notes.txt"),
        ("Bash", "find . -name '*.tmp' | xargs rm"),
        ("Bash", "/bin/rm notes.txt"),
        ("Bash", "python ~/.agents/skills/pr-lifecycle/scripts/pull_request.py create --repo o/r"),
        ("Bash", "python pull_request.py edit --repo o/r --number 12 --body-file body.md"),
        ("Bash", "python pull_request.py comment --repo o/r --number 12 --body-file body.md"),
        ("Bash", "python pull_request.py review --repo o/r --number 12 --event approve"),
        ("Bash", 'pwsh -NoProfile -Command "git push origin HEAD"'),
        ("Bash", "cd repo && git checkout -b feat/x"),
        ("Bash", "echo hi>notes.txt"),
        ("Bash", "echo hi >> notes.txt"),
        ("Bash", "make 2> errors.log"),
        ("Bash", "make &> out.log"),
        ("PowerShell", "rm C:/scratch/x.txt"),
        ("PowerShell", "mkdir out"),
        ("Bash", "pwsh -Command git push origin HEAD"),
        ("Bash", "pwsh -Command git push origin HEAD; echo done"),
        ("Bash", 'pwsh -NoProfile -Command "Get-ChildItem *.tmp | Remove-Item"'),
        ("PowerShell", "Get-ChildItem *.tmp | ForEach-Object { Remove-Item $_ }"),
        ("Bash", "bash -c 'gh pr merge 12 --squash'"),
        ("Bash", "sudo gh api repos/o/r/issues -X POST"),
        ("Bash", "gh api repos/o/r/issues -XPOST"),
        ("Bash", "gh api repos/o/r/pulls/12 --method=PATCH"),
        ("Bash", "printf x | xargs -r rm"),
        ("Bash", "printf x | xargs -I {} rm {}"),
        ("Bash", "printf x | xargs -i rm {}"),
        ("Bash", "printf x | xargs -n 1 rm"),
        ("Bash", "find . -name '*.tmp' -print0 | xargs -0 rm"),
        ("Bash", "gh api repos/o/r/issues --input payload.json"),
        ("Bash", "gh api repos/o/r/issues --input=payload.json"),
        ("Bash", "git.exe push origin HEAD"),
        ("Bash", "gh.exe pr merge 12 --squash"),
        ("PowerShell", "& 'C:/Program Files/Git/cmd/git.exe' commit -F message.txt"),
        ("Bash", "echo hi > 1"),
        ("Bash", "echo hi > -"),
        ("Bash", "echo hi >| notes.txt"),
        ("Bash", "echo hi>|notes.txt"),
        ("Bash", "gh pr review 8 --approve"),
        ("Bash", "gh api graphql -f query='mutation { addStar { id } }'"),
        ("Bash", "gh api graphql -F query=@change.graphql"),
        ("Bash", "gh api graphql -f query='\n  mutation { addStar { id } }\n'"),
        ("Bash", "gh api graphql -f 'query=query A { a } ''mutation B { b }' -f operationName=B"),
        ("Bash", "gh api graphql -f query=query\\ A{a}\\ mutation\\ B{b} -f operationName=B"),
        ("Bash", 'query="{ a $(cd repo\ngit push -q) }"'),
        ("Bash", "gh api graphql -f query=query' A{a} mutation B{b}' -f operationName=B"),
        ("Bash", 'gh api graphql -f query={a} "--input" change.json'),
        ("PowerShell", '$o = "C:\\o\\"\n$u = "https://x/?query=" + $t\nRemove-Item "$o\\a.txt"'),
        ("Bash", "gh api graphql -f query='query A { a }\nmutation B { b }'"),
        ("Bash", "cd x # the PR's thread\ngh api graphql -f query='\nmutation { b }\n'"),
        ("Bash", "ls # it's\ngit push && gh api graphql -f query='\nquery { b }\n'"),
        ("Bash", 'git commit -m "fix: thing\n\n#123"'),
        ("Bash", "grep -rn \"\\\"-f query='{\" src\ngit push origin 'main'"),
        ("Bash", "cat <<EOF\nusage: tool -f query='{\nEOF\ngit push origin 'main'"),
        ("Bash", "echo \"docs\n gh api graphql -f query='{ x\"\ngit push origin 'main'"),
        ("Bash", "# call gh api graphql -f query='{\nrm -rf 'build dir'"),
        ("Bash", "gh api graphql -f query='{ a }' -F query=@change.graphql"),
        ("Bash", 'gh api graphql -f query="query { a } $CHANGE"'),
        ("PowerShell", "Get-ChildItem *.tmp | % {Remove-Item $_}"),
    ],
)
def test_should_block_a_mutating_command_after_hedged_reasoning(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    tool_name: str,
    command: str,
) -> None:
    tool_input = {"command": command}
    hedge = f"Probably {' '.join(command.split())}"
    transcript_path = acting_transcript(tmp_path, hedge, tool_name, tool_input)
    exit_code, stdout_text = run_hook(monkeypatch, capsys, tool_name, tool_input, transcript_path)
    assert exit_code == 0
    assert json.loads(stdout_text) == expected_block(tool_name)


def test_should_block_when_the_hedge_names_a_word_inside_nested_input(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    all_edits = [{"old_string": "x", "new_string": "def load():\n\tlock = 1"}]
    tool_input = {"file_path": "docs/a.md", "edits": all_edits}
    transcript_path = acting_transcript(tmp_path, "The lock is probably stale.", "MultiEdit", tool_input)
    run_hook(monkeypatch, capsys, "MultiEdit", tool_input, transcript_path)
    assert logged_outcomes(tmp_path) == ["blocked"]


RETRY_HEDGE = "The branch is missing my change, so their retry probably never triggers either."


@pytest.mark.parametrize(
    ("thinking_text", "command"),
    [
        ("My guess is that the lock holds the output.", "python check_changed.py > run/sg.log 2>&1"),
        ("That bug is probably hard to see.", "git reset -q --hard origin/feat/x"),
        ("The field is probably null.", 'git commit -qm "probably fixed" 2>/dev/null'),
        (f"# index.lock\n(The index.lock is left.) {RETRY_HEDGE}", "rm .git/index.lock"),
    ],
)
def test_should_send_a_note_when_the_hedge_names_nothing_the_call_changes(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    thinking_text: str,
    command: str,
) -> None:
    tool_input = {"command": command}
    transcript_path = acting_transcript(tmp_path, thinking_text, "Bash", tool_input)
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Bash", tool_input, transcript_path)
    output = json.loads(stdout_text)
    assert "decision" not in output
    assert "names nothing the call changed" in output["hookSpecificOutput"]["additionalContext"]
    assert (exit_code, logged_outcomes(tmp_path)) == (0, ["advised"])


def test_should_send_a_note_when_the_hedge_names_only_a_parent_folder(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    write_input = {"file_path": "C:\\dev\\Automation\\notes.md", "content": "hello"}
    transcript_path = acting_transcript(
        tmp_path, "Their automation probably retried.", "Write", write_input
    )
    run_hook(monkeypatch, capsys, "Write", write_input, transcript_path)
    assert logged_outcomes(tmp_path) == ["advised"]


@pytest.mark.parametrize(
    ("tool_name", "claim_subject", "command"),
    [
        ("Bash", "lock", 'rm "C:/dev/Information Technology/repo/.git/index.lock"'),
        ("PowerShell", "lock", "Remove-Item C:\\dev\\repo\\.git\\index.lock"),
        ("Bash", "cache directory", "rm -rf build/directories/*.json"),
        ("Bash", "build", "ls build | xargs rm 2>/dev/null"),
        ("Bash", "stale lock", "git commit -m \"$(cat <<'EOF'\nDrop the lock in docs/a.md now\nEOF\n)\""),
        ("Bash", "infra label", "gh pr edit 12 --add-label=infra"),
        ("Bash", "PR 45", "gh api repos/o/r/issues/45/comments -f body=hi"),
        ("PowerShell", "notes file", "Remove-Item C:\\dev\\notes.md,C:\\dev\\old.md"),
        ("Bash", "stale lock", 'git commit -m"lock fix"'),
        ("PowerShell", "build", "Get-ChildItem build | Remove-Item -Recurse -ErrorAction Ignore"),
    ],
)
def test_should_block_when_a_later_hedge_names_what_the_call_changes(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    tool_name: str,
    claim_subject: str,
    command: str,
) -> None:
    tool_input = {"command": command}
    thinking_text = f"{RETRY_HEDGE} The {claim_subject} was probably left behind by a killed check."
    transcript_path = acting_transcript(tmp_path, thinking_text, tool_name, tool_input)
    exit_code, stdout_text = run_hook(monkeypatch, capsys, tool_name, tool_input, transcript_path)
    assert exit_code == 0
    assert json.loads(stdout_text) == expected_block(tool_name)


@pytest.mark.parametrize(
    ("folder", "is_checkout", "all_outcomes"),
    [
        ("Temp/claude/s/1/scratchpad", False, []),
        ("tmp/claude-501/repo/1/scratchpad/probe", False, []),
        ("tmp/claude/s/1/scratchpad/clone", True, ["blocked"]),
        ("/work/tmp/claude-dev-env/hooks/scratchpad", False, ["blocked"]),
    ],
)
def test_should_pass_a_scratch_file_and_block_a_file_of_the_work(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    folder: str,
    is_checkout: bool,
    all_outcomes: list[str],
) -> None:
    target_folder = tmp_path / folder
    if is_checkout:
        (target_folder / ".git").mkdir(parents=True)
    write_input = {"file_path": str(target_folder / "settings.json"), "content": "{}"}
    transcript_path = acting_transcript(tmp_path, HEDGED_SENTENCE, "Write", write_input)
    run_hook(monkeypatch, capsys, "Write", write_input, transcript_path)
    assert logged_outcomes(tmp_path) == all_outcomes


@pytest.mark.parametrize(
    "global_options",
    [
        "--git-dir=/repo/.git",
        "--git-dir /repo/.git",
        "--work-tree=/repo",
        "--work-tree /repo",
        "-C /repo",
        "-c user.name=x",
        "--no-pager",
        "--namespace=n",
        "--namespace n",
        "-c user.name=x -C /repo",
    ],
)
@pytest.mark.parametrize("subcommand", ["push origin HEAD", "commit -F message.txt"])
def test_should_block_a_git_change_behind_global_options(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    global_options: str,
    subcommand: str,
) -> None:
    tool_input = {"command": f"git {global_options} {subcommand}"}
    transcript_path = acting_transcript(tmp_path, f"Probably {subcommand}", "Bash", tool_input)
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Bash", tool_input, transcript_path)
    assert exit_code == 0
    assert json.loads(stdout_text) == expected_block("Bash")


@pytest.mark.parametrize(
    "command_template",
    [
        "sudo git {subcommand}",
        "sudo -u root git {subcommand}",
        'bash -c "git {subcommand}"',
        "sh -c 'git {subcommand}'",
        "bash -lc 'git {subcommand}'",
        "env VAR=x git {subcommand}",
        "echo origin | xargs git {subcommand}",
        "pwsh -Command git {subcommand}",
        "sudo bash -c 'git {subcommand}'",
        "env -u HOME git {subcommand}",
        "env -C /repo git {subcommand}",
        "timeout --signal KILL 5 git {subcommand}",
        "timeout -k 2 5 git {subcommand}",
        "timeout 5 git {subcommand}",
        "echo origin | xargs -n 1 git {subcommand}",
        "echo origin | xargs -r git {subcommand}",
        "echo origin | xargs -I {{}} git {subcommand}",
        "echo origin | xargs -0 -P 4 git {subcommand}",
    ],
)
@pytest.mark.parametrize("subcommand", ["push origin HEAD", "commit -F message.txt"])
def test_should_block_a_git_change_behind_a_wrapper(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    command_template: str,
    subcommand: str,
) -> None:
    tool_input = {"command": command_template.format(subcommand=subcommand)}
    transcript_path = acting_transcript(tmp_path, f"Probably {subcommand}", "Bash", tool_input)
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Bash", tool_input, transcript_path)
    assert exit_code == 0
    assert json.loads(stdout_text) == expected_block("Bash")


@pytest.mark.parametrize(
    "tool_name",
    [
        "Edit",
        "MultiEdit",
        "NotebookEdit",
        "apply_patch",
        "mcp__gmail__send_message",
        "mcp__github__issue_write",
        "mcp__github__sub_issue_write",
        "mcp__github__pull_request_review_write",
        "mcp__github__add_issue_comment",
        "mcp__atlassian__createJiraIssue",
        "mcp__trello__trelloWriteCard",
        "mcp__github__request_copilot_review",
    ],
)
def test_should_block_each_always_mutating_tool_after_hedged_reasoning(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    tool_name: str,
) -> None:
    transcript_path = acting_transcript(tmp_path, HEDGED_SENTENCE, tool_name, WRITE_INPUT)
    exit_code, stdout_text = run_hook(monkeypatch, capsys, tool_name, WRITE_INPUT, transcript_path)
    assert exit_code == 0
    assert json.loads(stdout_text)["decision"] == "block"


AGENT_INPUT = {"description": "Find the config", "prompt": "Read settings.json and report."}


@pytest.mark.parametrize("tool_name", ["Agent", "Task"])
def test_should_advise_without_blocking_a_spawn_after_hedged_reasoning(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    tool_name: str,
) -> None:
    transcript_path = acting_transcript(tmp_path, HEDGED_SENTENCE, tool_name, AGENT_INPUT)
    exit_code, stdout_text = run_hook(monkeypatch, capsys, tool_name, AGENT_INPUT, transcript_path)
    output = json.loads(stdout_text)
    assert exit_code == 0
    assert "decision" not in output
    assert output == expected_advisory(tool_name)
    assert logged_outcomes(tmp_path) == ["advised"]


def test_should_allow_a_spawn_after_clean_reasoning(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = acting_transcript(tmp_path, CLEAN_SENTENCE, "Agent", AGENT_INPUT)
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Agent", AGENT_INPUT, transcript_path)
    assert (exit_code, stdout_text) == (0, "")
    assert logged_outcomes(tmp_path) == ["allowed_clean"]


def test_should_still_block_an_edit_after_the_same_hedge_that_advises_a_spawn(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    edit_input = {"file_path": "settings.json", "old_string": "a", "new_string": "b"}
    transcript_path = acting_transcript(tmp_path, HEDGED_SENTENCE, "Edit", edit_input)
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Edit", edit_input, transcript_path)
    assert exit_code == 0
    assert json.loads(stdout_text) == expected_block("Edit")
    assert logged_outcomes(tmp_path) == ["blocked"]


def test_should_register_a_matcher_covering_every_mutating_tool_name() -> None:
    hooks_configuration = json.loads(
        (Path(__file__).resolve().parent.parent / "hooks.json").read_text(encoding="utf-8")
    )
    all_matchers = [
        each_entry["matcher"]
        for each_entry in hooks_configuration["hooks"]["PostToolUse"]
        if any(
            "verify_before_acting.py" in each_hook.get("command", "") for each_hook in each_entry["hooks"]
        )
    ]
    assert len(all_matchers) == 1
    matcher_pattern = re.compile(all_matchers[0])
    assert {
        each_name
        for each_name in verify_before_acting.ALL_ALWAYS_MUTATING_TOOL_NAMES
        if not matcher_pattern.fullmatch(each_name)
    } == set()


@pytest.mark.parametrize(
    "tool_name",
    [
        "TodoWrite",
        "TaskUpdate",
        "mcp__ccd_turn__update_plan",
        "Read",
        "mcp__gmail__get_thread",
        "mcp__github__issue_read",
        "mcp__github__list_pull_requests",
        "mcp__github__search_issues",
        "mcp__github__get_post",
        "mcp__trello__trelloReadCard",
        "mcp__github__pull_request_read",
        "mcp__jira__get_request",
        "mcp__servicedesk__request_status",
    ],
)
def test_should_pass_a_tool_the_matcher_over_reaches_untouched(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    tool_name: str,
) -> None:
    transcript_path = acting_transcript(tmp_path, HEDGED_SENTENCE, tool_name, {})
    exit_code, stdout_text = run_hook(monkeypatch, capsys, tool_name, {}, transcript_path)
    assert (exit_code, stdout_text) == (0, "")
    assert not (tmp_path / LOG_RELATIVE_PATH).exists()


def test_should_allow_and_log_unseen_when_the_tool_use_id_is_absent(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = write_transcript(
        tmp_path,
        [
            thinking_record(ACTING_MESSAGE_ID, HEDGED_SENTENCE),
            tool_use_record(ACTING_MESSAGE_ID, "toolu_other", "Write", WRITE_INPUT),
        ],
    )
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Write", WRITE_INPUT, transcript_path)
    assert (exit_code, stdout_text) == (0, "")
    assert logged_outcomes(tmp_path) == ["reasoning_unseen"]


def test_should_allow_and_log_unseen_when_the_thinking_text_is_empty(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = acting_transcript(tmp_path, "", "Write", WRITE_INPUT)
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Write", WRITE_INPUT, transcript_path)
    assert (exit_code, stdout_text) == (0, "")
    assert logged_outcomes(tmp_path) == ["reasoning_unseen"]


def test_should_allow_and_log_unseen_when_the_transcript_is_missing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    missing_path = tmp_path / "missing.jsonl"
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Write", WRITE_INPUT, missing_path)
    assert (exit_code, stdout_text) == (0, "")
    assert logged_outcomes(tmp_path) == ["reasoning_unseen"]


def test_should_skip_malformed_lines_and_still_block(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = write_transcript(
        tmp_path,
        [
            "{not json",
            thinking_record(ACTING_MESSAGE_ID, HEDGED_SENTENCE),
            f'{{"truncated": "{ACTING_MESSAGE_ID}',
            "[1, 2]",
            tool_use_record(ACTING_MESSAGE_ID, TOOL_USE_ID, "Write", WRITE_INPUT),
        ],
    )
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Write", WRITE_INPUT, transcript_path)
    assert exit_code == 0
    assert json.loads(stdout_text) == expected_block("Write")


def test_should_read_only_the_thinking_of_the_acting_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = write_transcript(
        tmp_path,
        [
            thinking_record(EARLIER_MESSAGE_ID, "The file probably exists."),
            tool_use_record(EARLIER_MESSAGE_ID, "toolu_read", "Read", {"file_path": "x"}),
            tool_result_record("toolu_read"),
            thinking_record(ACTING_MESSAGE_ID, CLEAN_SENTENCE),
            tool_use_record(ACTING_MESSAGE_ID, TOOL_USE_ID, "Write", WRITE_INPUT),
            tool_result_record(TOOL_USE_ID),
        ],
    )
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Write", WRITE_INPUT, transcript_path)
    assert (exit_code, stdout_text) == (0, "")
    assert logged_outcomes(tmp_path) == ["allowed_clean"]


def test_should_join_thinking_records_that_share_the_message_id(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = write_transcript(
        tmp_path,
        [
            thinking_record(ACTING_MESSAGE_ID, CLEAN_SENTENCE),
            {"type": "progress", "data": {"note": "unrelated record"}},
            thinking_record(ACTING_MESSAGE_ID, HEDGED_SENTENCE),
            tool_use_record(ACTING_MESSAGE_ID, TOOL_USE_ID, "Write", WRITE_INPUT),
            tool_result_record(TOOL_USE_ID),
        ],
    )
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Write", WRITE_INPUT, transcript_path)
    assert exit_code == 0
    assert json.loads(stdout_text) == expected_block("Write")


@pytest.mark.parametrize(
    "thinking_text",
    [
        "That outcome is unlikely given the log line.",
        "I think the next step is to write the file.",
        "The tests should pass once this lands.",
    ],
)
def test_should_not_count_plan_words_or_partial_words_as_hedges(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    thinking_text: str,
) -> None:
    transcript_path = acting_transcript(tmp_path, thinking_text, "Write", WRITE_INPUT)
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Write", WRITE_INPUT, transcript_path)
    assert (exit_code, stdout_text) == (0, "")
    assert logged_outcomes(tmp_path) == ["allowed_clean"]


@pytest.mark.parametrize(
    "hedge_phrase",
    ["might be", "may be", "Maybe", "appears to", "I suspect", "my theory", "not sure"],
)
def test_should_block_on_each_hedge_phrase(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    hedge_phrase: str,
) -> None:
    transcript_path = acting_transcript(
        tmp_path, f"The cause {hedge_phrase} the stale settings.", "Write", WRITE_INPUT
    )
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Write", WRITE_INPUT, transcript_path)
    assert exit_code == 0
    assert json.loads(stdout_text)["decision"] == "block"


def test_should_block_a_long_hedged_sentence_without_quoting_any_of_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    long_sentence = ("word " * 60) + "the settings are probably the cause " + ("tail " * 40) + "end."
    transcript_path = acting_transcript(tmp_path, long_sentence, "Write", WRITE_INPUT)
    exit_code, stdout_text = run_hook(monkeypatch, capsys, "Write", WRITE_INPUT, transcript_path)
    assert exit_code == 0
    assert json.loads(stdout_text) == expected_block("Write")
    assert "tail" not in stdout_text


@pytest.mark.parametrize(
    "stdin_text",
    ["not json", "[]", json.dumps({"tool_input": WRITE_INPUT, "tool_use_id": TOOL_USE_ID})],
)
def test_should_allow_silently_when_the_hook_input_names_no_tool(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    stdin_text: str,
) -> None:
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(stdin_text.encode("utf-8"))))
    exit_code = verify_before_acting.main()
    assert (exit_code, capsys.readouterr().out) == (0, "")
    assert logged_outcomes(tmp_path) == []


def test_should_still_claim_a_call_when_the_sweep_cannot_delete_a_stale_entry(
    tmp_path: Path,
) -> None:
    marker_directory = tmp_path / ".claude" / "state" / "verify-before-acting"
    stale_entry = marker_directory / "stale_directory"
    stale_entry.mkdir(parents=True)
    two_days_ago = stale_entry.stat().st_mtime - 2 * 86400
    os.utime(stale_entry, (two_days_ago, two_days_ago))
    assert verify_before_acting.claim_call("toolu_after_failed_sweep") is True
    assert verify_before_acting.claim_call("toolu_after_failed_sweep") is False


def test_should_sweep_when_the_stamp_is_dated_in_the_future(tmp_path: Path) -> None:
    marker_directory = tmp_path / ".claude" / "state" / "verify-before-acting"
    assert verify_before_acting.claim_call("toolu_old") is True
    old_marker = old_claim_marker(marker_directory)
    stamp_path = marker_directory / ".swept"
    in_two_days = stamp_path.stat().st_mtime + 2 * 86400
    os.utime(stamp_path, (in_two_days, in_two_days))
    assert verify_before_acting.claim_call("toolu_new") is True
    assert not old_marker.exists()


def test_should_write_no_claim_marker_for_clean_reasoning(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    transcript_path = acting_transcript(tmp_path, CLEAN_SENTENCE, "Write", WRITE_INPUT)
    run_hook(monkeypatch, capsys, "Write", WRITE_INPUT, transcript_path)
    assert not (tmp_path / ".claude" / "state" / "verify-before-acting").exists()


def run_hook_process(
    tmp_path: Path, tool_name: str, tool_input: dict[str, object], transcript_path: Path
) -> subprocess.CompletedProcess[str]:
    hook_payload = {
        "hook_event_name": "PostToolUse",
        "tool_name": tool_name,
        "tool_input": tool_input,
        "tool_use_id": TOOL_USE_ID,
        "transcript_path": str(transcript_path),
    }
    process_environment = {
        **os.environ,
        "HOME": str(tmp_path),
        "USERPROFILE": str(tmp_path),
    }
    return subprocess.run(
        [sys.executable, verify_before_acting.__file__],
        input=json.dumps(hook_payload),
        capture_output=True,
        text=True,
        env=process_environment,
        check=False,
    )


@pytest.mark.parametrize("tool_name", ["Write", "Agent"])
def test_should_leave_the_thinking_out_of_stdout_and_stderr_of_the_hook_process(
    tmp_path: Path, tool_name: str
) -> None:
    tool_input = WRITE_INPUT if tool_name == "Write" else AGENT_INPUT
    transcript_path = acting_transcript(tmp_path, HEDGED_SENTENCE, tool_name, tool_input)
    completed = run_hook_process(tmp_path, tool_name, tool_input, transcript_path)
    assert completed.returncode == 0
    assert completed.stdout
    for each_stream in (completed.stdout, completed.stderr):
        assert HEDGED_SENTENCE not in each_stream
        assert "probably" not in each_stream
        assert "The reasoning behind this" not in each_stream
    emitted = json.loads(completed.stdout)
    if tool_name == "Write":
        assert emitted["decision"] == "block"
    else:
        assert "decision" not in emitted


def test_should_emit_one_payload_across_two_hook_processes_for_one_call(tmp_path: Path) -> None:
    transcript_path = acting_transcript(tmp_path, HEDGED_SENTENCE, "Write", WRITE_INPUT)
    first_run = run_hook_process(tmp_path, "Write", WRITE_INPUT, transcript_path)
    second_run = run_hook_process(tmp_path, "Write", WRITE_INPUT, transcript_path)
    assert json.loads(first_run.stdout)["decision"] == "block"
    assert second_run.stdout == ""
    assert second_run.stderr == ""
    assert logged_outcomes(tmp_path) == ["blocked"]


def test_should_not_poll_parent_transcript_when_helper_transcript_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    parent_transcript = write_transcript(tmp_path, [thinking_record(EARLIER_MESSAGE_ID, CLEAN_SENTENCE)])
    sleep_calls: list[float] = []
    monkeypatch.setattr(verify_before_acting.time, "sleep", sleep_calls.append)
    hook_input = {
        "hook_event_name": "PostToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": "git commit -m test"},
        "tool_use_id": TOOL_USE_ID,
        "transcript_path": str(parent_transcript),
        "agent_id": "helper_1",
    }
    monkeypatch.setattr(
        "sys.stdin", io.TextIOWrapper(io.BytesIO(json.dumps(hook_input).encode("utf-8")))
    )
    assert verify_before_acting.main() == 0
    assert capsys.readouterr().out == ""
    assert sleep_calls == []
    assert logged_outcomes(tmp_path) == ["reasoning_unseen"]


def test_should_read_derived_subagent_transcript_when_agent_id_is_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    parent_transcript = write_transcript(tmp_path, [thinking_record(EARLIER_MESSAGE_ID, CLEAN_SENTENCE)])
    subagent_dir = parent_transcript.with_suffix("") / "subagents"
    subagent_dir.mkdir(parents=True)
    subagent_transcript = subagent_dir / "agent-helper_2.jsonl"
    subagent_transcript.write_text(
        "\n".join(
            [
                json.dumps(thinking_record(ACTING_MESSAGE_ID, HEDGED_SENTENCE)),
                json.dumps(tool_use_record(ACTING_MESSAGE_ID, TOOL_USE_ID, "Write", WRITE_INPUT)),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    hook_input = {
        "hook_event_name": "PostToolUse",
        "tool_name": "Write",
        "tool_input": WRITE_INPUT,
        "tool_use_id": TOOL_USE_ID,
        "transcript_path": str(parent_transcript),
        "agent_id": "helper_2",
    }
    monkeypatch.setattr(
        "sys.stdin", io.TextIOWrapper(io.BytesIO(json.dumps(hook_input).encode("utf-8")))
    )
    assert verify_before_acting.main() == 0
    assert json.loads(capsys.readouterr().out) == expected_block("Write")
    assert logged_outcomes(tmp_path) == ["blocked"]


def test_should_prefer_explicit_agent_transcript_path_for_helper_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    parent_transcript = write_transcript(tmp_path, [thinking_record(EARLIER_MESSAGE_ID, CLEAN_SENTENCE)])
    explicit_dir = tmp_path / "explicit"
    explicit_dir.mkdir()
    explicit_transcript = acting_transcript(explicit_dir, HEDGED_SENTENCE, "Write", WRITE_INPUT)
    hook_input = {
        "hook_event_name": "PostToolUse",
        "tool_name": "Write",
        "tool_input": WRITE_INPUT,
        "tool_use_id": TOOL_USE_ID,
        "transcript_path": str(parent_transcript),
        "agent_id": "helper_3",
        "agent_transcript_path": str(explicit_transcript),
    }
    monkeypatch.setattr(
        "sys.stdin", io.TextIOWrapper(io.BytesIO(json.dumps(hook_input).encode("utf-8")))
    )
    assert verify_before_acting.main() == 0
    assert json.loads(capsys.readouterr().out) == expected_block("Write")


def test_should_reject_invalid_agent_id_without_polling_parent_transcript(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    parent_transcript = write_transcript(tmp_path, [thinking_record(EARLIER_MESSAGE_ID, CLEAN_SENTENCE)])
    sleep_calls: list[float] = []
    monkeypatch.setattr(verify_before_acting.time, "sleep", sleep_calls.append)
    hook_input = {
        "hook_event_name": "PostToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": "git commit -m test"},
        "tool_use_id": TOOL_USE_ID,
        "transcript_path": str(parent_transcript),
        "agent_id": "../escape",
    }
    monkeypatch.setattr(
        "sys.stdin", io.TextIOWrapper(io.BytesIO(json.dumps(hook_input).encode("utf-8")))
    )
    assert verify_before_acting.main() == 0
    assert capsys.readouterr().out == ""
    assert sleep_calls == []
    assert logged_outcomes(tmp_path) == ["reasoning_unseen"]

