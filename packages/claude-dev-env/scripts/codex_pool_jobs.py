#!/usr/bin/env python3
"""Keep pooled Codex jobs alive across exhausted accounts, crashes and resets.

A pooled job writes its state here as it moves. A later process reads it back.
A workload's recurring entry point asks ``due`` what to resume.

::

    put --job-id review-41 --workload review --state waiting_for_capacity --retry-at 1900000000
    due --now 1900000001 --workload review     ->  {"jobs": [{"job_id": "review-41", ...}]}
    put --job-id review-41 ... --state completed  (twice)  ->  "written", then "already_completed"

The store is ``codex-pool-jobs.json`` in the pool state directory. Every write
holds the lock file beside the store, ``codex-pool-jobs.json.lock``, re-reads
the file, changes it, and swaps it in, as the broker's state file does.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path

import codex_pool_ledger
import codex_pool_policy
from account_broker_support import _state_lock, retry_while_shared
from dev_env_scripts_constants.account_broker_constants import (
    BROKER_STATE_TEMP_SUFFIX,
    CONFIGURATION_ERROR_EXIT_CODE,
    REPORT_INDENT_SPACES,
    BrokerConfigurationError,
)
from dev_env_scripts_constants.codex_pool_jobs_constants import (
    ALL_FIRST_JOB_STATES,
    ALL_JOB_STATES,
    ALL_LEGAL_NEXT_JOB_STATES,
    ALL_RESERVATION_HOLDING_STATES,
    ALL_TERMINAL_JOB_STATES,
    FIRST_STATE_MESSAGE_TEMPLATE,
    ILLEGAL_TRANSITION_MESSAGE_TEMPLATE,
    JOB_STATE_COMPLETED,
    JOB_STATE_RECONCILING,
    JOB_STATE_SUPERSEDED,
    JOB_STATE_WAITING_FOR_CAPACITY,
    JOBS_FILE_NAME,
    JOBS_KEY,
    JOBS_TEMP_PREFIX,
    PUT_STATUS_ALREADY_COMPLETED,
    PUT_STATUS_WRITTEN,
    RESERVATIONS_KEY,
    RETRY_AT_REQUIRED_MESSAGE_TEMPLATE,
    SELF_SUPERSEDE_MESSAGE_TEMPLATE,
    UNREADABLE_STORE_MESSAGE_TEMPLATE,
    WORKLOAD_MISMATCH_MESSAGE_TEMPLATE,
)


def _read_document_section(
    path: Path, section_key: str
) -> dict[str, dict[str, object]]:
    if not path.exists():
        return {}
    try:
        parsed_document = json.loads(
            retry_while_shared(path, lambda: path.read_text(encoding="utf-8"))
        )
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise BrokerConfigurationError(
            UNREADABLE_STORE_MESSAGE_TEMPLATE.format(path=path, reason=error)
        ) from error
    section = (
        parsed_document.get(section_key) if isinstance(parsed_document, dict) else None
    )
    if not isinstance(section, dict):
        raise BrokerConfigurationError(
            UNREADABLE_STORE_MESSAGE_TEMPLATE.format(
                path=path, reason=f"no {section_key} object"
            )
        )
    return {
        each_key: each_record
        for each_key, each_record in section.items()
        if isinstance(each_record, dict)
    }


def _jobs_path() -> Path:
    return codex_pool_ledger.pool_state_directory() / JOBS_FILE_NAME


def _write_jobs(path: Path, all_jobs: dict[str, dict[str, object]]) -> None:
    temporary_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=JOBS_TEMP_PREFIX,
            suffix=BROKER_STATE_TEMP_SUFFIX,
            delete=False,
            newline="\n",
        ) as stream:
            temporary_name = stream.name
            json.dump(
                {JOBS_KEY: all_jobs},
                stream,
                indent=REPORT_INDENT_SPACES,
                sort_keys=True,
            )
            stream.write("\n")
        retry_while_shared(path, lambda: os.replace(temporary_name, path))
    finally:
        if temporary_name is not None and os.path.exists(temporary_name):
            os.unlink(temporary_name)


def _checked_transition(
    all_stored_fields: dict[str, object] | None,
    job_id: str,
    workload: str,
    state: str,
    retry_at: int | None,
) -> None:
    if all_stored_fields is None:
        if state not in ALL_FIRST_JOB_STATES:
            raise BrokerConfigurationError(
                FIRST_STATE_MESSAGE_TEMPLATE.format(job_id=job_id, to_state=state)
            )
    else:
        if all_stored_fields["workload"] != workload:
            raise BrokerConfigurationError(
                WORKLOAD_MISMATCH_MESSAGE_TEMPLATE.format(
                    job_id=job_id,
                    stored_workload=all_stored_fields["workload"],
                    workload=workload,
                )
            )
        if state not in ALL_LEGAL_NEXT_JOB_STATES[str(all_stored_fields["state"])]:
            raise BrokerConfigurationError(
                ILLEGAL_TRANSITION_MESSAGE_TEMPLATE.format(
                    job_id=job_id,
                    from_state=all_stored_fields["state"],
                    to_state=state,
                )
            )
    if state == JOB_STATE_WAITING_FOR_CAPACITY and retry_at is None:
        raise BrokerConfigurationError(
            RETRY_AT_REQUIRED_MESSAGE_TEMPLATE.format(job_id=job_id)
        )


def _new_job(job_id: str, workload: str, written_at: float) -> dict[str, object]:
    return {
        "job_id": job_id,
        "workload": workload,
        "state": None,
        "retry_at": None,
        "ref": None,
        "supersedes": None,
        "superseded_by": None,
        "created_at": written_at,
        "updated_at": written_at,
        "completed_at": None,
    }


def put_job(
    job_id: str,
    workload: str,
    state: str,
    *,
    retry_at: int | None = None,
    ref: str | None = None,
    stale_job_id: str | None = None,
) -> dict[str, object]:
    """Write one job's new state, keeping its earlier ``ref`` when none is given.

    ::

        running  -> completed                ->  status "written", completed_at set
        completed -> completed               ->  status "already_completed", nothing changes
        completed -> running                 ->  BrokerConfigurationError (exit 2)
        new job naming a stale job id        ->  the stale job becomes superseded unless it already ended

    ``retry_at`` is kept only while the job waits for capacity, where it is
    required. A job keeps the workload it was first written with.

    Args:
        job_id: The caller's job id.
        workload: The workload that owns the job.
        state: The state to write.
        retry_at: Unix time at which waiting work may run again.
        ref: The caller's opaque pointer, such as a head commit or request id.
        stale_job_id: The id of the older job for the same work, which ends as superseded.

    Returns:
        ``{"status", "job", "superseded"}``.

    Raises:
        BrokerConfigurationError: The move is not in the transition table, the
            workload differs, ``retry_at`` is missing, or the store is unreadable.
    """
    if stale_job_id == job_id:
        raise BrokerConfigurationError(
            SELF_SUPERSEDE_MESSAGE_TEMPLATE.format(job_id=job_id)
        )
    path = _jobs_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with _state_lock(path):
        all_jobs = _read_document_section(path, JOBS_KEY)
        all_stored_fields = all_jobs.get(job_id)
        if (
            all_stored_fields is not None
            and all_stored_fields["state"] == JOB_STATE_COMPLETED == state
        ):
            return {
                "status": PUT_STATUS_ALREADY_COMPLETED,
                "job": all_stored_fields,
                "superseded": None,
            }
        _checked_transition(all_stored_fields, job_id, workload, state, retry_at)
        written_at = time.time()
        written_job = _written_job(
            all_stored_fields or _new_job(job_id, workload, written_at),
            state,
            retry_at,
            ref,
            written_at,
        )
        superseded_id = None
        if stale_job_id is not None:
            written_job["supersedes"] = stale_job_id
            superseded_id = _supersede(all_jobs, stale_job_id, job_id, written_at)
        all_jobs[job_id] = written_job
        _write_jobs(path, all_jobs)
    return {
        "status": PUT_STATUS_WRITTEN,
        "job": written_job,
        "superseded": superseded_id,
    }


def _written_job(
    all_earlier_fields: dict[str, object],
    state: str,
    retry_at: int | None,
    ref: str | None,
    written_at: float,
) -> dict[str, object]:
    written_job = {
        **all_earlier_fields,
        "state": state,
        "updated_at": written_at,
        "retry_at": retry_at if state == JOB_STATE_WAITING_FOR_CAPACITY else None,
    }
    if ref is not None:
        written_job["ref"] = ref
    if state == JOB_STATE_COMPLETED:
        written_job["completed_at"] = written_at
    written_job["owner"] = (
        codex_pool_ledger.current_owner()
        if state in ALL_RESERVATION_HOLDING_STATES
        else None
    )
    return written_job


def _supersede(
    all_jobs: dict[str, dict[str, object]],
    stale_job_id: str,
    current_job_id: str,
    written_at: float,
) -> str | None:
    stale_job = all_jobs.get(stale_job_id)
    if stale_job is None or stale_job["state"] in ALL_TERMINAL_JOB_STATES:
        return None
    all_jobs[stale_job_id] = {
        **stale_job,
        "state": JOB_STATE_SUPERSEDED,
        "superseded_by": current_job_id,
        "retry_at": None,
        "updated_at": written_at,
    }
    return stale_job_id


def get_job(job_id: str) -> dict[str, object] | None:
    """Return one stored job, or None when the store has no record of it.

    Args:
        job_id: The caller's job id.

    Returns:
        The job record, or None.
    """
    return _read_document_section(_jobs_path(), JOBS_KEY).get(job_id)


def list_jobs(
    *, state: str | None = None, workload: str | None = None
) -> list[dict[str, object]]:
    """Return the stored jobs, narrowed to one state and one workload when given.

    Args:
        state: Keep only jobs in this state.
        workload: Keep only jobs of this workload.

    Returns:
        The matching job records in store order.
    """
    return [
        each_job
        for each_job in _read_document_section(_jobs_path(), JOBS_KEY).values()
        if (state is None or each_job["state"] == state)
        and (workload is None or each_job["workload"] == workload)
    ]


def _live_reservation_job_ids(now: float) -> set[str]:
    all_reservations = codex_pool_ledger.default_ledger().load()[0][RESERVATIONS_KEY]
    return {
        str(each_reservation.get("job_id"))
        for each_reservation in all_reservations.values()
        if isinstance(each_reservation, dict)
        and codex_pool_policy.is_reservation_live(each_reservation, int(now))
    }


def _is_abandoned(
    all_job_fields: dict[str, object], all_live_job_ids: set[str]
) -> bool:
    return (
        all_job_fields["state"] in ALL_RESERVATION_HOLDING_STATES
        and all_job_fields["job_id"] not in all_live_job_ids
        and not codex_pool_ledger.is_owner_running(all_job_fields.get("owner"))
    )


def _reconcile_abandoned(
    all_jobs: dict[str, dict[str, object]], now: float, workload: str | None
) -> bool:
    all_live_job_ids = _live_reservation_job_ids(now)
    all_abandoned_ids = [
        each_job_id
        for each_job_id, each_job in all_jobs.items()
        if (workload is None or each_job["workload"] == workload)
        and _is_abandoned(each_job, all_live_job_ids)
    ]
    for each_job_id in all_abandoned_ids:
        all_jobs[each_job_id] = {
            **all_jobs[each_job_id],
            "state": JOB_STATE_RECONCILING,
            "updated_at": time.time(),
        }
    return bool(all_abandoned_ids)


def _is_due(all_job_fields: dict[str, object], now: float) -> bool:
    if all_job_fields["state"] == JOB_STATE_RECONCILING:
        return True
    retry_at = all_job_fields.get("retry_at")
    return (
        all_job_fields["state"] == JOB_STATE_WAITING_FOR_CAPACITY
        and isinstance(retry_at, (int, float))
        and retry_at <= now
    )


def due_jobs(now: float, *, workload: str | None = None) -> list[dict[str, object]]:
    """Return the jobs a workload should resume now, saving any recovered as reconciling.

    ::

        waiting_for_capacity, retry_at <= now                ->  returned
        waiting_for_capacity, retry_at >  now                ->  left waiting
        reserved or running, no live reservation, owner gone ->  saved as reconciling, returned
        reserved or running, reservation still live          ->  left as it is
        reserved or running, owner process still running     ->  left as it is
        reconciling                                          ->  returned until the caller moves it on

    A reservation matches a job by ``job_id`` in ``codex-reservations.json``
    and is live by the broker's own rule: before its expiry, or while the
    process that took it still runs on this host. The owner is the worker
    process that wrote ``reserved`` or ``running``, so a job stays put while
    its worker selects again between two reservations. A running job whose
    worker ended may have finished before its answer was recorded, so it
    comes back as reconciling. The caller inspects ``ref`` and the results it
    points to before running anything again.

    Args:
        now: Unix time used for every comparison.
        workload: Look only at jobs of this workload.

    Returns:
        The due job records in store order.
    """
    path = _jobs_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with _state_lock(path):
        all_jobs = _read_document_section(path, JOBS_KEY)
        if _reconcile_abandoned(all_jobs, now, workload):
            _write_jobs(path, all_jobs)
    return [
        each_job
        for each_job in all_jobs.values()
        if (workload is None or each_job["workload"] == workload)
        and _is_due(each_job, now)
    ]


def _argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read and write pooled Codex job states."
    )
    all_verbs = parser.add_subparsers(dest="verb", required=True)
    put_parser = all_verbs.add_parser("put")
    put_parser.add_argument("--job-id", required=True)
    put_parser.add_argument("--workload", required=True)
    put_parser.add_argument("--state", required=True, choices=ALL_JOB_STATES)
    put_parser.add_argument("--retry-at", type=int)
    put_parser.add_argument("--ref")
    put_parser.add_argument("--supersedes")
    get_parser = all_verbs.add_parser("get")
    get_parser.add_argument("--job-id", required=True)
    due_parser = all_verbs.add_parser("due")
    due_parser.add_argument("--now", type=float)
    due_parser.add_argument("--workload")
    list_parser = all_verbs.add_parser("list")
    list_parser.add_argument("--state", choices=ALL_JOB_STATES)
    list_parser.add_argument("--workload")
    return parser


def _run_verb(arguments: argparse.Namespace) -> dict[str, object]:
    if arguments.verb == "put":
        return put_job(
            arguments.job_id,
            arguments.workload,
            arguments.state,
            retry_at=arguments.retry_at,
            ref=arguments.ref,
            stale_job_id=arguments.supersedes,
        )
    if arguments.verb == "get":
        return {"job": get_job(arguments.job_id)}
    if arguments.verb == "due":
        now = time.time() if arguments.now is None else arguments.now
        return {"now": now, JOBS_KEY: due_jobs(now, workload=arguments.workload)}
    return {JOBS_KEY: list_jobs(state=arguments.state, workload=arguments.workload)}


def main(all_arguments: Sequence[str]) -> int:
    """Run one job verb and print its JSON result.

    Args:
        all_arguments: The command line after the program name.

    Returns:
        0 on success, 2 for an illegal move or an unreadable store.
    """
    arguments = _argument_parser().parse_args(all_arguments)
    try:
        verb_payload = _run_verb(arguments)
    except BrokerConfigurationError as error:
        print(str(error), file=sys.stderr)
        return CONFIGURATION_ERROR_EXIT_CODE
    print(json.dumps(verb_payload, indent=REPORT_INDENT_SPACES, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
