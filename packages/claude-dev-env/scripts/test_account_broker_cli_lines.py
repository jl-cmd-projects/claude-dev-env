"""Tests for reading the Claude CLI's own lines and saving broker state under Windows file sharing."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import account_broker
import account_broker_support as support
import pytest
from account_broker_support import Account, Meters, Product, ProductAdapter
from dev_env_scripts_constants.account_broker_constants import (
    CONFIGURATION_ERROR_EXIT_CODE,
    NO_USABLE_ACCOUNT_EXIT_CODE,
    WAIT_EXIT_CODE,
    BrokerConfigurationError,
    account_digest,
)
from dev_env_scripts_constants.claude_chain_constants import ALL_USAGE_LIMIT_SIGNATURES

DOT = "·"
NOW = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
WEEKLY_LIMIT = f"You've hit your weekly limit {DOT} resets Dec 9, 10am (UTC)"
MODEL_BLOCK = "Fable 5 requires usage credits. Switch to another model to continue."
NODE_WARNING = (
    "(node:4242) [DEP0040] DeprecationWarning: The `punycode` module is deprecated."
)
NODE_TRACE_HINT = (
    "(Use `node --trace-deprecation ...` to show where the warning was created)"
)
ADMIN_PREFIXED_BLOCK = (
    "Couldn't send your request to your admin. Claude stopped here because Fable 5 now requires usage credits."
    " Switch models with /model, or send a message to choose again."
)


@pytest.fixture(autouse=True)
def windows_sharing_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    """Apply the Windows file sharing retry on every host, so the retry tests run on Linux CI too."""
    monkeypatch.setattr(support, "is_windows_host", lambda: True)


def _roomy_meters(_account: Account) -> Meters:
    return Meters(70.0, NOW + timedelta(hours=2), 60.0, NOW + timedelta(days=3))


def _use_roster(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *all_names: str
) -> tuple[Account, ...]:
    all_accounts = tuple(
        Account(Product.CLAUDE, each_name, tmp_path / each_name, command=each_name)
        for each_name in all_names
    )
    adapter = ProductAdapter(
        lambda: all_accounts,
        _roomy_meters,
        "CLAUDE_CONFIG_DIR",
        support.all_product_adapters[Product.CLAUDE].usage_limit_signatures,
    )
    monkeypatch.setitem(account_broker.all_product_adapters, Product.CLAUDE, adapter)
    return all_accounts


class _Child:
    def __init__(self, *all_completions: tuple[int, str, str]) -> None:
        self.all_completions = list(all_completions)
        self.all_homes: list[str] = []

    def __call__(
        self, command: object, **options: object
    ) -> subprocess.CompletedProcess[str]:
        self.all_homes.append(Path(options["env"]["CLAUDE_CONFIG_DIR"]).name)
        returncode, stdout, stderr = self.all_completions.pop(0)
        return subprocess.CompletedProcess(command, returncode, stdout, stderr)


def _event_lines(*all_events: dict[str, object]) -> list[str]:
    return [json.dumps(each_event) for each_event in all_events]


def _transcript(
    result_text: str, *, assistant_text: str = "working", tool_output: str = "ok"
) -> list[str]:
    return _event_lines(
        {"type": "system", "subtype": "init", "session_id": "s1"},
        {
            "type": "assistant",
            "message": {"content": [{"type": "text", "text": assistant_text}]},
        },
        {
            "type": "user",
            "message": {"content": [{"type": "tool_result", "content": tool_output}]},
        },
        {
            "type": "result",
            "subtype": "success",
            "is_error": True,
            "result": result_text,
        },
    )


def _warned_stream(all_transcript_lines: list[str]) -> str:
    opening, *all_middle, result_line = all_transcript_lines
    return (
        "\n".join(
            [
                NODE_WARNING,
                opening,
                NODE_WARNING,
                NODE_TRACE_HINT,
                *all_middle,
                result_line,
                NODE_WARNING,
                NODE_TRACE_HINT,
            ]
        )
        + "\n"
    )


def _spent_marks() -> dict[str, object]:
    return account_broker._load_state(account_broker.broker_state_path())["spent"]


STREAM_JSON_COMMAND = ("claude", "-p", "--output-format", "stream-json", "--verbose")


def _run_pinned(
    child: _Child, name: str = "alpha", command: tuple[str, ...] = ("claude", "-p")
) -> support.JobOutcome:
    with account_broker.override_subprocess_runner(child):
        outcome, _ = account_broker._execute(
            Product.CLAUDE,
            command,
            now=NOW,
            pinned_account_digest=account_digest(name),
        )
    return outcome


@pytest.mark.parametrize(
    "stdout",
    (
        pytest.param(
            _warned_stream(_transcript(WEEKLY_LIMIT)),
            id="warnings-before-inside-and-after",
        ),
        pytest.param(
            "\n".join(
                [NODE_WARNING, *_transcript(WEEKLY_LIMIT), NODE_WARNING, NODE_WARNING]
            )
            + "\n",
            id="two-after-the-result",
        ),
        pytest.param(
            "\n".join(
                [
                    *_transcript(WEEKLY_LIMIT)[:-1],
                    NODE_WARNING,
                    _transcript(WEEKLY_LIMIT)[-1][:100],
                    NODE_WARNING,
                ]
            )
            + "\n",
            id="cut-off-result-then-a-warning",
        ),
    ),
)
def test_should_read_a_limit_result_behind_runtime_warning_lines(stdout: str) -> None:
    found = support.claude_usage_limit_message(stdout, "", ALL_USAGE_LIMIT_SIGNATURES)

    assert found is not None and WEEKLY_LIMIT.startswith(found[:30])


def test_should_read_a_model_block_result_behind_runtime_warning_lines() -> None:
    assert (
        support.claude_model_block_message(_warned_stream(_transcript(MODEL_BLOCK)), "")
        == MODEL_BLOCK
    )


@pytest.mark.parametrize(
    "stdout",
    (
        pytest.param(
            _warned_stream(_transcript("tests failed", tool_output=WEEKLY_LIMIT)),
            id="limit-in-tool-output",
        ),
        pytest.param(
            _warned_stream(_transcript("tests failed", assistant_text=WEEKLY_LIMIT)),
            id="limit-in-model-text",
        ),
        pytest.param(
            _warned_stream(_transcript("tests failed", tool_output=MODEL_BLOCK)),
            id="block-in-tool-output",
        ),
        pytest.param(
            "\n".join(
                [
                    "Here is a sample:",
                    NODE_WARNING,
                    *_transcript(WEEKLY_LIMIT)[:1],
                    "and then",
                    *_transcript(WEEKLY_LIMIT)[-1:],
                    "done",
                ]
            )
            + "\n",
            id="transcript-lines-the-model-wrote-among-prose",
        ),
    ),
)
def test_should_not_read_a_limit_or_block_from_tool_output_model_text_or_prose(
    stdout: str,
) -> None:
    assert (
        support.claude_usage_limit_message(stdout, "", ALL_USAGE_LIMIT_SIGNATURES)
        is None
    )
    assert support.claude_model_block_message(stdout, "") is None


def test_should_mark_the_pinned_account_spent_when_warning_lines_surround_its_limit_result(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    all_accounts = _use_roster(monkeypatch, tmp_path, "alpha", "beta")
    child = _Child((1, _warned_stream(_transcript(WEEKLY_LIMIT)), ""))

    first_outcome = _run_pinned(child)
    second_outcome = _run_pinned(child)

    assert (first_outcome.status, first_outcome.returncode) == (
        "exhausted",
        WAIT_EXIT_CODE,
    )
    assert (second_outcome.status, second_outcome.returncode) == (
        "wait",
        WAIT_EXIT_CODE,
    )
    assert child.all_homes == ["alpha"]
    assert list(_spent_marks()) == [account_broker._state_key(all_accounts[0])]


def test_should_report_no_usable_account_when_warning_lines_surround_a_model_block_result(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _use_roster(monkeypatch, tmp_path, "alpha")
    outcome = _run_pinned(_Child((1, _warned_stream(_transcript(MODEL_BLOCK)), "")))

    assert (outcome.status, outcome.returncode) == (
        "no_usable_account",
        NO_USABLE_ACCOUNT_EXIT_CODE,
    )
    assert _spent_marks() == {}


ALL_UNANCHORED_SIGN_IN_TEXTS = (
    'MCP server "github": SSE error: authorization failed (HTTP 401) for https://api.githubcopilot.com/mcp',
    "PostToolUse hook printed: the deploy stored token expired, skipping upload",
    "hook note: Not logged in · Please run /login to the deploy service",
    "Failed to authenticate: gh token missing",
    "Failed to authenticate: the deploy service refused the stored key",
    "Failed to authenticate through the broker: interaction required",
)


@pytest.mark.parametrize("stderr_text", ALL_UNANCHORED_SIGN_IN_TEXTS)
def test_should_not_stop_a_pinned_account_for_sign_in_words_inside_another_line(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, stderr_text: str
) -> None:
    _use_roster(monkeypatch, tmp_path, "alpha")
    stdout = (
        "\n".join(
            _event_lines(
                {"type": "system", "subtype": "init"},
                {"type": "result", "subtype": "error_max_turns", "is_error": True},
            )
        )
        + "\n"
    )

    outcome = _run_pinned(_Child((1, stdout, stderr_text + "\n")))

    assert (outcome.status, outcome.returncode) == (
        account_broker.ADVISOR_BLOCKED_STATUS,
        1,
    )
    assert support.claude_sign_in_failure_message(stdout, stderr_text) is None


ALL_CLI_SIGN_IN_LINES = (
    f"Not logged in {DOT} Please run /login",
    f"Not logged in {DOT} Run /status for details",
    f"Authentication required {DOT} Sign in again to continue",
    f"Invalid API key {DOT} Fix external API key",
    f"OAuth token revoked {DOT} Please run /login",
    f"Login expired {DOT} Please run /login",
    f"Login reached its time limit {DOT} Please run /login",
    "Failed to authenticate. API Error: 401 OAuth token has expired",
    "Failed to authenticate: OAuth token revoked. Please log in again or contact your administrator.",
    "Failed to authenticate: OAuth session expired and could not be refreshed",
    "Failed to authenticate: this login reached its time limit and cannot be renewed. Run `claude auth login` to sign in again.",
    "Failed to authenticate: your claude.ai login expired. Claude Code tried your saved key instead.",
    f"Please run /login {DOT} API Error: 401 Invalid bearer token",
    "Session expired. Please run /login to sign in again.",
    f"Your organization has disabled API key authentication {DOT} Sign in again with your claude.ai account",
)


@pytest.mark.parametrize("message", ALL_CLI_SIGN_IN_LINES)
def test_should_read_each_cli_sign_in_line_on_stderr_and_in_an_error_result(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, message: str
) -> None:
    _use_roster(monkeypatch, tmp_path, "alpha")
    result_stream = "\n".join(_transcript(message)) + "\n"

    assert (
        support.claude_sign_in_failure_message("", "\x1b[31m" + message + "\x1b[0m\n")
        == message
    )
    assert support.claude_sign_in_failure_message(result_stream, "") == message
    assert (
        support.claude_sign_in_failure_message(f"partial answer\n{message}\n", "")
        is None
    )
    outcome = _run_pinned(_Child((1, result_stream, "")))
    assert (outcome.status, outcome.returncode) == (
        "no_usable_account",
        NO_USABLE_ACCOUNT_EXIT_CODE,
    )
    assert f"alpha: {message}" in outcome.stderr


def test_should_read_the_admin_request_prefixed_stop_line_as_a_model_block() -> None:
    assert (
        support.claude_model_block_message("", ADMIN_PREFIXED_BLOCK + "\n")
        == ADMIN_PREFIXED_BLOCK
    )
    assert (
        support.claude_model_block_message(
            "\n".join(_transcript(ADMIN_PREFIXED_BLOCK)) + "\n", ""
        )
        == ADMIN_PREFIXED_BLOCK
    )
    assert (
        support.claude_model_block_message(
            f"partial answer\n{ADMIN_PREFIXED_BLOCK}\n", ""
        )
        is None
    )
    assert (
        support.claude_usage_limit_message(
            "", ADMIN_PREFIXED_BLOCK + "\n", ALL_USAGE_LIMIT_SIGNATURES
        )
        is None
    )


@pytest.mark.parametrize(
    ("message", "is_limit"),
    (
        (f"You've hit your session limit {DOT} try again in 5m", True),
        (f"You've hit your weekly limit {DOT} try again in 3 days", True),
        (f"You've hit your rate limit {DOT} try again in 1m", False),
    ),
)
def test_should_read_try_again_after_a_cli_limit_name_as_a_usage_limit_and_after_rate_limit_as_none(
    message: str, is_limit: bool
) -> None:
    found = support.claude_usage_limit_message(
        "\n".join(_transcript(message)) + "\n", "", ALL_USAGE_LIMIT_SIGNATURES
    )

    assert (found == message) is is_limit
    assert (found is None) is not is_limit


def test_should_retry_a_state_swap_refused_by_another_open_handle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    all_delays: list[float] = []
    monkeypatch.setattr(support.time, "sleep", all_delays.append)
    all_attempts: list[int] = []

    def refuse_twice() -> str:
        all_attempts.append(len(all_attempts))
        if len(all_attempts) < 3:
            raise PermissionError(
                13,
                "The process cannot access the file because it is being used by another process",
            )
        return "swapped"

    assert support.retry_while_shared(Path("state.json"), refuse_twice) == "swapped"
    assert len(all_attempts) == 3
    assert len(all_delays) == 2
    assert 0.005 <= all_delays[0] <= 0.01
    assert 0.01 <= all_delays[1] <= 0.02


def test_should_raise_a_refused_permission_at_once_off_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(support, "is_windows_host", lambda: False)
    all_attempts: list[int] = []

    def refuse() -> None:
        all_attempts.append(1)
        raise PermissionError(13, "denied")

    with pytest.raises(PermissionError):
        support.retry_while_shared(Path("state.json"), refuse)
    assert all_attempts == [1]


def test_should_give_a_configuration_error_when_the_state_file_stays_held(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    all_clock_readings = iter([0.0, 1.0, 100.0])
    monkeypatch.setattr(support.time, "monotonic", lambda: next(all_clock_readings))
    monkeypatch.setattr(support.time, "sleep", lambda _seconds: None)

    def refuse() -> None:
        raise PermissionError(13, "held")

    with pytest.raises(
        BrokerConfigurationError, match="stayed open in another process"
    ):
        support.retry_while_shared(Path("state.json"), refuse)


def test_should_save_the_spent_mark_when_the_first_swaps_are_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    all_accounts = _use_roster(monkeypatch, tmp_path, "alpha")
    monkeypatch.setattr(support.time, "sleep", lambda _seconds: None)
    real_replace = os.replace
    all_refusals = [PermissionError(13, "held"), PermissionError(13, "held")]

    def replace_after_refusals(source: str, target: object) -> None:
        if all_refusals:
            raise all_refusals.pop(0)
        real_replace(source, target)

    monkeypatch.setattr(support.os, "replace", replace_after_refusals)
    outcome = _run_pinned(_Child((1, "\n".join(_transcript(WEEKLY_LIMIT)) + "\n", "")))

    assert (outcome.status, outcome.returncode) == ("exhausted", WAIT_EXIT_CODE)
    assert all_refusals == []
    assert list(_spent_marks()) == [account_broker._state_key(all_accounts[0])]


def test_should_exit_with_the_configuration_code_when_the_state_file_stays_held(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _use_roster(monkeypatch, tmp_path, "alpha")
    monkeypatch.setattr(support, "STATE_FILE_SHARING_RETRY_SECONDS", 0.0)

    def refuse(_source: str, _target: object) -> None:
        raise PermissionError(13, "held")

    monkeypatch.setattr(support.os, "replace", refuse)

    assert (
        account_broker.main(["choose", "--product", "claude", "--spent", "alpha"])
        == CONFIGURATION_ERROR_EXIT_CODE
    )
    assert "stayed open in another process" in capsys.readouterr().err


STATE_READER = (
    "import sys, time\n"
    "end = time.monotonic() + float(sys.argv[2])\n"
    "while time.monotonic() < end:\n"
    "    try:\n"
    "        with open(sys.argv[1], encoding='utf-8') as stream:\n"
    "            stream.read()\n"
    "    except OSError:\n"
    "        pass\n"
)


def test_should_save_state_while_other_processes_keep_reading_it(
    tmp_path: Path,
) -> None:
    state_path = tmp_path / "account-broker" / "state.json"
    support._save_state(state_path, {"meters": {}, "spent": {}, "affinity": {}})
    all_readers = [
        subprocess.Popen([sys.executable, "-c", STATE_READER, str(state_path), "20"])
        for _ in range(4)
    ]
    try:
        time.sleep(1.0)
        for each_index in range(60):
            support._save_state(
                state_path,
                {
                    "meters": {},
                    "spent": {f"claude:a{each_index}:home": NOW.timestamp()},
                    "affinity": {},
                },
            )
    finally:
        for each_reader in all_readers:
            each_reader.kill()
            each_reader.wait(timeout=30)

    assert len(support._load_state(state_path)["spent"]) == 60
