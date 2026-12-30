"""Refuse a pull request over 400 changed lines, or off main, whose body states no reason.

A stack slice also waits until the whole stack had its combined cleanup.
"""

from __future__ import annotations

import json
import shlex
import sys
import urllib.parse
from collections.abc import Iterable, Iterator, Mapping
from itertools import chain, takewhile
from pathlib import Path
from typing import Any

hooks_directory = str(Path(__file__).resolve().parent.parent)
if hooks_directory not in sys.path:
    sys.path.insert(0, hooks_directory)

from blocking import followup_pr_dedupe as dedupe
from blocking.body_fences import fenced_line_flags
from blocking.merge_review_gate_parts.folder_state import FolderState, state_after_folder_change
from blocking.pull_request_openings import (
    Opening,
    all_openings,
    comparison_against_base,
    moves_branch,
    normalized_command,
    opening_from_words,
    opening_in_head_worktree,
    read,
)
from hooks_constants import pull_request_size_constants as size
from hooks_constants.gh_proxy import (
    CHECK_RUNS_PAGE_SIZE,
    DEFAULT_PROXY_TIMEOUT_SECONDS,
    MAX_PAGINATION_PAGES,
    OPEN_PULL_HEAD_ENDPOINT_TEMPLATE,
    PULL_DETAIL_ENDPOINT_TEMPLATE,
    PULL_FILES_ENDPOINT_TEMPLATE,
    REPO_DETAIL_ENDPOINT_TEMPLATE,
    origin_owner_repo,
    proxy_base_url,
    proxy_json_request,
)
from hooks_constants.pull_request_openings_constants import ORIGIN_REMOTE, OWN_CALL_REASON
from hooks_constants.pytest_invocation import unquoted_token


_SLUG_PART_COUNT = 2
_GIT_SUFFIX = ".git"


def _split_slug(slug: str) -> tuple[str, str] | None:
    cleaned = slug.strip()
    for each_prefix in ("https://github.com/", "http://github.com/", "github.com/"):
        if cleaned.lower().startswith(each_prefix):
            cleaned = cleaned[len(each_prefix) :]
            break
    all_parts = [each_part for each_part in cleaned.strip("/").split("/") if each_part]
    if len(all_parts) != _SLUG_PART_COUNT:
        return None
    return all_parts[0], all_parts[1].removesuffix(_GIT_SUFFIX)


def _slug_from_token(
    each_index: int, all_selector_tokens: list[str]
) -> tuple[str, str] | None:
    each_token = all_selector_tokens[each_index]
    if each_token in ("-R", "--repo") and each_index + 1 < len(all_selector_tokens):
        return _split_slug(all_selector_tokens[each_index + 1])
    if each_token.startswith("--repo="):
        return _split_slug(each_token.removeprefix("--repo="))
    if each_token.startswith("-R") and each_token != "-R":
        return _split_slug(each_token.removeprefix("-R").lstrip("="))
    match = size.URL_REPOSITORY_PATTERN.search(each_token) if "/pull/" in each_token else None
    return _split_slug(match.group(0)) if match is not None else None


def _owner_repo_from_selector_or_origin(
    all_selector_tokens: list[str], folder: str | None, repository_hint: str = ""
) -> tuple[str, str] | None:
    hinted = _split_slug(repository_hint)
    if hinted is not None:
        return hinted
    for each_index in range(len(all_selector_tokens)):
        parsed = _slug_from_token(each_index, all_selector_tokens)
        if parsed is not None:
            return parsed
    return origin_owner_repo(folder)


def _token_pull_number(token: str) -> int | None:
    if token.isdigit():
        return int(token)
    if "/pull/" not in token:
        return None
    tail = token.rsplit("/pull/", 1)[1].split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    return int(tail) if tail.isdigit() else None


def _selector_pull_number(all_selector_tokens: list[str]) -> int | None:
    for each_token in all_selector_tokens:
        parsed = _token_pull_number(each_token)
        if parsed is not None:
            return parsed
    return None


def _branch_pull_number(
    proxy_url: str, owner: str, repo: str, folder: str | None
) -> int | None:
    branch = (read(size.ALL_CURRENT_BRANCH_WORDS, folder, None) or "").strip()
    if not branch:
        return None
    head_query = urllib.parse.quote(f"{owner}:{branch}", safe="")
    open_pulls, error = proxy_json_request(
        proxy_url,
        OPEN_PULL_HEAD_ENDPOINT_TEMPLATE.format(owner=owner, repo=repo, head=head_query),
        DEFAULT_PROXY_TIMEOUT_SECONDS,
    )
    if error or not isinstance(open_pulls, list) or not open_pulls:
        return None
    number = open_pulls[0].get("number") if isinstance(open_pulls[0], dict) else None
    return number if isinstance(number, int) else None


