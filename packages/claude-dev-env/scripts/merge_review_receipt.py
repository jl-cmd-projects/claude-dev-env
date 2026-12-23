#!/usr/bin/env python3
"""Record one review pass on a pull request head for the merge review gate.

The agent loops a code review on its pull request. Each pass is recorded::

    python3 merge_review_receipt.py owner/name 12 abc1234 3   -> REVIEWED owner/name#12 abc1234 3 findings
    fix, push, review the new head
    python3 merge_review_receipt.py owner/name 12 def5678 0   -> CLEAN owner/name#12 def5678

A pass whose every finding is ruled out with file:line evidence counts as
clean once the rulings are posted and linked::

    python3 merge_review_receipt.py owner/name 12 def5678 2 --ruled-out 2 --rulings <url>
        -> CLEAN owner/name#12 def5678 (2 findings ruled out: <url>)

Each numbered receipt counts its pass on the pull request. A new head is the
next pass, and recording the same head again keeps its pass. The first record
of a pull request with no receipt, and a record with ``--filed``, also read
GitHub: the pass is never lower than one more than the earlier commits of the
pull request whose Merge review status failed, run by the review workflow for
this repository, pull request number and commit, or that a review bot named
for this repository in ``CLAUDE_MERGE_REVIEW_REVIEWER_LOGINS`` reviewed, so
the count survives a new session::

    no receipt, 3 earlier commits with a failing review status -> pass 4
    no receipt, 3 earlier commits a named review bot reviewed  -> pass 4
    REVIEWED owner/name#12 def5678 2 findings (pass 4: file these findings ...)

The loop runs
three full passes with fixes. When pass 4 or a later one still reports
findings, they go into one issue in the same repository, a follow-up pull
request fixes them, and the pass is
recorded with the issue link. Findings it rules out are left out of that
issue::

    python3 merge_review_receipt.py owner/name 12 aaa9999 3 --ruled-out 1 --rulings <url> --filed <issue url>
        -> FILED owner/name#12 aaa9999 (2 findings filed: <issue url>)

Before pass 4, ``--filed`` is refused. The script reads the issue through
the GitHub command-line client and refuses a link that names no issue in
that repository, such as a missing number or a pull request.

One review pass runs before the pull request exists. It names ``open`` in
place of the number and records the head it reviewed. Its findings are fixed
in new commits on top of that head::

    python3 merge_review_receipt.py owner/name open def5678 0   -> CLEAN owner/name open def5678
    python3 merge_review_receipt.py owner/name open def5678 2   -> REVIEWED owner/name open def5678 2 findings (fix them ...)
    commit the fixes on top of def5678, then open the pull request

No pull request exists to hold a rulings comment, so an ``open`` pass rules
out its findings with a different ``path:line`` for each, run in the checkout
that holds the head. Each line must exist in the file at that head::

    python3 merge_review_receipt.py owner/name open def5678 2 --ruled-out 2 --rulings a.py:1,b.py:20
        -> CLEAN owner/name open def5678 (2 findings ruled out: a.py:1,b.py:20)

``hooks/blocking/merge_review_gate.py`` allows a merge pinned to the head of
the newest pass only when that pass is clean or filed. It allows a pull request open
whose head has a clean ``open`` pass, or whose head sits on fix commits above the
head of an ``open`` pass recorded on the same branch, under the checks
``merge_review_gate.py`` lists. A pass recorded outside that branch's checkout
names no branch, counts only at its own head, and its verdict line says to
record it again from the checkout. Each ``open`` pass on a commit of the branch counts
toward the three full passes, and one from pass 4 on takes ``--filed``, which lets the
pull request open. A pass after the fourth is refused while the pass before it left
findings unfiled, unless ``--security`` counts one of them as a security finding, which
is never filed. A repository on the preset list keeps its own rounds: there an ``open``
pass neither counts nor takes ``--filed``. The gate allows a merge pinned to that same
head only when the ``open`` pass found zero findings. Ruled-out findings need
a numbered pass that links the rulings comment on the pull request.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import TextIO
from urllib.parse import quote

hooks_directory = str(Path(__file__).resolve().parent.parent / "hooks")
if hooks_directory not in sys.path:
    sys.path.insert(0, hooks_directory)

from blocking.merge_review_gate_parts.receipts import (
    is_clean_open_pass,
    is_clean_receipt,
    is_filed_receipt,
    is_issue_link_in,
    is_past_full_passes,
    is_round_capped,
    numbered_receipts_in,
    open_receipt_path,
    open_rounds_on,
    read_receipt,
    receipt_path,
    recorded_pass_number,
    same_commit,
    security_heads_of,
    unreadable_receipts_in,
)
from hooks_constants.merge_review_gate_constants import (
    ALL_CHECKOUT_BRANCH_ARGUMENTS,
    BRANCH_PULL_REQUESTS_API_PATH_TEMPLATE,
    ALL_HOLDING_REFERENCE_ARGUMENTS,
    ALL_ORIGIN_HEAD_ARGUMENTS,
    ALL_STORED_HISTORY_GIT_SETTINGS,
    COMMIT_SHA_KEY,
    COMMIT_STATUSES_API_PATH_TEMPLATE,
    CONTAINS_OPTION_TEMPLATE,
    CREATOR_LOGIN_KEY,
    CREATOR_TYPE_KEY,
    EARLIER_COMMIT_READ_LIMIT,
    FAILED_REVIEW_STATUS_STATE,
    FALLBACK_DEFAULT_BRANCH_NAME,
    FILED_ISSUE_API_PATH_TEMPLATE,
    FILED_ISSUE_LINK_PATTERN,
    FILED_ISSUE_PAGE_KEY,
    FILED_ISSUE_PULL_REQUEST_KEY,
    FULL_REVIEW_PASS_COUNT,
    GITHUB_API_CLIENT_NAME,
    GITHUB_API_HOST,
    GITHUB_API_HOST_OPTION,
    GITHUB_API_READ_TIMEOUT_SECONDS,
    GITHUB_API_STOP_POLL_SECONDS,
    GITHUB_API_SUBCOMMAND,
    GITHUB_COUNT_DEADLINE_SECONDS,
    ISO_DATE_LENGTH,
    LOCAL_BRANCH_REFERENCE_TEMPLATE,
    MERGE_REVIEW_STATUS_CONTEXT,
    OPEN_HEAD_PATTERN,
    OPEN_RECEIPT_HEAD_PATTERN,
    OPEN_TARGET_WORD,
    ORIGIN_TRACKING_REFERENCE_TEMPLATE,
    PENDING_REVIEW_STATE,
    PARTIAL_RECEIPT_SUFFIX_TEMPLATE,
    POINTS_AT_OPTION_TEMPLATE,
    PULL_REQUEST_API_PATH_TEMPLATE,
    PULL_REQUEST_COMMITS_API_PATH_TEMPLATE,
    PULL_REQUEST_COMMITS_PAGE_LIMIT,
    PULL_REQUEST_COMMITS_PAGE_SIZE,
    PULL_REQUEST_CREATED_AT_KEY,
    PULL_REQUEST_HEAD_KEY,
    PULL_REQUEST_CLOSED_AT_KEY,
    PULL_REQUEST_NUMBER_KEY,
    PULL_REQUEST_OPEN_STATE,
    PULL_REQUEST_REFERENCE_KEY,
    PULL_REQUEST_REPOSITORY_KEY,
    PULL_REQUEST_REVIEWS_API_PATH_TEMPLATE,
    PULL_REQUEST_REVIEWS_PAGE_LIMIT,
    PULL_REQUEST_REVIEWS_PAGE_SIZE,
    PULL_REQUEST_STATE_KEY,
    RECEIPT_BRANCH_KEY,
    RECEIPT_FILED_KEY,
    RECEIPT_FINDINGS_KEY,
    RECEIPT_HEAD_KEY,
    RECEIPT_PASS_KEY,
    RECEIPT_RULED_OUT_KEY,
    RECEIPT_RULING_LINES_KEY,
    RECEIPT_RULINGS_KEY,
    RECEIPT_SECURITY_HEADS_KEY,
    RECEIPT_SECURITY_KEY,
    REMOTE_TRACKING_REFERENCE_PREFIX,
    REPOSITORY_FULL_NAME_KEY,
    REPOSITORY_SLUG_PATTERN,
    REVIEW_COMMIT_KEY,
    REVIEW_RUN_API_PATH_TEMPLATE,
    REVIEW_RUN_COMPLETED_STATUS,
    REVIEW_RUN_SUCCESS_CONCLUSION,
    REVIEW_RUN_TITLE_HEAD_PATTERN,
    REVIEW_RUN_TITLE_TEMPLATE,
    REVIEW_RUN_WORKFLOW_FILE,
    REVIEW_RUNS_API_PATH_TEMPLATE,
    REVIEW_RUNS_KEY,
    REVIEW_RUNS_PAGE_LIMIT,
    REVIEW_RUNS_PAGE_SIZE,
    REVIEW_RUNS_REPOSITORY_ENVIRONMENT_VARIABLE,
    REVIEW_RUNS_REPOSITORY_PATTERN,
    REVIEW_STATE_KEY,
    REVIEW_STATUS_APP_LOGIN,
    REVIEW_STATUS_CREATOR_TYPE,
    REVIEW_STATUS_RUN_PAGE_PATTERN,
    REVIEW_SUBMITTED_AT_KEY,
    REVIEW_USER_KEY,
    REVIEWER_LOGIN_SEPARATOR,
    REVIEWER_LOGINS_ENTRY_PATTERN,
    REVIEWER_LOGINS_ENVIRONMENT_VARIABLE,
    RULING_LOOKUP_TIMEOUT_SECONDS,
    RULING_REFERENCE_PATTERN,
    RULING_SEPARATOR,
    RUN_CONCLUSION_KEY,
    RUN_ID_KEY,
    RUN_PATH_KEY,
    RUN_STATUS_KEY,
    RUN_TITLE_KEY,
    STATUS_CONTEXT_KEY,
    STATUS_CREATOR_KEY,
    STATUS_READ_WORKER_COUNT,
    STATUS_STATE_KEY,
    STATUS_TARGET_URL_KEY,
)



def record_review(
    slug: str,
    number: int,
    head: str,
    finding_count: int,
    ruled_out_count: int = 0,
    rulings: str = "",
    filed: str = "",
) -> Path:
    """Write the receipt for one review pass, replacing the previous pass.

    Args:
        slug: Repository as ``owner/name``.
        number: Pull request number.
        head: The commit the pass reviewed.
        finding_count: How many findings the pass reported.
        ruled_out_count: How many of those findings were ruled out.
        rulings: Link to the posted rulings, empty when none were ruled out.
        filed: Link to the issue that lists the findings left open, empty when none were filed.

    Returns:
        The receipt path written.
    """
    receipt = _numbered_receipt(
        head,
        finding_count,
        ruled_out_count,
        rulings,
        filed,
        _next_pass_number(slug, number, head, should_read_github=bool(filed.strip())),
    )
    return _write_receipt(slug, number, receipt)


def _next_pass_number(
    slug: str, number: int, head: str, should_read_github: bool = False
) -> int:
    """Return which review pass on the pull request a record of ``head`` is.

    A new head is the next pass. Recording the head the previous receipt names
    again, such as after posting rulings or filing an issue, keeps its pass,
    unless the GitHub count below raises it. A record with no receipt before
    it, and a record that carries ``--filed``, also read GitHub, so a new
    session keeps the count: the pass is never lower than one more than the
    earlier commits of this pull request whose Merge review status GitHub
    shows as failing, or that a configured review bot reviewed::

        no receipt, no failing reviews                   -> 1
        previous receipt pass 3 at abc1234, head def5678 -> 4
        previous receipt pass 3 at abc1234, head abc1234 -> 3
        no receipt, 3 earlier failing reviews            -> 4
        no receipt, 3 earlier heads a review bot reviewed -> 4
        --filed, previous receipt pass 1, 3 earlier ones -> 4

    The command stops earlier when a stored receipt cannot be read. A local pass
    past the full pass count already allows a filed pass, so GitHub is not
    read for it.

    Args:
        slug: Repository as ``owner/name``.
        number: Pull request number.
        head: The commit the pass reviewed.
        should_read_github: True when the record carries ``--filed``.

    Returns:
        The pass number, from 1.
    """
    owner, repo = slug.split("/", 1)
    previous_receipt = read_receipt(receipt_path(owner, repo, number))
    local_pass_number = _local_pass_number(previous_receipt, head)
    is_fresh_session = previous_receipt is None
    if not (should_read_github or is_fresh_session) or local_pass_number > FULL_REVIEW_PASS_COUNT:
        return local_pass_number
    reviewed_pass_number = _earlier_review_round_count(owner, repo, number, head) + 1
    return max(local_pass_number, reviewed_pass_number)


def _local_pass_number(all_previous_receipt_fields: dict[str, object] | None, head: str) -> int:
    if all_previous_receipt_fields is None:
        return 1
    previous_pass_number = recorded_pass_number(all_previous_receipt_fields)
    previous_head = all_previous_receipt_fields.get(RECEIPT_HEAD_KEY)
    is_same_pass = isinstance(previous_head, str) and bool(previous_head) and same_commit(
        previous_head, head
    )
    return previous_pass_number if is_same_pass else previous_pass_number + 1


def _earlier_review_round_count(owner: str, repo: str, number: int, head: str) -> int:
    """Return how many earlier commits of the pull request had a review round.

    Earlier commits are the ones the pull request lists before the head. The
    count holds only the passes stored on this machine when any page of the
    list cannot be read or the head is not in it, so it only ever raises a
    pass. A commit counts once, when any source below shows a review round
    on it:

    - A pass recorded on the pull request's branch before it opened and after
      that branch's last closed pull request, outside a repository on the
      preset list. A commit a rebase dropped counts too.
    - A review bot the reviewer logins setting names for this repository
      submitted a review on it. See ``_bot_reviewed_earlier_heads``.
    - Its newest ``Merge review`` status is ``failure``, the review app
      posted it, and its link is a GitHub Actions run of the review workflow
      that succeeded and is titled for this repository, this pull request
      and that commit.

    The status walk starts at the newest earlier commit, reads at most a
    fixed number of them in parallel within one deadline, and stops at the
    full pass count. Reads still running at that point are stopped.
    Examples::

        commits c1 (failing review run), c2 (none), head -> 1
        commits c1, head, c2 (failing review run)        -> 0
        commit c1 (failure by another app), head         -> 0
        commit c1 (run titled for another pull request)  -> 0
        commits c1 (bot review), c2 (failing run), head  -> 2
        commit c1 (bot review and failing run), head     -> 1
        commit list page 2 unreadable                    -> 0
        head missing from the commit list                -> 0

    Args:
        owner: Repository owner.
        repo: Repository name.
        number: Pull request number.
        head: The commit the pass reviewed, left out of the count.

    Returns:
        The count, from 0 to the full pass count.
    """
    deadline = time.monotonic() + GITHUB_COUNT_DEADLINE_SECONDS
    all_round_heads = [
        str(each_round[RECEIPT_HEAD_KEY])
        for each_round in _rounds_apart_from(head, _pull_request_rounds(owner, repo, number, deadline))
    ]
    all_earlier_shas = _commits_before_head(owner, repo, number, head, deadline)
    if all_earlier_shas is None:
        return min(len(all_round_heads), FULL_REVIEW_PASS_COUNT)
    all_bot_reviewed_shas = _bot_reviewed_earlier_heads(
        owner, repo, number, head, all_earlier_shas, deadline
    )
    all_reviewed_shas = all_bot_reviewed_shas + _unlisted_heads(all_round_heads, all_bot_reviewed_shas)
    if len(all_reviewed_shas) >= FULL_REVIEW_PASS_COUNT:
        return FULL_REVIEW_PASS_COUNT
    all_status_shas = [
        each_sha
        for each_sha in _status_read_shas(owner, repo, number, head, all_earlier_shas, deadline)
        if not any(same_commit(each_sha, each_reviewed) for each_reviewed in all_reviewed_shas)
    ]
    stop_reading = threading.Event()
    executor = ThreadPoolExecutor(max_workers=STATUS_READ_WORKER_COUNT)
    try:
        all_reads = [
            executor.submit(
                _is_failed_review_commit, owner, repo, number, each_sha, deadline, stop_reading
            )
            for each_sha in all_status_shas
        ]
        return _count_failed_reviews(all_reads, len(all_reviewed_shas))
    finally:
        stop_reading.set()
        executor.shutdown(wait=True, cancel_futures=True)


class UnreadPullRequestsError(Exception):
    """Raised when a round count needs the branch's pull requests and GitHub does not list them."""

    def __init__(self, branch: str) -> None:
        super().__init__(
            f"GitHub could not be read for the pull requests of {branch}, so the round count is not "
            "certain and nothing was recorded: check that gh can read the repository, then run this again"
        )


