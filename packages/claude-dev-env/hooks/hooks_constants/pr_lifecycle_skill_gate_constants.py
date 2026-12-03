"""Constants for the pull request lifecycle skill gate."""

import re

HOOK_EVENT_NAME = "PreToolUse"
PERMISSION_DECISION_REASON_KEY = "permissionDecisionReason"
DENY_DECISION = "deny"
DENY_REASON = (
    "Invoke the pr-lifecycle skill with the Skill tool, then run the same command again."
    " A subagent with no Skill tool reads the whole pr-lifecycle/SKILL.md file with the Read tool"
    " instead, with no limit or offset, such as ~/.agents/skills/pr-lifecycle/SKILL.md where the"
    " installer puts it, then runs the same command again."
)
SCAN_RAN_OUT_SENTENCE = (
    " The gate's transcript scan ran out of time on this run, and loading the skill again"
    " puts that call where the scan finds it first."
)
GATE_NAME = "pull request lifecycle"
SKILL_NAME = "pr-lifecycle"
ALL_SKILL_FILE_SUFFIXES = ("/pr-lifecycle/SKILL.md",)
ALL_SLASH_COMMAND_MARKERS = ("<command-name>/pr-lifecycle</command-name>",)
SHELL_TOOL_NAMES = frozenset({"Bash", "PowerShell"})
UPDATE_PULL_REQUEST_TOOL_SUFFIX = "__update_pull_request"
ALL_GITHUB_MCP_TOOL_SUFFIXES = (
    "__create_pull_request",
    "__merge_pull_request",
    "__enable_pr_auto_merge",
    UPDATE_PULL_REQUEST_TOOL_SUFFIX,
)
ALL_TRANSCRIPT_PATH_FIELDS = ("transcript_path", "agent_transcript_path")
SESSION_TRANSCRIPT_PATH_FIELD = "transcript_path"
AGENT_ID_FIELD = "agent_id"
AGENT_ID_PATTERN = r"[A-Za-z0-9_-]+"
SUBAGENT_TRANSCRIPT_DIRECTORY_NAME = "subagents"
SUBAGENT_TRANSCRIPT_FILE_TEMPLATE = "agent-{agent_id}.jsonl"
COMMAND_SEPARATORS = ";|&\n()`"
COMMAND_WHITESPACE = " \t\r"
NO_COMMENT_CHARACTERS = ""
REMOVED_TEXT = ""
SEGMENT_BREAK = "\0"
SEPARATOR_PIECE = "separator"
COMMENT_PIECE = "comment"
LINE_CONTINUATION_PIECE = "continuation"
UNCLOSED_QUOTE_PIECE = "unclosed"
DOUBLE_QUOTE = '"'
LINE_END = "\n"
ESCAPED_CHARACTER_GROUP = 1
DOUBLE_QUOTED_ESCAPE_PATTERN = re.compile(r"\\(.)", re.DOTALL)
ALL_PIECE_REPLACEMENT_TEXTS: dict[str | None, str] = {
    SEPARATOR_PIECE: SEGMENT_BREAK,
    COMMENT_PIECE: REMOVED_TEXT,
    LINE_CONTINUATION_PIECE: REMOVED_TEXT,
}
COMMAND_PIECE_PATTERN = re.compile(
    r"'[^']*'"
    r'|"(?:\\.|[^"\\])*"'
    rf"|(?P<{LINE_CONTINUATION_PIECE}>\\\n)"
    rf"|\\.[^{re.escape(COMMAND_WHITESPACE + COMMAND_SEPARATORS)}'\"\\]*"
    rf"|(?P<{COMMENT_PIECE}>(?<![^{re.escape(COMMAND_WHITESPACE + COMMAND_SEPARATORS)}])#[^\n]*)"
    rf"|(?P<{SEPARATOR_PIECE}>[{re.escape(COMMAND_SEPARATORS)}])"
    rf"|(?P<{UNCLOSED_QUOTE_PIECE}>['\"])"
    r"|.",
    re.DOTALL,
)
OPTION_AND_VALUE_WORD_COUNT = 2
GIT_GLOBAL_OPTIONS_WITH_VALUE = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"})
GIT_ACTIONS = frozenset({"commit", "push"})
GH_PULL_REQUEST_COMMAND = "pr"
GH_API_COMMAND = "api"
MERGE_PATH_SUFFIX = "/merge"
ALL_API_ACTION_NAMES = ("auto-merge", "enablePullRequestAutoMerge", "mergePullRequest", "createPullRequest")
COMMAND_SUBSTITUTION_PATTERN = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")
DOLLAR_SUBSTITUTION_GROUP = 1
BACKTICK_SUBSTITUTION_GROUP = 2
ALL_COMMAND_PREFIX_WORDS = frozenset({"env", "sudo", "command", "exec", "nohup", "time"})
ALL_GH_PULL_REQUEST_READ_SUBCOMMANDS = frozenset({"checks", "diff", "list", "status", "view"})
ALL_GH_PULL_REQUEST_SUBCOMMANDS = ALL_GH_PULL_REQUEST_READ_SUBCOMMANDS | frozenset(
    {
        "checkout",
        "close",
        "comment",
        "create",
        "edit",
        "lock",
        "merge",
        "ready",
        "reopen",
        "review",
        "revert",
        "unlock",
        "update-branch",
    }
)
ALL_PREFIX_OPTIONS_WITH_VALUE = frozenset({"-u", "--unset", "-C", "--chdir", "-g", "--group", "--user"})
ENVIRONMENT_ASSIGNMENT_PATTERN = r"^[A-Za-z_][A-Za-z0-9_]*\+?="
ALL_SHELL_WRAPPER_EXECUTABLES = frozenset({"bash", "sh", "zsh", "dash", "eval", "pwsh", "pwsh.exe", "powershell", "powershell.exe"})
ALL_PYTHON_EXECUTABLES = frozenset({"python", "python3", "python.exe", "python3.exe", "py", "py.exe"})
PULL_REQUEST_SCRIPT_NAME = "pull_request.py"
EVAL_PROGRAM_NAME = "eval"
EVAL_ARGUMENT_SEPARATOR = " "
ALL_NESTED_PROGRAM_WRAPPER_NAMES = frozenset({"xargs", "timeout", "nice", "ionice", "stdbuf", "parallel", "watch", "find"})
ALL_NESTED_PROGRAM_NAMES = (
    frozenset({"gh", "gh.exe", "git", "git.exe", PULL_REQUEST_SCRIPT_NAME})
    | ALL_PYTHON_EXECUTABLES
    | ALL_SHELL_WRAPPER_EXECUTABLES
    | ALL_NESTED_PROGRAM_WRAPPER_NAMES
)
PATH_SEPARATOR_PATTERN = r"[\\/]"
PYTHON_OPTIONS_WITH_VALUE = frozenset({"-X", "-W"})
