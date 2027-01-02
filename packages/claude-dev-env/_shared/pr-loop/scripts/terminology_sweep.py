"""Flag a prose term that names a code identifier a hair differently.

A change adds the field ``premium_request_interactions`` while the same
branch's docs call it the ``premium-request-budget`` field. One thing, two
names, and a reader who searches one never finds the other.

::

    code adds:  premium_request_interactions            the identifier
    prose adds: the premium-request-budget field         a hyphenated term
    flag: premium-request-budget  vs  premium_request_interactions  -- only the final word differs
    ok:   premium-request-interactions                   -- exact hyphen form, agrees
    ok:   premium-report-total  vs  premium_request_interactions  -- an earlier word differs, ordinary prose

The sweep reads a unified diff, collects the multi-word identifiers added on
code lines, and scans each added prose line for a hyphen or space variant that
renames only the final word of an identifier. The variant agrees on every
earlier word and differs on the last. A term that diverges in any earlier
word, or shares only one leading word, is ordinary prose. It also spares
English compound tails, singular/plural forms, stopword windows, and words
that are themselves tokens of another introduced identifier.
"""

import argparse
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from pr_loop_shared_constants.terminology_sweep_constants import (
    ALL_COMMON_ENGLISH_COMPOUND_TAIL_WORDS,
    ALL_DIFF_FILE_PATH_STRIP_PREFIXES,
    ALL_GIT_DIFF_CACHED_UNIFIED_ZERO_COMMAND,
    ALL_GIT_DIFF_UNIFIED_ZERO_COMMAND,
    ALL_GIT_GREP_BASE_TREE_BATCH_COMMAND_PREFIX,
    ALL_GIT_GREP_BASE_TREE_COMMAND_PREFIX,
    ALL_PROSE_STOPWORD_TOKENS,
    ALL_STRING_ESCAPE_SEQUENCES,
    ALL_SWEEP_CODE_FILE_EXTENSIONS,
    ALL_TEST_FILE_NAME_INFIX_MARKERS,
    CAMEL_CASE_IDENTIFIER_PATTERN,
    CAMEL_CASE_WORD_PATTERN,
    DIFF_ADDED_LINE_PREFIX,
    DIFF_FILE_ARGUMENT_HELP,
    DIFF_FILE_HEADER_PREFIX,
    DIFF_HUNK_HEADER_PATTERN,
    DIFF_NEW_FILE_HEADER_PREFIX,
    DIFF_OLD_FILE_HEADER_PREFIX,
    DIFF_REMOVED_LINE_PREFIX,
    GIT_BASE_TREE_REVISION,
    GIT_DECODE_ERRORS,
    GIT_DIFF_OPERATION,
    GIT_DIFF_SUBPROCESS_TIMEOUT_SECONDS,
    GIT_FAILURE_WITHOUT_DETAILS,
    GIT_GREP_OPERATION_TEMPLATE,
    GIT_NO_MATCH_EXIT_CODE,
    GIT_OPERATION_FAILURE_TEMPLATE,
    GIT_TEXT_ENCODING,
    HYPHENATED_PROSE_TOKEN_PATTERN,
    IDENTIFIER_TOKEN_SEPARATOR,
    INLINE_CODE_SPAN_PATTERN,
    JAVASCRIPT_LINE_COMMENT_MARKER,
    JSDOC_CONTINUATION_MARKER,
    MARKDOWN_FILE_EXTENSION,
    MARKDOWN_LINK_TARGET_PATTERN,
    MINIMUM_IDENTIFIER_TOKEN_COUNT,
    PROSE_WINDOW_WORD_SEPARATOR,
    PROSE_WORD_PATTERN,
    PYTHON_COMMENT_MARKER,
    SENTENCE_BOUNDARY_PATTERN,
    SNAKE_CASE_IDENTIFIER_PATTERN,
    STRING_LITERAL_CONTENT_PATTERN,
    TERMINOLOGY_FINDING_TEMPLATE,
    TERMINOLOGY_SWEEP_DESCRIPTION,
    TEST_DIRECTORY_PATH_SEGMENT,
    TEST_FILE_PREFIX,
    TEST_FILE_SUFFIX,
)
from subprocess_window_access import hidden_window_creation_flags

IdentifierTuple = tuple[str, ...]


def _strip_diff_path_prefix(raw_path: str) -> str:
    """Return the diff path with a leading ``a/`` or ``b/`` marker removed."""
    stripped_path = raw_path.strip()
    for each_prefix in ALL_DIFF_FILE_PATH_STRIP_PREFIXES:
        if stripped_path.startswith(each_prefix):
            return stripped_path[len(each_prefix) :]
    return stripped_path


def _parse_added_lines(diff_text: str) -> list[tuple[str, int, str]]:
    """Return each added line of a unified diff as ``(path, line_number, text)``.

    Args:
        diff_text: The unified-diff text to scan.

    Returns:
        One ``(file_path, line_number, added_text)`` triple per added line, with
        the 1-indexed line number the added line occupies in the new file.
    """
    all_added_lines: list[tuple[str, int, str]] = []
    current_file_path = ""
    next_line_number = 0
    for each_line in diff_text.split("\n"):
        if each_line.startswith(DIFF_FILE_HEADER_PREFIX):
            current_file_path = _strip_diff_path_prefix(
                each_line[len(DIFF_FILE_HEADER_PREFIX) :]
            )
            continue
        hunk_match = DIFF_HUNK_HEADER_PATTERN.match(each_line)
        if hunk_match is not None:
            next_line_number = int(hunk_match.group(1))
            continue
        if each_line.startswith(DIFF_ADDED_LINE_PREFIX):
            all_added_lines.append((current_file_path, next_line_number, each_line[1:]))
            next_line_number += 1
            continue
        if each_line.startswith(
            (DIFF_NEW_FILE_HEADER_PREFIX, DIFF_OLD_FILE_HEADER_PREFIX)
        ):
            continue
        if each_line.startswith(DIFF_REMOVED_LINE_PREFIX):
            continue
        next_line_number += 1
    return all_added_lines


