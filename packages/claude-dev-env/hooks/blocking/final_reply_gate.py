#!/usr/bin/env python3
"""Stop hook that checks the closing chat reply for a path the terminal garbles.

This gate checks the reply the session ends its turn with, which reaches the
user with no tool call. It flags a path outside code whose backslash the
terminal drops, such as ``D:\\Reports\\.claude``. The user has already read
the reply when a Stop hook runs, so the gate holds no turn: it saves each
finding as a note for the next prompt, prints nothing and exits 0. Each fault
the reply has gets its own note.

It also notes a reply whose last paragraph ends with a question mark, or says a question still stands, when the
turn sent no AskUserQuestion, hearthbot decision card, or Codex
request_user_input call. A Claude Code stop the stop judge reads leaves that
question to the judge, so one Stop hook speaks on it. Fences, HTML blocks, quoted paragraphs, and code spans
are left out first, and the check is skipped when the transcript cannot be read::

    flag: My question still stands. Keep it merged, or revert it?   (no question tool this turn)
    flag: My question on the revert still stands.                   (no question tool this turn)
    ok:   the same reply after an AskUserQuestion call in this turn
    ok:   > Keep it or revert it?                                     (a quote)
    ok:   Both branches are rebuilt.

It also keeps each fact on the screen once. The user has already read the
reply when this hook runs, so these two findings leave a note for the next
prompt through ``reply_findings`` too. When the turn
sent a desktop ``wrap_up`` recap or ask, a reply clause that restates one of
its clauses gets a note. A reply with more than 80 words outside fences gets a
note unless the user's last typed message asked for detail or an explanation.
Subagent replies and an unreadable transcript get none::

    recap: PR 12774 is open, the body copy is deleted, checks are not watched
    flag:  I deleted the body copy.
    ok:    [PR 12774](https://github.com/o/r/pull/12774)

In a session that another session started, a turn that ends on a question, in
the reply or in the ``wrap_up`` ask, carries on once with the note from
``started_session``. The next stop of that turn always ends it::

    started session, "Keep it, or revert it?", stop_hook_active false -> the note, and the turn carries on
    the same stop with stop_hook_active true                          -> the turn ends
    a reply that holds "Question for the starting session:"           -> the turn ends
"""

from __future__ import annotations

import bisect
import functools
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)

from open_tasks_transcript import TranscriptReplay, replayed_transcript
from reply_findings import ReplyFinding, record_checked_reply
from started_session import question_route_note
from hooks_constants.started_session_constants import LAST_MESSAGE_MARKER
from text_art_detector import text_art_line
from stop_judge_readiness import judge_owns_closing_question
from hooks_constants.hook_block_logger import log_hook_block
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.closing_question_round_gate_constants import SUBAGENT_ID_KEY
from hooks_constants.reply_findings_constants import CLOSING_REPLY_LENGTH_RULE, RECAP_REPEAT_RULE
from hooks_constants.text_art_gate_constants import CLOSING_REPLY_NOTE
from hooks_constants.final_reply_gate_constants import (
    ALL_CLAUSE_STOP_WORDS,
    ALL_WORD_SUFFIXES,
    ALLOW_EXIT_CODE,
    CLAUSE_BOUNDARY_PATTERN,
    CLAUSE_WORD_PATTERN,
    FINAL_SILENT_LETTER,
    CLOSING_REPLY_WORD_CAP,
    DETAIL_REQUEST_PATTERN,
    LINK_TARGET_PATTERN,
    LONG_CLOSING_REPLY_NOTE,
    MASKED_CODE_WORD,
    MINIMUM_SHARED_CLAUSE_WORDS,
    MINIMUM_STEM_LENGTH,
    PROSE_WORD_PATTERN,
    REPEATED_CLAUSE_COVERAGE,
    REPEATED_RECAP_NOTE,
    ALL_STEM_ES_ENDINGS,
    BACKSLASH,
    BACKSLASHES_PER_LITERAL,
    BACKTICK_RUN_PATTERN,
    BLOCK_BOUNDARY_PATTERN,
    CARRIAGE_RETURN_LINE_BREAK,
    ESCAPED_PUNCTUATION_PATTERN,
    FENCE_CLOSER_PREFIX,
    FENCE_CLOSER_SUFFIX,
    FENCE_OPENER_PATTERN,
    HARD_BREAK_PATTERN,
    HEADING_AS_OWN_BLOCK,
    HEADING_LINE_PATTERN,
    HOOK_EVENT_NAME,
    ALL_HTML_BLOCK_CLOSER_PATTERNS,
    HTML_BLOCK_OPENER_PATTERN,
    LAST_ASSISTANT_MESSAGE_KEY,
    LINE_BREAK,
    MASKED_BLOCK_TEXT,
    MASKED_CODE_TEXT,
    NON_SPACE_TOKEN_PATTERN,
    PARAGRAPH_SEPARATOR,
    QUESTION_MARK,
    QUOTE_MARKER,
    QUOTE_MARKER_PATTERN,
    QUOTED_LINE_PATTERN,
    REWRITE_INSTRUCTION,
    STANDING_QUESTION_PATTERN,
    STOP_HOOK_ACTIVE_KEY,
    TRAILING_MARKUP_CHARACTERS,
    TRANSCRIPT_PATH_KEY,
    UNBRIEFED_QUESTION_MESSAGE,
    WINDOWS_PATH_MESSAGE,
)


