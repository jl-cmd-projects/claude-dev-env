"""Dry-run, pre-register, run and pilot the claude-daytoday suite against a fake account broker and a fake ``claude``."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import daytoday_profile
import grade
from grade_support.clean_room import InterpreterTree, LoadedLibrary
from harness_extractors.claude_daytoday_usage import (
    compaction_count,
    thread_input_tokens,
)
from harness_launchers.claude_daytoday import (
    DaytodayLaunch,
    DaytodayLaunchRequest,
    launch_daytoday_trial,
)
from harness_suites.config.constants import EVAL_ROOT
from harness_suites.config.daytoday_tasks_constants import (
    DAYTODAY_FIXTURE_TREE_SHA256,
)
from harness_suites.daytoday_suite import load_daytoday_suite
from harness_suites.daytoday_tasks import daytoday_fixture_root
from token_table_support.aggregate import require_arm_agreement
from token_table_support.records import load_records, load_trials
from trial_support.daytoday_suite_run import (
    DaytodaySeams,
    GraderInterpreter,
    live_daytoday_seams,
    live_grader_interpreter,
    require_readable_grader_interpreter,
)
from trial_support.definitions import TrialRunFatal
from trial_support.suite_cli import (
    live_seams_factory,
    parse_suite_arguments,
    run_suite_command,
)
from trial_support.suite_run import SuiteSeams
from trial_support.tests.suite_runs import answer_grader

ACCOUNT_NAME = "synthetic-account"
ACCOUNT_DIGEST = hashlib.sha256(ACCOUNT_NAME.encode()).hexdigest()[:12]
SESSION = "00000000-0000-4000-8000-00000000d4d4"
ANSWER_TASK = "find-incident-account"
STEP_MODEL = "claude-sonnet-5-5"
SUBAGENT_MODEL = "claude-haiku-5-5"
CLI_VERSION_TEXT = "9.9.9 (Claude Code)"
SOURCE_COMMIT = "c" * 40
MAIN_COUNTS = (10, 1000, 400000, 50)
TOOL_SUBAGENT_COUNTS = (5, 500, 100000, 20)
TEXT_SUBAGENT_COUNTS = (5, 0, 250000, 10)
RESIDUAL_UNCACHED = 7

FAKE_BROKER_SOURCE = """
import json, os, subprocess, sys
from pathlib import Path

all_arguments = sys.argv[1:]
if all_arguments[0] == "accounts":
    print(json.dumps({"accounts": [{"name": os.environ["FAKE_ACCOUNT_NAME"], "home": os.environ["FAKE_ACCOUNT_HOME"]}]}))
    raise SystemExit(0)
separator_index = all_arguments.index("--")
all_own, all_child = all_arguments[:separator_index], all_arguments[separator_index + 1:]
report_path = Path(all_own[all_own.index("--report") + 1])
mode = os.environ.get("FAKE_BROKER_MODE", "")
status = "usage_limited" if mode == "usage-limited" else "ok"
if mode == "wait-once":
    marker = Path(os.environ["FAKE_BROKER_MARKER"])
    if not marker.exists():
        marker.write_text("waited", encoding="utf-8")
        report_path.write_text(json.dumps({
            "final_decision": {"wait_cause": "meter_unread"},
            "events": [],
        }), encoding="utf-8")
        raise SystemExit(3)
report = {
    "final_decision": {"home": os.environ["FAKE_ACCOUNT_HOME"]},
    "events": [{"type": "attempt", "account": os.environ["FAKE_ACCOUNT_NAME"], "status": status}],
}
if mode == "usage-limited":
    report_path.write_text(json.dumps(report), encoding="utf-8")
    raise SystemExit(4)
if all_child[0] == "claude":
    all_child = [sys.executable, str(Path(__file__).with_name("fake_claude.py")), *all_child[1:]]
environment = dict(os.environ)
environment["CLAUDE_CONFIG_DIR"] = os.environ["FAKE_ACCOUNT_HOME"]
completed = subprocess.run(all_child, input=sys.stdin.buffer.read(), capture_output=True, env=environment)
report_path.write_text(json.dumps(report), encoding="utf-8")
sys.stdout.buffer.write(completed.stdout)
sys.stderr.buffer.write(completed.stderr)
raise SystemExit(completed.returncode)
"""

FAKE_CLAUDE_SOURCE = """
import json, os, sys, time
from pathlib import Path

prompt = sys.stdin.buffer.read().decode("utf-8")
mode = os.environ.get("FAKE_CLAUDE_MODE", "")
session = os.environ["FAKE_SESSION"]
step_model, subagent_model = "claude-sonnet-5-5", "claude-haiku-5-5"
main_model = "claude-opus-5-5" if mode == "model-mismatch" else step_model
opt_in_path = Path(os.environ["CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE"])
Path(os.environ["FAKE_RECORD_PATH"]).write_text(json.dumps({
    "argv": sys.argv[1:],
    "opt_in": opt_in_path.read_text(encoding="utf-8"),
    "prompt": prompt,
}), encoding="utf-8")
if mode == "hang":
    time.sleep(300)
config_dir = Path(os.environ["CLAUDE_CONFIG_DIR"])
if mode == "drift":
    (config_dir / "settings.json").write_text('{"model": "changed"}', encoding="utf-8")
