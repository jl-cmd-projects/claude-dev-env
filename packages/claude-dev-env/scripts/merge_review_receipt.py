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
findings, a new follow-up pull request fixes them, and the pass is recorded with
its link. Its body says ``Follow-up to #12``. A repository on the preset list
lists the findings in one conversation comment that opens with the late notes
marker, names the reviewed commit in full and says they need no reply, and gives
its link. No repository files an issue.
Findings the pass rules out are left out::

    python3 merge_review_receipt.py owner/name 12 aaa9999 3 --ruled-out 1 --rulings <url> --filed <pull request url>
        -> FILED owner/name#12 aaa9999 (2 findings filed: <pull request url>)

Before pass 4, ``--filed`` is refused. The script reads the link through
the GitHub command-line client and refuses one that GitHub does not serve in
that repository, and a pull request that is closed or names no such parent.

One review pass runs before the pull request exists. It names ``open`` in
place of the number and records the head it reviewed. Its findings are fixed
in new commits on top of that head, and the pull request opens with no
second pass::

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
record it again from the checkout. Each ``open`` pass counts toward the three
full passes when ``--rounds`` names its commit, outside a repository on the preset
list. From pass 4, ``--rounds`` lets the pull request open with findings left, and the
merge asks for the follow-up pull request. A fifth pass on a branch is refused while the last one left findings unfiled, unless
``--security`` counts one of them as a security finding, which is never filed. It allows a merge pinned to that same
head only when the ``open`` pass found zero findings. Ruled-out findings need
a numbered pass that links the rulings comment on the pull request.
"""

from __future__ import annotations

import argparse
import functools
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
from pathlib import Path
from typing import TextIO

hooks_directory = str(Path(__file__).resolve().parent.parent / "hooks")
if hooks_directory not in sys.path:
    sys.path.insert(0, hooks_directory)

from blocking.merge_review_gate_parts.receipts import (
    has_open_security_finding,
    has_open_security_review,
    is_clean_open_pass,
    is_clean_receipt,
    is_filed_receipt,
    is_filed_link_in,
    is_past_full_passes,
    is_round_capped,
    listed_heads,
    numbered_receipts_of,
    open_rounds_on,
    open_receipt_path,
    read_receipt,
    receipt_path,
    recorded_pass_number,
    same_commit,
)
from hooks_constants.followup_pr_dedupe_constants import FOLLOWUP_PARENT_PATTERN
from hooks_constants.merge_review_gate_constants import (
    ALL_CHECKOUT_BRANCH_ARGUMENTS,
    ALL_HOLDING_REFERENCE_ARGUMENTS,
    ALL_ORIGIN_HEAD_ARGUMENTS,
    ALL_OWN_COMMITS_ARGUMENTS,
    ALL_STORED_HISTORY_GIT_SETTINGS,
    COMMENT_STEP,
    COMMIT_SHA_KEY,
    COMMIT_STATUSES_API_PATH_TEMPLATE,
    CONTAINS_OPTION_TEMPLATE,
    CREATOR_LOGIN_KEY,
    CREATOR_TYPE_KEY,
    EARLIER_COMMIT_READ_LIMIT,
    FAILED_REVIEW_STATUS_STATE,
    FALLBACK_DEFAULT_BRANCH_NAME,
    FILED_ISSUE_API_PATH_TEMPLATE,
    FILED_LINK_PATTERN,
    FILED_ISSUE_PAGE_KEY,
    FILED_ISSUE_PULL_REQUEST_KEY,
    FINDINGS_COMMENT_API_PATH_TEMPLATE,
    FINDINGS_COMMENT_HEAD_PATTERN,
    FINDINGS_COMMENT_LINK_PATTERN,
    FINDINGS_COMMENT_NOTE_PATTERN,
    FINDINGS_COMMENT_NOTICE,
    FINDINGS_COMMENT_OPENING,
    FOLLOW_UP_STEP_TEMPLATE,
    OPEN_PULL_REQUEST_STATE,
    PULL_REQUEST_BODY_KEY,
    PULL_REQUEST_MERGED_AT_KEY,
    PULL_REQUEST_STATE_KEY,
    FULL_REVIEW_PASS_COUNT,
    GITHUB_API_CLIENT_NAME,
    GITHUB_API_HOST,
    GITHUB_API_HOST_OPTION,
    GITHUB_API_READ_TIMEOUT_SECONDS,
    GITHUB_API_STOP_POLL_SECONDS,
    GITHUB_API_SUBCOMMAND,
    GITHUB_COUNT_DEADLINE_SECONDS,
    ISO_DATE_LENGTH,
    DEFAULT_BRANCH_FETCH_STEP,
    LOCAL_BRANCH_REFERENCE_TEMPLATE,
    MERGE_REVIEW_STATUS_CONTEXT,
    OPEN_HEAD_PATTERN,
    OPEN_RECEIPT_HEAD_PATTERN,
    OPEN_TARGET_WORD,
    ORIGIN_TRACKING_REFERENCE_TEMPLATE,
    PENDING_REVIEW_STATE,
    PULL_REQUEST_API_PATH_TEMPLATE,
    RECEIPT_REVIEWED_HEADS_KEY,
    RECEIPT_ROUND_KEY,
    RECEIPT_SECURITY_HEADS_KEY,
    RECEIPT_SECURITY_KEY,
    PULL_REQUEST_COMMITS_API_PATH_TEMPLATE,
    PULL_REQUEST_COMMITS_PAGE_LIMIT,
    PULL_REQUEST_COMMITS_PAGE_SIZE,
    PULL_REQUEST_CREATED_AT_KEY,
    PULL_REQUEST_REVIEWS_API_PATH_TEMPLATE,
    PULL_REQUEST_REVIEWS_PAGE_LIMIT,
    PULL_REQUEST_REVIEWS_PAGE_SIZE,
    RECEIPT_BRANCH_KEY,
    RECEIPT_FILED_KEY,
    RECEIPT_FINDINGS_KEY,
    RECEIPT_HEAD_KEY,
    RECEIPT_PASS_KEY,
    RECEIPT_RULED_OUT_KEY,
    RECEIPT_RULING_LINES_KEY,
    RECEIPT_RULINGS_KEY,
    REMOTE_TRACKING_REFERENCE_PREFIX,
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
        filed: Link to the follow-up that takes the findings left open, empty when there is none.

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
    again, such as after posting rulings or comments, keeps its pass,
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

    A previous receipt that cannot be read counts as no receipt. A local pass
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


def _open_rounds(owner: str, repo: str, head: str) -> list[dict[str, object]]:
    """Return the open passes a head builds on, recorded on the checked-out branch.

    The branch may hold older work, so this count alone only stops a review
    round. Filing takes those of them that ``--rounds`` names::

        4 passes on earlier commits of the branch   -> 4 passes
        a detached checkout, or another branch      -> none
        a repository on the preset list             -> none

    Args:
        owner: Repository owner.
        repo: Repository name.
        head: The commit under review.

    Returns:
        The receipts, oldest commit first.
    """
    branch = _own_branch_of(head) if is_round_capped(owner, repo) else None
    return open_rounds_on(owner, repo, branch, _own_commits_up_to(head) or []) if branch else []


def _named_rounds(parser: argparse.ArgumentParser, parsed: argparse.Namespace) -> list[str]:
    """Return the earlier rounds ``--rounds`` names, after checking each one.

    Args:
        parser: Parser that reports a problem.
        parsed: The parsed command.

    Returns:
        The distinct commits, each an earlier round ``_open_rounds`` returns.
    """
    all_named_heads = {each_name.casefold() for each_name in _split_rulings(parsed.rounds)}
    if not all_named_heads:
        return []
    owner, repo = parsed.slug.split("/", 1)
    if not is_round_capped(owner, repo):
        parser.error("--rounds is for a repository outside the preset list")
    if parsed.number != OPEN_TARGET_WORD and not parsed.filed.strip():
        parser.error("on a pull request, --rounds goes with --filed")
    if not _own_commits_up_to(parsed.head):
        parser.error(
            f"--rounds found no commit that {parsed.head} has and the default branch does not. "
            f"{DEFAULT_BRANCH_FETCH_STEP}, then record this pass again"
        )
    all_earlier_rounds = _rounds_apart_from(parsed.head, _open_rounds(owner, repo, parsed.head))
    all_unknown_heads = sorted(
        all_named_heads.difference(
            str(each_round[RECEIPT_HEAD_KEY]).casefold() for each_round in all_earlier_rounds
        )
    )
    if all_unknown_heads:
        parser.error(
            f"--rounds takes full commits with an {OPEN_TARGET_WORD} receipt for {parsed.slug} on the "
            f"checked-out branch, which {parsed.head} builds on and the default branch does not hold. "
            f"Not one: {all_unknown_heads}"
        )
    return sorted(all_named_heads)


@functools.cache
def _own_commits_up_to(head: str) -> list[str] | None:
    default_reference = ORIGIN_TRACKING_REFERENCE_TEMPLATE.format(branch=_default_branch())
    try:
        completed = subprocess.run(
            ["git", *ALL_OWN_COMMITS_ARGUMENTS, head, f"^{default_reference}"],
            capture_output=True,
            text=True,
            timeout=RULING_LOOKUP_TIMEOUT_SECONDS,
            check=False,
            env={**os.environ, **ALL_STORED_HISTORY_GIT_SETTINGS},
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout.split() if completed.returncode == 0 else None


def _rounds_apart_from(head: str, all_rounds: list[dict[str, object]]) -> list[dict[str, object]]:
    return [
        each_round
        for each_round in all_rounds
        if not same_commit(str(each_round[RECEIPT_HEAD_KEY]), head)
    ]


def _distinct_heads(all_heads: Sequence[str]) -> list[str]:
    all_distinct_heads: list[str] = []
    for each_head in all_heads:
        if not any(same_commit(each_head, each_known) for each_known in all_distinct_heads):
            all_distinct_heads.append(each_head)
    return all_distinct_heads


def _reviewed_heads(all_receipt_fields: dict[str, object] | None) -> list[str]:
    if not all_receipt_fields:
        return []
    return _distinct_heads(
        [
            *listed_heads(all_receipt_fields, RECEIPT_REVIEWED_HEADS_KEY),
            str(all_receipt_fields.get(RECEIPT_HEAD_KEY)),
        ]
    )


def _refuse_a_round_past_the_cap(
    parser: argparse.ArgumentParser,
    parsed: argparse.Namespace,
    all_last_round_fields: dict[str, object],
    number: int = 0,
) -> None:
    owner, repo = parsed.slug.split("/", 1)
    if (
        not is_round_capped(owner, repo)
        or has_open_security_finding(all_last_round_fields)
        or is_clean_open_pass(all_last_round_fields)
        or is_clean_receipt(all_last_round_fields, owner, repo, number)
        or is_filed_receipt(all_last_round_fields, owner, repo, number)
    ):
        return
    parser.error(
        f"the review rounds are used up: {FULL_REVIEW_PASS_COUNT} rounds with fixes and one more are "
        f"done, and the last one, at {all_last_round_fields.get(RECEIPT_HEAD_KEY)}, left findings that are not "
        f"security findings. For that head: {_follow_up_step(parsed.slug, number)}. "
        "If a later commit here already fixes them, revert it here and put it in the follow-up. "
        "If one is a security finding, record that head again with --security <count> instead. If "
        "those rounds reviewed other work, record this one from a new branch name"
    )


def _checked_security_fields(
    parser: argparse.ArgumentParser, parsed: argparse.Namespace, is_clean: bool
) -> dict[str, object]:
    if not 0 <= parsed.security <= parsed.findings - parsed.ruled_out:
        parser.error("--security must be between 0 and the findings left after --ruled-out")
    if parsed.security and parsed.filed.strip():
        parser.error("a security finding is never filed: fix it in this pull request, then review the new head")
    owner, repo = parsed.slug.split("/", 1)
    numbered_receipt = read_receipt(receipt_path(owner, repo, parsed.number)) or {}
    is_security_head = has_open_security_review(repo, parsed.head) or any(
        same_commit(each_head, parsed.head)
        for _number, each_receipt in numbered_receipts_of(repo)
        for each_head in _security_heads(each_receipt)
    )
    if is_security_head and not parsed.security and not (parsed.ruled_out and is_clean):
        parser.error(
            "this head is recorded with an open security finding, which is never filed: fix it and review "
            "the new head, record it again with --security, or rule out every finding with --ruled-out "
            "and --rulings"
        )
    all_held_heads = [
        each_head
        for each_head in _security_heads(numbered_receipt)
        if not same_commit(each_head, parsed.head)
    ] + ([parsed.head] if parsed.security else [])
    return ({RECEIPT_SECURITY_KEY: parsed.security} if parsed.security else {}) | (
        {RECEIPT_SECURITY_HEADS_KEY: all_held_heads} if all_held_heads else {}
    )


def _security_heads(all_receipt_fields: dict[str, object]) -> list[str]:
    all_heads = listed_heads(all_receipt_fields, RECEIPT_SECURITY_HEADS_KEY)
    if has_open_security_finding(all_receipt_fields):
        all_heads.append(str(all_receipt_fields.get(RECEIPT_HEAD_KEY)))
    return all_heads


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
    count is 0 when any page of the list cannot be read or the head is not in
    it, so it only ever raises a pass. A commit counts once, when either
    source below shows a review round on it:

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
    all_earlier_shas = _commits_before_head(owner, repo, number, head, deadline)
    if all_earlier_shas is None:
        return 0
    all_bot_reviewed_shas = _bot_reviewed_earlier_heads(
        owner, repo, number, head, all_earlier_shas, deadline
    )
    if len(all_bot_reviewed_shas) >= FULL_REVIEW_PASS_COUNT:
        return FULL_REVIEW_PASS_COUNT
    all_status_shas = [
        each_sha
        for each_sha in _status_read_shas(owner, repo, number, head, all_earlier_shas, deadline)
        if not any(same_commit(each_sha, each_reviewed) for each_reviewed in all_bot_reviewed_shas)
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
        return _count_failed_reviews(all_reads, len(all_bot_reviewed_shas))
    finally:
        stop_reading.set()
        executor.shutdown(wait=True, cancel_futures=True)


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
        all_round_fields: The pass number, findings link and security count to keep.

    Returns:
        The receipt path written.

    Raises:
        ValueError: A ruling is malformed, repeated, or names a line ``head`` lacks.
    """
    problem = _ruling_problem(head, all_rulings)
    if problem:
        raise ValueError(problem)
    all_receipt_fields = _open_receipt(head, finding_count, all_rulings) | (all_round_fields or {})
    _forget_git_answers()
    branch = _own_branch_of(head)
    if branch:
        all_receipt_fields[RECEIPT_BRANCH_KEY] = branch
    return _write_open_receipt(slug, head, all_receipt_fields)