def _branch_pull_requests(
    owner: str, repo: str, branch: str, is_required: bool, deadline: float | None = None
) -> list[dict[str, object]]:
    all_pull_requests = _github_answer(
        BRANCH_PULL_REQUESTS_API_PATH_TEMPLATE.format(
            owner=owner, repo=repo, branch=quote(branch, safe="")
        ),
        deadline,
    )
    if not isinstance(all_pull_requests, list):
        if is_required:
            raise UnreadPullRequestsError(branch)
        return []
    return [each_entry for each_entry in all_pull_requests if isinstance(each_entry, dict)]


def _current_rounds(
    owner: str, repo: str, branch: str, all_pull_requests: list[dict[str, object]]
) -> list[dict[str, object]]:
    """Return the rounds recorded on a branch since its last closed pull request.

    The count reads the branch name, so a rebase or an amend keeps it. When
    GitHub cannot be read, every round recorded on the branch counts for
    an open pass, while ``--filed`` and a numbered pass are refused::

        4 rounds, no closed pull request            -> 4 rounds
        4 rounds, then a close, then 1 round        -> 1 round
        a repository on the preset list             -> no rounds

    Args:
        owner: Repository owner.
        repo: Repository name.
        branch: The branch the rounds name.
        all_pull_requests: What GitHub lists for the branch.

    Returns:
        The receipts, in pass order.
    """
    if not is_round_capped(owner, repo):
        return []
    all_close_times = [
        datetime.fromisoformat(str(each_pull_request[PULL_REQUEST_CLOSED_AT_KEY])).timestamp()
        for each_pull_request in all_pull_requests
        if each_pull_request.get(PULL_REQUEST_CLOSED_AT_KEY)
    ]
    return open_rounds_on(owner, repo, branch, max(all_close_times, default=0.0))


