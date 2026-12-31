"""Deny an agent's pull request open until one review pass, and a merge until a review came back clean.

The agent runs one review pass on its branch before it opens the pull
request and fixes its findings in new commits. It then loops a code review
on the pull request, fixing and pushing each finding, until one
pass reports zero findings or every finding it reports is ruled out with a
link to the posted rulings. After three full passes with fixes, a later pass
whose findings a follow-up pull request fixes also lets the merge go on.
Passes before the open count, and a fourth one there lets the open go on. The merge names that exact head. The open names the head
the pass saw or a fix commit on top of it::

    open, open receipt says 0 findings at abc123, branch head abc123 -> allow
    open, open receipt says 2 findings at abc123, fix commits on top -> allow; policy asks for a fresh pass
    open, open receipt says 2 findings at abc123, branch head abc123 -> deny, fix and push them first
    open whose create words bash expands, such as --he{ad=a,ad=b}     -> deny, write plain flags
    open, the only open receipt is on a merged side branch           -> deny, review first
    open, the only open receipt is on the branch this one stacks on  -> deny, review first
    open, no open receipt for the branch head                        -> deny, review first
    two chained opens, the second head has no clean open receipt      -> deny, review it first
    open whose head the reads could not answer in time                -> deny, head unknown, rerun may pass
    merge, receipt says 0 findings at abc123, merge pinned to abc123 -> allow
    merge, open receipt clean at abc123, merge pinned to abc123      -> allow
    merge, receipt rules out all 3 findings with a link, pinned       -> allow
    merge, pass 4 names its follow-up pull request, pinned to its head -> allow
    merge, preset repository, pass 4 names its finding comment       -> allow
    merge, any pass names an issue for its findings                  -> deny, comment on the pull request
    merge, receipt at abc123, merge pinned to def456                 -> deny, review again
    merge, receipt at abc123, merge names no head                    -> deny, pin it
    merge, no receipt or the receipt counts open findings            -> deny, run the loop
    auto-merge or enqueue pinned to the clean head                    -> allow
    auto-merge that names no head                                     -> deny, pin it
    gh pr merge --disable-auto, which only turns auto-merge off        -> allow
    open refused before for the same repository, branch, head and base -> allow, logged
    open with CLAUDE_REVIEW_GATE_BYPASS=1 in front of gh pr create    -> allow, logged
    repository listed in CLAUDE_MERGE_REVIEW_EXEMPT_REPOSITORIES      -> allow
    open or merge whose check raises                                  -> deny, naming the error

The deny reason names the review command CLAUDE_MERGE_REVIEW_COMMAND sets,
or ``/code-review high --max-findings default`` when it is unset.

``scripts/merge_review_receipt.py`` writes the receipt this reads.

The open check reads the head's history in the local repository, with
grafts and replace refs off. That repository belongs to the agent the gate
checks, so an agent that forges it, such as through a commit-graph file,
can pass the check. Only a read of the history from the server would close
that gap.
"""

from __future__ import annotations

import os
import re
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path

hooks_directory = str(Path(__file__).resolve().parent.parent)
if hooks_directory not in sys.path:
    sys.path.insert(0, hooks_directory)