@functools.cache
def _own_branch_of(head: str) -> str | None:
    branch = _checkout_branch()
    return branch if branch and _is_own_work_of(branch, head) else None


def _forget_git_answers() -> None:
    for each_read in (_own_commits_up_to, _own_branch_of, _checkout_branch, _default_branch):
        each_read.cache_clear()


@functools.cache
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


@functools.cache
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
    all_holding_references = completed.stdout.split()
    if not all_holding_references:
        branch_reference = LOCAL_BRANCH_REFERENCE_TEMPLATE.format(branch=branch)
        default_reference = ORIGIN_TRACKING_REFERENCE_TEMPLATE.format(branch=default_branch)
        local_default_reference = LOCAL_BRANCH_REFERENCE_TEMPLATE.format(branch=default_branch)
        return (
            _is_ancestor(branch_reference, head) is True
            and _is_ancestor(branch_reference, default_reference) is False
            and _is_ancestor(branch_reference, local_default_reference) is not True
            and not _is_on_a_named_branch(head)
        )
    return all(
        _is_reference_of(each_reference, branch) for each_reference in all_holding_references
    )


def _is_on_a_named_branch(head: str) -> bool:
    completed = _quiet_history_read(
        [
            *ALL_HOLDING_REFERENCE_ARGUMENTS,
            CONTAINS_OPTION_TEMPLATE.format(commit=head),
            LOCAL_BRANCH_REFERENCE_TEMPLATE.format(branch="").rstrip("/"),
            ORIGIN_TRACKING_REFERENCE_TEMPLATE.format(branch="").rstrip("/"),
        ]
    )
    return completed is None or completed.returncode != 0 or bool(completed.stdout.strip())


