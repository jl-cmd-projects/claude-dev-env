"""Parse and validate the trial manifest and its usage records files.

Every check fails closed with ``TableBuildRunFatal``, whose message starts with
the offending path relative to the eval root::

    {"message_id": "msg_a", "model": "m", ...}         request record
    {"message_id": "modelusage.h", "model": "h", ...}  aggregate: in token sums, never a request
    a file of aggregate records only                    refused
    manifest model on no request record                 refused, listing every model seen

Lines decode through ``strict_json.decode_strict_json_line``, which refuses a
carriage return anywhere in a line. Identifiers follow the extractor's grammar.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from token_table_support.config.constants import (
    ALL_GRADED_OUTCOMES,
    ALL_MANIFEST_KEYS,
    ALL_RECORD_KEYS,
    DIGIT_RUN_PATTERN,
    IDENTIFIER_PATTERN,
    IDENTIFIER_RULE,
    LINE_TERMINATOR,
    MANIFEST_FILE_NAME,
    MAXIMUM_TOKEN_COUNT,
    MODEL_LIST_SEPARATOR,
    MODEL_USAGE_RECORD_PREFIX,
    POSIX_SEPARATOR,
    RECORDS_DIRECTORY_NAME,
    RECORDS_SUFFIX,
    TEXT_ENCODING,
    UNSET_EFFORT_CELL,
)
from token_table_support.strict_json import decode_strict_json_line


class TableBuildRunFatal(ValueError):
    """Stop the whole build when an input file cannot be trusted."""


@dataclass(frozen=True)
class TrialRow:
    harness: str
    arm: str
    task_id: str
    trial_id: str
    model: str
    reasoning_effort: str | None
    outcome: str | None
    has_final_usage: bool
    usage_records: str
    manifest_line: int
    line_text: str

    @property
    def location(self) -> str:
        return f"{MANIFEST_FILE_NAME}:{self.manifest_line}"


@dataclass(frozen=True)
class UsageRecord:
    message_id: str
    model: str
    uncached_input_tokens: int
    cache_write_tokens: int
    cache_read_tokens: int
    generated_tokens: int

    @property
    def is_aggregate(self) -> bool:
        return self.message_id.startswith(MODEL_USAGE_RECORD_PREFIX)


def trial_order_key(trial: TrialRow) -> tuple[str, tuple[tuple[str, int], ...], str]:
    """Return a sort key that orders trials by task, then trial id with digit runs compared as numbers.

    Args:
        trial: A manifest row.

    Returns:
        A key under which ``t2`` sorts before ``t10``; the trial id text breaks ties such as ``t01`` and ``t1``.
    """
    all_pieces = re.split(DIGIT_RUN_PATTERN, trial.trial_id)
    natural_parts = tuple(
        (each_piece, int(each_digits) if each_digits else -1)
        for each_piece, each_digits in zip(all_pieces[::2], [*all_pieces[1::2], ""])
    )
    return (trial.task_id, natural_parts, trial.trial_id)


def read_utf8_text(file_path: Path, display_name: str) -> str:
    """Read a whole file as UTF-8 text.

    Args:
        file_path: File to read.
        display_name: Path shown in error messages, relative to the eval root.

    Returns:
        The decoded text.

    Raises:
        TableBuildRunFatal: The file cannot be read or is not UTF-8.
    """
    try:
        return file_path.read_bytes().decode(TEXT_ENCODING)
    except UnicodeDecodeError as error:
        raise TableBuildRunFatal(f"{display_name}: not UTF-8 text") from error
    except OSError as error:
        raise TableBuildRunFatal(f"{display_name}: cannot be read ({error.strerror})") from error


def _framed_lines(file_text: str) -> list[str]:
    if not file_text:
        return []
    all_lines = file_text.split(LINE_TERMINATOR)
    if file_text.endswith(LINE_TERMINATOR):
        all_lines.pop()
    return all_lines


def read_json_lines(file_path: Path, display_name: str) -> list[tuple[int, str, object]]:
    """Read a committed JSONL file line by line through the strict line decoder.

    Args:
        file_path: File to read.
        display_name: Path shown in error messages, relative to the eval root.

    Returns:
        Each line's number from 1, its text without the newline, and its decoded value.

    Raises:
        TableBuildRunFatal: The file cannot be read, is not UTF-8, or a line
            holds a carriage return or is not strict JSON.
    """
    all_parsed: list[tuple[int, str, object]] = []
    for each_line_number, each_line in enumerate(_framed_lines(read_utf8_text(file_path, display_name)), start=1):
        try:
            all_parsed.append((each_line_number, each_line, decode_strict_json_line(each_line)))
        except ValueError as error:
            raise TableBuildRunFatal(f"{display_name}:{each_line_number}: malformed JSON ({error})") from error
    return all_parsed


def _require_keys(candidate: object, all_expected_keys: frozenset[str], location: str) -> dict[str, object]:
    if not isinstance(candidate, dict):
        raise TableBuildRunFatal(f"{location}: line must be a JSON object")
    if set(candidate) != all_expected_keys:
        raise TableBuildRunFatal(
            f"{location}: keys must be {sorted(all_expected_keys)}, got {sorted(map(str, candidate))}"
        )
    return candidate


def _require_identifier(all_fields: dict[str, object], field_name: str, location: str) -> str:
    field_entry = all_fields[field_name]
    if not isinstance(field_entry, str) or not IDENTIFIER_PATTERN.fullmatch(field_entry):
        raise TableBuildRunFatal(
            f"{location}: {field_name} must match {IDENTIFIER_RULE}, got {field_entry!r}"
        )
    return field_entry


def _require_count(all_fields: dict[str, object], field_name: str, location: str) -> int:
    field_entry = all_fields[field_name]
    if isinstance(field_entry, bool) or not isinstance(field_entry, int) or not 0 <= field_entry <= MAXIMUM_TOKEN_COUNT:
        raise TableBuildRunFatal(
            f"{location}: {field_name} must be an integer from 0 to {MAXIMUM_TOKEN_COUNT}, got {field_entry!r}"
        )
    return field_entry


def _require_effort(all_fields: dict[str, object], location: str) -> str | None:
    if all_fields["reasoning_effort"] is None:
        return None
    reasoning_effort = _require_identifier(all_fields, "reasoning_effort", location)
    if reasoning_effort.casefold() == UNSET_EFFORT_CELL.casefold():
        raise TableBuildRunFatal(f"{location}: reasoning_effort {UNSET_EFFORT_CELL!r} is reserved; use null")
    return reasoning_effort


def _require_outcome(all_fields: dict[str, object], location: str) -> str | None:
    outcome = all_fields["outcome"]
    if outcome is None:
        return None
    if not isinstance(outcome, str) or outcome not in ALL_GRADED_OUTCOMES:
        raise TableBuildRunFatal(f'{location}: outcome must be "pass", "fail" or null, got {outcome!r}')
    return outcome


def _require_final_flag(all_fields: dict[str, object], location: str) -> bool:
    flag = all_fields["output_tokens_final"]
    if not isinstance(flag, bool):
        raise TableBuildRunFatal(f"{location}: output_tokens_final must be a JSON boolean, got {flag!r}")
    return flag


def _parse_manifest_row(candidate: object, line_number: int, line_text: str) -> TrialRow:
    location = f"{MANIFEST_FILE_NAME}:{line_number}"
    all_fields = _require_keys(candidate, ALL_MANIFEST_KEYS, location)
    harness = _require_identifier(all_fields, "harness", location)
    arm = _require_identifier(all_fields, "arm", location)
    task_id = _require_identifier(all_fields, "task_id", location)
    trial_id = _require_identifier(all_fields, "trial_id", location)
    canonical_path = POSIX_SEPARATOR.join((RECORDS_DIRECTORY_NAME, harness, arm, task_id, trial_id + RECORDS_SUFFIX))
    if all_fields["usage_records"] != canonical_path:
        raise TableBuildRunFatal(
            f"{location}: usage_records must be {canonical_path!r}, got {all_fields['usage_records']!r}"
        )
    return TrialRow(
        harness=harness,
        arm=arm,
        task_id=task_id,
        trial_id=trial_id,
        model=_require_identifier(all_fields, "model", location),
        reasoning_effort=_require_effort(all_fields, location),
        outcome=_require_outcome(all_fields, location),
        has_final_usage=_require_final_flag(all_fields, location),
        usage_records=canonical_path,
        manifest_line=line_number,
        line_text=line_text,
    )


def _require_case_distinct(trial: TrialRow, all_first_spellings_by_folded_prefix: dict[str, tuple[str, str]]) -> None:
    all_components = (trial.harness, trial.arm, trial.task_id, trial.trial_id)
    for each_depth in range(1, len(all_components) + 1):
        spelling = POSIX_SEPARATOR.join(all_components[:each_depth])
        first_spelling, first_location = all_first_spellings_by_folded_prefix.setdefault(
            spelling.casefold(), (spelling, trial.location)
        )
        if first_spelling != spelling:
            raise TableBuildRunFatal(
                f"{trial.location}: {spelling!r} differs only in letter case from {first_spelling!r}"
                f" at {first_location}"
            )


def load_trials(root: Path) -> list[TrialRow]:
    """Read and validate the trial manifest.

    Args:
        root: Eval root holding ``trials.jsonl``.

    Returns:
        Manifest rows in file order.

    Raises:
        TableBuildRunFatal: The manifest is missing or malformed, repeats a trial
            key, or holds two harnesses, ``(harness, arm)`` pairs, task folders
            or trial keys that differ only in letter case.
    """
    manifest_path = root / MANIFEST_FILE_NAME
    if not manifest_path.is_file():
        raise TableBuildRunFatal(f"{MANIFEST_FILE_NAME}: manifest file is missing")
    all_trials: list[TrialRow] = []
    first_location_by_path: dict[str, str] = {}
    all_first_spellings_by_folded_prefix: dict[str, tuple[str, str]] = {}
    for each_line_number, each_line_text, each_candidate in read_json_lines(manifest_path, MANIFEST_FILE_NAME):
        trial = _parse_manifest_row(each_candidate, each_line_number, each_line_text)
        if trial.usage_records in first_location_by_path:
            raise TableBuildRunFatal(
                f"{trial.location}: duplicate trial key {[trial.harness, trial.arm, trial.task_id, trial.trial_id]},"
                f" first seen at {first_location_by_path[trial.usage_records]}"
            )
        _require_case_distinct(trial, all_first_spellings_by_folded_prefix)
        first_location_by_path[trial.usage_records] = trial.location
        all_trials.append(trial)
    return all_trials


def _parse_record(candidate: object, location: str) -> UsageRecord:
    all_fields = _require_keys(candidate, ALL_RECORD_KEYS, location)
    return UsageRecord(
        message_id=_require_identifier(all_fields, "message_id", location),
        model=_require_identifier(all_fields, "model", location),
        uncached_input_tokens=_require_count(all_fields, "input_tokens", location),
        cache_write_tokens=_require_count(all_fields, "cache_creation_input_tokens", location),
        cache_read_tokens=_require_count(all_fields, "cache_read_input_tokens", location),
        generated_tokens=_require_count(all_fields, "output_tokens", location),
    )


def _require_manifest_model(trial: TrialRow, all_records: Sequence[UsageRecord]) -> None:
    all_request_models = {each_record.model for each_record in all_records if not each_record.is_aggregate}
    if trial.model in all_request_models:
        return
    count_by_model = Counter(each_record.model for each_record in all_records)
    seen_models = MODEL_LIST_SEPARATOR.join(
        f"{each_model} ({count_by_model[each_model]})" for each_model in sorted(count_by_model)
    )
    raise TableBuildRunFatal(
        f"{trial.usage_records}: no request record uses manifest model {trial.model!r}"
        f" at {trial.location}; models seen: {seen_models}"
    )


def load_records(root: Path, trial: TrialRow) -> list[UsageRecord]:
    """Read and validate the usage records file one manifest row names.

    Args:
        root: Eval root holding ``usage_records/``.
        trial: Manifest row naming the file.

    Returns:
        Records in file order.

    Raises:
        TableBuildRunFatal: The file is missing, empty or malformed, repeats a
            ``message_id``, holds only ``modelusage.`` aggregate records, or
            no request record uses the manifest model.
    """
    display_name = trial.usage_records
    records_path = root / display_name
    if not records_path.is_file():
        raise TableBuildRunFatal(f"{display_name}: usage records file is missing (referenced at {trial.location})")
    all_records: list[UsageRecord] = []
    first_line_by_message_id: dict[str, int] = {}
    for each_line_number, _, each_candidate in read_json_lines(records_path, display_name):
        location = f"{display_name}:{each_line_number}"
        record = _parse_record(each_candidate, location)
        if record.message_id in first_line_by_message_id:
            raise TableBuildRunFatal(
                f"{location}: duplicate message_id {record.message_id!r},"
                f" first seen at line {first_line_by_message_id[record.message_id]}"
            )
        first_line_by_message_id[record.message_id] = each_line_number
        all_records.append(record)
    if not all_records:
        raise TableBuildRunFatal(f"{display_name}: usage records file is empty")
    if all(each_record.is_aggregate for each_record in all_records):
        raise TableBuildRunFatal(f"{display_name}: holds only {MODEL_USAGE_RECORD_PREFIX} aggregate records, no request")
    _require_manifest_model(trial, all_records)
    return all_records


def require_records_tree(root: Path, all_trials: Sequence[TrialRow]) -> None:
    """Reject symbolic links under ``usage_records/`` and files no manifest row names.

    Args:
        root: Eval root holding ``usage_records/``.
        all_trials: Manifest rows from ``load_trials``.

    Raises:
        TableBuildRunFatal: A symbolic link or an unreferenced records file is present.
    """
    records_directory = root / RECORDS_DIRECTORY_NAME
    if records_directory.is_symlink():
        raise TableBuildRunFatal(f"{RECORDS_DIRECTORY_NAME}: is a symbolic link")
    if not records_directory.is_dir():
        return
    all_referenced = {each_trial.usage_records for each_trial in all_trials}
    for each_path in sorted(records_directory.rglob("*")):
        relative_name = each_path.relative_to(root).as_posix()
        if each_path.is_symlink():
            raise TableBuildRunFatal(f"{relative_name}: is a symbolic link")
        if each_path.is_file() and relative_name not in all_referenced:
            raise TableBuildRunFatal(f"{relative_name}: records file has no manifest row in {MANIFEST_FILE_NAME}")
