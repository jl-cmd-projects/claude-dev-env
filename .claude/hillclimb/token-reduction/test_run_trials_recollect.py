"""Drive run_trials.py --recollect: one committed trial removed and collected again through the normal path."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

import run_trials
from token_table_support.aggregate import build_rows
from token_table_support.records import load_trials
from trial_support import manifest
from trial_support.config.constants import ACCOUNT_MISMATCH_EXIT_CODE
from trial_support.definitions import Arm, TrialItemBlocked
from trial_support.provenance import require_expected_account
from trial_support.launcher import LaunchRequest, launch_argv
from trial_support.recollect import remove_trial
from trial_support.tests.scripted_streams import (
    BASELINE_MODEL,
    ScriptedLauncher,
    account_digest_of,
    agreeing_stream,
    answer_grader,
    assistant_event,
    build_eval_root,
    two_request_events,
)

ARM = Arm("claude-code", "baseline", BASELINE_MODEL, "high", (), "", None, 60)
PROVENANCE_PATH = "run_logs/claude-code/baseline.jsonl"


def _run(
    root: Path,
    launcher: ScriptedLauncher,
    recollect_trial_id: str | None = None,
    task_id: str | None = None,
    account_digest: str | None = None,
) -> int:
    run_directory = root.parent / f"{root.name}-run"
    run_directory.mkdir(exist_ok=True)
    return run_trials.run_arms(
        eval_root=root,
        all_arm_names=["baseline"],
        trial_count=2,
        task_id=task_id,
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=20261205,
        lock_directory=run_directory,
        recollect_trial_id=recollect_trial_id,
        account_digest=account_digest,
    )


def _rows(root: Path) -> list[dict[str, object]]:
    return [
        json.loads(each)
        for each in (root / "trials.jsonl").read_bytes().decode("utf-8").splitlines()
    ]


def _provenance(root: Path) -> list[dict[str, object]]:
    return [
        json.loads(each)
        for each in (root / PROVENANCE_PATH).read_bytes().decode("utf-8").splitlines()
    ]


def _snapshot(root: Path) -> dict[str, bytes]:
    return {
        each.relative_to(root).as_posix(): each.read_bytes()
        for each in sorted(root.rglob("*"))
        if each.is_file()
        and each.relative_to(root).parts[0]
        in {"trials.jsonl", "usage_records", "run_logs"}
    }


@pytest.fixture
def collected_root(tmp_path: Path) -> Path:
    root = tmp_path / "eval"
    root.mkdir()
    build_eval_root(root, task_count=2)
    launcher = ScriptedLauncher(
        [agreeing_stream(two_request_events())], broker_account="first-account"
    )
    assert _run(root, launcher) == 0
    assert len(_rows(root)) == 4
    return root


def test_recollect_replaces_one_trial_through_the_normal_commit(
    collected_root: Path,
) -> None:
    before = _snapshot(collected_root)
    other_events = [assistant_event("msg_z", BASELINE_MODEL, (7, 300, 0, 9))]
    launcher = ScriptedLauncher(
        [agreeing_stream(other_events)], broker_account="first-account"
    )
    assert (
        _run(collected_root, launcher, recollect_trial_id="t2", task_id="task-1") == 0
    )
    assert [each.prompt for each in launcher.all_requests] == ["Find the retry budget."]
    assert (
        launcher.all_requests[0].stream_path.name == "baseline+task-1+t2.stream.jsonl"
    )
    all_rows = _rows(collected_root)
    assert len(all_rows) == 4
    assert [(each["task_id"], each["trial_id"]) for each in all_rows].count(
        ("task-1", "t2")
    ) == 1
    after = _snapshot(collected_root)
    changed_records = "usage_records/claude-code/baseline/task-1/t2.jsonl"
    assert (
        b"msg_z" in after[changed_records]
        and after[changed_records] != before[changed_records]
    )
    all_changed = {each for each in after if after[each] != before.get(each)}
    assert all_changed - {"trials.jsonl"} == {changed_records, PROVENANCE_PATH}
    all_rows_before = [json.loads(each) for each in before["trials.jsonl"].decode("utf-8").splitlines()]
    assert sorted(all_rows, key=json.dumps) == sorted(all_rows_before, key=json.dumps)
    all_digests = {
        (each["task_id"], each["trial_id"]): each["account_digest"]
        for each in _provenance(collected_root)
    }
    assert len(_provenance(collected_root)) == 4
    assert all_digests[("task-1", "t2")] == account_digest_of("first-account")
    assert all_digests[("task-2", "t2")] == account_digest_of("first-account")
    assert build_rows(collected_root, load_trials(collected_root))


@pytest.mark.parametrize(
    ("task_id", "trial_id"),
    [("task-1", "t3"), ("task-1", "x1"), ("task-9", "t1")],
)
def test_recollect_outside_the_plan_is_refused_and_removes_nothing(
    collected_root: Path, task_id: str, trial_id: str
) -> None:
    before = _snapshot(collected_root)
    launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
    assert (
        _run(collected_root, launcher, recollect_trial_id=trial_id, task_id=task_id)
        == 2
    )
    assert launcher.all_requests == []
    assert _snapshot(collected_root) == before


def test_recollect_of_a_trial_with_no_row_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "eval"
    root.mkdir()
    build_eval_root(root)
    launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
    assert _run(root, launcher, recollect_trial_id="t1", task_id="task-1") == 2
    assert launcher.all_requests == []
    assert (root / "trials.jsonl").read_bytes() == b""


def test_failed_recollect_leaves_the_trial_missing_and_a_plain_run_collects_it(
    collected_root: Path,
) -> None:
    failing = ScriptedLauncher([agreeing_stream(two_request_events())], exit_code=1)
    assert _run(collected_root, failing, recollect_trial_id="t1", task_id="task-2") == 1
    assert ("task-2", "t1") not in {
        (each["task_id"], each["trial_id"]) for each in _rows(collected_root)
    }
    assert ("task-2", "t1") not in {
        (each["task_id"], each["trial_id"]) for each in _provenance(collected_root)
    }
    assert not (
        collected_root / "usage_records/claude-code/baseline/task-2/t1.jsonl"
    ).exists()
    working = ScriptedLauncher([agreeing_stream(two_request_events())], broker_account="first-account")
    assert _run(collected_root, working) == 0
    assert len(working.all_requests) == 1
    assert len(_rows(collected_root)) == 4


def test_failed_manifest_replace_keeps_the_prior_bytes_and_leaves_no_temporary_file(
    collected_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = _snapshot(collected_root)
    all_entries_before = sorted(each.name for each in collected_root.iterdir())

    def fail_replace(source: object, target: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(manifest.os, "replace", fail_replace)
    with pytest.raises(OSError, match="No space left on device"):
        remove_trial(collected_root, ARM, "task-1", "t1")
    assert _snapshot(collected_root) == before
    assert sorted(each.name for each in collected_root.iterdir()) == all_entries_before


def test_recollect_rewrites_the_manifest_and_run_log_with_line_feeds_only(collected_root: Path) -> None:
    all_changed = remove_trial(collected_root, ARM, "task-1", "t1")
    assert all_changed == [
        "trials.jsonl",
        "usage_records/claude-code/baseline/task-1/t1.jsonl",
        PROVENANCE_PATH,
    ]
    for each_relative in ("trials.jsonl", PROVENANCE_PATH):
        each_bytes = (collected_root / each_relative).read_bytes()
        assert b"\r" not in each_bytes and each_bytes.endswith(b"\n")
    assert len(_rows(collected_root)) == 3 and len(_provenance(collected_root)) == 3


@pytest.mark.parametrize("crlf_file", ["trials.jsonl", PROVENANCE_PATH])
def test_recollect_refuses_a_crlf_file_before_changing_anything(collected_root: Path, crlf_file: str) -> None:
    target_path = collected_root / crlf_file
    target_path.write_bytes(target_path.read_bytes().replace(b"\n", b"\r\n"))
    before = _snapshot(collected_root)
    launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
    assert _run(collected_root, launcher, recollect_trial_id="t1", task_id="task-1") == 2
    assert launcher.all_requests == []
    assert _snapshot(collected_root) == before


@pytest.mark.parametrize(
    "all_words",
    [
        ["--arm", "baseline", "--trials", "2", "--recollect", "task-1"],
        ["--arm", "baseline", "--trials", "2", "--recollect", ":t1"],
        ["--arm", "baseline", "--trials", "2", "--recollect", "task-1:t1", "--dry-run"],
        [
            "--arm",
            "baseline",
            "--arm",
            "no-mcp-servers",
            "--interleave",
            "--trials",
            "2",
            "--recollect",
            "task-1:t1",
        ],
        [
            "--arm",
            "baseline",
            "--trials",
            "2",
            "--recollect",
            "task-1:t1",
            "--task-id",
            "task-2",
        ],
    ],
)
def test_command_line_refuses_an_unusable_recollect(
    monkeypatch: pytest.MonkeyPatch, all_words: list[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["run_trials.py", *all_words])
    with pytest.raises(SystemExit) as stopped:
        run_trials.main()
    assert stopped.value.code == 2


def test_recollect_on_another_account_is_discarded_with_its_own_exit_and_stays_missing(collected_root: Path) -> None:
    other_account = ScriptedLauncher([agreeing_stream(two_request_events())], broker_account="second-account")
    assert _run(collected_root, other_account, recollect_trial_id="t1", task_id="task-1") == ACCOUNT_MISMATCH_EXIT_CODE
    assert ("task-1", "t1") not in {(each["task_id"], each["trial_id"]) for each in _rows(collected_root)}
    assert not (collected_root / "usage_records/claude-code/baseline/task-1/t1.jsonl").exists()
    assert {each["account_digest"] for each in _provenance(collected_root)} == {account_digest_of("first-account")}
    same_account = ScriptedLauncher([agreeing_stream(two_request_events())], broker_account="first-account")
    assert _run(collected_root, same_account) == 0
    assert len(_rows(collected_root)) == 4


def test_pinned_run_passes_the_digest_to_the_broker_and_refuses_another_account(tmp_path: Path) -> None:
    root = tmp_path / "eval"
    root.mkdir()
    build_eval_root(root, task_count=1)
    pinned_digest = account_digest_of("first-account")
    wrong_account = ScriptedLauncher([agreeing_stream(two_request_events())], broker_account="second-account")
    assert _run(root, wrong_account, account_digest=pinned_digest) == ACCOUNT_MISMATCH_EXIT_CODE
    assert wrong_account.all_requests[0].account_digest == pinned_digest
    assert (root / "trials.jsonl").read_bytes() == b""
    assert not (root / PROVENANCE_PATH).exists()
    right_account = ScriptedLauncher([agreeing_stream(two_request_events())], broker_account="first-account")
    assert _run(root, right_account, account_digest=pinned_digest) == 0
    assert {each["account_digest"] for each in _provenance(root)} == {pinned_digest}


def test_launch_argv_puts_the_pin_before_the_broker_separator(tmp_path: Path) -> None:
    request = LaunchRequest(
        workspace=tmp_path,
        prompt="p",
        model=BASELINE_MODEL,
        reasoning_effort="high",
        extra_cli_arguments=(),
        setting_sources=None,
        max_turns=60,
        stream_path=tmp_path / "s.jsonl",
        report_path=tmp_path / "r.json",
        timeout_seconds=60,
        account_digest="0d6e4079e367",
    )
    all_words = launch_argv(request, False, None)
    separator_position = all_words.index("--")
    assert all_words[separator_position - 2 : separator_position] == ["--account-digest", "0d6e4079e367"]
    assert all_words[1:4] == [all_words[1], "run", "--product"]
    assert "--account-digest" not in launch_argv(request, True, "/opt/bin/claude")


@pytest.mark.parametrize(
    "all_words",
    [
        ["--arm", "baseline", "--trials", "2", "--account-digest", "0D6E4079E367"],
        ["--arm", "baseline", "--trials", "2", "--account-digest", "0d6e4079e36"],
        ["--arm", "baseline", "--trials", "2", "--account-digest", "0d6e4079e367", "--direct"],
    ],
)
def test_command_line_refuses_an_unusable_account_digest(monkeypatch: pytest.MonkeyPatch, all_words: list[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["run_trials.py", *all_words])
    with pytest.raises(SystemExit) as stopped:
        run_trials.main()
    assert stopped.value.code == 2


@pytest.mark.parametrize(
    ("trial_account", "pinned_account", "all_established", "is_refused"),
    [
        ("aaaaaaaaaaaa", None, frozenset(), False),
        ("aaaaaaaaaaaa", None, frozenset({"aaaaaaaaaaaa"}), False),
        ("aaaaaaaaaaaa", "aaaaaaaaaaaa", frozenset({"aaaaaaaaaaaa"}), False),
        ("bbbbbbbbbbbb", None, frozenset({"aaaaaaaaaaaa"}), True),
        ("bbbbbbbbbbbb", "aaaaaaaaaaaa", frozenset(), True),
        ("aaaaaaaaaaaa", None, frozenset({"aaaaaaaaaaaa", "bbbbbbbbbbbb"}), True),
        ("direct", None, frozenset({"aaaaaaaaaaaa"}), True),
    ],
)
def test_expected_account_rule(
    trial_account: str, pinned_account: str | None, all_established: frozenset[str], is_refused: bool
) -> None:
    if not is_refused:
        require_expected_account(trial_account, pinned_account, all_established)
        return
    with pytest.raises(TrialItemBlocked) as refused:
        require_expected_account(trial_account, pinned_account, all_established)
    assert refused.value.label == "account-mismatch"
