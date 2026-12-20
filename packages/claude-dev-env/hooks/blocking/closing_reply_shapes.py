"""Find two closing-reply shapes the user corrected: a promised later report, and open items sent as a list.

The open tasks Stop gate reads the reply a turn ends with. Two shapes in it
leave work with the user that the agent could carry itself::

    flag: The benchmark table will be posted when you get back.
    flag: I'll report back once CI ends.
    flag: What I deferred:  followed by 3 or more list or table items
    ok:   No report will follow.
    ok:   I'll merge each lint fix once the bots report back.
    ok:   Changed files:  followed by 5 bullets
    ok:   Deferred:  followed by 2 bullets

The promise patterns are ``when you're / are / get / come back``; a report,
summary, write-up, recap, or result that "will be here / waiting / ready /
posted" or "will follow / land / arrive / come"; ``I'll`` or ``I will``
report, post, send, share, update you, let you know, follow up, circle back,
check back, or get back to you before when, once, after, later, tomorrow, or
in the morning; and ``I'll report back``. A match is skipped when no, not,
never, none, or nothing comes before it in its sentence.

An open-item list is a run of item lines: bullets, numbered lines, and table
body rows. A run goes on across blank lines, indented lines, and a table's
header and separator rows. Its lead is the nearest non-blank line above it.
The lead loses its code spans and its double-quoted text first. It must
name open work (deferred, sidestepped, remaining, outstanding, still open,
open items, next steps, follow-ups, to-dos, pending, parked, and the like)
and hold no no, none, nothing, nobody, or zero. A lead whose every open-work
word has a completion word in its clause names done work, and so does a lead
whose last word is a completion word that is not negated::

    flag: Remaining work after the merged fixes:   "after" ends the clause
    flag: What I fixed and what I deferred:         "and" ends the clause
    flag: Follow-ups not yet merged:                a negated completion word
    flag: Remaining tasks, not done:                a negated last word
    ok:   I fixed the three follow-ups you flagged:
    ok:   All pending checks passed:
    ok:   Remaining tasks, now done:                the last word is "done"

The completion words are fixed, closed, resolved, removed, passed, passes,
completed, merged, landed, addressed, finished, cleared, shipped, handled,
done, and covers. Not, never, or a word ending in n't before one, with an
optional yet or been, negates it. A clause ends at punctuation, a dash, or
and, or, but, while, after, before, besides, except, beyond, or plus.

Fences, HTML blocks, quoted lines, and code spans are left out of both checks,
and the list lead also loses its double-quoted text.

The typed prompt can ask for either shape. Before the ask check, the prompt
loses its ``<system-reminder>`` blocks, its ``>`` quoted lines, its code
spans, and any double-quoted text that holds a space. An ask counts unless a
negator (no, not, never, none, nothing, without, don't, do not, no need,
never mind) comes before it in its clause; clauses end at ``. ! ? ; ,`` or a
line break, and a new clause starts at the word "then". A report ask is a verb
ask (report back, summarize, update me, let me know, tell me when, once, or
how), or a bare report, summary, or recap in a clause that also names a later
time (when, once, after, later, tomorrow, then, at the end). A prompt that
opens with a harness envelope, such as ``<task-notification>``, never asks::

    exempts the promise:  "report back when the run ends"
    exempts the promise:  "don't stop until it is merged, then give me a summary"
    exempts the list:     "list the deferred items as bullets"
    no exemption:         "no report needed, just finish"
    no exemption:         "Fix the report page."
    no exemption:         "no list please, ask me instead"
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import NamedTuple

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)
blocking_directory = str(Path(__file__).resolve().parent)
if blocking_directory not in sys.path:
    sys.path.insert(0, blocking_directory)

from final_reply_gate import blocks_masked, prose_paragraphs
from hooks_constants.final_reply_gate_constants import (
    ALL_HTML_BLOCK_CLOSER_PATTERNS,
    CARRIAGE_RETURN_LINE_BREAK,
    HTML_BLOCK_OPENER_PATTERN,
    LINE_BREAK,
)
from hooks_constants.open_tasks_stop_gate_constants import (
    ALL_ASK_ONLY_ENVELOPE_MARKERS,
    ALL_PROMISED_REPORT_PATTERNS,
    ASK_NEGATOR_PATTERN,
    BACKTICK_TEXT_PATTERN,
    ALL_INDENTED_LINE_PREFIXES,
    CODE_FENCE_LINE_PATTERN,
    COMPLETION_NEGATOR_GROUP,
    COMPLETION_WORD_PATTERN,
    DONE_LEAD_TAIL_PATTERN,
    GOVERNANCE_BREAK_PATTERN,
    LATER_TIME_PATTERN,
    LEAD_NEGATOR_PATTERN,
    LEAD_QUOTED_TEXT_PATTERN,
    LIST_ASK_PATTERN,
    LIST_ITEM_LINE_PATTERN,
    OPEN_ITEM_LEAD_PATTERN,
    OPEN_ITEM_LIST_MINIMUM,
    PROMISE_NEGATOR_PATTERN,
    PROMPT_CLAUSE_SPLIT_PATTERN,
    QUOTED_PROMPT_LINE_PATTERN,
    QUOTED_REPLY_LINE_PATTERN,
    REMOVED_PROMPT_TEXT,
    REPLY_SENTENCE_END_PATTERN,
    REPORT_NOUN_ASK_PATTERN,
    REPORT_VERB_ASK_PATTERN,
    SPACED_QUOTE_PATTERN,
    TABLE_ROW_LINE_PATTERN,
    TABLE_SEPARATOR_LINE_PATTERN,
)
from hooks_constants.spawn_readiness_hook_constants import ALL_HARNESS_ENVELOPE_MARKERS
from open_task_asks import prompt_without_reminders


class OpenItemList(NamedTuple):
    """A run of open items in a closing reply: the lead line above it, and how many items it holds."""

    lead: str
    item_count: int


def _prompt_asks_for(
    prompt_text: str, ask_pattern: re.Pattern[str], clause_pattern: re.Pattern[str] | None
) -> bool:
    stripped_text = prompt_without_reminders(prompt_text)
    if stripped_text.startswith((*ALL_HARNESS_ENVELOPE_MARKERS, *ALL_ASK_ONLY_ENVELOPE_MARKERS)):
        return False
    cleaned_text = QUOTED_PROMPT_LINE_PATTERN.sub(REMOVED_PROMPT_TEXT, stripped_text)
    cleaned_text = BACKTICK_TEXT_PATTERN.sub(REMOVED_PROMPT_TEXT, cleaned_text)
    cleaned_text = SPACED_QUOTE_PATTERN.sub(REMOVED_PROMPT_TEXT, cleaned_text)
    return any(
        ASK_NEGATOR_PATTERN.search(each_clause[: each_ask.start()]) is None
        for each_clause in PROMPT_CLAUSE_SPLIT_PATTERN.split(cleaned_text)
        if clause_pattern is None or clause_pattern.search(each_clause) is not None
        for each_ask in ask_pattern.finditer(each_clause)
    )


def _prompt_asks_for_report(prompt_text: str) -> bool:
    return _prompt_asks_for(prompt_text, REPORT_VERB_ASK_PATTERN, None) or _prompt_asks_for(
        prompt_text, REPORT_NOUN_ASK_PATTERN, LATER_TIME_PATTERN
    )


def prompt_asks_for_list(prompt_text: str) -> bool:
    """Return True when the typed prompt asks for a list, by the ask rules above.

    ::

        "list the deferred items as bullets"   -> True
        "don't list them, just fix them"       -> False
        "Fix the build"                        -> False
    """
    return _prompt_asks_for(prompt_text, LIST_ASK_PATTERN, None)


def _sentence_before(paragraph_text: str, match_start: int) -> str:
    all_sentence_ends = list(REPLY_SENTENCE_END_PATTERN.finditer(paragraph_text, 0, match_start))
    sentence_start = all_sentence_ends[-1].end() if all_sentence_ends else 0
    return paragraph_text[sentence_start:match_start]


def promised_report_phrase(reply_text: str, prompt_text: str) -> str | None:
    """Return the words in the closing reply that promise the user a later report, or None.

    ::

        "The benchmark table will be posted when you get back."  -> "when you get back"
        "I'll report back once CI ends."                   -> "I'll report back"
        "No report will follow."                           -> None
        the promise, after the prompt "report back when the run ends" -> None

    Args:
        reply_text: The closing reply the turn ends with.
        prompt_text: The prompt that started the turn.

    Returns:
        The matched promise, or None when the reply holds none or the prompt asked for a report.
    """
    if _prompt_asks_for_report(prompt_text):
        return None
    all_promises = (
        _unnegated_promise(each_paragraph) for each_paragraph in prose_paragraphs(reply_text)
    )
    return next((each_promise for each_promise in all_promises if each_promise is not None), None)


def _unnegated_promise(paragraph_text: str) -> str | None:
    all_matches = (
        each_match
        for each_pattern in ALL_PROMISED_REPORT_PATTERNS
        for each_match in each_pattern.finditer(paragraph_text)
    )
    return next(
        (
            each_match.group()
            for each_match in all_matches
            if PROMISE_NEGATOR_PATTERN.search(_sentence_before(paragraph_text, each_match.start()))
            is None
        ),
        None,
    )


def lines_outside_code_fences(brief_text: str) -> list[str]:
    """Return each line of the text that sits outside a code fence; the fence lines themselves are left out."""
    all_outside_lines: list[str] = []
    is_inside_fence = False
    for each_line in brief_text.splitlines():
        if CODE_FENCE_LINE_PATTERN.match(each_line):
            is_inside_fence = not is_inside_fence
            continue
        if not is_inside_fence:
            all_outside_lines.append(each_line)
    return all_outside_lines


def is_item_line(line: str, next_line: str) -> bool:
    """Return True for a bullet, a numbered line, or a table body row; a table header or separator row is no item."""
    if LIST_ITEM_LINE_PATTERN.match(line):
        return True
    return bool(
        TABLE_ROW_LINE_PATTERN.match(line)
        and not TABLE_SEPARATOR_LINE_PATTERN.match(line)
        and not TABLE_SEPARATOR_LINE_PATTERN.match(next_line)
    )


def _html_block_closer_for(opener: re.Match[str]) -> re.Pattern[str]:
    return ALL_HTML_BLOCK_CLOSER_PATTERNS[opener.lastgroup or ""]


def _is_run_line(line: str, next_line: str) -> bool:
    if QUOTED_REPLY_LINE_PATTERN.match(line):
        return False
    return is_item_line(line, next_line) or bool(
        TABLE_ROW_LINE_PATTERN.match(line) or TABLE_SEPARATOR_LINE_PATTERN.match(line)
    )


def _is_run_continuation(line: str) -> bool:
    return not line.strip() or line.startswith(ALL_INDENTED_LINE_PREFIXES)


def _line_after(all_lines: list[str], line_index: int) -> str:
    return all_lines[line_index + 1] if line_index + 1 < len(all_lines) else ""


def _is_item_at(all_lines: list[str], line_index: int) -> bool:
    line = all_lines[line_index]
    next_line = _line_after(all_lines, line_index)
    return _is_run_line(line, next_line) and is_item_line(line, next_line)


def _continues_run_at(all_lines: list[str], line_index: int) -> bool:
    line = all_lines[line_index]
    return _is_run_line(line, _line_after(all_lines, line_index)) or _is_run_continuation(line)


def _item_run_at(all_lines: list[str], run_start: int) -> tuple[int, int]:
    item_count = 0
    line_index = run_start
    while line_index < len(all_lines) and _continues_run_at(all_lines, line_index):
        item_count += _is_item_at(all_lines, line_index)
        line_index += 1
    return line_index, item_count


def _lead_above(all_lines: list[str], run_start: int) -> str:
    return next(
        (each_line.strip() for each_line in reversed(all_lines[:run_start]) if each_line.strip()),
        "",
    )


def _reply_lines(reply_text: str) -> list[str]:
    line_feed_text = reply_text.replace(CARRIAGE_RETURN_LINE_BREAK, LINE_BREAK)
    return lines_outside_code_fences(
        blocks_masked(line_feed_text, HTML_BLOCK_OPENER_PATTERN, _html_block_closer_for)
    )


def _governs(lead: str, open_match: re.Match[str], completion_match: re.Match[str]) -> bool:
    if completion_match.group(COMPLETION_NEGATOR_GROUP) is not None:
        return False
    if completion_match.start() < open_match.end() and open_match.start() < completion_match.end():
        return False
    gap_start = min(open_match.end(), completion_match.end())
    gap_end = max(open_match.start(), completion_match.start())
    return GOVERNANCE_BREAK_PATTERN.search(lead, gap_start, gap_end) is None


def _ends_in_done_word(lead: str, all_completion_matches: list[re.Match[str]]) -> bool:
    if not all_completion_matches:
        return False
    last_completion_match = all_completion_matches[-1]
    if last_completion_match.group(COMPLETION_NEGATOR_GROUP) is not None:
        return False
    return DONE_LEAD_TAIL_PATTERN.fullmatch(lead, last_completion_match.end()) is not None


def _is_open_item_lead(lead: str) -> bool:
    unquoted_lead = LEAD_QUOTED_TEXT_PATTERN.sub(REMOVED_PROMPT_TEXT, lead)
    if LEAD_NEGATOR_PATTERN.search(unquoted_lead) is not None:
        return False
    all_completion_matches = list(COMPLETION_WORD_PATTERN.finditer(unquoted_lead))
    if _ends_in_done_word(unquoted_lead, all_completion_matches):
        return False
    return any(
        not any(
            _governs(unquoted_lead, each_open_match, each_completion_match)
            for each_completion_match in all_completion_matches
        )
        for each_open_match in OPEN_ITEM_LEAD_PATTERN.finditer(unquoted_lead)
    )


def _next_filled_line_index(all_lines: list[str], line_index: int) -> int | None:
    return next(
        (each_next for each_next in range(line_index + 1, len(all_lines)) if all_lines[each_next].strip()),
        None,
    )


def item_count_under(reply_text: str, lead: str) -> int:
    """Return how many items the run under the lead line holds, or every item line in the reply when no run follows it.

    ::

        "Open calls:" over 3 bullets, then 2 more bullets elsewhere   -> 3
        a lead the reply holds on no line above a run                  -> 5

    The lead matches the first line that holds its first line of text.
    Fences, HTML blocks, and quoted lines are left out, as in ``open_item_list``.
    """
    all_lines = _reply_lines(reply_text)
    all_lead_lines = lead.strip().splitlines()
    lead_line = all_lead_lines[0].strip() if all_lead_lines else ""
    for each_index, each_line in enumerate(all_lines):
        if not lead_line or lead_line not in each_line:
            continue
        run_start = _next_filled_line_index(all_lines, each_index)
        if run_start is not None and _is_run_line(all_lines[run_start], _line_after(all_lines, run_start)):
            return _item_run_at(all_lines, run_start)[1]
        break
    return sum(_is_item_at(all_lines, each_index) for each_index in range(len(all_lines)))


def open_item_list(reply_text: str, prompt_text: str) -> OpenItemList | None:
    """Return the first run of 3 or more open items under an open-item lead in the closing reply, or None.

    ::

        "What I deferred:" over 5 numbered lines     -> OpenItemList("What I deferred:", 5)
        "Open items:" over a table with 3 body rows  -> OpenItemList("Open items:", 3)
        "Changed files:" over 5 bullets              -> None
        "Nothing deferred." over 3 bullets           -> None
        the list, after the prompt "list the deferred items as bullets" -> None

    Args:
        reply_text: The closing reply the turn ends with.
        prompt_text: The prompt that started the turn.

    Returns:
        The lead and the item count, or None when no run qualifies or the prompt asked for a list.
    """
    if prompt_asks_for_list(prompt_text):
        return None
    all_lines = _reply_lines(reply_text)
    line_index = 0
    while line_index < len(all_lines):
        if not _is_run_line(all_lines[line_index], _line_after(all_lines, line_index)):
            line_index += 1
            continue
        run_end, item_count = _item_run_at(all_lines, line_index)
        lead = _lead_above(all_lines, line_index)
        if item_count >= OPEN_ITEM_LIST_MINIMUM and _is_open_item_lead(lead):
            return OpenItemList(lead, item_count)
        line_index = run_end
    return None