def _proxy_pull_files(
    proxy_url: str, owner: str, repo: str, number: int
) -> list[dict[str, Any]] | None:
    files_payload: list[dict[str, Any]] = []
    for each_page in range(1, MAX_PAGINATION_PAGES + 1):
        entries, file_error = proxy_json_request(
            proxy_url,
            PULL_FILES_ENDPOINT_TEMPLATE.format(owner=owner, repo=repo, number=number, page=each_page),
            DEFAULT_PROXY_TIMEOUT_SECONDS,
        )
        if file_error or not isinstance(entries, list):
            return None
        files_payload.extend(
            {
                "path": each_item.get("filename") or "",
                "additions": int(each_item.get("additions") or 0),
                "deletions": int(each_item.get("deletions") or 0),
            }
            for each_item in entries
            if isinstance(each_item, dict)
        )
        if len(entries) < CHECK_RUNS_PAGE_SIZE:
            break
    return files_payload


def _proxy_pull_view(
    proxy_url: str, all_selector_tokens: list[str], folder: str | None
) -> dict[str, Any] | None:
    owner_repo = _owner_repo_from_selector_or_origin(all_selector_tokens, folder)
    if owner_repo is None:
        return None
    owner, repo = owner_repo
    number = _selector_pull_number(all_selector_tokens) or _branch_pull_number(proxy_url, owner, repo, folder)
    if number is None:
        return None
    detail, error = proxy_json_request(
        proxy_url, PULL_DETAIL_ENDPOINT_TEMPLATE.format(owner=owner, repo=repo, number=number), DEFAULT_PROXY_TIMEOUT_SECONDS
    )
    files_payload = _proxy_pull_files(proxy_url, owner, repo, number) if not error and isinstance(detail, dict) else None
    html_url = str(detail.get("html_url") or "") if isinstance(detail, dict) else ""
    if not isinstance(detail, dict) or files_payload is None or not size.URL_REPOSITORY_PATTERN.search(html_url):
        return None
    raw_base = detail.get("base")
    raw_head = detail.get("head")
    base_ref = raw_base.get("ref") if isinstance(raw_base, dict) else ""
    head_ref = raw_head.get("ref") if isinstance(raw_head, dict) else ""
    return {
        "url": html_url, "baseRefName": base_ref or "", "headRefName": head_ref or "",
        "body": detail.get("body") or "", "files": files_payload,
        "additions": int(detail.get("additions") or 0), "deletions": int(detail.get("deletions") or 0),
    }


def _is_default_branch(opening: Opening) -> bool:
    proxy_url = proxy_base_url()
    if proxy_url:
        owner_repo = _owner_repo_from_selector_or_origin([], opening.folder, opening.repository)
        if owner_repo is None:
            return False
        owner, repo = owner_repo
        body, error = proxy_json_request(
            proxy_url,
            REPO_DETAIL_ENDPOINT_TEMPLATE.format(owner=owner, repo=repo),
            DEFAULT_PROXY_TIMEOUT_SECONDS,
        )
        return not error and isinstance(body, dict) and body.get("default_branch") == opening.base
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


def _uncleaned_stack_reason(opening: Opening, branch: str) -> str | None:
    all_lines = opening.body.splitlines()
    all_line_flags = zip(all_lines, fenced_line_flags(all_lines), strict=True)
    all_unfenced_lines = (each_line for each_line, is_fenced in all_line_flags if not is_fenced)
    all_open_lines = takewhile(lambda each_line: size.FOLD_START not in each_line, all_unfenced_lines)
    slice_line = next(filter(None, map(size.SLICE_LINE_PATTERN.match, all_open_lines)), None)
    if slice_line is None:
        return None
    if not opening.is_head_read:
        return size.UNREAD_HEAD_REASON
    count = slice_line.group("count")
    checked_branch = f"{ORIGIN_REMOTE}/{branch}" if opening.is_pushed else branch
    stack_script = str(Path(hooks_directory, *size.ALL_STACK_SCRIPT_PARTS))
    all_check_words = (sys.executable, stack_script, *size.ALL_STACK_CHECK_WORDS, count, checked_branch)
    if read(all_check_words, opening.folder, None) is not None:
        return None
    return size.UNCLEANED_STACK_REASON_TEMPLATE.format(head=branch, count=count)