def _file_extension(file_path: str) -> str:
    """Return the lowercase extension of a diff path, or the empty string."""
    return Path(file_path).suffix.lower()


def _identifier_token_tuple(identifier: str) -> IdentifierTuple:
    """Return the lowercase word tokens of a snake_case or camelCase identifier."""
    if "_" in identifier:
        return tuple(
            each_segment.lower()
            for each_segment in identifier.split("_")
            if each_segment
        )
    return tuple(
        each_piece.lower() for each_piece in CAMEL_CASE_WORD_PATTERN.findall(identifier)
    )


def _identifier_tuples_in_text(code_text: str) -> list[IdentifierTuple]:
    """Return every multi-word identifier tuple appearing in one code line."""
    all_identifier_names = SNAKE_CASE_IDENTIFIER_PATTERN.findall(code_text)
    all_identifier_names += CAMEL_CASE_IDENTIFIER_PATTERN.findall(code_text)
    all_tuples: list[IdentifierTuple] = []
    for each_name in all_identifier_names:
        token_tuple = _identifier_token_tuple(each_name)
        if len(token_tuple) >= MINIMUM_IDENTIFIER_TOKEN_COUNT:
            all_tuples.append(token_tuple)
    return all_tuples


def _collect_introduced_identifiers(
    all_added_lines: list[tuple[str, int, str]],
) -> frozenset[IdentifierTuple]:
    """Return the identifier tuples introduced on added code lines.

    A name bound only inside a test module is a fixture's own local variable,
    not a term the rest of the repository is expected to agree with, so a
    test file's identifiers are left out.

    Args:
        all_added_lines: Added-line triples from :func:`_parse_added_lines`.

    Returns:
        Every multi-word identifier tuple appearing on an added,
        non-test-module code line.
    """
    all_identifier_tuples: set[IdentifierTuple] = set()
    for each_file_path, _, each_text in all_added_lines:
        if _is_swept_non_test_code_file(each_file_path):
            all_identifier_tuples.update(_identifier_tuples_in_text(each_text))
    return frozenset(all_identifier_tuples)


def _fragments_split_at_breaks(all_fragments: list[str]) -> list[str]:
    """Split each fragment at every sentence, link, and code-span break in turn."""
    for each_break_pattern in (
        INLINE_CODE_SPAN_PATTERN,
        MARKDOWN_LINK_TARGET_PATTERN,
        SENTENCE_BOUNDARY_PATTERN,
    ):
        all_fragments = [
            each_piece
            for each_fragment in all_fragments
            for each_piece in each_break_pattern.split(each_fragment)
        ]
    return all_fragments


def _split_into_prose_fragments(raw_fragment: str) -> list[str]:
    """Split a raw prose fragment at every sentence, link, and code-span break.

    ::

        raw:  "…gates the pull request. [`link`](docs/README.md) explains it."
        split -> ["…gates the pull request", "explains it."]
        flag: a window built from the joined text -- "pull request docs"
        ok:   "pull request" and "docs" now sit in different fragments

    A sentence-ending period, a Markdown link's target, and a backticked code
    span each end whatever the reader was reading and start something new.
    Splitting there keeps a word window scoped to one sentence, clear of a
    stripped span's unrelated text on its far side.

    Args:
        raw_fragment: One prose fragment collected from an added line.

    Returns:
        The fragment's pieces with every break removed, in order, dropping
        any piece left blank.
    """
    all_fragments = _fragments_split_at_breaks([raw_fragment])
    return [
        each_fragment.strip() for each_fragment in all_fragments if each_fragment.strip()
    ]


def _prose_fragments(file_path: str, line_text: str) -> list[str]:
    """Return the prose fragments of an added line worth scanning for terms.

    A Markdown line is prose split at its sentence, link, and code-span
    breaks, since a backticked span names code verbatim and a link target is
    a path, not a word. A code line contributes its comment tail, its JSDoc
    continuation text, and the contents of its string literals, each split
    the same way. A test module contributes its comment tail and JSDoc text
    only. Its string literals hold fixture data, not prose.

    Args:
        file_path: The path the added line belongs to.
        line_text: The added line's text without its diff marker.

    Returns:
        The prose fragments to scan for near-miss terms.
    """
    extension = _file_extension(file_path)
    if extension == MARKDOWN_FILE_EXTENSION:
        return _split_into_prose_fragments(line_text)
    if extension not in ALL_SWEEP_CODE_FILE_EXTENSIONS:
        return []
    all_raw_fragments: list[str] = []
    stripped_line = line_text.strip()
    if stripped_line.startswith(JSDOC_CONTINUATION_MARKER):
        all_raw_fragments.append(stripped_line)
    all_raw_fragments.extend(_comment_fragments(line_text))
    if not _is_test_file(file_path):
        all_raw_fragments.extend(_string_literal_fragments(line_text))
    return [
        each_split_fragment
        for each_raw_fragment in all_raw_fragments
        for each_split_fragment in _split_into_prose_fragments(each_raw_fragment)
    ]