def _pull_request_rounds(
    owner: str, repo: str, number: int, deadline: float
) -> list[dict[str, object]]:
    branch = _pull_request_branch(owner, repo, number, deadline) if is_round_capped(owner, repo) else None
    if branch is None or not open_rounds_on(owner, repo, branch):
        return []
    return _current_rounds(
        owner, repo, branch, _branch_pull_requests(owner, repo, branch, is_required=True, deadline=deadline)
    )


def _pull_request_branch(
    owner: str, repo: str, number: int, deadline: float | None = None
) -> str | None:
    pull_request = _github_answer(
        PULL_REQUEST_API_PATH_TEMPLATE.format(owner=owner, repo=repo, number=number), deadline
    )
    head_fields = pull_request.get(PULL_REQUEST_HEAD_KEY) if isinstance(pull_request, dict) else None
    if not isinstance(head_fields, dict):
        return None
    head_repository = head_fields.get(PULL_REQUEST_REPOSITORY_KEY)
    full_name = head_repository.get(REPOSITORY_FULL_NAME_KEY) if isinstance(head_repository, dict) else None
    is_own_branch = str(full_name).casefold() == f"{owner}/{repo}".casefold()
    branch = head_fields.get(PULL_REQUEST_REFERENCE_KEY)
    return branch if is_own_branch and isinstance(branch, str) else None


def _open_receipt_named(
    parser: argparse.ArgumentParser, owner: str, repo: str, head: str
) -> dict[str, object]:
    if not OPEN_HEAD_PATTERN.fullmatch(head):
        parser.error("head must be a commit name of 7 to 40 hexadecimal characters")
    exact_path = open_receipt_path(owner, repo, head)
    all_receipts = [
        each_receipt
        for each_path in exact_path.parent.glob(f"{exact_path.stem}*{exact_path.suffix}")
        if (each_receipt := read_receipt(each_path))
        and same_commit(str(each_receipt.get(RECEIPT_HEAD_KEY)), head)
    ]
    if len(all_receipts) > 1:
        parser.error(f"{head} names more than one reviewed head: pass the full 40 character commit")
    return all_receipts[0] if all_receipts else {}


def _round_before_number(
    owner: str, repo: str, number: int, head: str
) -> dict[str, object] | None:
    previous_receipt = read_receipt(receipt_path(owner, repo, number))
    if previous_receipt is not None:
        previous_pass_number = recorded_pass_number(previous_receipt)
        is_next_pass = _local_pass_number(previous_receipt, head) > previous_pass_number
        return previous_receipt if is_next_pass and is_past_full_passes(previous_pass_number) else None
    deadline = time.monotonic() + GITHUB_COUNT_DEADLINE_SECONDS
    all_rounds = _pull_request_rounds(owner, repo, number, deadline)
    all_other_rounds = _rounds_apart_from(head, all_rounds)
    is_counted = len(all_other_rounds) < len(all_rounds)
    return None if is_counted or len(all_rounds) <= FULL_REVIEW_PASS_COUNT else all_rounds[-1]


def _refuse_a_round_past_the_cap(
    parser: argparse.ArgumentParser,
    parsed: argparse.Namespace,
    all_previous_fields: dict[str, object] | None,
    number: int = 0,
) -> None:
    owner, repo = parsed.slug.split("/", 1)
    if (
        all_previous_fields is None
        or not is_round_capped(owner, repo)
        or _is_among(str(all_previous_fields.get(RECEIPT_HEAD_KEY)), security_heads_of(all_previous_fields))
        or is_clean_open_pass(all_previous_fields)
        or is_clean_receipt(all_previous_fields, owner, repo, number)
        or is_filed_receipt(all_previous_fields, owner, repo, number)
    ):
        return
    parser.error(
        f"the review rounds are used up: {FULL_REVIEW_PASS_COUNT} rounds with fixes and one more are "
        f"done, and the last one, at {all_previous_fields.get(RECEIPT_HEAD_KEY)}, left findings that "
        "are not security findings. File them in one issue, record that head again with --filed "
        "<issue url>, and fix them in a follow-up pull request. If one is a security finding, "
        "record that head again with --security <count> instead"
    )


def _status_read_shas(
    owner: str, repo: str, number: int, head: str, all_earlier_shas: list[str], deadline: float
) -> list[str]:
    all_newest_first_shas = list(reversed(all_earlier_shas[-EARLIER_COMMIT_READ_LIMIT:]))
    all_newest_first_shas += _unlisted_heads(
        _reviewed_heads_by_run_title(owner, repo, number, head, deadline), all_newest_first_shas
    )
    return all_newest_first_shas[:EARLIER_COMMIT_READ_LIMIT]


def _bot_reviewed_earlier_heads(
    owner: str,
    repo: str,
    number: int,
    head: str,
    all_earlier_shas: list[str],
    deadline: float,
) -> list[str]:
    """Return the earlier heads a configured review bot submitted a review on.

    The reviewer logins setting, ``REVIEWER_LOGINS_ENVIRONMENT_VARIABLE``,
    names the review bots of each repository as space separated
    ``owner/name=login,login`` entries. Every review a bot account of those
    logins submitted counts, whatever its state. A pending review, and a
    review from a user account, do not count.
    Two bots that review the same head count it once. A reviewed commit
    counts when the pull request lists it before the head, or when the
    pull request does not list it, as after a rebase, and its first bot
    review came before the head's first bot review. A commit listed after the
    head never counts, and while the head has no bot review, no dropped
    commit counts. With no setting for this repository, no review is read,
    and an unreadable page of reviews counts nothing::

        acme/tools=bot[bot], bot reviews c1, c2, head (c1, c2 listed) -> [c1, c2]
        bot reviews c1 by two logins                                  -> [c1]
        bot reviews dropped d1, then head, then dropped d2            -> [d1]
        bot reviews later-listed l1, then head                        -> []
        setting names only acme/other                                 -> []
        reviews page 2 unreadable                                     -> []

    Args:
        owner: Repository owner.
        repo: Repository name.
        number: Pull request number.
        head: The commit the pass reviewed, left out of the result.
        all_earlier_shas: The commits the pull request lists before the head.
        deadline: The monotonic time after which no read starts.

    Returns:
        Each counted head once, in the order of its first bot review.
    """
    all_reviewer_logins = _configured_reviewer_logins(f"{owner}/{repo}")
    if not all_reviewer_logins:
        return []
    all_first_review_times = _first_review_times(
        _bot_reviews(owner, repo, number, all_reviewer_logins, deadline)
    )
    all_ordered = [
        each_sha
        for each_sha, _ in sorted(all_first_review_times.items(), key=lambda each_item: each_item[1])
    ]
    all_listed_earlier = [
        each_sha
        for each_sha in all_ordered
        if any(same_commit(each_sha, each_earlier) for each_earlier in all_earlier_shas)
    ]
    if len(all_listed_earlier) >= FULL_REVIEW_PASS_COUNT:
        return all_listed_earlier
    all_counted = set(all_listed_earlier) | set(
        _dropped_heads_reviewed_before(
            owner, repo, number, head, all_first_review_times, all_listed_earlier, deadline
        )
    )
    return [each_sha for each_sha in all_ordered if each_sha in all_counted]


