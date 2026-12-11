#!/usr/bin/env python3
"""Check closing reply prose, workspace HTML links, and terminal formatting.

This gate checks the reply the session ends its turn with, which reaches the
user with no tool call. It flags a path outside code whose backslash the
terminal drops, such as ``D:\\Reports\\.claude``. A block exits with
code 2 and sends the reason back so the model rewrites the reply. Claude Code
ends the turn after eight blocks in a row.

It also blocks a reply whose last paragraph ends with a question mark, or says a question still stands, when the
turn sent no AskUserQuestion, hearthbot decision card, or Codex
request_user_input call. Fences, HTML blocks, quoted paragraphs, and code spans
are left out first, and the check is skipped when the transcript cannot be read::

    flag: My question still stands. Keep it merged, or revert it?   (no question tool this turn)
    flag: My question on the revert still stands.                   (no question tool this turn)
    ok:   the same reply after an AskUserQuestion call in this turn
    ok:   > Keep it or revert it?                                     (a quote)
    ok:   Both branches are rebuilt.
"""

from __future__ import annotations

import bisect
import functools
import re
import sys
from collections.abc import Callable
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)
scripts_directory = str(Path(hooks_root_directory).parent / "scripts")
if scripts_directory not in sys.path:
    sys.path.insert(0, scripts_directory)

from open_tasks_transcript import replayed_transcript
from reply_report_check import report_violation
from reply_prose_check import reply_prose_findings
from hooks_constants.hook_block_logger import log_hook_block
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.stop_hook_hold import hold_stop
from hooks_constants.final_reply_gate_constants import (
    ALLOW_EXIT_CODE,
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


def unbriefed_question_violation(reply_text: str, transcript_path: object) -> str | None:
    """Return the block reason for a closing question no question tool sent this turn, or None."""
    if not isinstance(transcript_path, str) or not Path(transcript_path).is_file():
        return None
    if not ends_on_question(reply_text):
        return None
    if replayed_transcript(transcript_path).has_turn_question_tool:
        return None
    return UNBRIEFED_QUESTION_MESSAGE


def final_reply_violation(reply_text: str, transcript_path: object) -> str | None:
    """Return the block reason for the closing reply, or None when it passes."""
    path_violation = windows_path_violation(reply_text)
    if path_violation is not None:
        return path_violation
    findings = reply_prose_findings(reply_text)
    if findings:
        return "The reply prose check found these locations:\n" + "\n".join(findings)
    return None


def main() -> int:
    hook_input = read_hook_input_dictionary_from_stdin()
    if hook_input is None:
        return ALLOW_EXIT_CODE
    reply_text = hook_input.get(LAST_ASSISTANT_MESSAGE_KEY)
    if not isinstance(reply_text, str):
        return ALLOW_EXIT_CODE
    transcript_path = hook_input.get(TRANSCRIPT_PATH_KEY)
    violation = final_reply_violation(reply_text, transcript_path)
    if violation is not None:
        block_reason = violation + REWRITE_INSTRUCTION
    else:
        cwd = hook_input.get("cwd")
        workspace = Path(cwd).resolve() if isinstance(cwd, str) and cwd else Path.cwd()
        unfenced = blocks_masked(reply_text, FENCE_OPENER_PATTERN, _fence_closer_for)
        unquoted = QUOTED_LINE_PATTERN.sub("", unfenced)
        block_reason = report_violation(code_spans_masked(unquoted), workspace, reply_prose_findings)
        if block_reason is not None:
            block_reason += " Fix the report and render it again, or state which check blocked delivery."
        else:
            block_reason = unbriefed_question_violation(reply_text, transcript_path)
    if block_reason is None:
        return ALLOW_EXIT_CODE
    log_hook_block(
        Path(__file__).name, HOOK_EVENT_NAME, block_reason, offending_input_preview=reply_text
    )
    return hold_stop(hook_input, block_reason)


if __name__ == "__main__":
    sys.exit(main())