def _is_test_file(file_path: str) -> bool:
    """Return whether a diff path names a test code module.

    A test module's string literals hold fixture data: embedded diffs,
    generated source, and file trees. That is not documentation prose, so the
    sweep reads only its comments and JSDoc lines. A ``quota.test.mjs``, a
    ``layout.spec.ts``, and a ``fixtures.py`` under a tests directory are all
    test modules, so every one of these paths counts::

        tests/fixtures.py        -- under a tests/ directory
        api/test_quota.py        -- test_ prefixed stem
        api/quota_test.py        -- _test suffixed stem
        api/quota.test.mjs       -- .test. name marker
        api/layout.spec.ts       -- .spec. name marker

    A non-code path (a Markdown design doc) is prose worth scanning whatever
    its name, so it is never a test module here.

    Args:
        file_path: The diff path of the added line's file.

    Returns:
        True for a code file under a ``tests`` directory, or one whose name
        carries a ``test_`` prefix, a ``_test`` suffix, or a
        ``_test.``/``.test.``/``.spec.`` marker. False for any other path.
    """
    if _file_extension(file_path) not in ALL_SWEEP_CODE_FILE_EXTENSIONS:
        return False
    normalized_path = file_path.replace("\\", "/").lower()
    if TEST_DIRECTORY_PATH_SEGMENT in f"/{normalized_path}":
        return True
    basename = normalized_path.rsplit("/", 1)[-1]
    stem = Path(normalized_path).stem
    if stem.startswith(TEST_FILE_PREFIX) or stem.endswith(TEST_FILE_SUFFIX):
        return True
    return any(
        each_marker in basename for each_marker in ALL_TEST_FILE_NAME_INFIX_MARKERS
    )


def _is_swept_non_test_code_file(file_path: str) -> bool:
    """Return whether a diff path names a swept code file outside a test module."""
    return _file_extension(
        file_path
    ) in ALL_SWEEP_CODE_FILE_EXTENSIONS and not _is_test_file(file_path)


def _comment_fragments(line_text: str) -> list[str]:
    """Return the comment tail of a code line, or an empty list when absent."""
    all_fragments: list[str] = []
    python_marker_index = line_text.find(PYTHON_COMMENT_MARKER)
    if python_marker_index != -1:
        all_fragments.append(
            line_text[python_marker_index + len(PYTHON_COMMENT_MARKER) :]
        )
    javascript_marker_index = line_text.find(JAVASCRIPT_LINE_COMMENT_MARKER)
    if javascript_marker_index != -1:
        all_fragments.append(
            line_text[javascript_marker_index + len(JAVASCRIPT_LINE_COMMENT_MARKER) :]
        )
    return all_fragments


def _string_literal_fragments(line_text: str) -> list[str]:
    """Return the contents of every quoted string literal on a code line.

    Escape sequences inside a literal (``\\n``, ``\\t``) are replaced with
    spaces before the words are read, so an escape letter never glues onto a
    neighbouring word as a phantom prose term. A literal left with no
    whitespace after that replacement is an identifier-shaped value: a UID,
    a key, or a path. It is not prose, and contributes nothing.
    """
    all_fragments: list[str] = []
    for each_match in STRING_LITERAL_CONTENT_PATTERN.finditer(line_text):
        each_content = next(
            (
                each_group
                for each_group in each_match.groups()
                if each_group is not None
            ),
            "",
        )
        for each_escape in ALL_STRING_ESCAPE_SEQUENCES:
            each_content = each_content.replace(each_escape, " ")
        if not any(each_character.isspace() for each_character in each_content):
            continue
        all_fragments.append(each_content)
    return all_fragments


def _hyphenated_candidates(fragment: str) -> list[tuple[str, IdentifierTuple]]:
    """Return ``(display, token_tuple)`` for every hyphenated word in a fragment."""
    all_candidates: list[tuple[str, IdentifierTuple]] = []
    for each_match in HYPHENATED_PROSE_TOKEN_PATTERN.finditer(fragment):
        display = each_match.group(0)
        token_tuple = tuple(each_word.lower() for each_word in display.split("-"))
        all_candidates.append((display, token_tuple))
    return all_candidates


def _spaced_candidates(
    fragment: str,
    identifiers_by_first_token: dict[str, list[IdentifierTuple]],
) -> list[tuple[str, IdentifierTuple]]:
    """Return spaced word windows whose first word matches an identifier prefix.

    Only a window anchored at a known identifier prefix and sized to one of that
    prefix's identifiers is returned, which bounds the windows to the shapes the
    near-miss check can act on.

    Args:
        fragment: The prose fragment to scan.
        identifiers_by_first_token: Identifier tuples grouped by leading token.

    Returns:
        ``(display, token_tuple)`` pairs for each candidate window.
    """
    all_words = [
        each_word.lower() for each_word in PROSE_WORD_PATTERN.findall(fragment)
    ]
    all_candidates: list[tuple[str, IdentifierTuple]] = []
    for each_index, each_word in enumerate(all_words):
        for each_identifier in identifiers_by_first_token.get(each_word, []):
            window = tuple(all_words[each_index : each_index + len(each_identifier)])
            if len(window) == len(each_identifier):
                display = PROSE_WINDOW_WORD_SEPARATOR.join(window)
                all_candidates.append((display, window))
    return all_candidates