def _is_ancestor(earlier: str, later: str) -> bool | None:
    completed = _quiet_history_read(["merge-base", "--is-ancestor", earlier, later])
    return None if completed is None else {0: True, 1: False}.get(completed.returncode)


def _quiet_history_read(all_arguments: Sequence[str]) -> subprocess.CompletedProcess[bytes] | None:
    try:
        return subprocess.run(
            ["git", *all_arguments],
            capture_output=True,
            timeout=RULING_LOOKUP_TIMEOUT_SECONDS,
            check=False,
            env={**os.environ, **ALL_STORED_HISTORY_GIT_SETTINGS},
        )
    except (OSError, subprocess.SubprocessError):
        return None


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
    path.write_text(json.dumps(all_receipt_fields) + "\n", encoding="utf-8")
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


def _checked_open_round(
    parser: argparse.ArgumentParser, parsed: argparse.Namespace, is_clean: bool
) -> tuple[int, int, dict[str, object]]:
    owner, repo = parsed.slug.split("/", 1)
    if parsed.filed.strip():
        capped_step = (
            f". From pass {FULL_REVIEW_PASS_COUNT + 1}, --rounds alone lets the pull request open, and its "
            "follow-up pull request comes after that"
            if is_round_capped(owner, repo)
            else ""
        )
        parser.error(
            f"an {OPEN_TARGET_WORD} pass cannot take --filed, so fix its findings in new commits and "
            f"open the pull request{capped_step}"
        )
    all_named_rounds = _named_rounds(parser, parsed)
    pass_number = len(all_named_rounds) + 1
    if all_named_rounds and is_clean:
        parser.error("--rounds is for a pass that leaves findings: record this clean pass without it")
    if all_named_rounds and (parsed.security or not is_past_full_passes(pass_number)):
        parser.error(
            f"--rounds is for pass {FULL_REVIEW_PASS_COUNT + 1} or later with findings left and none of "
            f"them a security finding, and this is pass {pass_number}. Fix the findings in new commits, "
            "then review the new head"
        )
    all_rounds = _open_rounds(owner, repo, parsed.head)
    all_likely_passes = [(_check_cap(parser, parsed, 0, None, all_rounds), 0)] + [
        (_check_cap(parser, parsed, each_number, each_receipt, all_rounds), each_number)
        for each_number, each_receipt in _pull_request_rounds_below(owner, repo, parsed.head)
    ]
    all_deferred_fields = {RECEIPT_PASS_KEY: pass_number} if all_named_rounds else {}
    likely_pass_number, likely_number = max(all_likely_passes, key=lambda each_likely: each_likely[0])
    return likely_pass_number, likely_number, _checked_security_fields(parser, parsed, is_clean) | all_deferred_fields


