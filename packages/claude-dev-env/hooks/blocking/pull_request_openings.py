"""Read each pull request a tool call opens: its base, head, title, body, folder and diff."""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
import tempfile
from collections import deque
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import Enum
from functools import lru_cache
from itertools import dropwhile, product, takewhile
from pathlib import Path

from blocking import followup_pr_dedupe as dedupe
from blocking.gate_run_reads import ReadSlice, child_stdout
from blocking.merge_review_gate_parts.create_folders import all_placed_creates
from blocking.merge_review_gate_parts.create_options import last_option_value
from blocking.merge_review_gate_parts.open_request import (
    OpenRequest,
    ToolOpenCall,
    base_tip,
    open_request_for,
)
from blocking.merge_review_gate_parts.quoted_lines import expansion_marked_line, quote_aware_lines
from blocking.merge_review_gate_parts.settled_steps import with_launcher_home_written
from hooks_constants import owning_pull_request_constants as owning
from hooks_constants import pull_request_openings_constants as openings
from hooks_constants import pull_request_size_constants as size
from hooks_constants.followup_pr_dedupe_constants import (
    ALL_BODY_FILE_OPTIONS,
    ALL_BODY_OPTIONS,
    ALL_REPOSITORY_OPTIONS,
    STANDARD_INPUT_PATH,
)
from hooks_constants.merge_review_gate_constants import (
    ALL_EXPANSION_MARKS,
    ALL_MERGE_BASE_READ_ARGUMENTS,
    LAUNCHER_SCRIPT_FILE_NAME,
    MERGE_BASE_SETTING_TEMPLATE,
    UNREADABLE_WORD_MARK,
)
from hooks_constants.piped_pytest_blocker_constants import (
    ALL_OPERATOR_TOKENS_LONGEST_FIRST,
    WRAPPED_COMMAND_TOKEN_JOIN,
)
from hooks_constants.pytest_invocation import string_exec_inner_command, unquoted_token
from hooks_constants.shell_command_evaluation_constants import (
    ALL_FIND_EXEC_ACTIONS,
    ALL_POWERSHELL_PROGRAM_NAMES,
    ALL_STRING_EVALUATING_PROGRAM_NAMES,
    FIND_PROGRAM_NAME,
    MAXIMUM_UNWRAP_DEPTH,
)
from hooks_constants.shell_command_pipeline import (
    all_operator_split_tokens,
    operator_aware_tokens,
    segments_with_following_operator,
)
from hooks_constants.shell_command_segments import git_subcommand_tokens
from hooks_constants.shell_command_wrappers import (
    all_command_substitution_texts,
    evaluated_inner_command,
    segment_program_and_arguments,
)


@dataclass(frozen=True)
class Opening:
    """One pull request a call opens.

    Attributes:
        repository: The ``owner/name`` the call names, ``host/owner/name`` for a host other
            than github.com, or empty for the checkout's own.
        base: The target branch, or empty for the default branch or a shell variable.
        head: The source branch, or empty for the one checked out.
        title: The title, or empty.
        body: The body the create's own body value sends, or empty when the hook cannot read it.
        folder: The checkout the call runs in, the worktree on the head when the call runs
            from a plain folder, or None for the process folder.
        is_readable: False when the same command commits or checks out a branch as well.
        is_pushed: True when GitHub opens it from the pushed branch: a workflow or a GitHub tool.
        is_body_read: False when the call sends a body the hook cannot read.
        is_head_read: False when the call names the head with a shell variable.
    """

    repository: str
    base: str
    head: str
    title: str
    body: str
    folder: str | None
    is_readable: bool = True
    is_pushed: bool = False
    is_body_read: bool = True
    is_head_read: bool = True


class ScriptQuoting(Enum):
    """Who decides what bash expands in a script a wrapper runs."""

    OWN = "own"
    OUTER = "outer"
    MIXED = "mixed"


@dataclass(frozen=True)
class BodyWord:
    """The word that holds a body value, at its place in the simple command that passes it.

    Attributes:
        all_command_words: The words of that simple command, its program first.
        index: The place of the word that holds the body value.
        script: The wrapped script that holds the command, whose quoting bash applies to
            it, or None to read the quoting from the whole command.
        is_expanded_outside: The outer line expands every expansion in the script.
        is_unescaped: The words read a double-quoted ``\\$`` as ``$``.
        outer_script: The script whose text the outer line expands, or None.
        is_mixed: Bash expands only part of the script, so no expansion in it is readable.
    """

    all_command_words: tuple[str, ...]
    index: int
    script: str | None = None
    is_expanded_outside: bool = False
    is_unescaped: bool = False
    outer_script: str | None = None
    is_mixed: bool = False


@dataclass(frozen=True)
class Comparison:
    """What ``git diff`` printed for a pull request, and the head it compared.

    Attributes:
        diff: The printed text, empty when the head changes nothing.
        head: The ref git read the head from.
    """

    diff: str
    head: str


def read(all_words: Iterable[str], folder: str | None, text: str | None) -> str | None:
    """Return what a short read-only command prints, or None when it fails or runs too long."""
    seconds = openings.READ_SECONDS
    return child_stdout(list(all_words), seconds, ReadSlice.FOLLOWUP, folder, None, text)


def normalized_command(all_payload_fields: Mapping[str, object]) -> str:
    """Return the call's shell command with Git Bash paths written the way Python opens them."""
    command = dedupe.shell_command(all_payload_fields) or ""
    if sys.platform == openings.WINDOWS_PLATFORM:
        command = openings.GIT_BASH_DRIVE_PATTERN.sub(r"\1:/", command)
        temporary_folder = Path(tempfile.gettempdir()).as_posix()
        command = openings.GIT_BASH_TEMPORARY_PATTERN.sub(temporary_folder, command)
    return command


def _is_named_again(file_name: str, command: str) -> bool:
    name_pattern = openings.NAME_MENTION_TEMPLATE.format(name=re.escape(Path(file_name).name))
    return len(re.findall(name_pattern, command)) > 1


def _file_text(
    name: str, folder: str | None, command: str, is_line_end_kept: bool = False
) -> str | None:
    file_name = unquoted_token(name)
    if file_name == STANDARD_INPUT_PATH or _is_named_again(file_name, command):
        return None
    is_quoted_home = file_name != name and file_name.startswith(openings.HOME_MARK)
    body_file = Path(folder or "", file_name if is_quoted_home else os.path.expanduser(file_name))
    try:
        if not body_file.is_file():
            return None
        newline = "" if is_line_end_kept else None
        with body_file.open(encoding="utf-8", errors="replace", newline=newline) as body_stream:
            return body_stream.read()
    except OSError:
        return None


def _without_trailing_line_ends(text: str) -> str:
    """Drop the line ends bash drops from a substitution, Git Bash's CRLF pairs included."""
    if sys.platform != "win32":
        return text.rstrip("\n")
    stripped_text = text.rstrip("\r\n")
    tail = text[len(stripped_text) :].replace("\r\n", "\n")
    return stripped_text + tail.rstrip("\n")


