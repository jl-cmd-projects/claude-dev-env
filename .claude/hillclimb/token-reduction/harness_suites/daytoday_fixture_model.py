"""Seeded draws and the rule records the day-to-day fixture builder shares.

::

    Draw("rules:refunds:alpha:0").below(10)     the same integer on every run
    rule_section("3.1", ..., (100, 2000, 25))   a RuleSection with low 100, high 2000, step 25

Each draw comes from SHA-256 of ``FIXTURE_SEED``, a label and a counter, so
the fixture tree's digest stays pinned.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass

from harness_suites.config.daytoday_tasks_constants import (
    DAYTODAY_TEXT_ENCODING,
    DRAW_WORD_BYTES,
    FIXTURE_SEED,
)


class Draw:
    """A counter-mode SHA-256 stream: the same label always yields the same numbers.

    ::

        draw.below(10)              an integer from 0 to 9
        draw.pick(("a", "b"))       one of the words
        draw.pick_number((4, 8))    one of the numbers
        draw.between(5, 8)          an integer from 5 to 7
    """

    def __init__(self, label: str) -> None:
        self._label = label.encode(DAYTODAY_TEXT_ENCODING)
        self._counter = 0

    def below(self, bound: int) -> int:
        """Return the next number of the stream, reduced below a bound.

        Args:
            bound: The exclusive upper limit.

        Returns:
            An integer from 0 up to but not including ``bound``.
        """
        digest = hashlib.sha256(
            FIXTURE_SEED + self._label + self._counter.to_bytes(DRAW_WORD_BYTES, "big")
        ).digest()
        self._counter += 1
        return int.from_bytes(digest[:DRAW_WORD_BYTES], "big") % bound

    def pick(self, all_options: Sequence[str]) -> str:
        """Return one of the words.

        Args:
            all_options: The words to choose from.

        Returns:
            The word at the drawn position.
        """
        return all_options[self.below(len(all_options))]

    def pick_number(self, all_options: Sequence[int]) -> int:
        """Return one of the numbers.

        Args:
            all_options: The numbers to choose from.

        Returns:
            The number at the drawn position.
        """
        return all_options[self.below(len(all_options))]

    def between(self, low: int, high: int) -> int:
        """Return a number in a half-open range.

        Args:
            low: The smallest number.
            high: The exclusive upper limit.

        Returns:
            An integer from ``low`` up to but not including ``high``.
        """
        return low + self.below(high - low)


@dataclass(frozen=True)
class RuleSection:
    """One numbered rule: one value per clause, the code constants that hold them, and its domain of values."""

    number: str
    title: str
    alias: str
    unit: str
    meaning: str
    all_keys: tuple[str, ...]
    is_coded: bool
    low: int
    high: int
    step: int


@dataclass(frozen=True)
class RuleDomain:
    """A family of scopes that share rule sections, document names and wording."""

    label: str
    all_scopes: tuple[str, ...]
    docs_directory: str
    rules_stem: str
    rules_heading: str
    log_stem: str
    log_heading: str
    rule_word: str
    entry_word: str
    all_clauses: tuple[str, str]
    object_noun: str
    objects_noun: str
    owner_team: str
    definitions: str
    as_of_day: str
    last_entry_day: str
    all_sections: tuple[RuleSection, ...]


def rule_section(
    number: str,
    title: str,
    alias: str,
    unit: str,
    meaning: str,
    all_keys: tuple[str, ...],
    all_bounds: tuple[int, int, int],
    is_coded: bool = True,
) -> RuleSection:
    """Build a rule section from its text fields and its low, high and step bounds.

    Args:
        number: The rule number, such as ``3.1``.
        title: The rule's heading.
        alias: The older name some log entries use.
        unit: The unit of the rule's amounts.
        meaning: The sentence that says what the rule does.
        all_keys: The code constants that hold the rule's amounts.
        all_bounds: The lowest amount, the highest amount and the step between amounts.
        is_coded: Whether the shipped code holds the rule's amounts.

    Returns:
        The section.
    """
    low, high, step = all_bounds
    return RuleSection(
        number, title, alias, unit, meaning, all_keys, is_coded, low, high, step
    )
