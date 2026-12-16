"""Refuse a pull request over 400 changed lines, or off main, whose body states no reason."""

from __future__ import annotations

import json
import shlex
import sys
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from typing import Any

hooks_directory = str(Path(__file__).resolve().parent.parent)
if hooks_directory not in sys.path:
    sys.path.insert(0, hooks_directory)

from blocking import followup_pr_dedupe as dedupe
from blocking.gate_run_reads import ReadSlice, child_stdout
from blocking.merge_review_gate_parts.create_folders import all_placed_creates
from blocking.merge_review_gate_parts.create_options import all_option_values
from blocking.merge_review_gate_parts.folder_state import FolderState, state_after_folder_change
from hooks_constants import pull_request_size_constants as size
from hooks_constants.followup_pr_dedupe_constants import ALL_REPOSITORY_OPTIONS
from hooks_constants.pytest_invocation import unquoted_token


@dataclass(frozen=True)
class Proposal:
    """One pull request a call opens or marks ready.

    Attributes:
        repository: The ``owner/name`` the call names, or empty for the checkout's origin.
        base: The branch it names as its target, or empty for the default branch.
        head: The branch it comes from, or empty for the checkout's own.
        body: The text that may state a reason: the body, and the shell command that carries it.
        folder: The checkout the call runs in, or None for the process folder.
        line_count_by_path: GitHub's changed lines per file, or None to read them from git.
    """

    repository: str
    base: str
    head: str
    body: str
    folder: str | None
    line_count_by_path: Mapping[str, int] | None = None


def _read(all_words: Iterable[str], folder: str | None, text: str | None = None) -> str | None:
    return child_stdout(list(all_words), size.READ_SECONDS, ReadSlice.FOLLOWUP, folder, None, text)


def _is_default_branch(proposed: Proposal) -> bool:
    all_words = [*size.ALL_DEFAULT_BRANCH_WORDS, proposed.repository]
    return proposed.base == (_read(filter(None, all_words), proposed.folder) or "").strip()


def _base_remote(proposed: Proposal) -> str:
    remote_text = (_read(size.ALL_REMOTE_WORDS, proposed.folder) or "").lower()
    all_matches = (
        each_line.split(".")[1]
        for each_line in size.URL_END_PATTERN.sub("", remote_text).splitlines()
        if proposed.repository and each_line.endswith(proposed.repository.lower())
    )
    return next(all_matches, size.ORIGIN_REMOTE)


def _git_line_count_by_path(proposed: Proposal) -> dict[str, int]:
    branch = proposed.head.rpartition(size.HEAD_OWNER_SEPARATOR)[2]
    remote = _base_remote(proposed)
    all_bases = [proposed.base] if proposed.base else size.ALL_DEFAULT_BASES
    all_heads = [branch, f"{size.ORIGIN_REMOTE}/{branch}"] if branch else [size.CURRENT_HEAD]
    all_ranges = (f"{remote}/{base}...{head}" for base, head in product(all_bases, all_heads))
    all_answers = (_read((*size.ALL_NUMSTAT_WORDS, each), proposed.folder) for each in all_ranges)
    numstat = next(filter(None, all_answers), "")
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
    top_folder = (_read(size.ALL_TOP_FOLDER_WORDS, folder) or "").strip() or folder
    all_path_text = size.FIELD_END.join(all_paths)
    printed_records = _read(size.ALL_GENERATED_CHECK_WORDS, top_folder, all_path_text) or ""
    all_fields = iter(printed_records.split(size.FIELD_END)[:-1])
    all_records = zip(all_fields, all_fields, all_fields, strict=True)
    return {path for path, _, value in all_records if value in size.ALL_GENERATED_VALUES}


def refusal_reason(proposed: Proposal) -> str | None:
    """Return why a pull request must be split or rebased before it opens, or None to let it open.

    ::

        base main, 400 lines or fewer                     -> None
        base main, 401 lines, no reason in the body       -> OVERSIZE_REASON_TEMPLATE
        the same, body says "Over 400 lines because ..."  -> None
        base feature-a, no reason in the body             -> OTHER_BASE_REASON_TEMPLATE
        head release-please--branches--main               -> None
        a checkout that holds no such head or base        -> None, the size is unknown

    Lock files and files marked ``linguist-generated`` do not count, and a
    renamed file counts its edited lines.

    Args:
        proposed: The pull request the call opens or marks ready.
    """
    head = proposed.head or _read(size.ALL_CURRENT_BRANCH_WORDS, proposed.folder) or ""
    if head.rpartition(size.HEAD_OWNER_SEPARATOR)[2].startswith(size.RELEASE_BRANCH_PREFIX):
        return None
    if (
        proposed.base not in size.ALL_TRUNK_NAMES
        and not size.BASE_REASON_PATTERN.search(proposed.body)
        and not _is_default_branch(proposed)
    ):
        return size.OTHER_BASE_REASON_TEMPLATE.format(base=proposed.base)
    if size.SIZE_REASON_PATTERN.search(proposed.body):
        return None
    line_count_by_path = proposed.line_count_by_path or _git_line_count_by_path(proposed)
    all_generated_paths = _generated_paths(line_count_by_path, proposed.folder)
    line_count = sum(
        each_count
        for each_path, each_count in line_count_by_path.items()
        if each_path not in all_generated_paths and not size.LOCK_FILE_PATTERN.search(each_path)
    )
    if line_count <= size.TARGET_LINE_COUNT:
        return None
    return size.OVERSIZE_REASON_TEMPLATE.format(line_count=line_count)


