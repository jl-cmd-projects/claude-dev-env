"""Broker products and the Codex exit labels of the suite runs.

The grader's imports never load this module, so its values stay outside ``grader_digest``. It
imports no harness package, so the Claude Code ``runner_digest`` that reaches it through
``trial_support.broker_refusal`` holds no suite code.
"""

CLAUDE_BROKER_PRODUCT = "claude"
CODEX_BROKER_PRODUCT = "codex"
BROKER_CHILD_EXIT_CODE_KEY = "child_exit_code"
CHILD_NOT_STARTED_EXIT_CODE = 127
FAILURE_CODEX_COMMAND_FAILED = "codex-command-failed"
FAILURE_CODEX_NOT_STARTED = "codex-not-started"
