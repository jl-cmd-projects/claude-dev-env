"""Names and texts for the chosen account gate."""

from __future__ import annotations

ACCOUNT_HOME_VARIABLE: str = "CLAUDE_CONFIG_DIR"
ENTRYPOINT_VARIABLE: str = "CLAUDE_CODE_ENTRYPOINT"
SDK_ENTRYPOINT_PREFIX: str = "sdk-"
CLAUDE_PROGRAM_NAME: str = "claude.exe"
PERSON_SHELL_NAME: str = "explorer.exe"
DESKTOP_RUNTIME_FOLDER: str = "/claude/claude-code/"
ALL_TERMINAL_INSTALL_FOLDERS: tuple[str, ...] = ("/.local/bin/", "/.local/share/claude/")
REMOTE_CONTROL_FLAG: str = "--sdk-url"
ALL_UNATTENDED_FLAGS: frozenset[str] = frozenset(
    {"-p", "--print", "--input-format", "--output-format"}
)
BLOCK_REASON: str = (
    "This run names no account, so it was stopped before it used any tokens. "
    "Start it through the account picker, ~/.claude/scripts/account_broker.py, "
    "which picks an account with usage left. Do not ask the user to sign in."
)
