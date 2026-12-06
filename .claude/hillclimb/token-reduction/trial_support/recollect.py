"""Remove one committed trial so the runner collects it again through its normal path.

One removal, under the manifest lock (``manifest.held_manifest_lock``) and the arm's run lock::

    1. refuse a trials.jsonl or run log holding a carriage return   TrialRunFatal, nothing changed
    2. find exactly one manifest row with the trial's key           none: TrialRunFatal, nothing changed
    3. replace trials.jsonl without that row                        temporary file, binary, LF,
                                                                     then os.replace; a failure
                                                                     leaves the prior bytes
    4. remove usage_records/<harness>/<arm>/<task_id>/<trial_id>.jsonl
    5. replace run_logs/<harness>/<arm>.jsonl without the trial's line, the same way as step 3

``require_removable`` runs steps 1 and 2 alone, under the manifest lock, and
changes nothing, so a caller can refuse before slow work such as the meter
preflight. ``remove_trial`` runs them again before it changes anything.

After step 3 the trial is missing, so the next commit of that key goes through
the builder check and the normal commit. A failure in step 4 or 5 leaves what
the runner already recovers from: an orphan records file it removes at start,
and a provenance line that the next commit of the key drops before it
appends its own.
"""

from __future__ import annotations

from pathlib import Path

from token_table_support.config.constants import (
    CARRIAGE_RETURN,
    LINE_TERMINATOR,
    MANIFEST_FILE_NAME,
    TEXT_ENCODING,
)
from token_table_support.strict_json import decode_strict_json_line
from trial_support.definitions import Arm, TrialRunFatal
from trial_support.manifest import (
    TrialKey,
    held_manifest_lock,
    provenance_line_key,
    records_relative_path,
    replace_file,
)
from trial_support.provenance import provenance_relative_path


def _line_key(line_bytes: bytes) -> TrialKey | None:
    try:
        decoded_line = decode_strict_json_line(line_bytes.decode(TEXT_ENCODING).removesuffix(LINE_TERMINATOR))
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


def _require_line_feed_only(file_bytes: bytes, display_name: str) -> None:
    if CARRIAGE_RETURN.encode(TEXT_ENCODING) in file_bytes:
        raise TrialRunFatal(f"{display_name}: holds a carriage return; lines must end with LF only")


def _manifest_without_row(manifest_bytes: bytes, trial_key: TrialKey) -> bytes:
    all_lines = manifest_bytes.splitlines(keepends=True)
    all_kept = [each_line for each_line in all_lines if _line_key(each_line) != trial_key]
    if len(all_lines) - len(all_kept) != 1:
        raise TrialRunFatal(
            f"{MANIFEST_FILE_NAME} holds {len(all_lines) - len(all_kept)} rows for {list(trial_key)};"
            " re-collect needs exactly one"
        )
    return b"".join(all_kept)


def _provenance_without_line(prior_bytes: bytes | None, task_id: str, trial_id: str) -> bytes | None:
    if prior_bytes is None:
        return None
    all_lines = prior_bytes.splitlines(keepends=True)
    all_kept = [each_line for each_line in all_lines if provenance_line_key(each_line) != (task_id, trial_id)]
    return None if len(all_kept) == len(all_lines) else b"".join(all_kept)


def _checked_files(eval_root: Path, arm: Arm, trial_key: TrialKey) -> tuple[bytes, bytes | None]:
    provenance_relative = provenance_relative_path(arm.harness, arm.arm)
    provenance_path = eval_root / provenance_relative
    manifest_bytes = (eval_root / MANIFEST_FILE_NAME).read_bytes()
    prior_provenance = provenance_path.read_bytes() if provenance_path.is_file() else None
    _require_line_feed_only(manifest_bytes, MANIFEST_FILE_NAME)
    _require_line_feed_only(prior_provenance or b"", provenance_relative)
    _manifest_without_row(manifest_bytes, trial_key)
    return manifest_bytes, prior_provenance


def require_removable(eval_root: Path, arm: Arm, task_id: str, trial_id: str) -> None:
    """Refuse a re-collect that ``remove_trial`` would refuse, and change nothing.

    Args:
        eval_root: The eval root holding ``trials.jsonl`` and ``run_logs/``.
        arm: The arm the trial belongs to.
        task_id: The task id.
        trial_id: The trial id.

    Raises:
        TrialRunFatal: ``trials.jsonl`` or the arm's run log holds a carriage
            return, or the manifest holds no row, or more than one, for the trial.
        OSError: A file cannot be read.
    """
    with held_manifest_lock(eval_root):
        _checked_files(eval_root, arm, (arm.harness, arm.arm, task_id, trial_id))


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
        TrialRunFatal: ``trials.jsonl`` or the arm's run log holds a carriage
            return, or the manifest holds no row, or more than one, for the
            trial; nothing was changed.
        OSError: A file cannot be read, replaced or removed; a failed replace
            leaves that file's prior bytes.
    """
    trial_key = (arm.harness, arm.arm, task_id, trial_id)
    manifest_path = eval_root / MANIFEST_FILE_NAME
    provenance_relative = provenance_relative_path(arm.harness, arm.arm)
    provenance_path = eval_root / provenance_relative
    records_relative = records_relative_path(arm, task_id, trial_id)
    with held_manifest_lock(eval_root):
        manifest_bytes, prior_provenance = _checked_files(eval_root, arm, trial_key)
        replace_file(manifest_path, _manifest_without_row(manifest_bytes, trial_key))
        all_changed = [MANIFEST_FILE_NAME]
        if (eval_root / records_relative).is_file():
            (eval_root / records_relative).unlink()
            all_changed.append(records_relative)
        kept_provenance = _provenance_without_line(prior_provenance, task_id, trial_id)
        if kept_provenance is not None:
            replace_file(provenance_path, kept_provenance)
            all_changed.append(provenance_relative)
    return all_changed
