"""Decide whether a hedged claim is about what a call changes.

A claim is linked to a call when its sentence shares a word with the subject of the
call: the arguments of a writing shell command, or the whole input of another tool::

    The lock was probably left behind.      + rm repo/index.lock       -> linked
    Their retry probably never triggers.    + git reset --hard origin  -> not linked
    The build files are probably stale.     + ls build | xargs rm      -> linked, by the whole command
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from pathlib import PureWindowsPath

from hooks_constants.shell_command_mutation import all_shell_write_subjects
from hooks_constants.verify_before_acting_constants import (
    ALL_SHELL_TOOL_NAMES,
    COMMAND_KEY,
    COMMON_WORD_PATTERN,
    DISCARDED_OUTPUT_PATTERN,
    GLOB_CHARACTER,
    HEDGE_PATTERN,
    OPTION_NAME_PATTERN,
    PATH_LIST_SEPARATOR,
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


def _path_words(text: str) -> set[str]:
    """Return the words of a path's last name, its numbers and the folder of a glob."""
    path = PureWindowsPath(text)
    all_plain_names = [each_name for each_name in path.parts if GLOB_CHARACTER not in each_name]
    return _words("\n".join([path.name, *all_plain_names[-1:], *filter(str.isdecimal, path.parts)]))


def _token_words(token: str) -> set[str]:
    """Return the words of a text, or of each path when the text is a path or a list of paths."""
    argument = token.strip(REDIRECTION_TARGET_QUOTES)
    if ROOTED_PATH_PATTERN.match(argument) or not any(map(str.isspace, argument)):
        return set().union(*map(_path_words, argument.split(PATH_LIST_SEPARATOR)))
    return _words(argument)


def _input_texts(field_value: object) -> Iterator[str]:
    """Yield each value in a tool's input as text, at any depth, without the field names."""
    if isinstance(field_value, dict):
        field_value = list(field_value.values())
    if isinstance(field_value, list):
        for each_value in field_value:
            yield from _input_texts(each_value)
    else:
        yield str(field_value)


def _subject_words(tool_name: str, all_input_fields: dict[str, object]) -> set[str]:
    """Return the words of what the call changes, or of the whole command when the writer names none."""
    command = str(all_input_fields.get(COMMAND_KEY, ""))
    if tool_name in ALL_SHELL_TOOL_NAMES:
        command = DISCARDED_OUTPUT_PATTERN.sub(WORD_SEPARATOR, command)
        all_texts = [
            OPTION_NAME_PATTERN.sub("", each)
            for each in itertools.chain.from_iterable(all_shell_write_subjects(command))
        ]
    else:
        all_texts = list(_input_texts(all_input_fields))
    return set().union(*map(_token_words, all_texts)) or _words(command)


def linked_reasoning(reasoning: str, tool_name: str, all_input_fields: dict[str, object]) -> str:
    """Return the sentences that share a word with what the call changes."""
    all_subject_words = _subject_words(tool_name, all_input_fields)
    return WORD_SEPARATOR.join(
        each_sentence
        for each_sentence in SENTENCE_BREAK_PATTERN.split(reasoning)
        if all_subject_words & _words(each_sentence)
    )