def _write_deferred_verdict(parsed: argparse.Namespace, stdout: TextIO) -> None:
    follow_up_step = FOLLOW_UP_STEP_TEMPLATE.format(number="<its number>", target="under that number")
    stdout.write(
        f"DEFERRED {parsed.slug} {OPEN_TARGET_WORD} {parsed.head} (open the pull request, then "
        f"{follow_up_step} and the same --rounds before the merge, with no new review)\n"
    )


def _record_open_pass(
    parser: argparse.ArgumentParser, parsed: argparse.Namespace, stdout: TextIO
) -> int:
    if parsed.findings < 0:
        parser.error("findings must be zero or more")
    if not OPEN_RECEIPT_HEAD_PATTERN.fullmatch(parsed.head):
        parser.error(f"an {OPEN_TARGET_WORD} pass needs the full 40 character commit")
    all_rulings = _checked_open_rulings(parser, parsed)
    is_clean = is_clean_open_pass(_open_receipt(parsed.head, parsed.findings, all_rulings))
    pass_number, likely_number, all_round_fields = _checked_open_round(parser, parsed, is_clean)
    try:
        receipt_written = record_open_review(
            parsed.slug, parsed.head, parsed.findings, all_rulings, all_round_fields
        )
    except ValueError as problem:
        parser.error(str(problem))
    if is_clean:
        ruled_out_note = (
            f" ({parsed.ruled_out} findings ruled out: {RULING_SEPARATOR.join(all_rulings)})"
            if parsed.ruled_out
            else ""
        )
        branch_note = (
            ""
            if (read_receipt(receipt_written) or {}).get(RECEIPT_BRANCH_KEY)
            else " (recorded with no branch, so it counts only at this head)"
        )
        stdout.write(
            f"CLEAN {parsed.slug} {OPEN_TARGET_WORD} {parsed.head}{ruled_out_note}{branch_note}\n"
        )
        return 0
    if RECEIPT_PASS_KEY in all_round_fields:
        _write_deferred_verdict(parsed, stdout)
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
    unfiled_note = "" if parsed.security else _unfiled_note(parsed.slug, pass_number, "", "", likely_number)
    next_step = unfiled_note or (
        f" (fix them in new commits on top of {parsed.head}, re-verify the new head with a "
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
            "Link to the follow-up pull request that fixes the findings this pass left open, or "
            f"to the conversation comment that lists them in a repository on the preset list. Only from pass {FULL_REVIEW_PASS_COUNT + 1}, after "
            f"{FULL_REVIEW_PASS_COUNT} full passes with fixes."
        ),
    )
    parser.add_argument(
        "--rounds",
        default="",
        help=(
            f"The earlier commits of this same work with an {OPEN_TARGET_WORD} receipt, in full and "
            "comma separated, which count toward the pass a follow-up needs."
        ),
    )
    parser.add_argument(
        "--security",
        type=int,
        default=0,
        help="Security findings left open, which are fixed in this pull request and never filed.",
    )
    parsed = parser.parse_args(all_arguments)
    _forget_git_answers()
    if not REPOSITORY_SLUG_PATTERN.fullmatch(parsed.slug) or ".." in parsed.slug:
        parser.error("slug must be owner/name")
    if parsed.number == OPEN_TARGET_WORD:
        record_pass = _record_open_pass
    elif parsed.number.isdigit():
        parsed.number = int(parsed.number)
        record_pass = _record_numbered_pass
    else:
        parser.error(f"number must be a pull request number or {OPEN_TARGET_WORD}")
    exit_code = record_pass(parser, parsed, stdout)
    _write_uncounted_note(parsed, stdout)
    return exit_code


