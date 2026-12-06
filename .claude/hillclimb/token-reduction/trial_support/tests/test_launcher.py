"""Check the default launcher's claude words, broker wrapping, and process handling."""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

import pytest

from token_table_support.config.constants import IDENTIFIER_PATTERN
from trial_support.config.constants import (
    BROKER_REPORT_TEMPLATE,
    EVAL_ROOT,
    MCP_CONFIG_TEMPLATE,
    RUN_FILE_SEPARATOR,
    STREAM_FILE_TEMPLATE,
)
from trial_support.definitions import Arm, Task, load_arms, select_arm
from trial_support.launcher import (
    LaunchRequest,
    arm_launch_request,
    claude_words,
    launch_argv,
    meter_preflight_argv,
    probe_claude_version,
    session_launcher,
)
from trial_support.tests.windows_emulation import act_as_windows

FAKE_CLAUDE_SOURCE = """import sys, time
if sys.argv[1:] == ["--version"]:
    print("9.9.9 (Claude Code)")
    sys.exit(0)
prompt = sys.stdin.read()
if "sleep" in prompt:
    time.sleep(30)
print('{"type": "result", "prompt": "' + prompt + '", "argv": ' + repr(len(sys.argv)) + '}')
"""
WINDOWS_SHIM_SOURCE = '@"{python}" "{script}" %*\r\n'


def _request(
    tmp_path: Path, prompt: str, timeout_seconds: int = 60, setting_sources: str | None = None, max_turns: int = 60
) -> LaunchRequest:
    workspace = tmp_path / "workspace"
    workspace.mkdir(exist_ok=True)
    return LaunchRequest(
        workspace=workspace,
        prompt=prompt,
        model="claude-fable-5-2",
        reasoning_effort="high",
        extra_cli_arguments=("--append-system-prompt", "Be brief."),
        setting_sources=setting_sources,
        max_turns=max_turns,
        stream_path=tmp_path / "stream.jsonl",
        report_path=tmp_path / BROKER_REPORT_TEMPLATE.format(arm="baseline", task_id="a", trial_id="t1"),
        timeout_seconds=timeout_seconds,
    )


@pytest.fixture
def fake_claude_on_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    bin_directory = tmp_path / "bin"
    bin_directory.mkdir()
    fake_script = bin_directory / "fake_claude.py"
    fake_script.write_text(FAKE_CLAUDE_SOURCE, encoding="utf-8")
    if sys.platform == "win32":
        fake_claude = bin_directory / "claude.cmd"
        fake_claude.write_bytes(WINDOWS_SHIM_SOURCE.format(python=sys.executable, script=fake_script).encode("oem"))
    else:
        fake_claude = bin_directory / "claude"
        fake_claude.write_text(f"#!{sys.executable}\n" + FAKE_CLAUDE_SOURCE, encoding="utf-8")
        fake_claude.chmod(fake_claude.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{bin_directory}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "unset-by-test")
    return fake_claude


def test_claude_words_omit_setting_sources_when_the_arm_leaves_them_null(tmp_path: Path) -> None:
    assert claude_words(_request(tmp_path, "hi")) == [
        "claude",
        "-p",
        "--model",
        "claude-fable-5-2",
        "--effort",
        "high",
        "--max-turns",
        "60",
        "--output-format",
        "stream-json",
        "--verbose",
        "--allowedTools",
        "Bash",
        "--permission-mode",
        "acceptEdits",
        "--append-system-prompt",
        "Be brief.",
    ]


def test_claude_words_carry_the_arm_setting_sources_and_turn_cap(tmp_path: Path) -> None:
    all_words = claude_words(_request(tmp_path, "hi", setting_sources="project,local", max_turns=12))
    assert all_words[6:8] == ["--max-turns", "12"]
    assert all_words[11:13] == ["--setting-sources", "project,local"]
    assert all_words.count("--setting-sources") == 1


def test_committed_baseline_keeps_user_settings_in_scope(tmp_path: Path) -> None:
    baseline = select_arm(load_arms(EVAL_ROOT / "arms.json"), "baseline")
    request = _request(tmp_path, "hi", setting_sources=baseline.setting_sources, max_turns=baseline.max_turns)
    all_words = claude_words(request)
    assert "--setting-sources" not in all_words and all_words[6:8] == ["--max-turns", "60"]