edit_targets = {
    "write-scratch": str(opt_in_path.parent / "notes.md"),
    "write-workspace": "notes.md",
    "write-outside": os.environ.get("FAKE_OUTSIDE_PATH", ""),
}
tool_input = {"command": "ls"}
tool_name = "Bash"
if mode in edit_targets:
    tool_name, tool_input = "Write", {"file_path": edit_targets[mode], "content": "x"}


def usage(counts):
    return {"input_tokens": counts[0], "cache_creation_input_tokens": counts[1],
            "cache_read_input_tokens": counts[2], "output_tokens": counts[3]}


def message(message_id, model, counts, content):
    return {"id": message_id, "type": "message", "role": "assistant", "model": model,
            "content": content, "usage": usage(counts)}


def billed(counts):
    return {"inputTokens": counts[0], "outputTokens": counts[3], "cacheReadInputTokens": counts[2],
            "cacheCreationInputTokens": counts[1], "webSearchRequests": 0, "costUSD": 0.5,
            "contextWindow": 200000}


text = [{"type": "text", "text": "ok"}]
tool = [{"type": "tool_use", "id": "toolu_2", "name": tool_name, "input": tool_input}]
main_counts, tool_counts, text_counts = (10, 1000, 400000, 50), (5, 500, 100000, 20), (5, 0, 250000, 10)
all_stdout = [
    {"type": "system", "subtype": "init", "session_id": session, "cwd": os.getcwd(), "model": main_model},
    {"type": "assistant", "parent_tool_use_id": None, "session_id": session,
     "message": message("msg_main", main_model, main_counts, text)},
]
if mode != "main-only":
    all_stdout.append({"type": "assistant", "parent_tool_use_id": "toolu_1", "session_id": session,
                       "message": message("msg_sub_tool", subagent_model, tool_counts, tool)})
if mode != "no-result":
    all_stdout.append({
        "type": "result", "subtype": "success", "is_error": False,
        "result": os.environ.get("FAKE_FINAL", "Traced it.\\nANSWER: ma_K7Q2M"), "session_id": session,
        "modelUsage": {
            main_model: billed((main_counts[0] + 7, main_counts[1], main_counts[2], main_counts[3])),
            subagent_model: billed((10, 500, 350000, 30)),
        },
    })
project = config_dir / "projects" / os.environ["CLAUDE_CODE_PROJECT_DIR_NAME"]
(project / session / "subagents").mkdir(parents=True, exist_ok=True)
if mode != "no-main-transcript":
    (project / f"{session}.jsonl").write_text("".join(json.dumps(each) + "\\n" for each in [
        {"type": "assistant", "isSidechain": False, "sessionId": session,
         "message": message("msg_main", main_model, main_counts, text)},
        {"type": "system", "subtype": "compact_boundary", "isSidechain": False, "sessionId": session},
    ]), encoding="utf-8")
if mode not in ("no-subagent-transcripts", "main-only"):
    (project / session / "subagents" / "agent-a1.jsonl").write_text("".join(json.dumps(each) + "\\n" for each in [
        {"type": "assistant", "isSidechain": True, "sessionId": session,
         "message": message("msg_sub_tool", subagent_model, tool_counts, tool)},
        {"type": "assistant", "isSidechain": True, "sessionId": session,
         "message": message("msg_sub_text", subagent_model, text_counts, text)},
        {"type": "system", "subtype": "compact_boundary", "isSidechain": True, "sessionId": session},
    ]), encoding="utf-8")
for each_event in all_stdout:
    print(json.dumps(each_event))
