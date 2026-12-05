"""Find finished trials and commit one trial's records file, provenance line and manifest row together.

One commit, under the ``platform_seam`` lock on ``trials.jsonl``::

    1. check that the trial key is still absent
    2. round-trip the row and records through the table builder (builder_check)
    3. write usage_records/<harness>/<arm>/<task_id>/<trial_id>.jsonl   forward slashes
    4. write the provenance line to run_logs/<harness>/<arm>.jsonl     when one is given;
       a line with the same (task_id, trial_id) is replaced
    5. append one row plus b"\n" to a binary descriptor                no CRLF on Windows
    any exception in 3 to 5, interrupts included    undo: remove records, restore provenance, cut manifest

Each undo step runs even when an earlier one fails. The first exception propagates.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path, PurePosixPath

import extract_usage
from extract_usage import UsageExtractionRunFatal
from token_table_support.config.constants import (
    LINE_TERMINATOR,
    MANIFEST_FILE_NAME,
    NEW_FILE_MODE_BEFORE_UMASK,
    RECORDS_DIRECTORY_NAME,
    RECORDS_SUFFIX,
)
from token_table_support.records import TableBuildRunFatal, load_trials
from token_table_support.strict_json import decode_strict_json
from trial_support.builder_check import require_builder_acceptance
from trial_support.config.constants import FAILURE_COMMIT, FAILURE_ORPHAN_ROW
from trial_support.definitions import Arm, TrialItemBlocked, TrialRunFatal
from trial_support.platform_seam import binary_open_flag, lock_exclusive, unlock
from trial_support.provenance import provenance_relative_path

TrialKey = tuple[str, str, str, str]


def records_relative_path(arm: Arm, task_id: str, trial_id: str) -> str:
    """Return the records path the table builder expects for one trial.

    Args:
        arm: The arm the trial belongs to.
        task_id: The task id.
        trial_id: The trial id.

    Returns:
        ``usage_records/<harness>/<arm>/<task_id>/<trial_id>.jsonl``.
    """
    return PurePosixPath(RECORDS_DIRECTORY_NAME, arm.harness, arm.arm, task_id, trial_id + RECORDS_SUFFIX).as_posix()


def manifest_row(arm: Arm, task_id: str, trial_id: str, outcome: str, has_final_generated_counts: bool) -> dict[str, object]:
    """Return one manifest row in the key order the existing rows use.

    Args:
        arm: The arm the trial ran.
        task_id: The task id.
        trial_id: The trial id.
        outcome: The grader's ``pass`` or ``fail``.
        has_final_generated_counts: Whether generated-token totals agreed.

    Returns:
        The row's fields, ``usage_records`` pointing at the records path.
    """
    return {
        "harness": arm.harness,
        "arm": arm.arm,
        "task_id": task_id,
        "trial_id": trial_id,
        "model": arm.model,
        "reasoning_effort": arm.reasoning_effort,
        "outcome": outcome,
        "output_tokens_final": has_final_generated_counts,
        "usage_records": records_relative_path(arm, task_id, trial_id),
    }


def manifest_keys(eval_root: Path) -> set[TrialKey]:
    """Return the ``(harness, arm, task_id, trial_id)`` key of every manifest row.

    Args:
        eval_root: The eval root holding ``trials.jsonl``.

    Returns:
        The set of trial keys.

    Raises:
        TrialRunFatal: The manifest is missing or fails the table builder's checks.
    """
    try:
        all_trials = load_trials(eval_root)
    except TableBuildRunFatal as error:
        raise TrialRunFatal(str(error)) from error
    return {(each.harness, each.arm, each.task_id, each.trial_id) for each in all_trials}


def is_trial_done(eval_root: Path, all_keys: set[TrialKey], arm: Arm, task_id: str, trial_id: str) -> bool:
    """Report whether a trial's row and records file both exist.

    Args:
        eval_root: The eval root.
        all_keys: Keys from ``manifest_keys``.
        arm: The arm being run.
        task_id: The task id.
        trial_id: The trial id.

    Returns:
        True when the trial is finished; False when it still needs a run,
        including when only its records file exists.

    Raises:
        TrialItemBlocked: The row exists without its records file.
    """
    has_row = (arm.harness, arm.arm, task_id, trial_id) in all_keys
    has_records = (eval_root / records_relative_path(arm, task_id, trial_id)).is_file()
    if has_row and not has_records:
        raise TrialItemBlocked(FAILURE_ORPHAN_ROW, records_relative_path(arm, task_id, trial_id))
    return has_row


def _row_key(all_row_fields: dict[str, object]) -> TrialKey:
    return (
        str(all_row_fields["harness"]),
        str(all_row_fields["arm"]),
        str(all_row_fields["task_id"]),
        str(all_row_fields["trial_id"]),
    )


def _append_line(manifest_descriptor: int, line_bytes: bytes, prior_length: int) -> None:
    written_count = os.write(manifest_descriptor, line_bytes)
    if written_count != len(line_bytes):
        os.ftruncate(manifest_descriptor, prior_length)
        raise OSError(f"short write of {written_count} of {len(line_bytes)} bytes")


def provenance_line_key(line_bytes: bytes) -> tuple[object, object] | None:
    """Return the ``(task_id, trial_id)`` of one provenance line, or None when it does not decode.

    Args:
        line_bytes: One line, its newline optional.

    Returns:
        The pair, or None for a line that is not a strict JSON object.
    """
    try:
        decoded_line = decode_strict_json(line_bytes.decode().rstrip(LINE_TERMINATOR))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(decoded_line, dict):
        return None
    return (decoded_line.get("task_id"), decoded_line.get("trial_id"))


def replace_file(file_path: Path, file_bytes: bytes) -> None:
    """Replace a file's bytes through a sibling temporary file and ``os.replace``.

    Args:
        file_path: The file to replace.
        file_bytes: Its new bytes.
    """
    with tempfile.NamedTemporaryFile(dir=file_path.parent, prefix=f".{file_path.name}.", delete=False) as temporary_file:
        temporary_path = Path(temporary_file.name)
        temporary_file.write(file_bytes)
    try:
        os.replace(temporary_path, file_path)
    finally:
        temporary_path.unlink(missing_ok=True)


def _write_provenance(provenance_path: Path, prior_bytes: bytes | None, all_provenance_fields: dict[str, object]) -> None:
    line_bytes = (json.dumps(all_provenance_fields, ensure_ascii=True) + LINE_TERMINATOR).encode()
    trial_key = (all_provenance_fields.get("task_id"), all_provenance_fields.get("trial_id"))
    all_prior_lines = prior_bytes.splitlines(keepends=True) if prior_bytes else []
    all_kept_lines = [each_line for each_line in all_prior_lines if provenance_line_key(each_line) != trial_key]
    if len(all_kept_lines) != len(all_prior_lines):
        replace_file(provenance_path, b"".join(all_kept_lines) + line_bytes)
        return
    provenance_descriptor = os.open(
        provenance_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | binary_open_flag(), NEW_FILE_MODE_BEFORE_UMASK
    )
    try:
        _append_line(provenance_descriptor, line_bytes, os.fstat(provenance_descriptor).st_size)
    finally:
        os.close(provenance_descriptor)


def _restore_provenance(provenance_path: Path, prior_bytes: bytes | None) -> None:
    if prior_bytes is None:
        provenance_path.unlink(missing_ok=True)
        return
    provenance_path.write_bytes(prior_bytes)


def _run_undo_step(undo_step: Callable[[], None], active_error: BaseException | None) -> None:
    try:
        undo_step()
    except OSError as undo_error:
        if active_error is not None:
            active_error.add_note(f"undo step failed: {type(undo_error).__name__}: {undo_error}")


def _undo_from(all_undo_steps: list[Callable[[], None]], active_error: BaseException | None) -> None:
    if not all_undo_steps:
        return
    try:
        _run_undo_step(all_undo_steps[-1], active_error)
    finally:
        _undo_from(all_undo_steps[:-1], active_error)


def _write_artifacts(
    manifest_descriptor: int,
    manifest_length: int,
    row_line: str,
    records_text: str,
    records_path: Path,
    provenance_path: Path,
    all_provenance_fields: dict[str, object] | None,
) -> None:
    prior_provenance = provenance_path.read_bytes() if provenance_path.is_file() else None
    all_undo_steps: list[Callable[[], None]] = []
    is_committed = False
    try:
        records_path.parent.mkdir(parents=True, exist_ok=True)
        all_undo_steps.append(lambda: records_path.unlink(missing_ok=True))
        extract_usage.write_records_file(records_text, records_path)
        if all_provenance_fields is not None:
            provenance_path.parent.mkdir(parents=True, exist_ok=True)
            all_undo_steps.append(lambda: _restore_provenance(provenance_path, prior_provenance))
            _write_provenance(provenance_path, prior_provenance, all_provenance_fields)
        all_undo_steps.append(lambda: os.ftruncate(manifest_descriptor, manifest_length))
        _append_line(manifest_descriptor, row_line.encode(), manifest_length)
        is_committed = True
    finally:
        if not is_committed:
            _undo_from(all_undo_steps, sys.exception())


def _commit_locked(
    eval_root: Path,
    manifest_descriptor: int,
    all_row_fields: dict[str, object],
    records_text: str,
    all_provenance_fields: dict[str, object] | None,
) -> None:
    manifest_bytes = (eval_root / MANIFEST_FILE_NAME).read_bytes()
    if manifest_bytes and not manifest_bytes.endswith(LINE_TERMINATOR.encode()):
        raise TrialItemBlocked(FAILURE_COMMIT, f"{MANIFEST_FILE_NAME} does not end with a newline")
    if _row_key(all_row_fields) in manifest_keys(eval_root):
        raise TrialItemBlocked(FAILURE_COMMIT, f"{MANIFEST_FILE_NAME} already holds {list(_row_key(all_row_fields))}")
    row_line = json.dumps(all_row_fields, ensure_ascii=True) + LINE_TERMINATOR
    records_relative = str(all_row_fields["usage_records"])
    require_builder_acceptance(manifest_bytes, row_line, records_text, records_relative)
    provenance_path = eval_root / provenance_relative_path(str(all_row_fields["harness"]), str(all_row_fields["arm"]))
    _write_artifacts(
        manifest_descriptor,
        len(manifest_bytes),
        row_line,
        records_text,
        eval_root / records_relative,
        provenance_path,
        all_provenance_fields,
    )


def commit_trial(
    eval_root: Path,
    all_row_fields: dict[str, object],
    records_text: str,
    all_provenance_fields: dict[str, object] | None = None,
) -> None:
    """Validate one trial through the table builder, then write its three artifacts as one locked step.

    Args:
        eval_root: The eval root holding ``trials.jsonl``, ``usage_records/`` and ``run_logs/``.
        all_row_fields: The manifest row, from ``manifest_row``.
        records_text: The records JSONL text.
        all_provenance_fields: The sanitized provenance line, or None for none.

    Raises:
        TrialItemBlocked: The key is already present, the manifest is unusable,
            the table builder refuses the row or records, or a write failed; no
            records file, provenance change or row remains.
        BaseException: An interrupt during the writes, re-raised after every
            artifact was undone.
    """
    try:
        manifest_descriptor = os.open(
            eval_root / MANIFEST_FILE_NAME,
            os.O_WRONLY | os.O_APPEND | os.O_CREAT | binary_open_flag(),
            NEW_FILE_MODE_BEFORE_UMASK,
        )
    except OSError as error:
        raise TrialItemBlocked(FAILURE_COMMIT, f"cannot open {MANIFEST_FILE_NAME}: {error}") from error
    try:
        lock_exclusive(manifest_descriptor)
        try:
            _commit_locked(eval_root, manifest_descriptor, all_row_fields, records_text, all_provenance_fields)
        finally:
            unlock(manifest_descriptor)
    except (OSError, UsageExtractionRunFatal, TrialRunFatal) as error:
        raise TrialItemBlocked(FAILURE_COMMIT, str(error)) from error
    finally:
        os.close(manifest_descriptor)