def _unescaped_start(paragraph_text: str, run_start: int) -> int:
    backslash_start = run_start
    while backslash_start > 0 and paragraph_text[backslash_start - 1] == BACKSLASH:
        backslash_start -= 1
    return run_start + (run_start - backslash_start) % BACKSLASHES_PER_LITERAL


def code_spans_masked(paragraph_text: str, masked_code_text: str = MASKED_CODE_TEXT) -> str:
    """Return the paragraph with one space, or the given text, where each code span sat.

    A backtick run opens a span unless an odd run of backslashes escapes its
    first backtick. The span closes at the next run of the same length::

        >>> code_spans_masked("see `a\\\\.b` and \\\\`x")
        'see   and \\\\`x'
    """
    all_runs = [each_run.span() for each_run in BACKTICK_RUN_PATTERN.finditer(paragraph_text)]
    all_run_indexes_by_length: dict[int, list[int]] = {}
    for each_index, (each_run_start, each_run_end) in enumerate(all_runs):
        all_run_indexes_by_length.setdefault(each_run_end - each_run_start, []).append(each_index)
    all_masked_pieces: list[str] = []
    copied_up_to = 0
    run_index = 0
    while run_index < len(all_runs):
        run_start, run_end = all_runs[run_index]
        opener_start = _unescaped_start(paragraph_text, run_start)
        same_length_indexes = all_run_indexes_by_length.get(run_end - opener_start, [])
        closer_position = bisect.bisect_right(same_length_indexes, run_index)
        if opener_start == run_end or closer_position == len(same_length_indexes):
            run_index += 1
            continue
        closer_index = same_length_indexes[closer_position]
        all_masked_pieces.extend((paragraph_text[copied_up_to:opener_start], masked_code_text))
        copied_up_to = all_runs[closer_index][1]
        run_index = closer_index + 1
    all_masked_pieces.append(paragraph_text[copied_up_to:])
    return "".join(all_masked_pieces)


@functools.cache
def _fence_closer_pattern(fence_text: str) -> re.Pattern[str]:
    return re.compile(
        FENCE_CLOSER_PREFIX + re.escape(fence_text) + re.escape(fence_text[0]) + FENCE_CLOSER_SUFFIX,
        re.MULTILINE,
    )


def _fence_closer_for(opener: re.Match[str]) -> re.Pattern[str]:
    return _fence_closer_pattern(opener.group(1) or opener.group(2))


def _html_block_closer_for(opener: re.Match[str]) -> re.Pattern[str]:
    return ALL_HTML_BLOCK_CLOSER_PATTERNS[opener.lastgroup or ""]


def blocks_masked(
    text: str,
    opener_pattern: re.Pattern[str],
    closer_for: Callable[[re.Match[str]], re.Pattern[str]],
) -> str:
    """Return the text with a blank line where each closed block sat.

    A block runs from an opener to the first closer after it. An opener with
    no closer stays in the text, and a closer search that found nothing is
    not run again, so the scan stays linear::

        >>> blocks_masked("a\\n<!--\\nb\\n-->\\nc", HTML_BLOCK_OPENER_PATTERN, _html_block_closer_for)
        'a\\n\\n\\n\\nc'
    """
    all_masked_pieces: list[str] = []
    all_closer_misses: dict[re.Pattern[str], int] = {}
    copied_up_to = 0
    search_from = 0
    while (opener := opener_pattern.search(text, search_from)) is not None:
        closer_pattern = closer_for(opener)
        is_closer_possible = opener.end() < all_closer_misses.get(closer_pattern, len(text) + 1)
        closer = closer_pattern.search(text, opener.end()) if is_closer_possible else None
        if closer is None:
            all_closer_misses.setdefault(closer_pattern, opener.end())
            search_from = max(opener.end(), opener.start() + 1)
            continue
        all_masked_pieces.extend((text[copied_up_to : opener.start()], MASKED_BLOCK_TEXT))
        copied_up_to = search_from = closer.end()
    all_masked_pieces.append(text[copied_up_to:])
    return "".join(all_masked_pieces)


