"""End-to-end checks of the pooled Codex job store, driven as separate processes.

Each test runs ``account_broker.py pool job <verb> --product codex ...``, which
hands the verb to ``codex_pool_jobs``, in new Python processes against a
per-test state directory, the way a workload and a later recovery pass would,
and reads back what the next process sees.
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
from pathlib import Path

import pytest

import codex_pool_ledger

BROKER_SCRIPT = Path(__file__).resolve().parent / "account_broker.py"
LIVE_HOME = Path.home()
ALL_LIVE_ACCOUNT_FOLDER_NAMES = (
    ".claude",
    ".codex",
    ".codex-profiles",
    ".claude-profiles",
)
RESET_AT = 1_900_000_000
CONCURRENT_WRITER_COUNT = 20
RACING_COMPLETER_COUNT = 2
PROCESS_TIMEOUT_SECONDS = 120


@pytest.fixture
def state_directory(tmp_path: Path) -> Path:
    pool_state_directory = tmp_path / "pool-state"
    for each_folder_name in ALL_LIVE_ACCOUNT_FOLDER_NAMES:
        live_folder = (LIVE_HOME / each_folder_name).resolve()
        if pool_state_directory.resolve().is_relative_to(live_folder):
            pytest.fail(
                f"pool state directory {pool_state_directory} sits inside the live {live_folder}"
            )
    return pool_state_directory


def _job_environment(state_directory: Path) -> dict[str, str]:
    return {
        **os.environ,
        "CODEX_POOL_STATE_DIR": str(state_directory),
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def _job_command(verb: str, *arguments: str) -> list[str]:
    return [
        sys.executable,
        str(BROKER_SCRIPT),
        "pool",
        "job",
        verb,
        "--product",
        "codex",
        *arguments,
    ]


def _start_jobs_process(
    state_directory: Path, *arguments: str
) -> subprocess.Popen[str]:
    return subprocess.Popen(
        _job_command(*arguments),
        env=_job_environment(state_directory),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )


def _run_jobs(
    state_directory: Path, *arguments: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        _job_command(*arguments),
        env=_job_environment(state_directory),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=PROCESS_TIMEOUT_SECONDS,
        check=False,
    )


def _run_jobs_json(state_directory: Path, *arguments: str) -> dict[str, object]:
    completed = _run_jobs(state_directory, *arguments)
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout)


def _write_reservations(
    state_directory: Path, all_reservations: dict[str, dict[str, object]]
) -> None:
    state_directory.mkdir(parents=True, exist_ok=True)
    (state_directory / "codex-reservations.json").write_text(
        json.dumps({"reservations": all_reservations}), encoding="utf-8"
    )


def _put_job(
    state_directory: Path, job_id: str, workload: str, state: str, *extra_arguments: str
) -> dict[str, object]:
    return _run_jobs_json(
        state_directory,
        "put",
        "--job-id",
        job_id,
        "--workload",
        workload,
        "--state",
        state,
        *extra_arguments,
    )


def _put_from_ended_worker(
    state_directory: Path, job_id: str, state: str, *extra_arguments: str
) -> int:
    worker_id = 0
    for each_state in ("reserved", state):
        worker = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "import subprocess, sys; sys.exit(subprocess.run(sys.argv[1:]).returncode)",
                *_job_command(
                    "put",
                    "--job-id",
                    job_id,
                    "--workload",
                    "repair",
                    "--state",
                    each_state,
                    *extra_arguments,
                ),
            ],
            env=_job_environment(state_directory),
            stdout=subprocess.DEVNULL,
        )
        assert worker.wait(timeout=PROCESS_TIMEOUT_SECONDS) == 0
        worker_id = worker.pid
    return worker_id


def _due_job_ids(state_directory: Path, *arguments: str) -> list[str]:
    due_payload = _run_jobs_json(state_directory, "due", *arguments)
    return [each_job["job_id"] for each_job in due_payload["jobs"]]


def test_should_keep_a_waiting_job_and_its_reset_time_for_a_new_process_when_all_capacity_is_exhausted(
    state_directory: Path,
) -> None:
    _run_jobs_json(
        state_directory,
        "put",
        "--job-id",
        "review-pr-41",
        "--workload",
        "review",
        "--state",
        "waiting_for_capacity",
        "--retry-at",
        str(RESET_AT),
        "--ref",
        "head-aaa111",
    )

    stored_job = _run_jobs_json(state_directory, "get", "--job-id", "review-pr-41")[
        "job"
    ]

    assert stored_job["state"] == "waiting_for_capacity"
    assert stored_job["retry_at"] == RESET_AT
    assert stored_job["workload"] == "review"
    assert stored_job["ref"] == "head-aaa111"
    assert _due_job_ids(state_directory, "--now", str(RESET_AT - 1)) == []


def test_should_return_a_waiting_job_from_due_once_its_reset_passes(
    state_directory: Path,
) -> None:
    _run_jobs_json(
        state_directory,
        "put",
        "--job-id",
        "review-pr-41",
        "--workload",
        "review",
        "--state",
        "waiting_for_capacity",
        "--retry-at",
        str(RESET_AT),
    )
    _run_jobs_json(
        state_directory,
        "put",
        "--job-id",
        "repair-pr-41",
        "--workload",
        "repair",
        "--state",
        "waiting_for_capacity",
        "--retry-at",
        str(RESET_AT),
    )

    assert _due_job_ids(
        state_directory, "--now", str(RESET_AT), "--workload", "review"
    ) == ["review-pr-41"]
    assert sorted(_due_job_ids(state_directory, "--now", str(RESET_AT + 1))) == [
        "repair-pr-41",
        "review-pr-41",
    ]


def test_should_reconcile_only_jobs_whose_worker_and_reservation_are_both_gone(
    state_directory: Path,
) -> None:
    crashed_worker_id = _put_from_ended_worker(
        state_directory, "repair-pr-7", "running", "--ref", "answer-request-77"
    )
    long_job_worker_id = _put_from_ended_worker(
        state_directory, "repair-pr-8", "running", "--ref", "answer-request-88"
    )
    _put_from_ended_worker(
        state_directory, "repair-pr-6", "running", "--ref", "answer-request-66"
    )
    _put_job(state_directory, "repair-pr-9", "repair", "reserved")
    _put_job(state_directory, "repair-pr-9", "repair", "running")
    _write_reservations(
        state_directory,
        {
            "res-crashed": {
                "job_id": "repair-pr-7",
                "workload": "repair",
                "expires_at": RESET_AT - 10,
                "owner": {"host": platform.node(), "pid": crashed_worker_id},
            },
            "res-long-job": {
                "job_id": "repair-pr-8",
                "workload": "repair",
                "expires_at": RESET_AT - 10,
                "owner": {
                    "host": platform.node(),
                    "pid": os.getpid(),
                    "started": codex_pool_ledger.read_process_start_time(os.getpid()),
                },
            },
        },
    )

    due_payload = _run_jobs_json(state_directory, "due", "--now", str(RESET_AT))
    all_stored_states = {
        each_job_id: _run_jobs_json(state_directory, "get", "--job-id", each_job_id)[
            "job"
        ]
        for each_job_id in ("repair-pr-6", "repair-pr-7", "repair-pr-8", "repair-pr-9")
    }

    assert long_job_worker_id != crashed_worker_id
    assert sorted(
        (each_job["job_id"], each_job["state"]) for each_job in due_payload["jobs"]
    ) == [("repair-pr-6", "reconciling"), ("repair-pr-7", "reconciling")]
    assert all_stored_states["repair-pr-7"]["state"] == "reconciling"
    assert all_stored_states["repair-pr-7"]["ref"] == "answer-request-77"
    assert all_stored_states["repair-pr-6"]["ref"] == "answer-request-66"
    assert all_stored_states["repair-pr-8"]["state"] == "running"
    assert all_stored_states["repair-pr-9"]["state"] == "running"


def test_should_write_the_completion_marker_once_when_processes_race_to_complete_a_job(
    state_directory: Path,
) -> None:
    _put_job(state_directory, "review-pr-9", "review", "reserved")
    _put_job(state_directory, "review-pr-9", "review", "running")

    all_racers = [
        _start_jobs_process(
            state_directory,
            "put",
            "--job-id",
            "review-pr-9",
            "--workload",
            "review",
            "--state",
            "completed",
            "--ref",
            each_ref,
        )
        for each_ref in (f"upload-{each_index}" for each_index in range(RACING_COMPLETER_COUNT))
    ]
    all_outcomes = [
        each_racer.communicate(timeout=PROCESS_TIMEOUT_SECONDS)
        for each_racer in all_racers
    ]
    all_payloads = [json.loads(each_stdout) for each_stdout, _ in all_outcomes]
    stored_job = _run_jobs_json(state_directory, "get", "--job-id", "review-pr-9")[
        "job"
    ]

    assert [each_racer.returncode for each_racer in all_racers] == [0] * RACING_COMPLETER_COUNT
    assert sorted(each_payload["status"] for each_payload in all_payloads) == [
        "already_completed"
    ] * (RACING_COMPLETER_COUNT - 1) + ["written"]
    winning_payload = next(
        each_payload
        for each_payload in all_payloads
        if each_payload["status"] == "written"
    )
    assert stored_job["state"] == "completed"
    assert stored_job["ref"] == winning_payload["job"]["ref"]
    assert stored_job["completed_at"] == winning_payload["job"]["completed_at"]


def test_should_supersede_the_stale_job_when_the_pull_request_commit_changes(
    state_directory: Path,
) -> None:
    _run_jobs_json(
        state_directory,
        "put",
        "--job-id",
        "review-pr-5-head-old",
        "--workload",
        "review",
        "--state",
        "waiting_for_capacity",
        "--retry-at",
        str(RESET_AT),
        "--ref",
        "head-old",
    )
    _run_jobs_json(
        state_directory,
        "put",
        "--job-id",
        "review-pr-5-head-new",
        "--workload",
        "review",
        "--state",
        "waiting_for_capacity",
        "--retry-at",
        str(RESET_AT),
        "--ref",
        "head-new",
        "--supersedes",
        "review-pr-5-head-old",
    )

    stale_job = _run_jobs_json(
        state_directory, "get", "--job-id", "review-pr-5-head-old"
    )["job"]
    superseded_ids = [
        each_job["job_id"]
        for each_job in _run_jobs_json(
            state_directory, "list", "--state", "superseded"
        )["jobs"]
    ]

    assert _due_job_ids(state_directory, "--now", str(RESET_AT + 1)) == [
        "review-pr-5-head-new"
    ]
    assert stale_job["state"] == "superseded"
    assert stale_job["superseded_by"] == "review-pr-5-head-new"
    assert superseded_ids == ["review-pr-5-head-old"]


def test_should_refuse_an_illegal_transition_with_exit_two_and_leave_the_job_unchanged(
    state_directory: Path,
) -> None:
    _put_job(state_directory, "review-pr-3", "review", "reserved")
    _put_job(state_directory, "review-pr-3", "review", "running")
    _put_job(state_directory, "review-pr-3", "review", "completed", "--ref", "answer-3")
    completed_job = _run_jobs_json(state_directory, "get", "--job-id", "review-pr-3")[
        "job"
    ]

    reopened = _run_jobs(
        state_directory,
        "put",
        "--job-id",
        "review-pr-3",
        "--workload",
        "review",
        "--state",
        "running",
    )
    waiting_without_reset = _run_jobs(
        state_directory,
        "put",
        "--job-id",
        "review-pr-4",
        "--workload",
        "review",
        "--state",
        "waiting_for_capacity",
    )

    assert reopened.returncode == 2
    assert "completed" in reopened.stderr and "running" in reopened.stderr
    assert waiting_without_reset.returncode == 2
    assert (
        _run_jobs_json(state_directory, "get", "--job-id", "review-pr-3")["job"]
        == completed_job
    )
    assert (
        _run_jobs_json(state_directory, "get", "--job-id", "review-pr-4")["job"] is None
    )


def test_should_walk_a_job_through_select_run_select_again_run_and_complete(
    state_directory: Path,
) -> None:
    all_walked_states = ("reserved", "running", "reserved", "running", "completed")

    all_put_states = [
        _put_job(state_directory, "repair-pr-12", "repair", each_state)["job"]["state"]
        for each_state in all_walked_states
    ]
    stored_job = _run_jobs_json(state_directory, "get", "--job-id", "repair-pr-12")[
        "job"
    ]
    first_put_as_running = _run_jobs(
        state_directory,
        "put",
        "--job-id",
        "repair-pr-13",
        "--workload",
        "repair",
        "--state",
        "running",
    )

    assert all_put_states == list(all_walked_states)
    assert stored_job["state"] == "completed"
    assert isinstance(stored_job["completed_at"], float)
    assert first_put_as_running.returncode == 2


def test_should_keep_every_job_when_twenty_processes_put_at_once(
    state_directory: Path,
) -> None:
    all_writers = [
        _start_jobs_process(
            state_directory,
            "put",
            "--job-id",
            f"convert-{each_index}",
            "--workload",
            "convert_image",
            "--state",
            "queued",
        )
        for each_index in range(CONCURRENT_WRITER_COUNT)
    ]
    all_outcomes = [
        each_writer.communicate(timeout=PROCESS_TIMEOUT_SECONDS)
        for each_writer in all_writers
    ]

    listed_ids = sorted(
        each_job["job_id"]
        for each_job in _run_jobs_json(
            state_directory, "list", "--workload", "convert_image"
        )["jobs"]
    )

    assert [each_writer.returncode for each_writer in all_writers] == [
        0
    ] * CONCURRENT_WRITER_COUNT, all_outcomes
    assert listed_ids == sorted(
        f"convert-{each_index}" for each_index in range(CONCURRENT_WRITER_COUNT)
    )