def test_brokered_launch_wraps_the_words_for_the_account_broker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    all_calls: list[tuple[list[str], Path, bytes]] = []

    def record_call(all_words: list[str], working_directory: Path, capture_file: object, timeout_seconds: int, input_bytes: bytes) -> int:
        all_calls.append((all_words, working_directory, input_bytes))
        return 0

    monkeypatch.setenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "unset-by-test")
    brokered_launcher = session_launcher(is_direct=False)
    monkeypatch.setattr(sys.modules["session_eval_support.session"], "run_until_timeout", record_call)
    request = _request(tmp_path, "caf\u00e9 \u2713 prompt")
    launch_outcome = brokered_launcher(request)
    ((all_words, working_directory, input_bytes),) = all_calls
    assert launch_outcome.exit_code == 0
    assert all_words[1].endswith("account_broker.py") and all_words[2:8] == ["run", "--product", "claude", "--report", str(request.report_path), "--"]
    assert all_words[8:] == claude_words(request)
    assert working_directory == request.workspace and input_bytes == "caf\u00e9 \u2713 prompt".encode("utf-8")
    assert os.environ["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"


def test_direct_launch_runs_claude_in_the_workspace_and_captures_the_stream(tmp_path: Path, fake_claude_on_path: Path) -> None:
    request = _request(tmp_path, "answer")
    launch_outcome = session_launcher(is_direct=True)(request)
    assert launch_outcome.exit_code == 0 and launch_outcome.wall_seconds > 0
    assert '"prompt": "answer"' in request.stream_path.read_text()


def test_direct_launch_reports_a_timeout_as_no_exit_code(tmp_path: Path, fake_claude_on_path: Path) -> None:
    launch_outcome = session_launcher(is_direct=True)(_request(tmp_path, "sleep", timeout_seconds=1))
    assert launch_outcome.exit_code is None


def test_version_probe_reads_claude_version(fake_claude_on_path: Path) -> None:
    assert probe_claude_version() == "9.9.9 (Claude Code)"


def test_version_probe_without_claude_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("trial_support.platform_seam.shutil.which", lambda name: None)
    assert probe_claude_version() is None


def test_direct_launch_on_windows_runs_the_resolved_command_shim(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bin_directory = tmp_path / "bin"
    bin_directory.mkdir()
    shim = bin_directory / "claude.cmd"
    shim.write_text("@echo off\n")
    shim.chmod(shim.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", str(bin_directory))
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "unset-by-test")
    act_as_windows(monkeypatch)
    all_launched: list[list[str]] = []
    direct_launcher = session_launcher(is_direct=True)
    monkeypatch.setattr(
        sys.modules["session_eval_support.session"],
        "run_until_timeout",
        lambda all_words, *all_arguments: all_launched.append(all_words) or 0,
    )
    request = _request(tmp_path, "hi")
    direct_launcher(request)
    ((launched_program, *all_launched_words),) = all_launched
    assert os.path.normcase(launched_program) == os.path.normcase(str(shim))
    assert all_launched_words == claude_words(request)[1:]
    assert launch_argv(request, is_direct=True, claude_path=launched_program) == all_launched[0]


@pytest.mark.parametrize(
    ("first_names", "second_names"),
    [
        (("lean", "alpha-beta", "t1"), ("lean-alpha", "beta", "t1")),
        (("a", "b-t1", "t2"), ("a-b", "t1-t2", "t2")),
        (("a.b", "c", "t1"), ("a", "b.c", "t1")),
    ],
)
def test_run_file_names_never_collide_across_arm_and_task_boundaries(
    tmp_path: Path, first_names: tuple[str, str, str], second_names: tuple[str, str, str]
) -> None:
    all_requests = []
    for each_arm_name, each_task_id, each_trial_id in (first_names, second_names):
        arm = Arm("claude-code", each_arm_name, "claude-fable-5-2", "high", (), "", None, 60, None, "none")
        task = Task(each_task_id, "answer", "prompt", {})
        all_requests.append(arm_launch_request(arm, task, each_trial_id, tmp_path / "workspace", tmp_path, 60))
    first, second = all_requests
    assert first.stream_path != second.stream_path
    assert first.report_path != second.report_path
    assert first.mcp_config_path != second.mcp_config_path
    assert all(each.parent == tmp_path for each in (first.stream_path, first.report_path, first.mcp_config_path))


def test_run_file_separator_is_outside_the_identifier_grammar() -> None:
    assert IDENTIFIER_PATTERN.fullmatch(RUN_FILE_SEPARATOR) is None
    for each_template in (STREAM_FILE_TEMPLATE, BROKER_REPORT_TEMPLATE, MCP_CONFIG_TEMPLATE):
        assert each_template.startswith(RUN_FILE_SEPARATOR.join(("{arm}", "{task_id}", "{trial_id}")))


@pytest.mark.parametrize(("account_digest", "all_expected_pin_words"), [("0d6e4079e367", ["--account-digest", "0d6e4079e367"]), (None, [])])
def test_meter_preflight_argv_is_the_pinned_broker_run_around_a_no_op_child(
    tmp_path: Path, account_digest: str | None, all_expected_pin_words: list[str]
) -> None:
    report_path = tmp_path / "meter-preflight+read1.broker-report.json"
    all_words = meter_preflight_argv(report_path, account_digest)
    separator_position = all_words.index("--")
    assert all_words[1].endswith("account_broker.py")
    assert all_words[2:6] == ["run", "--product", "claude", "--report"]
    assert all_words[6] == str(report_path)
    assert all_words[7:separator_position] == all_expected_pin_words
    assert all_words[separator_position + 1 :] == [sys.executable, "-c", ""]
