"""Drive run_trials.py --supersede-stale: stale records of the run's arms removed, then collected again, resumably."""

from __future__ import annotations

import json
import logging
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pytest
import run_trials
from token_table_support.aggregate import build_rows
from token_table_support.records import load_trials
from trial_support import supersede
from trial_support.config.constants import EVAL_ROOT
from trial_support.dry_run import dry_run_arms
from trial_support.launcher import Launcher, LaunchOutcome, LaunchRequest
from trial_support.meter_preflight import BrokerExit, MeterPreflight
from trial_support.preregistration import PreregistrationTerms, write_preregistration
from trial_support.provenance import grader_digest
from trial_support.run_inputs import read_arms
from trial_support.tests.scripted_streams import (
    ScriptedLauncher,
    account_digest_of,
    agreeing_stream,
    answer_grader,
    build_eval_root,
    copy_arms_outside_the_ladder,
    two_request_events,
)

SEED = 20261205
PINNED_ACCOUNT = "pinned-account"
PINNED_DIGEST = account_digest_of(PINNED_ACCOUNT)
OLD_ACCOUNT = "old-account"
PAIR = ["baseline", "no-mcp-servers"]
M2_ARMS = ["baseline", "reduced-tool-schema", "no-mcp-servers", "reduced-tools-no-mcp"]
BASELINE_LOG = "run_logs/claude-code/baseline.jsonl"
DRY_RUN_SECONDS_LIMIT = 2.0
NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


@dataclass
class InterruptingLauncher:
    """Launch through ``inner`` and raise ``KeyboardInterrupt`` on call number ``interrupt_at``, as a kill would."""

    inner: ScriptedLauncher
    interrupt_at: int
    call_count: int = 0
    all_requests: list[LaunchRequest] = field(default_factory=list)

    def __call__(self, request: LaunchRequest) -> LaunchOutcome:
        self.call_count += 1
        if self.call_count == self.interrupt_at:
            raise KeyboardInterrupt
        self.all_requests.append(request)
        return self.inner(request)


def _launcher(account: str = PINNED_ACCOUNT) -> ScriptedLauncher:
    return ScriptedLauncher(
        [agreeing_stream(two_request_events())], broker_account=account
    )


def _run(
    root: Path,
    launcher: Launcher,
    all_arm_names: list[str],
    account_digest: str | None = PINNED_DIGEST,
    is_superseding: bool = True,
    trial_count: int = 2,
) -> int:
    run_directory = root.parent / f"{root.name}-run"
    run_directory.mkdir(exist_ok=True)
    return run_trials.run_arms(
        eval_root=root,
        all_arm_names=all_arm_names,
        trial_count=trial_count,
        task_id=None,
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=SEED,
        lock_directory=run_directory,
        account_digest=account_digest,
        is_superseding=is_superseding,
    )


def _preregister(root: Path, all_arm_names: list[str], trial_count: int = 2) -> None:
    write_preregistration(
        root,
        read_arms(root, all_arm_names),
        PreregistrationTerms(trial_count, SEED, PINNED_DIGEST),
    )


def _records_snapshot(root: Path) -> dict[str, bytes]:
    return {
        each.relative_to(root).as_posix(): each.read_bytes()
        for each in sorted(root.rglob("*"))
        if each.is_file()
        and each.relative_to(root).parts[0]
        in {"trials.jsonl", "usage_records", "run_logs"}
    }


def _tree_snapshot(root: Path) -> dict[str, bytes]:
    return {
        each.relative_to(root).as_posix(): each.read_bytes()
        for each in sorted(root.rglob("*"))
        if each.is_file()
    }


def _lines(root: Path, relative_path: str) -> list[dict[str, object]]:
    return [
        json.loads(each)
        for each in (root / relative_path).read_bytes().decode("utf-8").splitlines()
    ]


def _keys(root: Path, arm_name: str) -> list[tuple[str, str]]:
    return sorted(
        (str(each["task_id"]), str(each["trial_id"]))
        for each in _lines(root, "trials.jsonl")
        if each["arm"] == arm_name
    )


def _edited_line(all_fields: dict[str, object], all_edits: dict[str, object | None]) -> dict[str, object]:
    all_kept = {each_key: each_field for each_key, each_field in all_fields.items() if all_edits.get(each_key, "") is not None}
    return {**all_kept, **{each_key: each_field for each_key, each_field in all_edits.items() if each_field is not None}}


def _rewrite_provenance(root: Path, edits: dict[tuple[str, str], dict[str, object | None]]) -> None:
    all_lines = [
        json.dumps(_edited_line(each, edits.get((str(each["task_id"]), str(each["trial_id"])), {})), ensure_ascii=True) + "\n"
        for each in _lines(root, BASELINE_LOG)
    ]
    (root / BASELINE_LOG).write_bytes("".join(all_lines).encode("utf-8"))


