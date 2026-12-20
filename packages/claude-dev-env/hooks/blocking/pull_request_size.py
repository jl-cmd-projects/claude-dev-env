"""Refuse a pull request over 400 changed lines, or off main, whose body states no reason."""

from __future__ import annotations

import json
import shlex
import sys
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import replace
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
    comparison_against_base,
    moves_branch,
    normalized_command,
    opening_from_words,
    read,
)
from hooks_constants import pull_request_size_constants as size
from hooks_constants.pull_request_openings_constants import OWN_CALL_REASON
from hooks_constants.pytest_invocation import unquoted_token


def _is_default_branch(opening: Opening) -> bool:
    all_words = [*size.ALL_DEFAULT_BRANCH_WORDS, opening.repository]
    viewed = read(filter(None, all_words), opening.folder, None) or ""
    return size.DEFAULT_BRANCH_TEXT_TEMPLATE.format(base=opening.base) in viewed


def _git_line_count_by_path(numstat: str) -> dict[str, int]:
    line_count_by_path: dict[str, int] = {}
    all_fields = iter(numstat.split(size.FIELD_END)[:-1])
    for each_record in all_fields:
        added, deleted, path = each_record.split(size.COLUMN_SEPARATOR, size.COUNT_COLUMNS)
        if not path:
            next(all_fields)
            path = next(all_fields)
        line_count_by_path[path] = 0 if added == size.BINARY_COUNT else int(added) + int(deleted)
    return line_count_by_path


def _generated_paths(all_paths: Iterable[str], folder: str | None, tree: str | None) -> set[str]:
    top_folder = (read(size.ALL_TOP_FOLDER_WORDS, folder, None) or "").strip() or folder
    all_path_text = size.FIELD_END.join(all_paths)
    all_source_words = [size.SOURCE_OPTION_TEMPLATE.format(tree=tree)] if tree else []
    all_check_words = (*size.ALL_ATTRIBUTE_CHECK_WORDS, *all_source_words, size.GENERATED_ATTRIBUTE)
    printed_records = read(all_check_words, top_folder, all_path_text) or ""
    all_fields = iter(printed_records.split(size.FIELD_END)[:-1])
    all_records = zip(all_fields, all_fields, all_fields, strict=True)
    return {path for path, _, value in all_records if value in size.ALL_GENERATED_VALUES}


def _counted_line_count_by_path(
    opening: Opening, all_viewed_line_counts: Mapping[str, int] | None
) -> dict[str, int] | None:
    if all_viewed_line_counts is None:
        comparison = comparison_against_base(opening, size.ALL_NUMSTAT_WORDS)
        if comparison is None:
            return None
        line_count_by_path = _git_line_count_by_path(comparison.diff)
        attribute_tree = comparison.head
    else:
        line_count_by_path = dict(all_viewed_line_counts)
        attribute_tree = None
    all_generated_paths = _generated_paths(line_count_by_path, opening.folder, attribute_tree)
    return {
        each_path: each_count
        for each_path, each_count in line_count_by_path.items()
        if each_path not in all_generated_paths and not size.LOCK_FILE_PATTERN.search(each_path)
    }


