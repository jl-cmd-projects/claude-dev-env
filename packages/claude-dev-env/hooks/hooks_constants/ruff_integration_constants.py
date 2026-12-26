"""Environment variable names used when ruff emits plain diagnostics.

The PreToolUse gate parses ``path:line:col:`` prefixes. Forcing ``NO_COLOR`` and
clearing ``FORCE_COLOR`` keeps ANSI codes out of those fields so baseline
scoping can locate each finding.
"""

__all__ = [
    "ALL_RUFF_FIX_COMMAND_PREFIX",
    "FORCE_COLOR_ENVIRONMENT_VARIABLE_NAME",
    "NO_COLOR_ENABLED_VALUE",
    "NO_COLOR_ENVIRONMENT_VARIABLE_NAME",
    "RUFF_CHECK_TIMEOUT_SECONDS",
    "RUFF_STAGED_CHECK_TIMEOUT_SECONDS",
    "RUFF_VERSION_TIMEOUT_SECONDS",
]

NO_COLOR_ENVIRONMENT_VARIABLE_NAME: str = "NO_COLOR"
FORCE_COLOR_ENVIRONMENT_VARIABLE_NAME: str = "FORCE_COLOR"
NO_COLOR_ENABLED_VALUE: str = "1"
RUFF_VERSION_TIMEOUT_SECONDS: int = 15
RUFF_STAGED_CHECK_TIMEOUT_SECONDS: int = 25
RUFF_CHECK_TIMEOUT_SECONDS: int = 60
ALL_RUFF_FIX_COMMAND_PREFIX: tuple[str, ...] = ("ruff", "check", "--fix")