def refusal_reason(
    opening: Opening, all_viewed_line_counts: Mapping[str, int] | None
) -> str | None:
    """Return why a pull request must be split or rebased before it opens, or None to let it open.

    ::

        base main, 401 lines, no reason in the body       -> OVERSIZE_REASON_TEMPLATE
        the same, body says "Over 400 lines because ..."  -> None
        base feature-a, no reason in the body             -> OTHER_BASE_REASON_TEMPLATE
        body says "Slice 2 of 4", no combined cleanup     -> UNCLEANED_STACK_REASON_TEMPLATE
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
    branch = head.rpartition(size.HEAD_OWNER_SEPARATOR)[2].strip()
    if branch.startswith(size.RELEASE_BRANCH_PREFIX):
        return None
    if (
        opening.base not in size.ALL_TRUNK_NAMES
        and not size.BASE_REASON_PATTERN.search(opening.body)
        and not _is_default_branch(opening)
    ):
        return size.OTHER_BASE_REASON_TEMPLATE.format(base=opening.base)
    if all_viewed_line_counts is None and (reason := _uncleaned_stack_reason(opening, branch)):
        return reason
    if size.SIZE_REASON_PATTERN.search(opening.body):
        return None
    counted_line_count_by_path = _counted_line_count_by_path(opening, all_viewed_line_counts)
    if counted_line_count_by_path is None:
        return size.UNMEASURED_REASON
    line_count = sum(counted_line_count_by_path.values())
    if line_count <= size.TARGET_LINE_COUNT:
        return None
    return size.OVERSIZE_REASON_TEMPLATE.format(line_count=line_count)


def _ready_selector(all_segment_tokens: list[str]) -> list[str] | None:
    ready_text = shlex.join(unquoted_token(each) for each in all_segment_tokens if each != ")")
    return next(dedupe.all_pull_request_argument_lists(ready_text, size.ALL_READY_WORDS, ""), None)


def _all_segments_without_redirects(command: str) -> Iterator[list[str]]:
    return dedupe.all_command_segments(size.REDIRECT_PATTERN.sub("", command))


def marks_ready(command: str) -> bool:
    """Return whether a shell command marks a pull request ready, as the size check reads it.

    ::

        gh pr ready 7                -> True
        gh pr 2>/dev/null ready 7    -> True
        T=$(env) gh pr ready 7       -> True
        gh pr view 7                 -> False
    """
    return any(_ready_selector(each) is not None for each in _all_segments_without_redirects(command))


def _all_ready_reasons(command: str, folder: str | None) -> Iterator[str | None]:
    state = FolderState(folder, True)
    all_seen: list[tuple[str | None, list[str]]] = []
    for each_segment in _all_segments_without_redirects(command):
        state = state_after_folder_change(each_segment, state)
        selector = _ready_selector(each_segment)
        if selector is None:
            continue
        folder_selector = (state.folder, selector)
        if folder_selector in all_seen or size.UNDO_OPTION in selector or not state.is_followed:
            continue
        all_seen.append(folder_selector)
        if moves_branch(command):
            yield OWN_CALL_REASON
            return
        proxy_url = proxy_base_url()
        if proxy_url:
            proxied = _proxy_pull_view(proxy_url, selector, state.folder)
            if proxied is not None:
                yield _viewed_reason(proxied, state.folder)
            continue
        all_view_words = (*size.ALL_VIEW_WORDS, *selector, *size.ALL_VIEW_JSON_WORDS)
        view = read(all_view_words, state.folder, None)
        if view is not None and view.startswith(size.JSON_OBJECT_START):
            yield _viewed_reason(json.loads(view), state.folder)


def _viewed_reason(all_fields: dict[str, Any], folder: str | None) -> str | None:
    all_matches = size.URL_REPOSITORY_PATTERN.findall(str(all_fields.get("url") or ""))
    if not all_matches:
        return None
    line_count_by_path = {
        each_file["path"]: each_file["additions"] + each_file["deletions"]
        for each_file in all_fields["files"]
    }
    repository = all_matches[0]
    base, head, body = (all_fields[each_key] for each_key in size.ALL_VIEWED_KEYS)
    all_line_count = all_fields["additions"] + all_fields["deletions"]
    line_count_by_path[size.UNLISTED_NAME] = all_line_count - sum(line_count_by_path.values())
    opening = Opening(repository, base, head, "", body, folder)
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
    opening = opening_from_words(all_arguments, str(Path.cwd()), "")
    reason = refusal_reason(opening_in_head_worktree(opening), None)
    if reason is not None:
        sys.stderr.write(reason + "\n")
    return int(reason is not None)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