def quotes_unwrapped(text: str) -> str:
    """Return the text with each quote marker removed.

    Lines of one quote form one paragraph, so their markers go. A line that
    goes deeper into a quote starts a new paragraph, and an unmarked line
    continues the quote above it::

        >>> quotes_unwrapped("> a\\n>> b\\nc")
        '\\na\\n\\nb\\nc'
    """
    all_lines: list[str] = []
    previous_depth = 0
    for each_line in text.split(LINE_BREAK):
        marker = QUOTE_MARKER_PATTERN.match(each_line)
        marker_text = marker.group() if marker else ""
        depth = marker_text.count(QUOTE_MARKER)
        if depth > previous_depth:
            all_lines.append("")
        content_text = each_line[len(marker_text) :]
        if depth or not content_text.strip():
            previous_depth = depth
        all_lines.append(content_text)
    return LINE_BREAK.join(all_lines)


def windows_path_violation(reply_text: str) -> str | None:
    """Return the block reason for a path the terminal renders wrong, or None.

    The terminal reads a backslash before punctuation as a markdown escape
    and drops it. A path outside a code span loses that backslash::

        flag: The report is at D:\\Reports\\.claude\\report.html now.
              (the terminal shows D:\\Reports.claude\\report.html)
        flag: Open D:\\Shared Files\\.claude\\x.html now.
        ok:   The report is at `D:\\Reports\\.claude\\report.html` now.
        ok:   The report is at D:\\Reports\\report.html now.
    """
    line_feed_text = reply_text.replace(CARRIAGE_RETURN_LINE_BREAK, LINE_BREAK)
    unfenced_text = blocks_masked(line_feed_text, FENCE_OPENER_PATTERN, _fence_closer_for)
    unfenced_text = blocks_masked(unfenced_text, HTML_BLOCK_OPENER_PATTERN, _html_block_closer_for)
    unfenced_text = quotes_unwrapped(unfenced_text)
    unfenced_text = HEADING_LINE_PATTERN.sub(HEADING_AS_OWN_BLOCK, unfenced_text)
    prose_text = PARAGRAPH_SEPARATOR.join(
        code_spans_masked(each_paragraph)
        for each_paragraph in BLOCK_BOUNDARY_PATTERN.split(unfenced_text)
    )
    for each_token_match in NON_SPACE_TOKEN_PATTERN.finditer(prose_text):
        token_text = each_token_match.group()
        is_line_end = prose_text.startswith(LINE_BREAK, each_token_match.end())
        is_hard_break = is_line_end and HARD_BREAK_PATTERN.search(token_text) is not None
        if is_hard_break or ESCAPED_PUNCTUATION_PATTERN.search(token_text) is not None:
            return WINDOWS_PATH_MESSAGE.format(path=token_text)
    return None


def prose_paragraphs(reply_text: str) -> list[str]:
    """Return each prose paragraph, with fences, HTML blocks, quoted paragraphs, and code spans left out."""
    return prose_paragraphs_with_code_as(reply_text, MASKED_CODE_TEXT)


def prose_paragraphs_with_code_as(reply_text: str, masked_code_text: str) -> list[str]:
    """Return each prose paragraph, with the given text where each code span sat.

    Fences, HTML blocks, and quoted paragraphs are left out.
    """
    line_feed_text = reply_text.replace(CARRIAGE_RETURN_LINE_BREAK, LINE_BREAK)
    unfenced_text = blocks_masked(line_feed_text, FENCE_OPENER_PATTERN, _fence_closer_for)
    unfenced_text = blocks_masked(unfenced_text, HTML_BLOCK_OPENER_PATTERN, _html_block_closer_for)
    unquoted_text = QUOTED_LINE_PATTERN.sub("", unfenced_text)
    return [
        code_spans_masked(each_paragraph, masked_code_text).strip()
        for each_paragraph in BLOCK_BOUNDARY_PATTERN.split(unquoted_text)
        if each_paragraph.strip()
    ]