from blocking.gate_run_reads import gate_run, read_deadlines_started
from blocking.merge_review_gate_parts.open_request import (
    OpenCall,
    OpenRequest,
    ShellOpenCall,
    WithheldCredit,
    adds_content_to_base,
    base_tip,
    branches_holding_without,
    first_parent_ancestors,
    foreign_origin_fetch_refspec,
    is_outside_base,
    is_stored_locally,
    open_calls_from,
    open_request_for,
    own_tracking_reference,
)
from blocking.merge_review_gate_parts.quoted_lines import quote_aware_lines
from blocking.merge_review_gate_parts.receipts import (
    has_clean_open_review,
    has_zero_finding_open_review,
    open_reviewed_heads_among,
    recorded_open_finding_count,
    is_clean_receipt,
    is_filed_receipt,
    is_round_capped,
    read_receipt,
    receipt_path,
    same_commit,
)
from blocking.merge_review_gate_parts.unreviewed_opens import (
    record_unreviewed_open,
    unreviewed_route,
    unreviewed_ways_sentence,
)
from hooks_constants.followup_pr_dedupe_constants import GH_REPOSITORY_ENVIRONMENT_NAME
from hooks_constants.gate_fault import gate_fault_reason
from hooks_constants.gate_run_reads_constants import READS_RAN_OUT_SENTENCE
from hooks_constants.hook_specific_output_keys import (
    HOOK_SPECIFIC_OUTPUT_KEY,
    PERMISSION_DECISION_KEY,
)
from hooks_constants.merge_review_gate_constants import (
    ALL_AUTO_FLAG_VALUE_PREFIXES,
    ALL_OPTIONS_WITH_VALUE,
    ALL_SHELL_TOOL_NAMES,
    AUTO_MERGE_REASON_TEMPLATE,
    AUTO_MERGE_TOOL_SUFFIX,
    AUTO_OPTION,
    API_SHA_FIELD_PATTERN,
    AUTO_OPTION_PATTERN,
    CREATE_TOOL_SUFFIX,
    CURRENT_BRANCH_PLACEHOLDER,
    DEFAULT_REVIEW_COMMAND,
    DENY_DECISION,
    DISABLE_AUTO_OPTION,
    END_OF_OPTIONS_WORD,
    EXPANDED_WORDS_REASON,
    FINDINGS_AT_HEAD_REASON_TEMPLATE,
    LOCAL_BRANCH_REFERENCE_TEMPLATE,
    EXEMPT_REPOSITORIES_ENVIRONMENT_VARIABLE,
    EXPECTED_HEAD_FIELD,
    GATE_NAME,
    GH_HOST_VARIABLE,
    GH_PICKED_BASE_TEMPLATE,
    GH_API_MERGE_PATTERN,
    GH_PR_MERGE_CALL_PATTERN,
    GH_PR_MERGE_PATTERN,
    ALL_GH_PR_MERGE_SUBCOMMAND_WORDS,
    GH_PROGRAM_NAME,
    GH_PROGRAM_WORD_PATTERN,
    HOOK_EVENT_NAME,
    LINE_FEED,
    LOOSE_GH_PROGRAM_PATTERN,
    LOOSE_OPEN_OR_MERGE_WORD_PATTERN,
    LOOSE_PULL_REQUEST_SCRIPT_PATTERN,
    MATCH_HEAD_PATTERN,
    MERGE_TOOL_SUFFIX,
    BRANCHLESS_PASS_REASON_TEMPLATE,
    FETCH_BASE_COMMAND,
    FETCH_NAMED_BASE_COMMAND_TEMPLATE,
    MISSING_BASE_COMMIT_REASON_TEMPLATE,
    NAMED_BASE_TEMPLATE,
    NO_CLEAN_OPEN_REVIEW_REASON_TEMPLATE,
    NO_CLEAN_REVIEW_REASON_TEMPLATE,
    COMMENT_STEP,
    FOLLOW_UP_STEP_TEMPLATE,
    NUMBER_FIELD,
    OPTION_WITH_VALUE_PATTERN,
    OWNER_FIELD,
    PERMISSION_DECISION_REASON_KEY,
    PREFIX_ORIGIN_CHECK_SENTENCE,
    PR_NUMBER_PATTERN,
    PR_URL_PATTERN,
    RECEIPT_HEAD_KEY,
    REPO_FIELD,
    REPO_OPTION_PATTERN,
    REPOSITORY_SEPARATOR,
    REVIEW_COMMAND_ENVIRONMENT_VARIABLE,
    SHELL_COMMENT_START_PATTERN,
    SHELL_PUNCTUATION_CHARACTERS,
    SHELL_QUOTE_CHARACTER_PATTERN,
    SHELL_QUOTED_TEXT_PATTERN,
    SHELL_QUOTED_TEXT_PLACEHOLDER,
    SHELL_WHITESPACE_CHARACTERS,
    SHELL_WORD_BEFORE_MERGE_PATTERN,
    SHELL_WORD_SEPARATOR,
    SHORT_OPTION_PREFIX,
    ROUND_CAP_NOTE,
    STALE_REVIEW_REASON_TEMPLATE,
    UNKNOWN_OPEN_TARGET_REASON,
    UNKNOWN_TARGET_REASON,
    UNPINNED_MERGE_REASON_TEMPLATE,
    UNSETTLED_HEAD_REASON_TEMPLATE,
    UNKNOWN_PUSH_TARGET_REASON_TEMPLATE,
    WITHHELD_CREDIT_REASON_PREFIX,
)
from hooks_constants.pre_tool_use_stdin import print_decision_from_stdin
from hooks_constants.shell_command_wrappers import all_wrapped_command_texts


@dataclass(frozen=True)
class MergeRequest:
    """One merge a tool call asks for.

    Attributes:
        owner: Repository owner, or empty when the call names none.
        repo: Repository name, or empty when the call names none.
        number: Pull request number, or None when the call names none.
        pinned_head: The head the merge is pinned to, or None.
        is_auto_merge: Whether the call turns on auto-merge.
    """

    owner: str
    repo: str
    number: int | None
    pinned_head: str | None
    is_auto_merge: bool

    @property
    def slug(self) -> str:
        """Return ``owner/repo``."""
        return f"{self.owner}/{self.repo}"