def _first_review_times(all_reviews: list[tuple[str, str]]) -> dict[str, str]:
    all_first_review_times: dict[str, str] = {}
    for each_sha, each_submitted_at in all_reviews:
        key = each_sha.lower()
        if key not in all_first_review_times or each_submitted_at < all_first_review_times[key]:
            all_first_review_times[key] = each_submitted_at
    return all_first_review_times


def _dropped_heads_reviewed_before(
    owner: str,
    repo: str,
    number: int,
    head: str,
    all_first_review_times: dict[str, str],
    all_listed_earlier: list[str],
    deadline: float,
) -> list[str]:
    head_review_time = next(
        (
            each_time
            for each_sha, each_time in all_first_review_times.items()
            if same_commit(each_sha, head)
        ),
        None,
    )
    if head_review_time is None:
        return []
    all_candidates = [
        each_sha
        for each_sha, each_time in all_first_review_times.items()
        if each_time < head_review_time and each_sha not in all_listed_earlier
    ]
    if not all_candidates:
        return []
    all_listed_shas = _all_listed_commits(owner, repo, number, deadline)
    if all_listed_shas is None:
        return []
    return _unlisted_heads(all_candidates, all_listed_shas)


def _all_listed_commits(owner: str, repo: str, number: int, deadline: float) -> list[str] | None:
    all_listed_shas: list[str] = []
    for each_page in range(1, PULL_REQUEST_COMMITS_PAGE_LIMIT + 1):
        all_page_commits = _github_answer(
            PULL_REQUEST_COMMITS_API_PATH_TEMPLATE.format(
                owner=owner, repo=repo, number=number, page=each_page
            ),
            deadline,
        )
        if not isinstance(all_page_commits, list):
            return None
        all_listed_shas.extend(_commit_shas_in(all_page_commits))
        if len(all_page_commits) < PULL_REQUEST_COMMITS_PAGE_SIZE:
            return all_listed_shas
    return None


def _configured_reviewer_logins(repository: str) -> frozenset[str]:
    setting = os.environ.get(REVIEWER_LOGINS_ENVIRONMENT_VARIABLE, "")
    all_logins: set[str] = set()
    for each_entry in setting.split():
        entry_match = REVIEWER_LOGINS_ENTRY_PATTERN.fullmatch(each_entry)
        if entry_match is None or entry_match["repository"].casefold() != repository.casefold():
            continue
        all_logins.update(
            each_login.strip().casefold()
            for each_login in entry_match["logins"].split(REVIEWER_LOGIN_SEPARATOR)
            if each_login.strip()
        )
    return frozenset(all_logins)


def _bot_reviews(
    owner: str, repo: str, number: int, all_reviewer_logins: frozenset[str], deadline: float
) -> list[tuple[str, str]]:
    all_found: list[tuple[str, str]] = []
    for each_page in range(1, PULL_REQUEST_REVIEWS_PAGE_LIMIT + 1):
        all_page_reviews = _github_answer(
            PULL_REQUEST_REVIEWS_API_PATH_TEMPLATE.format(
                owner=owner, repo=repo, number=number, page=each_page
            ),
            deadline,
        )
        if not isinstance(all_page_reviews, list):
            return []
        all_found += [
            each_found
            for each_found in map(_submitted_bot_review, all_page_reviews)
            if each_found is not None and each_found[2] in all_reviewer_logins
        ]
        if len(all_page_reviews) < PULL_REQUEST_REVIEWS_PAGE_SIZE:
            break
    return [(each_sha, each_time) for each_sha, each_time, _ in all_found]


def _submitted_bot_review(review: object) -> tuple[str, str, str] | None:
    if not isinstance(review, dict):
        return None
    reviewer = review.get(REVIEW_USER_KEY)
    if not isinstance(reviewer, dict) or reviewer.get(CREATOR_TYPE_KEY) != REVIEW_STATUS_CREATOR_TYPE:
        return None
    login = reviewer.get(CREATOR_LOGIN_KEY)
    sha = review.get(REVIEW_COMMIT_KEY)
    submitted_at = review.get(REVIEW_SUBMITTED_AT_KEY)
    if (
        not isinstance(login, str)
        or not isinstance(sha, str)
        or not sha
        or not isinstance(submitted_at, str)
        or not submitted_at
        or review.get(REVIEW_STATE_KEY) == PENDING_REVIEW_STATE
    ):
        return None
    return sha, submitted_at, login.casefold()


def _count_failed_reviews(all_reads: list[Future[bool]], already_counted: int) -> int:
    failed_count = already_counted
    for each_read in as_completed(all_reads):
        failed_count += 1 if each_read.result() else 0
        if failed_count >= FULL_REVIEW_PASS_COUNT:
            return FULL_REVIEW_PASS_COUNT
    return failed_count


def _is_failed_review_commit(
    owner: str, repo: str, number: int, sha: str, deadline: float, stop_reading: threading.Event
) -> bool:
    all_statuses = _github_answer(
        COMMIT_STATUSES_API_PATH_TEMPLATE.format(owner=owner, repo=repo, sha=sha),
        deadline,
        stop_reading,
    )
    return isinstance(all_statuses, list) and _is_review_app_failure(
        all_statuses, f"{owner}/{repo}", number, sha, deadline, stop_reading
    )


def _reviewed_heads_by_run_title(
    owner: str, repo: str, number: int, head: str, deadline: float
) -> list[str]:
    """Return the heads that review runs titled for this pull request name.

    The runs live in the repository that the review runs setting names, so
    the heads a rebase dropped from the commit list still count. Only runs
    older than the run for the reviewed head count, so a receipt recorded
    after the pull request advanced leaves the later reviews out. With the
    setting unset or malformed, the pull request unreadable, or no run
    titled for the reviewed head, no head is added::

        setting unset                                  -> []
        runs for <head>, then acme/tools#12 <sha>      -> [sha]
        runs for <later>, <head>, then <sha>           -> [sha]
        runs for acme/tools#13 <sha> only              -> []
        run titled acme/tools# <sha> base main         -> []
        no run titled for <head>                       -> []

    Args:
        owner: Repository owner.
        repo: Repository name.
        number: Pull request number.
        head: The commit the pass reviewed, which bounds the heads returned.
        deadline: The monotonic time after which no read starts.

    Returns:
        The heads from runs older than the head's run, newest run first, each once.
    """
    runs_repository = os.environ.get(REVIEW_RUNS_REPOSITORY_ENVIRONMENT_VARIABLE, "").strip()
    if REVIEW_RUNS_REPOSITORY_PATTERN.fullmatch(runs_repository) is None:
        return []
    pull_request = _github_answer(
        PULL_REQUEST_API_PATH_TEMPLATE.format(owner=owner, repo=repo, number=number), deadline
    )
    created_at = pull_request.get(PULL_REQUEST_CREATED_AT_KEY) if isinstance(pull_request, dict) else None
    if not isinstance(created_at, str) or len(created_at) < ISO_DATE_LENGTH:
        return []
    title_pattern = re.compile(
        REVIEW_RUN_TITLE_TEMPLATE.format(
            repository=re.escape(f"{owner}/{repo}"), number=number, head=REVIEW_RUN_TITLE_HEAD_PATTERN
        ),
        re.IGNORECASE,
    )
    all_heads: list[str] = []
    for each_page in range(1, REVIEW_RUNS_PAGE_LIMIT + 1):
        all_page_runs = _review_runs_page(runs_repository, created_at[:ISO_DATE_LENGTH], each_page, deadline)
        all_heads += _unlisted_heads(_titled_heads(all_page_runs, title_pattern), all_heads)
        if len(all_page_runs) < REVIEW_RUNS_PAGE_SIZE:
            break
    head_index = next(
        (each_index for each_index, each_sha in enumerate(all_heads) if same_commit(each_sha, head)),
        None,
    )
    return [] if head_index is None else all_heads[head_index + 1 :]


