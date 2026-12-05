#!/usr/bin/env python3
"""Count reasoning-extraction safeguard flags per session, before and after a change.

The model's safeguard stops a turn with the detail ``reasoning_extraction``
when a request exposes the model's thinking. Each stop leaves an assistant
record in the session transcript, with the synthetic model or the API-error
mark, whose text holds that detail. This script
counts those records in the window before a change time and in the window after
it, for the turns that ran a chosen model::

    python reasoning_extraction_counts.py --changed-at 2026-12-08
    before  after  session
         3      0  4f2a...
    sessions active in the windows: 1 flagged of 12 fable sessions; flags 3 before, 0 after (7 days each side of 2026-12-08)

``--changed-at`` takes a date or an ISO timestamp. A value with no offset is
read as UTC. A flag counts under the chosen model when the assistant turn
before it names that model, or the first named turn when the flag comes first.
Only top-level session transcripts are read. A turn or flag record that two
transcripts share counts once, in the first transcript in path order (project folder, then file name). A transcript that cannot be
read is named on stderr and skipped. The script reads transcripts only and
writes nothing.
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from dev_env_scripts_constants.reasoning_extraction_counts_constants import (
    API_ERROR_KEY,
    ASSISTANT_RECORD_TYPE,
    BAD_DATE_TEMPLATE,
    CONTENT_KEY,
    DECODE_ERROR_POLICY,
    DEFAULT_MODEL_SUBSTRING,
    DEFAULT_PROJECTS_RELATIVE_PATH,
    DEFAULT_WINDOW_DAYS,
    EXIT_BAD_INPUT,
    EXIT_OK,
    FLAG_DETAIL_TEXT,
    HEADER_LINE,
    LINE_END,
    MAXIMUM_WINDOW_DAYS,
    MESSAGE_KEY,
    MINIMUM_WINDOW_DAYS,
    MISSING_DIRECTORY_TEMPLATE,
    MODEL_KEY,
    RECORD_ID_KEY,
    RECORD_TYPE_KEY,
    SESSION_LINE_TEMPLATE,
    SESSION_NAME_STRIP_PATTERN,
    SYNTHETIC_MODEL_PREFIX,
    TEXT_BLOCK_TYPE,
    TEXT_KEY,
    TIMESTAMP_KEY,
    TOTAL_LINE_TEMPLATE,
    TRANSCRIPT_GLOB,
    UNREADABLE_TEMPLATE,
    UTC_OFFSET_SUFFIX,
    UTF8_ENCODING,
    WINDOW_DAYS_TEMPLATE,
    WINDOW_RANGE_TEMPLATE,
    ZULU_SUFFIX,
)


@dataclass
class SessionRecords:
    """The model-turn times and flag times of one session transcript."""

    session_name: str
    all_model_times: list[datetime.datetime] = field(default_factory=list)
    all_flag_times: list[datetime.datetime] = field(default_factory=list)


@dataclass
class ReportTotals:
    """The counts the report prints after the per-session lines."""

    before_count: int = 0
    after_count: int = 0
    flagged_sessions: int = 0
    active_sessions: int = 0


def _record_time(all_record_fields: dict[str, object]) -> datetime.datetime | None:
    timestamp_text = all_record_fields.get(TIMESTAMP_KEY)
    if not isinstance(timestamp_text, str):
        return None
    return _moment_from_text(timestamp_text)


def _moment_from_text(moment_text: str) -> datetime.datetime | None:
    try:
        parsed_time = datetime.datetime.fromisoformat(
            moment_text.replace(ZULU_SUFFIX, UTC_OFFSET_SUFFIX)
        )
    except ValueError:
        return None
    if parsed_time.tzinfo is None:
        return parsed_time.replace(tzinfo=datetime.timezone.utc)
    return parsed_time


def _record_model(all_record_fields: dict[str, object]) -> str:
    message = all_record_fields.get(MESSAGE_KEY)
    if not isinstance(message, dict):
        return ""
    model_name = message.get(MODEL_KEY)
    return model_name if isinstance(model_name, str) else ""


def _assistant_text(all_record_fields: dict[str, object]) -> str:
    if all_record_fields.get(RECORD_TYPE_KEY) != ASSISTANT_RECORD_TYPE:
        return ""
    message = all_record_fields.get(MESSAGE_KEY)
    all_content = message.get(CONTENT_KEY) if isinstance(message, dict) else None
    if isinstance(all_content, str):
        return all_content
    if not isinstance(all_content, list):
        return ""
    return LINE_END.join(
        each_block.get(TEXT_KEY, "")
        for each_block in all_content
        if isinstance(each_block, dict)
        and each_block.get(RECORD_TYPE_KEY) == TEXT_BLOCK_TYPE
        and isinstance(each_block.get(TEXT_KEY), str)
    )


def _parsed_record(transcript_line: str) -> dict[str, object] | None:
    try:
        parsed_line = json.loads(transcript_line)
    except json.JSONDecodeError:
        return None
    return parsed_line if isinstance(parsed_line, dict) else None


def _record_is_model_turn(all_record_fields: dict[str, object], model_substring: str) -> bool:
    model_name = _record_model(all_record_fields)
    return (
        all_record_fields.get(RECORD_TYPE_KEY) == ASSISTANT_RECORD_TYPE
        and not model_name.startswith(SYNTHETIC_MODEL_PREFIX)
        and model_substring in model_name.lower()
    )


def _model_after_record(all_record_fields: dict[str, object], current_model: str) -> str:
    model_name = _record_model(all_record_fields)
    is_named_turn = (
        all_record_fields.get(RECORD_TYPE_KEY) == ASSISTANT_RECORD_TYPE
        and model_name
        and not model_name.startswith(SYNTHETIC_MODEL_PREFIX)
    )
    return model_name.lower() if is_named_turn else current_model


def _is_safeguard_stop(all_record_fields: dict[str, object]) -> bool:
    is_synthetic = _record_model(all_record_fields).startswith(SYNTHETIC_MODEL_PREFIX)
    return is_synthetic or all_record_fields.get(API_ERROR_KEY) is True


def _is_unseen(all_record_fields: dict[str, object], all_seen_record_ids: set[str]) -> bool:
    record_id = all_record_fields.get(RECORD_ID_KEY)
    return not (isinstance(record_id, str) and record_id in all_seen_record_ids)


def _is_flag_record(all_record_fields: dict[str, object]) -> bool:
    return FLAG_DETAIL_TEXT in _assistant_text(all_record_fields) and _is_safeguard_stop(
        all_record_fields
    )


def _remember_record(all_record_fields: dict[str, object], all_seen_record_ids: set[str]) -> None:
    record_id = all_record_fields.get(RECORD_ID_KEY)
    if isinstance(record_id, str):
        all_seen_record_ids.add(record_id)


def _timed_records(transcript_text: str) -> list[tuple[datetime.datetime, dict[str, object]]]:
    all_timed_records = []
    for each_line in transcript_text.splitlines():
        all_record_fields = _parsed_record(each_line)
        record_time = _record_time(all_record_fields) if all_record_fields is not None else None
        if all_record_fields is not None and record_time is not None:
            all_timed_records.append((record_time, all_record_fields))
    return all_timed_records


def _first_named_model(all_timed_records: list[tuple[datetime.datetime, dict[str, object]]]) -> str:
    all_names = (_model_after_record(each_fields, "") for _, each_fields in all_timed_records)
    return next((each_name for each_name in all_names if each_name), "")


def read_session(
    transcript_path: Path, model_substring: str, all_seen_record_ids: set[str] | None = None
) -> SessionRecords:
    """Read one transcript for its chosen-model turn times and its flag record times.

    A flag that comes before any named turn takes the model of the first named turn.

    Args:
        transcript_path: The session transcript, one JSON record per line.
        model_substring: Lower-case text a model name must hold for a turn to count.
        all_seen_record_ids: Record ids of turns and flags already counted from other
            transcripts; this call adds the ids it counts.

    Returns:
        The session name, the time of every unseen assistant turn that named the
        model, and the time of every unseen flag record under that model. A flag
        under the model is one that follows a turn of that model, or one that
        comes before every named turn when the first named turn is that model.
    """
    session = SessionRecords(SESSION_NAME_STRIP_PATTERN.sub("", transcript_path.name))
    all_record_ids = all_seen_record_ids if all_seen_record_ids is not None else set()
    transcript_text = transcript_path.read_text(encoding=UTF8_ENCODING, errors=DECODE_ERROR_POLICY)
    all_timed_records = _timed_records(transcript_text)
    current_model = _first_named_model(all_timed_records)
    for each_time, each_fields in all_timed_records:
        current_model = _model_after_record(each_fields, current_model)
        is_unseen = _is_unseen(each_fields, all_record_ids)
        is_counted_turn = is_unseen and _record_is_model_turn(each_fields, model_substring)
        is_counted_flag = (
            is_unseen and _is_flag_record(each_fields) and model_substring in current_model
        )
        if is_counted_turn:
            session.all_model_times.append(each_time)
        if is_counted_flag:
            session.all_flag_times.append(each_time)
        if is_counted_turn or is_counted_flag:
            _remember_record(each_fields, all_record_ids)
    return session


def count_in_windows(
    all_flag_times: list[datetime.datetime], changed_at: datetime.datetime, window_days: int
) -> tuple[int, int]:
    """Count the flags in the window before the change and the window after it.

    Args:
        all_flag_times: The timestamps of the flag records of one session.
        changed_at: The moment the change took effect.
        window_days: The length of each window in days.

    Returns:
        The count in the window that ends at ``changed_at`` and the count in the
        window that starts there.
    """
    window = datetime.timedelta(days=window_days)
    before_count = sum(
        1 for each_time in all_flag_times if changed_at - window <= each_time < changed_at
    )
    after_count = sum(
        1 for each_time in all_flag_times if changed_at <= each_time < changed_at + window
    )
    return before_count, after_count


def _window_days(days_text: str) -> int:
    try:
        window_days = int(days_text)
    except ValueError:
        raise argparse.ArgumentTypeError(WINDOW_DAYS_TEMPLATE.format(value=days_text)) from None
    if not MINIMUM_WINDOW_DAYS <= window_days <= MAXIMUM_WINDOW_DAYS:
        raise argparse.ArgumentTypeError(WINDOW_DAYS_TEMPLATE.format(value=days_text))
    return window_days


def _windows_fit(changed_at: datetime.datetime, window_days: int) -> bool:
    window = datetime.timedelta(days=window_days)
    try:
        all_edges = (changed_at - window, changed_at + window)
    except OverflowError:
        return False
    return all(isinstance(each_edge, datetime.datetime) for each_edge in all_edges)


def _argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--changed-at", required=True)
    parser.add_argument("--days", type=_window_days, default=DEFAULT_WINDOW_DAYS)
    parser.add_argument("--model", default=DEFAULT_MODEL_SUBSTRING)
    parser.add_argument(
        "--projects-dir", type=Path, default=Path.home() / DEFAULT_PROJECTS_RELATIVE_PATH
    )
    return parser


def _is_active(
    session: SessionRecords, changed_at: datetime.datetime, window_days: int
) -> bool:
    window = datetime.timedelta(days=window_days)
    return any(
        changed_at - window <= each_time < changed_at + window
        for each_time in session.all_model_times + session.all_flag_times
    )


def _write_session_lines(
    all_sessions: list[SessionRecords], changed_at: datetime.datetime, window_days: int
) -> ReportTotals:
    totals = ReportTotals()
    for each_session in all_sessions:
        before_count, after_count = count_in_windows(
            each_session.all_flag_times, changed_at, window_days
        )
        totals.before_count += before_count
        totals.after_count += after_count
        totals.active_sessions += _is_active(each_session, changed_at, window_days)
        if before_count or after_count:
            totals.flagged_sessions += 1
            sys.stdout.write(
                SESSION_LINE_TEMPLATE.format(
                    before=before_count, after=after_count, session=each_session.session_name
                )
                + LINE_END
            )
    return totals


def _read_sessions(projects_dir: Path, model_substring: str) -> list[SessionRecords]:
    all_seen_record_ids: set[str] = set()
    all_sessions: list[SessionRecords] = []
    for each_path in sorted(projects_dir.glob(TRANSCRIPT_GLOB)):
        try:
            all_sessions.append(read_session(each_path, model_substring, all_seen_record_ids))
        except OSError:
            sys.stderr.write(UNREADABLE_TEMPLATE.format(path=each_path) + LINE_END)
    return all_sessions


def run(all_arguments: list[str]) -> int:
    """Print the flag counts per session and in total for the two windows.

    Args:
        all_arguments: The command-line words after the program name.

    Returns:
        0 after the report, 2 when the change time or the projects folder is unusable.
    """
    arguments = _argument_parser().parse_args(all_arguments)
    changed_at = _moment_from_text(arguments.changed_at)
    if changed_at is None:
        sys.stderr.write(BAD_DATE_TEMPLATE.format(value=arguments.changed_at) + LINE_END)
        return EXIT_BAD_INPUT
    if not _windows_fit(changed_at, arguments.days):
        message = WINDOW_RANGE_TEMPLATE.format(value=arguments.changed_at, days=arguments.days)
        sys.stderr.write(message + LINE_END)
        return EXIT_BAD_INPUT
    if not arguments.projects_dir.is_dir():
        sys.stderr.write(MISSING_DIRECTORY_TEMPLATE.format(path=arguments.projects_dir) + LINE_END)
        return EXIT_BAD_INPUT
    all_sessions = _read_sessions(arguments.projects_dir, arguments.model.lower())
    sys.stdout.write(HEADER_LINE + LINE_END)
    totals = _write_session_lines(all_sessions, changed_at, arguments.days)
    sys.stdout.write(
        TOTAL_LINE_TEMPLATE.format(
            flagged=totals.flagged_sessions,
            sessions=totals.active_sessions,
            model=arguments.model,
            before=totals.before_count,
            after=totals.after_count,
            days=arguments.days,
            changed_at=arguments.changed_at,
        )
        + LINE_END
    )
    return EXIT_OK


def main() -> int:
    """Run the report on the command-line words."""
    return run(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
