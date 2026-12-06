"""The refusal every suite loader raises and the field readers the suite schemas share."""

from __future__ import annotations

from token_table_support.config.constants import IDENTIFIER_PATTERN, IDENTIFIER_RULE


class SuiteRunFatal(ValueError):
    """Refuse the whole run when a suite file breaks its schema."""


def identifier(candidate: object, location: str) -> str:
    """Return the candidate when it matches the shared identifier grammar.

    Args:
        candidate: The decoded value.
        location: Where it sits, for the failure message.

    Returns:
        The candidate.

    Raises:
        SuiteRunFatal: It is not a string in the grammar.
    """
    if not isinstance(candidate, str) or IDENTIFIER_PATTERN.fullmatch(candidate) is None:
        raise SuiteRunFatal(f"{location}: must match {IDENTIFIER_RULE}, got {candidate!r}")
    return candidate


def positive_count(candidate: object, location: str, minimum: int) -> int:
    """Return the candidate when it is an integer of at least ``minimum``.

    Args:
        candidate: The decoded value.
        location: Where it sits, for the failure message.
        minimum: The smallest value allowed.

    Returns:
        The candidate.

    Raises:
        SuiteRunFatal: It is a boolean, not an integer, or below ``minimum``.
    """
    if isinstance(candidate, bool) or not isinstance(candidate, int) or candidate < minimum:
        raise SuiteRunFatal(f"{location}: must be an integer of at least {minimum}, got {candidate!r}")
    return candidate


def text_list(candidate: object, location: str) -> tuple[str, ...]:
    """Return the candidate as a tuple when it is a list of strings.

    Args:
        candidate: The decoded value.
        location: Where it sits, for the failure message.

    Returns:
        The strings in order.

    Raises:
        SuiteRunFatal: It is not a list of strings.
    """
    if not isinstance(candidate, list) or not all(isinstance(each_entry, str) for each_entry in candidate):
        raise SuiteRunFatal(f"{location}: must be a list of strings")
    return tuple(candidate)


def require_keys(all_fields: object, all_expected_keys: frozenset[str], location: str) -> dict[str, object]:
    """Return the candidate when it is an object with exactly the expected keys.

    Args:
        all_fields: The decoded value.
        all_expected_keys: The keys it must hold, and no others.
        location: Where it sits, for the failure message.

    Returns:
        The object.

    Raises:
        SuiteRunFatal: It is not an object, or its keys differ.
    """
    if not isinstance(all_fields, dict) or set(all_fields) != all_expected_keys:
        raise SuiteRunFatal(f"{location}: must be an object with exactly the keys {sorted(all_expected_keys)}")
    return all_fields