def _tokens_are_plural_variants(first_word: str, second_word: str) -> bool:
    """Return whether two words are singular/plural forms of one word.

    Covers the regular English plural rules: an appended ``s`` (``file`` /
    ``files``), an appended ``es`` (``box`` / ``boxes``), and the ``y`` to
    ``ies`` swap (``policy`` / ``policies``). The check is symmetric, so it
    holds whichever word is the singular form.
    """
    if first_word == second_word:
        return True
    shorter_word, longer_word = sorted((first_word, second_word), key=len)
    if longer_word in (shorter_word + "s", shorter_word + "es"):
        return True
    return shorter_word.endswith("y") and longer_word == shorter_word[:-1] + "ies"


def _tuples_match_ignoring_plural(
    first_tuple: IdentifierTuple, second_tuple: IdentifierTuple
) -> bool:
    """Return whether two equal-length tuples match token-for-token by plural."""
    return all(
        _tokens_are_plural_variants(each_first_word, each_second_word)
        for each_first_word, each_second_word in zip(first_tuple, second_tuple)
    )


def _diverges_only_in_final_token(
    candidate_tuple: IdentifierTuple, identifier_tuple: IdentifierTuple
) -> bool:
    """Return whether two equal-length tuples agree on every token but the last.

    ::

        candidate:  ("premium", "request", "budget")
        identifier: ("premium", "request", "interactions")
        flag: every earlier token agrees, so the prose renames the final word
        ok:   ("premium", "report", "total")  -- an earlier token diverges too

    A near-miss renames a single trailing word of an identifier, so every token
    before the last agrees by an exact or singular/plural match while the final
    token differs. A tuple no longer than the two-token identifier minimum
    cannot carry two agreeing leading tokens, so it never qualifies.

    Args:
        candidate_tuple: The prose term's lowercase token tuple.
        identifier_tuple: An introduced identifier's lowercase token tuple.

    Returns:
        True when both tuples run longer than the two-token identifier minimum,
        share the same length, agree by exact or singular/plural match on every
        token but the last, and differ on the final token.
    """
    if (
        len(candidate_tuple) <= MINIMUM_IDENTIFIER_TOKEN_COUNT
        or len(candidate_tuple) != len(identifier_tuple)
    ):
        return False
    if _tokens_are_plural_variants(candidate_tuple[-1], identifier_tuple[-1]):
        return False
    return all(
        _tokens_are_plural_variants(each_candidate_token, each_identifier_token)
        for each_candidate_token, each_identifier_token in zip(
            candidate_tuple[:-1], identifier_tuple[:-1]
        )
    )


def _word_is_identifier_vocabulary(
    prose_word: str, all_identifier_tokens: frozenset[str]
) -> bool:
    """Return whether a prose word is a token of any introduced identifier.

    A singular/plural form of an identifier token counts as the same word,
    so ``uids`` matches an identifier token ``uid``.

    Args:
        prose_word: The lowercase prose word to look up.
        all_identifier_tokens: Every token of every introduced identifier.

    Returns:
        True when the word, or a plural variant of it, is a known token.
    """
    if prose_word in all_identifier_tokens:
        return True
    if prose_word.endswith("y") and prose_word[:-1] + "ies" in all_identifier_tokens:
        return True
    if prose_word + "s" in all_identifier_tokens or prose_word + "es" in all_identifier_tokens:
        return True
    if prose_word.endswith("s") and prose_word[:-1] in all_identifier_tokens:
        return True
    if prose_word.endswith("es") and prose_word[:-2] in all_identifier_tokens:
        return True
    return prose_word.endswith("ies") and prose_word[:-3] + "y" in all_identifier_tokens


