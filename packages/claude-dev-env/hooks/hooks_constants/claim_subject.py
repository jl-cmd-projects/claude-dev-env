"""Decide whether a hedged claim is about what a call changes.

A claim is linked to a call when its sentence shares a word with the subject of the
call: the arguments of a writing shell command, or the whole input of another tool::

    The lock was probably left behind.      + rm repo/index.lock       -> linked
    Their retry probably never triggers.    + git reset --hard origin  -> not linked
    The build files are probably stale.     + ls build | xargs rm      -> linked, by the whole command
"""

from __future__ import annotations

from pathlib import PureWindowsPath

from hooks_constants.shell_command_mutation import all_shell_write_subjects
from hooks_constants.verify_before_acting_constants import (
    ALL_SHELL_TOOL_NAMES,
    COMMAND_KEY,
    COMMON_WORD_PATTERN,
    DISCARDED_OUTPUT_PATTERN,
    GLOB_CHARACTER,
    HEDGE_PATTERN,
    OPTION_PREFIX,
    OPTION_VALUE_SEPARATOR,
    PLURAL_ENDING_PATTERN,
    REDIRECTION_TARGET_QUOTES,
    ROOTED_PATH_PATTERN,
    SENTENCE_BREAK_PATTERN,
    SUBJECT_WORD_PATTERN,
    WORD_SEPARATOR,
)

__all__ = ["linked_reasoning"]


def _words(text: str) -> set[str]:
    """Return the words that tell one subject from another, with the ending a plural changes cut off."""
    return {
        PLURAL_ENDING_PATTERN.sub("", each_word)
        for each_word in SUBJECT_WORD_PATTERN.findall(HEDGE_PATTERN.sub(WORD_SEPARATOR, text).lower())
        if not COMMON_WORD_PATTERN.fullmatch(each_word)
    }


def _token_words(token: str) -> set[str]:
    """Return the words of an argument, or of the value attached to an option.

    A path gives its last name, its numbers and the folder of a glob.
    """
    if token.startswith(OPTION_PREFIX):
        token = token.partition(OPTION_VALUE_SEPARATOR)[2]
    argument = token.strip(REDIRECTION_TARGET_QUOTES)
    if ROOTED_PATH_PATTERN.match(argument) or not any(map(str.isspace, argument)):
        path = PureWindowsPath(argument)
        all_plain_names = [each_name for each_name in path.parts if GLOB_CHARACTER not in each_name]
        return _words("\n".join([path.name, *all_plain_names[-1:], *filter(str.isdecimal, path.parts)]))
    return _words(argument)


def _subject_words(tool_name: str, all_input_fields: dict[str, object]) -> set[str]:
    """Return the words of what the call changes, or of the whole command when the writer names none."""
    command = all_input_fields.get(COMMAND_KEY)
    if tool_name not in ALL_SHELL_TOOL_NAMES or not isinstance(command, str):
        return _words("\n".join(map(str, all_input_fields.values())))
    command = DISCARDED_OUTPUT_PATTERN.sub(WORD_SEPARATOR, command)
    all_written_words = {
        each_word
        for each_subject in all_shell_write_subjects(command)
        for each_token in each_subject
        for each_word in _token_words(each_token)
    }
    return all_written_words or _words(command)


def linked_reasoning(reasoning: str, tool_name: str, all_input_fields: dict[str, object]) -> str:
    """Return the sentences that share a word with what the call changes."""
    all_subject_words = _subject_words(tool_name, all_input_fields)
    return WORD_SEPARATOR.join(
        each_sentence
        for each_sentence in SENTENCE_BREAK_PATTERN.split(reasoning)
        if all_subject_words & _words(each_sentence)
    )
