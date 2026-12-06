"""Tests for state file retries under many readers, stray lines in stream-json output, and account names without UTF-8."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

import account_broker
import account_broker_support as support
import dev_env_scripts_constants.account_broker_constants as broker_constants
from account_broker_support import Account, Meters, Product, ProductAdapter
from dev_env_scripts_constants.account_broker_constants import (
    CONFIGURATION_ERROR_EXIT_CODE,
    WAIT_EXIT_CODE,
    BrokerConfigurationError,
    BrokerStateHeldRunFatal,
    account_digest,
)
from dev_env_scripts_constants.claude_chain_constants import ALL_USAGE_LIMIT_SIGNATURES

DOT = "·"
NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
WEEKLY_LIMIT = f"You've hit your weekly limit {DOT} resets Dec 9, 10am (UTC)"
MODEL_BLOCK = "Fable 5 requires usage credits. Switch to another model to continue."
SIGN_IN_REFUSAL = "Failed to authenticate. API Error: 401 OAuth token has expired"
ALL_STRAY_LINES = (
    "Debugger attached.",
    "Waiting for the debugger to disconnect...",
    "Here is a sample:",
)
STREAM_JSON_COMMAND = ("claude", "-p", "--output-format", "stream-json", "--verbose")
TEXT_COMMAND = ("claude", "-p")
READER_COUNT = 8
SAVE_COUNT = 12
READER_SECONDS = 25
STRESSED_SINGLE_HOLDER_SECONDS = 1.0
LONE_SURROGATE_NAME = "\ud800alpha"


@pytest.fixture(autouse=True)
def windows_sharing_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    """Apply the Windows file sharing retry on every host, so the retry tests run on Linux CI too."""
    monkeypatch.setattr(support, "is_windows_host", lambda: True)


class _SteppingClock:
    def __init__(self, step_seconds: float) -> None:
        self.step_seconds = step_seconds
        self.now = 0.0

    def __call__(self) -> float:
        reading = self.now
        self.now += self.step_seconds
        return reading


def _refuse_until(attempt_count: int | None) -> tuple[list[int], object]:
    all_attempts: list[int] = []

    def operation() -> str:
        all_attempts.append(len(all_attempts))
        if attempt_count is None or len(all_attempts) <= attempt_count:
            raise PermissionError(
                13,
                "The process cannot access the file because it is being used by another process",
            )
        return "swapped"

    return all_attempts, operation


def _use_fake_time(
    monkeypatch: pytest.MonkeyPatch, step_seconds: float = 1.0
) -> _SteppingClock:
    clock = _SteppingClock(step_seconds)
    monkeypatch.setattr(support.time, "monotonic", clock)
    monkeypatch.setattr(support.time, "sleep", lambda _seconds: None)
    return clock


def _rotating_holders(monkeypatch: pytest.MonkeyPatch) -> None:
    all_holder_sets = [
        frozenset({4120}),
        frozenset({5032}),
        frozenset({4120, 5032}),
        frozenset(),
    ]
    all_queries: list[Path] = []

    def holders(path: Path) -> frozenset[int]:
        all_queries.append(path)
        return all_holder_sets[len(all_queries) % len(all_holder_sets)]

    monkeypatch.setattr(support, "state_file_holders", holders, raising=False)


def test_should_keep_retrying_past_the_single_holder_window_while_the_holders_keep_changing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _use_fake_time(monkeypatch)
    _rotating_holders(monkeypatch)
    all_attempts, operation = _refuse_until(40)

    assert support.retry_while_shared(Path("state.json"), operation) == "swapped"
    assert len(all_attempts) == 41


def test_should_stop_after_the_single_holder_window_when_one_process_never_releases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = _use_fake_time(monkeypatch)
    monkeypatch.setattr(
        support, "state_file_holders", lambda _path: frozenset({4120}), raising=False
    )
    all_attempts, operation = _refuse_until(None)

    with pytest.raises(
        BrokerStateHeldRunFatal, match="stayed open in another process for 15 s"
    ):
        support.retry_while_shared(Path("state.json"), operation)
    assert 15 <= len(all_attempts) <= 17
    assert clock.now <= 18


def test_should_stop_after_the_single_holder_window_when_the_holders_cannot_be_listed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _use_fake_time(monkeypatch)
    monkeypatch.setattr(
        support, "state_file_holders", lambda _path: None, raising=False
    )
    all_attempts, operation = _refuse_until(None)

    with pytest.raises(BrokerStateHeldRunFatal, match="for 15 s"):
        support.retry_while_shared(Path("state.json"), operation)
    assert len(all_attempts) <= 17


def test_should_stop_at_the_total_bound_while_the_holders_keep_changing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = _use_fake_time(monkeypatch)
    _rotating_holders(monkeypatch)
    _, operation = _refuse_until(None)

    with pytest.raises(
        BrokerStateHeldRunFatal, match="held by one process after another, for 120 s"
    ) as stopped:
        support.retry_while_shared(Path("state.json"), operation)
    assert isinstance(stopped.value, BrokerConfigurationError)
    assert 120 <= clock.now <= 123


def test_should_jitter_each_retry_wait_inside_its_backoff_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    all_delays: list[float] = []
    monkeypatch.setattr(support.time, "sleep", all_delays.append)
    monkeypatch.setattr(support.random, "uniform", lambda low, _high: low)
    _, operation = _refuse_until(3)

    support.retry_while_shared(Path("state.json"), operation)

    assert all_delays == pytest.approx([0.005, 0.01, 0.02])


def test_should_list_no_holders_of_a_file_nothing_holds_open(tmp_path: Path) -> None:
    state_path = tmp_path / "state.json"
    state_path.write_text("{}", encoding="utf-8")

    assert support.state_file_holders(state_path) in (frozenset(), None)


@pytest.mark.skipif(
    sys.platform != "win32",
    reason="only Windows lists the processes that hold a file open",
)
def test_should_list_a_process_that_holds_the_file_open(tmp_path: Path) -> None:
    state_path = tmp_path / "state.json"
    state_path.write_text("{}", encoding="utf-8")
    holder = subprocess.Popen(
        [sys.executable, "-c", HOLDER_SCRIPT, str(state_path)],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout.readline().strip() == "held"
        assert support.state_file_holders(state_path) == frozenset({holder.pid})
    finally:
        holder.kill()
        holder.wait(timeout=30)


HOLDER_SCRIPT = (
    "import sys, time\n"
    "stream = open(sys.argv[1], 'rb')\n"
    "print('held', flush=True)\n"
    "time.sleep(60)\n"
)
BROKER_READER_SCRIPT = (
    "import sys, time\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "from pathlib import Path\n"
    "from account_broker_support import _load_state\n"
    "end = time.monotonic() + float(sys.argv[3])\n"
    "while time.monotonic() < end:\n"
    "    _load_state(Path(sys.argv[2]))\n"
)


def test_should_save_state_while_eight_broker_readers_keep_reading_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        support, "STATE_FILE_SHARING_RETRY_SECONDS", STRESSED_SINGLE_HOLDER_SECONDS
    )
    state_path = tmp_path / "account-broker" / "state.json"
    support._save_state(state_path, {"meters": {}, "spent": {}, "affinity": {}})
    scripts_directory = Path(support.__file__).resolve().parent
    all_readers = [
        subprocess.Popen(
            [
                sys.executable,
                "-c",
                BROKER_READER_SCRIPT,
                str(scripts_directory),
                str(state_path),
                str(READER_SECONDS),
            ]
        )
        for _ in range(READER_COUNT)
    ]
    all_failures: list[str] = []
    try:
        time.sleep(2.0)
        for each_index in range(SAVE_COUNT):
            try:
                support._save_state(
                    state_path,
                    {
                        "meters": {},
                        "spent": {f"claude:a{each_index}:home": NOW.timestamp()},
                        "affinity": {},
                    },
                )
            except BrokerStateHeldRunFatal as error:
                all_failures.append(str(error))
    finally:
        for each_reader in all_readers:
            each_reader.kill()
            each_reader.wait(timeout=30)

    assert all_failures == []
    assert len(support._load_state(state_path)["spent"]) == SAVE_COUNT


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


def _run_pinned(child: _Child, command: tuple[str, ...]) -> support.JobOutcome:
    with account_broker.override_subprocess_runner(child):
        outcome, _ = account_broker._execute(
            Product.CLAUDE,
            command,
            now=NOW,
            pinned_account_digest=account_digest("alpha"),
        )
    return outcome


def _stream_with_stray_line(
    result_text: str, stray_line: str, *, tool_output: str = "ok"
) -> str:
    all_lines = [
        stray_line,
        json.dumps({"type": "system", "subtype": "init", "session_id": "s1"}),
        stray_line,
        json.dumps(
            {
                "type": "assistant",
                "message": {"content": [{"type": "text", "text": "working"}]},
            }
        ),
        json.dumps(
            {
                "type": "user",
                "message": {
                    "content": [{"type": "tool_result", "content": tool_output}]
                },
            }
        ),
        stray_line,
        json.dumps(
            {
                "type": "result",
                "subtype": "success",
                "is_error": True,
                "result": result_text,
            }
        ),
        stray_line,
    ]
    return "\n".join(all_lines) + "\n"


@pytest.mark.parametrize("stray_line", ALL_STRAY_LINES)
def test_should_mark_the_pinned_account_spent_when_a_stray_line_sits_inside_a_stream_json_transcript(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, stray_line: str
) -> None:
    all_accounts = _use_roster(monkeypatch, tmp_path, "alpha")
    child = _Child((1, _stream_with_stray_line(WEEKLY_LIMIT, stray_line), ""))

    outcome = _run_pinned(child, STREAM_JSON_COMMAND)

    assert (outcome.status, outcome.returncode) == ("exhausted", WAIT_EXIT_CODE)
    all_spent = account_broker._load_state(account_broker.broker_state_path())["spent"]
    assert list(all_spent) == [account_broker._state_key(all_accounts[0])]


@pytest.mark.parametrize("stray_line", ALL_STRAY_LINES)
def test_should_read_each_cli_line_behind_a_stray_line_in_stream_json_output(
    stray_line: str,
) -> None:
    assert (
        support.claude_usage_limit_message(
            _stream_with_stray_line(WEEKLY_LIMIT, stray_line),
            "",
            ALL_USAGE_LIMIT_SIGNATURES,
            is_stream_json=True,
        )
        == WEEKLY_LIMIT
    )
    assert (
        support.claude_model_block_message(
            _stream_with_stray_line(MODEL_BLOCK, stray_line), "", is_stream_json=True
        )
        == MODEL_BLOCK
    )
    assert (
        support.claude_sign_in_failure_message(
            _stream_with_stray_line(SIGN_IN_REFUSAL, stray_line),
            "",
            is_stream_json=True,
        )
        == SIGN_IN_REFUSAL
    )


def test_should_read_a_cut_off_result_followed_by_a_stray_line_in_stream_json_output() -> (
    None
):
    whole_stream = _stream_with_stray_line(
        WEEKLY_LIMIT, "Debugger attached."
    ).splitlines()
    cut_off_stream = (
        "\n".join([*whole_stream[:6], whole_stream[6][:100], "Debugger attached."])
        + "\n"
    )

    found = support.claude_usage_limit_message(
        cut_off_stream, "", ALL_USAGE_LIMIT_SIGNATURES, is_stream_json=True
    )

    assert found is not None and WEEKLY_LIMIT.startswith(found[:30])


@pytest.mark.parametrize("stray_line", ALL_STRAY_LINES)
def test_should_never_read_tool_output_inside_a_stream_json_transcript_with_stray_lines(
    stray_line: str,
) -> None:
    stdout = _stream_with_stray_line(
        "tests failed", stray_line, tool_output=WEEKLY_LIMIT
    )

    assert (
        support.claude_usage_limit_message(
            stdout, "", ALL_USAGE_LIMIT_SIGNATURES, is_stream_json=True
        )
        is None
    )
    assert (
        support.claude_model_block_message(
            _stream_with_stray_line(
                "tests failed", stray_line, tool_output=MODEL_BLOCK
            ),
            "",
            is_stream_json=True,
        )
        is None
    )


def test_should_not_read_transcript_lines_the_model_wrote_among_text_output_prose(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _use_roster(monkeypatch, tmp_path, "alpha")
    stdout = _stream_with_stray_line(WEEKLY_LIMIT, "Here is a sample:")

    outcome = _run_pinned(_Child((1, stdout, "")), TEXT_COMMAND)

    assert (
        support.claude_usage_limit_message(stdout, "", ALL_USAGE_LIMIT_SIGNATURES)
        is None
    )
    assert (outcome.status, outcome.returncode) == (
        account_broker.ADVISOR_BLOCKED_STATUS,
        1,
    )


@pytest.mark.parametrize(
    ("command", "is_stream_json"),
    (
        (STREAM_JSON_COMMAND, True),
        (("claude", "-p", "--output-format=stream-json", "--verbose"), True),
        (
            (
                "claude",
                "-p",
                "--output-format",
                "stream-json",
                "--output-format",
                "json",
            ),
            False,
        ),
        (("claude", "-p", "--output-format", "json"), False),
        (("claude", "-p", "--output-format"), False),
        (TEXT_COMMAND, False),
    ),
)
def test_should_read_the_requested_output_format_from_the_command(
    command: tuple[str, ...], is_stream_json: bool
) -> None:
    assert support.requests_stream_json(command) is is_stream_json


def test_account_digest_should_refuse_a_lone_surrogate_with_a_configuration_error() -> (
    None
):
    with pytest.raises(BrokerConfigurationError) as refused:
        broker_constants.account_digest(LONE_SURROGATE_NAME)

    assert "lone surrogate" in str(refused.value)
    assert "alpha" not in str(refused.value)


def test_should_exit_with_the_configuration_code_when_a_roster_account_name_is_a_lone_surrogate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    main_home = Path.home() / ".claude"
    main_home.mkdir(parents=True)
    (main_home / "claude-chain.json").write_text(
        json.dumps(
            {
                "chain": [
                    {
                        "command": LONE_SURROGATE_NAME,
                        "credentials_path": str(tmp_path / "second" / ".credentials.json"),
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (main_home / "extra-profiles.json").write_text('["extra"]', encoding="utf-8")
    all_launches: list[object] = []
    monkeypatch.setattr(account_broker.sys, "stdin", _EmptyStdin())
    report_path = tmp_path / "report.json"

    with account_broker.override_subprocess_runner(
        lambda command, **_options: all_launches.append(command)
    ):
        exit_code = account_broker.main(
            [
                "run",
                "--product",
                "claude",
                "--report",
                str(report_path),
                "--account-digest",
                account_digest("main"),
                "--",
                "job",
            ]
        )

    assert exit_code == CONFIGURATION_ERROR_EXIT_CODE
    assert "lone surrogate" in capsys.readouterr().err
    assert all_launches == []


class _EmptyInput:
    def read(self) -> bytes:
        return b""


class _EmptyStdin:
    buffer = _EmptyInput()