def _near_miss_identifier(
    candidate_tuple: IdentifierTuple,
    all_identifier_tuples: frozenset[IdentifierTuple],
    identifiers_by_first_token: dict[str, list[IdentifierTuple]],
    all_identifier_tokens: frozenset[str],
    all_known_identifier_tuples: frozenset[IdentifierTuple],
) -> IdentifierTuple | None:
    """Return an identifier the candidate near-misses, or None when it does not.

    ::

        known identifier:  cde_lint            (scripts/cde_lint.py, the tool's own name)
        introduced:        cde_lint_path        3-token, adds "path" to that name
        candidate:         "cde lint standard"  shares "cde lint", then "standard"
        candidate[:-1]:    ("cde", "lint")       == the known identifier cde_lint
        ok:   candidate[:-1] names cde_lint verbatim -- agreement, not a near-miss
        flag: "premium request budget" against premium_request_interactions
              -- "premium request" names no identifier of its own

    Args:
        candidate_tuple: The prose term's lowercase token tuple.
        all_identifier_tuples: Every introduced identifier tuple.
        identifiers_by_first_token: Identifier tuples grouped by leading token.
        all_identifier_tokens: Every token of every identifier on added code
            lines, used to spare prose built from real code vocabulary.
        all_known_identifier_tuples: Every identifier tuple the sweep knows
            about, introduced or pre-existing, plus each added file's stem,
            used to spare a candidate whose leading tokens name one of them
            verbatim.

    Returns:
        The first identifier the candidate renames in only its final token. Such a
        candidate agrees on every earlier token, matches the identifier's
        length, and differs on the last token. None marks the candidate
        ordinary prose instead, on any of these grounds: it matches an
        identifier exactly; it diverges in a token before the last
        (``premium report total`` against ``premium_request_interactions``);
        it holds no more than the two-token identifier minimum; it ends in a
        common English compound tail word (``read-only``, ``data-driven``); it
        contains an English stopword (``to a``, ``each image``); it differs
        from the identifier only by a singular/plural form of one or more
        tokens (``test files`` against ``test_file``); every diverging word
        is itself a token of some introduced identifier (``target width box``
        when ``box_height`` is also in the diff); or its leading tokens, with
        the final diverging word set aside, spell out a known identifier of
        their own (``cde_lint standard`` against ``cde_lint_path``, when
        ``cde_lint`` already names something in the tree).
    """
    if not candidate_tuple or candidate_tuple in all_identifier_tuples:
        return None
    if candidate_tuple[-1] in ALL_COMMON_ENGLISH_COMPOUND_TAIL_WORDS:
        return None
    if any(each_word in ALL_PROSE_STOPWORD_TOKENS for each_word in candidate_tuple):
        return None
    for each_identifier in identifiers_by_first_token.get(candidate_tuple[0], []):
        if len(each_identifier) != len(candidate_tuple):
            continue
        if each_identifier == candidate_tuple:
            continue
        if _tuples_match_ignoring_plural(each_identifier, candidate_tuple):
            continue
        if not _diverges_only_in_final_token(candidate_tuple, each_identifier):
            continue
        if candidate_tuple[:-1] in all_known_identifier_tuples:
            continue
        diverging_words = [
            each_word
            for each_word, each_token in zip(candidate_tuple, each_identifier)
            if not _tokens_are_plural_variants(each_word, each_token)
        ]
        if all(
            _word_is_identifier_vocabulary(each_word, all_identifier_tokens)
            for each_word in diverging_words
        ):
            continue
        return each_identifier
    return None


def _findings_for_line(
    file_path: str,
    line_number: int,
    line_text: str,
    all_identifier_tuples: frozenset[IdentifierTuple],
    identifiers_by_first_token: dict[str, list[IdentifierTuple]],
    all_identifier_tokens: frozenset[str],
    all_known_identifier_tuples: frozenset[IdentifierTuple],
    all_matched_tuples: set[IdentifierTuple] | None = None,
) -> list[str]:
    all_findings: list[str] = []
    reported_tuples: set[IdentifierTuple] = set()
    for each_fragment in _prose_fragments(file_path, line_text):
        all_candidates = _hyphenated_candidates(each_fragment)
        all_candidates += _spaced_candidates(each_fragment, identifiers_by_first_token)
        for each_display, each_tuple in all_candidates:
            matched_identifier = _near_miss_identifier(
                each_tuple,
                all_identifier_tuples,
                identifiers_by_first_token,
                all_identifier_tokens,
                all_known_identifier_tuples,
            )
            if matched_identifier is None or each_tuple in reported_tuples:
                continue
            reported_tuples.add(each_tuple)
            if all_matched_tuples is not None:
                all_matched_tuples.add(matched_identifier)
            all_findings.append(
                TERMINOLOGY_FINDING_TEMPLATE.format(
                    file_path=file_path,
                    line_number=line_number,
                    candidate=each_display,
                    identifier=IDENTIFIER_TOKEN_SEPARATOR.join(matched_identifier),
                )
            )
    return all_findings


def _stem_identifier_tuple_for_code_file(each_file_path: str) -> IdentifierTuple | None:
    """Return a non-test code file's stem as a multi-word identifier tuple.

    ``None`` when the path is not a swept code file, is a test file, or its
    stem carries fewer than the minimum identifier token count.
    """
    if not _is_swept_non_test_code_file(each_file_path):
        return None
    stem_tuple = _identifier_token_tuple(Path(each_file_path).stem)
    if len(stem_tuple) < MINIMUM_IDENTIFIER_TOKEN_COUNT:
        return None
    return stem_tuple


def _file_stem_identifier_tuples(
    all_added_lines: list[tuple[str, int, str]],
) -> frozenset[IdentifierTuple]:
    """Return the identifier tuple of each added, non-test code file's stem.

    ::

        touched file:  scripts/cde_lint_partition.py
        stem tuple:     ("cde", "lint", "partition")

    A file that exists in the tree names something whether or not that name
    is ever spelled out as a code identifier, so a file's stem joins the
    known-identifier vocabulary the same way a spelled-out name does.

    Args:
        all_added_lines: Added-line triples from :func:`_parse_added_lines`.

    Returns:
        One tuple per distinct, multi-word stem of an added, non-test code
        file.
    """
    return frozenset(
        stem_tuple
        for each_file_path, _, _ in all_added_lines
        if (stem_tuple := _stem_identifier_tuple_for_code_file(each_file_path)) is not None
    )