def open_deny_reason(request: OpenRequest) -> str | None:
    """Return why a pull request open must wait for a review pass, or None to allow it.

    The open goes on when a clean pass covers its head, or when any recorded
    pass on the branch being opened covers a commit before it along the
    head's first parents that no other branch holds without the head and
    that the base branch on GitHub does not hold, as a commit or as content
    a squash brought in. The head branch's own ``origin`` tracking branch is
    not another branch. A pass whose receipt names another branch or no
    branch counts only at its head. A base that cannot be read gives no
    credit to an earlier pass. A base commit the clone has not fetched is
    denied with the fetch to run before a retry. When a recorded earlier
    pass gets no credit, the reason names that pass and its
    ``WithheldCredit`` cause. When no earlier pass is recorded and a pass
    with findings is recorded at the head itself, the reason names that pass
    and its finding count and says to commit and push the fixes. When the
    only earlier pass names no branch, the reason says to record it again
    from the branch's checkout. A head GitHub did not answer for gives no
    credit to an earlier pass. A create that names no ``--head``, or an empty one, while the
    git settings may send gh to another branch name or repository gets no
    credit from any pass, and the reason says to name the head. A create
    whose words bash expands is denied before any receipt is read. A clean pass at the head gives credit only
    to a create whose head is settled: before it the command holds only
    ``cd`` or ``pushd`` with one plain folder outside ``.git`` and bare ``cat``,
    ``echo``, ``printf``, ``head`` or ``tail`` that write no file, its
    substitutions run only ``cat``, ``echo`` or ``printf``, no arithmetic
    expansion appears outside single quotes, and its output
    goes only to /dev/null, a plain file outside ``.git`` or a pipe into a
    reader. Any other shape, such as ``git push -f origin evil:feature &&
    gh pr create``, may move the head after the gate reads it, so the reason
    says to run the create on its own.

    Args:
        request: The open the tool call asks for.

    Returns:
        The deny reason, or None when the open may run.
    """
    if not request.owner or not request.repo:
        return UNKNOWN_OPEN_TARGET_REASON
    if _is_exempt(request.slug):
        return None
    if not request.is_plain_words:
        return EXPANDED_WORDS_REASON
    if not request.head:
        return UNKNOWN_OPEN_TARGET_REASON
    if has_clean_open_review(request.repo, request.head):
        if not request.is_push_target_known:
            return UNKNOWN_PUSH_TARGET_REASON_TEMPLATE.format(
                slug=request.slug, head=request.head, branch=request.branch
            )
        if request.is_head_settled:
            return None
        return UNSETTLED_HEAD_REASON_TEMPLATE.format(slug=request.slug, head=request.head)
    no_pass_reason = _no_earlier_pass_reason(request, request.head)
    if not request.branch:
        return no_pass_reason
    return _earlier_own_pass_denial(request, request.head, request.branch, no_pass_reason)


def _follow_up_step(owner: str, repo: str, number: int) -> str:
    if not is_round_capped(owner, repo):
        return COMMENT_STEP
    return FOLLOW_UP_STEP_TEMPLATE.format(number=number, target=f"under number {number}")


def _no_earlier_pass_reason(request: OpenRequest, head: str) -> str:
    round_cap_note = ROUND_CAP_NOTE if is_round_capped(request.owner, request.repo) else ""
    finding_count = recorded_open_finding_count(request.repo, head)
    if finding_count is None:
        return NO_CLEAN_OPEN_REVIEW_REASON_TEMPLATE.format(
            slug=request.slug, head=head, review_command=_review_command()
        ) + round_cap_note
    return FINDINGS_AT_HEAD_REASON_TEMPLATE.format(
        slug=request.slug,
        head=head,
        finding_count=finding_count,
        branch=request.branch or CURRENT_BRANCH_PLACEHOLDER,
    ) + round_cap_note


@dataclass(frozen=True)
class _Withheld:
    """One recorded pass that gets no credit, with its cause, the branch that holds it, and the fetch refspecs."""

    cause: WithheldCredit
    reviewed_head: str
    reference: str = ""
    refspec: str = ""


