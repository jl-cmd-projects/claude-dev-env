"""Remove one committed trial so the runner collects it again through its normal path.

One removal, under the ``platform_seam`` lock on ``trials.jsonl`` and the arm's run lock::

    1. find exactly one manifest row with the trial's key       none: TrialRunFatal, nothing removed
    2. rewrite trials.jsonl without that row, in place          any error: the prior bytes are written back
    3. remove usage_records/<harness>/<arm>/<task_id>/<trial_id>.jsonl
    4. rewrite run_logs/<harness>/<arm>.jsonl without the trial's line

After step 2 the trial is missing, so the next commit of that key goes through
the builder check and the normal commit. A failure in step 3 or 4 leaves what
the runner already recovers from: an orphan records file it removes at start,
and a provenance line that the next commit of the key drops before it
appends its own.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from token_table_support.config.constants import (
    LINE_TERMINATOR,
    MANIFEST_FILE_NAME,
    TEXT_ENCODING,
)
from token_table_support.strict_json import decode_strict_json_line
from trial_support.definitions import Arm, TrialRunFatal
from trial_support.manifest import (
    TrialKey,
    provenance_line_key,
    records_relative_path,
    replace_file,
)
from trial_support.platform_seam import binary_open_flag, lock_exclusive, unlock
from trial_support.provenance import provenance_relative_path


def _line_key(line_bytes: bytes) -> TrialKey | None:
    try:
        decoded_line = decode_strict_json_line(
            line_bytes.decode(TEXT_ENCODING).removesuffix(LINE_TERMINATOR)
        )
    except ValueError:
        return None
    if not isinstance(decoded_line, dict):
        return None
    return (
        str(decoded_line.get("harness")),
        str(decoded_line.get("arm")),
        str(decoded_line.get("task_id")),
        str(decoded_line.get("trial_id")),
    )


def _write_in_place(descriptor: int, file_bytes: bytes) -> None:
    os.lseek(descriptor, 0, os.SEEK_SET)
    written_count = 0
    while written_count < len(file_bytes):
        written_count += os.write(descriptor, file_bytes[written_count:])
    os.ftruncate(descriptor, len(file_bytes))


def _cut_manifest_row(
    descriptor: int, manifest_bytes: bytes, trial_key: TrialKey
) -> None:
    all_lines = manifest_bytes.splitlines(keepends=True)
    all_kept = [
        each_line for each_line in all_lines if _line_key(each_line) != trial_key
    ]
    if len(all_lines) - len(all_kept) != 1:
        raise TrialRunFatal(
            f"{MANIFEST_FILE_NAME} holds {len(all_lines) - len(all_kept)} rows for {list(trial_key)};"
            " re-collect needs exactly one"
        )
    is_rewritten = False
    try:
        _write_in_place(descriptor, b"".join(all_kept))
        is_rewritten = True
    finally:
        if not is_rewritten:
            _restore_manifest(descriptor, manifest_bytes, sys.exception())


def _restore_manifest(descriptor: int, manifest_bytes: bytes, active_error: BaseException | None) -> None:
    try:
        _write_in_place(descriptor, manifest_bytes)
    except OSError as restore_error:
        if active_error is None:
            raise
        active_error.add_note(f"restoring {MANIFEST_FILE_NAME} failed: {type(restore_error).__name__}: {restore_error}")


def _remove_provenance_line(provenance_path: Path, task_id: str, trial_id: str) -> bool:
    if not provenance_path.is_file():
        return False
    prior_bytes = provenance_path.read_bytes()
    all_lines = prior_bytes.splitlines(keepends=True)
    all_kept = [
        each_line
        for each_line in all_lines
        if provenance_line_key(each_line) != (task_id, trial_id)
    ]
    if len(all_kept) == len(all_lines):
        return False
    replace_file(provenance_path, b"".join(all_kept))
    return True


def remove_trial(eval_root: Path, arm: Arm, task_id: str, trial_id: str) -> list[str]:
    """Remove one trial's manifest row, records file and provenance line.

    Call it only while holding the arm's run lock.

    Args:
        eval_root: The eval root holding ``trials.jsonl``, ``usage_records/`` and ``run_logs/``.
        arm: The arm the trial belongs to.
        task_id: The task id.
        trial_id: The trial id.

    Returns:
        The paths changed, relative to the eval root, in removal order.

    Raises:
        TrialRunFatal: The manifest holds no row, or more than one, for the trial.
        OSError: A file cannot be read, written or removed; a failed manifest
            rewrite has restored the prior bytes.
    """
    trial_key = (arm.harness, arm.arm, task_id, trial_id)
    manifest_path = eval_root / MANIFEST_FILE_NAME
    descriptor = os.open(manifest_path, os.O_RDWR | binary_open_flag())
    try:
        lock_exclusive(descriptor)
        try:
            _cut_manifest_row(descriptor, manifest_path.read_bytes(), trial_key)
        finally:
            unlock(descriptor)
    finally:
        os.close(descriptor)
    all_changed = [MANIFEST_FILE_NAME]
    records_relative = records_relative_path(arm, task_id, trial_id)
    if (eval_root / records_relative).is_file():
        (eval_root / records_relative).unlink()
        all_changed.append(records_relative)
    provenance_relative = provenance_relative_path(arm.harness, arm.arm)
    if _remove_provenance_line(eval_root / provenance_relative, task_id, trial_id):
        all_changed.append(provenance_relative)
    return all_changed
