"""Refuse a pull request over 400 changed lines, or off main, whose body states no reason."""

from __future__ import annotations

import json
import shlex
import sys
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

hooks_directory = str(Path(__file__).resolve().parent.parent)
if hooks_directory not in sys.path:
    sys.path.insert(0, hooks_directory)

from blocking.followup_pr_dedupe import (
    all_command_segments,
    all_pull_request_argument_lists,
    body_from_arguments,
    create_tool_fields,
    option_value,
    shell_command,
)
from blocking.gate_run_reads import ReadSlice, child_stdout
from blocking.merge_review_gate_parts.create_folders import all_placed_creates
from blocking.merge_review_gate_parts.folder_state import FolderState, state_after_folder_change
from hooks_constants import pull_request_size_constants as size
from hooks_constants.pytest_invocation import unquoted_token


@dataclass(frozen=True)
class ProposedPullRequest:
    """One pull request a call opens or marks ready.

    Attributes:
        base: The branch it names as its target, or empty for the default branch.
        head: The branch it comes from, or empty for the checkout's own.
        body: The body text, or None when the call gives none this check can read.
        folder: The checkout the call runs in, or None for the process folder.
        line_count_by_path: GitHub's changed lines per file, or None to read them from git.
    """

    base: str
    head: str
    body: str | None
    folder: str | None
    line_count_by_path: Mapping[str, int] | None = None


def _read(
    all_words: Iterable[str], folder: str | None, standard_input: str | None = None
) -> str | None:
    read_slice = ReadSlice.FOLLOWUP
    return child_stdout(
        list(all_words), size.READ_TIMEOUT_SECONDS, read_slice, folder, None, standard_input
    )


def _default_branch(folder: str | None) -> str:
    printed_reference = _read(size.ALL_DEFAULT_BRANCH_WORDS, folder) or size.TARGET_BASE
    return printed_reference.strip().removeprefix(size.ORIGIN_REFERENCE_PREFIX)


def _commit_reference(branch: str, folder: str | None) -> str | None:
    for each_reference in (size.ORIGIN_REFERENCE_PREFIX + branch, branch):
        if _read((*size.ALL_COMMIT_CHECK_WORDS, each_reference + size.COMMIT_SUFFIX), folder):
            return each_reference
    return None


def _git_line_count_by_path(proposed: ProposedPullRequest, base: str) -> dict[str, int]:
    branch = proposed.head.rpartition(size.HEAD_OWNER_SEPARATOR)[2]
    head_reference = _commit_reference(branch or size.CURRENT_HEAD_REFERENCE, proposed.folder)
    base_reference = _commit_reference(base, proposed.folder)
    all_diff_words = (*size.ALL_NUMSTAT_WORDS, f"{base_reference}...{head_reference}")
    numstat = _read(all_diff_words, proposed.folder) or ""
    line_count_by_path: dict[str, int] = {}
    all_fields = iter(numstat.split(size.FIELD_END)[:-1])
    for each_record in all_fields:
        added, deleted, path = each_record.split(size.COLUMN_SEPARATOR)
        if not path:
            next(all_fields)
            path = next(all_fields)
        line_count_by_path[path] = 0 if added == size.BINARY_COUNT else int(added) + int(deleted)
    return line_count_by_path


def _generated_paths(all_paths: Iterable[str], folder: str | None) -> set[str]:
    all_path_text = size.FIELD_END.join(all_paths)
    printed_records = _read(size.ALL_GENERATED_CHECK_WORDS, folder, all_path_text) or ""
    all_fields = iter(printed_records.split(size.FIELD_END)[:-1])
    all_records = zip(all_fields, all_fields, all_fields)
    return {
        each_path
        for each_path, _, each_value in all_records
        if each_value in size.ALL_GENERATED_VALUES
    }


def _is_lock_file(path: str) -> bool:
    name = PurePosixPath(path).name
    return name.endswith(size.LOCK_FILE_SUFFIX) or name in size.ALL_LOCK_FILE_NAMES


def refusal_reason(proposed: ProposedPullRequest) -> str | None:
    """Return why a pull request must be split or rebased before it opens, or None to let it open.

    ::

        base main, 400 lines or fewer                     -> None
        base main, 401 lines, no reason in the body       -> OVERSIZE_REASON_TEMPLATE
        the same, body says "Over 400 lines because ..."  -> None
        base feature-a, no reason in the body             -> OTHER_BASE_REASON_TEMPLATE
        head release-please--branches--main               -> None
        a checkout that holds no such head or base        -> None, the size is unknown

    Lines are added plus deleted against the merge base, tests included. Lock
    files and files marked ``linguist-generated`` do not count, and a renamed
    file counts its edited lines.

    Args:
        proposed: The pull request the call opens or marks ready.
    """
    if proposed.head.startswith(size.RELEASE_BRANCH_PREFIX):
        return None
    body = proposed.body or ""
    unread_body_note = size.BODY_FILE_SENTENCE if proposed.body is None else ""
    default_branch = _default_branch(proposed.folder)
    base = proposed.base or default_branch
    is_trunk = base in size.ALL_TRUNK_NAMES | {default_branch}
    if not is_trunk and not size.BASE_REASON_PATTERN.search(body):
        return size.OTHER_BASE_REASON_TEMPLATE.format(base=base) + unread_body_note
    if size.SIZE_REASON_PATTERN.search(body):
        return None
    line_count_by_path = proposed.line_count_by_path or _git_line_count_by_path(proposed, base)
    all_generated_paths = _generated_paths(line_count_by_path, proposed.folder)
    line_count = sum(
        each_count
        for each_path, each_count in line_count_by_path.items()
        if each_path not in all_generated_paths and not _is_lock_file(each_path)
    )
    if line_count <= size.TARGET_LINE_COUNT:
        return None
    return size.OVERSIZE_REASON_TEMPLATE.format(line_count=line_count, base=base) + unread_body_note