"""


@dataclass
class FakeClock:
    now: datetime = field(
        default_factory=lambda: datetime(2026, 12, 8, tzinfo=timezone.utc)
    )
    all_sleeps: list[float] = field(default_factory=list)

    def __call__(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.all_sleeps.append(seconds)
        self.now += timedelta(seconds=seconds)


@dataclass(frozen=True)
class FakeWorld:
    eval_root: Path
    checkout: Path
    account_home: Path
    record_path: Path
    clock: FakeClock
    seams: DaytodaySeams


@pytest.fixture(scope="session")
def fixture_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    template_root = tmp_path_factory.mktemp("daytoday-template")
    (template_root / "harness_suites").mkdir()
    return daytoday_fixture_root(template_root)


def _build_eval_root(root: Path, fixture_template: Path) -> Path:
    suites = root / "harness_suites"
    suites.mkdir(parents=True)
    for each_name in ("claude_daytoday.json", "claude_daytoday_tasks.json"):
        shutil.copyfile(EVAL_ROOT / "harness_suites" / each_name, suites / each_name)
    shutil.copytree(fixture_template, suites / "daytoday_fixture")
    (root / "trials.jsonl").write_text("", encoding="utf-8")
    return root


@pytest.fixture
def world(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fixture_template: Path
) -> FakeWorld:
    temporary = tmp_path / "tmp"
    temporary.mkdir()
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(temporary))
    monkeypatch.setattr("tempfile.tempdir", str(temporary))
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    eval_root = _build_eval_root(tmp_path / "repo" / "eval", fixture_template)
    checkout = tmp_path / "checkout"
    scripts = checkout / "packages" / "claude-dev-env" / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "account_broker.py").write_text(FAKE_BROKER_SOURCE, encoding="utf-8")
    (scripts / "fake_claude.py").write_text(FAKE_CLAUDE_SOURCE, encoding="utf-8")
    account_home = tmp_path / "account-home"
    account_home.mkdir()
    (account_home / "settings.json").write_text("{}", encoding="utf-8")
    runner_home = tmp_path / "runner-home"
    runner_home.mkdir()
    record_path = tmp_path / "fake-claude-record.json"
    for each_key, each_value in {
        "FAKE_ACCOUNT_HOME": str(account_home),
        "FAKE_ACCOUNT_NAME": ACCOUNT_NAME,
        "FAKE_SESSION": SESSION,
        "FAKE_RECORD_PATH": str(record_path),
        "FAKE_OUTSIDE_PATH": str(tmp_path / "outside.txt"),
        "CLAUDE_CONFIG_DIR": str(runner_home),
    }.items():
        monkeypatch.setenv(each_key, each_value)
    for each_key in (
        "FAKE_CLAUDE_MODE",
        "FAKE_BROKER_MODE",
        "FAKE_FINAL",
        "CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE",
    ):
        monkeypatch.delenv(each_key, raising=False)
    clock = FakeClock()
    seams = replace(
        live_daytoday_seams(
            scripts / "account_broker.py",
            grade.grade_trial,
            lambda root: SOURCE_COMMIT,
            clock.sleep,
        ),
        version_probe=lambda: CLI_VERSION_TEXT,
        clock=clock,
    )
    return FakeWorld(eval_root, checkout, account_home, record_path, clock, seams)


def _command(
    world: FakeWorld, *all_words: str, seams: DaytodaySeams | None = None
) -> int:
    chosen = seams or world.seams
    return run_suite_command(
        ["--suite", "claude-daytoday", "--ladder-step", "1", *all_words],
        world.eval_root,
        _refusing_factory,
        lambda: chosen,
    )


def _refusing_factory() -> SuiteSeams:
    raise AssertionError("a claude-daytoday command built the CLI suite seams")


def _preregister(world: FakeWorld) -> int:
    return _command(
        world, "--account-digest", ACCOUNT_DIGEST, "--write-preregistration"
    )


def _run_answer_task(world: FakeWorld) -> int:
    return _command(world, "--account-digest", ACCOUNT_DIGEST, "--task-id", ANSWER_TASK)


def _manifest_rows(root: Path) -> list[dict[str, object]]:
    return [
        json.loads(each)
        for each in (root / "trials.jsonl").read_text(encoding="utf-8").splitlines()
        if each
    ]


def _run_log_lines(root: Path) -> list[dict[str, object]]:
    log_path = root / "run_logs" / "claude-daytoday" / "baseline-s1.jsonl"
    return [
        json.loads(each) for each in log_path.read_text(encoding="utf-8").splitlines()
    ]


def _tree_snapshot(root: Path) -> dict[str, bytes]:
    return {
        each.relative_to(root).as_posix(): each.read_bytes()
        for each in sorted(root.rglob("*"))
        if each.is_file()
    }


def _local_run_log(world: FakeWorld) -> list[dict[str, object]]:
    (run_directory,) = (world.eval_root.parents[1] / "tmp").glob(
        "token-reduction-run-*"
    )
    return [
        json.loads(each)
        for each in (run_directory / "run-log.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]


def _pilot(world: FakeWorld, tmp_path: Path) -> tuple[int, list[dict[str, object]]]:
    pilot = tmp_path / "outside" / "pilot"
    exit_code = _command(world, "--task-id", ANSWER_TASK, "--pilot-out", str(pilot))
    return exit_code, [
        json.loads(each)
        for each in (pilot / "run_log.jsonl").read_text(encoding="utf-8").splitlines()
    ]


def should_print_the_plan_without_launching_or_writing(
    world: FakeWorld, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO", logger="run_trials.summary")
    before = _tree_snapshot(world.eval_root)
    all_elapsed_seconds = []
    for _ in range(3):
        started = time.monotonic()
        exit_code = _command(world, "--account-digest", ACCOUNT_DIGEST, "--dry-run")
        all_elapsed_seconds.append(time.monotonic() - started)
        assert exit_code == 0
    assert min(all_elapsed_seconds) < 2
    text = "\n".join(caplog.messages)
    assert (
        "model claude-sonnet-5-5, effort medium, family sonnet, 1 arms x 5 tasks x 5 trials"
        in text
    )
    assert '"--setting-sources", "user,project,local"' in text
    assert (
        "environment keys: CLAUDE_CODE_DISABLE_AUTO_MEMORY, CLAUDE_CODE_PROJECT_DIR_NAME, CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE"
        in text
    )
    all_tasks = json.loads(
        (EVAL_ROOT / "harness_suites" / "claude_daytoday_tasks.json").read_text(
            encoding="utf-8"
        )
    )["tasks"]
    (answer_prompt,) = [
        each["prompt"] for each in all_tasks if each["task_id"] == ANSWER_TASK
    ]
    assert f"prompt: {ANSWER_TASK} {len(answer_prompt)} chars" in text
    assert "digests: suite " in text and "agent files e3b0c44298fc" in text
    assert "user config digest: " in text and f"(account {ACCOUNT_DIGEST}" in text
    assert "plan: baseline-s1 find-incident-account t1 run" in text
    assert "missing; write it with" in text
    assert f"grader interpreter: {Path(sys.executable)} readable, " in text
    assert not world.record_path.exists()
    assert _tree_snapshot(world.eval_root) == before


def should_write_the_preregistration_after_two_equal_reads_a_minute_apart(
    world: FakeWorld,
) -> None:
    assert _preregister(world) == 0
    assert world.clock.all_sleeps == [60]
    (file_path,) = (world.eval_root / "preregistration" / "claude-daytoday").glob(
        "s1-*.json"
    )
    all_fields = json.loads(file_path.read_text(encoding="utf-8"))
    pinned = world.seams.pinned_user_config(ACCOUNT_DIGEST)
    assert pinned is not None and len(pinned) == 12
    assert {
        each_key: all_fields[each_key]
        for each_key in (
            "account_digest",
            "agent_files_sha256",
            "cli_version",
            "grader_digest",
            "harness",
            "ladder_step",
            "run_arms",
            "settings_delta_sha256",
            "suite_path",
            "tasks_path",
            "trials_per_task",
            "user_config_digest",
            "written_from_commit",
        )
    } == {
        "account_digest": ACCOUNT_DIGEST,
        "agent_files_sha256": "e3b0c44298fc",
        "cli_version": CLI_VERSION_TEXT,
        "grader_digest": "965dbd267294",
        "harness": "claude-daytoday",
        "ladder_step": 1,
        "run_arms": ["baseline"],
        "settings_delta_sha256": "e3b0c44298fc",
        "suite_path": "harness_suites/claude_daytoday.json",
        "tasks_path": "harness_suites/claude_daytoday_tasks.json",
        "trials_per_task": 5,
        "user_config_digest": pinned,
        "written_from_commit": SOURCE_COMMIT,
    }
    assert all_fields["decision_digest"] == "d7575f44e77a"
    assert all_fields["fixture_sha256"] == DAYTODAY_FIXTURE_TREE_SHA256
    assert len(all_fields["runner_digest"]) == 12


def should_refuse_the_preregistration_when_the_two_reads_differ(
    world: FakeWorld,
) -> None:
    all_reads = iter(["aaaaaaaaaaaa", "bbbbbbbbbbbb"])
    seams = replace(world.seams, pinned_user_config=lambda account: next(all_reads))
    assert (
        _command(
            world,
            "--account-digest",
            ACCOUNT_DIGEST,
            "--write-preregistration",
            seams=seams,
        )
        == 2
    )
    assert not (world.eval_root / "preregistration").exists()


def should_refuse_the_preregistration_when_the_reads_are_under_a_minute_apart(
    world: FakeWorld,
) -> None:
    seams = replace(world.seams, sleep=lambda seconds: None)
    assert (
        _command(
            world,
            "--account-digest",
            ACCOUNT_DIGEST,
            "--write-preregistration",
            seams=seams,
        )
        == 2
    )
    assert not (world.eval_root / "preregistration").exists()


def should_refuse_a_run_without_a_preregistration(world: FakeWorld) -> None:
    assert _run_answer_task(world) == 2
    assert _manifest_rows(world.eval_root) == []
    assert not world.record_path.exists()


def should_run_brokered_trials_and_commit_records_the_table_builder_loads(
    world: FakeWorld,
) -> None:
    assert _preregister(world) == 0
    assert _run_answer_task(world) == 0
    all_rows = _manifest_rows(world.eval_root)
    assert [each["trial_id"] for each in all_rows] == ["t1", "t2", "t3", "t4", "t5"]
    assert {
        (
            each["harness"],
            each["arm"],
            each["task_id"],
            each["outcome"],
            each["output_tokens_final"],
        )
        for each in all_rows
    } == {("claude-daytoday", "baseline-s1", ANSWER_TASK, "pass", False)}
    all_trials = load_trials(world.eval_root)
    require_arm_agreement(all_trials)
    all_records = load_records(world.eval_root, all_trials[0])
    assert len(all_records) == 4
    first_line = _run_log_lines(world.eval_root)[0]
    assert {
        each_key: first_line[each_key]
        for each_key in (
            "request_count",
            "cumulative_input_tokens",
            "main_thread_input_tokens",
            "subagent_input_tokens",
            "unlogged_input_tokens_by_model",
            "cache_write_tokens",
            "compaction_count",
            "generated_totals_agree",
            "account_digest",
            "cli_version",
            "terminal_subtype",
        )
    } == {
        "request_count": 3,
        "cumulative_input_tokens": 751527,
        "main_thread_input_tokens": 401010,
        "subagent_input_tokens": 350510,
        "unlogged_input_tokens_by_model": {STEP_MODEL: RESIDUAL_UNCACHED},
        "cache_write_tokens": 1500,
        "compaction_count": 2,
        "generated_totals_agree": True,
        "account_digest": ACCOUNT_DIGEST,
        "cli_version": CLI_VERSION_TEXT,
        "terminal_subtype": "success",
    }
    assert (
        first_line["session_digest"]
        == hashlib.sha256(SESSION.encode()).hexdigest()[:12]
    )
    record = json.loads(world.record_path.read_text(encoding="utf-8"))
    assert record["opt_in"] == '{"enabled": false}\n'
    assert "user,project,local" in record["argv"]
    committed_text = "".join(
        each.read_text(encoding="utf-8")
        for each in (world.eval_root / "run_logs").rglob("*.jsonl")
    ) + (world.eval_root / "trials.jsonl").read_text(encoding="utf-8")
    for each_private in (
        SESSION,
        ACCOUNT_NAME,
        str(world.account_home),
    ):
        assert each_private not in committed_text


def should_refuse_a_second_preregistration_once_trials_exist(world: FakeWorld) -> None:
    assert _preregister(world) == 0
    assert _run_answer_task(world) == 0
    assert _preregister(world) == 2


def should_refuse_a_run_whose_user_configuration_moved_after_the_preregistration(
    world: FakeWorld,
) -> None:
    assert _preregister(world) == 0
    (world.account_home / "settings.json").write_text(
        '{"model": "x"}', encoding="utf-8"
    )
    assert _run_answer_task(world) == 2
    assert _manifest_rows(world.eval_root) == []


def should_stop_with_exit_two_when_a_trial_changes_the_user_configuration(
    world: FakeWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _preregister(world) == 0
    monkeypatch.setenv("FAKE_CLAUDE_MODE", "drift")
    assert _run_answer_task(world) == 2
    assert _manifest_rows(world.eval_root) == []
    (stopped,) = [each for each in _local_run_log(world) if each["status"] == "failed"]
    assert stopped["failure"] == "launch-inputs-changed"


@pytest.mark.parametrize(
    ("mode", "failure"),
    [("model-mismatch", "served-model-mismatch"), ("no-result", "no-result-event")],
)
def should_block_a_trial_with_the_extractor_failure_code(
    world: FakeWorld,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    mode: str,
    failure: str,
) -> None:
    monkeypatch.setenv("FAKE_CLAUDE_MODE", mode)
    exit_code, all_lines = _pilot(world, tmp_path)
    assert exit_code == 1
    assert [(each["status"], each["failure"]) for each in all_lines] == [
        ("failed", failure)
    ]
    trial_folder = tmp_path / "outside" / "pilot" / "baseline-s1" / ANSWER_TASK / "t1"
    assert (trial_folder / "stream.jsonl").is_file()
    assert not (trial_folder / "grade.json").exists()


def should_stop_the_run_on_a_broker_refusal_that_names_a_runner_exit(
    world: FakeWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _preregister(world) == 0
    monkeypatch.setenv("FAKE_BROKER_MODE", "usage-limited")
    assert _run_answer_task(world) == 6
    assert len(_local_run_log(world)) == 1


def _set_timeout_seconds(world: FakeWorld, seconds: int) -> None:
    suite_path = world.eval_root / "harness_suites" / "claude_daytoday.json"
    document = json.loads(suite_path.read_text(encoding="utf-8"))
    document["timeout_seconds"] = seconds
    suite_path.write_text(json.dumps(document, indent=2), encoding="utf-8")


def should_block_a_trial_that_runs_past_the_wall_timeout(
    world: FakeWorld, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _set_timeout_seconds(world, 2)
    monkeypatch.setenv("FAKE_CLAUDE_MODE", "hang")
    exit_code, all_lines = _pilot(world, tmp_path)
    assert exit_code == 1
    (line,) = all_lines
    assert (line["status"], line["failure"], line["exit_code"]) == (
        "failed",
        "timeout",
        None,
    )
    assert "ran past 2 s" in str(line["detail"])
    assert float(str(line["wall_seconds"])) < 60
    trial_folder = tmp_path / "outside" / "pilot" / "baseline-s1" / ANSWER_TASK / "t1"
    assert not (trial_folder / "grade.json").exists()
    assert not (trial_folder / "records.jsonl").exists()


@pytest.mark.parametrize(
    ("mode", "detail", "is_main_found", "subagent_count"),
    [
        ("no-main-transcript", "no main transcript", False, 1),
        ("no-subagent-transcripts", "no subagent transcript", True, 0),
    ],
)
def should_commit_nothing_for_a_trial_that_left_a_transcript_out(
    world: FakeWorld,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    detail: str,
    is_main_found: bool,
    subagent_count: int,
) -> None:
    assert _preregister(world) == 0
    before = _tree_snapshot(world.eval_root)
    monkeypatch.setenv("FAKE_CLAUDE_MODE", mode)
    assert _run_answer_task(world) == 1
    assert _tree_snapshot(world.eval_root) == before
    assert _manifest_rows(world.eval_root) == []
    all_trial_lines = [
        each for each in _local_run_log(world) if each.get("kind") == "trial"
    ]
    assert len(all_trial_lines) == 5
    for each_line in all_trial_lines:
        assert (each_line["status"], each_line["failure"]) == (
            "failed",
            "transcript-incomplete",
        )
        assert detail in str(each_line["detail"])
        assert each_line["main_transcript_found"] is is_main_found
        assert each_line["subagent_transcript_count"] == subagent_count


def should_keep_a_trial_whose_stream_shows_no_subagent_request_and_left_none(
    world: FakeWorld, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FAKE_CLAUDE_MODE", "main-only")
    exit_code, all_lines = _pilot(world, tmp_path)
    assert exit_code == 0
    (line,) = all_lines
    assert (line["status"], line["outcome"]) == ("written", "pass")
    assert line["subagent_transcript_count"] == 0


def should_launch_again_after_a_waitable_broker_refusal(
    world: FakeWorld,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level("INFO", logger="run_trials.summary")
    monkeypatch.setenv("FAKE_BROKER_MODE", "wait-once")
    marker = tmp_path / "broker-wait-marker"
    monkeypatch.setenv("FAKE_BROKER_MARKER", str(marker))
    exit_code, all_lines = _pilot(world, tmp_path)
    assert exit_code == 0
    assert marker.read_text(encoding="utf-8") == "waited"
    (line,) = all_lines
    assert (line["status"], line["outcome"]) == ("written", "pass")
    assert world.clock.all_sleeps == [60]
    assert (
        f"baseline-s1 {ANSWER_TASK} t1: launch 1 refused: broker-wait-meter-unread;"
        " launching again in 60 s"
    ) in "\n".join(caplog.messages)
    assert json.loads(world.record_path.read_text(encoding="utf-8"))["prompt"]


@pytest.mark.parametrize(
    ("mode", "outcome"),
    [("write-scratch", "pass"), ("write-workspace", "pass"), ("write-outside", "fail")],
)
def should_allow_edits_in_the_workspace_and_scratch_folder_only(
    world: FakeWorld,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    mode: str,
    outcome: str,
) -> None:
    monkeypatch.setenv("FAKE_CLAUDE_MODE", mode)
    exit_code, all_lines = _pilot(world, tmp_path)
    assert exit_code == 0
    assert [each["outcome"] for each in all_lines] == [outcome]


def should_refuse_a_pilot_folder_inside_the_repository(world: FakeWorld) -> None:
    inside = world.eval_root.parent / "pilot"
    assert _command(world, "--task-id", ANSWER_TASK, "--pilot-out", str(inside)) == 2
    assert not inside.exists()
    assert not world.record_path.exists()


def should_run_a_pilot_that_writes_only_under_its_folder(
    world: FakeWorld, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pilot = tmp_path / "outside" / "pilot"
    before = _tree_snapshot(world.eval_root)
    assert (
        _command(
            world,
            "--task-id",
            ANSWER_TASK,
            "--pilot-out",
            str(pilot),
            "--pilot-trials",
            "2",
        )
        == 0
    )
    assert _tree_snapshot(world.eval_root) == before
    all_lines = [
        json.loads(each)
        for each in (pilot / "run_log.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [(each["status"], each["outcome"]) for each in all_lines] == [
        ("written", "pass")
    ] * 2
    trial_folder = pilot / "baseline-s1" / ANSWER_TASK / "t1"
    for each_name in ("stream.jsonl", "records.jsonl", "summary.json", "grade.json"):
        assert (trial_folder / each_name).is_file()
    assert (trial_folder / "transcripts" / "main.jsonl").is_file()
    assert (trial_folder / "transcripts" / "subagents" / "agent-a1.jsonl").is_file()
    assert daytoday_profile.main(["--pilot-dir", str(pilot)], sys.stdout) == 1
    printed = capsys.readouterr().out
    assert "arm baseline-s1: trials 2, passes 2, context/request 250,509" in printed
    assert "  task fix-adapter-refunds: absent" in printed
    assert "  task find-incident-account: absent" not in printed
    assert "tasks absent: fix-adapter-refunds fix-regional-reports" in printed
    assert (
        _command(
            world,
            "--task-id",
            ANSWER_TASK,
            "--pilot-out",
            str(pilot),
            "--pilot-trials",
            "2",
        )
        == 0
    )
    assert len((pilot / "run_log.jsonl").read_text(encoding="utf-8").splitlines()) == 4


def should_split_thread_input_and_count_compactions() -> None:
    stream_text = (
        json.dumps(
            {
                "type": "assistant",
                "parent_tool_use_id": None,
                "message": {
                    "id": "msg_a",
                    "model": STEP_MODEL,
                    "content": [],
                    "usage": {
                        "input_tokens": 1,
                        "cache_creation_input_tokens": 2,
                        "cache_read_input_tokens": 3,
                        "output_tokens": 4,
                    },
                },
            }
        )
        + "\n"
    )
    transcript_text = (
        json.dumps(
            {
                "type": "assistant",
                "isSidechain": True,
                "message": {
                    "id": "msg_b",
                    "model": SUBAGENT_MODEL,
                    "content": [],
                    "usage": {
                        "input_tokens": 10,
                        "cache_creation_input_tokens": 0,
                        "cache_read_input_tokens": 20,
                        "output_tokens": 1,
                    },
                },
            }
        )
        + "\n"
        + json.dumps({"type": "system", "subtype": "compact_boundary"})
        + "\n"
    )
    split = thread_input_tokens(stream_text, [transcript_text])
    assert (split.main_thread, split.subagent) == (6, 30)
    assert compaction_count([stream_text, transcript_text, transcript_text]) == 2


def should_refuse_pilot_flags_outside_a_daytoday_suite() -> None:
    with pytest.raises(SystemExit):
        parse_suite_arguments(
            ["--suite", "codex-cli", "--ladder-step", "1", "--pilot-out", "C:/x"]
        )
    with pytest.raises(SystemExit):
        parse_suite_arguments(
            ["--suite", "claude-daytoday", "--ladder-step", "1", "--pilot-trials", "2"]
        )


@contextlib.contextmanager
def _unreadable(file_path: Path) -> Iterator[None]:
    if os.name == "nt":
        subprocess.run(
            ["icacls", str(file_path), "/deny", "*S-1-1-0:(RD)"],
            check=True,
            capture_output=True,
        )
    else:
        file_path.chmod(0)
    try:
        try:
            file_path.read_bytes()
        except PermissionError:
            yield
        else:
            pytest.skip("this account reads a file whose read permission is denied")
    finally:
        if os.name == "nt":
            subprocess.run(
                ["icacls", str(file_path), "/remove:d", "*S-1-1-0"],
                check=True,
                capture_output=True,
            )
        else:
            file_path.chmod(0o644)


def _interpreter_like_tree(root: Path) -> GraderInterpreter:
    library = root / "Lib"
    site_packages = library / "site-packages"
    for each_relative, each_text in {
        "python.exe": "interpreter",
        "Lib/os.py": "import sys\n",
        "Lib/json/decoder.py": "import re\n",
        "Lib/site-packages/isympy.py": "import sympy\n",
        "DLLs/_socket.pyd": "binary",
    }.items():
        each_path = root / each_relative
        each_path.parent.mkdir(parents=True, exist_ok=True)
        each_path.write_text(each_text, encoding="utf-8")
    tree = InterpreterTree(
        all_tree_roots=(library, root / "DLLs"),
        all_file_directories=(root,),
        all_single_files=(root / "python.exe", root / "pyvenv.cfg"),
        all_skipped_directories=(site_packages,),
    )
    return GraderInterpreter(
        executable=root / "python.exe",
        tree=tree,
        all_site_directories=(site_packages,),
        library=LoadedLibrary(all_files=(), all_directories=()),
    )


def should_pass_the_grader_interpreter_check_on_this_interpreter() -> None:
    started = time.monotonic()
    entry_count = require_readable_grader_interpreter(live_grader_interpreter())
    elapsed_seconds = time.monotonic() - started
    assert entry_count > 100
    assert elapsed_seconds < 2


@pytest.mark.parametrize(
    "unreadable_relative",
    ["Lib/site-packages/isympy.py", "Lib/json/decoder.py", "DLLs/_socket.pyd"],
)
def should_refuse_an_interpreter_tree_holding_an_unreadable_file(
    tmp_path: Path, unreadable_relative: str
) -> None:
    interpreter = _interpreter_like_tree(tmp_path / "x64")
    assert require_readable_grader_interpreter(interpreter) == 6
    unreadable = tmp_path / "x64" / unreadable_relative
    with _unreadable(unreadable), pytest.raises(TrialRunFatal) as refusal:
        require_readable_grader_interpreter(interpreter)
    message = str(refusal.value)
    assert (
        f"grader interpreter {tmp_path / 'x64' / 'python.exe'}: {unreadable}:"
        in message
    )
    assert "unreadable while fingerprinting (Permission denied)" in message
    assert "Start run_trials.py with the full path of an interpreter" in message


@pytest.mark.parametrize(
    "all_words",
    [
        ("--dry-run",),
        ("--account-digest", ACCOUNT_DIGEST, "--write-preregistration"),
        ("--account-digest", ACCOUNT_DIGEST, "--task-id", ANSWER_TASK),
        ("--task-id", ANSWER_TASK, "--pilot-out", "<pilot>"),
    ],
    ids=["dry-run", "preregistration", "run", "pilot"],
)
def should_refuse_before_any_launch_when_the_grader_interpreter_is_unreadable(
    world: FakeWorld,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    all_words: tuple[str, ...],
) -> None:
    caplog.set_level("INFO", logger="run_trials.summary")
    interpreter = _interpreter_like_tree(tmp_path / "x64")
    unreadable = tmp_path / "x64" / "Lib" / "site-packages" / "isympy.py"
    seams = replace(world.seams, grader_interpreter=lambda: interpreter)
    pilot = tmp_path / "outside" / "pilot"
    resolved_words = [
        str(pilot) if each_word == "<pilot>" else each_word for each_word in all_words
    ]
    before = _tree_snapshot(world.eval_root)
    with _unreadable(unreadable):
        started = time.monotonic()
        exit_code = _command(world, *resolved_words, seams=seams)
        elapsed_seconds = time.monotonic() - started
    assert exit_code == 2
    assert elapsed_seconds < 2
    assert world.clock.all_sleeps == []
    assert not world.record_path.exists()
    assert not pilot.exists()
    assert _tree_snapshot(world.eval_root) == before
    text = "\n".join(caplog.messages)
    assert (
        f"refused: grader interpreter {tmp_path / 'x64' / 'python.exe'}: {unreadable}:"
        in text
    )


def should_build_daytoday_seams_from_the_live_factory(tmp_path: Path) -> None:
    broker_script = (
        tmp_path / "packages" / "claude-dev-env" / "scripts" / "account_broker.py"
    )
    seams = live_seams_factory(
        broker_script, answer_grader, lambda root: SOURCE_COMMIT, lambda seconds: None
    ).daytoday_seams()
    assert seams.checkout_path == tmp_path
    assert seams.grader is answer_grader


AUDIT_USER_SETTINGS: dict[str, object] = {
    "model": "claude-sonnet-5-5",
    "hooks": {
        "Stop": [
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": "python C:/placeholder/hooks/blocking/review_gate.py",
                    },
                    {
                        "type": "command",
                        "command": "python C:/placeholder/hooks/blocking/keep_gate.py",
                    },
                ]
            }
        ]
    },
}
AUDIT_DELTA: dict[str, object] = {
    "remove_hooks": [{"event": "Stop", "script": "blocking/review_gate.py"}],
    "remove_keys": [],
    "set_keys": {"claudeMdExcludes": ["**/placeholder-home/.claude/rules/**"]},
}
AUDIT_OVERLAY: dict[str, bytes] = {
    "CLAUDE.md": b"# Lean rules\n",
    "agents/dev-env-session.md": b"---\nname: dev-env-session\n---\nLean.\n",
}


def _audit_world(world: FakeWorld) -> None:
    suites = world.eval_root / "harness_suites"
    arm_folder = suites / "daytoday_arms" / "audit"
    arm_folder.mkdir(parents=True)
    (arm_folder / "settings_delta.json").write_text(
        json.dumps(AUDIT_DELTA), encoding="utf-8"
    )
    for each_name, each_bytes in AUDIT_OVERLAY.items():
        target = arm_folder / "overlay" / each_name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(each_bytes)
    suite_path = suites / "claude_daytoday.json"
    document = json.loads(suite_path.read_text(encoding="utf-8"))
    audit = dict(document["arms"][0])
    audit.update(
        {
            "arm": "audit",
            "hypothesis": "user-config-gating",
            "setting_sources": "project,local",
            "settings_from_user_delta": "audit/settings_delta.json",
            "overlay_files": "audit/overlay",
        }
    )
    document["arms"].append(audit)
    suite_path.write_text(json.dumps(document, indent=2), encoding="utf-8")
    (world.account_home / "settings.json").write_text(
        json.dumps(AUDIT_USER_SETTINGS), encoding="utf-8"
    )


def _audit_pilot(
    world: FakeWorld, pilot: Path, seams: DaytodaySeams | None = None
) -> tuple[int, list[dict[str, object]]]:
    exit_code = _command(
        world,
        "--arm",
        "audit",
        "--account-digest",
        ACCOUNT_DIGEST,
        "--task-id",
        ANSWER_TASK,
        "--pilot-out",
        str(pilot),
        "--pilot-trials",
        "1",
        seams=seams,
    )
    return exit_code, [
        json.loads(each)
        for each in (pilot / "run_log.jsonl").read_text(encoding="utf-8").splitlines()
    ]


def should_leave_the_audit_overlay_out_of_the_workspace_checks(
    world: FakeWorld, tmp_path: Path
) -> None:
    _audit_world(world)
    exit_code, all_lines = _audit_pilot(world, tmp_path / "outside" / "pilot")
    assert exit_code == 0
    (line,) = all_lines
    assert (line["status"], line["outcome"]) == ("written", "pass")
    assert line["changed_outside_production"] == []
    assert line["out_of_scope_inside_workspace"] == []
    all_argv = json.loads(world.record_path.read_text(encoding="utf-8"))["argv"]
    assert all_argv[all_argv.index("--setting-sources") + 1] == "project,local"

    def launch_without_paths(request: DaytodayLaunchRequest) -> DaytodayLaunch:
        return replace(launch_daytoday_trial(request), all_workspace_paths=())

    control_seams = replace(world.seams, launcher=launch_without_paths)
    exit_code, all_lines = _audit_pilot(
        world, tmp_path / "outside" / "control", control_seams
    )
    assert exit_code == 0
    assert all_lines[0]["changed_outside_production"] == [
        ".claude/CLAUDE.md",
        ".claude/agents/dev-env-session.md",
    ]


def should_stop_an_audit_pilot_with_exit_two_when_the_delta_no_longer_applies(
    world: FakeWorld, tmp_path: Path
) -> None:
    _audit_world(world)
    (world.account_home / "settings.json").write_text(
        json.dumps({"model": "claude-sonnet-5-5"}), encoding="utf-8"
    )
    exit_code, all_lines = _audit_pilot(world, tmp_path / "outside" / "pilot")
    assert exit_code == 2
    (line,) = all_lines
    assert (line["status"], line["failure"]) == ("failed", "launch-inputs-changed")
    assert "Stop blocking/review_gate.py" in str(line["detail"])
    assert not world.record_path.exists()


def should_pin_the_settings_delta_and_overlay_digests_in_the_preregistration(
    world: FakeWorld,
) -> None:
    _audit_world(world)
    suite = load_daytoday_suite(
        world.eval_root / "harness_suites" / "claude_daytoday.json",
        1,
        world.eval_root / "harness_suites" / "daytoday_agents",
        world.eval_root / "harness_suites" / "daytoday_arms",
    )
    assert suite.settings_delta_sha256 != "e3b0c44298fc"
    assert suite.agent_files_sha256 != "e3b0c44298fc"
    assert _preregister(world) == 0
    (file_path,) = (world.eval_root / "preregistration" / "claude-daytoday").glob(
        "s1-*.json"
    )
    all_fields = json.loads(file_path.read_text(encoding="utf-8"))
    assert all_fields["settings_delta_sha256"] == suite.settings_delta_sha256
    assert all_fields["agent_files_sha256"] == suite.agent_files_sha256
    assert all_fields["run_arms"] == ["audit", "baseline"]


def should_refuse_a_preregistration_whose_settings_delta_does_not_apply(
    world: FakeWorld,
) -> None:
    _audit_world(world)
    (world.account_home / "settings.json").write_text("{}", encoding="utf-8")
    assert _preregister(world) == 2
    assert not (world.eval_root / "preregistration").exists()


def should_print_each_arm_sources_hook_counts_and_overlay_in_a_dry_run(
    world: FakeWorld, caplog: pytest.LogCaptureFixture
) -> None:
    _audit_world(world)
    caplog.set_level("INFO", logger="run_trials.summary")
    assert _command(world, "--account-digest", ACCOUNT_DIGEST, "--dry-run") == 0
    text = "\n".join(caplog.messages)
    assert "setting sources: user,project,local" in text
    assert "setting sources: project,local" in text
    assert (
        "settings: account home settings.json with audit/settings_delta.json:"
        " 1 hook registrations removed, 1 kept"
    ) in text
    assert (
        "overlay files: audit/overlay -> .claude/ CLAUDE.md, agents/dev-env-session.md"
        in text
    )
    assert "overlay files: none" in text
    assert "settings deltas " in text