def _earlier_own_pass_denial(
    request: OpenRequest, head: str, branch: str, no_pass_reason: str
) -> str | None:
    all_ancestors = first_parent_ancestors(head, request.folder)
    all_reviewed_heads = _newest_first(
        open_reviewed_heads_among(request.repo, all_ancestors, branch), all_ancestors
    )
    if not all_reviewed_heads:
        return _branchless_pass_reason(request, head, branch, all_ancestors) or no_pass_reason
    newest_reviewed_head = all_reviewed_heads[0]
    unread_cause = _unread_cause(request)
    if unread_cause is not None:
        return _withheld_reason(request, _Withheld(unread_cause, newest_reviewed_head))
    base_commit = base_tip(request)
    if base_commit is None:
        return _withheld_reason(request, _Withheld(WithheldCredit.BASE_UNREAD, newest_reviewed_head))
    if not is_stored_locally(base_commit, request.folder):
        return _missing_base_reason(request, base_commit)
    own_reference = own_tracking_reference(request)
    all_withheld: list[_Withheld] = []
    for each_reviewed_head in all_reviewed_heads:
        withheld = _withheld_from(each_reviewed_head, head, base_commit, request, own_reference)
        if withheld is None:
            return None
        all_withheld.append(withheld)
    return _withheld_reason(request, all_withheld[0])


def _missing_base_reason(request: OpenRequest, base_commit: str) -> str:
    fetch_command = (
        FETCH_NAMED_BASE_COMMAND_TEMPLATE.format(base=request.base)
        if request.base
        else FETCH_BASE_COMMAND
    )
    return MISSING_BASE_COMMIT_REASON_TEMPLATE.format(
        slug=request.slug, base_commit=base_commit, fetch_command=fetch_command
    )


def _newest_first(all_heads: list[str], all_ancestors: tuple[str, ...]) -> list[str]:
    ancestor_order = [each_ancestor.casefold() for each_ancestor in all_ancestors]
    return sorted(all_heads, key=ancestor_order.index)


def _unread_cause(request: OpenRequest) -> WithheldCredit | None:
    if request.unknown_base_cause is not None:
        return request.unknown_base_cause
    if not request.is_push_target_known:
        return WithheldCredit.UNKNOWN_PUSH_TARGET
    if not request.is_head_read_on_github:
        return WithheldCredit.HEAD_UNREAD
    return None


def _branchless_pass_reason(
    request: OpenRequest, head: str, branch: str, all_ancestors: tuple[str, ...]
) -> str | None:
    """Return the deny reason for an earlier pass whose receipt names no branch, or None when none is recorded.

    ::

        receipt {head: abc123, findings: 2}, no branch, abc123 before the head -> names abc123 and the re-record step
        no such receipt                                                         -> None

    A pass recorded in another folder, on a detached HEAD, or while the
    default branch held the reviewed commit names no branch, so it counts only at
    its own head. Recording it again from the checkout of the branch gives
    it that branch.
    """
    all_branchless_heads = _newest_first(
        open_reviewed_heads_among(request.repo, all_ancestors, None), all_ancestors
    )
    if not all_branchless_heads:
        return None
    reviewed_head = all_branchless_heads[0]
    return BRANCHLESS_PASS_REASON_TEMPLATE.format(
        slug=request.slug,
        head=head,
        reviewed=reviewed_head,
        branch=branch,
        finding_count=recorded_open_finding_count(request.repo, reviewed_head),
    )


def _withheld_from(
    reviewed_head: str,
    head: str,
    base_commit: str,
    request: OpenRequest,
    own_reference: str | None,
) -> _Withheld | None:
    all_holding_references = branches_holding_without(reviewed_head, head, request.folder)
    if all_holding_references is None:
        return _Withheld(WithheldCredit.BRANCHES_UNREAD, reviewed_head)
    holding_withheld = _holding_withheld(all_holding_references, reviewed_head, head, request, own_reference)
    if holding_withheld is not None:
        return holding_withheld
    if not is_outside_base(reviewed_head, base_commit, request.folder):
        return _Withheld(WithheldCredit.INSIDE_BASE, reviewed_head)
    if not adds_content_to_base(reviewed_head, base_commit, request.folder):
        return _Withheld(WithheldCredit.NO_CONTENT_ADDED, reviewed_head)
    return None