def _find_terminology_near_misses_with_tuples(
    all_added_lines: list[tuple[str, int, str]],
    all_identifier_tuples: frozenset[IdentifierTuple],
    all_identifier_tokens: frozenset[str],
    all_known_identifier_tuples: frozenset[IdentifierTuple],
    all_preexisting_identifier_tuples: frozenset[IdentifierTuple],
) -> tuple[list[str], frozenset[IdentifierTuple]]:
    introduced_tuples = all_identifier_tuples - all_preexisting_identifier_tuples
    if not introduced_tuples:
        return [], frozenset()
    introduced_by_first_token: dict[str, list[IdentifierTuple]] = {}
    for each_tuple in introduced_tuples:
        introduced_by_first_token.setdefault(each_tuple[0], []).append(each_tuple)
    all_findings: list[str] = []
    all_matched_tuples: set[IdentifierTuple] = set()
    for each_file_path, each_line_number, each_text in all_added_lines:
        all_findings.extend(
            _findings_for_line(
                each_file_path, each_line_number, each_text,
                introduced_tuples, introduced_by_first_token,
                all_identifier_tokens, all_known_identifier_tuples, all_matched_tuples,
            )
        )
    return all_findings, frozenset(all_matched_tuples)


def _find_terminology_near_misses(
    diff_text: str, all_preexisting_identifier_tuples: frozenset[IdentifierTuple]
) -> list[str]:
    all_added_lines = _parse_added_lines(diff_text)
    all_identifier_tuples = _collect_introduced_identifiers(all_added_lines)
    all_identifier_tokens = frozenset(
        each_token for each_tuple in all_identifier_tuples for each_token in each_tuple
    )
    all_known_identifier_tuples = all_identifier_tuples | _file_stem_identifier_tuples(
        all_added_lines
    )
    all_findings, _ = _find_terminology_near_misses_with_tuples(
        all_added_lines,
        all_identifier_tuples,
        all_identifier_tokens,
        all_known_identifier_tuples,
        all_preexisting_identifier_tuples,
    )
    return all_findings


def sweep_diff(
    diff_text: str,
    all_preexisting_identifier_tuples: frozenset[IdentifierTuple] = frozenset(),
) -> list[str]:
    """Return every terminology near-miss finding for a unified diff.

    Args:
        diff_text: The unified-diff text to sweep.
        all_preexisting_identifier_tuples: Token tuples of added-line identifiers
            the base tree already names. A pre-existing identifier is not one
            the diff introduces, so no prose is flagged against it. Its
            tokens still count as code vocabulary.

    Returns:
        One finding string per near-miss term on an added prose line.
    """
    return _find_terminology_near_misses(
        diff_text, all_preexisting_identifier_tuples
    )


def repository_environment() -> dict[str, str]:
    """Return the process environment with every GIT_ variable removed.

    The sweep and the commit gate name their repository through an explicit
    root argument. An inherited GIT_DIR or GIT_WORK_TREE would override
    that root and point git at a different repository, so each spawned
    subprocess runs with a scrubbed environment.

    Returns:
        A copy of ``os.environ`` without any variable whose name starts
        with ``GIT_``.
    """
    return {
        each_key: each_setting
        for each_key, each_setting in os.environ.items()
        if not each_key.startswith("GIT_")
    }


def _identifier_names_on_added_code_lines(diff_text: str) -> frozenset[str]:
    """Return every multi-word identifier name on the diff's added code lines.

    A name bound only inside a test module is left out, matching
    :func:`_collect_introduced_identifiers`, since it is never treated as
    introduced terminology and its presence in the base tree is not worth a
    lookup.

    Args:
        diff_text: The unified-diff text to scan.

    Returns:
        The distinct snake_case and camelCase names of two or more tokens
        on a non-test-module code line.
    """
    all_names: set[str] = set()
    for each_file_path, _, each_text in _parse_added_lines(diff_text):
        if not _is_swept_non_test_code_file(each_file_path):
            continue
        all_found_names = SNAKE_CASE_IDENTIFIER_PATTERN.findall(each_text)
        all_found_names += CAMEL_CASE_IDENTIFIER_PATTERN.findall(each_text)
        for each_name in all_found_names:
            token_tuple = _identifier_token_tuple(each_name)
            if len(token_tuple) >= MINIMUM_IDENTIFIER_TOKEN_COUNT:
                all_names.add(each_name)
    return frozenset(all_names)


def _base_tree_grep_command(
    all_sorted_names: list[str], tree_revision: str
) -> tuple[tuple[str, ...], str | None]:
    if len(all_sorted_names) == 1:
        return (*ALL_GIT_GREP_BASE_TREE_COMMAND_PREFIX, all_sorted_names[0], tree_revision), None
    return (*ALL_GIT_GREP_BASE_TREE_BATCH_COMMAND_PREFIX, tree_revision), "\n".join(all_sorted_names) + "\n"


def _base_tree_names(
    repository_root: Path,
    all_names: frozenset[str],
    tree_revision: str,
) -> frozenset[str]:
    """Return the names the comparison tree already contains.

    Each name is looked up as a whole word in ``tree_revision``. A repository
    with no commits yet, or a lookup that git cannot run, reports the name as
    absent, so the sweep treats it as newly introduced.

    Args:
        repository_root: The repository root the lookups run in.
        all_names: The identifier names to look up.
        tree_revision: The revision whose tree is searched.

    Returns:
        The subset of names present in that tree.
    """
    if not all_names:
        return frozenset()
    all_sorted_names = sorted(all_names)
    all_arguments, stdin_text = _base_tree_grep_command(all_sorted_names, tree_revision)
    try:
        grep_process = subprocess.run(
            list(all_arguments),
            cwd=str(repository_root),
            input=stdin_text,
            capture_output=True,
            text=True,
            encoding=GIT_TEXT_ENCODING,
            errors=GIT_DECODE_ERRORS,
            timeout=GIT_DIFF_SUBPROCESS_TIMEOUT_SECONDS,
            check=False,
            env=repository_environment(),
            creationflags=hidden_window_creation_flags(),
        )
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return frozenset()
    if grep_process.returncode != 0:
        return frozenset()
    if len(all_sorted_names) == 1:
        return frozenset(all_sorted_names)
    return frozenset(grep_process.stdout.splitlines()) & all_names