def closing_paragraph(reply_text: str) -> str:
    """Return the last prose paragraph, with fences, HTML blocks, quoted paragraphs, and code spans left out."""
    all_prose_paragraphs = prose_paragraphs(reply_text)
    return all_prose_paragraphs[-1] if all_prose_paragraphs else ""


def ends_on_question(reply_text: str) -> bool:
    """Return True when the closing paragraph ends with a question mark or says a question still stands."""
    paragraph_text = closing_paragraph(reply_text)
    return (
        paragraph_text.rstrip(TRAILING_MARKUP_CHARACTERS).endswith(QUESTION_MARK)
        or STANDING_QUESTION_PATTERN.search(paragraph_text) is not None
    )


def unbriefed_question_violation(reply_text: str, transcript_path: object, replay: TranscriptReplay) -> str | None:
    """Return the block reason for a closing question no question tool sent this turn, or None."""
    if not isinstance(transcript_path, str) or not Path(transcript_path).is_file():
        return None
    if not ends_on_question(reply_text):
        return None
    if replay.has_turn_question_tool:
        return None
    return UNBRIEFED_QUESTION_MESSAGE


def final_reply_violation(reply_text: str, transcript_path: object) -> str | None:
    """Return the block reason for the closing reply, or None when it passes."""
    return windows_path_violation(reply_text)


def _unfenced_text(reply_text: str) -> str:
    line_feed_text = reply_text.replace(CARRIAGE_RETURN_LINE_BREAK, LINE_BREAK)
    return blocks_masked(line_feed_text, FENCE_OPENER_PATTERN, _fence_closer_for)


def _prose_word_count(reply_text: str) -> int:
    """Return the number of spaced words outside fences, in any script, with each code span as one word."""
    prose_text = code_spans_masked(_unfenced_text(reply_text), MASKED_CODE_WORD)
    return sum(1 for each_token in prose_text.split() if PROSE_WORD_PATTERN.search(each_token))


def _suffix_stripped(word_text: str) -> str:
    for each_suffix in ALL_WORD_SUFFIXES:
        stem_text = word_text[: -len(each_suffix)]
        if not word_text.endswith(each_suffix) or len(stem_text) < MINIMUM_STEM_LENGTH:
            continue
        if each_suffix == "es" and not stem_text.endswith(ALL_STEM_ES_ENDINGS):
            continue
        if each_suffix == "s" and stem_text.endswith("s"):
            continue
        return stem_text
    return word_text


def _word_stem(word_text: str) -> str:
    stem_text = _suffix_stripped(word_text)
    if stem_text.endswith(FINAL_SILENT_LETTER) and len(stem_text) > MINIMUM_STEM_LENGTH:
        return stem_text[:-1]
    return stem_text


def _clause_word_sets(text: str) -> list[tuple[str, frozenset[str]]]:
    linkless_text = LINK_TARGET_PATTERN.sub(" ", text)
    all_clauses: list[tuple[str, frozenset[str]]] = []
    for each_clause in CLAUSE_BOUNDARY_PATTERN.split(linkless_text):
        all_words = frozenset(
            _word_stem(each_word)
            for each_word in CLAUSE_WORD_PATTERN.findall(each_clause.lower())
            if each_word not in ALL_CLAUSE_STOP_WORDS
        )
        if len(all_words) >= MINIMUM_SHARED_CLAUSE_WORDS:
            all_clauses.append((each_clause.strip(), all_words))
    return all_clauses


def repeated_recap_clause(reply_text: str, all_recap_texts: list[str]) -> str | None:
    """Return the first reply clause that restates a recap or ask clause, or None.

    A clause restates another when they share at least three content words,
    and the shared words cover most of the shorter clause::

        recap: PR 12774 is open, the body copy is deleted, checks are not watched
        flag:  I deleted the body copy.
        ok:    [PR 12774](https://github.com/o/r/pull/12774)
    """
    all_recap_clauses = [
        each_words for each_text in all_recap_texts for _, each_words in _clause_word_sets(each_text)
    ]
    for each_clause, each_words in _clause_word_sets(_unfenced_text(reply_text)):
        if any(_restates(each_words, each_recap_words) for each_recap_words in all_recap_clauses):
            return each_clause
    return None