def _holding_withheld(
    all_holding_references: tuple[str, ...],
    reviewed_head: str,
    head: str,
    request: OpenRequest,
    own_reference: str | None,
) -> _Withheld | None:
    """Return why the branches that hold a reviewed commit without the head withhold credit.

    ::

        none                                              -> None
        refs/heads/feature-backup                         -> HELD_BY_OTHER_REFERENCE
        refs/remotes/origin/feature, clone default fetch  -> None
        refs/remotes/origin/feature, another refspec      -> MAPPED_TRACKING_REFERENCE
        refs/heads/feature, an ancestor of the head       -> LOCAL_BRANCH_BEHIND
        refs/heads/feature, with commits the head lacks   -> HELD_BY_OTHER_REFERENCE
    """
    own_local_reference = LOCAL_BRANCH_REFERENCE_TEMPLATE.format(branch=request.branch)
    all_other_references = [
        each_reference
        for each_reference in all_holding_references
        if each_reference not in (own_reference, own_local_reference)
    ]
    if all_other_references:
        return _Withheld(WithheldCredit.HELD_BY_OTHER_REFERENCE, reviewed_head, all_other_references[0])
    if own_reference in all_holding_references:
        refspec = foreign_origin_fetch_refspec(request.folder)
        if refspec is not None:
            return _Withheld(WithheldCredit.MAPPED_TRACKING_REFERENCE, reviewed_head, own_reference, refspec)
    if own_local_reference not in all_holding_references:
        return None
    if is_outside_base(own_local_reference, head, request.folder):
        return _Withheld(WithheldCredit.HELD_BY_OTHER_REFERENCE, reviewed_head, own_local_reference)
    return _Withheld(WithheldCredit.LOCAL_BRANCH_BEHIND, reviewed_head, own_local_reference)


def _withheld_reason(request: OpenRequest, withheld: _Withheld) -> str:
    base_label = (
        NAMED_BASE_TEMPLATE.format(base=request.base)
        if request.base
        else GH_PICKED_BASE_TEMPLATE.format(branch=request.base_setting_branch or request.branch)
    )
    all_fields = {
        "slug": request.slug,
        "head": request.head,
        "reviewed": withheld.reviewed_head,
        "reference": withheld.reference,
        "refspec": withheld.refspec,
        "branch": request.branch,
        "base": base_label,
        "host": os.environ.get(GH_HOST_VARIABLE, ""),
        "session_repository": os.environ.get(GH_REPOSITORY_ENVIRONMENT_NAME, ""),
        "review_command": _review_command(),
    }
    return (WITHHELD_CREDIT_REASON_PREFIX + withheld.cause.value).format(**all_fields)


def merge_request_from(all_payload_fields: dict[str, object]) -> MergeRequest | None:
    """Read the merge a PreToolUse payload asks for.

    ::

        mcp__github__merge_pull_request {owner, repo, pullNumber, expectedHeadSha}
        mcp__github__enable_pr_auto_merge {owner, repo, pullNumber}
        gh pr merge 12 --repo o/r --match-head-commit abc123
        gh api repos/o/r/pulls/12/merge -X PUT
        /usr/bin/gh pr merge 12 --repo o/r

    Args:
        all_payload_fields: The parsed PreToolUse input.

    Returns:
        The merge request, or None when the call merges nothing.
    """
    tool_name = all_payload_fields.get("tool_name")
    tool_input = all_payload_fields.get("tool_input")
    if not isinstance(tool_name, str) or not isinstance(tool_input, dict):
        return None
    if tool_name.endswith((MERGE_TOOL_SUFFIX, AUTO_MERGE_TOOL_SUFFIX)):
        return _tool_merge_request(tool_name, tool_input)
    command = tool_input.get("command")
    if tool_name not in ALL_SHELL_TOOL_NAMES or not isinstance(command, str):
        return None
    return _shell_merge_request(command)


def _tool_merge_request(tool_name: str, all_tool_input: dict[object, object]) -> MergeRequest:
    number = all_tool_input.get(NUMBER_FIELD)
    pinned_head = all_tool_input.get(EXPECTED_HEAD_FIELD)
    return MergeRequest(
        owner=str(all_tool_input.get(OWNER_FIELD, "")),
        repo=str(all_tool_input.get(REPO_FIELD, "")),
        number=int(number) if isinstance(number, (int, float)) else None,
        pinned_head=pinned_head if isinstance(pinned_head, str) and pinned_head else None,
        is_auto_merge=tool_name.endswith(AUTO_MERGE_TOOL_SUFFIX),
    )


def _shell_merge_request(command: str) -> MergeRequest | None:
    merge_request = _text_merge_request(command)
    if merge_request is not None or not LOOSE_GH_PROGRAM_PATTERN.search(command):
        return merge_request
    for each_text in _texts_with_plain_gh(command):
        merge_request = _text_merge_request(each_text)
        if merge_request is not None:
            return merge_request
    return None


def _texts_with_plain_gh(command: str) -> list[str]:
    """Return each shell text the command runs, with a gh called by its path written as plain ``gh``.

    ::

        "/opt/my tools/gh" pr merge 12                    -> gh pr merge 12
        bash -c "/usr/bin/gh pr merge 12"                 -> the command, then gh pr merge 12
        gh pr comment 5 --body "/usr/bin/gh pr merge 12"  -> unchanged, a quoted value is one word

    Comments and heredoc bodies are dropped. A command whose quotes do not
    close, such as a PowerShell folder that ends in a backslash, is read as written.
    """
    all_lines = quote_aware_lines(command)
    all_texts = [command] if all_lines is None else all_wrapped_command_texts(LINE_FEED.join(all_lines))
    return [
        SHELL_WORD_BEFORE_MERGE_PATTERN.sub(_word_with_plain_gh, each_text) for each_text in all_texts
    ]


