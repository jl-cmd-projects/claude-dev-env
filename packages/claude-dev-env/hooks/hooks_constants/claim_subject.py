"""Decide whether a hedged claim is about what a call changes.

A claim is linked to a call when its sentence shares a word with the subject of the
call: the arguments of a writing shell command, or the whole input of another tool::

    The lock was probably left behind.      + rm repo/index.lock       -> linked
    Their retry probably never triggers.    + git reset --hard origin  -> not linked
    The cache is probably stale.            + rm "$1"                  -> linked, no word to compare
"""

from __future__ import annotations

from hooks_constants.shell_command_mutation import all_shell_write_subjects
from hooks_constants.verify_before_acting_constants import (
    ALL_SHELL_TOOL_NAMES,
    COMMAND_KEY,
    COMMON_WORD_PATTERN,
    GLOB_CHARACTER,
    OPTION_PREFIX,
    PATH_SEPARATOR_PATTERN,
    PLURAL_ENDING,
    REDIRECTION_TARGET_QUOTES,
    ROOTED_PATH_PATTERN,
    SENTENCE_BREAK_PATTERN,
    SENTENCE_JOINER,
    SUBJECT_WORD_PATTERN,
)

__all__ = ["linked_reasoning"]


def _words(text: str) -> set[str]:
    return {
        each_word.removesuffix(PLURAL_ENDING)
        for each_word in SUBJECT_WORD_PATTERN.findall(text.lower())
        if not COMMON_WORD_PATTERN.fullmatch(each_word)
    }


def _token_words(token: str) -> set[str]:
    """Return the words of an argument. A path gives its last name, its numbers and a glob's folder."""
    if token.startswith(OPTION_PREFIX):
        return set()
    argument = token.strip(REDIRECTION_TARGET_QUOTES)
    if ROOTED_PATH_PATTERN.match(argument) or not any(map(str.isspace, argument)):
        all_names = PATH_SEPARATOR_PATTERN.split(argument.rstrip("/\\"))
        all_plain_names = [each_name for each_name in all_names if GLOB_CHARACTER not in each_name]
        return _words("\n".join([all_names[-1], *all_plain_names[-1:], *filter(str.isdecimal, all_names)]))
    return _words(argument)


def _subject_words(tool_name: str, all_input_fields: dict[str, object]) -> set[str]:
    command = all_input_fields.get(COMMAND_KEY)
    if tool_name not in ALL_SHELL_TOOL_NAMES or not isinstance(command, str):
        return _words("\n".join(map(str, all_input_fields.values())))
    return {
        each_word
        for each_subject in all_shell_write_subjects(command)
        for each_token in each_subject
        for each_word in _token_words(each_token)
    }


def linked_reasoning(reasoning: str, tool_name: str, all_input_fields: dict[str, object]) -> str:
    """Return the sentences that name what the call changes, or all of them when it names no word."""
    all_subject_words = _subject_words(tool_name, all_input_fields)
    if not all_subject_words:
        return reasoning
    return SENTENCE_JOINER.join(
        each_sentence
        for each_sentence in SENTENCE_BREAK_PATTERN.split(reasoning)
        if all_subject_words & _words(each_sentence)
    )