def _write_uncounted_note(parsed: argparse.Namespace, stdout: TextIO) -> None:
    is_capped = is_round_capped(*parsed.slug.split("/", 1))
    if is_capped and _own_branch_of(parsed.head) and _own_commits_up_to(parsed.head) is None:
        stdout.write(
            "Earlier rounds were not counted, because this checkout does not hold the default branch "
            f"of origin. {DEFAULT_BRANCH_FETCH_STEP}, then record this pass again\n"
        )


def _checked_filed_link(
    parser: argparse.ArgumentParser, parsed: argparse.Namespace, pass_number: int
) -> str:
    filed = parsed.filed.strip()
    if not filed:
        return filed
    owner, repo = parsed.slug.split("/", 1)
    is_follow_up_repository = is_round_capped(owner, repo)
    link_name = "a follow-up pull request" if is_follow_up_repository else "a findings comment"
    if not is_filed_link_in(filed, owner, repo, parsed.number):
        link_place = (
            f"in {parsed.slug}, and not this pull request's own number"
            if is_follow_up_repository
            else f"on {parsed.slug}#{parsed.number}"
        )
        parser.error(f"--filed needs the link of {link_name} {link_place}")
    if parsed.findings - parsed.ruled_out < 1:
        parser.error("--filed needs findings left after --ruled-out to file")
    if not is_past_full_passes(pass_number):
        parser.error(
            f"--filed is for pass {FULL_REVIEW_PASS_COUNT + 1} or later, and this is pass "
            f"{pass_number}. The first {FULL_REVIEW_PASS_COUNT} full passes with fixes come "
            "first: fix and push every finding, then review the new head."
        )
    if not _is_served_filing(filed, owner, repo, parsed.number, parsed.head, parsed.findings - parsed.ruled_out):
        parent_step = (
            f", open or merged, whose body says `Follow-up to #{parsed.number}`"
            if is_follow_up_repository
            else f" that opens with `{FINDINGS_COMMENT_OPENING}`, has the line `Reviewed commit: "
            f"<full commit>` for {parsed.head}, given here in full too, then a `- ` line for each finding, and says the notes "
            f"{FINDINGS_COMMENT_NOTICE}"
        )
        parser.error(
            f"--filed {filed} is not {link_name} GitHub serves in {parsed.slug}{parent_step}: "
            f"{'open' if is_follow_up_repository else 'post'} it first and pass its link, and check that gh can read the repository"
        )
    return filed