def _run_strict_git(
    repository_root: Path, all_arguments: Sequence[str]
) -> subprocess.CompletedProcess[str]:
    return _run_strict_git_command(repository_root, all_arguments, None)


def _run_strict_git_command(
    repository_root: Path,
    all_arguments: Sequence[str],
    stdin_text: str | None,
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            list(all_arguments),
            cwd=str(repository_root),
            input=stdin_text,
            capture_output=True,
            text=True,
            encoding=GIT_TEXT_ENCODING,
            errors=GIT_DECODE_ERRORS,
            timeout=GIT_DIFF_SUBPROCESS_TIMEOUT_SECONDS,
            check=False,
            env=repository_environment(),
            creationflags=hidden_window_creation_flags(),
        )
    except (subprocess.TimeoutExpired, OSError) as e:
        raise RuntimeError(str(e)) from e


def _raise_for_git_failure(
    git_process: subprocess.CompletedProcess[str], operation: str
) -> None:
    if git_process.returncode == 0:
        return
    details = git_process.stderr.strip() or git_process.stdout.strip()
    raise RuntimeError(
        GIT_OPERATION_FAILURE_TEMPLATE.format(
            operation=operation,
            details=details or GIT_FAILURE_WITHOUT_DETAILS,
        )
    )


def _strict_base_tree_names(
    repository_root: Path,
    all_names: frozenset[str],
    tree_revision: str,
) -> frozenset[str]:
    if not all_names:
        return frozenset()
    all_sorted_names = sorted(all_names)
    all_arguments, stdin_text = _base_tree_grep_command(all_sorted_names, tree_revision)
    grep_process = _run_strict_git_command(repository_root, all_arguments, stdin_text)
    if grep_process.returncode == 0:
        if len(all_sorted_names) == 1:
            return frozenset(all_sorted_names)
        return frozenset(grep_process.stdout.splitlines()) & all_names
    if grep_process.returncode == GIT_NO_MATCH_EXIT_CODE:
        return frozenset()
    _raise_for_git_failure(
        grep_process, GIT_GREP_OPERATION_TEMPLATE.format(identifier=all_sorted_names[0])
    )
    return frozenset()


def _with_diff_pathspecs(
    all_diff_arguments: Sequence[str],
    all_paths: Sequence[str] | None,
) -> tuple[str, ...]:
    if not all_paths:
        return tuple(all_diff_arguments)
    return (*all_diff_arguments, "--", *all_paths)


def strict_staged_terminology_findings(
    repository_root: Path,
    all_paths: Sequence[str] | None = None,
) -> list[str]:
    """Return near-miss findings for the staged diff.

    Args:
        repository_root: The repository root the staged diff is read from.
        all_paths: Optional repository-relative paths limiting the diff.

    Returns:
        One finding string per near-miss term on a staged prose line.

    Raises:
        RuntimeError: Git could not read the staged diff or look up an
            identifier in HEAD.
    """
    if all_paths is not None and not all_paths:
        return []
    return _strict_terminology_findings(
        repository_root,
        _with_diff_pathspecs(ALL_GIT_DIFF_CACHED_UNIFIED_ZERO_COMMAND, all_paths),
        GIT_BASE_TREE_REVISION,
    )


def strict_base_terminology_findings(
    repository_root: Path,
    base_revision: str,
    all_paths: Sequence[str] | None = None,
) -> list[str]:
    """Return near-miss findings for worktree changes against a base revision.

    Args:
        repository_root: The repository root the worktree diff is read from.
        base_revision: The tree that worktree changes are compared against.
        all_paths: Optional repository-relative paths limiting the diff.

    Returns:
        One finding string per near-miss term on an added prose line.

    Raises:
        RuntimeError: Git could not read the committed diff or look up an
            identifier in the comparison tree.
    """
    if all_paths is not None and not all_paths:
        return []
    all_arguments = _with_diff_pathspecs(
        (*ALL_GIT_DIFF_UNIFIED_ZERO_COMMAND, base_revision),
        all_paths,
    )
    return _strict_terminology_findings(
        repository_root,
        all_arguments,
        base_revision,
    )


def _names_by_identifier_tuple(
    all_added_names: frozenset[str],
) -> dict[IdentifierTuple, set[str]]:
    all_names_by_tuple: dict[IdentifierTuple, set[str]] = {}
    for each_name in all_added_names:
        all_names_by_tuple.setdefault(_identifier_token_tuple(each_name), set()).add(
            each_name
        )
    return all_names_by_tuple


def _unchecked_matched_names(
    all_matched_tuples: frozenset[IdentifierTuple],
    all_names_by_tuple: dict[IdentifierTuple, set[str]],
    all_checked_names: set[str],
) -> frozenset[str]:
    return frozenset(
        each_name
        for each_tuple in all_matched_tuples
        for each_name in all_names_by_tuple.get(each_tuple, ())
        if each_name not in all_checked_names
    )