def _word_with_plain_gh(word_match: re.Match[str]) -> str:
    if word_match["before_merge"] is None:
        return word_match["word"]
    unquoted_word = SHELL_QUOTE_CHARACTER_PATTERN.sub("", word_match["word"])
    is_gh_program = GH_PROGRAM_WORD_PATTERN.search(unquoted_word) is not None
    return GH_PROGRAM_NAME if is_gh_program else word_match["word"]


def _text_merge_request(command: str) -> MergeRequest | None:
    api_match = GH_API_MERGE_PATTERN.search(command)
    if api_match:
        return MergeRequest(
            owner=api_match["owner"],
            repo=api_match["repo"],
            number=int(api_match["number"]),
            pinned_head=_api_pinned_head(command),
            is_auto_merge=False,
        )
    merge_match = GH_PR_MERGE_PATTERN.search(command)
    if not merge_match or _only_disables_auto_merge(command):
        return None
    rest = merge_match["rest"]
    owner, repo, number = _gh_pr_merge_target(rest)
    head_match = MATCH_HEAD_PATTERN.search(rest)
    return MergeRequest(
        owner=owner,
        repo=repo,
        number=number,
        pinned_head=head_match["sha"] if head_match else None,
        is_auto_merge=bool(AUTO_OPTION_PATTERN.search(rest)),
    )


def _only_disables_auto_merge(command: str) -> bool:
    all_segments = _shell_segments(command)
    if all_segments is None:
        return False
    all_merge_segments = [
        each_segment
        for each_segment in all_segments
        if GH_PR_MERGE_CALL_PATTERN.search(SHELL_WORD_SEPARATOR.join(each_segment))
    ]
    return len(all_merge_segments) == len(GH_PR_MERGE_CALL_PATTERN.findall(command)) and all(
        _carries_disable_auto(each_segment) for each_segment in all_merge_segments
    )


def _has_shell_comment(command: str) -> bool:
    unquoted_command = SHELL_QUOTED_TEXT_PATTERN.sub(SHELL_QUOTED_TEXT_PLACEHOLDER, command)
    return SHELL_COMMENT_START_PATTERN.search(unquoted_command) is not None


def _shell_segments(command: str) -> list[list[str]] | None:
    if _has_shell_comment(command):
        return None
    lexer = shlex.shlex(command, posix=True, punctuation_chars=SHELL_PUNCTUATION_CHARACTERS)
    lexer.whitespace = SHELL_WHITESPACE_CHARACTERS
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        all_words = list(lexer)
    except ValueError:
        return None
    all_segments: list[list[str]] = [[]]
    for each_word in all_words:
        if each_word and set(each_word) <= set(SHELL_PUNCTUATION_CHARACTERS):
            all_segments.append([])
        else:
            all_segments[-1].append(each_word)
    return all_segments


def _merge_arguments(all_words: list[str]) -> list[str] | None:
    for each_index in range(len(all_words) - len(ALL_GH_PR_MERGE_SUBCOMMAND_WORDS)):
        is_gh_program = GH_PROGRAM_WORD_PATTERN.search(all_words[each_index]) is not None
        subcommand_end = each_index + 1 + len(ALL_GH_PR_MERGE_SUBCOMMAND_WORDS)
        if (
            is_gh_program
            and tuple(all_words[each_index + 1 : subcommand_end])
            == ALL_GH_PR_MERGE_SUBCOMMAND_WORDS
        ):
            return all_words[subcommand_end:]
    return None


def _carries_disable_auto(all_segment_words: list[str]) -> bool:
    all_words = _merge_arguments(all_segment_words)
    if all_words is None:
        return False
    all_argument_words = set()
    is_option_value = False
    for each_word in all_words:
        if is_option_value:
            is_option_value = False
            continue
        all_argument_words.add(each_word)
        is_option_value = each_word in ALL_OPTIONS_WITH_VALUE
    sets_auto_flag_value = any(
        each_word.startswith(ALL_AUTO_FLAG_VALUE_PREFIXES) for each_word in all_argument_words
    )
    has_unread_flag_form = any(_is_unread_flag_form(each_word) for each_word in all_argument_words)
    return (
        DISABLE_AUTO_OPTION in all_argument_words
        and AUTO_OPTION not in all_argument_words
        and not sets_auto_flag_value
        and not has_unread_flag_form
    )


