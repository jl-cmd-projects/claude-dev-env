#!/usr/bin/env python3
"""Count reasoning-extraction safeguard flags per session, before and after a change.

The model's safeguard stops a turn with the detail ``reasoning_extraction``
when a request exposes the model's thinking. Each stop leaves a record in the
session transcript. This script counts those records in the window before a
change date and in the window after it, for the sessions that ran a chosen
model::

    python reasoning_extraction_counts.py --changed-at 2026-12-08
    before  after  session
         3      0  4f2a...
    sessions with a flag: 1 of 12 fable sessions; flags 3 before, 0 after (7 days each side of 2026-12-08)

A session counts as a chosen-model session when one of its assistant records
names that model. A flag record counts once for the window its timestamp falls
in. The script reads transcripts only and writes nothing.
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from dev_env_scripts_constants.reasoning_extraction_counts_constants import (
    BAD_DATE_TEMPLATE,
    CHANGED_AT_DATE_FORMAT,
    DECODE_ERROR_POLICY,
    DEFAULT_MODEL_SUBSTRING,
    DEFAULT_PROJECTS_RELATIVE_PATH,
    DEFAULT_WINDOW_DAYS,
    EXIT_BAD_INPUT,
    EXIT_OK,
    FLAG_DETAIL_TEXT,
    HEADER_LINE,
    LINE_END,
    MESSAGE_KEY,
    MISSING_DIRECTORY_TEMPLATE,
    MODEL_KEY,
    SESSION_LINE_TEMPLATE,
    SESSION_NAME_STRIP_PATTERN,
    TIMESTAMP_KEY,
    TOTAL_LINE_TEMPLATE,
    TRANSCRIPT_GLOB,
    UTC_OFFSET_SUFFIX,
    UTF8_ENCODING,
    ZULU_SUFFIX,
)


@dataclass
class SessionRecords:
    """The flag times and model match of one session transcript."""

    session_name: str
    did_run_model: bool = False
    all_flag_times: list[datetime.datetime] = field(default_factory=list)


@dataclass
class ReportTotals:
    """The counts the report prints after the per-session lines."""

    before_count: int = 0
    after_count: int = 0
    flagged_sessions: int = 0


def _record_time(all_record_fields: dict[str, object]) -> datetime.datetime | None:
    timestamp_text = all_record_fields.get(TIMESTAMP_KEY)
    if not isinstance(timestamp_text, str):
        return None
    try:
        parsed_time = datetime.datetime.fromisoformat(
            timestamp_text.replace(ZULU_SUFFIX, UTC_OFFSET_SUFFIX)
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


def _parsed_record(transcript_line: str) -> dict[str, object] | None:
    try:
        parsed_line = json.loads(transcript_line)
    except json.JSONDecodeError:
        return None
    return parsed_line if isinstance(parsed_line, dict) else None


def read_session(transcript_path: Path, model_substring: str) -> SessionRecords:
    """Read one transcript for its model match and its flag record times.

    Args:
        transcript_path: The session transcript, one JSON record per line.
        model_substring: Lower-case text a model name must hold for the session to count.

    Returns:
        The session name, whether an assistant record named the model, and the
        timestamp of every record that holds the flag detail.
    """
    session = SessionRecords(SESSION_NAME_STRIP_PATTERN.sub("", transcript_path.name))
    transcript_text = transcript_path.read_text(
        encoding=UTF8_ENCODING, errors=DECODE_ERROR_POLICY
    )
    for each_line in transcript_text.splitlines():
        has_flag = FLAG_DETAIL_TEXT in each_line
        has_model = model_substring in each_line.lower()
        all_record_fields = _parsed_record(each_line) if has_flag or has_model else None
        if all_record_fields is None:
            continue
        if has_model and model_substring in _record_model(all_record_fields).lower():
            session.did_run_model = True
        record_time = _record_time(all_record_fields)
        if has_flag and record_time is not None:
            session.all_flag_times.append(record_time)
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


def _argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--changed-at", required=True)
    parser.add_argument("--days", type=int, default=DEFAULT_WINDOW_DAYS)
    parser.add_argument("--model", default=DEFAULT_MODEL_SUBSTRING)
    parser.add_argument(
        "--projects-dir", type=Path, default=Path.home() / DEFAULT_PROJECTS_RELATIVE_PATH
    )
    return parser


def _write_session_lines(
    all_model_sessions: list[SessionRecords], changed_at: datetime.datetime, window_days: int
) -> ReportTotals:
    totals = ReportTotals()
    for each_session in all_model_sessions:
        before_count, after_count = count_in_windows(
            each_session.all_flag_times, changed_at, window_days
        )
        totals.before_count += before_count
        totals.after_count += after_count
        if before_count or after_count:
            totals.flagged_sessions += 1
            sys.stdout.write(
                SESSION_LINE_TEMPLATE.format(
                    before=before_count, after=after_count, session=each_session.session_name
                )
                + LINE_END
            )
    return totals


def _model_sessions(projects_dir: Path, model_substring: str) -> list[SessionRecords]:
    all_sessions = [
        read_session(each_path, model_substring)
        for each_path in sorted(projects_dir.glob(TRANSCRIPT_GLOB))
    ]
    return [each_session for each_session in all_sessions if each_session.did_run_model]


def _changed_at_moment(changed_at_text: str) -> datetime.datetime | None:
    try:
        return datetime.datetime.strptime(changed_at_text, CHANGED_AT_DATE_FORMAT).replace(
            tzinfo=datetime.timezone.utc
        )
    except ValueError:
        return None


def run(all_arguments: list[str]) -> int:
    """Print the flag counts per session and in total for the two windows.

    Args:
        all_arguments: The command-line words after the program name.

    Returns:
        0 after the report, 2 when the change date or the projects folder is unusable.
    """
    arguments = _argument_parser().parse_args(all_arguments)
    changed_at = _changed_at_moment(arguments.changed_at)
    if changed_at is None:
        sys.stderr.write(BAD_DATE_TEMPLATE.format(value=arguments.changed_at) + LINE_END)
        return EXIT_BAD_INPUT
    if not arguments.projects_dir.is_dir():
        sys.stderr.write(MISSING_DIRECTORY_TEMPLATE.format(path=arguments.projects_dir) + LINE_END)
        return EXIT_BAD_INPUT
    all_model_sessions = _model_sessions(arguments.projects_dir, arguments.model.lower())
    sys.stdout.write(HEADER_LINE + LINE_END)
    totals = _write_session_lines(all_model_sessions, changed_at, arguments.days)
    sys.stdout.write(
        TOTAL_LINE_TEMPLATE.format(
            flagged=totals.flagged_sessions,
            sessions=len(all_model_sessions),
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
