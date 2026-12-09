"""Find and remove an arm's stale records, so a pinned run collects them again through its normal path.

A provenance line of ``run_logs/<harness>/<arm>.jsonl`` is stale when one of
the keys below differs from the run's value, or when it lacks one of them
other than ``runner_digest``: lines the runner wrote before it recorded
``runner_digest`` stay valid without it::

    account_digest   the run's --account-digest
    arm_digest       treatments.arm_digest of the arm as arms.json defines it now
    grader_digest    provenance.grader_digest() of the runner's eval root
    runner_digest    provenance.runner_digest(): run_trials.py and what it imports
    claude_version   the run's claude --version text, on a live run only; the
                     dry run cannot probe it and leaves it out
    user_config_digest  the run's Claude Code user configuration digest
                     (trial_support.claude_user_config), on a live run that
                     probes it only; the dry run leaves it out. A line without
                     it is stale too: its configuration is unknown, so a run
                     never pairs it with trials under a pinned configuration

A manifest row of the arm is stale when its trial has no provenance line or a
stale one. A record whose keys all match the run stays, byte for byte.

One removal per arm, under the manifest lock (``manifest.held_manifest_lock``)
and the arm's run lock::

    1. refuse trials.jsonl or the run log holding a carriage return, or a
       run log line that is not a JSON object               TrialRunFatal, nothing changed
    2. replace trials.jsonl without the arm's stale rows    temporary file, binary, LF,
                                                            then os.replace
    3. remove each stale row's records file
    4. replace the run log without its stale lines          the same way, empty when none is left

The removal is idempotent: a second call finds nothing stale, because every
line the runner commits afterwards carries the run's values of those keys. A failure
after step 2 leaves rows removed and the rest for the next run: a records file
no row names is an orphan the runner removes at start, and a stale run log line
is stale on the next call too, with or without its row.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from token_table_support.config.constants import (
    CARRIAGE_RETURN,
    LINE_TERMINATOR,
    MANIFEST_FILE_NAME,
    TEXT_ENCODING,
)
from token_table_support.strict_json import decode_strict_json
from trial_support.config.run_guard_constants import (
    ALL_KEYS_ABSENT_ON_OLDER_LINES,
    ALL_SUPERSEDE_DIGEST_KEYS,
    CLAUDE_VERSION_KEY,
    NO_PROVENANCE_LINE_REASON,
    STALE_REASON_SEPARATOR,
    USER_CONFIG_DIGEST_KEY,
)
from trial_support.definitions import Arm, TrialRunFatal
from trial_support.manifest import (
    TrialKey,
    held_manifest_lock,
    records_relative_path,
    replace_file,
)
from trial_support.provenance import provenance_relative_path, runner_digest
from trial_support.run_inputs import RunInputs
from trial_support.treatments import arm_digest


@dataclass(frozen=True)
class StaleTrial:
    task_id: str
    trial_id: str
    reason: str


@dataclass(frozen=True)
class _ArmState:
    manifest_bytes: bytes
    all_kept_rows: list[bytes]
    all_stale: list[StaleTrial]
    provenance_bytes: bytes | None
    all_kept_lines: list[bytes]
    arm_row_count: int


def _decoded_object(line_bytes: bytes, location: str) -> dict[str, object]:
    try:
        decoded_line = decode_strict_json(
            line_bytes.decode(TEXT_ENCODING).removesuffix(LINE_TERMINATOR)
        )
    except (UnicodeDecodeError, ValueError) as error:
        raise TrialRunFatal(
            f"{location}: cannot be read as a JSON object ({error})"
        ) from error
    if not isinstance(decoded_line, dict):
        raise TrialRunFatal(f"{location}: must be a JSON object")
    return decoded_line


def _require_line_feed_only(file_bytes: bytes, display_name: str) -> None:
    if CARRIAGE_RETURN.encode(TEXT_ENCODING) in file_bytes:
        raise TrialRunFatal(
            f"{display_name}: holds a carriage return; lines must end with LF only"
        )


def _digest_reason(key: str, recorded: object, current: str) -> str | None:
    if recorded is None:
        return None if key in ALL_KEYS_ABSENT_ON_OLDER_LINES else f"no {key}"
    return None if recorded == current else f"{key} {recorded}, current {current}"


def _stale_reason(all_line_fields: dict[str, object] | None, all_current: dict[str, str]) -> str | None:
    if all_line_fields is None:
        return NO_PROVENANCE_LINE_REASON
    all_reasons = [
        _digest_reason(each_key, all_line_fields.get(each_key), each_current)
        for each_key, each_current in all_current.items()
    ]
    return STALE_REASON_SEPARATOR.join(each for each in all_reasons if each is not None) or None


def _provenance_split(
    provenance_bytes: bytes, provenance_relative: str, all_current: dict[str, str]
) -> tuple[dict[tuple[object, object], dict[str, object]], list[bytes]]:
    fields_by_trial: dict[tuple[object, object], dict[str, object]] = {}
    all_kept_lines: list[bytes] = []
    for each_number, each_line in enumerate(provenance_bytes.splitlines(keepends=True), start=1):
        each_fields = _decoded_object(each_line, f"{provenance_relative}:{each_number}")
        fields_by_trial.setdefault((each_fields.get("task_id"), each_fields.get("trial_id")), each_fields)
        if _stale_reason(each_fields, all_current) is None:
            all_kept_lines.append(each_line)
    return fields_by_trial, all_kept_lines


def _manifest_split(
    manifest_bytes: bytes,
    arm: Arm,
    fields_by_trial: dict[tuple[object, object], dict[str, object]],
    all_current: dict[str, str],
) -> tuple[list[bytes], list[StaleTrial], int]:
    all_kept_rows: list[bytes] = []
    all_stale: list[StaleTrial] = []
    arm_row_count = 0
    for each_number, each_row in enumerate(manifest_bytes.splitlines(keepends=True), start=1):
        each_fields = _decoded_object(each_row, f"{MANIFEST_FILE_NAME}:{each_number}")
        trial_key = (str(each_fields.get("task_id")), str(each_fields.get("trial_id")))
        is_arm_row = (each_fields.get("harness"), each_fields.get("arm")) == (arm.harness, arm.arm)
        arm_row_count += is_arm_row
        reason = _stale_reason(fields_by_trial.get(trial_key), all_current) if is_arm_row else None
        if reason is None:
            all_kept_rows.append(each_row)
        else:
            all_stale.append(StaleTrial(*trial_key, reason))
    return all_kept_rows, all_stale, arm_row_count


def _arm_state(eval_root: Path, arm: Arm, all_current: dict[str, str]) -> _ArmState:
    provenance_relative = provenance_relative_path(arm.harness, arm.arm)
    provenance_path = eval_root / provenance_relative
    manifest_bytes = (eval_root / MANIFEST_FILE_NAME).read_bytes()
    provenance_bytes = provenance_path.read_bytes() if provenance_path.is_file() else None
    _require_line_feed_only(manifest_bytes, MANIFEST_FILE_NAME)
    _require_line_feed_only(provenance_bytes or b"", provenance_relative)
    fields_by_trial, all_kept_lines = _provenance_split(provenance_bytes or b"", provenance_relative, all_current)
    all_kept_rows, all_stale, arm_row_count = _manifest_split(manifest_bytes, arm, fields_by_trial, all_current)
    return _ArmState(manifest_bytes, all_kept_rows, all_stale, provenance_bytes, all_kept_lines, arm_row_count)


def _current_digests(
    arm: Arm,
    account_digest: str,
    current_grader_digest: str,
    current_claude_version: str | None = None,
    current_runner_digest: str | None = None,
    current_user_config_digest: str | None = None,
) -> dict[str, str]:
    all_current = dict(
        zip(
            ALL_SUPERSEDE_DIGEST_KEYS,
            (account_digest, arm_digest(arm), current_grader_digest, current_runner_digest or runner_digest()),
            strict=True,
        )
    )
    if current_claude_version is not None:
        all_current[CLAUDE_VERSION_KEY] = current_claude_version
    if current_user_config_digest is not None:
        all_current[USER_CONFIG_DIGEST_KEY] = current_user_config_digest
    return all_current


def stale_trials(
    eval_root: Path,
    arm: Arm,
    account_digest: str,
    current_grader_digest: str,
    current_claude_version: str | None = None,
    current_runner_digest: str | None = None,
    current_user_config_digest: str | None = None,
) -> list[StaleTrial]:
    """Return the arm's stale manifest rows in manifest order, changing nothing.

    Args:
        eval_root: The eval root holding ``trials.jsonl`` and ``run_logs/``.
        arm: The arm of the run.
        account_digest: The run's pinned ``--account-digest``.
        current_grader_digest: ``provenance.grader_digest()`` of the runner.
        current_claude_version: The run's ``claude --version`` text, which
            makes a line with another ``claude_version`` stale too, or None
            to leave versions out, as the dry run does.
        current_runner_digest: The run-start ``provenance.runner_digest()``,
            or None to read it from the files on disk now.
        current_user_config_digest: The run's Claude Code user configuration
            digest, which makes a line with another ``user_config_digest``, or
            with none, stale too, or None to leave it out, as the dry run does.

    Returns:
        Each stale row's task id, trial id and every reason it is stale, joined by ``; ``.

    Raises:
        TrialRunFatal: ``trials.jsonl`` or the run log holds a carriage return
            or a line that is not a JSON object.
        OSError: A file cannot be read.
    """
    return _arm_state(
        eval_root,
        arm,
        _current_digests(
            arm,
            account_digest,
            current_grader_digest,
            current_claude_version,
            current_runner_digest,
            current_user_config_digest,
        ),
    ).all_stale


def _remove_records_files(eval_root: Path, arm: Arm, all_stale: list[StaleTrial]) -> list[str]:
    all_records = [records_relative_path(arm, each.task_id, each.trial_id) for each in all_stale]
    all_present = [each for each in all_records if (eval_root / each).is_file()]
    for each_relative in all_present:
        (eval_root / each_relative).unlink()
    return all_present


def countable_trial_count(
    eval_root: Path,
    arm: Arm,
    account_digest: str,
    current_grader_digest: str,
    current_claude_version: str | None = None,
    current_runner_digest: str | None = None,
    current_user_config_digest: str | None = None,
) -> int:
    """Return how many of the arm's manifest rows are not stale, the trials a run on these digests keeps.

    Args:
        eval_root: The eval root holding ``trials.jsonl`` and ``run_logs/``.
        arm: The arm.
        account_digest: The pinned ``--account-digest``.
        current_grader_digest: ``provenance.grader_digest()`` of the runner.
        current_claude_version: As ``stale_trials``.
        current_runner_digest: As ``stale_trials``.
        current_user_config_digest: As ``stale_trials``.

    Returns:
        The arm's row count less its ``stale_trials``.

    Raises:
        TrialRunFatal: As ``stale_trials``.
        OSError: A file cannot be read.
    """
    state = _arm_state(
        eval_root,
        arm,
        _current_digests(
            arm,
            account_digest,
            current_grader_digest,
            current_claude_version,
            current_runner_digest,
            current_user_config_digest,
        ),
    )
    return state.arm_row_count - len(state.all_stale)


def require_no_stale(
    eval_root: Path,
    all_arms: list[Arm],
    account_digest: str,
    current_grader_digest: str,
    current_claude_version: str | None = None,
    current_runner_digest: str | None = None,
    current_user_config_digest: str | None = None,
) -> None:
    """Refuse a run whose arms hold a stale record, the check a pre-registered run without a supersede makes.

    Args:
        eval_root: The eval root holding ``trials.jsonl`` and ``run_logs/``.
        all_arms: The arms of the run.
        account_digest: The pinned ``--account-digest``.
        current_grader_digest: ``provenance.grader_digest()`` of the runner.
        current_claude_version: As ``stale_trials``.
        current_runner_digest: As ``stale_trials``.
        current_user_config_digest: As ``stale_trials``.

    Raises:
        TrialRunFatal: An arm holds a stale record; the message names the
            count, the first record and its reason, and ``--supersede-stale``.
        OSError: A file cannot be read.
    """
    for each_arm in all_arms:
        all_stale = stale_trials(
            eval_root,
            each_arm,
            account_digest,
            current_grader_digest,
            current_claude_version,
            current_runner_digest,
            current_user_config_digest,
        )
        if all_stale:
            first_stale = all_stale[0]
            raise TrialRunFatal(
                f"arm {each_arm.arm} holds {len(all_stale)} records this pre-registered run would not count, such as"
                f" {first_stale.task_id} {first_stale.trial_id} ({first_stale.reason}); --supersede-stale collects them again"
            )


def remove_stale(
    eval_root: Path,
    arm: Arm,
    account_digest: str,
    current_grader_digest: str,
    current_claude_version: str | None = None,
    current_runner_digest: str | None = None,
    current_user_config_digest: str | None = None,
) -> tuple[list[StaleTrial], list[str]]:
    """Remove the arm's stale rows, their records files and every stale run log line.

    Call it only while holding the arm's run lock.

    Args:
        eval_root: The eval root holding ``trials.jsonl``, ``usage_records/`` and ``run_logs/``.
        arm: The arm of the run.
        account_digest: The run's pinned ``--account-digest``.
        current_grader_digest: ``provenance.grader_digest()`` of the runner.
        current_claude_version: As ``stale_trials``.
        current_runner_digest: As ``stale_trials``.
        current_user_config_digest: As ``stale_trials``.

    Returns:
        The removed rows, and the changed paths relative to the eval root in removal order.

    Raises:
        TrialRunFatal: As ``stale_trials``; nothing was changed.
        OSError: A file cannot be read, replaced or removed; a failed replace
            leaves that file's prior bytes.
    """
    all_current = _current_digests(
        arm,
        account_digest,
        current_grader_digest,
        current_claude_version,
        current_runner_digest,
        current_user_config_digest,
    )
    provenance_relative = provenance_relative_path(arm.harness, arm.arm)
    all_changed: list[str] = []
    with held_manifest_lock(eval_root):
        state = _arm_state(eval_root, arm, all_current)
        if state.all_stale:
            replace_file(eval_root / MANIFEST_FILE_NAME, b"".join(state.all_kept_rows))
            all_changed.append(MANIFEST_FILE_NAME)
        all_changed.extend(_remove_records_files(eval_root, arm, state.all_stale))
        kept_provenance = b"".join(state.all_kept_lines)
        if (
            state.provenance_bytes is not None
            and kept_provenance != state.provenance_bytes
        ):
            replace_file(eval_root / provenance_relative, kept_provenance)
            all_changed.append(provenance_relative)
    return state.all_stale, all_changed


def require_pinned_account(account_digest: str | None, is_direct: bool) -> str:
    """Return the pinned account a supersede compares against, or refuse an unpinned or direct run.

    Args:
        account_digest: The run's ``--account-digest``, or None.
        is_direct: Whether the run skips the broker.

    Returns:
        The pinned digest.

    Raises:
        TrialRunFatal: The run is direct or names no ``--account-digest``.
    """
    if is_direct or account_digest is None:
        raise TrialRunFatal("--supersede-stale removes records only on a brokered run pinned with --account-digest")
    return account_digest


def without_stale(inputs: RunInputs, all_stale: list[StaleTrial]) -> RunInputs:
    """Return the run's inputs as they read once the stale rows are gone.

    Args:
        inputs: One arm's inputs, as ``run_inputs.read_inputs`` read them.
        all_stale: That arm's ``stale_trials``.

    Returns:
        The inputs with the stale rows' keys left out of ``all_keys``.
    """
    all_stale_keys: set[TrialKey] = {
        (inputs.arm.harness, inputs.arm.arm, each_stale.task_id, each_stale.trial_id)
        for each_stale in all_stale
    }
    return replace(inputs, all_keys=inputs.all_keys - all_stale_keys)