def workflow_opening(command: str) -> dict[str, str] | None:
    """Return the inputs of the first ``gh workflow run`` when they name a head and a title.

    ::

        gh workflow run open.yml -f head=h -f title=t  -> {"head": "h", "title": "t"}
        gh workflow run nightly.yml -f days=3          -> None

    Args:
        command: The shell command text.
    """
    all_runs = dedupe.all_pull_request_argument_lists(command, size.ALL_WORKFLOW_RUN_WORDS, "")
    all_inputs = [
        size.FIELD_OPTION_PATTERN.sub("", unquoted_token(each_word)).split("=", 1)
        for each_word in next(all_runs, [])
    ]
    text_by_input = {each_input[0]: each_input[-1] for each_input in all_inputs}
    return text_by_input if text_by_input.keys() >= size.ALL_OPENING_INPUT_NAMES else None


def _from_fields(all_fields: Mapping[str, object], folder: str | None, command: str) -> Proposal:
    all_repository_names = (all_fields.get("owner"), all_fields.get("repo"))
    return Proposal(
        repository=size.NAME_SEPARATOR.join(str(each) for each in all_repository_names if each),
        base=str(all_fields.get("base") or ""),
        head=str(all_fields.get("head") or ""),
        body=f"{all_fields.get('body')}{size.FIELD_END}{command}",
        folder=folder,
    )


def _from_words(all_words: list[str], folder: str | None, command: str) -> Proposal:
    all_fields = {
        "repo": dedupe.option_value(all_words, ALL_REPOSITORY_OPTIONS),
        "base": next(iter(all_option_values(all_words, "--base", "B")), ""),
        "head": next(iter(all_option_values(all_words, "--head", "H")), ""),
        "body": dedupe.body_from_arguments(all_words, folder or ""),
    }
    return _from_fields(all_fields, folder, command)


def _marked_ready_by_command(command: str, folder: str | None) -> Iterator[Proposal]:
    state = FolderState(folder, True)
    all_seen: list[list[str]] = []
    for each_segment in dedupe.all_command_segments(size.REDIRECT_PATTERN.sub("", command)):
        state = state_after_folder_change(each_segment, state)
        text = shlex.join(unquoted_token(each) for each in each_segment if each != ")")
        all_selectors = dedupe.all_pull_request_argument_lists(text, size.ALL_READY_WORDS, "")
        selector = next(all_selectors, [size.UNDO_OPTION])
        if selector in all_seen or size.UNDO_OPTION in selector or not state.is_followed:
            continue
        all_seen.append(selector)
        view = _read((*size.ALL_VIEW_WORDS, *selector, *size.ALL_VIEW_JSON_WORDS), state.folder)
        if view is not None:
            yield _viewed(json.loads(view), state.folder)


def _viewed(all_fields: dict[str, Any], folder: str | None) -> Proposal:
    line_count_by_path = {
        each_file["path"]: each_file["additions"] + each_file["deletions"]
        for each_file in all_fields["files"]
    }
    all_line_count = all_fields["additions"] + all_fields["deletions"]
    repository = size.URL_REPOSITORY_PATTERN.findall(all_fields["url"])[0]
    base, head, body = (all_fields[each_key] for each_key in size.ALL_VIEWED_KEYS)
    line_count_by_path[size.UNLISTED_NAME] = all_line_count - sum(line_count_by_path.values())
    return Proposal(repository, base, head, body, folder, line_count_by_path)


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
    create_fields = dedupe.create_tool_fields(all_payload_fields)
    command = dedupe.shell_command(all_payload_fields) or ""
    if sys.platform == size.WINDOWS_PLATFORM:
        command = size.GIT_BASH_DRIVE_PATTERN.sub(r"\1:/", command)
    opening_fields = create_fields or workflow_opening(command)
    all_proposed = [_from_fields(opening_fields, folder, command)] if opening_fields else []
    for each_create in all_placed_creates(command, folder):
        if each_create.is_folder_followed:
            all_proposed.append(
                _from_words(list(each_create.all_arguments), each_create.folder, command)
            )
    all_proposed.extend(_marked_ready_by_command(command, folder))
    all_reasons = (refusal_reason(each_proposed) for each_proposed in all_proposed)
    return next((each_reason for each_reason in all_reasons if each_reason is not None), None)


def main(all_arguments: list[str]) -> int:
    """Check the create whose arguments these are, for callers that run outside the PreToolUse gate.

    Args:
        all_arguments: The ``--base``, ``--head`` and ``--body-file`` words of the create.
    """
    reason = refusal_reason(_from_words(all_arguments, None, ""))
    if reason is not None:
        sys.stderr.write(reason + "\n")
    return int(reason is not None)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
