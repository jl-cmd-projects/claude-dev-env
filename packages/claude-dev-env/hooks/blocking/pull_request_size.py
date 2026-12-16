"""Refuse a pull request over 400 changed lines, or off main, whose body states no reason."""

from __future__ import annotations

import json
import shlex
import sys
from collections.abc import Iterable, Iterator, Mapping
from itertools import chain
from pathlib import Path
from typing import Any

hooks_directory = str(Path(__file__).resolve().parent.parent)
if hooks_directory not in sys.path:
    sys.path.insert(0, hooks_directory)

from blocking import followup_pr_dedupe as dedupe
from blocking.merge_review_gate_parts.folder_state import FolderState, state_after_folder_change
from blocking.pull_request_openings import (
    Opening,
    all_openings,
    diff_against_base,
    moves_branch,
    normalized_command,
    opening_from_words,
    read,
    with_named_files,
)
from hooks_constants import pull_request_size_constants as size
from hooks_constants.pull_request_openings_constants import OWN_CALL_REASON
from hooks_constants.pytest_invocation import unquoted_token


def _is_default_branch(opening: Opening) -> bool:
    all_words = [*size.ALL_DEFAULT_BRANCH_WORDS, opening.repository]
    viewed = read(filter(None, all_words), opening.folder, None) or ""
    return size.DEFAULT_BRANCH_TEXT_TEMPLATE.format(base=opening.base) in viewed


def _git_line_count_by_path(opening: Opening) -> dict[str, int]:
    numstat = diff_against_base(opening, size.ALL_NUMSTAT_WORDS)
    line_count_by_path: dict[str, int] = {}
    all_fields = iter(numstat.split(size.FIELD_END)[:-1])
    for each_record in all_fields:
        added, deleted, path = each_record.split(size.COLUMN_SEPARATOR, size.COUNT_COLUMNS)
        if not path:
            next(all_fields)
            path = next(all_fields)
        line_count_by_path[path] = 0 if added == size.BINARY_COUNT else int(added) + int(deleted)
    return line_count_by_path


def _generated_paths(all_paths: Iterable[str], folder: str | None) -> set[str]:
    top_folder = (read(size.ALL_TOP_FOLDER_WORDS, folder, None) or "").strip() or folder
    all_path_text = size.FIELD_END.join(all_paths)
    printed_records = read(size.ALL_GENERATED_CHECK_WORDS, top_folder, all_path_text) or ""
    all_fields = iter(printed_records.split(size.FIELD_END)[:-1])
    all_records = zip(all_fields, all_fields, all_fields, strict=True)
    return {path for path, _, value in all_records if value in size.ALL_GENERATED_VALUES}


def refusal_reason(
    opening: Opening, all_viewed_line_counts: Mapping[str, int] | None
) -> str | None:
    """Return why a pull request must be split or rebased before it opens, or None to let it open.

    ::

        base main, 401 lines, no reason in the body       -> OVERSIZE_REASON_TEMPLATE
        the same, body says "Over 400 lines because ..."  -> None
        base feature-a, no reason in the body             -> OTHER_BASE_REASON_TEMPLATE

    Lock files and files marked ``linguist-generated`` do not count, and a
    renamed file counts its edited lines.

    Args:
        opening: The pull request the call opens or marks ready.
        all_viewed_line_counts: GitHub's changed lines per file, or None to ask git.
    """
    if not opening.is_readable:
        return OWN_CALL_REASON
    stated_text = f"{opening.body}{size.FIELD_END}{opening.text}"
    head = opening.head or read(size.ALL_CURRENT_BRANCH_WORDS, opening.folder, None) or ""
    if head.rpartition(size.HEAD_OWNER_SEPARATOR)[2].startswith(size.RELEASE_BRANCH_PREFIX):
        return None
    if (
        opening.base not in size.ALL_TRUNK_NAMES
        and not size.BASE_REASON_PATTERN.search(stated_text)
        and not _is_default_branch(opening)
    ):
        return size.OTHER_BASE_REASON_TEMPLATE.format(base=opening.base)
    if size.SIZE_REASON_PATTERN.search(stated_text):
        return None
    line_count_by_path = all_viewed_line_counts or _git_line_count_by_path(opening)
    all_generated_paths = _generated_paths(line_count_by_path, opening.folder)
    line_count = sum(
        each_count
        for each_path, each_count in line_count_by_path.items()
        if each_path not in all_generated_paths and not size.LOCK_FILE_PATTERN.search(each_path)
    )
    if line_count <= size.TARGET_LINE_COUNT:
        return None
    return size.OVERSIZE_REASON_TEMPLATE.format(line_count=line_count)


def _all_ready_reasons(command: str, folder: str | None) -> Iterator[str | None]:
    state = FolderState(folder, True)
    all_seen: list[list[str]] = []
    for each_segment in dedupe.all_command_segments(size.REDIRECT_PATTERN.sub("", command)):
        state = state_after_folder_change(each_segment, state)
        ready_text = shlex.join(unquoted_token(each) for each in each_segment if each != ")")
        all_selectors = dedupe.all_pull_request_argument_lists(ready_text, size.ALL_READY_WORDS, "")
        selector = next(all_selectors, [size.UNDO_OPTION])
        if selector in all_seen or size.UNDO_OPTION in selector or not state.is_followed:
            continue
        all_seen.append(selector)
        if moves_branch(command):
            yield OWN_CALL_REASON
            return
        all_view_words = (*size.ALL_VIEW_WORDS, *selector, *size.ALL_VIEW_JSON_WORDS)
        view = read(all_view_words, state.folder, None)
        if view is not None and view.startswith(size.JSON_OBJECT_START):
            text = with_named_files(command, state.folder)
            yield _viewed_reason(json.loads(view), state.folder, text)


def _viewed_reason(all_fields: dict[str, Any], folder: str | None, text: str) -> str | None:
    line_count_by_path = {
        each_file["path"]: each_file["additions"] + each_file["deletions"]
        for each_file in all_fields["files"]
    }
    repository = size.URL_REPOSITORY_PATTERN.findall(all_fields["url"])[0]
    base, head, body = (all_fields[each_key] for each_key in size.ALL_VIEWED_KEYS)
    all_line_count = all_fields["additions"] + all_fields["deletions"]
    line_count_by_path[size.UNLISTED_NAME] = all_line_count - sum(line_count_by_path.values())
    opening = Opening(repository, base, head, "", body, text, folder)
    return refusal_reason(opening, line_count_by_path)


def oversize_or_base_reason(all_payload_fields: Mapping[str, object]) -> str | None:
    """Return the first reason a pull request this tool call opens or marks ready must wait, or None."""
    working_directory = all_payload_fields.get("cwd")
    folder = working_directory if isinstance(working_directory, str) else None
    all_opened_reasons = (
        refusal_reason(each_opening, None) for each_opening in all_openings(all_payload_fields)
    )
    all_ready_reasons = _all_ready_reasons(normalized_command(all_payload_fields), folder)
    return next(filter(None, chain(all_opened_reasons, all_ready_reasons)), None)


def main(all_arguments: list[str]) -> int:
    """Check the create whose arguments these are, for callers outside the PreToolUse gate."""
    reason = refusal_reason(opening_from_words(all_arguments, None, ""), None)
    if reason is not None:
        sys.stderr.write(reason + "\n")
    return int(reason is not None)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