def _review_runs_page(
    runs_repository: str, created_on: str, page: int, deadline: float
) -> list[object]:
    runs_answer = _github_answer(
        REVIEW_RUNS_API_PATH_TEMPLATE.format(
            repository=runs_repository,
            workflow=REVIEW_RUN_WORKFLOW_FILE,
            page=page,
            created_on=created_on,
        ),
        deadline,
    )
    all_page_runs = runs_answer.get(REVIEW_RUNS_KEY) if isinstance(runs_answer, dict) else None
    return all_page_runs if isinstance(all_page_runs, list) else []


def _unlisted_heads(all_candidates: list[str], all_listed: list[str]) -> list[str]:
    all_unlisted: list[str] = []
    for each_candidate in all_candidates:
        all_seen = [*all_listed, *all_unlisted]
        if not any(same_commit(each_candidate, each_seen) for each_seen in all_seen):
            all_unlisted.append(each_candidate)
    return all_unlisted


def _titled_heads(all_runs: list[object], title_pattern: re.Pattern[str]) -> list[str]:
    all_heads: list[str] = []
    for each_run in all_runs:
        title = each_run.get(RUN_TITLE_KEY) if isinstance(each_run, dict) else None
        title_match = title_pattern.fullmatch(title) if isinstance(title, str) else None
        if title_match is not None:
            all_heads.append(title_match["head"].lower())
    return all_heads


def _commits_before_head(
    owner: str, repo: str, number: int, head: str, deadline: float
) -> list[str] | None:
    all_earlier_shas: list[str] = []
    for each_page in range(1, PULL_REQUEST_COMMITS_PAGE_LIMIT + 1):
        all_page_commits = _github_answer(
            PULL_REQUEST_COMMITS_API_PATH_TEMPLATE.format(
                owner=owner, repo=repo, number=number, page=each_page
            ),
            deadline,
        )
        if not isinstance(all_page_commits, list):
            return None
        all_page_shas = _commit_shas_in(all_page_commits)
        head_index = next(
            (
                each_index
                for each_index, each_sha in enumerate(all_page_shas)
                if same_commit(each_sha, head)
            ),
            None,
        )
        if head_index is not None:
            return all_earlier_shas + all_page_shas[:head_index]
        all_earlier_shas.extend(all_page_shas)
        if len(all_page_commits) < PULL_REQUEST_COMMITS_PAGE_SIZE:
            return None
    return None


def _commit_shas_in(all_commits: list[object]) -> list[str]:
    return [
        each_commit[COMMIT_SHA_KEY]
        for each_commit in all_commits
        if isinstance(each_commit, dict) and isinstance(each_commit.get(COMMIT_SHA_KEY), str)
    ]


def _review_run_page_of_failure(all_statuses: list[object]) -> re.Match[str] | None:
    newest = next(
        (
            each_status
            for each_status in all_statuses
            if isinstance(each_status, dict)
            and each_status.get(STATUS_CONTEXT_KEY) == MERGE_REVIEW_STATUS_CONTEXT
        ),
        None,
    )
    if newest is None or newest.get(STATUS_STATE_KEY) != FAILED_REVIEW_STATUS_STATE:
        return None
    creator = newest.get(STATUS_CREATOR_KEY)
    if (
        not isinstance(creator, dict)
        or creator.get(CREATOR_TYPE_KEY) != REVIEW_STATUS_CREATOR_TYPE
        or creator.get(CREATOR_LOGIN_KEY) != REVIEW_STATUS_APP_LOGIN
    ):
        return None
    return REVIEW_STATUS_RUN_PAGE_PATTERN.fullmatch(str(newest.get(STATUS_TARGET_URL_KEY, "")))


def _is_review_app_failure(
    all_statuses: list[object],
    repository: str,
    number: int,
    sha: str,
    deadline: float,
    stop_reading: threading.Event,
) -> bool:
    run_page = _review_run_page_of_failure(all_statuses)
    if run_page is None:
        return False
    review_run = _github_answer(
        REVIEW_RUN_API_PATH_TEMPLATE.format(
            repository=run_page["repository"], run_id=run_page["run_id"]
        ),
        deadline,
        stop_reading,
    )
    return _is_successful_review_run_for(
        review_run, int(run_page["run_id"]), repository, number, sha
    )


def _is_successful_review_run_for(
    review_run: object, run_id: int, repository: str, number: int, sha: str
) -> bool:
    if not isinstance(review_run, dict):
        return False
    workflow_path = review_run.get(RUN_PATH_KEY)
    title_pattern = REVIEW_RUN_TITLE_TEMPLATE.format(
        repository=re.escape(repository), number=number, head=re.escape(sha)
    )
    return (
        review_run.get(RUN_ID_KEY) == run_id
        and isinstance(workflow_path, str)
        and workflow_path.split("@", 1)[0].rsplit("/", 1)[-1] == REVIEW_RUN_WORKFLOW_FILE
        and review_run.get(RUN_STATUS_KEY) == REVIEW_RUN_COMPLETED_STATUS
        and review_run.get(RUN_CONCLUSION_KEY) == REVIEW_RUN_SUCCESS_CONCLUSION
        and re.fullmatch(title_pattern, str(review_run.get(RUN_TITLE_KEY, "")), re.IGNORECASE)
        is not None
    )