def refusal_reason(
    opening: Opening, all_viewed_line_counts: Mapping[str, int] | None
) -> str | None:
    """Return why a pull request must be split or rebased before it opens, or None to let it open.

    ::

        base main, 401 lines, no reason in the body       -> OVERSIZE_REASON_TEMPLATE
        the same, body says "Over 400 lines because ..."  -> None
        base feature-a, no reason in the body             -> OTHER_BASE_REASON_TEMPLATE
        git cannot compare the head with the base         -> UNMEASURED_REASON

    Lock files and files marked ``linguist-generated`` do not count, and a
    renamed file counts its edited lines. Attributes come from the head git compared.

    Args:
        opening: The pull request the call opens or marks ready.
        all_viewed_line_counts: GitHub's changed lines per file, or None to ask git.
    """
    if not opening.is_readable:
        return OWN_CALL_REASON
    head = opening.head or read(size.ALL_CURRENT_BRANCH_WORDS, opening.folder, None) or ""
    if head.rpartition(size.HEAD_OWNER_SEPARATOR)[2].startswith(size.RELEASE_BRANCH_PREFIX):
        return None
    if (
        opening.base not in size.ALL_TRUNK_NAMES
        and not size.BASE_REASON_PATTERN.search(opening.body)
        and not _is_default_branch(opening)
    ):
        return size.OTHER_BASE_REASON_TEMPLATE.format(base=opening.base)
    if size.SIZE_REASON_PATTERN.search(opening.body):
        return None
    counted_line_count_by_path = _counted_line_count_by_path(opening, all_viewed_line_counts)
    if counted_line_count_by_path is None:
        return size.UNMEASURED_REASON
    line_count = sum(counted_line_count_by_path.values())
    if line_count <= size.TARGET_LINE_COUNT:
        return None
    return size.OVERSIZE_REASON_TEMPLATE.format(line_count=line_count)


def _all_ready_reasons(command: str, folder: str | None) -> Iterator[str | None]:
    state = FolderState(folder, True)
    all_seen: list[tuple[str | None, list[str]]] = []
    for each_segment in dedupe.all_command_segments(size.REDIRECT_PATTERN.sub("", command)):
        state = state_after_folder_change(each_segment, state)
        ready_text = shlex.join(unquoted_token(each) for each in each_segment if each != ")")
        all_selectors = dedupe.all_pull_request_argument_lists(ready_text, size.ALL_READY_WORDS, "")
        selector = next(all_selectors, [size.UNDO_OPTION])
        folder_selector = (state.folder, selector)
        if folder_selector in all_seen or size.UNDO_OPTION in selector or not state.is_followed:
            continue
        all_seen.append(folder_selector)
        if moves_branch(command):
            yield OWN_CALL_REASON
            return
        all_view_words = (*size.ALL_VIEW_WORDS, *selector, *size.ALL_VIEW_JSON_WORDS)
        view = read(all_view_words, state.folder, None)
        if view is not None and view.startswith(size.JSON_OBJECT_START):
            yield _viewed_reason(json.loads(view), state.folder)


def _viewed_reason(all_fields: dict[str, Any], folder: str | None) -> str | None:
    line_count_by_path = {
        each_file["path"]: each_file["additions"] + each_file["deletions"]
        for each_file in all_fields["files"]
    }
    repository = size.URL_REPOSITORY_PATTERN.findall(all_fields["url"])[0]
    base, head, body = (all_fields[each_key] for each_key in size.ALL_VIEWED_KEYS)
    all_line_count = all_fields["additions"] + all_fields["deletions"]
    line_count_by_path[size.UNLISTED_NAME] = all_line_count - sum(line_count_by_path.values())
    opening = Opening(repository, base, head, "", body, folder)
    return refusal_reason(opening, line_count_by_path)


def _origin_repository(folder: str) -> str:
    origin_url = (read(size.ALL_ORIGIN_URL_WORDS, folder, None) or "").strip()
    match = size.GITHUB_REMOTE_PATTERN.fullmatch(origin_url)
    return match.group("repository").casefold() if match else ""


def _worktree_identity(folder: str) -> tuple[str, str, str] | None:
    all_lines = (read(size.ALL_WORKTREE_IDENTITY_WORDS, folder, None) or "").splitlines()
    if len(all_lines) != size.WORKTREE_IDENTITY_LINE_COUNT:
        return None
    top_folder, common_folder, head_ref = all_lines
    return str(Path(top_folder).resolve()), str(Path(common_folder).resolve()), head_ref


def _listed_worktree(folder: str, branch: str) -> str:
    listing = read(size.ALL_WORKTREE_LIST_WORDS, folder, None) or ""
    for each_record in listing.split(size.RECORD_END):
        all_fields = each_record.split(size.FIELD_END)
        if size.WORKTREE_BRANCH_PREFIX + branch in all_fields:
            return all_fields[0].removeprefix(size.WORKTREE_PATH_PREFIX)
    return ""


