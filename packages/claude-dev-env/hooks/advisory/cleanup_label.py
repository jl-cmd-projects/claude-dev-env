#!/usr/bin/env python3
"""PostToolUse hook: label a pull request whose commits hold a cleanup record.

``cleanup_push_gate.py write-record`` stores the repository and commit a cleanup
ran on. After a shell command that names ``gh``, ``push`` or ``pull_request``,
or a GitHub MCP pull request creation, this hook asks GitHub which pull request
holds that commit. It adds the ``cleanup: ran`` label and writes the pull
request URL back into the record::

    {"commit": "4f1c...", "repository": "acme/widgets", "mode": "full-mode",
     "labeled_pull_request": "https://github.com/acme/widgets/pull/42"}

The commit finds the pull request, so GitHub must hold the recorded commit. A
commit remade by an amend, a rebase or ``push-as-app.yml`` needs a new record.
When several pull requests hold it, the lowest numbered open one gets the label.
A record with no pull request yet stays pending for a week. Each call checks the
three pending records that waited longest since their last check. A refused label
is reported once and retried. This hook never blocks.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from operator import itemgetter
from pathlib import Path

_hooks_root_directory = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(_hooks_root_directory), str(_hooks_root_directory / "git-hooks")]

from atomic_file_writer import write_text_atomically
from git_hooks_constants.cleanup_push_gate_constants import (
    ALL_DEFAULT_RECORD_SUBPATH,
    JSON_INDENT_SPACES,
)
from hooks_constants.atomic_file_writer_constants import ATOMIC_WRITE_TEMPORARY_SUFFIX
from hooks_constants.cleanup_label_constants import (
    CLEANUP_LABEL_FIELD,
    COMMIT_PULLS_ENDPOINT_TEMPLATE,
    GH_API_TIMEOUT_SECONDS,
    ISSUE_LABELS_ENDPOINT_TEMPLATE,
    LABEL_ADDED_TEMPLATE,
    LABEL_ERROR_KEY,
    LABEL_REFUSED_TEMPLATE,
    LABELED_PULL_REQUEST_KEY,
    MAXIMUM_PENDING_RECORD_AGE_SECONDS,
    MAXIMUM_RECORDS_PER_CALL,
    NOTE_SEPARATOR,
    PULL_REQUEST_COMMAND_PATTERN,
    RECORD_FILE_GLOB,
    RECORDED_AT_FORMAT,
)
from hooks_constants.owned_pr_review_loop_constants import (
    ALL_SHELL_COMMAND_INPUT_KEYS,
    ALL_SHELL_TOOL_NAMES,
)
from hooks_constants.post_tool_use_context import write_post_tool_use_context_to_stdout
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.subprocess_window import hidden_window_creation_flags


def _may_change_pull_requests(all_payload_fields: dict[str, object]) -> bool:
    if all_payload_fields.get("tool_name") not in ALL_SHELL_TOOL_NAMES:
        return True
    tool_input = all_payload_fields.get("tool_input")
    return isinstance(tool_input, dict) and any(
        PULL_REQUEST_COMMAND_PATTERN.search(str(tool_input.get(each_key) or ""))
        for each_key in ALL_SHELL_COMMAND_INPUT_KEYS
    )


def _run_gh_api(*all_arguments: str) -> tuple[list[dict[str, object]] | None, str]:
    try:
        completed = subprocess.run(
            ["gh", "api", *all_arguments],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=GH_API_TIMEOUT_SECONDS,
            check=False,
            creationflags=hidden_window_creation_flags(),
        )
        if completed.returncode != 0:
            return None, completed.stderr.strip()
        return json.loads(completed.stdout), ""
    except (OSError, ValueError, subprocess.TimeoutExpired) as gh_error:
        return None, str(gh_error)


def _pending_record(record_path: Path) -> dict[str, object] | None:
    try:
        record = json.loads(record_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    oldest_recorded_at = time.strftime(
        RECORDED_AT_FORMAT, time.gmtime(time.time() - MAXIMUM_PENDING_RECORD_AGE_SECONDS)
    )
    is_pending = (
        isinstance(record, dict)
        and record.get("repository")
        and record.get("commit")
        and LABELED_PULL_REQUEST_KEY not in record
        and str(record.get("recorded_at") or "") > oldest_recorded_at
    )
    return record if is_pending else None


def _save_record(record_path: Path, all_record_fields: dict[str, object]) -> None:
    write_text_atomically(
        record_path,
        json.dumps(all_record_fields, indent=JSON_INDENT_SPACES) + "\n",
        "utf-8",
        record_path.stem,
        ATOMIC_WRITE_TEMPORARY_SUFFIX,
        False,
    )


def _label_from_record(record_path: Path, all_record_fields: dict[str, object]) -> str | None:
    os.utime(record_path)
    repository = all_record_fields["repository"]
    all_pull_requests, _ = _run_gh_api(
        COMMIT_PULLS_ENDPOINT_TEMPLATE.format(
            repository=repository, commit=all_record_fields["commit"]
        )
    )
    if not all_pull_requests:
        return None
    all_open_pull_requests = [each for each in all_pull_requests if each["state"] == "open"]
    pull_request = min(all_open_pull_requests or all_pull_requests, key=itemgetter("number"))
    url = pull_request["html_url"]
    added_labels, label_error = _run_gh_api(
        ISSUE_LABELS_ENDPOINT_TEMPLATE.format(repository=repository, number=pull_request["number"]),
        "-f",
        CLEANUP_LABEL_FIELD,
    )
    if added_labels is None:
        if all_record_fields.get(LABEL_ERROR_KEY) == label_error:
            return None
        _save_record(record_path, {**all_record_fields, LABEL_ERROR_KEY: label_error})
        return LABEL_REFUSED_TEMPLATE.format(url=url, error=label_error)
    all_record_fields.pop(LABEL_ERROR_KEY, None)
    _save_record(record_path, {**all_record_fields, LABELED_PULL_REQUEST_KEY: url})
    return LABEL_ADDED_TEMPLATE.format(url=url, record=record_path)


def main() -> None:
    """Label the pull request of every pending cleanup record and report each label."""
    hook_payload = read_hook_input_dictionary_from_stdin()
    if hook_payload is None or not _may_change_pull_requests(hook_payload):
        return
    all_record_paths = Path.home().joinpath(*ALL_DEFAULT_RECORD_SUBPATH).glob(RECORD_FILE_GLOB)
    all_pending = [
        (each_path, record)
        for each_path in all_record_paths
        if (record := _pending_record(each_path))
    ]
    all_pending.sort(key=lambda each_pending: each_pending[0].stat().st_mtime)
    all_notes = [_label_from_record(*each) for each in all_pending[:MAXIMUM_RECORDS_PER_CALL]]
    if joined_notes := NOTE_SEPARATOR.join(filter(None, all_notes)):
        write_post_tool_use_context_to_stdout(joined_notes)


if __name__ == "__main__":
    main()