def _here_document_text(tag: str, command: str) -> str | None:
    escaped_tag = re.escape(tag)
    all_openers = re.findall(
        openings.HERE_DOCUMENT_OPENER_TEMPLATE.format(tag=escaped_tag), command
    )
    here_document_pattern = openings.HERE_DOCUMENT_TEMPLATE.format(tag=escaped_tag)
    all_texts = re.findall(here_document_pattern, command, re.DOTALL)
    return all_texts[0] if len(all_openers) == 1 and len(all_texts) == 1 else None


def _read_parts(
    submitted: str, folder: str | None, command: str
) -> list[tuple[int, int, str | None]]:
    all_here_parts = [
        (each.start(), each.end(), _here_document_text(each.group("tag"), command))
        for each in openings.HERE_DOCUMENT_READ_PATTERN.finditer(submitted)
    ]
    all_file_parts = [
        (
            each.start(),
            each.end(),
            _file_text(each.group("name") or each.group("quoted"), folder, command, True),
        )
        for each in openings.FILE_READ_PATTERN.finditer(submitted)
        if not any(
            each_start < each.end() and each.start() < each_end
            for each_start, each_end, _ in all_here_parts
        )
    ]
    return sorted(all_here_parts + all_file_parts, key=lambda each_part: each_part[0])


def _command_lines(command: str, is_unescaped: bool = False) -> Iterator[tuple[str, list[str]]]:
    """Yield each logical line and its words, split the same way for both body readers.

    A managed launcher word whose home bash expands comes with that home written out.
    A command whose quotes or groups never close yields no lines. With ``is_unescaped``,
    a double-quoted ``\\$`` reads as ``$``, as bash sends it.
    """
    for each_line in quote_aware_lines(command) or []:
        split_line = _double_quoted_expansions_unescaped(each_line) if is_unescaped else each_line
        all_words = operator_aware_tokens(split_line, True) or []
        if any(LAUNCHER_SCRIPT_FILE_NAME in each_word for each_word in all_words):
            all_words = with_launcher_home_written(each_line, all_words)
        yield each_line, all_words


def _double_quoted_expansions_unescaped(line: str) -> str:
    """Drop the backslash before a ``$`` or backtick inside double quotes, as bash does."""
    return openings.DOUBLE_QUOTED_PART_PATTERN.sub(
        lambda part: (
            openings.ESCAPED_EXPANSION_PATTERN.sub(
                lambda pair: pair.group(0) if pair.group(1) == "\\" else pair.group(1),
                part.group(0),
            )
            if part.group(0).startswith('"')
            else part.group(0)
        ),
        line,
    )


def _inner_text(all_segment_words: list[str]) -> str | None:
    """Return the script a wrapper segment runs, keeping each quote of an ``eval`` argument."""
    program_name, all_arguments = segment_program_and_arguments(all_segment_words)
    if program_name.lower() in ALL_STRING_EVALUATING_PROGRAM_NAMES:
        return WRAPPED_COMMAND_TOKEN_JOIN.join(all_arguments)
    is_find = program_name == FIND_PROGRAM_NAME or bool(
        all_segment_words and all_segment_words[0] in ALL_FIND_EXEC_ACTIONS
    )
    all_evaluated_words = (
        [shlex.quote(each) for each in all_segment_words] if is_find else all_segment_words
    )
    return string_exec_inner_command(all_segment_words) or evaluated_inner_command(
        all_evaluated_words
    )


def _script_word_index(all_segment_words: list[str], inner_text: str) -> int | None:
    return next(
        (
            each_index
            for each_index in range(len(all_segment_words))
            if WRAPPED_COMMAND_TOKEN_JOIN.join(all_segment_words[each_index:]) == inner_text
        ),
        None,
    )


def _without_redirections(all_marked_words: list[str]) -> list[str]:
    """Return the words past each redirection operator and its target."""
    all_kept_words: list[str] = []
    is_target = False
    for each_word in all_marked_words:
        is_operator = openings.REDIRECTION_OPERATOR_PATTERN.fullmatch(each_word) is not None
        is_skipped_target = is_target and openings.PAYLOAD_WORD_PATTERN.search(each_word) is None
        if not is_operator and not is_skipped_target:
            all_kept_words.append(each_word)
        is_target = is_operator
    return all_kept_words


def _segment_quoting(
    all_segment_words: list[str], all_marked_words: list[str], inner_text: str
) -> ScriptQuoting:
    """Return who decides what bash expands in the script this segment runs.

    ::

        bash -c 'echo $X' > "$LOG"   -> OWN, the script word holds no live expansion
        bash -c "echo $X"            -> OUTER, every expansion in it is the outer line's
        bash -c 'echo $Y '"$X"       -> MIXED
    """
    program_name = segment_program_and_arguments(all_segment_words)[0].lower()
    if program_name == openings.CMD_PROGRAM_NAME and any(
        each in inner_text for each in openings.ALL_CMD_SPECIAL_CHARACTERS
    ):
        return ScriptQuoting.MIXED
    word_index = _script_word_index(all_segment_words, inner_text)
    if word_index is None:
        all_judged_words = all_marked_words
    elif program_name in openings.ALL_SINGLE_SCRIPT_WORD_PROGRAM_NAMES:
        all_judged_words = all_marked_words[word_index : word_index + 1]
    else:
        all_judged_words = _without_redirections(all_marked_words[word_index:])
    is_live = any(not ALL_EXPANSION_MARKS.isdisjoint(each) for each in all_judged_words)
    if program_name in ALL_POWERSHELL_PROGRAM_NAMES:
        is_expanding = any(each in inner_text for each in openings.ALL_EXPANSION_OPENERS)
        return ScriptQuoting.MIXED if is_live or is_expanding else ScriptQuoting.OWN
    if not is_live:
        return ScriptQuoting.OWN
    is_partly_literal = any(
        each_opener in each_word
        for each_word in all_judged_words
        for each_opener in openings.ALL_EXPANSION_OPENERS
    )
    return ScriptQuoting.MIXED if word_index is None or is_partly_literal else ScriptQuoting.OUTER


def _inner_text_is_single_quoted(submitted: str, script: str) -> bool:
    return any(
        each_quoted in script
        for each_quoted in (
            f"{openings.BODY_INPUT_NAME}='{submitted}'",
            f"'{openings.BODY_INPUT_NAME}={submitted}'",
        )
    )