def workflow_opening(command: str) -> dict[str, str] | None:
    """Return the inputs of the first ``gh workflow run`` when they name a head and a title.

    ::

        gh workflow run open.yml -f head=h -f title=t  -> {"head": "h", "title": "t"}
        gh workflow run nightly.yml -f days=3          -> None

    Args:
        command: The shell command text.
    """
    all_runs = all_pull_request_argument_lists(command, size.ALL_WORKFLOW_RUN_WORDS, "")
    all_inputs = [unquoted_token(each_word).split("=", 1) for each_word in next(all_runs, [])]
    text_by_input = {each_input[0]: each_input[-1] for each_input in all_inputs}
    return text_by_input if text_by_input.keys() >= size.ALL_OPENING_INPUT_NAMES else None


def _opened_with_fields(
    all_fields: Mapping[str, object], folder: str | None
) -> ProposedPullRequest:
    body = all_fields.get("body")
    return ProposedPullRequest(
        base=str(all_fields.get("base") or ""),
        head=str(all_fields.get("head") or ""),
        body=body if isinstance(body, str) else None,
        folder=folder,
    )


def _opened_with_arguments(all_arguments: list[str], folder: str | None) -> ProposedPullRequest:
    base = option_value(all_arguments, size.ALL_BASE_OPTIONS)
    head = option_value(all_arguments, size.ALL_HEAD_OPTIONS)
    body = body_from_arguments(all_arguments, folder or "")
    return _opened_with_fields({"base": base, "head": head, "body": body}, folder)


def _marked_ready_by_command(command: str, folder: str | None) -> Iterator[ProposedPullRequest]:
    state = FolderState(folder, True)
    all_seen: list[list[str]] = []
    for each_segment in all_command_segments(command):
        state = state_after_folder_change(each_segment, state)
        all_words = [unquoted_token(each_word) for each_word in each_segment]
        all_selectors = all_pull_request_argument_lists(
            shlex.join(all_words), size.ALL_READY_WORDS, ""
        )
        selector = next(all_selectors, [size.UNDO_OPTION])
        if selector not in all_seen and size.UNDO_OPTION not in selector and state.is_followed:
            all_seen.append(selector)
            yield from _viewed(selector, state.folder)


def _viewed(all_selector_words: list[str], folder: str | None) -> Iterator[ProposedPullRequest]:
    view = _read((*size.ALL_VIEW_WORDS, *all_selector_words, *size.ALL_VIEW_JSON_WORDS), folder)
    if view is not None:
        all_fields = json.loads(view)
        yield ProposedPullRequest(
            base=all_fields["baseRefName"],
            head=all_fields["headRefName"],
            body=all_fields["body"],
            folder=folder,
            line_count_by_path={
                each_file["path"]: each_file["additions"] + each_file["deletions"]
                for each_file in all_fields["files"]
            },
        )


def oversize_or_base_reason(all_payload_fields: Mapping[str, object]) -> str | None:
    """Return the first reason a pull request this tool call opens or marks ready must wait, or None.

    ::

        gh pr create, gh pr new, pull_request.py create  -> reads base, head, body and folder of each
        gh workflow run <file> -f head=h -f title=t      -> reads them from its inputs
        gh pr ready 7                                    -> reads pull request 7 from GitHub
        a create_pull_request tool                       -> reads them from its fields

    Args:
        all_payload_fields: The parsed PreToolUse input.
    """
    working_directory = all_payload_fields.get("cwd")
    folder = working_directory if isinstance(working_directory, str) else None
    create_fields = create_tool_fields(all_payload_fields)
    command = shell_command(all_payload_fields) or ""
    opening_fields = create_fields or workflow_opening(command)
    all_proposed = [_opened_with_fields(opening_fields, folder)] if opening_fields else []
    for each_create in all_placed_creates(command, folder):
        if each_create.is_folder_followed:
            all_proposed.append(
                _opened_with_arguments(list(each_create.all_arguments), each_create.folder)
            )
    all_proposed.extend(_marked_ready_by_command(command, folder))
    all_reasons = (refusal_reason(each_proposed) for each_proposed in all_proposed)
    return next((each_reason for each_reason in all_reasons if each_reason is not None), None)


def main(all_arguments: list[str]) -> int:
    """Check the create whose arguments these are, for callers that run outside the PreToolUse gate.

    Args:
        all_arguments: The ``--base``, ``--head`` and ``--body-file`` words of the create.
    """
    reason = refusal_reason(_opened_with_arguments(all_arguments, None))
    if reason is not None:
        sys.stderr.write(reason + "\n")
    return int(reason is not None)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
