"""Change the session's review state for a prompt and a stop, for the turn review gate.

The gate calls these while it holds the lock on the session's state file. A
stop claims its range before the review starts. It moves the baseline to
snapshot B, marks the turn closed, and saves both. A second stop during the
review starts from B, so no range is reviewed twice.

A prompt marks the turn open. When the last turn is still open, no stop has
claimed it yet: its stop is racing this prompt, or the user interrupted it::

    prompt 1  ->  baseline A, turn open
    stop 1    ->  starts; the next prompt runs before its claim
    prompt 2  ->  turn still open, so A stays the baseline
    stop 1    ->  claims A..B and reviews turn 1's edits

Edits the user made between those two turns are then reviewed too. When a
prompt found the turn open less than 10 seconds before the claim, that prompt
began the next turn, so the stop leaves it open. A later claim closes it,
which ends the open turn an interrupt left behind.

Each baseline carries the HEAD commit H and the default branch commit T
from when it was taken. At the stop, snapshot B holds the working tree. The
base is the candidate that leaves the fewest added lines in the diff to B,
then the fewest deleted lines, with snapshot A first on a tie::

    A                          always
    the clean merge of A, T    when HEAD took in T: T is in HEAD's history
                               and not in H's
    the clean merge of A, P    when HEAD took in P: the newest commit of the
                               remote default branch that arrived after the
                               prompt, none of them made in this checkout
    P                          when P exists, H left HEAD's history but a
                               branch still holds H
    HEAD                       when H left HEAD's history but a branch still
                               holds H, and HEAD is in the history of H or of T
    merge-base(HEAD, T)        when H left HEAD's history but a branch still holds H

Each candidate holds only files from before the turn, so a line the turn
wrote shows as added from every one of them. A line from before the turn
shows from A when the turn moved HEAD to another commit, and the closer
candidate leaves it out::

    prompt    ->  baseline A on branch feature, one commit ahead of main
    agent     ->  switches to main and changes nothing
    stop      ->  A..B adds main's version of the line feature changed;
                  HEAD..B adds nothing, so HEAD is the base and no review runs

P covers a checkout that something else brings up to date while the turn runs.
Those commits come from the remote, so the turn wrote none of them.

The merge of A and T covers a turn that rebases its branch onto main or
merges main into it. A turn that stays on its branch without taking in T
keeps only A, so a line it writes as main has it is still reviewed. A turn
whose HEAD still holds H keeps only A and that merge, so a revert the turn
commits on its branch is still reviewed. So does a turn that leaves no
branch holding H, so a reset that drops commits from the branch is
reviewed as the removal it is. When HEAD left H or took in T, an edit that
puts back a line another candidate already holds at that spot is not
reviewed. When HEAD left H, an edit left before the prompt that HEAD lacks
is reviewed. Without a saved H, the stop keeps snapshot A as the base.

The claim also lists the findings the dismissal file contests. The judge gets the
checkout path and one JSON object of data::

    {"requests": [{"id": "TR-1", "commit_range": "A..B",
                   "finding": "src/service.py:3 - ...", "reason_to_dismiss": "..."}],
     "user_messages": ["the last five messages the user typed, cut to 2000 characters"]}

The judge gets no other part of the
conversation. A ``Dismiss`` line for an id that is not open, or
one sent at the hold cap, is logged and not judged.

After the review, each new finding gets the next id of the session and is
saved as open. An approved dismissal marks its finding dismissed. A rejection
marks it upheld and adds one line to the note. A stop with a note adds one to
the count. A stop below the cap with no
finding, no rejection and no dismissal to judge resets the count. A prompt that starts
with ``<task-notification`` keeps the count.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from hooks_constants.turn_review_gate_constants import (
    BLOCK_REASON_TEMPLATE,
    DISMISS_AT_CAP_DIAGNOSTIC_TEMPLATE,
    DISMISS_IGNORED_DIAGNOSTIC_TEMPLATE,
    FINDING_DISMISSED_DIAGNOSTIC_TEMPLATE,
    FINDING_LINE_SEPARATOR,
    FINDING_LINE_WITH_ID_TEMPLATE,
    FINDING_STATUS_DISMISSED,
    FINDING_STATUS_OPEN,
    FINDING_STATUS_UPHELD,
    FINDING_UPHELD_DIAGNOSTIC_TEMPLATE,
    HEAD_REVISION,
    JUDGE_COMMIT_RANGE_TEMPLATE,
    JUDGE_DATA_INDENT,
    JUDGE_DATA_REQUESTS_KEY,
    JUDGE_DATA_USER_MESSAGES_KEY,
    JUDGE_ID_KEY,
    JUDGE_PROMPT_TEMPLATE,
    JUDGE_REQUEST_FINDING_KEY,
    JUDGE_REQUEST_RANGE_KEY,
    JUDGE_REQUEST_REASON_KEY,
    KEEP_OUT_OF_REPLY_TEXT,
    MACHINE_PROMPT_PREFIX,
    MAXIMUM_BLOCKS_IN_A_ROW,
    MAXIMUM_USER_MESSAGE_CHARACTERS,
    OUTSIDE_REPOSITORY_LABEL,
    RACING_STOP_WINDOW_SECONDS,
    REJECTION_LINE_SEPARATOR,
    REJECTION_LINE_TEMPLATE,
    REPOSITORY_FINDINGS_SEPARATOR,
    REPOSITORY_FINDINGS_TEMPLATE,
    SENTENCE_END_CHARACTERS,
    UNKNOWN_FINDING_LABEL,
    WAKE_PART_SEPARATOR,
    WORD_SEPARATOR,
)
from turn_review_findings import JudgeVerdict
from turn_review_snapshot import (
    changed_line_counts,
    default_branch_tip,
    head_commit,
    is_ancestor,
    is_on_a_branch,
    merge_base,
    merged_snapshot,
    pulled_default_tip,
    snapshot_onto,
    working_tree_snapshot,
)
from turn_review_state import (
    _Finding,
    _ReviewState,
    _dismiss_path,
    _finding_number,
    _load_state,
    _log,
    _next_finding_id,
    _save_state,
)


def _is_wake_prompt(prompt_text: object) -> bool:
    return isinstance(prompt_text, str) and prompt_text.lstrip().startswith(MACHINE_PROMPT_PREFIX)


def _record_baseline_place(review_state: _ReviewState, repository_root: Path) -> None:
    review_state.all_baseline_heads.pop(str(repository_root), None)
    review_state.all_default_tips.pop(str(repository_root), None)
    head = head_commit(repository_root)
    if head is not None:
        review_state.all_baseline_heads[str(repository_root)] = head
    default_tip = default_branch_tip(repository_root)
    if default_tip is not None:
        review_state.all_default_tips[str(repository_root)] = default_tip


def _places_of(all_places: dict[str, str], all_baselines: dict[str, str]) -> dict[str, str]:
    return {each_root: each_place for each_root, each_place in all_places.items() if each_root in all_baselines}


def _take_prompt_baselines(review_state: _ReviewState, all_roots: list[Path]) -> None:
    if not review_state.is_turn_open:
        review_state.all_baselines = {}
        review_state.all_baseline_heads = {}
        review_state.all_default_tips = {}
    for each_root in all_roots:
        if str(each_root) in review_state.all_baselines:
            continue
        snapshot_commit = working_tree_snapshot(each_root, None)
        if snapshot_commit is None:
            continue
        review_state.all_baselines[str(each_root)] = snapshot_commit
        _record_baseline_place(review_state, each_root)


def _candidate_bases(
    review_state: _ReviewState, repository_root: Path, base_commit: str
) -> list[str]:
    baseline_head = review_state.all_baseline_heads.get(str(repository_root))
    default_tip = review_state.all_default_tips.get(str(repository_root))
    if baseline_head is None:
        return [base_commit]
    all_candidates = [base_commit]
    if (
        default_tip is not None
        and is_ancestor(repository_root, default_tip, HEAD_REVISION)
        and not is_ancestor(repository_root, default_tip, baseline_head)
    ):
        all_candidates.append(merged_snapshot(repository_root, base_commit, default_tip))
    all_known_tips = [each for each in (baseline_head, default_tip) if each is not None]
    pulled_tip = pulled_default_tip(repository_root, all_known_tips)
    if pulled_tip is not None:
        all_candidates.append(merged_snapshot(repository_root, base_commit, pulled_tip))
    if is_ancestor(repository_root, baseline_head, HEAD_REVISION) or not is_on_a_branch(
        repository_root, baseline_head
    ):
        return [each for each in all_candidates if each is not None]
    head = head_commit(repository_root)
    if head is not None and any(
        is_ancestor(repository_root, head, each_tip) for each_tip in all_known_tips
    ):
        all_candidates.append(head)
    all_candidates.append(pulled_tip)
    if default_tip is not None:
        all_candidates.append(merge_base(repository_root, HEAD_REVISION, default_tip))
    return [each for each in all_candidates if each is not None]


def _turn_range(
    review_state: _ReviewState, repository_root: Path
) -> tuple[str | None, str | None]:
    base_commit = review_state.all_baselines.get(str(repository_root))
    turn_commit = working_tree_snapshot(repository_root, base_commit)
    if base_commit is None or turn_commit is None or turn_commit == base_commit:
        return base_commit, turn_commit
    all_counted_bases = []
    for each_candidate in _candidate_bases(review_state, repository_root, base_commit):
        line_counts = changed_line_counts(repository_root, each_candidate, turn_commit)
        if line_counts is not None:
            all_counted_bases.append((line_counts, each_candidate))
    if not all_counted_bases:
        return base_commit, turn_commit
    _, closest_base = min(all_counted_bases, key=lambda each_counted: each_counted[0])
    if closest_base == base_commit:
        return base_commit, turn_commit
    closest_turn_commit = snapshot_onto(repository_root, turn_commit, closest_base)
    if closest_turn_commit is None:
        return base_commit, turn_commit
    return closest_base, closest_turn_commit


@dataclass(frozen=True)
class _JudgeRequest:
    finding_id: str
    finding: _Finding
    reason: str


@dataclass(frozen=True)
class _StopClaim:
    all_turn_ranges: list[tuple[Path, str, str]] = field(default_factory=list)
    all_judge_requests: list[_JudgeRequest] = field(default_factory=list)


def _judge_requests(
    review_state: _ReviewState,
    all_dismiss_reasons: dict[str, str],
    all_roots: list[Path],
    is_capped: bool,
) -> list[_JudgeRequest]:
    all_root_names = {str(each_root) for each_root in all_roots}
    all_requests: list[_JudgeRequest] = []
    for each_id, each_reason in all_dismiss_reasons.items():
        finding = review_state.all_findings.get(each_id)
        skip_diagnostic = _dismiss_skip_diagnostic(each_id, finding, all_root_names, is_capped)
        if skip_diagnostic is not None:
            _log(skip_diagnostic)
            continue
        if finding is not None:
            all_requests.append(_JudgeRequest(each_id, finding, each_reason))
    return all_requests


def _dismiss_skip_diagnostic(
    finding_id: str, finding: _Finding | None, all_root_names: set[str], is_capped: bool
) -> str | None:
    if finding is None:
        return DISMISS_IGNORED_DIAGNOSTIC_TEMPLATE.format(
            finding_id=finding_id, status=UNKNOWN_FINDING_LABEL
        )
    if finding.status != FINDING_STATUS_OPEN:
        return DISMISS_IGNORED_DIAGNOSTIC_TEMPLATE.format(
            finding_id=finding_id, status=finding.status
        )
    if finding.repository not in all_root_names:
        return DISMISS_IGNORED_DIAGNOSTIC_TEMPLATE.format(
            finding_id=finding_id, status=OUTSIDE_REPOSITORY_LABEL
        )
    if is_capped:
        return DISMISS_AT_CAP_DIAGNOSTIC_TEMPLATE.format(finding_id=finding_id)
    return None


def _claim_locked_stop(
    session_id: object, all_roots: list[Path], all_dismiss_reasons: dict[str, str]
) -> _StopClaim:
    review_state = _load_state(session_id)
    is_capped = review_state.blocks_in_a_row >= MAXIMUM_BLOCKS_IN_A_ROW
    all_judge_requests = _judge_requests(review_state, all_dismiss_reasons, all_roots, is_capped)
    all_next_baselines: dict[str, str] = {}
    all_turn_ranges: list[tuple[Path, str, str]] = []
    for each_root in all_roots:
        base_commit, turn_commit = _turn_range(review_state, each_root)
        if turn_commit is None:
            continue
        all_next_baselines[str(each_root)] = turn_commit
        _record_baseline_place(review_state, each_root)
        if base_commit is not None and base_commit != turn_commit and not is_capped:
            all_turn_ranges.append((each_root, base_commit, turn_commit))
    if not all_turn_ranges and not all_judge_requests and not is_capped:
        review_state.blocks_in_a_row = 0
    review_state.all_baselines = all_next_baselines
    review_state.all_baseline_heads = _places_of(review_state.all_baseline_heads, all_next_baselines)
    review_state.all_default_tips = _places_of(review_state.all_default_tips, all_next_baselines)
    review_state.is_turn_open = (
        review_state.open_turn_prompt_at is not None
        and time.time() - review_state.open_turn_prompt_at < RACING_STOP_WINDOW_SECONDS
    )
    review_state.open_turn_prompt_at = None
    _save_state(session_id, review_state)
    return _StopClaim(all_turn_ranges, all_judge_requests)


def _judge_prompt(
    repository_root: Path, all_requests: list[_JudgeRequest], all_user_messages: list[str]
) -> str:
    judge_data = {
        JUDGE_DATA_REQUESTS_KEY: [
            {
                JUDGE_ID_KEY: each_request.finding_id,
                JUDGE_REQUEST_RANGE_KEY: JUDGE_COMMIT_RANGE_TEMPLATE.format(
                    base_commit=each_request.finding.base_commit,
                    turn_commit=each_request.finding.turn_commit,
                ),
                JUDGE_REQUEST_FINDING_KEY: each_request.finding.text,
                JUDGE_REQUEST_REASON_KEY: each_request.reason,
            }
            for each_request in all_requests
        ],
        JUDGE_DATA_USER_MESSAGES_KEY: all_user_messages,
    }
    return JUDGE_PROMPT_TEMPLATE.format(
        repository=repository_root,
        user_message_characters=MAXIMUM_USER_MESSAGE_CHARACTERS,
        judge_data=json.dumps(judge_data, indent=JUDGE_DATA_INDENT, ensure_ascii=True),
    )


def _one_line(judge_reason: str) -> str:
    return WORD_SEPARATOR.join(judge_reason.split())


def _one_sentence(judge_reason: str) -> str:
    return _one_line(judge_reason).rstrip(SENTENCE_END_CHARACTERS)


def _apply_verdicts(
    review_state: _ReviewState, all_verdicts: dict[str, JudgeVerdict]
) -> list[str]:
    all_rejection_lines: list[str] = []
    for each_id in sorted(all_verdicts, key=_finding_number):
        finding = review_state.all_findings.get(each_id)
        if finding is None or finding.status != FINDING_STATUS_OPEN:
            continue
        verdict = all_verdicts[each_id]
        finding.judge_reason = verdict.reason
        if verdict.is_approved:
            finding.status = FINDING_STATUS_DISMISSED
            _log(
                FINDING_DISMISSED_DIAGNOSTIC_TEMPLATE.format(
                    finding_id=each_id, reason=_one_line(verdict.reason)
                )
            )
            continue
        finding.status = FINDING_STATUS_UPHELD
        _log(
            FINDING_UPHELD_DIAGNOSTIC_TEMPLATE.format(
                finding_id=each_id, reason=_one_line(verdict.reason)
            )
        )
        all_rejection_lines.append(
            REJECTION_LINE_TEMPLATE.format(
                finding_id=each_id, reason=_one_sentence(verdict.reason)
            )
        )
    return all_rejection_lines


def _record_new_findings(
    review_state: _ReviewState, all_repository_findings: list[tuple[Path, str, str, list[str]]]
) -> list[str]:
    all_repository_blocks: list[str] = []
    for each_root, each_base_commit, each_turn_commit, each_finding_lines in all_repository_findings:
        all_lines_with_ids: list[str] = []
        for each_line in each_finding_lines:
            finding_id = _next_finding_id(review_state)
            review_state.all_findings[finding_id] = _Finding(
                each_line, str(each_root), each_base_commit, each_turn_commit
            )
            all_lines_with_ids.append(
                FINDING_LINE_WITH_ID_TEMPLATE.format(finding_id=finding_id, finding=each_line)
            )
        all_repository_blocks.append(
            REPOSITORY_FINDINGS_TEMPLATE.format(
                repository=each_root.name,
                findings=FINDING_LINE_SEPARATOR.join(all_lines_with_ids),
            )
        )
    return all_repository_blocks


def _locked_stop_wake(
    session_id: object,
    all_repository_findings: list[tuple[Path, str, str, list[str]]],
    all_verdicts: dict[str, JudgeVerdict],
) -> str | None:
    review_state = _load_state(session_id)
    all_wake_parts: list[str] = []
    all_rejection_lines = _apply_verdicts(review_state, all_verdicts)
    if all_rejection_lines:
        all_wake_parts.append(REJECTION_LINE_SEPARATOR.join(all_rejection_lines))
    all_repository_blocks = _record_new_findings(review_state, all_repository_findings)
    if all_repository_blocks:
        all_wake_parts.append(
            BLOCK_REASON_TEMPLATE.format(
                dismiss_path=_dismiss_path(session_id),
                all_findings=REPOSITORY_FINDINGS_SEPARATOR.join(all_repository_blocks),
            )
        )
    if all_wake_parts:
        all_wake_parts.append(KEEP_OUT_OF_REPLY_TEXT)
        review_state.blocks_in_a_row += 1
    elif review_state.blocks_in_a_row < MAXIMUM_BLOCKS_IN_A_ROW:
        review_state.blocks_in_a_row = 0
    _save_state(session_id, review_state)
    return WAKE_PART_SEPARATOR.join(all_wake_parts) or None