def _wrapped_line_scripts(line: str, all_words: list[str]) -> Iterator[tuple[str, ScriptQuoting]]:
    """Yield each script a wrapper on this line runs, as bash hands it over."""
    unescaped_line = _double_quoted_expansions_unescaped(line)
    all_typed_words = all_operator_split_tokens(all_words)
    all_script_words = all_operator_split_tokens(operator_aware_tokens(unescaped_line, True) or [])
    all_marked_words = all_operator_split_tokens(
        operator_aware_tokens(expansion_marked_line(line), True) or []
    )
    if unescaped_line == line or len(all_script_words) != len(all_typed_words):
        all_script_words = all_typed_words
    is_miscounted = len(all_marked_words) != len(all_typed_words)
    if is_miscounted:
        all_marked_words = all_typed_words
    start = 0
    for each_segment, _ in segments_with_following_operator(all_script_words):
        span = slice(start, start + len(each_segment))
        start = span.stop + 1
        inner_text = _inner_text(each_segment)
        if inner_text is not None:
            quoting = _segment_quoting(each_segment, all_marked_words[span], inner_text)
            yield inner_text, ScriptQuoting.MIXED if is_miscounted else quoting


def _inner_scripts(text: str, quoting: ScriptQuoting) -> Iterator[tuple[str, ScriptQuoting]]:
    yield from ((each, quoting) for each in all_command_substitution_texts(text))
    for each_line, each_words in _command_lines(text):
        for each_script, each_quoting in _wrapped_line_scripts(each_line, each_words):
            yield each_script, each_quoting if quoting is ScriptQuoting.OWN else ScriptQuoting.MIXED


def _script_texts(command: str) -> Iterator[tuple[str, ScriptQuoting]]:
    """Yield the command and each script a wrapper or substitution runs, line breaks kept.

    Each comes with who decides what bash expands in it.
    """
    all_pending = deque([(command, ScriptQuoting.OWN, 0)])
    all_seen_texts: set[str] = set()
    while all_pending:
        text, quoting, depth = all_pending.popleft()
        if text in all_seen_texts or depth > MAXIMUM_UNWRAP_DEPTH:
            continue
        all_seen_texts.add(text)
        yield text, quoting
        all_pending.extend(
            (each_text, each_quoting, depth + 1)
            for each_text, each_quoting in _inner_scripts(text, quoting)
        )


def _marked_lines(command: str, is_unescaped: bool) -> Iterator[tuple[list[str], list[str]]]:
    for each_line, each_words in _command_lines(command, is_unescaped):
        marked_line = expansion_marked_line(each_line)
        if is_unescaped:
            marked_line = _double_quoted_expansions_unescaped(marked_line)
        all_marked_words = operator_aware_tokens(marked_line, True) or []
        if len(each_words) == len(all_marked_words):
            yield each_words, all_marked_words


def _all_marked_words(body_word: BodyWord, command: str) -> list[str]:
    all_command_words = list(body_word.all_command_words)
    width = len(all_command_words)
    return [
        all_marked_words[each_start + body_word.index]
        for all_words, all_marked_words in _marked_lines(
            body_word.script or command, body_word.is_unescaped
        )
        for each_start in range(len(all_words) - width + 1)
        if all_words[each_start : each_start + width] == all_command_words
        and (each_start == 0 or all_words[each_start - 1] in ALL_OPERATOR_TOKENS_LONGEST_FIRST)
    ]


def _live_indexes(value: str, command: str, body_word: BodyWord | None) -> set[int] | None:
    """Return each place in the body value bash may expand, or None when the command shows no such word.

    The marks come from the body's own word, at its place in a simple command that
    starts a segment of the command, so another word with the same text never lends its quoting::

        gh pr create --body "a $X"            -> {2}
        gh pr create --body 'a $X'            -> set()
        echo 'a $X'; eval 'gh pr create --body "a $X"'  -> None
    """
    if body_word is None:
        return None
    if body_word.is_expanded_outside:
        return set(range(len(value)))
    word = body_word.all_command_words[body_word.index]
    all_marked_words = _all_marked_words(body_word, command)
    if not word.endswith(value) or not all_marked_words:
        return None
    offset = len(word) - len(value)
    return {
        each_index - offset
        for each_marked_word in all_marked_words
        for each_index, each_character in enumerate(each_marked_word)
        if each_character in ALL_EXPANSION_MARKS and each_index >= offset
    }


def _is_cut_substitution(submitted: str, command: str, body_word: BodyWord | None) -> bool:
    """Return whether the word split cut an unquoted ``$(`` off after its ``$``."""
    if body_word is None or not submitted.endswith(openings.VARIABLE_OPENER):
        return False
    if body_word.is_expanded_outside or body_word.is_mixed:
        return True
    return any(
        each_word.endswith(UNREADABLE_WORD_MARK)
        for each_word in _all_marked_words(body_word, command)
    )


def _reads_a_relative_file(text: str) -> bool:
    all_names = (
        each_read.group("name") or each_read.group("quoted")
        for each_read in openings.FILE_READ_PATTERN.finditer(
            openings.HERE_DOCUMENT_READ_PATTERN.sub("", text)
        )
    )
    return any(not _is_fixed_path(each_name) for each_name in all_names)


def _has_live_read(submitted: str, command: str, body_word: BodyWord | None) -> bool:
    """Return whether bash runs a file read in the body, even one that changes no text."""
    all_live_indexes = _live_indexes(submitted, command, body_word) or set()
    return any(
        each_read.start() in all_live_indexes
        for each_read in openings.FILE_READ_PATTERN.finditer(submitted)
    )


def _is_fixed_path(name: str) -> bool:
    bare_name = unquoted_token(name)
    if bare_name != name and bare_name.startswith(openings.HOME_MARK):
        return False
    return openings.FIXED_PATH_PATTERN.match(bare_name) is not None


def _may_move_folder(command: str, is_read_by_outer_shell: bool) -> bool:
    """Return whether a request may read its file from another folder.

    The read is trusted only when every command up to the one holding the body keeps
    the folder, in the command and, for an inner read, in every script leading to the
    run. A sibling script runs in its own shell, and an ``eval`` off that path is refused.
    """
    quoted_run = _first_quoted_run(command)
    if quoted_run is None:
        return False
    if quoted_run[2] == command:
        return _moves_folder_before_body(command)
    all_chain_texts = _script_chain(command, quoted_run[2])
    if all_chain_texts is None:
        return True
    all_read_texts = (command,) if is_read_by_outer_shell else all_chain_texts
    return not all(
        _keeps_folder_until_body(each_text, all_chain_texts) for each_text in all_read_texts
    )


def _moves_folder_before_body(command: str) -> bool:
    """Return whether an unwrapped command may change folder before it sends the body.

    ::

        cd sub && gh workflow run ... -F body=@notes.md    -> True
        (cd sub && ls) && gh workflow run ...              -> False, the subshell ends
        echo cd; gh workflow run ...                       -> False

    Every command ahead of the send has to be one known to keep the folder.
    """
    outer_text = command
    subshell_count = 1
    while subshell_count:
        outer_text, subshell_count = openings.CLOSED_SUBSHELL_PATTERN.subn(" true ", outer_text)
    for each_segment in _script_segments(outer_text):
        all_words = _without_shell_prefix(each_segment)
        if _sends_body(all_words):
            return False
        is_export = all_words[:1] == [openings.EXPORT_PROGRAM_NAME] and all(
            map(openings.SAFE_EXPORT_NAME_PATTERN.fullmatch, all_words[1:])
        )
        if not is_export and not _keeps_folder(all_words, (command,)):
            return True
    return True