def _is_served_filing(link: str, owner: str, repo: str, parent_number: int, head: str, open_count: int) -> bool:
    """Return whether GitHub serves the link as this pull request's follow-up or findings comment.

    GitHub must give the same page in this same repository. A follow-up pull
    request must be open or merged, and its body must name the parent. A
    findings comment must open with the late notes marker, say it needs no reply, give the head
    in full in its first ``Reviewed commit:`` line, and have a ``- `` line after that for each open finding::

        pull 40, open, body "Follow-up to #12", parent 12 -> served
        pull 40, closed without a merge                   -> not served
        pull 40, body names no parent, or another one     -> not served
        2 open, head line, "need no reply", "- x", "- y"  -> served
        the same without the notice, the marker or "- y"  -> not served
        line gives an older or a shortened commit         -> not served
        head appears only in a finding's text             -> not served
        number 40 is an issue                             -> not served
        GitHub answers with acme/elsewhere, or not at all -> not served

    Args:
        link: The link the pass names, already matched to this repository.
        owner: Repository owner.
        repo: Repository name.
        parent_number: The pull request the findings come from.
        head: The commit this pass reviewed.
        open_count: How many findings the pass left open.

    Returns:
        True when the GitHub API answers with that same follow-up or comment.
    """
    comment_match = FINDINGS_COMMENT_LINK_PATTERN.fullmatch(link)
    if comment_match is not None:
        served_comment = _github_answer(FINDINGS_COMMENT_API_PATH_TEMPLATE.format(owner=owner, repo=repo, comment=comment_match["comment"]))
        return (
            isinstance(served_comment, dict)
            and _is_page_of(served_comment, link)
            and _does_comment_list_findings(served_comment, head, open_count)
        )
    link_match = FILED_LINK_PATTERN.fullmatch(link)
    if link_match is None:
        return False
    served_page = _github_answer(
        FILED_ISSUE_API_PATH_TEMPLATE.format(owner=owner, repo=repo, number=link_match["number"])
    )
    if not isinstance(served_page, dict) or not _is_page_of(served_page, link):
        return False
    served_fields = served_page.get(FILED_ISSUE_PULL_REQUEST_KEY)
    all_parent_numbers = re.findall(
        FOLLOWUP_PARENT_PATTERN, str(served_page.get(PULL_REQUEST_BODY_KEY) or ""), re.IGNORECASE
    )
    return (
        isinstance(served_fields, dict)
        and (
            served_page.get(PULL_REQUEST_STATE_KEY) == OPEN_PULL_REQUEST_STATE
            or bool(served_fields.get(PULL_REQUEST_MERGED_AT_KEY))
        )
        and parent_number in {int(each_number) for each_number in all_parent_numbers}
    )


def _does_comment_list_findings(all_comment_fields: dict[str, object], head: str, open_count: int) -> bool:
    comment_body = str(all_comment_fields.get(PULL_REQUEST_BODY_KEY) or "").lstrip()
    head_match = FINDINGS_COMMENT_HEAD_PATTERN.search(comment_body)
    return (
        head_match is not None
        and comment_body.startswith(FINDINGS_COMMENT_OPENING)
        and head_match["head"].casefold() == head.casefold()
        and FINDINGS_COMMENT_NOTICE in comment_body.casefold()
        and len(FINDINGS_COMMENT_NOTE_PATTERN.findall(comment_body, head_match.end())) >= open_count
    )


def _is_page_of(all_page_fields: dict[str, object], link: str) -> bool:
    return str(all_page_fields.get(FILED_ISSUE_PAGE_KEY, "")).casefold() == link.casefold()


