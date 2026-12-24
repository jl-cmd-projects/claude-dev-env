"""Names and texts for the chosen account gate."""

from __future__ import annotations

ACCOUNT_HOME_VARIABLE: str = "CLAUDE_CONFIG_DIR"
ENTRYPOINT_VARIABLE: str = "CLAUDE_CODE_ENTRYPOINT"
SDK_ENTRYPOINT_PREFIX: str = "sdk-"
CLAUDE_PROGRAM_NAME: str = "claude.exe"
CLAUDE_VERSIONS_FOLDER: str = "/.local/share/claude/versions/"
CLAUDE_SCRIPT_PATTERN: str = r"[\\/]@anthropic-ai[\\/][^\\/]+[\\/]cli\.js$"
CLAUDE_SCRIPT_ARGUMENT_LIMIT: int = 3
PROCESS_MODULE_NAME: str = "psutil"
PROMPT_EVENT_NAME: str = "UserPromptSubmit"
SESSION_CHILD_VARIABLE: str = "CLAUDECODE"
PERSON_ENTRYPOINT: str = "cli"
SERVICE_ROOT_NAME: str = "services.exe"
TERMINAL_WINDOW_NAME: str = "windowsterminal.exe"
PERSON_SHELL_NAME: str = "explorer.exe"
DESKTOP_RUNTIME_FOLDER: str = "/claude/claude-code/"
ALL_TERMINAL_INSTALL_FOLDERS: tuple[str, ...] = ("/.local/bin/", "/.local/share/claude/")
REMOTE_CONTROL_FLAG: str = "--sdk-url"
ALL_UNATTENDED_FLAGS: frozenset[str] = frozenset(
    {"-p", "-cp", "-pc", "--print", "--input-format", "--output-format"}
)
BLOCK_REASON: str = (
    "This run names no account, so it was stopped before it used any tokens. "
    "Start it through the account picker, ~/.claude/scripts/account_broker.py, "
    "which picks an account with usage left. Do not ask the user to sign in."
)
