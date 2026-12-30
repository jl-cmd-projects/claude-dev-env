#!/usr/bin/env python3
"""PreToolUse context note: open pull requests already change most of the files in a new one.

The hook adds ``additionalContext`` and never decides on the call. The whole check has one time
limit, and each git or gh process still running at its own limit is stopped. The lists of open
pull requests that arrive in time and parse are used. A failed git answer gives no note.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

hooks_directory = str(Path(__file__).resolve().parent.parent)
if hooks_directory not in sys.path:
    sys.path.insert(0, hooks_directory)

from blocking.gate_run_reads import (
    ReadDeadlines,
    ReadSlice,
    answer_within_allowance,
    child_stdout,
    read_allowance,
    started_read_deadlines,
)
from blocking.pull_request_openings import (
    Opening,
    all_openings,
    comparison_against_base,
    pushed_commit_of,
    read,
    repository_owner_of,
)
from hooks_constants import owning_pull_request_constants as owning
from hooks_constants import pull_request_size_constants as size
from hooks_constants.followup_pr_dedupe_constants import REPOSITORY_OPTION
from hooks_constants.gh_proxy import (
    ALL_GRAPHQL_ORDER_SPECS,
    CHECK_RUNS_PAGE_SIZE,
    MAX_PAGINATION_PAGES,
    PULL_FILES_ENDPOINT_TEMPLATE,
    origin_owner_repo,
    proxy_base_url,
    proxy_json_request,
)
from hooks_constants.hook_specific_output_keys import HOOK_EVENT_NAME_KEY, HOOK_SPECIFIC_OUTPUT_KEY
from hooks_constants.pieces_per_level_note_constants import (
    ADDITIONAL_CONTEXT_KEY,
    PRE_TOOL_USE_EVENT_NAME,
)
from hooks_constants.pre_tool_use_context_runner import run_context_hook


def _reached(branch: str, all_links: list[tuple[str, str]]) -> set[str]:
    all_reached: set[str] = set()
    all_open = {branch} - {""}
    while all_open:
        all_reached |= all_open
        all_open = {each_end for each_start, each_end in all_links if each_start in all_open}
        all_open -= all_reached
    return all_reached


def _own_stack(branch: str, base: str, all_requests: Iterable[dict[str, Any]]) -> set[str]:
    """Return the new branch and every branch below or above it that the listed pull requests reach.

    ::

        new -> #9's branch -> #7's branch -> main    all four
        #8's branch -> new -> main                   all three
        #9 is in no list                             the new branch and #9's branch
        the base is a shell variable                 the new branch and those above it
    """
    all_links_down = [
        (each["headRefName"], each["baseRefName"])
        for each in all_requests
        if not each["isCrossRepository"]
    ]
    all_links_up = [(each_base, each_head) for each_head, each_base in all_links_down]
    return _reached(base, all_links_down) | _reached(branch, all_links_up)


def _changed_files(name_status: str) -> list[set[str]]:
    """Return the paths of each changed file, lock files left out.

    ::

        a.py edited                -> {a.py}
        git mv old.py new.py       -> {old.py, new.py}, one file
    """
    all_fields = iter(name_status.split(size.FIELD_END))
    all_files = []
    for each_status in filter(None, all_fields):
        all_paths = {next(all_fields)}
        if each_status.startswith(owning.RENAMED_STATUS_LETTER):
            all_paths.add(next(all_fields))
        if not any(size.LOCK_FILE_PATTERN.search(each_path) for each_path in all_paths):
            all_files.append(all_paths)
    return all_files


def _held_count(all_owner_paths: set[str], all_files: list[set[str]]) -> int:
    return sum(not each_file.isdisjoint(all_owner_paths) for each_file in all_files)


def _is_most(all_owner_paths: set[str], all_files: list[set[str]]) -> bool:
    held_count = _held_count(all_owner_paths, all_files)
    return held_count * owning.HELD_SHARE_DIVISOR > len(all_files)


def _owner_repo_for(opening: Opening) -> tuple[str, str] | None:
    if opening.repository and "/" in opening.repository:
        owner, _, repo = opening.repository.partition("/")
        if owner and repo:
            return owner, repo
    return origin_owner_repo(opening.folder)


def _collect_file_entry_paths(all_entries: list[object]) -> set[str]:
    collected: set[str] = set()
    for each_item in all_entries:
        if not isinstance(each_item, dict):
            continue
        if isinstance(each_item.get("filename"), str):
            collected.add(each_item["filename"])
        if isinstance(each_item.get("previous_filename"), str):
            collected.add(each_item["previous_filename"])
    return collected


def _proxy_paths_of(
    proxy_url: str,
    owner: str,
    repo: str,
    number: int,
    all_initial_paths: set[str],
    seconds: float,
) -> set[str]:
    collected = set(all_initial_paths)
    for each_page in range(1, MAX_PAGINATION_PAGES + 1):
        entries, error = proxy_json_request(
            proxy_url,
            PULL_FILES_ENDPOINT_TEMPLATE.format(owner=owner, repo=repo, number=number, page=each_page),
            seconds,
        )
        if error or not isinstance(entries, list):
            break
        collected.update(_collect_file_entry_paths(entries))
        if len(entries) < CHECK_RUNS_PAGE_SIZE:
            break
    return collected


def _all_paths_of(opening: Opening, all_request_fields: dict[str, Any]) -> set[str]:
    """Return the paths an open pull request changes, read in full when the list cut them off.

    ::

        a list of 12 paths                        -> those paths
        a full list                               -> every page of its files
        the further read fails                    -> the listed paths

    Args:
        opening: The new pull request.
        all_request_fields: One listed open pull request.
    """
    all_listed_paths = {each["path"] for each in all_request_fields["files"] or ()}
    if len(all_listed_paths) < owning.LISTED_FILES_CAP:
        return all_listed_paths
    seconds = read_allowance(owning.LIST_SECONDS, ReadSlice.FOLLOWUP)
    if seconds is None:
        return all_listed_paths
    proxy_url = proxy_base_url()
    if proxy_url:
        owner_repo = _owner_repo_for(opening)
        if owner_repo is None:
            return all_listed_paths
        return _proxy_paths_of(
            proxy_url, owner_repo[0], owner_repo[1], all_request_fields["number"], all_listed_paths, seconds
        )
    route = owning.FILES_ROUTE_TEMPLATE.format(
        repository=opening.repository or owning.CURRENT_REPOSITORY_PLACEHOLDER,
        number=all_request_fields["number"],
    )
    all_words = (*owning.ALL_FILES_WORDS, route, *owning.ALL_FILES_FILTER_WORDS)
    paged = child_stdout(all_words, seconds, ReadSlice.FOLLOWUP, opening.folder)
    return all_listed_paths | set((paged or "").splitlines())


def _may_hold_most(all_request_fields: dict[str, Any], all_files: list[set[str]]) -> bool:
    all_listed_paths = {each["path"] for each in all_request_fields["files"] or ()}
    is_cut_off = len(all_listed_paths) >= owning.LISTED_FILES_CAP
    return is_cut_off or _is_most(all_listed_paths, all_files)


def _is_another_piece(
    opening: Opening,
    all_request_fields: dict[str, Any],
    all_own_branches: set[str],
    all_recent_commits: set[str],
) -> bool:
    """Return whether an open pull request is other work than the new one.

    Args:
        opening: The new pull request.
        all_request_fields: One listed open pull request.
        all_own_branches: The new branch and its stack.
        all_recent_commits: The commits the new head already holds.
    """
    owner_branch = all_request_fields["headRefName"]
    is_fork = all_request_fields["isCrossRepository"]
    if owner_branch.startswith(size.RELEASE_BRANCH_PREFIX):
        return False
    if owner_branch in all_own_branches and not is_fork:
        return False
    all_owner_tips = {all_request_fields["headRefOid"]}
    if not is_fork:
        all_tip_words = (*owning.ALL_ORIGIN_TIP_WORDS, owning.ORIGIN_REF_PREFIX + owner_branch)
        origin_tip = read(all_tip_words, opening.folder, None)
        if origin_tip is None:
            return False
        all_owner_tips.update(origin_tip.split())
    return not all_owner_tips & all_recent_commits


def _pull_request_node_record(node: object) -> dict[str, Any] | None:
    if not isinstance(node, dict) or not isinstance(node.get("number"), int):
        return None
    files_obj = node.get("files")
    file_nodes = files_obj.get("nodes") if isinstance(files_obj, dict) else []
    return {
        "number": node["number"],
        "headRefName": node.get("headRefName") or "",
        "baseRefName": node.get("baseRefName") or "",
        "headRefOid": node.get("headRefOid") or "",
        "isCrossRepository": bool(node.get("isCrossRepository")),
        "files": file_nodes if isinstance(file_nodes, list) else [],
    }


_OPEN_PULL_LIST_QUERY = (
    "query($owner:String!,$repo:String!,$field:PullRequestOrderField!,$dir:OrderDirection!){"
    "repository(owner:$owner,name:$repo){"
    "pullRequests(states:OPEN,first:100,orderBy:{field:$field,direction:$dir}){"
    "nodes{number headRefName baseRefName headRefOid isCrossRepository files(first:100){nodes{path}}}"
    "}}}"
)


def _graphql_pull_nodes(body: object | None, error: str) -> list[object] | None:
    if error or not isinstance(body, dict):
        return None
    data = body.get("data")
    repository = data.get("repository") if isinstance(data, dict) else None
    pulls = repository.get("pullRequests") if isinstance(repository, dict) else None
    nodes = pulls.get("nodes") if isinstance(pulls, dict) else None
    return nodes if isinstance(nodes, list) else None


def _listed_requests_via_proxy(
    proxy_url: str, opening: Opening, list_seconds: float
) -> dict[int, dict[str, Any]]:
    owner_repo = _owner_repo_for(opening)
    if owner_repo is None:
        return {}
    request_by_number: dict[int, dict[str, Any]] = {}
    for each_field, each_direction in ALL_GRAPHQL_ORDER_SPECS:
        variables = {
            "owner": owner_repo[0],
            "repo": owner_repo[1],
            "field": each_field,
            "dir": each_direction,
        }
        body, error = proxy_json_request(
            proxy_url, "/graphql", list_seconds, {"query": _OPEN_PULL_LIST_QUERY, "variables": variables}
        )
        nodes = _graphql_pull_nodes(body, error)
        if nodes is None:
            continue
        parsed_nodes = (_pull_request_node_record(each_node) for each_node in nodes)
        request_by_number.update(
            {each_rec["number"]: each_rec for each_rec in parsed_nodes if each_rec is not None}
        )
    return request_by_number


def _listed_requests(opening: Opening) -> dict[int, dict[str, Any]]:
    """Return the open pull requests the three list orders give, keyed by number."""
    list_seconds = read_allowance(owning.LIST_SECONDS, ReadSlice.FOLLOWUP)
    if list_seconds is None:
        return {}
    proxy_url = proxy_base_url()
    if proxy_url:
        return _listed_requests_via_proxy(proxy_url, opening, list_seconds)
    all_repository_words = (REPOSITORY_OPTION, opening.repository) if opening.repository else ()
    all_list_words = (*owning.ALL_OPEN_LIST_WORDS, *all_repository_words)
    request_by_number: dict[int, dict[str, Any]] = {}

    def add_requests(*all_order_words: str) -> None:
        all_words = (*all_list_words, *all_order_words)
        listed = child_stdout(all_words, list_seconds, ReadSlice.FOLLOWUP, opening.folder)
        try:
            request_by_number.update({each["number"]: each for each in json.loads(listed or "[]")})
        except (ValueError, TypeError, KeyError):
            return

    all_listers = [
        threading.Thread(target=add_requests, args=each_order, daemon=True)
        for each_order in owning.ALL_LIST_ORDERS
    ]
    for each_lister in all_listers:
        each_lister.start()
    for each_lister in all_listers:
        each_lister.join()
    return request_by_number


def _all_owner_texts(
    opening: Opening, listed_by_target: dict[tuple[str, str | None], dict[int, dict[str, Any]]]
) -> Iterator[tuple[int, str]]:
    if not (opening.is_readable and opening.is_head_read):
        return
    named_head = opening.head or read(size.ALL_CURRENT_BRANCH_WORDS, opening.folder, None)
    if named_head is None:
        return
    branch = named_head.rpartition(size.HEAD_OWNER_SEPARATOR)[2].strip()
    if branch.startswith(size.RELEASE_BRANCH_PREFIX):
        return
    if opening.repository and not owning.REPOSITORY_SLUG_PATTERN.fullmatch(opening.repository):
        return
    pushed_commit = pushed_commit_of(opening)
    is_forked = size.HEAD_OWNER_SEPARATOR in opening.head
    if opening.is_pushed and is_forked and pushed_commit is None:
        return
    comparison = comparison_against_base(opening, owning.ALL_CHANGED_PATH_WORDS, pushed_commit)
    if comparison is None:
        return
    target = (opening.repository, opening.folder)
    if target not in listed_by_target:
        listed_by_target[target] = _listed_requests(opening)
    request_by_number = listed_by_target[target]
    all_files = _changed_files(comparison.diff)
    recent = read((*owning.ALL_RECENT_COMMIT_WORDS, comparison.head, "--"), opening.folder, None)
    if recent is None:
        return
    all_recent_commits = set(recent.split())
    head_owner = opening.head.rpartition(size.HEAD_OWNER_SEPARATOR)[0]
    is_other_owner = head_owner and head_owner.casefold() != repository_owner_of(opening).casefold()
    local_branch = "" if is_other_owner else branch
    all_own_branches = _own_stack(local_branch, opening.base, request_by_number.values())
    all_candidates = [
        each_request
        for each_request in request_by_number.values()
        if _may_hold_most(each_request, all_files)
        and _is_another_piece(opening, each_request, all_own_branches, all_recent_commits)
    ]
    all_matches = []
    for each_request in all_candidates:
        all_owner_paths = _all_paths_of(opening, each_request)
        if _is_most(all_owner_paths, all_files):
            all_matches.append((_held_count(all_owner_paths, all_files), each_request))
    all_matches.sort(key=lambda each_match: (-each_match[0], -each_match[1]["number"]))
    for each_held_count, each_request in all_matches:
        number = each_request["number"]
        yield (
            number,
            owning.OWNER_TEMPLATE.format(
                number=number, held_count=each_held_count, path_count=len(all_files)
            ),
        )


def _owner_text(all_hook_fields: dict[str, object]) -> str:
    started_at = time.monotonic() + owning.READ_SECONDS - ReadSlice.FOLLOWUP.value
    started_read_deadlines.set(ReadDeadlines(time.monotonic, started_at))
    text_by_number: dict[int, str] = {}
    listed_by_target: dict[tuple[str, str | None], dict[int, dict[str, Any]]] = {}
    for each_opening in all_openings(all_hook_fields):
        for each_number, each_text in _all_owner_texts(each_opening, listed_by_target):
            text_by_number.setdefault(each_number, each_text)
            if len(text_by_number) == owning.MOST_OWNERS_NAMED:
                return owning.NAME_SEPARATOR.join(text_by_number.values())
    return owning.NAME_SEPARATOR.join(text_by_number.values())


def owning_note(all_hook_fields: dict[str, object]) -> dict[str, object] | None:
    """Return the note as additionalContext output, or None to stay quiet.

    ::

        most of its files are in open #7 and #9        -> a note naming both, most files first
        half or fewer of its files in any one          -> None
        #7 is its own branch, or it is stacked on #7   -> None
        its head is a shell variable                   -> None
        no usable answer inside NOTE_SECONDS           -> None

    Lock files do not count. Release pull requests get no note and are never named.

    Args:
        all_hook_fields: The parsed PreToolUse payload.
    """
    all_call_fields = [all_hook_fields.get("tool_name"), all_hook_fields.get("tool_input")]
    if not owning.OPENING_WORD_PATTERN.search(json.dumps(all_call_fields)):
        return None
    owner_text = answer_within_allowance(
        lambda _allowance: _owner_text(all_hook_fields), owning.NOTE_SECONDS, ReadSlice.FOLLOWUP
    )
    if not owner_text:
        return None
    return {
        HOOK_SPECIFIC_OUTPUT_KEY: {
            HOOK_EVENT_NAME_KEY: PRE_TOOL_USE_EVENT_NAME,
            ADDITIONAL_CONTEXT_KEY: owning.OWNER_NOTE_TEMPLATE.format(owners=owner_text),
        }
    }


if __name__ == "__main__":
    sys.exit(run_context_hook(owning_note))
