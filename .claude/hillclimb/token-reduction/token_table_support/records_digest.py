"""Digest the exact bytes a table was built from, so any byte change in a read file changes the table.

Each part is a label and the bytes behind it. Parts sort by label, and each one
feeds SHA-256 as its label, a newline, its byte length, a newline, then the
bytes::

    usage_records/h/a/task/t1.jsonl\\n183\\n{"message_id": ...}\\n

The readers refuse a carriage return in any line before a digest is taken, so
a CRLF copy of a file is refused outright and never digests as its LF original.

``results.md`` digests ``trials.jsonl``, every records file and every arm's
provenance log. A comparison section digests only its two arms: each row's
manifest line, labelled ``trials.jsonl#<records path>``, each records file and
both provenance logs, so trials of a third arm leave the section unchanged.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from pathlib import Path

from token_table_support.config.constants import (
    LINE_TERMINATOR,
    MANIFEST_FILE_NAME,
    MANIFEST_LINE_LABEL_SEPARATOR,
    TEXT_ENCODING,
)
from token_table_support.provenance_log import provenance_log_path
from token_table_support.records import TableBuildRunFatal, TrialRow


def read_part(root: Path, relative_name: str) -> tuple[str, bytes]:
    """Read one file under the eval root as a digest part labelled by its relative path.

    Args:
        root: Eval root.
        relative_name: The file's path relative to the eval root, forward slashes.

    Returns:
        The label and the file's bytes.

    Raises:
        TableBuildRunFatal: The file cannot be read.
    """
    try:
        return relative_name, (root / relative_name).read_bytes()
    except OSError as error:
        raise TableBuildRunFatal(
            f"{relative_name}: cannot be read ({error.strerror})"
        ) from error


def digest_parts(all_parts: Iterable[tuple[str, bytes]]) -> str:
    """Return the SHA-256 hex digest over labelled parts in label order.

    Args:
        all_parts: Label and bytes pairs; labels must be distinct.

    Returns:
        64 lowercase hex digits.
    """
    hasher = hashlib.sha256()
    for each_label, each_bytes in sorted(all_parts):
        hasher.update(
            each_label.encode(TEXT_ENCODING) + LINE_TERMINATOR.encode(TEXT_ENCODING)
        )
        hasher.update(
            str(len(each_bytes)).encode(TEXT_ENCODING)
            + LINE_TERMINATOR.encode(TEXT_ENCODING)
        )
        hasher.update(each_bytes)
    return hasher.hexdigest()


def table_records_digest(root: Path, all_trials: Sequence[TrialRow]) -> str:
    """Digest every file ``results.md`` is built from.

    Args:
        root: Eval root.
        all_trials: Manifest rows from ``load_trials``.

    Returns:
        The digest over ``trials.jsonl``, every records file a row names and
        every arm's provenance log that exists.

    Raises:
        TableBuildRunFatal: A file cannot be read.
    """
    all_parts = [read_part(root, MANIFEST_FILE_NAME)]
    all_parts.extend(read_part(root, each_trial.usage_records) for each_trial in all_trials)
    all_parts.extend(_provenance_parts(root, {(each.harness, each.arm) for each in all_trials}))
    return digest_parts(all_parts)


def arm_pair_records_digest(root: Path, all_pair_trials: Sequence[TrialRow]) -> str:
    """Digest every byte one comparison is built from.

    Args:
        root: Eval root.
        all_pair_trials: The manifest rows of the baseline and the treatment arm.

    Returns:
        The digest over each row's manifest line, each row's records file and
        both arms' provenance logs that exist.

    Raises:
        TableBuildRunFatal: A file cannot be read.
    """
    all_parts = [
        (f"{MANIFEST_FILE_NAME}{MANIFEST_LINE_LABEL_SEPARATOR}{each.usage_records}", each.line_text.encode(TEXT_ENCODING))
        for each in all_pair_trials
    ]
    all_parts.extend(read_part(root, each.usage_records) for each in all_pair_trials)
    all_parts.extend(_provenance_parts(root, {(each.harness, each.arm) for each in all_pair_trials}))
    return digest_parts(all_parts)


def _provenance_parts(root: Path, all_arm_keys: set[tuple[str, str]]) -> list[tuple[str, bytes]]:
    all_log_names = [provenance_log_path(each_harness, each_arm) for each_harness, each_arm in sorted(all_arm_keys)]
    return [read_part(root, each_name) for each_name in all_log_names if (root / each_name).is_file()]