def _is_unread_flag_form(word: str) -> bool:
    if word == END_OF_OPTIONS_WORD:
        return True
    if word.startswith(END_OF_OPTIONS_WORD) or not word.startswith(SHORT_OPTION_PREFIX):
        return False
    return len(word) > len(SHORT_OPTION_PREFIX) + 1


def _gh_pr_merge_target(arguments: str) -> tuple[str, str, int | None]:
    url_match = PR_URL_PATTERN.search(arguments)
    if url_match:
        return url_match["owner"], url_match["repo"], int(url_match["number"])
    repo_match = REPO_OPTION_PATTERN.search(arguments)
    number_match = PR_NUMBER_PATTERN.search(_without_option_values(arguments))
    return (
        repo_match["owner"] if repo_match else "",
        repo_match["repo"] if repo_match else "",
        int(number_match["number"]) if number_match else None,
    )


def _api_pinned_head(command: str) -> str | None:
    sha_match = API_SHA_FIELD_PATTERN.search(command)
    return sha_match["sha"] if sha_match else None


def _without_option_values(arguments: str) -> str:
    return OPTION_WITH_VALUE_PATTERN.sub(" ", arguments)


def _is_exempt(slug: str) -> bool:
    listed = os.environ.get(EXEMPT_REPOSITORIES_ENVIRONMENT_VARIABLE, "")
    all_exempt = {
        each.strip().casefold() for each in listed.split(REPOSITORY_SEPARATOR) if each.strip()
    }
    return slug.casefold() in all_exempt


def _numbered_receipt(request: MergeRequest) -> dict[str, object] | None:
    if request.number is None:
        return None
    return read_receipt(receipt_path(request.owner, request.repo, request.number))


def _receipt_head(all_receipt_fields: dict[str, object] | None) -> str | None:
    head = all_receipt_fields.get(RECEIPT_HEAD_KEY) if all_receipt_fields else None
    return head if isinstance(head, str) and head else None


def _accepted_head(
    request: MergeRequest, all_receipt_fields: dict[str, object] | None
) -> str | None:
    if all_receipt_fields is None or request.number is None:
        return None
    is_accepted = is_clean_receipt(
        all_receipt_fields, request.owner, request.repo, request.number
    ) or is_filed_receipt(all_receipt_fields, request.owner, request.repo, request.number)
    return _receipt_head(all_receipt_fields) if is_accepted else None


def _review_command() -> str:
    return os.environ.get(REVIEW_COMMAND_ENVIRONMENT_VARIABLE) or DEFAULT_REVIEW_COMMAND


def deny_reason(request: MergeRequest) -> str | None:
    """Return why a merge must wait for a clean review, or None to allow it.

    Args:
        request: The merge the tool call asks for.

    Returns:
        The deny reason, or None when the merge may run.
    """
    if not request.owner or not request.repo or request.number is None:
        return UNKNOWN_TARGET_REASON
    if _is_exempt(request.slug):
        return None
    numbered_receipt = _numbered_receipt(request)
    numbered_head = _receipt_head(numbered_receipt)
    pass_on_pinned_head = (
        numbered_head is not None
        and request.pinned_head is not None
        and same_commit(numbered_head, request.pinned_head)
    )
    if (
        request.pinned_head
        and not pass_on_pinned_head
        and has_zero_finding_open_review(request.repo, request.pinned_head)
    ):
        return None
    fields = {"slug": request.slug, "number": request.number}
    accepted_head = _accepted_head(request, numbered_receipt)
    if accepted_head is None:
        return NO_CLEAN_REVIEW_REASON_TEMPLATE.format(
            review_command=_review_command(),
            follow_up_step=_follow_up_step(request.owner, request.repo, request.number),
            **fields,
        )
    if request.pinned_head is None and request.is_auto_merge:
        return AUTO_MERGE_REASON_TEMPLATE.format(head=accepted_head, **fields)
    if request.pinned_head is None:
        return UNPINNED_MERGE_REASON_TEMPLATE.format(head=accepted_head, **fields)
    if not same_commit(accepted_head, request.pinned_head):
        return STALE_REVIEW_REASON_TEMPLATE.format(
            head=accepted_head, pinned=request.pinned_head, **fields
        )
    return None