def _checked_rulings_link(parser: argparse.ArgumentParser, parsed: argparse.Namespace) -> str:
    rulings = parsed.rulings.strip()
    if parsed.ruled_out < 0 or parsed.ruled_out > parsed.findings:
        parser.error("--ruled-out must be between 0 and the finding count")
    if parsed.ruled_out and not rulings:
        parser.error("--ruled-out needs --rulings, a link to the posted rulings")
    if rulings and not parsed.ruled_out:
        parser.error("--rulings needs --ruled-out, the count of findings it rules out")
    return rulings


def _pull_request_rounds_below(
    owner: str, repo: str, head: str
) -> list[tuple[int, dict[str, object]]]:
    if not is_round_capped(owner, repo):
        return []
    branch = _own_branch_of(head)
    all_own_commits = _own_commits_up_to(head) or []
    if not (branch or all_own_commits):
        return []
    return [
        (each_number, each_receipt)
        for each_number, each_receipt in numbered_receipts_of(repo)
        if (branch is not None and each_receipt.get(RECEIPT_BRANCH_KEY) == branch)
        or (
            (branch is None or not each_receipt.get(RECEIPT_BRANCH_KEY))
            and any(
                _position(each_head, all_own_commits) >= 0
                for each_head in _reviewed_heads(each_receipt)
            )
        )
    ]


def _position(head: str, all_commits: Sequence[str]) -> int:
    return next(
        (each_index for each_index, each_commit in enumerate(all_commits) if same_commit(head, each_commit)),
        -1,
    )


def _is_round_past_the_cap(all_pull_request_fields: dict[str, object] | None) -> bool:
    """Return whether the last record of a pull request was itself round four or later.

    Such a round is settled at its own commit, so no open round and no other
    commit takes its place.

    Args:
        all_pull_request_fields: The newest receipt of the pull request, if any.

    Returns:
        True when the stored pass or round is past the full passes.
    """
    if not all_pull_request_fields:
        return False
    if is_past_full_passes(recorded_pass_number(all_pull_request_fields)):
        return True
    stored_round = all_pull_request_fields.get(RECEIPT_ROUND_KEY)
    return (
        isinstance(stored_round, int)
        and not isinstance(stored_round, bool)
        and is_past_full_passes(stored_round)
    )


def _last_rounds_of(
    all_pull_request_fields: dict[str, object] | None,
    all_earlier_open_rounds: list[dict[str, object]],
    all_own_commits: Sequence[str],
    is_used_up: bool,
) -> list[dict[str, object]]:
    if not all_earlier_open_rounds:
        return [all_pull_request_fields] if all_pull_request_fields else []
    if not all_pull_request_fields:
        return [all_earlier_open_rounds[-1]]
    previous_head = str(all_pull_request_fields.get(RECEIPT_HEAD_KEY))
    previous_position = _position(previous_head, all_own_commits)
    last_open_head = str(all_earlier_open_rounds[-1][RECEIPT_HEAD_KEY])
    if previous_position >= 0:
        if _position(last_open_head, all_own_commits) > previous_position:
            return (
                [all_earlier_open_rounds[-1], all_pull_request_fields]
                if is_used_up
                else [all_earlier_open_rounds[-1]]
            )
        return [all_pull_request_fields]
    if _is_ancestor(last_open_head, previous_head) is True:
        return [all_pull_request_fields]
    return [all_earlier_open_rounds[-1], all_pull_request_fields]


def _check_cap(
    parser: argparse.ArgumentParser,
    parsed: argparse.Namespace,
    number: int,
    all_pull_request_fields: dict[str, object] | None,
    all_open_rounds: list[dict[str, object]],
) -> int:
    """Refuse a round past the cap, and return which round this record likely is.

    The rounds of the pull request and the open rounds of the branch count
    together, one for each commit. The newest of them decides whether another
    round may follow.

    Args:
        parser: Parser that reports a refusal.
        parsed: The parsed command.
        number: The pull request number, or 0 before the open.
        all_pull_request_fields: The newest receipt of that pull request, if any.
        all_open_rounds: The open rounds of the branch, oldest first.

    Returns:
        The round, counting the open rounds that ``--rounds`` may name.
    """
    all_round_heads = _distinct_heads(
        [
            *_reviewed_heads(all_pull_request_fields),
            *(str(each_round[RECEIPT_HEAD_KEY]) for each_round in all_open_rounds),
        ]
    )
    all_earlier_heads = [
        each_head for each_head in all_round_heads if not same_commit(each_head, parsed.head)
    ]
    recorded_count = recorded_pass_number(all_pull_request_fields) if all_pull_request_fields else 0
    all_earlier_open_rounds = _rounds_apart_from(parsed.head, all_open_rounds)
    all_own_commits = _own_commits_up_to(parsed.head) or []
    previous_head = str((all_pull_request_fields or {}).get(RECEIPT_HEAD_KEY))
    is_used_up = _is_round_past_the_cap(all_pull_request_fields)
    round_count = max(recorded_count, len(all_earlier_heads))
    all_last_rounds = _last_rounds_of(
        all_pull_request_fields, all_earlier_open_rounds, all_own_commits, is_used_up
    )
    is_open_head = len(all_earlier_open_rounds) < len(all_open_rounds)
    is_new_head = not same_commit(previous_head, parsed.head) and not (
        is_open_head and (parsed.number == OPEN_TARGET_WORD or not all_pull_request_fields)
    )
    if is_new_head and (is_used_up or is_past_full_passes(round_count)):
        for each_last_round in all_last_rounds:
            _refuse_a_round_past_the_cap(parser, parsed, each_last_round, number)
    return len(all_earlier_heads) + 1