def _restates(all_reply_words: frozenset[str], all_recap_words: frozenset[str]) -> bool:
    shared_count = len(all_reply_words & all_recap_words)
    shorter_count = min(len(all_reply_words), len(all_recap_words))
    return shared_count >= max(MINIMUM_SHARED_CLAUSE_WORDS, REPEATED_CLAUSE_COVERAGE * shorter_count)


def closing_reply_budget_finding(
    all_hook_fields: dict[str, object], reply_text: str, replay: TranscriptReplay
) -> ReplyFinding | None:
    """Return the note for a closing reply that repeats the turn's recap or runs past the word cap.

    A subagent reply and an unreadable transcript get none. A reply to a typed
    request for detail or an explanation may run past the cap.
    """
    transcript_path = all_hook_fields.get(TRANSCRIPT_PATH_KEY)
    if all_hook_fields.get(SUBAGENT_ID_KEY) or not isinstance(transcript_path, str) or not Path(transcript_path).is_file():
        return None
    repeated_clause = repeated_recap_clause(reply_text, replay.turn_recap_texts)
    if repeated_clause is not None:
        return ReplyFinding(RECAP_REPEAT_RULE, repeated_clause, REPEATED_RECAP_NOTE.format(clause=repeated_clause))
    word_count = _prose_word_count(reply_text)
    if word_count <= CLOSING_REPLY_WORD_CAP or DETAIL_REQUEST_PATTERN.search(replay.last_typed_text):
        return None
    return ReplyFinding(
        CLOSING_REPLY_LENGTH_RULE,
        str(word_count),
        LONG_CLOSING_REPLY_NOTE.format(word_count=word_count, word_cap=CLOSING_REPLY_WORD_CAP),
    )


def started_session_note(
    all_hook_fields: dict[str, object], reply_text: str, replay: TranscriptReplay
) -> str | None:
    """Return the note for a started session's turn that ends on a question, or None."""
    if all_hook_fields.get(STOP_HOOK_ACTIVE_KEY) or LAST_MESSAGE_MARKER in reply_text:
        return None
    if not any(ends_on_question(each_text) for each_text in (reply_text, *replay.turn_recap_texts)):
        return None
    return question_route_note(all_hook_fields)


def main() -> int:
    hook_input = read_hook_input_dictionary_from_stdin()
    if hook_input is None:
        return ALLOW_EXIT_CODE
    reply_text = hook_input.get(LAST_ASSISTANT_MESSAGE_KEY)
    if not isinstance(reply_text, str):
        return ALLOW_EXIT_CODE
    transcript_path = hook_input.get(TRANSCRIPT_PATH_KEY)
    replay = replayed_transcript(transcript_path)
    route_note = started_session_note(hook_input, reply_text, replay)
    if route_note is not None:
        stop_output = {"hookEventName": HOOK_EVENT_NAME, "additionalContext": route_note}
        sys.stdout.write(json.dumps({"hookSpecificOutput": stop_output, "suppressOutput": True}))
        return ALLOW_EXIT_CODE
    gate_rule = Path(__file__).stem
    all_block_reasons: list[str] = []
    path_violation = final_reply_violation(reply_text, transcript_path)
    if path_violation is not None:
        all_block_reasons.append(path_violation + REWRITE_INSTRUCTION)
    if not judge_owns_closing_question(hook_input, replay):
        question_violation = unbriefed_question_violation(reply_text, transcript_path, replay)
        if question_violation is not None:
            all_block_reasons.append(question_violation)
    for each_reason in all_block_reasons:
        log_hook_block(Path(__file__).name, HOOK_EVENT_NAME, each_reason, offending_input_preview=reply_text)
    all_findings = [ReplyFinding(gate_rule, "", each_reason) for each_reason in all_block_reasons]
    art_line = text_art_line(reply_text, transcript_path)
    if art_line is not None:
        log_hook_block(Path(__file__).name, HOOK_EVENT_NAME, CLOSING_REPLY_NOTE, offending_input_preview=art_line)
        all_findings.append(ReplyFinding(gate_rule, "", CLOSING_REPLY_NOTE))
    budget_finding = closing_reply_budget_finding(hook_input, reply_text, replay)
    if budget_finding is not None:
        all_findings.append(budget_finding)
    record_checked_reply(hook_input, [gate_rule, CLOSING_REPLY_LENGTH_RULE, RECAP_REPEAT_RULE], all_findings)
    return ALLOW_EXIT_CODE

if __name__ == "__main__":
    sys.exit(main())