def _github_answer(
    api_path: str, deadline: float | None = None, stop_reading: threading.Event | None = None
) -> object:
    client_path = shutil.which(GITHUB_API_CLIENT_NAME)
    if client_path is None:
        return None
    timeout_seconds = GITHUB_API_READ_TIMEOUT_SECONDS
    if deadline is not None:
        timeout_seconds = min(timeout_seconds, deadline - time.monotonic())
    if timeout_seconds <= 0:
        return None
    try:
        with subprocess.Popen(
            [
                client_path,
                GITHUB_API_SUBCOMMAND,
                GITHUB_API_HOST_OPTION,
                GITHUB_API_HOST,
                api_path,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as read_process:
            return _read_process_answer(read_process, timeout_seconds, stop_reading)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _read_process_answer(
    read_process: subprocess.Popen[bytes],
    timeout_seconds: float,
    stop_reading: threading.Event | None,
) -> object:
    give_up_at = time.monotonic() + timeout_seconds
    while True:
        if (stop_reading is not None and stop_reading.is_set()) or time.monotonic() >= give_up_at:
            read_process.kill()
            return None
        try:
            answer_bytes, _ = read_process.communicate(timeout=GITHUB_API_STOP_POLL_SECONDS)
        except subprocess.TimeoutExpired:
            continue
        return json.loads(answer_bytes) if read_process.returncode == 0 else None


def _numbered_receipt(
    head: str,
    finding_count: int,
    ruled_out_count: int,
    rulings: str,
    filed: str,
    pass_number: int,
) -> dict[str, object]:
    receipt = _receipt_fields(head, finding_count, ruled_out_count, RECEIPT_RULINGS_KEY, rulings)
    receipt[RECEIPT_PASS_KEY] = pass_number
    if filed:
        receipt[RECEIPT_FILED_KEY] = filed
    return receipt


def record_open_review(
    slug: str,
    head: str,
    finding_count: int,
    all_rulings: Sequence[str] = (),
    all_round_fields: dict[str, object] | None = None,
) -> Path:
    """Write the receipt for one review pass run before the pull request opens.

    The receipt names the branch checked out in the current folder when
    ``head`` is that branch's own work, so the gate credits fix commits on top
    of ``head`` only to that branch. Only the branch, its ``origin`` copy and
    the default branch that ``origin/HEAD`` names, local and on ``origin``,
    are read, so the check stays fast in a clone that tracks thousands of
    branches::

        on feature, origin/feature may also hold head   -> branch: feature
        on feature, only an unrelated branch holds head -> branch: feature
        on feature, origin/main holds head              -> no branch
        origin/HEAD is not set                          -> main is the default
        detached checkout, or a branch read fails       -> no branch

    A receipt with no branch counts only at ``head``.

    Args:
        slug: Repository as ``owner/name``.
        head: The commit the pass reviewed.
        finding_count: How many findings the pass reported.
        all_rulings: One ``path:line`` of evidence for each ruled out finding.
            Run in the checkout that holds ``head``.
        all_round_fields: The pass number, issue link and security count to keep.

    Returns:
        The receipt path written.

    Raises:
        ValueError: A ruling is malformed, repeated, or names a line ``head`` lacks.
    """
    problem = _ruling_problem(head, all_rulings)
    if problem:
        raise ValueError(problem)
    all_receipt_fields = _open_receipt(head, finding_count, all_rulings) | (all_round_fields or {})
    branch = _own_branch_of(head)
    if branch:
        all_receipt_fields[RECEIPT_BRANCH_KEY] = branch
    return _write_open_receipt(slug, head, all_receipt_fields)


def _own_branch_of(head: str) -> str | None:
    branch = _checkout_branch()
    return branch if branch and _is_own_work_of(branch, head) else None


def _checkout_branch() -> str | None:
    try:
        completed = subprocess.run(
            ["git", *ALL_CHECKOUT_BRANCH_ARGUMENTS],
            capture_output=True,
            text=True,
            timeout=RULING_LOOKUP_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout.strip() if completed.returncode == 0 else None


def _default_branch() -> str:
    try:
        completed = subprocess.run(
            ["git", *ALL_ORIGIN_HEAD_ARGUMENTS],
            capture_output=True,
            text=True,
            timeout=RULING_LOOKUP_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return FALLBACK_DEFAULT_BRANCH_NAME
    tracking_prefix = ORIGIN_TRACKING_REFERENCE_TEMPLATE.format(branch="")
    reference = completed.stdout.strip()
    if completed.returncode != 0 or not reference.startswith(tracking_prefix):
        return FALLBACK_DEFAULT_BRANCH_NAME
    return reference.removeprefix(tracking_prefix) or FALLBACK_DEFAULT_BRANCH_NAME


def _branches_at(head: str) -> list[str]:
    """Return the branches whose tip is a commit, for a detached checkout.

    ::

        feature and origin/feature point at head -> [feature]
        feature and backup point at head         -> [backup, feature]
        only the default branch points at head   -> []

    Args:
        head: The commit the pass reviewed.

    Returns:
        The branch names in order, the default branch left out.
    """
    all_prefixes = [
        LOCAL_BRANCH_REFERENCE_TEMPLATE.format(branch=""),
        ORIGIN_TRACKING_REFERENCE_TEMPLATE.format(branch=""),
    ]
    try:
        completed = subprocess.run(
            [
                "git",
                *ALL_HOLDING_REFERENCE_ARGUMENTS,
                POINTS_AT_OPTION_TEMPLATE.format(commit=head),
                *all_prefixes,
            ],
            capture_output=True,
            text=True,
            timeout=RULING_LOOKUP_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    local_prefix, tracking_prefix = all_prefixes
    all_branches = {
        each_reference.removeprefix(local_prefix).removeprefix(tracking_prefix)
        for each_reference in completed.stdout.split()
    } - {_default_branch(), "HEAD"}
    return sorted(all_branches)


def _is_own_work_of(branch: str, head: str) -> bool:
    default_branch = _default_branch()
    try:
        completed = subprocess.run(
            [
                "git",
                *ALL_HOLDING_REFERENCE_ARGUMENTS,
                CONTAINS_OPTION_TEMPLATE.format(commit=head),
                LOCAL_BRANCH_REFERENCE_TEMPLATE.format(branch=branch),
                ORIGIN_TRACKING_REFERENCE_TEMPLATE.format(branch=branch),
                LOCAL_BRANCH_REFERENCE_TEMPLATE.format(branch=default_branch),
                ORIGIN_TRACKING_REFERENCE_TEMPLATE.format(branch=default_branch),
            ],
            capture_output=True,
            text=True,
            timeout=RULING_LOOKUP_TIMEOUT_SECONDS,
            check=False,
            env={**os.environ, **ALL_STORED_HISTORY_GIT_SETTINGS},
        )
    except (OSError, subprocess.SubprocessError):
        return False
    if completed.returncode != 0:
        return False
    return all(
        _is_reference_of(each_reference, branch) for each_reference in completed.stdout.split()
    )


def _is_reference_of(reference: str, branch: str) -> bool:
    if reference == LOCAL_BRANCH_REFERENCE_TEMPLATE.format(branch=branch):
        return True
    remote_and_branch = reference.removeprefix(REMOTE_TRACKING_REFERENCE_PREFIX)
    return remote_and_branch != reference and remote_and_branch.partition("/")[2] == branch


def _write_open_receipt(slug: str, head: str, all_receipt_fields: dict[str, object]) -> Path:
    owner, repo = slug.split("/", 1)
    return _write_receipt_at(open_receipt_path(owner, repo, head), all_receipt_fields)


def _write_receipt(slug: str, number: int, all_receipt_fields: dict[str, object]) -> Path:
    owner, repo = slug.split("/", 1)
    return _write_receipt_at(receipt_path(owner, repo, number), all_receipt_fields)


def _write_receipt_at(path: Path, all_receipt_fields: dict[str, object]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial_path = path.with_suffix(PARTIAL_RECEIPT_SUFFIX_TEMPLATE.format(process_id=os.getpid()))
    partial_path.write_text(json.dumps(all_receipt_fields) + "\n", encoding="utf-8")
    os.replace(partial_path, path)
    return path


def _receipt_fields(
    head: str, finding_count: int, ruled_out_count: int, ruling_key: str, ruling_entry: object
) -> dict[str, object]:
    receipt: dict[str, object] = {RECEIPT_HEAD_KEY: head, RECEIPT_FINDINGS_KEY: finding_count}
    if ruled_out_count:
        receipt[RECEIPT_RULED_OUT_KEY] = ruled_out_count
        receipt[ruling_key] = ruling_entry
    return receipt


def _blob_line_count(head: str, file_path: str) -> int:
    try:
        completed = subprocess.run(
            ["git", "cat-file", "blob", f"{head}:{file_path}"],
            capture_output=True,
            timeout=RULING_LOOKUP_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return 0
    return _line_count(completed.stdout) if completed.returncode == 0 else 0


def _unproven_rulings(head: str, all_rulings: Sequence[str]) -> list[str]:
    all_line_counts: dict[str, int] = {}
    all_unproven: list[str] = []
    for each_ruling in all_rulings:
        file_path, _, line_number = each_ruling.rpartition(":")
        if file_path not in all_line_counts:
            all_line_counts[file_path] = _blob_line_count(head, file_path)
        if int(line_number) > all_line_counts[file_path]:
            all_unproven.append(each_ruling)
    return all_unproven


def _line_count(content: bytes) -> int:
    if not content:
        return 0
    return content.count(b"\n") + (0 if content.endswith(b"\n") else 1)


def _split_rulings(rulings: str) -> list[str]:
    all_entries = (each_entry.strip() for each_entry in rulings.split(RULING_SEPARATOR))
    return [each_entry for each_entry in all_entries if each_entry]


def _open_receipt(
    head: str, finding_count: int, all_rulings: Sequence[str]
) -> dict[str, object]:
    return _receipt_fields(
        head, finding_count, len(all_rulings), RECEIPT_RULING_LINES_KEY, list(all_rulings)
    )


def _ruling_problem(head: str, all_rulings: Sequence[str]) -> str | None:
    all_malformed = [
        each_ruling
        for each_ruling in all_rulings
        if RULING_REFERENCE_PATTERN.fullmatch(each_ruling) is None
    ]
    if all_malformed:
        return (
            "--rulings needs path:line, with / between folders, no backslash, colon, comma "
            "or . and .. segment in the path, and a line from 1, not "
            f"{RULING_SEPARATOR.join(all_malformed)}"
        )
    if len(set(all_rulings)) != len(all_rulings):
        return "--rulings needs a different path:line for each finding"
    all_unproven = _unproven_rulings(head, all_rulings)
    if all_unproven:
        return (
            f"run this in the checkout that holds {head}; it has no file and line at "
            f"{RULING_SEPARATOR.join(all_unproven)}"
        )
    return None


def _checked_open_rulings(
    parser: argparse.ArgumentParser, parsed: argparse.Namespace
) -> list[str]:
    if parsed.ruled_out < 0 or parsed.ruled_out > parsed.findings:
        parser.error("--ruled-out must be between 0 and the finding count")
    all_rulings = _split_rulings(parsed.rulings)
    if len(all_rulings) != parsed.ruled_out:
        parser.error("--rulings needs one path:line for each finding --ruled-out counts")
    return all_rulings


def _refuse_an_open_pass_on_a_numbered_review(
    parser: argparse.ArgumentParser,
    owner: str,
    repo: str,
    all_pull_requests: list[dict[str, object]],
) -> None:
    for each_pull_request in all_pull_requests:
        number = each_pull_request.get(PULL_REQUEST_NUMBER_KEY)
        if (
            each_pull_request.get(PULL_REQUEST_STATE_KEY) == PULL_REQUEST_OPEN_STATE
            and isinstance(number, int)
            and read_receipt(receipt_path(owner, repo, number)) is not None
        ):
            parser.error(
                f"pull request {number} is open on this branch and holds its review rounds: "
                f"record this pass with {number} in place of {OPEN_TARGET_WORD}"
            )


def _rounds_apart_from(head: str, all_rounds: list[dict[str, object]]) -> list[dict[str, object]]:
    return [
        each_round
        for each_round in all_rounds
        if not same_commit(str(each_round[RECEIPT_HEAD_KEY]), head)
    ]


def _checked_open_round(
    parser: argparse.ArgumentParser, parsed: argparse.Namespace
) -> tuple[int, dict[str, object]]:
    owner, repo = parsed.slug.split("/", 1)
    stored_receipt = read_receipt(open_receipt_path(owner, repo, parsed.head)) or {}
    all_security_fields = _checked_security_fields(parser, parsed, stored_receipt)
    branch = _own_branch_of(parsed.head) or stored_receipt.get(RECEIPT_BRANCH_KEY)
    all_rounds: list[dict[str, object]] = []
    all_branches = [str(branch)] if branch else _branches_at(parsed.head)
    for each_branch in all_branches if is_round_capped(owner, repo) else []:
        all_pull_requests = _branch_pull_requests(
            owner, repo, each_branch, is_required=bool(parsed.filed.strip())
        )
        _refuse_an_open_pass_on_a_numbered_review(parser, owner, repo, all_pull_requests)
        all_rounds = max(
            all_rounds, _current_rounds(owner, repo, each_branch, all_pull_requests), key=len
        )
    all_other_rounds = _rounds_apart_from(parsed.head, all_rounds)
    is_counted = len(all_other_rounds) < len(all_rounds)
    pass_number = len(all_other_rounds) + 1
    if is_counted and not parsed.filed.strip():
        pass_number = recorded_pass_number(stored_receipt)
    if parsed.filed.strip() and not is_past_full_passes(pass_number):
        parser.error(
            f"an {OPEN_TARGET_WORD} pass cannot take --filed on pass {pass_number}, "
            "so fix its findings in new commits and open the pull request. Findings are "
            f"filed only after {FULL_REVIEW_PASS_COUNT} full passes with fixes, counted from the "
            "checkout of the branch"
        )
    if parsed.filed.strip() and not branch:
        parser.error("--filed needs the round count: run this from the checkout of the branch you will open")
    filed = _checked_filed_link(parser, parsed, pass_number)
    if not is_counted and is_past_full_passes(len(all_other_rounds)):
        _refuse_a_round_past_the_cap(parser, parsed, all_other_rounds[-1])
    all_round_fields = all_security_fields | ({RECEIPT_FILED_KEY: filed} if filed else {})
    if branch:
        all_round_fields[RECEIPT_BRANCH_KEY] = branch
        if is_round_capped(owner, repo):
            all_round_fields[RECEIPT_PASS_KEY] = pass_number
    return pass_number, all_round_fields


def _record_open_pass(
    parser: argparse.ArgumentParser, parsed: argparse.Namespace, stdout: TextIO
) -> int:
    if parsed.findings < 0:
        parser.error("findings must be zero or more")
    if not OPEN_RECEIPT_HEAD_PATTERN.fullmatch(parsed.head):
        parser.error(f"an {OPEN_TARGET_WORD} pass needs the full 40 character commit")
    all_rulings = _checked_open_rulings(parser, parsed)
    pass_number, all_round_fields = _checked_open_round(parser, parsed)
    try:
        receipt_written = record_open_review(
            parsed.slug, parsed.head, parsed.findings, all_rulings, all_round_fields
        )
    except ValueError as problem:
        parser.error(str(problem))
    if is_clean_open_pass(_open_receipt(parsed.head, parsed.findings, all_rulings)):
        ruled_out_note = (
            f" ({parsed.ruled_out} findings ruled out: {RULING_SEPARATOR.join(all_rulings)})"
            if parsed.ruled_out
            else ""
        )
        stdout.write(f"CLEAN {parsed.slug} {OPEN_TARGET_WORD} {parsed.head}{ruled_out_note}\n")
        return 0
    if RECEIPT_FILED_KEY in all_round_fields:
        stdout.write(
            f"FILED {parsed.slug} {OPEN_TARGET_WORD} {parsed.head} (open the pull request, then "
            "record this same pass with its number and the same --filed link before the merge, "
            f"with no new review){_follow_up_note(parsed.slug)}\n"
        )
        return 0
    if not (read_receipt(receipt_written) or {}).get(RECEIPT_BRANCH_KEY):
        stdout.write(
            f"REVIEWED {parsed.slug} {OPEN_TARGET_WORD} {parsed.head} {parsed.findings} findings, "
            f"recorded with no branch, so the pass counts only at {parsed.head} itself and fix "
            "commits on top of it get no credit yet. This folder has no checkout branch whose own "
            f"work {parsed.head} is: it is another folder, a detached HEAD, or the default branch "
            f"(origin/HEAD, else main) already holds {parsed.head}. Run "
            "this command again from the checkout of the branch you will open, with that branch "
            "checked out. When the default branch holds it, the commit is not this branch's own "
            "work, so review this branch's own commits\n"
        )
        return 1
    next_step = (
        _unfiled_note(parsed.slug, pass_number, "", "")
        if is_past_full_passes(pass_number) and not parsed.security
        else f" (fix them in new commits on top of {parsed.head}, re-verify the new head with a "
        "fresh review pass and receipt, then open the pull request)"
    )
    stdout.write(
        f"REVIEWED {parsed.slug} {OPEN_TARGET_WORD} {parsed.head} {parsed.findings} findings{next_step}\n"
    )
    return 1


def main(all_arguments: Sequence[str], stdout: TextIO = sys.stdout) -> int:
    """Record one pass and print its verdict line.

    Args:
        all_arguments: Command arguments after the program name.
        stdout: Stream that receives the verdict.

    Returns:
        0 for a clean pass or a pass whose open findings were filed after three full
        passes, and 1 for a pass with findings still open.
    """
    parser = argparse.ArgumentParser(prog="merge_review_receipt")
    parser.add_argument("slug", help="Repository as owner/name.")
    parser.add_argument(
        "number", help=f"Pull request number, or {OPEN_TARGET_WORD} before the pull request opens."
    )
    parser.add_argument("head", help="The head commit the pass reviewed.")
    parser.add_argument("findings", type=int, help="Findings the pass reported.")
    parser.add_argument(
        "--ruled-out", type=int, default=0, help="Findings ruled out with file:line evidence."
    )
    parser.add_argument(
        "--rulings",
        default="",
        help=(
            "Link to the posted rulings. For an open pass, a different path:line for each "
            "ruled out finding, comma separated."
        ),
    )
    parser.add_argument(
        "--filed",
        default="",
        help=(
            "Link to the one issue in this repository that lists the findings this pass "
            f"left open. Only from pass {FULL_REVIEW_PASS_COUNT + 1}, after "
            f"{FULL_REVIEW_PASS_COUNT} full passes with fixes."
        ),
    )
    parser.add_argument(
        "--security",
        type=int,
        default=0,
        help="Security findings left open, which are fixed in this pull request and never filed.",
    )
    parsed = parser.parse_args(all_arguments)
    if not REPOSITORY_SLUG_PATTERN.fullmatch(parsed.slug) or ".." in parsed.slug:
        parser.error("slug must be owner/name")
    is_open_pass = parsed.number == OPEN_TARGET_WORD
    if not is_open_pass and not parsed.number.isdigit():
        parser.error(f"number must be a pull request number or {OPEN_TARGET_WORD}")
    parsed.number = parsed.number if is_open_pass else int(parsed.number)
    all_damaged_paths = unreadable_receipts_in(*parsed.slug.split("/", 1))
    if all_damaged_paths:
        parser.error(
            f"the stored receipt {all_damaged_paths[0]} cannot be read, and it may hold an open security "
            "finding: restore it, or remove it and record again each pass it held, then run this again"
        )
    record_pass = _record_open_pass if is_open_pass else _record_numbered_pass
    try:
        return record_pass(parser, parsed, stdout)
    except UnreadPullRequestsError as problem:
        parser.error(str(problem))


def _is_among(head: str, all_heads: Sequence[str]) -> bool:
    return any(same_commit(each_head, head) for each_head in all_heads)


def _checked_security_fields(
    parser: argparse.ArgumentParser,
    parsed: argparse.Namespace,
    *all_stored_receipts: dict[str, object],
) -> dict[str, object]:
    """Return the security fields to store, or stop on a record that would lose a finding.

    A head once recorded with a security finding never takes ``--filed``, and
    a later record of it keeps ``--security`` or rules out every finding. The
    heads carry over from receipt to receipt, so a record of another head in
    between does not clear them, and the receipts of every pull request in
    the repository are read.

    Args:
        parser: The parser that reports the refusal.
        parsed: The parsed command.
        all_stored_receipts: The receipts already stored for the pull request and the head.

    Returns:
        The open security count and the heads that held one, each left out when empty.
    """
    if not 0 <= parsed.security <= parsed.findings - parsed.ruled_out:
        parser.error("--security must be between 0 and the findings left after --ruled-out")
    all_security_heads = [
        each_head
        for each_receipt in all_stored_receipts
        for each_head in security_heads_of(each_receipt)
    ]
    is_security_head = _is_among(parsed.head, all_security_heads) or any(
        _is_among(parsed.head, security_heads_of(each_receipt))
        for each_receipt in numbered_receipts_in(*parsed.slug.split("/", 1))
    )
    if parsed.filed.strip() and (parsed.security or is_security_head):
        parser.error("a security finding is never filed: fix it in this pull request, then review the new head")
    if is_security_head and not parsed.security and not 0 < parsed.findings == parsed.ruled_out:
        parser.error(
            "this head is recorded with a security finding: fix it and review the new head, record "
            "it again with --security, or rule out every finding with --ruled-out and --rulings"
        )
    if parsed.security or is_security_head:
        all_security_heads.append(parsed.head)
    all_fields: dict[str, object] = {RECEIPT_SECURITY_KEY: parsed.security} if parsed.security else {}
    if all_security_heads:
        all_fields[RECEIPT_SECURITY_HEADS_KEY] = list(dict.fromkeys(all_security_heads))
    return all_fields


def _checked_filed_link(
    parser: argparse.ArgumentParser, parsed: argparse.Namespace, pass_number: int
) -> str:
    filed = parsed.filed.strip()
    if not filed:
        return filed
    owner, repo = parsed.slug.split("/", 1)
    if not is_issue_link_in(filed, owner, repo, parsed.number):
        parser.error(
            f"--filed needs the link of an issue in {parsed.slug}, and not this pull request's own number"
        )
    if parsed.findings - parsed.ruled_out < 1:
        parser.error("--filed needs findings left after --ruled-out to file")
    if not is_past_full_passes(pass_number):
        parser.error(
            f"--filed is for pass {FULL_REVIEW_PASS_COUNT + 1} or later, and this is pass "
            f"{pass_number}. The first {FULL_REVIEW_PASS_COUNT} full passes with fixes come "
            "first: fix and push every finding, then review the new head."
        )
    if not _is_served_issue(filed, owner, repo):
        parser.error(
            f"--filed {filed} is not an issue GitHub serves in {parsed.slug}: file the issue "
            "first and pass its link, and check that gh can read the repository"
        )
    return filed


def _is_served_issue(link: str, owner: str, repo: str) -> bool:
    """Return whether GitHub serves the link as an issue of this repository.

    The link must name an issue that exists, that is not a pull request, and
    whose page GitHub gives in this same repository::

        issue 40 exists in acme/tools                 -> served
        no issue 40, or gh cannot read the repository -> not served
        40 is a pull request                          -> not served
        GitHub answers with acme/elsewhere issue 7    -> not served

    Args:
        link: The issue link the pass names, already matched to this repository.
        owner: Repository owner.
        repo: Repository name.

    Returns:
        True when the GitHub API answers with that same issue.
    """
    issue_match = FILED_ISSUE_LINK_PATTERN.fullmatch(link)
    if issue_match is None:
        return False
    served_issue = _github_answer(
        FILED_ISSUE_API_PATH_TEMPLATE.format(owner=owner, repo=repo, number=issue_match["number"])
    )
    return (
        isinstance(served_issue, dict)
        and FILED_ISSUE_PULL_REQUEST_KEY not in served_issue
        and str(served_issue.get(FILED_ISSUE_PAGE_KEY, "")).casefold() == link.casefold()
    )


def _checked_rulings_link(parser: argparse.ArgumentParser, parsed: argparse.Namespace) -> str:
    rulings = parsed.rulings.strip()
    if parsed.ruled_out < 0 or parsed.ruled_out > parsed.findings:
        parser.error("--ruled-out must be between 0 and the finding count")
    if parsed.ruled_out and not rulings:
        parser.error("--ruled-out needs --rulings, a link to the posted rulings")
    if rulings and not parsed.ruled_out:
        parser.error("--rulings needs --ruled-out, the count of findings it rules out")
    return rulings


def _record_numbered_pass(
    parser: argparse.ArgumentParser, parsed: argparse.Namespace, stdout: TextIO
) -> int:
    rulings = _checked_rulings_link(parser, parsed)
    owner, repo = parsed.slug.split("/", 1)
    open_receipt = _open_receipt_named(parser, owner, repo, parsed.head)
    all_security_fields = _checked_security_fields(
        parser, parsed, read_receipt(receipt_path(owner, repo, parsed.number)) or {}, open_receipt
    )
    is_filed_before_open = (
        is_round_capped(owner, repo)
        and is_filed_receipt(open_receipt, owner, repo, 0)
        and open_receipt.get(RECEIPT_BRANCH_KEY) == _pull_request_branch(owner, repo, parsed.number)
    )
    pass_number = (
        recorded_pass_number(open_receipt)
        if is_filed_before_open
        else _next_pass_number(
            parsed.slug, parsed.number, parsed.head, should_read_github=bool(parsed.filed.strip())
        )
    )
    filed = _checked_filed_link(parser, parsed, pass_number)
    if is_past_full_passes(pass_number):
        previous_round = _round_before_number(owner, repo, parsed.number, parsed.head)
        _refuse_a_round_past_the_cap(parser, parsed, previous_round, parsed.number)
    receipt = all_security_fields | _numbered_receipt(
        parsed.head, parsed.findings, parsed.ruled_out, rulings, filed, pass_number
    )
    _write_receipt(parsed.slug, parsed.number, receipt)
    target = f"{parsed.slug}#{parsed.number} {parsed.head}"
    if is_clean_receipt(receipt, owner, repo, parsed.number):
        ruled_out_note = (
            f" ({parsed.ruled_out} findings ruled out: {rulings})" if parsed.ruled_out else ""
        )
        stdout.write(f"CLEAN {target}{ruled_out_note}\n")
        return 0
    if is_filed_receipt(receipt, owner, repo, parsed.number):
        stdout.write(f"FILED {target} ({parsed.findings - parsed.ruled_out} findings filed: {filed}){_follow_up_note(parsed.slug)}\n")
        return 0
    unfiled_note = "" if parsed.security else _unfiled_note(parsed.slug, pass_number, filed, rulings)
    stdout.write(f"REVIEWED {target} {parsed.findings} findings{unfiled_note}\n")
    return 1


def _follow_up_note(slug: str) -> str:
    return ". Fix them in a follow-up pull request" if is_round_capped(*slug.split("/", 1)) else ""


def _unfiled_note(slug: str, pass_number: int, filed: str, rulings: str) -> str:
    if not is_past_full_passes(pass_number):
        return ""
    if filed and rulings:
        return (
            f" (pass {pass_number}: not filed, because --rulings {rulings} is not an issue "
            "comment link (#issuecomment-) on this pull request; post the rulings as a comment "
            "on this pull request and record this pass again with that link)"
        )
    return (
        f" (pass {pass_number}: {FULL_REVIEW_PASS_COUNT} full passes are done, so file "
        "these findings in one issue and record this pass again with --filed <issue url>; "
        f"fix a security finding in this pull request instead){_follow_up_note(slug)}"
    )


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
