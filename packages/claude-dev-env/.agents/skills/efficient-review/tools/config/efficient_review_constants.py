"""Paths and runtime markers for the efficient-review plan."""

from __future__ import annotations

from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[2]
ALL_CLAUDE_HOST_VARIABLES = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")
ALL_OTHER_HOST_VARIABLES = (
    "CURSOR_AGENT",
    "CURSOR_TRACE_ID",
    "CODEX_HOME",
    "CODEX_CI",
)
RUNTIME_CLAUDE = "claude"
RUNTIME_OTHER = "other"
CLAUDE_EXECUTABLE = "claude"
STRONG_REVIEW_MODEL = "opus"
STRONG_REVIEW_EFFORT = "high"
FULL_PROFILE_NAME = "full"
ALL_FULL_PROFILE_ARGUMENTS = (
    "-p",
    "--model",
    STRONG_REVIEW_MODEL,
    "--effort",
    STRONG_REVIEW_EFFORT,
)
ALL_FULL_PROFILE_ENVIRONMENT: tuple[str, ...] = ()
MODEL_DEFERRED = "deferred"
PROFILE_DEFERRED = "deferred"
JSON_INDENT = 2
PLAN_COMMAND = "plan"
TEXT_ENCODING = "utf-8"