def _candidate_roots(folder: str | None) -> Iterator[str]:
    hook_folder = str(Path(__file__).resolve().parent)
    hook_checkout = (read(size.ALL_TOP_FOLDER_WORDS, hook_folder, None) or "").strip()
    if hook_checkout:
        yield hook_checkout
    if folder is None:
        return
    try:
        all_children = sorted(Path(folder).iterdir())
    except OSError:
        return
    for each_child in all_children:
        if not each_child.name.startswith(size.HIDDEN_NAME_PREFIX) and _is_open_folder(each_child):
            yield str(each_child)


def _is_open_folder(child: Path) -> bool:
    try:
        return child.is_dir()
    except OSError:
        return False


def _head_worktree(repository: str, branch: str, folder: str | None) -> str | None:
    head_ref = size.BRANCH_REF_PREFIX + branch
    all_searched_common_folders: list[str] = []
    for each_root in _candidate_roots(folder):
        if _origin_repository(each_root) != repository:
            continue
        identity = _worktree_identity(each_root)
        if identity is None:
            continue
        top_folder, common_folder, root_head_ref = identity
        if root_head_ref == head_ref:
            return top_folder
        if common_folder in all_searched_common_folders:
            continue
        all_searched_common_folders.append(common_folder)
        worktree = _listed_worktree(each_root, branch)
        if not worktree:
            continue
        worktree_identity = _worktree_identity(worktree)
        if worktree_identity == (str(Path(worktree).resolve()), common_folder, head_ref):
            return worktree
    return None


def _opening_in_head_worktree(opening: Opening) -> Opening:
    """Return the opening with its folder set to the worktree on its head, when its folder is no checkout.

    Any opening run from a folder outside any checkout, a workflow dispatch or a create,
    can name a repository and a head branch. The worktree of that repository on that
    branch is the one to measure::

        cwd a plain folder, --repo o/r, head h
            -> the worktree on h of the checkout whose origin is o/r
        cwd a checkout                              -> the opening as it is
        no --repo, no head, or head x:h for o/r     -> the opening as it is
        no worktree on h, or only one of a fork     -> the opening as it is

    The candidates, in order, are the hook's own checkout, then the folders inside the
    call's folder, hidden ones skipped. Each counts only when its ``origin`` is the named
    repository. A candidate on the head branch is the answer; otherwise its worktree list
    names the worktree on that branch, and that worktree must share its git folder.

    Args:
        opening: The pull request the call opens.
    """
    named = dedupe.named_repository(opening.repository)
    owner, _, branch = opening.head.rpartition(size.HEAD_OWNER_SEPARATOR)
    if named is None or not branch or (owner and owner.casefold() != named[0].casefold()):
        return opening
    if read(size.ALL_TOP_FOLDER_WORDS, opening.folder, None) is not None:
        return opening
    worktree = _head_worktree(size.REPOSITORY_SEPARATOR.join(named).casefold(), branch, opening.folder)
    return opening if worktree is None else replace(opening, folder=worktree)


def oversize_or_base_reason(all_payload_fields: Mapping[str, object]) -> str | None:
    """Return the first reason a pull request this tool call opens or marks ready must wait, or None."""
    working_directory = all_payload_fields.get("cwd")
    folder = working_directory if isinstance(working_directory, str) else None
    all_opened_reasons = (
        refusal_reason(_opening_in_head_worktree(each_opening), None)
        for each_opening in all_openings(all_payload_fields)
    )
    all_ready_reasons = _all_ready_reasons(normalized_command(all_payload_fields), folder)
    return next(filter(None, chain(all_opened_reasons, all_ready_reasons)), None)


def main(all_arguments: list[str]) -> int:
    """Check the create whose arguments these are, for callers outside the PreToolUse gate."""
    opening = opening_from_words(all_arguments, str(Path.cwd()), "")
    reason = refusal_reason(_opening_in_head_worktree(opening), None)
    if reason is not None:
        sys.stderr.write(reason + "\n")
    return int(reason is not None)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
