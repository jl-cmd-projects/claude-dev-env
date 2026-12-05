"""Named constants the account broker and the code review CLI share for Claude runs."""

from __future__ import annotations

ALL_USAGE_LIMIT_SIGNATURES: tuple[str, ...] = (
    "you've hit your ",
    "you're out of usage credits",
    "claude ai usage limit reached",
    "usage limit reached",
    "out of usage",
    "usage quota exceeded",
)
"""Case-insensitive line openings that mark a non-zero Claude exit as a usage-limit refusal.

Claude Code 2.1.337 words each limit as ``You've hit your <limit>``, such as
``You've hit your weekly limit · resets Dec 9, 10am (UTC)``, where the limit is
the session, 5-hour, weekly, Opus, Sonnet, Fable, or usage credit limit.
Earlier versions print ``Claude AI usage limit reached|<unix reset>``. A
signature matches only at the start of a line of stderr or of the run's final
result, so a line that quotes the phrase later in its text does not match.
"""

CHAIN_CONFIG_ERROR_EXIT_CODE: int = 5
"""CLI exit code when the chain configuration is missing or invalid."""