def _record_numbered_pass(
    parser: argparse.ArgumentParser, parsed: argparse.Namespace, stdout: TextIO
) -> int:
    if not OPEN_HEAD_PATTERN.fullmatch(parsed.head):
        parser.error("head must be a commit name of 7 to 40 hexadecimal characters")
    rulings = _checked_rulings_link(parser, parsed)
    pass_number = _next_pass_number(
        parsed.slug, parsed.number, parsed.head, should_read_github=bool(parsed.filed.strip())
    )
    owner, repo = parsed.slug.split("/", 1)
    previous_receipt = read_receipt(receipt_path(owner, repo, parsed.number))
    all_reviewed_heads = _distinct_heads(
        [
            parsed.head,
            *_named_rounds(parser, parsed),
            *_reviewed_heads(previous_receipt),
        ]
    )
    pass_number = max(pass_number, len(all_reviewed_heads))
    filed = _checked_filed_link(parser, parsed, pass_number)
    receipt = _numbered_receipt(
        parsed.head, parsed.findings, parsed.ruled_out, rulings, filed, pass_number
    )
    receipt[RECEIPT_REVIEWED_HEADS_KEY] = all_reviewed_heads
    is_clean = is_clean_receipt(receipt, owner, repo, parsed.number)
    receipt |= _checked_security_fields(parser, parsed, is_clean)
    round_number = _check_cap(
        parser,
        parsed,
        parsed.number,
        previous_receipt,
        _open_rounds(owner, repo, parsed.head),
    )
    stored_round = (previous_receipt or {}).get(RECEIPT_ROUND_KEY)
    previous_round = stored_round if isinstance(stored_round, int) and not isinstance(stored_round, bool) else 0
    previous_head = str((previous_receipt or {}).get(RECEIPT_HEAD_KEY, ""))
    is_new_head = not previous_head or not same_commit(previous_head, parsed.head)
    next_stored_round = previous_round + (1 if is_new_head and previous_round > 0 else 0)
    likely_pass_number = max(pass_number, round_number, next_stored_round)
    receipt[RECEIPT_ROUND_KEY] = likely_pass_number
    branch = _own_branch_of(parsed.head) or (previous_receipt or {}).get(RECEIPT_BRANCH_KEY)
    if branch:
        receipt[RECEIPT_BRANCH_KEY] = branch
    _write_receipt(parsed.slug, parsed.number, receipt)
    target = f"{parsed.slug}#{parsed.number} {parsed.head}"
    if is_clean:
        ruled_out_note = (
            f" ({parsed.ruled_out} findings ruled out: {rulings})" if parsed.ruled_out else ""
        )
        stdout.write(f"CLEAN {target}{ruled_out_note}\n")
        return 0
    if is_filed_receipt(receipt, owner, repo, parsed.number):
        stdout.write(f"FILED {target} ({parsed.findings - parsed.ruled_out} findings filed: {filed})\n")
        return 0
    unfiled_note = "" if parsed.security else _unfiled_note(
        parsed.slug, likely_pass_number, filed, rulings, parsed.number
    )
    stdout.write(f"REVIEWED {target} {parsed.findings} findings{unfiled_note}\n")
    return 1


def _follow_up_step(slug: str, number: int) -> str:
    if not is_round_capped(*slug.split("/", 1)):
        return COMMENT_STEP
    if number:
        numbered_step = FOLLOW_UP_STEP_TEMPLATE.format(number=number, target=f"under number {number}")
        return f"{numbered_step}, and with `--rounds <commits>` when rounds of this same work ran before the open"
    return (
        "record it again with `--rounds <the 3 earlier reviewed commits>` and open the pull request, "
        "whose findings a new follow-up pull request then fixes"
    )


def _unfiled_note(slug: str, pass_number: int, filed: str, rulings: str, number: int = 0) -> str:
    if not is_past_full_passes(pass_number):
        return ""
    if filed and rulings:
        return (
            f" (pass {pass_number}: not filed, because --rulings {rulings} is not an issue "
            "comment link (#issuecomment-) on this pull request; post the rulings as a comment "
            "on this pull request and record this pass again with that link)"
        )
    return (
        f" (pass {pass_number}: {FULL_REVIEW_PASS_COUNT} full passes are done, so "
        f"{_follow_up_step(slug, number)}; fix a security finding in this pull request instead)"
    )


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