def _without_shell_prefix(all_words: list[str]) -> list[str]:
    all_words = list(dropwhile(openings.ALL_LEADING_SHELL_WORDS.__contains__, all_words))
    if all_words[:1] != [openings.ENV_PROGRAM_NAME]:
        return all_words
    all_env_words = all_words[1:]
    if all_env_words[:1] == [openings.OPTION_TERMINATOR]:
        all_env_words = all_env_words[1:]
    return list(dropwhile(openings.ASSIGNMENT_WORD_PATTERN.match, all_env_words))


def _script_chain(command: str, script: str) -> tuple[str, ...] | None:
    """Return the command and each script leading to this one, or None."""
    all_pending: deque[tuple[str, ...]] = deque([(command,)])
    while all_pending:
        all_chain_texts = all_pending.popleft()
        if all_chain_texts[-1] == script:
            return all_chain_texts
        if len(all_chain_texts) <= MAXIMUM_UNWRAP_DEPTH:
            all_pending.extend(
                (*all_chain_texts, each_text)
                for each_text, _ in _inner_scripts(all_chain_texts[-1], ScriptQuoting.OWN)
            )
    return None


def _keeps_folder_until_body(script: str, all_chain_texts: Sequence[str]) -> bool:
    all_segments = list(_script_segments(script))
    for each_position, each_segment in enumerate(all_segments):
        if _inner_text(each_segment) in all_chain_texts[1:] or _sends_body(each_segment):
            all_segments = all_segments[: each_position + 1]
            break
    return bool(all_segments) and all(
        _keeps_folder(each_segment, all_chain_texts) for each_segment in all_segments
    )


def _sends_body(all_words: list[str]) -> bool:
    all_command_words = list(dropwhile(openings.ASSIGNMENT_WORD_PATTERN.match, all_words))
    run_words = [openings.GH_PROGRAM, *openings.ALL_WORKFLOW_RUN_WORDS]
    return all_command_words[: len(run_words)] == run_words and _holds_body(all_command_words)


def _holds_body(all_words: Sequence[str]) -> bool:
    return any(
        openings.BODY_ASSIGNMENT in openings.WORD_QUOTING_PATTERN.sub("", each_word)
        for each_word in all_words
    )


def _keeps_folder(all_words: list[str], all_chain_texts: Sequence[str]) -> bool:
    all_assignments = list(takewhile(openings.ASSIGNMENT_WORD_PATTERN.match, all_words))
    if not all(map(openings.SAFE_ASSIGNMENT_PATTERN.match, all_assignments)):
        return False
    all_words = all_words[len(all_assignments) :]
    if not all_words:
        return True
    if all_words[0].startswith("-") or "=" in all_words[0]:
        return False
    program = all_words[0].rpartition("/")[2].removesuffix(openings.WINDOWS_PROGRAM_SUFFIX)
    if program in openings.ALL_PREFIX_PROGRAM_NAMES:
        all_env_words = all_words[1:]
        if all_env_words[:1] == [openings.OPTION_TERMINATOR]:
            all_env_words = all_env_words[1:]
        return _keeps_folder(all_env_words, all_chain_texts)
    all_operands = [each for each in _without_redirections(all_words) if not each.isdigit()]
    if tuple(all_operands) in openings.ALL_STAY_PUT_COMMANDS:
        return True
    if program == openings.EVAL_PROGRAM_NAME and _inner_text(all_words) not in all_chain_texts:
        return False
    return program in openings.ALL_FOLDER_KEEPING_PROGRAM_NAMES and not any(
        openings.POWERSHELL_FOLDER_OPTION_PATTERN.match(each_word) for each_word in all_words
    )


def _script_segments(script: str) -> Iterator[list[str]]:
    for each_line in quote_aware_lines(script) or []:
        for each_segment, _ in segments_with_following_operator(
            operator_aware_tokens(each_line, True) or []
        ):
            if each_segment:
                yield each_segment


def resolved_body(
    submitted: str, folder: str | None, command: str, body_word: BodyWord | None = None
) -> str | None:
    """Return the text a create's own body value sends, or None when the hook cannot read it.

    ::

        "Summary. $(cat ../body.md)"   -> "Summary. " and the text of ../body.md
        "$(cat <<'E'" + newline + ")"  -> the text of the one here-document E in the command
        "@body.md"                     -> "@body.md", as gh sends a --body value
        'Costs $5.' in single quotes   -> "Costs $5."
        a here-document tag the command opens twice -> None
        a file the command names again, as when it writes the file -> None
        'Run `cat a`' in single quotes  -> "Run `cat a`", with no file read
        a multi-line value with a file read, in a word the hook cannot place -> None
        "$BODY", "Summary: $BODY", "${X}", "`date`", or a file that is missing -> None

    Args:
        submitted: The ``--body`` value or the body input, as the command passes it.
        folder: The folder the create runs in.
        command: The whole shell command, where a here-document's text sits.
        body_word: The word that holds the value in the command, or None when the hook cannot
            place it, so any expansion in the value leaves the body unread.
    """
    all_parts = _read_parts(submitted, folder, command)
    if body_word is not None and body_word.is_mixed:
        is_special = any(each in submitted for each in openings.ALL_CMD_SPECIAL_CHARACTERS)
        if all_parts or is_special or openings.UNRESOLVED_EXPANSION_PATTERN.search(submitted):
            return None
    if _is_cut_substitution(submitted, command, body_word):
        return None
    if all_parts and command:
        all_part_live_indexes = _live_indexes(submitted, command, body_word)
        if all_part_live_indexes is not None:
            all_parts = [each for each in all_parts if each[0] in all_part_live_indexes]
        elif "\n" in submitted and [(start, end) for start, end, _ in all_parts] != [
            (0, len(submitted))
        ]:
            return None
    if any(each_text is None for _, _, each_text in all_parts):
        return None
    if body_word is not None and body_word.outer_script is not None:
        if any("\r" in (text or "") for _, _, text in all_parts):
            return None
        all_special = (
            openings.ALL_SINGLE_QUOTE_SPECIALS
            if _inner_text_is_single_quoted(submitted, body_word.outer_script)
            else openings.ALL_DOUBLE_QUOTE_SPECIALS
        )
        if any(each in (text or "") for _, _, text in all_parts for each in all_special):
            return None
    all_read_indexes = {
        each_index
        for each_start, each_end, _ in all_parts
        for each_index in range(each_start, each_end)
    }
    all_open_indexes = {
        each_match.start()
        for each_match in openings.UNRESOLVED_EXPANSION_PATTERN.finditer(submitted)
    } - all_read_indexes
    if all_open_indexes:
        all_live_indexes = _live_indexes(submitted, command, body_word)
        if all_live_indexes is None or all_open_indexes & all_live_indexes:
            return None
    body_pieces = []
    end_of_last_part = 0
    for each_start, each_end, each_text in all_parts:
        body_pieces += [
            submitted[end_of_last_part:each_start],
            _without_trailing_line_ends(each_text or ""),
        ]
        end_of_last_part = each_end
    return "".join([*body_pieces, submitted[end_of_last_part:]])


