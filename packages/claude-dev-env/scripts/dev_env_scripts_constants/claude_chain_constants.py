"""Named constants the account broker and the code review CLI share for Claude runs."""

from __future__ import annotations

LIMIT_MESSAGE_OPENING: str = "you've hit your "
SESSION_LIMIT_KIND: str = "session"
WEEKLY_LIMIT_KIND: str = "weekly"
CREDIT_LIMIT_KIND: str = "credit"
ALL_LIMIT_NAMES_BY_KIND: dict[str, tuple[str, ...]] = {
    SESSION_LIMIT_KIND: ("session limit", "5-hour limit"),
    WEEKLY_LIMIT_KIND: ("weekly limit", "opus limit", "sonnet limit", "fable limit"),
    CREDIT_LIMIT_KIND: (
        "usage credit limit",
        "monthly spend limit",
        "channel's monthly spend limit",
        "team's pooled group budget",
    ),
}
"""The limit names Claude Code 2.1.337 puts after ``You've hit your``, by the kind of limit each one is.

A session or weekly limit sits in that meter window. A credit limit caps
usage credits or spend, and names no meter window.
"""

OUT_OF_CREDITS_MESSAGE_OPENING: str = "you're out of usage credits"
LEGACY_LIMIT_MESSAGE_OPENING: str = "claude ai usage limit reached"

ALL_USAGE_LIMIT_SIGNATURES: tuple[str, ...] = (
    *(
        LIMIT_MESSAGE_OPENING + each_limit_name
        for each_limit_names in ALL_LIMIT_NAMES_BY_KIND.values()
        for each_limit_name in each_limit_names
    ),
    OUT_OF_CREDITS_MESSAGE_OPENING,
    LEGACY_LIMIT_MESSAGE_OPENING,
)
"""Case-insensitive line openings that mark a non-zero Claude exit as a usage-limit refusal.

Claude Code 2.1.337 words each limit as ``You've hit your <limit>``, such as
``You've hit your weekly limit · resets Dec 9, 10am (UTC)``, with a limit
name from ``ALL_LIMIT_NAMES_BY_KIND``, or as ``You're out of usage credits``.
Earlier versions print ``Claude AI usage limit reached|<unix reset>``. A
signature matches only at the start of a line of stderr or of the run's final
result, and only as a whole limit name, so ``You've hit your target`` and a
line that quotes the phrase later in its text do not match.
"""

CHAIN_CONFIG_ERROR_EXIT_CODE: int = 5
"""CLI exit code when the chain configuration is missing or invalid."""
