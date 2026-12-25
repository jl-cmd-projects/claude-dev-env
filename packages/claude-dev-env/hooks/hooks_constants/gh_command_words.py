"""Read the command words and the standalone options of a ``gh`` call.

::

    gh -R o/r pr list --web          words ["pr", "list"], options ["-R", "--web"]
    gh api -X POST graphql           words ["api", "graphql"], options ["-X"]
    gh pr merge 12 --body -h         words ["pr", "merge", "12"], options ["--body"]

An option's separate value is neither a word nor an option, so a value that
looks like a flag, such as the ``-h`` body above, reads as text.
"""

from __future__ import annotations

from itertools import pairwise

from hooks_constants.gh_api_budget_gate_constants import (
    ALL_GH_API_METHOD_OPTIONS,
    GH_API_SHORT_METHOD_OPTION,
    GH_SHORT_OPTION_LENGTH,
)
from hooks_constants.gh_command_words_constants import (
    ALL_GH_OPTIONS_WITH_A_VALUE,
    GH_OPTION_PREFIX,
    GH_OPTION_VALUE_SEPARATOR,
)
from hooks_constants.pytest_invocation import unquoted_token

__all__ = ["gh_api_method", "gh_command_words", "gh_command_words_and_options"]


def gh_api_method(all_gh_arguments: list[str]) -> str | None:
    """Return the HTTP method a ``gh api`` call sends, uppercased, or None when it names none.

    ::

        gh api -X POST repos/o/r/pulls -X GET     GET, since gh keeps the last method

    Args:
        all_gh_arguments: The tokens after the ``gh`` program name.
    """
    all_unquoted_arguments = [unquoted_token(each) for each in all_gh_arguments]
    method: str | None = None
    for each_previous_argument, each_argument in pairwise(["", *all_unquoted_arguments]):
        if each_previous_argument in ALL_GH_API_METHOD_OPTIONS:
            method = each_argument.upper()
            continue
        option, separator, attached_method = each_argument.partition(GH_OPTION_VALUE_SEPARATOR)
        if option in ALL_GH_API_METHOD_OPTIONS and separator:
            method = attached_method.upper()
            continue
        is_glued_short_method = each_argument.startswith(GH_API_SHORT_METHOD_OPTION)
        if is_glued_short_method and len(each_argument) > GH_SHORT_OPTION_LENGTH:
            method = each_argument[GH_SHORT_OPTION_LENGTH:].upper()
    return method


def gh_command_words_and_options(all_arguments: list[str]) -> tuple[list[str], list[str]]:
    """Return the command words and the option names in one pass.

    Each option's separate value is skipped, and an option name drops any
    ``=value`` part.

    Args:
        all_arguments: The tokens after the ``gh`` program name.
    """
    all_command_words: list[str] = []
    all_option_names: list[str] = []
    is_option_value = False
    for each_argument in all_arguments:
        is_option = not is_option_value and each_argument.startswith(GH_OPTION_PREFIX)
        if is_option:
            all_option_names.append(each_argument.split(GH_OPTION_VALUE_SEPARATOR, 1)[0])
        if not is_option and not is_option_value:
            all_command_words.append(each_argument)
        is_option_value = is_option and each_argument in ALL_GH_OPTIONS_WITH_A_VALUE
    return all_command_words, all_option_names


def gh_command_words(all_arguments: list[str]) -> list[str]:
    """Return the gh arguments that are neither an option nor an option's separate value.

    Args:
        all_arguments: The tokens after the ``gh`` program name.
    """
    return gh_command_words_and_options(all_arguments)[0]