def _assert_line_feed_only(root: Path) -> None:
    for each_name, each_bytes in _tree_snapshot(root).items():
        if each_name.startswith(
            ("trials.jsonl", "usage_records/", "run_logs/", "preregistration/")
        ):
            assert b"\r" not in each_bytes, each_name


@pytest.fixture
def eval_root(tmp_path: Path) -> Path:
    root = tmp_path / "eval"
    root.mkdir()
    build_eval_root(root, task_count=2)
    copy_arms_outside_the_ladder(EVAL_ROOT / "arms.json", root)
    return root


@pytest.fixture
def stale_root(eval_root: Path) -> Path:
    assert (
        _run(
            eval_root,
            _launcher(OLD_ACCOUNT),
            ["baseline"],
            account_digest=None,
            is_superseding=False,
        )
        == 0
    )
    assert len(_keys(eval_root, "baseline")) == 4
    _preregister(eval_root, PAIR)
    return eval_root


def test_supersede_removes_every_stale_record_then_collects_every_arm(
    stale_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    launcher = _launcher()
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert _run(stale_root, launcher, PAIR) == 0
    assert len(launcher.all_requests) == 8
    assert sum("supersede: removed baseline" in each for each in caplog.messages) == 4
    for each_arm in PAIR:
        assert _keys(stale_root, each_arm) == [
            ("task-1", "t1"),
            ("task-1", "t2"),
            ("task-2", "t1"),
            ("task-2", "t2"),
        ]
    all_baseline_lines = _lines(stale_root, BASELINE_LOG)
    assert len(all_baseline_lines) == 4
    assert {each["account_digest"] for each in all_baseline_lines} == {PINNED_DIGEST}
    assert {each["grader_digest"] for each in all_baseline_lines} == {grader_digest()}
    assert build_rows(stale_root, load_trials(stale_root))
    _assert_line_feed_only(stale_root)


def test_supersede_keeps_records_whose_digests_match_and_removes_only_the_stale_ones(
    eval_root: Path,
) -> None:
    _preregister(eval_root, PAIR)
    assert _run(eval_root, _launcher(), PAIR) == 0
    _rewrite_provenance(
        eval_root,
        {
            ("task-1", "t1"): {"grader_digest": None},
            ("task-2", "t2"): {"grader_digest": "000000000000"},
        },
    )
    before = _records_snapshot(eval_root)
    launcher = _launcher()
    assert _run(eval_root, launcher, PAIR) == 0
    all_baseline_launches = [
        each.stream_path.name
        for each in launcher.all_requests
        if not each.mcp_config_path
    ]
    assert sorted(all_baseline_launches) == [
        "baseline+task-1+t1.stream.jsonl",
        "baseline+task-2+t2.stream.jsonl",
    ]
    after = _records_snapshot(eval_root)
    for each_kept in (
        "usage_records/claude-code/baseline/task-1/t2.jsonl",
        "usage_records/claude-code/baseline/task-2/t1.jsonl",
    ):
        assert after[each_kept] == before[each_kept]
    kept_lines = [
        each
        for each in _lines(eval_root, BASELINE_LOG)
        if (each["task_id"], each["trial_id"]) == ("task-1", "t2")
    ]
    assert (
        json.dumps(kept_lines[0], ensure_ascii=True).encode("utf-8")
        in before[BASELINE_LOG]
    )


def test_a_record_of_another_arm_digest_is_stale(eval_root: Path) -> None:
    _preregister(eval_root, ["baseline"])
    assert _run(eval_root, _launcher(), ["baseline"]) == 0
    _rewrite_provenance(eval_root, {("task-2", "t1"): {"arm_digest": "000000000000"}})
    launcher = _launcher()
    assert _run(eval_root, launcher, ["baseline"]) == 0
    assert [each.stream_path.name for each in launcher.all_requests] == [
        "baseline+task-2+t1.stream.jsonl"
    ]


def test_second_supersede_run_removes_nothing_it_wrote_and_launches_nothing(
    stale_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    assert _run(stale_root, _launcher(), PAIR) == 0
    before = _records_snapshot(stale_root)
    again = _launcher()
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert _run(stale_root, again, PAIR) == 0
    assert again.all_requests == []
    assert not any("supersede: removed" in each for each in caplog.messages)
    assert _records_snapshot(stale_root) == before


def test_kill_between_the_removal_and_the_first_launch_resumes_without_removing_again(
    stale_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    killed = InterruptingLauncher(_launcher(), interrupt_at=1)
    with pytest.raises(KeyboardInterrupt):
        _run(stale_root, killed, PAIR)
    assert _keys(stale_root, "baseline") == []
    assert not (
        stale_root / "usage_records" / "claude-code" / "baseline"
    ).exists() or not any(
        (stale_root / "usage_records" / "claude-code" / "baseline").rglob("*.jsonl")
    )
    resumed = _launcher()
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert _run(stale_root, resumed, PAIR) == 0
    assert not any("supersede: removed" in each for each in caplog.messages)
    assert len(resumed.all_requests) == 8
    _assert_line_feed_only(stale_root)


def test_kill_between_two_trials_keeps_the_first_and_runs_only_what_is_missing(
    stale_root: Path,
) -> None:
    killed = InterruptingLauncher(_launcher(), interrupt_at=2)
    with pytest.raises(KeyboardInterrupt):
        _run(stale_root, killed, PAIR)
    (first_request,) = killed.all_requests
    written = _records_snapshot(stale_root)
    first_arm, first_task, first_trial = first_request.stream_path.name.split(".")[
        0
    ].split("+")
    first_records = (
        f"usage_records/claude-code/{first_arm}/{first_task}/{first_trial}.jsonl"
    )
    assert first_records in written
    resumed = _launcher()
    assert _run(stale_root, resumed, PAIR) == 0
    assert len(resumed.all_requests) == 7
    assert first_request.stream_path.name not in {
        each.stream_path.name for each in resumed.all_requests
    }
    assert _records_snapshot(stale_root)[first_records] == written[first_records]


def test_failure_between_the_manifest_and_the_run_log_replace_is_finished_by_the_next_run(
    stale_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_replace = supersede.replace_file

    def refuse_run_log(file_path: Path, file_bytes: bytes) -> None:
        if file_path.parent.name == "claude-code":
            raise OSError(28, "No space left on device", str(file_path))
        real_replace(file_path, file_bytes)

    monkeypatch.setattr(supersede, "replace_file", refuse_run_log)
    failing = _launcher()
    assert _run(stale_root, failing, PAIR) == 3
    assert failing.all_requests == []
    assert _keys(stale_root, "baseline") == []
    assert len(_lines(stale_root, BASELINE_LOG)) == 4
    monkeypatch.setattr(supersede, "replace_file", real_replace)
    resumed = _launcher()
    assert _run(stale_root, resumed, PAIR) == 0
    assert len(resumed.all_requests) == 8
    assert {each["account_digest"] for each in _lines(stale_root, BASELINE_LOG)} == {
        PINNED_DIGEST
    }
    assert len(_lines(stale_root, BASELINE_LOG)) == 4


def test_supersede_without_a_pinned_account_is_refused_and_changes_nothing(
    stale_root: Path,
) -> None:
    before = _tree_snapshot(stale_root)
    launcher = _launcher()
    assert _run(stale_root, launcher, PAIR, account_digest=None) == 2
    assert launcher.all_requests == []
    assert _tree_snapshot(stale_root) == before


def test_supersede_without_a_preregistration_is_refused_and_changes_nothing(
    eval_root: Path,
) -> None:
    assert (
        _run(
            eval_root,
            _launcher(OLD_ACCOUNT),
            ["baseline"],
            account_digest=None,
            is_superseding=False,
        )
        == 0
    )
    before = _tree_snapshot(eval_root)
    launcher = _launcher()
    assert _run(eval_root, launcher, PAIR) == 2
    assert launcher.all_requests == []
    assert _tree_snapshot(eval_root) == before


def test_a_meter_preflight_refusal_removes_no_stale_record(stale_root: Path) -> None:
    def refusing_broker(all_argv: list[str]) -> BrokerExit:
        report_path = Path(all_argv[all_argv.index("--report") + 1])
        report_path.write_text(
            json.dumps(
                {
                    "final_decision": {
                        "action": "wait",
                        "wait_cause": "no_room",
                        "meter_unread_details": [],
                    }
                }
            ),
            encoding="utf-8",
        )
        return BrokerExit(3, "")

    run_directory = stale_root.parent / "meter-run"
    run_directory.mkdir()
    before = _tree_snapshot(stale_root)
    launcher = _launcher()
    exit_code = run_trials.run_arms(
        eval_root=stale_root,
        all_arm_names=PAIR,
        trial_count=2,
        task_id=None,
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=SEED,
        lock_directory=run_directory,
        account_digest=PINNED_DIGEST,
        meter_preflight=MeterPreflight(
            refusing_broker, lambda seconds: None, lambda: NOW
        ),
        is_superseding=True,
    )
    assert exit_code == 6
    assert launcher.all_requests == []
    assert _tree_snapshot(stale_root) == before


@pytest.mark.parametrize(
    "all_words",
    [
        ["--supersede-stale"],
        ["--supersede-stale", "--direct"],
        [
            "--supersede-stale",
            "--account-digest",
            PINNED_DIGEST,
            "--recollect",
            "task-1:t1",
        ],
        ["--supersede-stale", "--account-digest", PINNED_DIGEST, "--task-id", "task-1"],
    ],
)
def test_command_line_refuses_an_unusable_supersede(
    monkeypatch: pytest.MonkeyPatch, all_words: list[str]
) -> None:
    monkeypatch.setattr(
        sys, "argv", ["run_trials.py", "--arm", "baseline", "--trials", "1", *all_words]
    )
    with pytest.raises(SystemExit) as stopped:
        run_trials.main()
    assert stopped.value.code == 2


@pytest.fixture(scope="module")
def m2_shaped_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("m2") / "eval"
    root.mkdir()
    build_eval_root(root, task_count=7)
    copy_arms_outside_the_ladder(EVAL_ROOT / "arms.json", root)
    assert (
        _run(
            root,
            _launcher(OLD_ACCOUNT),
            ["baseline"],
            account_digest=None,
            is_superseding=False,
            trial_count=5,
        )
        == 0
    )
    _preregister(root, M2_ARMS, trial_count=5)
    return root


def test_m2_shaped_dry_run_lists_35_stale_records_and_140_trials_writes_nothing_and_takes_under_2_seconds(
    m2_shaped_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    before = _tree_snapshot(m2_shaped_root.parent)
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        started = time.perf_counter()
        exit_code = dry_run_arms(
            m2_shaped_root,
            M2_ARMS,
            5,
            None,
            False,
            lambda: "/opt/bin/claude",
            SEED,
            PINNED_DIGEST,
            is_superseding=True,
        )
        elapsed = time.perf_counter() - started
    assert exit_code == 0
    assert elapsed < DRY_RUN_SECONDS_LIMIT, elapsed
    assert (
        sum(each.startswith("supersede: remove baseline ") for each in caplog.messages)
        == 35
    )
    all_plans = [each for each in caplog.messages if each.startswith("plan: ")]
    assert len(all_plans) == 140 and all(each.endswith(" run") for each in all_plans)
    assert (
        "supersede: 35 stale records to remove; 140 trials to run, 0 to skip, 0 blocked"
        in caplog.messages
    )
    assert any(
        each.startswith(
            "dry run: arm baseline of claude-code, model claude-fable-5-2, effort high, family fable"
        )
        for each in caplog.messages
    )
    assert _tree_snapshot(m2_shaped_root.parent) == before


def test_runner_code_changed_during_the_meter_wait_removes_no_record(stale_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def served_broker(all_argv: list[str]) -> BrokerExit:
        report_path = Path(all_argv[all_argv.index("--report") + 1])
        report_path.write_text(
            json.dumps({"events": [{"type": "attempt", "account": PINNED_ACCOUNT, "status": "served", "exit_code": 0}]}),
            encoding="utf-8",
        )
        return BrokerExit(0, "")

    all_digests = iter(["a" * 12])
    monkeypatch.setattr(run_trials, "runner_digest", lambda: next(all_digests, "b" * 12))
    run_directory = stale_root.parent / "changed-code-run"
    run_directory.mkdir()
    before = _tree_snapshot(stale_root)
    launcher = _launcher()
    exit_code = run_trials.run_arms(
        eval_root=stale_root,
        all_arm_names=PAIR,
        trial_count=2,
        task_id=None,
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=SEED,
        lock_directory=run_directory,
        account_digest=PINNED_DIGEST,
        meter_preflight=MeterPreflight(served_broker, lambda seconds: None, lambda: NOW),
        is_superseding=True,
    )
    assert exit_code == 2
    assert launcher.all_requests == []
    assert _tree_snapshot(stale_root) == before


def test_a_line_from_before_source_commit_and_runner_digest_survives_a_pinned_resume(eval_root: Path) -> None:
    _preregister(eval_root, PAIR)
    assert _run(eval_root, _launcher(), PAIR) == 0
    _rewrite_provenance(
        eval_root,
        {
            (each_task, each_trial): {"source_commit": None, "runner_digest": None}
            for each_task in ("task-1", "task-2")
            for each_trial in ("t1", "t2")
        },
    )
    all_older_lines = _lines(eval_root, BASELINE_LOG)
    assert all("runner_digest" not in each and "source_commit" not in each for each in all_older_lines)
    assert {each["grader_digest"] for each in all_older_lines} == {grader_digest()}
    before = _records_snapshot(eval_root)
    for each_is_superseding in (True, False):
        launcher = _launcher()
        assert _run(eval_root, launcher, PAIR, is_superseding=each_is_superseding) == 0
        assert launcher.all_requests == []
        assert _records_snapshot(eval_root) == before