def _resolve_preexisting_findings(
    all_added_lines: list[tuple[str, int, str]],
    all_identifier_tuples: frozenset[IdentifierTuple],
    all_identifier_tokens: frozenset[str],
    all_known_identifier_tuples: frozenset[IdentifierTuple],
    all_names_by_tuple: dict[IdentifierTuple, set[str]],
    all_findings: list[str],
    all_matched_tuples: frozenset[IdentifierTuple],
    repository_root: Path, tree_revision: str,
    lookup_base_tree_names: Callable[[Path, frozenset[str], str], frozenset[str]],
) -> list[str]:
    all_preexisting_tuples: set[IdentifierTuple] = set()
    all_checked_names: set[str] = set()
    while all_findings:
        all_needed_names = _unchecked_matched_names(
            all_matched_tuples, all_names_by_tuple, all_checked_names
        )
        if not all_needed_names:
            return all_findings
        all_checked_names |= all_needed_names
        all_present = lookup_base_tree_names(repository_root, all_needed_names, tree_revision)
        if not all_present:
            return all_findings
        all_preexisting_tuples.update(_identifier_token_tuple(each) for each in all_present)
        all_findings, all_matched_tuples = _find_terminology_near_misses_with_tuples(
            all_added_lines, all_identifier_tuples, all_identifier_tokens,
            all_known_identifier_tuples, frozenset(all_preexisting_tuples),
        )
    return all_findings


def _demand_driven_terminology_findings(
    diff_text: str,
    repository_root: Path,
    tree_revision: str,
    lookup_base_tree_names: Callable[[Path, frozenset[str], str], frozenset[str]],
) -> list[str]:
    all_added_lines = _parse_added_lines(diff_text)
    all_identifier_tuples = _collect_introduced_identifiers(all_added_lines)
    if not all_identifier_tuples:
        return []
    all_identifier_tokens = frozenset(
        each_token for each_tuple in all_identifier_tuples for each_token in each_tuple
    )
    all_known_tuples = all_identifier_tuples | _file_stem_identifier_tuples(all_added_lines)
    all_findings, all_matched_tuples = _find_terminology_near_misses_with_tuples(
        all_added_lines, all_identifier_tuples, all_identifier_tokens, all_known_tuples, frozenset()
    )
    if not all_findings:
        return []
    all_names_by_tuple = _names_by_identifier_tuple(_identifier_names_on_added_code_lines(diff_text))
    return _resolve_preexisting_findings(
        all_added_lines, all_identifier_tuples, all_identifier_tokens, all_known_tuples,
        all_names_by_tuple, all_findings, all_matched_tuples,
        repository_root, tree_revision, lookup_base_tree_names,
    )


def _strict_terminology_findings(
    repository_root: Path,
    all_diff_arguments: Sequence[str],
    tree_revision: str,
) -> list[str]:
    diff_process = _run_strict_git(repository_root, all_diff_arguments)
    _raise_for_git_failure(diff_process, GIT_DIFF_OPERATION)
    return _demand_driven_terminology_findings(
        diff_process.stdout,
        repository_root,
        tree_revision,
        _strict_base_tree_names,
    )


def staged_terminology_findings(repository_root: Path) -> list[str]:
    """Return terminology near-miss findings for a repository's staged diff.

    An identifier already present in HEAD is not treated as introduced, so
    prose is not flagged against it.

    Args:
        repository_root: The repository root the staged diff is read from.

    Returns:
        One finding string per near-miss term on a staged prose line, or an
        empty list when the staged diff is empty or git cannot be run.
    """
    diff_process = subprocess.run(
        list(ALL_GIT_DIFF_CACHED_UNIFIED_ZERO_COMMAND),
        cwd=str(repository_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=GIT_DIFF_SUBPROCESS_TIMEOUT_SECONDS,
        check=False,
        env=repository_environment(),
        creationflags=hidden_window_creation_flags(),
    )
    if diff_process.returncode != 0:
        return []
    return _demand_driven_terminology_findings(
        diff_process.stdout,
        repository_root,
        GIT_BASE_TREE_REVISION,
        _base_tree_names,
    )


def _read_diff_text(diff_file_path: str | None) -> str:
    """Return the diff text from a file path, or from standard input when None."""
    if diff_file_path is None:
        return sys.stdin.read()
    return Path(diff_file_path).read_text(encoding="utf-8")


def _parse_arguments(all_arguments: list[str]) -> argparse.Namespace:
    """Return the parsed command-line arguments for the terminology sweep.

    Args:
        all_arguments: The argument vector following the script name.

    Returns:
        The parsed namespace carrying the optional ``diff_file`` path.
    """
    parser = argparse.ArgumentParser(description=TERMINOLOGY_SWEEP_DESCRIPTION)
    parser.add_argument(
        "--diff-file",
        dest="diff_file",
        default=None,
        help=DIFF_FILE_ARGUMENT_HELP,
    )
    return parser.parse_args(all_arguments)


def main(all_arguments: list[str]) -> int:
    """Run the sweep and return the process exit code.

    Args:
        all_arguments: The argument vector following the script name.

    Returns:
        The value 1 when any near-miss finding exists, and 0 when none remain.
    """
    arguments = _parse_arguments(all_arguments)
    all_findings = sweep_diff(_read_diff_text(arguments.diff_file))
    for each_finding in all_findings:
        print(each_finding)
    return 1 if all_findings else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