def _dispatch_inputs(all_arguments: list[str], folder: str | None) -> dict[str, str]:
    all_paths = (
        openings.DISPATCH_PATH_PATTERN.search(unquoted_token(each)) for each in all_arguments
    )
    dispatch_path = next(filter(None, all_paths), None)
    input_name = dedupe.option_value(all_arguments, openings.ALL_INPUT_OPTIONS)
    if dispatch_path is None or not input_name or input_name == openings.STANDARD_INPUT_NAME:
        return {}
    input_file = Path(folder or "", os.path.expanduser(input_name))
    try:
        all_request_fields = json.loads(input_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    all_inputs = all_request_fields.get("inputs") if isinstance(all_request_fields, dict) else None
    if not isinstance(all_inputs, dict):
        return {}
    text_by_input = {each: value for each, value in all_inputs.items() if isinstance(value, str)}
    return {**text_by_input, "repo": dispatch_path.group(1)}


def workflow_opening(command: str, folder: str | None) -> dict[str, str] | None:
    """Return the inputs of the first workflow run when they name a head and a title.

    ::

        gh workflow run <file> -f head=h -f title=t                    -> those inputs
        gh workflow run <file> -R o/r -f head=h -f title=t             -> those inputs, repo o/r
        gh workflow run <file> -R x/y -R o/r -f head=h -f title=t      -> repo o/r, the last one
        gh api -X POST repos/o/r/actions/workflows/<file>/dispatches
            --input request.json                                       -> its inputs, repo o/r
        either one whose inputs name no head or no title               -> None
    """
    all_run_words = list(_first_run_arguments(command) or ())
    all_inputs = [
        openings.FIELD_OPTION_PATTERN.sub("", each_word).split("=", 1)
        for each_word in all_run_words
    ]
    text_by_input = {each_input[0]: each_input[-1] for each_input in all_inputs}
    all_repository_indexes = [
        each_index
        for each_index, each_word in enumerate(all_run_words)
        if each_word.partition("=")[0] in ALL_REPOSITORY_OPTIONS
    ]
    last_repository_words = (
        all_run_words[all_repository_indexes[-1] :] if all_repository_indexes else []
    )
    run_repository = _repository_name(
        dedupe.option_value(last_repository_words, ALL_REPOSITORY_OPTIONS) or ""
    )
    if text_by_input and run_repository:
        text_by_input = {"repo": run_repository, **text_by_input}
    if not text_by_input:
        all_calls = dedupe.all_pull_request_argument_lists(command, openings.ALL_API_WORDS, "")
        all_dispatches = (_dispatch_inputs(each, folder) for each in all_calls)
        text_by_input = next(filter(None, all_dispatches), {})
    return text_by_input if text_by_input.keys() >= openings.ALL_OPENING_INPUT_NAMES else None


@dataclass(frozen=True)
class _BodyField:
    """One body field of a workflow run: whether gh reads it as a typed field, its text, and its word's place."""

    is_typed: bool
    value: str
    index: int


@lru_cache(maxsize=1)
def _first_quoted_run(
    command: str,
) -> tuple[tuple[str, ...], tuple[str, ...], str, ScriptQuoting] | None:
    """Return the first workflow run's words, arguments, script and quoting, parsed once."""
    for each_text, each_quoting in _script_texts(command):
        all_line_words = (each_words for _, each_words in _command_lines(each_text, True))
        all_runs = dedupe.all_quoted_line_argument_lists(
            all_line_words, openings.ALL_WORKFLOW_RUN_WORDS
        )
        first_run = next(all_runs, None)
        if first_run is not None:
            return first_run[0], tuple(first_run[1]), each_text, each_quoting
    return None


def _first_run_arguments(command: str) -> tuple[str, ...] | None:
    """Return the words after the first workflow run with their shell quotes removed, or None."""
    quoted_run = _first_quoted_run(command)
    if quoted_run is not None:
        return quoted_run[1]
    all_runs = dedupe.all_pull_request_argument_lists(command, openings.ALL_WORKFLOW_RUN_WORDS, "")
    line_run = next(all_runs, None)
    return None if line_run is None else tuple(unquoted_token(each_word) for each_word in line_run)


def _run_words(command: str) -> tuple[str, ...]:
    all_arguments = _first_run_arguments(command) or ()
    return (openings.GH_PROGRAM, *openings.ALL_WORKFLOW_RUN_WORDS, *all_arguments)


def _effective_body_field(command: str) -> _BodyField | None:
    """Return the body field gh sends: the last typed one, else the last raw one.

    ::

        -F body=@a.md -F body=@b.md   -> the field with @b.md
        -F body=@notes.md -f body=x   -> the field with @notes.md, as gh reads raw fields first
        -f body=x                     -> the field with x
    """
    all_words = list(_run_words(command))
    all_body_fields = [
        _BodyField(each_is_typed, each_value, each_index)
        for each_is_typed, each_value, each_index in _all_field_values(all_words)
        if each_value.split("=", 1)[0] == openings.BODY_INPUT_NAME
    ]
    all_typed_fields = [each_field for each_field in all_body_fields if each_field.is_typed]
    return next(reversed(all_typed_fields or all_body_fields), None)


def workflow_body_text(command: str) -> str | None:
    """Return the body text the workflow run's effective body field gives, or None when it sets none."""
    body_field = _effective_body_field(command)
    return body_field.value.split("=", 1)[1] if body_field else None


def workflow_body_word(command: str) -> BodyWord | None:
    """Return the word of the workflow run's effective body field, or None when none sets the body."""
    body_field = _effective_body_field(command)
    if not body_field:
        return None
    run_words = _run_words(command)
    quoted_run = _first_quoted_run(command)
    if quoted_run is None:
        return BodyWord(run_words, body_field.index)
    all_segment_words, _, script, quoting = quoted_run
    body_word = run_words[body_field.index]
    all_places = [each for each, word in enumerate(all_segment_words) if word == body_word]
    later_twins = run_words[body_field.index + 1 :].count(body_word)
    return BodyWord(
        all_segment_words,
        all_places[-1 - later_twins],
        script if quoting is ScriptQuoting.OWN else None,
        quoting is ScriptQuoting.OUTER,
        True,
        script if quoting is ScriptQuoting.OUTER else None,
        quoting is ScriptQuoting.MIXED,
    )


def _option_word_index(all_words: list[str], all_option_names: frozenset[str]) -> int | None:
    for each_index, each_word in enumerate(all_words):
        option_name, separator, _ = each_word.partition("=")
        if option_name not in all_option_names:
            continue
        if separator:
            return each_index
        return each_index + 1 if each_index + 1 < len(all_words) else None
    return None


def _all_field_values(all_words: list[str]) -> Iterator[tuple[bool, str, int]]:
    for each_index, each_word in enumerate(all_words):
        for each_spelling, each_is_typed in openings.ALL_FIELD_SPELLING_TYPES.items():
            if each_word == each_spelling and each_index + 1 < len(all_words):
                yield each_is_typed, all_words[each_index + 1], each_index + 1
            elif each_word.startswith(each_spelling + "=") and each_spelling.startswith(
                openings.LONG_OPTION_PREFIX
            ):
                yield each_is_typed, each_word.removeprefix(each_spelling + "="), each_index
            elif (
                each_word != each_spelling
                and each_word.startswith(each_spelling)
                and len(each_spelling) == openings.SHORT_OPTION_WIDTH
            ):
                yield (
                    each_is_typed,
                    each_word.removeprefix(each_spelling).removeprefix("="),
                    each_index,
                )


def workflow_body_file(command: str) -> str | None:
    """Return the file a workflow run's effective body field reads, or None when it reads none.

    ::

        gh workflow run <file> -F body=@notes.md                  -> "notes.md"
        gh workflow run <file> -f body=@notes.md                  -> None, gh sends "@notes.md"
        gh workflow run <file> -F body=@a.md -F body=@b.md        -> "b.md", the field gh keeps
        gh workflow run <file> -F body=@notes.md -f body=x        -> "notes.md", typed fields win
    """
    body_field = _effective_body_field(command)
    if (
        body_field
        and body_field.is_typed
        and body_field.value.startswith(openings.BODY_FILE_INPUT_PREFIX)
    ):
        return body_field.value.removeprefix(openings.BODY_FILE_INPUT_PREFIX)
    return None


def _opening(
    all_fields: Mapping[str, object],
    folder: str | None,
    command: str,
    body_file: str | None,
    body_word: BodyWord | None,
) -> Opening:
    all_repository_names = (all_fields.get("owner"), all_fields.get("repo"))
    base, head, title = (
        "" if command and openings.EXPANSION_PATTERN.match(each_text) else each_text
        for each_text in (str(all_fields.get(each) or "") for each in openings.ALL_FIELD_NAMES)
    )
    body: str | None = str(all_fields.get("body") or "")
    if body_file is not None:
        body = _file_text(body_file, folder, command)
    elif command and body:
        body = resolved_body(body, folder, command, body_word)
    return Opening(
        repository=openings.NAME_SEPARATOR.join(str(each) for each in all_repository_names if each),
        base=base,
        head=head,
        title=title,
        body=body or "",
        folder=folder,
        is_body_read=body is not None,
        is_head_read=bool(head) or not all_fields.get("head"),
    )


def _merge_base_setting(head: str, folder: str | None) -> str:
    branch = head.rpartition(openings.HEAD_OWNER_SEPARATOR)[2]
    branch = branch or (read(openings.ALL_CURRENT_BRANCH_WORDS, folder, None) or "").strip()
    if not branch:
        return ""
    setting = MERGE_BASE_SETTING_TEMPLATE.format(branch=branch)
    return (read(("git", *ALL_MERGE_BASE_READ_ARGUMENTS, setting), folder, None) or "").strip()


def opening_from_words(
    all_words: list[str],
    folder: str | None,
    command: str,
    all_command_words: tuple[str, ...] = (),
    exported_repository: str = "",
) -> Opening:
    """Return the pull request the options of one create name.

    The last ``--repo``, ``--head`` or ``--base`` counts, as gh reads them. With no
    ``--repo``, the repository is the exported ``GH_REPO``.
    With no ``--base``, the base is the head branch's ``gh-merge-base`` setting, as gh reads it.
    A ``--body-file`` is read here alone, so a tool or workflow field never names a local file.
    """
    head = last_option_value(all_words, "--head", "H")
    base = last_option_value(all_words, "--base", "B")
    repository = last_option_value(all_words, "--repo", "R") or exported_repository
    all_fields = {
        "repo": _repository_name(repository),
        "base": base or _merge_base_setting(head, folder),
        "head": head,
        "title": dedupe.title_from_arguments(all_words),
        "body": dedupe.option_value(all_words, ALL_BODY_OPTIONS),
    }
    body_file = dedupe.option_value(all_words, ALL_BODY_FILE_OPTIONS)
    body_index = _option_word_index(all_words, ALL_BODY_OPTIONS)
    body_word = None
    if body_index is not None:
        leading_words = tuple(all_words[: body_index + 1])
        all_starts = [
            each_start
            for each_start in range(len(all_command_words) - len(leading_words) + 1)
            if all_command_words[each_start : each_start + len(leading_words)] == leading_words
        ]
        if all_starts:
            body_word = BodyWord(all_command_words, all_starts[-1] + body_index)
    opening = _opening(all_fields, folder, command, body_file, body_word)
    if _is_home_lost(command):
        return replace(opening, body="", is_body_read=False)
    return opening


def _is_home_lost(command: str) -> bool:
    """Return whether the command rewrites the home folder and also has a step that reads it."""
    all_command_text = openings.WORD_QUOTING_PATTERN.sub(
        "", command.replace(openings.LINE_CONTINUATION, "")
    )
    return (
        openings.HOME_WRITE_PATTERN.search(all_command_text) is not None
        and openings.HOME_USE_PATTERN.search(all_command_text) is not None
    )


def _unread_dispatch(command: str, folder: str | None) -> Opening | None:
    """Return an unread opening for a file dispatch made after the home folder moved, or None."""
    if not _is_home_lost(command):
        return None
    for each_call in dedupe.all_pull_request_argument_lists(command, openings.ALL_API_WORDS, ""):
        all_paths = (
            openings.DISPATCH_PATH_PATTERN.search(unquoted_token(each)) for each in each_call
        )
        dispatch_path = next(filter(None, all_paths), None)
        if dispatch_path and dedupe.option_value(each_call, openings.ALL_INPUT_OPTIONS):
            unread = _opening({"repo": dispatch_path.group(1)}, folder, "", None, None)
            return replace(unread, is_body_read=False, is_pushed=True)
    return None


def _repository_name(repository_value: str) -> str:
    """Return a repository option value as gh reads it, with a github.com host dropped.

    ::

        "o/r"             -> "o/r"
        "github.com/o/r"  -> "o/r"
        "ghe.corp/o/r"    -> "ghe.corp/o/r"
        "notaslug"        -> "notaslug"
    """
    named = dedupe.named_repository(repository_value)
    all_parts = repository_value.split(openings.NAME_SEPARATOR)
    host = all_parts[-3] if len(all_parts) > 2 else ""
    if named is None or host.casefold() not in {"", openings.GITHUB_HOST}:
        return repository_value
    return openings.NAME_SEPARATOR.join(named)


def moves_branch(command: str) -> bool:
    """Return whether a shell command commits or checks out a branch, outside quoted text."""
    return any(
        openings.BRANCH_MOVE_PATTERN.match(
            shlex.join((program, *git_subcommand_tokens(all_arguments)))
        )
        for each_line in quote_aware_lines(command) or []
        for each_segment, _ in segments_with_following_operator(
            operator_aware_tokens(each_line, True) or []
        )
        for program, all_arguments in [segment_program_and_arguments(each_segment)]
    )


def all_openings(all_payload_fields: Mapping[str, object]) -> Iterator[Opening]:
    """Yield each pull request one tool call opens.

    ::

        gh pr create, gh pr new, pull_request.py create  -> one for each, in its own folder
        git commit -m x && gh pr create                  -> one, with is_readable False
        gh workflow run <file> -f head=h -f title=t      -> one, from the inputs, is_pushed True
        gh api .../workflows/<file>/dispatches --input f -> one, from the inputs in f, is_pushed True
        a create_pull_request tool                       -> one, from its fields, is_pushed True
        gh pr create --help, or any other command        -> nothing
        any of these from a plain folder, naming o/r and h -> in the worktree on h of o/r

    Args:
        all_payload_fields: The parsed PreToolUse input.
    """
    working_directory = all_payload_fields.get("cwd")
    folder = working_directory if isinstance(working_directory, str) else None
    command = normalized_command(all_payload_fields)
    tool_fields = dedupe.create_tool_fields(all_payload_fields)
    all_fields = tool_fields or workflow_opening(command, folder)
    unread_dispatch = None if tool_fields else _unread_dispatch(command, folder)
    if unread_dispatch is not None:
        yield unread_dispatch
    elif all_fields:
        is_run = not tool_fields and _first_run_arguments(command) is not None
        body_file = workflow_body_file(command) if is_run else None
        body_word = workflow_body_word(command) if is_run else None
        shell_command = command if is_run else ""
        body_text = workflow_body_text(command) if is_run else None
        if body_text is not None:
            all_fields = {**all_fields, openings.BODY_INPUT_NAME: body_text}
        run_opening = _opening(all_fields, folder, shell_command, body_file, body_word)
        submitted_body = str(all_fields.get(openings.BODY_INPUT_NAME) or "")
        is_relative_read = (
            _reads_a_relative_file(submitted_body)
            and (
                run_opening.body != submitted_body
                or _has_live_read(submitted_body, command, body_word)
            )
            if body_file is None
            else openings.TYPED_FIXED_PATH_PATTERN.match(body_file) is None
        )
        is_read_by_outer_shell = (
            body_file is None and body_word is not None and body_word.is_expanded_outside
        )
        is_home_lost = not tool_fields and _is_home_lost(command)
        if is_home_lost or (
            is_run and is_relative_read and _may_move_folder(command, is_read_by_outer_shell)
        ):
            run_opening = replace(run_opening, body="", is_body_read=False)
        yield opening_in_head_worktree(replace(run_opening, is_pushed=True))
    all_creates = [
        each_create
        for each_create in all_placed_creates(command, folder)
        if each_create.is_folder_followed
        and openings.ALL_HELP_OPTIONS.isdisjoint(each_create.all_arguments)
    ]
    for each_create in all_creates:
        opening = opening_from_words(
            list(each_create.all_arguments),
            each_create.folder,
            command,
            each_create.all_command_words,
            each_create.exported_repository,
        )
        is_readable = each_create.is_head_settled or not moves_branch(command)
        yield opening_in_head_worktree(replace(opening, is_readable=is_readable))


def _origin_repository(folder: str) -> str:
    origin_url = (read(size.ALL_ORIGIN_URL_WORDS, folder, None) or "").strip()
    match = size.GITHUB_REMOTE_PATTERN.fullmatch(origin_url)
    return match.group("repository").casefold() if match else ""


def _worktree_identity(folder: str) -> tuple[str, str, str] | None:
    all_lines = (read(size.ALL_WORKTREE_IDENTITY_WORDS, folder, None) or "").splitlines()
    if len(all_lines) != size.WORKTREE_IDENTITY_LINE_COUNT:
        return None
    top_folder, common_folder, head_ref = all_lines
    return str(Path(top_folder).resolve()), str(Path(common_folder).resolve()), head_ref


def _listed_worktree(folder: str, branch: str) -> str:
    listing = read(size.ALL_WORKTREE_LIST_WORDS, folder, None) or ""
    for each_record in listing.split(size.RECORD_END):
        all_fields = each_record.split(size.FIELD_END)
        if size.WORKTREE_BRANCH_PREFIX + branch in all_fields:
            return all_fields[0].removeprefix(size.WORKTREE_PATH_PREFIX)
    return ""


def _candidate_roots(folder: str | None) -> Iterator[str]:
    hook_folder = str(Path(__file__).resolve().parent)
    hook_checkout = (read(size.ALL_TOP_FOLDER_WORDS, hook_folder, None) or "").strip()
    if hook_checkout:
        yield hook_checkout
    if folder is None:
        return
    try:
        all_children = sorted(Path(folder).iterdir())
    except OSError:
        return
    for each_child in all_children:
        if not each_child.name.startswith(size.HIDDEN_NAME_PREFIX) and _is_open_folder(each_child):
            yield str(each_child)


def _is_open_folder(child: Path) -> bool:
    try:
        return child.is_dir()
    except OSError:
        return False


def _head_worktree(repository: str, branch: str, folder: str | None) -> str | None:
    head_ref = size.BRANCH_REF_PREFIX + branch
    all_searched_common_folders: list[str] = []
    for each_root in _candidate_roots(folder):
        if _origin_repository(each_root) != repository:
            continue
        identity = _worktree_identity(each_root)
        if identity is None:
            continue
        top_folder, common_folder, root_head_ref = identity
        if root_head_ref == head_ref:
            return top_folder
        if common_folder in all_searched_common_folders:
            continue
        all_searched_common_folders.append(common_folder)
        worktree = _listed_worktree(each_root, branch)
        if not worktree:
            continue
        worktree_identity = _worktree_identity(worktree)
        if worktree_identity == (str(Path(worktree).resolve()), common_folder, head_ref):
            return worktree
    return None


def opening_in_head_worktree(opening: Opening) -> Opening:
    """Return the opening with its folder set to the worktree on its head, when its folder is no checkout.

    Any opening run from a folder outside any checkout, a workflow dispatch or a create,
    can name a repository and a head branch. The worktree of that repository on that
    branch is the one to measure::

        cwd a plain folder, --repo o/r, head h
            -> the worktree on h of the checkout whose origin is o/r
        cwd a checkout                              -> the opening as it is
        no --repo, no head, or head x:h for o/r     -> the opening as it is
        no worktree on h, or only one of a fork     -> the opening as it is

    The candidates, in order, are the hook's own checkout, then the folders inside the
    call's folder, hidden ones skipped. Each counts only when its ``origin`` is the named
    repository. A candidate on the head branch is the answer; otherwise its worktree list
    names the worktree on that branch, and that worktree must share its git folder.

    Args:
        opening: The pull request the call opens.
    """
    named = dedupe.named_repository(opening.repository)
    owner, _, branch = opening.head.rpartition(openings.HEAD_OWNER_SEPARATOR)
    if named is None or not branch or (owner and owner.casefold() != named[0].casefold()):
        return opening
    if read(size.ALL_TOP_FOLDER_WORDS, opening.folder, None) is not None:
        return opening
    worktree = _head_worktree(
        openings.NAME_SEPARATOR.join(named).casefold(), branch, opening.folder
    )
    return opening if worktree is None else replace(opening, folder=worktree)


def base_remote(opening: Opening) -> str:
    remote_text = read(openings.ALL_REMOTE_WORDS, opening.folder, None) or ""
    named = dedupe.named_repository(opening.repository)
    remote_end = openings.NAME_SEPARATOR.join(named) if named else opening.repository
    all_matches = (
        each_line.split(".")[1]
        for each_line in openings.URL_END_PATTERN.sub("", remote_text).splitlines()
        if each_line.lower().endswith(remote_end.lower() or openings.GH_DEFAULT_REMOTE_END)
    )
    return next(all_matches, "" if opening.repository else openings.ORIGIN_REMOTE)


def _open_request(opening: Opening, remote: str, branch: str) -> OpenRequest:
    remote_url = (
        read((*openings.ALL_REMOTE_URL_WORDS, remote), opening.folder, None) or ""
    ).strip()
    repository = opening.repository or openings.URL_END_PATTERN.sub("", remote_url)
    owner, repo = dedupe.named_repository(repository) or ("", "")
    setting_branch = None
    if not opening.base and not opening.is_pushed:
        setting_branch = (
            branch or (read(openings.ALL_CURRENT_BRANCH_WORDS, opening.folder, None) or "").strip()
        )
    return OpenRequest(
        owner=owner,
        repo=repo,
        head=None,
        folder=opening.folder,
        base=opening.base or None,
        base_setting_branch=setting_branch or None,
    )


def comparison_against_base(
    opening: Opening, all_diff_words: Iterable[str], pushed_commit: str | None = None
) -> Comparison | None:
    """Return the first nonempty ``git diff`` of the pull request, or None when git can read none.

    ::

        a range git reads, with changes        -> that diff
        every readable range prints nothing    -> an empty diff
        no remote for the target, no range     -> None

    A pull request GitHub opens compares the pushed ``<remote>/<branch>`` alone.

    Args:
        opening: The pull request.
        all_diff_words: The diff command without its range.
        pushed_commit: The commit GitHub holds for the head, read in place of the tracking ref.
    """
    remote = base_remote(opening)
    if not remote:
        return None
    branch = opening.head.rpartition(openings.HEAD_OWNER_SEPARATOR)[2]
    all_bases = [opening.base] if opening.base else openings.ALL_DEFAULT_BASES
    all_heads = [branch, f"{openings.ORIGIN_REMOTE}/{branch}"] if branch else ["HEAD"]
    if pushed_commit:
        is_forked = openings.HEAD_OWNER_SEPARATOR in opening.head
        verify_words = (*owning.ALL_VERIFY_COMMIT_WORDS, pushed_commit + owning.COMMIT_SUFFIX)
        is_local = read(verify_words, opening.folder, None) is not None
        all_heads = [pushed_commit] if is_forked or is_local else [f"{remote}/{branch}"]
    elif opening.is_pushed:
        all_heads = [f"{remote}/{branch}"] if branch else []
    empty_comparison = None
    for each_base, each_head in product(all_bases, all_heads):
        commit_range = f"{remote}/{each_base}...{each_head}"
        diff = read((*all_diff_words, commit_range, "--"), opening.folder, None)
        if diff:
            return Comparison(diff, each_head)
        if diff is not None and empty_comparison is None:
            empty_comparison = Comparison(diff, each_head)
    return empty_comparison


def diff_against_base(opening: Opening, all_diff_words: Iterable[str]) -> str | None:
    """Return the change git prints against the base, or None when git can read no range.

    Each head is diffed against the GitHub base tip first, and the first diff that is not
    empty is the change. When git read a tip range and every one was empty, the change is "".
    Only when git reads no tip range do the local fallback bases count, by the same rule.

    ::

        a base named, or the head branch's gh-merge-base, or the default -> its tip on GitHub
        a workflow or GitHub tool opening -> the head tip GitHub holds, in the fork a user:branch names
        a shell create                    -> the local head branch, then origin/<branch>

    Args:
        opening: The pull request.
        all_diff_words: The diff command without its range.
    """
    branch = opening.head.rpartition(openings.HEAD_OWNER_SEPARATOR)[2]
    remote = base_remote(opening)
    request = _open_request(opening, remote, branch)
    all_names = [opening.base] if opening.base else openings.ALL_DEFAULT_BASES
    tip = base_tip(request)
    all_fallback_bases = [f"{remote}/{each}" for each in all_names]
    all_heads = [branch, f"{openings.ORIGIN_REMOTE}/{branch}"] if branch else ["HEAD"]
    if opening.is_pushed:
        tool_call = ToolOpenCall(
            owner=request.owner,
            repo=request.repo,
            branch=opening.head or None,
            folder=opening.folder,
        )
        pushed_head = open_request_for(tool_call).head if opening.head else None
        all_heads = [pushed_head] if pushed_head else []
    all_tip_ranges = [f"{tip}...{each_head}" for each_head in all_heads] if tip else []
    tip_change = _first_change(all_tip_ranges, all_diff_words, opening.folder)
    if tip_change is not None:
        return tip_change
    all_fallback_ranges = (
        f"{base}...{head}" for base, head in product(all_fallback_bases, all_heads)
    )
    return _first_change(all_fallback_ranges, all_diff_words, opening.folder)


def _first_change(
    all_ranges: Iterable[str], all_diff_words: Iterable[str], folder: str | None
) -> str | None:
    is_read = False
    for each_range in all_ranges:
        diff = read((*all_diff_words, each_range, "--"), folder, None)
        if diff:
            return diff
        is_read = is_read or diff is not None
    return "" if is_read else None


def pushed_commit_of(opening: Opening) -> str | None:
    """Return the commit GitHub holds for a pushed opening's head, or None when none is read.

    A ``user:branch`` head is read in the fork of ``user``.

    Args:
        opening: The pull request.
    """
    if not (opening.is_pushed and opening.head):
        return None
    branch = opening.head.rpartition(openings.HEAD_OWNER_SEPARATOR)[2]
    request = _open_request(opening, base_remote(opening), branch)
    tool_call = ToolOpenCall(
        owner=request.owner, repo=request.repo, branch=opening.head, folder=opening.folder
    )
    pushed_request = open_request_for(tool_call)
    is_forked = openings.HEAD_OWNER_SEPARATOR in opening.head
    if is_forked and not pushed_request.is_head_read_on_github:
        return None
    return pushed_request.head


def repository_owner_of(opening: Opening) -> str:
    """Return who owns the repository a pull request opens on, or "" when git names none.

    Args:
        opening: The pull request.
    """
    branch = opening.head.rpartition(openings.HEAD_OWNER_SEPARATOR)[2]
    return _open_request(opening, base_remote(opening), branch).owner
