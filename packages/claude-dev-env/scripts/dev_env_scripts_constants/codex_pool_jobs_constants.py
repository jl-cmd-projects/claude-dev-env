"""Named constants for the pooled Codex job store."""

from __future__ import annotations

CODEX_POOL_STATE_DIRECTORY_ENV_VAR: str = "CODEX_POOL_STATE_DIR"
"""Environment variable that moves every pool state file to another folder."""

JOBS_FILE_NAME: str = "codex-pool-jobs.json"
"""Job store file under the pool state folder."""

RESERVATIONS_FILE_NAME: str = "codex-reservations.json"
"""Reservation ledger file under the pool state folder, written by the broker."""

JOBS_TEMP_PREFIX: str = "codex-pool-jobs-"
"""Prefix of the temporary file swapped in over the job store."""

JOBS_KEY: str = "jobs"
"""Top-level key that maps job ids to job records in the store and in output."""

RESERVATIONS_KEY: str = "reservations"
"""Top-level key that maps reservation ids to reservations in the ledger."""

JOB_STATE_QUEUED: str = "queued"
JOB_STATE_RESERVED: str = "reserved"
JOB_STATE_RUNNING: str = "running"
JOB_STATE_WAITING_FOR_CAPACITY: str = "waiting_for_capacity"
JOB_STATE_RECONCILING: str = "reconciling"
JOB_STATE_COMPLETED: str = "completed"
JOB_STATE_FAILED: str = "failed"
JOB_STATE_SUPERSEDED: str = "superseded"

ALL_JOB_STATES: tuple[str, ...] = (
    JOB_STATE_QUEUED,
    JOB_STATE_RESERVED,
    JOB_STATE_RUNNING,
    JOB_STATE_WAITING_FOR_CAPACITY,
    JOB_STATE_RECONCILING,
    JOB_STATE_COMPLETED,
    JOB_STATE_FAILED,
    JOB_STATE_SUPERSEDED,
)
"""Every state a job can hold."""

ALL_FIRST_JOB_STATES: frozenset[str] = frozenset(
    {
        JOB_STATE_QUEUED,
        JOB_STATE_RESERVED,
        JOB_STATE_WAITING_FOR_CAPACITY,
    }
)
"""States a job id may be written with when the store has no record of it."""

ALL_TERMINAL_JOB_STATES: frozenset[str] = frozenset(
    {JOB_STATE_COMPLETED, JOB_STATE_FAILED, JOB_STATE_SUPERSEDED}
)
"""States a job never leaves."""

ALL_RESERVATION_HOLDING_STATES: frozenset[str] = frozenset(
    {JOB_STATE_RESERVED, JOB_STATE_RUNNING}
)
"""States whose job needs a live reservation, or recovery turns it into reconciling work."""

ALL_LEGAL_NEXT_JOB_STATES: dict[str, frozenset[str]] = {
    JOB_STATE_QUEUED: frozenset(
        {
            JOB_STATE_RESERVED,
            JOB_STATE_WAITING_FOR_CAPACITY,
            JOB_STATE_SUPERSEDED,
        }
    ),
    JOB_STATE_RESERVED: frozenset(
        {
            JOB_STATE_RUNNING,
            JOB_STATE_WAITING_FOR_CAPACITY,
            JOB_STATE_RECONCILING,
            JOB_STATE_FAILED,
            JOB_STATE_SUPERSEDED,
        }
    ),
    JOB_STATE_RUNNING: frozenset(
        {
            JOB_STATE_RESERVED,
            JOB_STATE_WAITING_FOR_CAPACITY,
            JOB_STATE_RECONCILING,
            JOB_STATE_COMPLETED,
            JOB_STATE_FAILED,
            JOB_STATE_SUPERSEDED,
        }
    ),
    JOB_STATE_WAITING_FOR_CAPACITY: frozenset(
        {
            JOB_STATE_RESERVED,
            JOB_STATE_FAILED,
            JOB_STATE_SUPERSEDED,
        }
    ),
    JOB_STATE_RECONCILING: frozenset(
        {
            JOB_STATE_RESERVED,
            JOB_STATE_WAITING_FOR_CAPACITY,
            JOB_STATE_COMPLETED,
            JOB_STATE_FAILED,
            JOB_STATE_SUPERSEDED,
        }
    ),
    JOB_STATE_COMPLETED: frozenset(),
    JOB_STATE_FAILED: frozenset(),
    JOB_STATE_SUPERSEDED: frozenset(),
}
"""For each state, the states a job may move to next."""

PUT_STATUS_WRITTEN: str = "written"
"""A put that stored the job."""

PUT_STATUS_ALREADY_COMPLETED: str = "already_completed"
"""A put of ``completed`` for a job already completed, which changes nothing."""

ILLEGAL_TRANSITION_MESSAGE_TEMPLATE: str = (
    "job {job_id} cannot move from {from_state} to {to_state}"
)
FIRST_STATE_MESSAGE_TEMPLATE: str = "job {job_id} is new and cannot start in {to_state}"
WORKLOAD_MISMATCH_MESSAGE_TEMPLATE: str = (
    "job {job_id} belongs to workload {stored_workload}, not {workload}"
)
RETRY_AT_REQUIRED_MESSAGE_TEMPLATE: str = (
    "job {job_id} needs --retry-at to wait for capacity"
)
SELF_SUPERSEDE_MESSAGE_TEMPLATE: str = "job {job_id} cannot supersede itself"
UNREADABLE_STORE_MESSAGE_TEMPLATE: str = (
    "pool state file {path} cannot be read: {reason}"
)
