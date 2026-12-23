"""Read the review receipts ``scripts/merge_review_receipt.py`` writes.

A numbered receipt covers one pull request and counts its review passes. An open receipt covers one head
reviewed before its pull request opened, and the fix commits on top of it.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TypeGuard

hooks_directory = str(Path(__file__).resolve().parent.parent.parent)
if hooks_directory not in sys.path:
    sys.path.insert(0, hooks_directory)

from advisory.owned_pr_review_loop import name_digest
from hooks_constants.merge_review_gate_constants import (
    ALL_RECEIPT_DIRECTORY_SEGMENTS,
    FILED_ISSUE_LINK_PATTERN,
    FULL_REVIEW_PASS_COUNT,
    OPEN_HEAD_PATTERN,
    OPEN_RECEIPT_DIRECTORY_NAME,
    OPEN_RECEIPT_FILE_NAME_TEMPLATE,
    OPEN_RECEIPT_GLOB_TEMPLATE,
    OPEN_RECEIPT_HEAD_PATTERN,
    RECEIPT_DIRECTORY_ENVIRONMENT_VARIABLE,
    RECEIPT_FILE_NAME_TEMPLATE,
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
    RULING_REFERENCE_PATTERN,
    RULINGS_LINK_PATTERN,
)
from hooks_constants.owned_pr_review_loop_constants import ALL_PRESET_REPOSITORY_DIGESTS


def receipt_directory() -> Path:
    """Return the folder that holds one review receipt per pull request.

    Returns:
        The folder CLAUDE_MERGE_REVIEW_RECEIPT_DIR names, else ``~/.claude/merge-reviews``.
    """
    override = os.environ.get(RECEIPT_DIRECTORY_ENVIRONMENT_VARIABLE)
    if override:
        return Path(override)
    return Path.home().joinpath(*ALL_RECEIPT_DIRECTORY_SEGMENTS)


def receipt_path(owner: str, repo: str, number: int) -> Path:
    """Return where the review receipt for one pull request lives.

    Args:
        owner: Repository owner.
        repo: Repository name.
        number: Pull request number.

    Returns:
        The receipt file path.
    """
    return receipt_directory() / RECEIPT_FILE_NAME_TEMPLATE.format(
        owner=owner.casefold(), repo=repo.casefold(), number=number
    )


def open_receipt_path(owner: str, repo: str, head: str) -> Path:
    """Return where the review receipt for a head reviewed before its pull request opened lives.

    Args:
        owner: Repository owner.
        repo: Repository name.
        head: The commit the pass reviewed.

    Returns:
        The receipt file path.
    """
    return (
        receipt_directory()
        / OPEN_RECEIPT_DIRECTORY_NAME
        / OPEN_RECEIPT_FILE_NAME_TEMPLATE.format(
            owner=owner.casefold(), repo=repo.casefold(), head=head.casefold()
        )
    )


def read_receipt(path: Path) -> dict[str, object] | None:
    """Return the parsed receipt at a path, or None when it is missing or unreadable.

    Args:
        path: The receipt file.

    Returns:
        The receipt fields, or None when the file is absent, unreadable, or not a JSON object.
    """
    try:
        all_receipt_fields = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return all_receipt_fields if isinstance(all_receipt_fields, dict) else None


def recorded_pass_number(all_receipt_fields: dict[str, object]) -> int:
    """Return which review pass on the pull request a numbered receipt records.

    A receipt written before passes were counted, or one whose count is not a
    whole number from 1, counts as pass 1::

        {head: abc1234, findings: 2, pass: 4} -> 4
        {head: abc1234, findings: 2}          -> 1
        {head: abc1234, findings: 2, pass: "4"} -> 1

    Args:
        all_receipt_fields: The parsed receipt of one review pass.

    Returns:
        The pass number, 1 or more.
    """
    pass_number = all_receipt_fields.get(RECEIPT_PASS_KEY)
    if isinstance(pass_number, int) and not isinstance(pass_number, bool) and pass_number >= 1:
        return pass_number
    return 1


def is_past_full_passes(pass_number: int) -> bool:
    """Return whether a pass comes after the three full passes with fixes.

    Args:
        pass_number: Which review pass on the pull request this is, from 1.

    Returns:
        True from pass 4 on, where findings may be filed in one issue.
    """
    return pass_number > FULL_REVIEW_PASS_COUNT


def is_issue_link_in(link: object, owner: str, repo: str, number: int) -> bool:
    """Return whether a link names an issue in one repository, apart from the pull request.

    GitHub serves a pull request under its own number as an issue link, so that
    number names no filed issue::

        pull request 12, link .../acme/tools/issues/40 -> an issue
        pull request 12, link .../acme/tools/issues/12 -> the pull request itself

    Args:
        link: The link a receipt or a command gives.
        owner: Repository owner.
        repo: Repository name.
        number: Number of the pull request the findings come from.

    Returns:
        True for ``https://github.com/<owner>/<repo>/issues/<other number>`` and nothing else.
    """
    issue_match = FILED_ISSUE_LINK_PATTERN.fullmatch(link) if isinstance(link, str) else None
    return (
        issue_match is not None
        and issue_match["owner"].casefold() == owner.casefold()
        and issue_match["repo"].casefold() == repo.casefold()
        and int(issue_match["number"]) != number
    )


def is_filed_receipt(
    all_receipt_fields: dict[str, object], owner: str, repo: str, number: int
) -> bool:
    """Return whether a recorded pass filed its findings in one issue after three full passes.

    The loop runs three full passes with fixes. Findings a later pass still
    reports go into one issue in the same repository, and the merge goes on::

        findings 2, pass 4, filed .../acme/tools/issues/40 -> filed
        findings 2, pass 3, filed .../acme/tools/issues/40 -> not filed, a full pass
        findings 2, pass 4, filed .../acme/other/issues/40 -> not filed
        findings 2, pass 4, filed .../acme/tools/pull/40   -> not filed
        findings 2, pass 4, filed .../acme/tools/issues/12 -> not filed for pull request 12

    Findings the pass rules out stay out of the issue, and need the same
    rulings link a clean pass needs::

        findings 3, ruled out 1, .../acme/tools/pull/12#issuecomment-9, pass 4, filed -> filed
        findings 3, ruled out 1, .../acme/tools/pull/99#issuecomment-9, pass 4, filed -> not filed

    Args:
        all_receipt_fields: The parsed receipt of one review pass.
        owner: Owner of the pull request the merge targets.
        repo: Repository of the pull request the merge targets.
        number: Number of the pull request the merge targets, or 0 for a pass before the open.

    Returns:
        True when the pass counts as filed.
    """
    finding_count = all_receipt_fields.get(RECEIPT_FINDINGS_KEY)
    return (
        _is_count(finding_count)
        and is_past_full_passes(recorded_pass_number(all_receipt_fields))
        and not has_open_security_finding(all_receipt_fields)
        and is_issue_link_in(all_receipt_fields.get(RECEIPT_FILED_KEY), owner, repo, number)
        and _leaves_findings_to_file(all_receipt_fields, finding_count, owner, repo, number)
    )


def _leaves_findings_to_file(
    all_receipt_fields: dict[str, object], finding_count: int, owner: str, repo: str, number: int
) -> bool:
    ruled_out_count = all_receipt_fields.get(RECEIPT_RULED_OUT_KEY, 0)
    if not _is_count(ruled_out_count) or ruled_out_count >= finding_count:
        return False
    return (
        ruled_out_count == 0
        or _links_rulings_on(all_receipt_fields.get(RECEIPT_RULINGS_KEY), owner, repo, number)
        or _rules_out_every_finding_at_file_and_line(all_receipt_fields, ruled_out_count)
    )


def is_round_capped(owner: str, repo: str) -> bool:
    """Return whether the review round cap applies to a repository.

    Args:
        owner: Repository owner.
        repo: Repository name.

    Returns:
        False for a repository on the preset list, which keeps its own rounds.
    """
    return name_digest(f"{owner}/{repo}") not in ALL_PRESET_REPOSITORY_DIGESTS


def has_open_security_finding(all_receipt_fields: dict[str, object]) -> bool:
    """Return whether a recorded pass left a security finding open.

    Args:
        all_receipt_fields: The parsed receipt of one review pass.

    Returns:
        True when the receipt counts at least one open security finding.
    """
    security_count = all_receipt_fields.get(RECEIPT_SECURITY_KEY)
    return _is_count(security_count) and security_count > 0


def security_heads_of(all_receipt_fields: dict[str, object]) -> list[str]:
    """Return the heads a receipt says held a security finding.

    ::

        {head: abc1234, security: 1}                -> [abc1234]
        {head: def5678, security_heads: [abc1234]}  -> [abc1234]
        {head: abc1234, findings: 2}                -> []

    Args:
        all_receipt_fields: The parsed receipt of one review pass.

    Returns:
        The listed heads, and the receipt's own head while its security finding is open.
    """
    all_listed_heads = all_receipt_fields.get(RECEIPT_SECURITY_HEADS_KEY)
    all_heads = [str(each) for each in all_listed_heads] if isinstance(all_listed_heads, list) else []
    if has_open_security_finding(all_receipt_fields):
        all_heads.append(str(all_receipt_fields.get(RECEIPT_HEAD_KEY)))
    return all_heads


def unreadable_receipts_in(owner: str, repo: str) -> list[Path]:
    """Return the stored receipt files of a repository that cannot be read.

    Args:
        owner: Repository owner.
        repo: Repository name.

    Returns:
        The damaged files, for numbered passes and for passes before the open.
    """
    pattern_path = open_receipt_path(owner, repo, "*")
    all_folders = (receipt_directory(), pattern_path.parent)
    return [
        each_path
        for each_folder in all_folders
        for each_path in sorted(each_folder.glob(pattern_path.name))
        if read_receipt(each_path) is None
    ]


def numbered_receipts_in(owner: str, repo: str) -> list[dict[str, object]]:
    """Return every numbered pull request receipt stored for a repository.

    Args:
        owner: Repository owner.
        repo: Repository name.

    Returns:
        The parsed receipts, unreadable files left out.
    """
    file_name = RECEIPT_FILE_NAME_TEMPLATE.format(
        owner=owner.casefold(), repo=repo.casefold(), number="*"
    )
    all_receipts = (read_receipt(each_path) for each_path in receipt_directory().glob(file_name))
    return [each_receipt for each_receipt in all_receipts if each_receipt]


def open_rounds_on(
    owner: str, repo: str, branch: str, last_close_time: float = 0.0
) -> list[dict[str, object]]:
    """Return the receipts of the passes recorded before the open on one branch.

    Args:
        owner: Repository owner.
        repo: Repository name.
        branch: The branch the passes name.
        last_close_time: Leave out passes recorded up to this time, in seconds since 1970.

    Returns:
        One receipt per reviewed commit, by pass number and then by recording time.
    """
    pattern_path = open_receipt_path(owner, repo, "*")
    all_rounds = []
    for each_path in pattern_path.parent.glob(pattern_path.name):
        each_receipt = read_receipt(each_path) or {}
        if each_receipt.get(RECEIPT_BRANCH_KEY) != branch or not _has_finding_count(each_receipt):
            continue
        recorded_time = each_path.stat().st_mtime
        if recorded_time > last_close_time:
            all_rounds.append(((recorded_pass_number(each_receipt), recorded_time), each_receipt))
    all_rounds.sort(key=lambda each_round: each_round[0])
    return [each_receipt for _, each_receipt in all_rounds]


def has_clean_open_review(owner: str, repo: str, head: str) -> bool:
    """Return whether a pass recorded before the pull request opened lets it open at a head.

    The pass is clean when it found zero findings, or when each finding has a
    ``path:line`` ruling. A pass that filed its findings after three full passes
    counts too. The head may be a full or an abbreviated commit,
    matched against each recorded head by prefix. The owner is left out of the
    match, since a checkout whose origin still names a transferred
    repository's old owner opens against the new one::

        open receipt {head: abc1234..., findings: 0}, head abc1234 -> True
        open receipt {head: abc1234..., findings: 2, ruled out 2,
                      ruling_lines [a.py:1, b.py:20]}, head abc1234 -> True
        open receipt {head: abc1234..., findings: 2, pass 4, filed}   -> True
        open receipt {head: abc1234..., findings: 2}, head abc1234 -> False
        no open receipt for the repository                          -> False

    Args:
        owner: Owner whose issue a filed pass must link.
        repo: Repository name.
        head: The commit the open names.

    Returns:
        True when a clean open receipt covers that head.
    """
    return _has_open_review(
        repo,
        head,
        lambda all_receipt_fields: is_clean_open_pass(all_receipt_fields)
        or is_filed_receipt(all_receipt_fields, owner, repo, 0),
    )


def open_reviewed_heads_among(
    repo: str, all_earlier_heads: Sequence[str], branch: str | None
) -> list[str]:
    """Return which of some earlier commits a pass recorded on a branch before its open saw.

    One review pass comes before the open, and its findings are fixed in new
    commits on top of the head it saw. A recorded pass on an earlier commit
    counts whatever it found, when its receipt names the branch being opened::

        {head: abc1234..., findings: 2, branch: feature}, feature, earlier [def5678..., abc1234...] -> [abc1234...]
        {head: abc1234..., findings: 2, branch: feature}, second, earlier [abc1234...]             -> []
        {head: abc1234..., findings: 2}, feature, earlier [abc1234...]                             -> []
        {head: abc1234..., findings: 0, branch: feature}, feature, earlier [def5678...]            -> []
        {head: abc1234..., findings: 2}, None, earlier [abc1234...]                                -> [abc1234...]

    A receipt with no branch counts only at its own head, through
    ``has_clean_open_review``; ``branch`` None lists those receipts, so a deny
    can name them. The owner is left out of the match, as there.

    Args:
        repo: Repository name.
        all_earlier_heads: Full commit names before the head the open names.
        branch: The branch the pull request opens from, or None for receipts
            that name no branch.

    Returns:
        The recorded heads, lowercased and sorted.
    """
    all_wanted_heads = {each_head.casefold() for each_head in all_earlier_heads}
    folder = receipt_directory() / OPEN_RECEIPT_DIRECTORY_NAME
    pattern = OPEN_RECEIPT_GLOB_TEMPLATE.format(repo=repo.casefold())
    all_found_heads = (
        _recorded_pass_head(read_receipt(each_path), branch) for each_path in folder.glob(pattern)
    )
    return sorted(
        {each_head for each_head in all_found_heads if each_head in all_wanted_heads}
    )


def _recorded_pass_head(all_receipt_fields: dict[str, object] | None, branch: str | None) -> str | None:
    if all_receipt_fields is None or not _is_count(all_receipt_fields.get(RECEIPT_FINDINGS_KEY)):
        return None
    if all_receipt_fields.get(RECEIPT_BRANCH_KEY) != branch:
        return None
    recorded_head = all_receipt_fields.get(RECEIPT_HEAD_KEY)
    if not isinstance(recorded_head, str) or not OPEN_RECEIPT_HEAD_PATTERN.fullmatch(recorded_head):
        return None
    return recorded_head.casefold()


def has_zero_finding_open_review(repo: str, head: str) -> bool:
    """Return whether a pass recorded before the pull request opened found zero findings at a head.

    A merge accepts the open pass only at zero findings. Ruled-out findings
    need the rulings comment a numbered pass links on the pull request::

        open receipt {head: abc1234..., findings: 0}, head abc1234 -> True
        open receipt {head: abc1234..., findings: 2, ruled out 2,
                      ruling_lines [a.py:1, b.py:20]}, head abc1234 -> False

    Args:
        repo: Repository name.
        head: The commit the merge pins.

    Returns:
        True when an open receipt with zero findings covers that head.
    """
    return _has_open_review(repo, head, _reports_no_findings)


def recorded_open_finding_count(repo: str, head: str) -> int | None:
    """Return how many findings a pass recorded before the pull request opened counted at a head.

    ::

        open receipt {head: abc1234..., findings: 2}, head abc1234 -> 2
        no open receipt at that head, or a head that is no commit  -> None

    The owner and the branch are left out of the match, as in ``has_clean_open_review``.

    Args:
        repo: Repository name.
        head: The commit the open names.

    Returns:
        The finding count of the first matching receipt, or None.
    """
    if not OPEN_HEAD_PATTERN.fullmatch(head):
        return None
    folder = receipt_directory() / OPEN_RECEIPT_DIRECTORY_NAME
    pattern = OPEN_RECEIPT_GLOB_TEMPLATE.format(repo=repo.casefold())
    for each_path in sorted(folder.glob(pattern)):
        if not _is_open_receipt_for(each_path, head, _has_finding_count):
            continue
        all_receipt_fields = read_receipt(each_path) or {}
        finding_count = all_receipt_fields.get(RECEIPT_FINDINGS_KEY)
        if _is_count(finding_count):
            return finding_count
    return None


def _has_finding_count(all_receipt_fields: dict[str, object]) -> bool:
    return _is_count(all_receipt_fields.get(RECEIPT_FINDINGS_KEY))


def _has_open_review(
    repo: str, head: str, is_acceptable_pass: Callable[[dict[str, object]], bool]
) -> bool:
    if not OPEN_HEAD_PATTERN.fullmatch(head):
        return False
    folder = receipt_directory() / OPEN_RECEIPT_DIRECTORY_NAME
    pattern = OPEN_RECEIPT_GLOB_TEMPLATE.format(repo=repo.casefold())
    return any(
        _is_open_receipt_for(each_path, head, is_acceptable_pass)
        for each_path in folder.glob(pattern)
    )


def _reports_no_findings(all_receipt_fields: dict[str, object]) -> bool:
    finding_count = all_receipt_fields.get(RECEIPT_FINDINGS_KEY)
    return _is_count(finding_count) and finding_count == 0


def _is_open_receipt_for(
    path: Path, head: str, is_acceptable_pass: Callable[[dict[str, object]], bool]
) -> bool:
    all_receipt_fields = read_receipt(path)
    if all_receipt_fields is None:
        return False
    recorded_head = all_receipt_fields.get(RECEIPT_HEAD_KEY)
    return (
        isinstance(recorded_head, str)
        and OPEN_RECEIPT_HEAD_PATTERN.fullmatch(recorded_head) is not None
        and same_commit(recorded_head, head)
        and is_acceptable_pass(all_receipt_fields)
    )


def is_clean_open_pass(all_receipt_fields: dict[str, object]) -> bool:
    """Return whether a pass recorded before the pull request opened lets it open.

    The pull request has no number yet, so no rulings comment exists to link.
    A pass is clean when it reported zero findings, or when each finding it
    reported has its own ``path:line`` ruling beside it::

        findings 0                                                     -> clean
        findings 2, ruled out 2, ruling_lines [a.py:1, src/b.py:20]    -> clean
        findings 2, ruled out 2, ruling_lines [a.py:1]                 -> not clean
        findings 2, ruled out 2, ruling_lines [a.py:1, a.py:1]         -> not clean
        findings 2, ruled out 2, ruling_lines [a.py:1, see the thread] -> not clean

    Args:
        all_receipt_fields: The parsed receipt of one review pass.

    Returns:
        True when the pass counts as clean.
    """
    finding_count = all_receipt_fields.get(RECEIPT_FINDINGS_KEY)
    return _reports_no_findings(all_receipt_fields) or (
        _is_count(finding_count)
        and _rules_out_every_finding_at_file_and_line(all_receipt_fields, finding_count)
    )


def _rules_out_every_finding_at_file_and_line(
    all_receipt_fields: dict[str, object], finding_count: object
) -> bool:
    all_ruling_lines = all_receipt_fields.get(RECEIPT_RULING_LINES_KEY)
    return (
        _ruled_out_count_matches(all_receipt_fields, finding_count)
        and isinstance(all_ruling_lines, list)
        and len(all_ruling_lines) == finding_count
        and len(set(map(str, all_ruling_lines))) == finding_count
        and all(
            isinstance(each_ruling, str)
            and RULING_REFERENCE_PATTERN.fullmatch(each_ruling) is not None
            for each_ruling in all_ruling_lines
        )
    )


def is_clean_receipt(
    all_receipt_fields: dict[str, object], owner: str, repo: str, number: int
) -> bool:
    """Return whether a recorded pass lets the merge through.

    A pass is clean when it reported zero findings, or when every finding it
    reported is ruled out and the receipt links the rulings comment posted on
    this same pull request::

        findings 0                                                -> clean
        findings 2, ruled out 2, .../acme/tools/pull/12#issuecomment-9 -> clean
        findings 2, ruled out 2, .../acme/other/pull/12#issuecomment-9 -> not clean

    Args:
        all_receipt_fields: The parsed receipt of one review pass.
        owner: Owner of the pull request the merge targets.
        repo: Repository of the pull request the merge targets.
        number: Number of the pull request the merge targets.

    Returns:
        True when the pass counts as clean.
    """
    finding_count = all_receipt_fields.get(RECEIPT_FINDINGS_KEY)
    if not _is_count(finding_count):
        return False
    return finding_count == 0 or _rules_out_every_finding(
        all_receipt_fields, finding_count, owner, repo, number
    )


def same_commit(first: str, second: str) -> bool:
    """Return whether two commit names match, one being a prefix of the other.

    Args:
        first: A full or abbreviated commit.
        second: A full or abbreviated commit.

    Returns:
        True when the shorter name starts the longer one.
    """
    shorter, longer = sorted((first.casefold(), second.casefold()), key=len)
    return longer.startswith(shorter)


def _is_count(candidate: object) -> TypeGuard[int]:
    return isinstance(candidate, int) and not isinstance(candidate, bool) and candidate >= 0


def _rules_out_every_finding(
    all_receipt_fields: dict[str, object], finding_count: object, owner: str, repo: str, number: int
) -> bool:
    return _ruled_out_count_matches(all_receipt_fields, finding_count) and _links_rulings_on(
        all_receipt_fields.get(RECEIPT_RULINGS_KEY), owner, repo, number
    )


def _ruled_out_count_matches(all_receipt_fields: dict[str, object], finding_count: object) -> bool:
    ruled_out_count = all_receipt_fields.get(RECEIPT_RULED_OUT_KEY)
    return _is_count(ruled_out_count) and ruled_out_count == finding_count


def _links_rulings_on(rulings: object, owner: str, repo: str, number: int) -> bool:
    rulings_match = RULINGS_LINK_PATTERN.fullmatch(rulings) if isinstance(rulings, str) else None
    return (
        rulings_match is not None
        and rulings_match["owner"].casefold() == owner.casefold()
        and rulings_match["repo"].casefold() == repo.casefold()
        and int(rulings_match["number"]) == number
    )
