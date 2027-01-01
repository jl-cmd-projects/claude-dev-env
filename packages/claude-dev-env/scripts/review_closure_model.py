"""Decide whether a review finding on a pull request head is answered.

A review bot posts a finding, the agent driving the pull request answers it or
pushes the fix, and the thread closes. Until then the finding waits. These
functions read the review threads, the top-level comments on the pull request,
and the approvals conclusion, and name what waits.

::

    thread: a bot comment, nothing after it     -> open
    thread: a bot comment, then an agent reply  -> closed
    thread: a bot comment, code since replaced  -> closed
    thread: a red circle, resolved in silence   -> open
    top-level: a bot comment, no agent comment  -> open
    top-level: a bot comment, then an agent one -> closed
    top-level: the bot edits after that reply   -> closed
    top-level: a person edits after that reply  -> open
    top-level: a bot notice with no finding     -> closed
    thread: a red circle, resolved, last reply
            an owner's "Fixed in <commit here>:" -> closed
    thread: the same, on a security finding
            or a protected path                  -> open
    top-level: a bot comment, its review's
               threads closed, a later review
               record that leaves it out         -> closed

A red circle marks a finding a review states as blocking, so resolution alone
leaves it open. The reply says what changed, or why the finding stands. An
owner the caller names may answer one too, but only by naming a commit on the
pull request, in the last reply, and never on a security finding or a
protected path. A review bot's top-level comment belongs to
the review that posted it. Once a later review lands, its record leaves the
comment out, and that review's threads are all closed, it waits on nobody.
The caller hands in those owners, commits, and record as a
``PullRequestHistory``. Without one, neither rule closes anything.
A review bot rewrites its summary comment on each pass, and any new finding it
has arrives as a review thread or a new comment, so its edit alone reopens
nothing. A bot notice carries a skip note, a pointer to an updated summary, a
verdict mirror, a description of the change, a placeholder posted while the bot
reviews, a note that a trial ends soon, or a review that found nothing, and
never a finding, so it waits on nobody. The one comment that lists a review's
late notes needs no reply, so it waits on nobody either, and it answers no
other comment, whoever posts it. A restack note, posted when the
automatic restack after a base merge failed, is a notice once the pull request
targets the default branch. While the base is another branch, it waits on the
driver.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from dev_env_scripts_constants.review_closure_constants import (
    ALL_BLOCKING_CONCLUSIONS,
    ALL_CODEX_NOTICE_DETAILS,
    ALL_COMMENT_AUTHOR_KEYS,
    ALL_COMMENT_LIST_KEYS,
    ALL_CREATED_AT_KEYS,
    ALL_DEFAULT_PROTECTED_PATH_PREFIXES,
    ALL_NOTICE_COMMENT_MARKERS,
    ALL_NOTICE_COMMENT_OPENINGS,
    ALL_OUTDATED_KEYS,
    ALL_RESOLVED_KEYS,
    ALL_REVIEW_REQUEST_COMMANDS,
    APPROVALS_CHECK_NAME,
    APPROVALS_OPEN_REASON,
    AUTHOR_LOGIN_KEY,
    BASE_KEY,
    BOT_LOGIN_SUFFIX,
    BOT_USER_TYPE,
    LATE_NOTES_OPENING,
    CHECK_RUN_CONCLUSION_KEY,
    CHECK_RUN_NAME_KEY,
    CLOSED_DETAIL,
    CLOSED_VERDICT_LABEL,
    CODEX_CLEAN_REVIEW_PATTERN,
    CODEX_REVIEW_BOT_LOGIN,
    CODEX_SUMMARY_PREFIX,
    CODEX_SUMMARY_ROW_PATTERN,
    COMMENT_BODY_KEY,
    COMMENT_IDENTIFIER_KEY,
    COMMENT_IDS_KEY,
    COMMENT_NODES_KEY,
    CREATED_AT_KEY,
    DEFAULT_BRANCH_KEY,
    FIXED_OUTCOME_PATTERN,
    HEAD_KEY,
    HTML_URL_KEY,
    NUMBER_KEY,
    OID_KEY,
    OPEN_DETAIL_TEMPLATE,
    OPEN_VERDICT_LABEL,
    ORIGINAL_COMMIT_ID_KEY,
    ORIGINAL_COMMIT_KEY,
    RED_CIRCLE_MARKER,
    RED_CIRCLE_OPEN_REASON,
    REF_KEY,
    REPO_KEY,
    RESTACK_NOTICE_MARKER,
    SECURITY_CATEGORY_MARKER,
    SHA_KEY,
    SHORT_SHA_LENGTH,
    THREAD_PATH_KEY,
    TOP_LEVEL_OPEN_REASON_TEMPLATE,
    UNANSWERED_OPEN_REASON,
    UNNAMED_THREAD_SUBJECT,
    UPDATED_AT_KEY,
    USER_KEY,
    USER_TYPE_KEY,
    VERDICT_LINE_TEMPLATE,
)


@dataclass(frozen=True)
class ReviewComment:
    """One comment inside a review thread.

    The original commit is the head the comment was first posted on.
    """

    author_login: str
    body: str
    created_at: datetime | None = None
    original_commit: str = ""


@dataclass(frozen=True)
class ReviewThread:
    """One review thread, as the closure decision reads it."""

    subject: str
    is_resolved: bool
    is_outdated: bool
    all_comments: tuple[ReviewComment, ...]


@dataclass(frozen=True)
class TopLevelComment:
    """One comment on the pull request itself, outside any review thread."""

    identifier: object
    author_login: str
    is_bot: bool
    is_notice: bool
    created_at: datetime
    updated_at: datetime
    url: str


@dataclass(frozen=True)
class PullRequestHistory:
    """What the caller knows about a pull request beyond its comments.

    ::

        owner replies "Fixed in 1a2b3c4:", 1a2b3c4 is a commit here -> closes
        owner replies "Fixed in deadbee:", no such commit          -> stays open
        the same fix on a security finding or a protected path     -> stays open
        latest review record lists comment 7 (or "7") again         -> 7 counts
        no latest review record (None)                              -> all count

    The default knows no owner, no commit, and no review record, so it closes
    nothing the driver logins leave open.

    Attributes:
        all_owner_logins: Logins whose fix reply closes a red-circle thread.
        all_commit_shas: The full commit identifiers on the pull request.
        all_restated_comment_ids: The top-level comment identifiers the latest
            review record still stands behind, or None when there is no record.
            An identifier matches as text, so 7 and "7" name one comment.
        all_protected_path_prefixes: Path prefixes, compared without case,
            where an owner's fix reply closes nothing. They add to
            ``ALL_DEFAULT_PROTECTED_PATH_PREFIXES``, which always apply.
    """

    all_owner_logins: frozenset[str] = frozenset()
    all_commit_shas: frozenset[str] = frozenset()
    all_restated_comment_ids: frozenset[object] | None = None
    all_protected_path_prefixes: tuple[str, ...] = ()


@dataclass(frozen=True)
class OpenFinding:
    """One finding that still waits on the agent driving the pull request."""

    subject: str
    reason: str


def carries_red_circle(thread: ReviewThread) -> bool:
    """Say whether a thread opens with a blocking finding.

    Args:
        thread: The review thread to read.

    Returns:
        True when its first comment carries the red circle a review marks a
        blocking finding with.
    """
    if not thread.all_comments:
        return False
    return RED_CIRCLE_MARKER in thread.all_comments[0].body


def has_driver_reply(thread: ReviewThread, all_driver_logins: frozenset[str]) -> bool:
    """Say whether the driving agent answered a thread.

    Args:
        thread: The review thread to read.
        all_driver_logins: The logins whose comments count as the answer.

    Returns:
        True when any comment after the first carries one of those logins.
    """
    return any(
        each_comment.author_login in all_driver_logins
        for each_comment in thread.all_comments[1:]
    )


def opened_by_driver(thread: ReviewThread, all_driver_logins: frozenset[str]) -> bool:
    """Say whether the driving agent started a thread itself.

    Args:
        thread: The review thread to read.
        all_driver_logins: The logins that count as the driving agent.

    Returns:
        True when its first comment carries one of those logins.
    """
    return bool(thread.all_comments) and (
        thread.all_comments[0].author_login in all_driver_logins
    )


def _comment_details(comment: ReviewComment) -> ReviewComment:
    """Read a thread comment with its time and commit.

    A caller may hand in comments of its own shape that carry only an author
    and a body. Those read as posted at no known time on no known commit.

    Args:
        comment: A thread comment, from this module or from a caller.

    Returns:
        The comment itself when it is this module's shape, else a copy of its
        author and body with the other details left empty.
    """
    if isinstance(comment, ReviewComment):
        return comment
    return ReviewComment(author_login=comment.author_login, body=comment.body)


def _bare_login(login: str) -> str:
    return login.casefold().removesuffix(BOT_LOGIN_SUFFIX)


def _owner_fixed(thread: ReviewThread, history: PullRequestHistory) -> bool:
    """Say whether an owner closed a resolved thread by naming its fix commit.

    ::

        resolved, last reply owner "Fixed in 1a2b3c4:", a commit here -> True
        resolved, last reply owner "Fixed in deadbee:", no such commit -> False
        resolved, owner "Fixed in 1a2b3c4:", then "still broken"       -> False
        resolved, last reply owner "Wrong: not a bug."                 -> False
        unresolved, last reply owner "Fixed in 1a2b3c4:"               -> False
        the first True case on a security finding                     -> False
        the first True case on .github/workflows/ci.yml                -> False

    Args:
        thread: The review thread to read.
        history: The owners, commits, and protected path prefixes of the
            pull request.

    Returns:
        True when the thread is resolved, its finding is neither filed under
        security nor on a protected path, and its last reply is an owner's
        ``Fixed in <sha>:`` naming a commit on the pull request.
    """
    if not thread.is_resolved or not thread.all_comments[1:]:
        return False
    if SECURITY_CATEGORY_MARKER in thread.all_comments[0].body:
        return False
    folded_subject = thread.subject.casefold()
    if any(
        folded_subject.startswith(each_prefix.casefold())
        for each_prefix in (
            *ALL_DEFAULT_PROTECTED_PATH_PREFIXES,
            *history.all_protected_path_prefixes,
        )
    ):
        return False
    last_reply = thread.all_comments[-1]
    fix = re.match(FIXED_OUTCOME_PATTERN, last_reply.body.lstrip())
    all_owners = {_bare_login(each_login) for each_login in history.all_owner_logins}
    return (
        fix is not None
        and _bare_login(last_reply.author_login) in all_owners
        and any(
            each_sha.casefold().startswith(fix.group("sha"))
            for each_sha in history.all_commit_shas
        )
    )


def thread_finding(
    thread: ReviewThread,
    all_driver_logins: frozenset[str],
    history: PullRequestHistory | None = None,
) -> OpenFinding | None:
    """Decide whether one review thread still waits on the driving agent.

    Args:
        thread: The review thread to judge.
        all_driver_logins: The logins whose comments count as the answer.
        history: The owners and commits that let an owner's fix close a
            red-circle thread.

    Returns:
        The finding this thread leaves open, or None when it is closed.
    """
    if thread.is_outdated:
        return None
    if opened_by_driver(thread, all_driver_logins):
        return None
    if has_driver_reply(thread, all_driver_logins):
        return None
    if carries_red_circle(thread):
        if history is not None and _owner_fixed(thread, history):
            return None
        return OpenFinding(subject=thread.subject, reason=RED_CIRCLE_OPEN_REASON)
    if thread.is_resolved:
        return None
    return OpenFinding(subject=thread.subject, reason=UNANSWERED_OPEN_REASON)


def latest_driver_comment_time(
    all_comments: Iterable[TopLevelComment],
    all_driver_logins: frozenset[str],
) -> datetime | None:
    """Find when the driving agent last posted a substantive top-level comment.

    Args:
        all_comments: The top-level comments on the pull request.
        all_driver_logins: The logins that count as the driving agent.

    Returns:
        The creation time of the driving agent's latest substantive comment, or
        None when it posted none.
    """
    return max(
        (
            each_comment.created_at
            for each_comment in all_comments
            if each_comment.author_login in all_driver_logins and not each_comment.is_notice
        ),
        default=None,
    )


def top_level_finding(
    comment: TopLevelComment,
    all_driver_logins: frozenset[str],
    latest_driver_time: datetime | None,
) -> OpenFinding | None:
    """Decide whether one top-level comment still waits on the driving agent.

    Args:
        comment: The top-level comment to judge.
        all_driver_logins: The logins whose comments count as the answer.
        latest_driver_time: When the driving agent last posted a top-level
            comment, or None when it posted none.

    Returns:
        The finding this comment leaves open, or None when it is answered.
    """
    if comment.author_login in all_driver_logins or comment.is_notice:
        return None
    last_counted_at = comment.created_at if comment.is_bot else comment.updated_at
    if latest_driver_time is not None and last_counted_at <= latest_driver_time:
        return None
    return OpenFinding(
        subject=comment.url,
        reason=TOP_LEVEL_OPEN_REASON_TEMPLATE.format(author=comment.author_login),
    )


def _is_superseded_review_comment(
    comment: TopLevelComment,
    all_threads: Iterable[ReviewThread],
    all_driver_logins: frozenset[str],
    history: PullRequestHistory | None,
) -> bool:
    """Say whether a later review retired a review bot's top-level comment.

    A bot posts a review's threads just before or just after its top-level
    comment, so the comment may belong to the commit of the bot's last
    thread before it or of its first thread after it. A thread from that
    bot after the comment, on neither commit, shows a later review landed::

        review on A: comment, threads on A closed; review on B -> superseded
        the same, and B's record lists the comment again       -> counts
        the same, and no review record                         -> counts
        review on A: comment, a thread on A still open; B     -> counts
        review on A: comment, an outdated unanswered thread; B -> counts
        review on A: comment, threads on A closed; no review   -> counts

    Args:
        comment: A bot's top-level comment.
        all_threads: The review threads on the pull request.
        all_driver_logins: The logins whose comments count as the answer.
        history: The latest review record's restated comment identifiers.

    Returns:
        True when the latest review record leaves the comment out, a later
        review from the same bot landed, and every thread on either commit
        the comment may belong to is closed, with an outdated thread judged
        as if it were current.
    """
    if history is None:
        return False
    all_restated_ids = history.all_restated_comment_ids
    if all_restated_ids is None or str(comment.identifier) in {
        str(each_identifier) for each_identifier in all_restated_ids
    }:
        return False
    author = _bare_login(comment.author_login)
    all_bot_threads = sorted(
        (
            (opened_at, opening.original_commit, each_thread)
            for each_thread in all_threads
            if each_thread.all_comments
            and (
                opening := _comment_details(each_thread.all_comments[0])
            ).original_commit
            and (opened_at := opening.created_at) is not None
            and _bare_login(opening.author_login) == author
        ),
        key=lambda each: each[0],
    )
    all_earlier_commits = [
        commit
        for opened_at, commit, _ in all_bot_threads
        if opened_at < comment.created_at
    ]
    all_later_commits = [
        commit
        for opened_at, commit, _ in all_bot_threads
        if opened_at >= comment.created_at
    ]
    all_own_commits = set(all_earlier_commits[-1:] + all_later_commits[:1])
    if not set(all_later_commits) - all_own_commits:
        return False
    return all(
        thread_finding(
            replace(each_thread, is_outdated=False), all_driver_logins, history
        )
        is None
        for _opened_at, commit, each_thread in all_bot_threads
        if commit in all_own_commits
    )


def top_level_findings(
    all_comments: Iterable[TopLevelComment],
    all_driver_logins: frozenset[str],
    all_threads: Sequence[ReviewThread] = (),
    history: PullRequestHistory | None = None,
) -> tuple[OpenFinding, ...]:
    """Decide which top-level comments still wait on the driving agent.

    The driving agent answers a top-level comment by posting a top-level
    substantive comment of its own. Its latest one answers every comment last touched
    before it. A person's comment edited after it waits again. A bot's edit
    leaves its comment answered, since a bot posts each new finding as a
    review thread or a new comment. Requests and notices answer no findings.
    A bot's comment from a review a later review retired waits on nobody.

    Args:
        all_comments: The top-level comments on the pull request.
        all_driver_logins: The logins whose comments count as the answer.
        all_threads: The review threads on the pull request, which place each
            bot comment in its review.
        history: The latest review record, which says which bot comments a
            later review still stands behind.

    Returns:
        One finding per comment from another account posted after the
        driving agent's latest top-level comment, and one per person's
        comment edited after it, leaving out superseded bot comments.
    """
    all_listed_comments = tuple(all_comments)
    latest_driver_time = latest_driver_comment_time(
        all_listed_comments, all_driver_logins
    )
    return tuple(
        each_finding
        for each_comment in all_listed_comments
        if (
            each_finding := top_level_finding(
                each_comment, all_driver_logins, latest_driver_time
            )
        )
        is not None
        and not (
            each_comment.is_bot
            and _is_superseded_review_comment(
                each_comment, all_threads, all_driver_logins, history
            )
        )
    )


def all_open_findings(
    all_threads: Iterable[ReviewThread],
    all_top_level_comments: Iterable[TopLevelComment],
    all_driver_logins: frozenset[str],
    approvals_conclusion_text: str | None,
    history: PullRequestHistory | None = None,
) -> tuple[OpenFinding, ...]:
    """Collect every finding on a pull request head that waits on its agent.

    Args:
        all_threads: The review threads on the pull request.
        all_top_level_comments: The comments on the pull request itself.
        all_driver_logins: The logins whose comments count as the answer.
        approvals_conclusion_text: What the Claude Approvals check run on the
            head concluded, or None where that check does not run.
        history: The owners, commits, and latest review record the caller
            knows, which let an owner's fix close a thread and let a later
            review retire a bot comment.

    Returns:
        One finding per open review thread, then one per waiting top-level
        comment, then the approvals finding when that check reports a
        blocking row on this commit.
    """
    all_listed_threads = tuple(all_threads)
    all_findings = [
        each_finding
        for each_finding in (
            thread_finding(each_thread, all_driver_logins, history)
            for each_thread in all_listed_threads
        )
        if each_finding is not None
    ]
    all_findings.extend(
        top_level_findings(
            all_top_level_comments, all_driver_logins, all_listed_threads, history
        )
    )
    if approvals_conclusion_text in ALL_BLOCKING_CONCLUSIONS:
        all_findings.append(
            OpenFinding(subject=APPROVALS_CHECK_NAME, reason=APPROVALS_OPEN_REASON)
        )
    return tuple(all_findings)


def head_sha(all_pull_request_fields: Mapping[str, object]) -> str:
    """Read the head commit a pull request reports.

    Args:
        all_pull_request_fields: The pull request as GitHub reports it.

    Returns:
        The head commit, or an empty string when the field is absent.
    """
    all_head_fields = all_pull_request_fields.get(HEAD_KEY)
    if isinstance(all_head_fields, Mapping):
        return str(all_head_fields.get(SHA_KEY) or "")
    return ""


def notice_markers(
    all_pull_request_fields: Mapping[str, object],
    all_extra_markers: Sequence[str],
) -> tuple[str, ...]:
    """Collect the repository markers with the restack note marker when it applies.

    A restack note is a notice only while the pull request targets the
    repository's default branch. On a stacked level it waits on the driver.

    Args:
        all_pull_request_fields: The pull request as GitHub reports it.
        all_extra_markers: Markers the calling repository adds to the built-in
            ones.

    Returns:
        The extra markers, with the restack note marker when the base branch
        is the default branch.
    """
    all_base_fields = all_pull_request_fields.get(BASE_KEY)
    if not isinstance(all_base_fields, Mapping):
        return tuple(all_extra_markers)
    all_repository_fields = all_base_fields.get(REPO_KEY)
    if not isinstance(all_repository_fields, Mapping):
        return tuple(all_extra_markers)
    base_branch = all_base_fields.get(REF_KEY)
    if base_branch and base_branch == all_repository_fields.get(DEFAULT_BRANCH_KEY):
        return (*all_extra_markers, RESTACK_NOTICE_MARKER)
    return tuple(all_extra_markers)


def verdict_line(
    slug: str,
    all_pull_request_fields: Mapping[str, object],
    all_findings: Sequence[OpenFinding],
) -> str:
    """Build the one line the command prints for a pull request.

    Args:
        slug: The repository as ``owner/name``.
        all_pull_request_fields: The pull request the verdict describes.
        all_findings: The findings that still wait on the driving agent.

    Returns:
        A line naming the verdict, the pull request, its head commit, and
        either the closed detail or how many findings wait.
    """
    return VERDICT_LINE_TEMPLATE.format(
        label=OPEN_VERDICT_LABEL if all_findings else CLOSED_VERDICT_LABEL,
        slug=slug,
        number=all_pull_request_fields.get(NUMBER_KEY),
        sha=head_sha(all_pull_request_fields)[:SHORT_SHA_LENGTH],
        detail=_verdict_detail(all_findings),
    )


def _verdict_detail(all_findings: Sequence[OpenFinding]) -> str:
    if not all_findings:
        return CLOSED_DETAIL
    return OPEN_DETAIL_TEMPLATE.format(count=len(all_findings))


def driver_logins(
    all_pull_request_fields: Mapping[str, object],
    all_extra_logins: Iterable[str],
) -> frozenset[str]:
    """Collect the logins whose comments answer a finding.

    Args:
        all_pull_request_fields: The pull request, carrying the account that
            opened it.
        all_extra_logins: Logins named on the command line.

    Returns:
        The account that opened the pull request, with every extra login.
    """
    all_logins = {each_login for each_login in all_extra_logins if each_login}
    all_author_fields = all_pull_request_fields.get(USER_KEY)
    if isinstance(all_author_fields, Mapping):
        author_login = all_author_fields.get(AUTHOR_LOGIN_KEY)
        if author_login:
            all_logins.add(str(author_login))
    return frozenset(all_logins)


def parse_thread(
    all_thread_fields: Mapping[str, object],
    all_comment_records_by_id: Mapping[object, Mapping[str, object]] | None = None,
) -> ReviewThread:
    """Read one review thread from either route's answer.

    The GraphQL answer nests each thread's comments. The session route names
    them by identifier instead, so that route's caller passes the comments it
    read for the pull request and this joins the two.

    Args:
        all_thread_fields: The thread as the REST route or the GraphQL query
            reports it.
        all_comment_records_by_id: The pull request's review comments, keyed
            by identifier, for a thread that names its comments by identifier.

    Returns:
        The thread in the shape the closure decision reads.
    """
    return ReviewThread(
        subject=str(all_thread_fields.get(THREAD_PATH_KEY) or UNNAMED_THREAD_SUBJECT),
        is_resolved=_any_flag(all_thread_fields, ALL_RESOLVED_KEYS),
        is_outdated=_any_flag(all_thread_fields, ALL_OUTDATED_KEYS),
        all_comments=tuple(
            _parse_comment(each_record)
            for each_record in _comment_records(
                all_thread_fields, all_comment_records_by_id or {}
            )
        ),
    )


def comment_records_by_id(
    all_comment_records: Iterable[object],
) -> dict[object, Mapping[str, object]]:
    """Key a pull request's review comments by their identifiers.

    Args:
        all_comment_records: The review comments GitHub reports.

    Returns:
        Each comment under its identifier.
    """
    return {
        each_record[COMMENT_IDENTIFIER_KEY]: each_record
        for each_record in all_comment_records
        if isinstance(each_record, Mapping) and COMMENT_IDENTIFIER_KEY in each_record
    }


def _is_codex_notice(body: str) -> bool:
    """Match the verified summary or clean format, including its metadata."""
    normalized = body.strip()
    for each_details in ALL_CODEX_NOTICE_DETAILS:
        if not normalized.endswith(each_details):
            continue
        content = normalized[:-len(each_details)].rstrip()
        if content.startswith(CODEX_SUMMARY_PREFIX):
            all_rows = content[len(CODEX_SUMMARY_PREFIX):].splitlines()
            return bool(all_rows) and all(
                re.fullmatch(CODEX_SUMMARY_ROW_PATTERN, each_row) for each_row in all_rows
            )
        return re.fullmatch(CODEX_CLEAN_REVIEW_PATTERN, content) is not None
    return False


def _is_notice_comment(
    all_comment_fields: Mapping[str, object], body: str, all_extra_markers: Sequence[str]
) -> bool:
    """Separate exact review requests and trusted notices from findings."""
    is_command = body.strip().casefold() in ALL_REVIEW_REQUEST_COMMANDS
    if is_command:
        return is_command
    if body.lstrip().startswith(LATE_NOTES_OPENING):
        return True
    if not _is_bot_author(all_comment_fields):
        return False
    if body.lstrip().startswith(ALL_NOTICE_COMMENT_OPENINGS):
        return True
    return any(
        each_marker in body for each_marker in (*ALL_NOTICE_COMMENT_MARKERS, *all_extra_markers)
    ) or (
        _comment_author_login(all_comment_fields) == CODEX_REVIEW_BOT_LOGIN and _is_codex_notice(body)
    )


def parse_top_level_comment(
    all_comment_fields: Mapping[str, object],
    all_extra_notice_markers: Sequence[str] = (),
) -> TopLevelComment:
    """Read one top-level comment from the REST answer.

    Command-only review requests and verified bot notices carry no findings.
    A person's comment pasting bot notice text still counts, except one that
    opens with the late notes marker, which is a notice whoever posts it.
    Notice metadata and format must match before a Codex bot comment is exempted.

    Args:
        all_comment_fields: The comment as the issue comments route reports it.
        all_extra_notice_markers: Markers the calling repository adds to the
            built-in ones.

    Returns:
        The comment in the shape the closure decision reads.

    Raises:
        ValueError: A timestamp is missing or does not parse.
    """
    is_bot = _is_bot_author(all_comment_fields)
    body = str(all_comment_fields.get(COMMENT_BODY_KEY) or "")
    return TopLevelComment(
        identifier=all_comment_fields.get(COMMENT_IDENTIFIER_KEY),
        author_login=_comment_author_login(all_comment_fields),
        is_bot=is_bot,
        is_notice=_is_notice_comment(all_comment_fields, body, all_extra_notice_markers),
        created_at=datetime.fromisoformat(str(all_comment_fields.get(CREATED_AT_KEY))),
        updated_at=datetime.fromisoformat(str(all_comment_fields.get(UPDATED_AT_KEY))),
        url=str(all_comment_fields.get(HTML_URL_KEY) or ""),
    )


def approvals_conclusion(all_check_runs: Iterable[object]) -> str | None:
    """Find what the Claude Approvals check reports on a commit.

    Args:
        all_check_runs: The check runs GitHub reports for the head commit.

    Returns:
        That check run's conclusion, or None where the repository does not
        run it and where it has not concluded.
    """
    for each_run in all_check_runs:
        if (
            isinstance(each_run, Mapping)
            and each_run.get(CHECK_RUN_NAME_KEY) == APPROVALS_CHECK_NAME
        ):
            conclusion = each_run.get(CHECK_RUN_CONCLUSION_KEY)
            return None if conclusion is None else str(conclusion)
    return None


def _comment_records(
    all_thread_fields: Mapping[str, object],
    all_comment_records_by_id: Mapping[object, Mapping[str, object]],
) -> list[Mapping[str, object]]:
    all_identifiers = all_thread_fields.get(COMMENT_IDS_KEY)
    if isinstance(all_identifiers, list):
        return [
            all_comment_records_by_id[each_identifier]
            for each_identifier in all_identifiers
            if each_identifier in all_comment_records_by_id
        ]
    for each_key in ALL_COMMENT_LIST_KEYS:
        found = all_thread_fields.get(each_key)
        if isinstance(found, Mapping):
            found = found.get(COMMENT_NODES_KEY)
        if isinstance(found, list):
            return [each for each in found if isinstance(each, Mapping)]
    return []


def _parse_comment(all_comment_fields: Mapping[str, object]) -> ReviewComment:
    created_at = _parsed_time(_first_field(all_comment_fields, ALL_CREATED_AT_KEYS))
    return ReviewComment(
        author_login=_comment_author_login(all_comment_fields),
        body=str(all_comment_fields.get(COMMENT_BODY_KEY) or ""),
        created_at=created_at,
        original_commit=_original_commit(all_comment_fields),
    )


def _first_field(all_fields: Mapping[str, object], all_keys: Sequence[str]) -> object:
    return next(
        (all_fields[each_key] for each_key in all_keys if all_fields.get(each_key)),
        None,
    )


def _parsed_time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _original_commit(all_comment_fields: Mapping[str, object]) -> str:
    all_commit_fields = all_comment_fields.get(ORIGINAL_COMMIT_KEY)
    if isinstance(all_commit_fields, Mapping):
        return str(all_commit_fields.get(OID_KEY) or "")
    return str(all_comment_fields.get(ORIGINAL_COMMIT_ID_KEY) or "")


def _is_bot_author(all_comment_fields: Mapping[str, object]) -> bool:
    all_author_fields = all_comment_fields.get(USER_KEY)
    return (
        isinstance(all_author_fields, Mapping)
        and all_author_fields.get(USER_TYPE_KEY) == BOT_USER_TYPE
    )


def _comment_author_login(all_comment_fields: Mapping[str, object]) -> str:
    for each_key in ALL_COMMENT_AUTHOR_KEYS:
        all_author_fields = all_comment_fields.get(each_key)
        if isinstance(all_author_fields, Mapping):
            return str(all_author_fields.get(AUTHOR_LOGIN_KEY) or "")
    return ""


def _any_flag(all_fields: Mapping[str, object], all_keys: Sequence[str]) -> bool:
    return any(all_fields.get(each_key) for each_key in all_keys)