def decision_for(all_payload_fields: dict[str, object]) -> dict[str, object] | None:
    """Return a deny decision for an open or merge with no clean review, else None.

    The gate first reads from the payload alone whether the call opens or
    merges a pull request. Only then does it read git, GitHub, and receipts::

        call opens and merges nothing                     -> None, no read runs
        two chained creates, second head unreviewed       -> deny naming the second head
        an open whose head read ran out of time           -> deny, head unknown, + READS_RAN_OUT_SENTENCE
        an open or merge whose check raises KeyError      -> deny naming KeyError
        a create or merge whose payload read raises       -> deny naming the error

    A payload read that raises for any other call goes on to the shared helper.

    Args:
        all_payload_fields: The parsed PreToolUse input.

    Returns:
        The hook output that denies the call, or None to allow it.
    """
    all_open_calls, merge_request, fault_reason = _payload_reading(all_payload_fields)
    if fault_reason is not None:
        return _deny_decision(fault_reason)
    if not all_open_calls and merge_request is None:
        return None
    try:
        reason = _checked_reason(all_open_calls, merge_request)
    except Exception as error:
        reason = gate_fault_reason(GATE_NAME, error)
    return None if reason is None else _deny_decision(reason)


def _payload_reading(
    all_payload_fields: dict[str, object],
) -> tuple[list[OpenCall], MergeRequest | None, str | None]:
    try:
        return open_calls_from(all_payload_fields), merge_request_from(all_payload_fields), None
    except Exception as error:
        if not _is_open_or_merge_text(all_payload_fields):
            raise
        return [], None, gate_fault_reason(GATE_NAME, error)


def _is_open_or_merge_text(all_payload_fields: dict[str, object]) -> bool:
    tool_name = all_payload_fields.get("tool_name")
    tool_input = all_payload_fields.get("tool_input")
    if not isinstance(tool_name, str):
        return False
    if tool_name.endswith((CREATE_TOOL_SUFFIX, MERGE_TOOL_SUFFIX, AUTO_MERGE_TOOL_SUFFIX)):
        return True
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if tool_name not in ALL_SHELL_TOOL_NAMES or not isinstance(command, str):
        return False
    is_gh_action = bool(LOOSE_GH_PROGRAM_PATTERN.search(command) and LOOSE_OPEN_OR_MERGE_WORD_PATTERN.search(command))
    return is_gh_action or LOOSE_PULL_REQUEST_SCRIPT_PATTERN.search(command) is not None


def _checked_reason(
    all_open_calls: list[OpenCall], merge_request: MergeRequest | None
) -> str | None:
    with gate_run() as run:
        reason = _first_open_deny_reason(all_open_calls) or (
            deny_reason(merge_request) if merge_request is not None else None
        )
    if reason is not None and (run.was_read_cut_short or run.timed_out_read_count > 0):
        return reason + READS_RAN_OUT_SENTENCE
    return reason


def _deny_decision(reason: str) -> dict[str, object]:
    return {
        HOOK_SPECIFIC_OUTPUT_KEY: {
            "hookEventName": HOOK_EVENT_NAME,
            PERMISSION_DECISION_KEY: DENY_DECISION,
            PERMISSION_DECISION_REASON_KEY: reason,
        }
    }


def _first_open_deny_reason(all_open_calls: list[OpenCall]) -> str | None:
    """Return the first deny reason among the opens, putting an unsettled head after every other reason.

    ::

        a create with no clean review, then one at an unsettled head  -> the missing review
        only creates at an unsettled head                              -> run the create on its own

    A missing review needs a review before any create can run, so that
    reason comes first even when an earlier create shares its command with
    an unsettled step.

    An open refused before, or one with the bypass flag in front, goes on without
    a review. Those opens are logged only when no open in the call is denied.
    """
    unsettled_reason: str | None = None
    all_unreviewed_opens: list[tuple[OpenRequest, str]] = []
    for each_call in all_open_calls:
        request = open_request_for(each_call)
        reason = open_deny_reason(request)
        if reason is None:
            continue
        if request.is_plain_words and reason != UNKNOWN_OPEN_TARGET_REASON:
            has_bypass_flag = isinstance(each_call, ShellOpenCall) and each_call.has_bypass_flag
            route = unreviewed_route(request, has_bypass_flag)
            if route is not None:
                all_unreviewed_opens.append((request, route))
                continue
            reason += unreviewed_ways_sentence(request)
        if isinstance(each_call, ShellOpenCall) and each_call.is_prefix_origin_check:
            reason += PREFIX_ORIGIN_CHECK_SENTENCE
        if not reason.startswith(UNSETTLED_HEAD_REASON_TEMPLATE.format(slug=request.slug, head=request.head)):
            return reason
        unsettled_reason = unsettled_reason or reason
    if unsettled_reason is None:
        for each_request, each_route in all_unreviewed_opens:
            record_unreviewed_open(each_request, each_route)
    return unsettled_reason


def main() -> int:
    """Start the read deadlines, read one payload, print a deny when needed, and exit zero."""
    with read_deadlines_started():
        return print_decision_from_stdin(decision_for)


if __name__ == "__main__":
    sys.exit(main())
