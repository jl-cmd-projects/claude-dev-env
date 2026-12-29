"""Constants for the verify-before-acting PostToolUse hook."""

import re

from hooks_constants.tool_names import APPLY_PATCH_TOOL_NAME

ALLOW_EXIT_CODE = 0
TOOL_NAME_KEY = "tool_name"
TOOL_INPUT_KEY = "tool_input"
TOOL_USE_ID_KEY = "tool_use_id"
TRANSCRIPT_PATH_KEY = "transcript_path"
AGENT_ID_KEY = "agent_id"
AGENT_TRANSCRIPT_PATH_KEY = "agent_transcript_path"
AGENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")
SUBAGENT_TRANSCRIPT_DIRECTORY_NAME = "subagents"
SUBAGENT_TRANSCRIPT_FILE_TEMPLATE = "agent-{agent_id}.jsonl"
COMMAND_KEY = "command"
MESSAGE_KEY = "message"
MESSAGE_ID_KEY = "id"
CONTENT_KEY = "content"
BLOCK_TYPE_KEY = "type"
BLOCK_ID_KEY = "id"
THINKING_BLOCK_TYPE = "thinking"
THINKING_TEXT_KEY = "thinking"
TOOL_USE_BLOCK_TYPE = "tool_use"
TRANSCRIPT_ENCODING = "utf-8"
TRANSCRIPT_DECODE_ERRORS = "replace"
THINKING_JOINER = "\n"
TRANSCRIPT_POLL_INTERVAL_SECONDS = 0.05
TRANSCRIPT_POLL_LIMIT_SECONDS = 5.0

ALL_ALWAYS_MUTATING_TOOL_NAMES = frozenset(
    {"Write", "Edit", "MultiEdit", "NotebookEdit", "Agent", "Task", APPLY_PATCH_TOOL_NAME}
)
ALL_ADVISORY_TOOL_NAMES = frozenset({"Agent", "Task"})
ALL_SHELL_TOOL_NAMES = frozenset({"Bash", "PowerShell"})
MCP_TOOL_PREFIX = "mcp__"
MCP_SEGMENT_SEPARATOR = "__"
MCP_ACTION_WORD_SPLIT_PATTERN = re.compile(r"_+|(?<=[a-z0-9])(?=[A-Z])")
ALL_MCP_MUTATING_VERBS = frozenset(
    {
        "create",
        "update",
        "delete",
        "send",
        "post",
        "reply",
        "write",
        "merge",
        "set",
        "add",
        "remove",
        "edit",
        "trash",
        "archive",
    }
)
ALL_MCP_READ_VERBS = frozenset({"get", "list", "search", "read", "view", "fetch", "find", "query"})
ALL_MCP_MUTATING_ACTION_NAMES = frozenset({"request_copilot_review"})
ALL_TASK_LIST_TOOL_NAMES = frozenset({"mcp__ccd_turn__update_plan"})

ALL_FILE_PATH_KEYS = ("file_path", "notebook_path")
GIT_ENTRY_NAME = ".git"
SCRATCH_ROOT_PATTERN = re.compile(r"/te?mp/claude(?:-\d+)?/", re.IGNORECASE)
SCRATCH_FILE_PATTERN = re.compile(SCRATCH_ROOT_PATTERN.pattern + r"(?:[^/]+/)+scratchpad/", re.IGNORECASE)

GIT_PROGRAM_NAME = "git"
ALL_MUTATING_GIT_SUBCOMMAND_PREFIXES = frozenset(
    {
        ("commit",),
        ("push",),
        ("merge",),
        ("rebase",),
        ("reset",),
        ("checkout", "-b"),
        ("switch", "-c"),
        ("worktree", "add"),
    }
)
ALL_WRITE_REDIRECTION_OPERATORS = frozenset({">", ">>", "&>", "&>>", ">&", ">|"})
ALL_NON_FILE_REDIRECTION_TARGETS = frozenset({"/dev/null", "$null", "nul"})
DESCRIPTOR_DUPLICATION_OPERATOR = ">&"
DESCRIPTOR_CLOSE_TARGET = "-"
REDIRECTION_TARGET_QUOTES = "'\""

ALL_FILE_WRITING_PROGRAM_NAMES = frozenset(
    {"rm", "rmdir", "unlink", "touch", "cp", "mv", "mkdir", "tee", "ln"}
)
SED_PROGRAM_NAME = "sed"
SED_IN_PLACE_OPTION_PATTERN = re.compile(r"-[a-zA-Z]*i.*|--in-place(?:=.*)?")
GH_PROGRAM_NAME = "gh"
GH_SUBCOMMAND_DEPTH = 2
ALL_MUTATING_GH_SUBCOMMANDS = frozenset(
    {
        ("pr", "create"),
        ("pr", "edit"),
        ("pr", "merge"),
        ("pr", "comment"),
        ("pr", "ready"),
        ("pr", "close"),
        ("pr", "review"),
        ("issue", "create"),
        ("issue", "edit"),
        ("issue", "comment"),
        ("issue", "close"),
        ("run", "rerun"),
        ("workflow", "run"),
    }
)
GH_API_SUBCOMMAND = "api"
ALL_GH_API_METHOD_OPTIONS = frozenset({"-X", "--method"})
GH_API_ATTACHED_METHOD_PATTERN = re.compile(r"(?:-X|--method=)(?P<method>.+)")
GH_API_FIELD_OPTION_PATTERN = re.compile(r"-[fF].*|--(?:field|raw-field|input)(?:=.*)?")
GH_API_GRAPHQL_ENDPOINT = "graphql"
GRAPHQL_QUERY_KEY_PATTERN = re.compile(r"['\"]?(?:-[fF]|--(?:raw-)?field=)?query=")
GRAPHQL_QUERY_FIELD_PATTERN = re.compile(r"(?:-[fF]|--(?:raw-)?field=)?query=\s*(?:query\b|\{)")
SHELL_COMMENT_ESCAPE_OR_QUOTE_PATTERN = re.compile(
    r"""(?<![^\s;&|()])#[^\n]*|\\."""
    r"""|((?:-[fF] *|field[ =])(?=(?:query=['"]|['"]query=)\s*(?:query\b|mutation\b|subscription\b|\{))"""
    r"""(?:query=)?)?('[^']*'|"(?:\\.|[^"\\])*")""",
    re.DOTALL,
)
GRAPHQL_UNREAD_PATTERN = re.compile(r"\bmutation\b|`|\$[({]|(?:[{}]|\bquery)\s*\$|[\\'\"]$")
GH_API_INPUT_OPTION = "--input"
ALL_HTTP_WRITE_METHODS = frozenset({"POST", "PATCH", "PUT", "DELETE"})
PULL_REQUEST_SCRIPT_NAME = "pull_request.py"
ALL_PULL_REQUEST_SCRIPT_WRITE_ACTIONS = frozenset({"create", "edit", "comment", "review"})
ALL_POWERSHELL_WRITE_CMDLET_NAMES = frozenset(
    {
        "remove-item",
        "set-content",
        "add-content",
        "out-file",
        "copy-item",
        "move-item",
        "new-item",
        "rename-item",
    }
)
POWERSHELL_WORD_BRACKETS = "{}();"
POWERSHELL_SCRIPT_BLOCK_OPENER = "{"

ALL_HEDGE_PHRASES = (
    "probably",
    "likely",
    "maybe",
    "perhaps",
    "presumably",
    "might be",
    "may be",
    "seems",
    "appears to",
    "i suspect",
    "i guess",
    "i believe",
    "my guess",
    "my theory",
    "not sure",
    "unsure",
)
HEDGE_PATTERN = re.compile(
    r"\b(?:"
    + "|".join(r"\s+".join(each_phrase.split()) for each_phrase in ALL_HEDGE_PHRASES)
    + r")\b",
    re.IGNORECASE,
)
WORD_SEPARATOR = " "
SENTENCE_BREAK_PATTERN = re.compile(r"(?<=[.!?])[^\w\s]*\s+|\n")
SUBJECT_WORD_PATTERN = re.compile(r"[a-z]{3,}|\d{2,}")
PLURAL_ENDING_PATTERN = re.compile(r"(?:ie|e|y)?(?:(?<!s)s)?$")
OPTION_NAME_PATTERN = re.compile(r"^--?[\w-]+=?")
PATH_LIST_SEPARATOR = ","
DISCARDED_OUTPUT_PATTERN = re.compile(r"[\d&]?>+\s*(?:/dev/null|\$null|nul)\b", re.IGNORECASE)
GLOB_CHARACTER = "*"
ROOTED_PATH_PATTERN = re.compile(r"(?=[^\n]*\Z)(?:(?:[A-Za-z]:)?[/\\]|[~.]|\$(?!\())")
COMMON_WORD_PATTERN = re.compile(
    r"about|after|all|also|and|any|are|because|been|before|being|but|can|could|did|does|done|each|"
    r"else|false|first|for|from|get|got|had|has|have|her|here|him|his|how|ignore|into|its|just|like|may|"
    r"more|most|need|next|none|nor|not|now|off|one|only|other|our|out|over|own|ran|run|same|see|"
    r"set|she|should|silentlycontinue|since|some|still|stop|such|than|that|the|them|then|there|these|they|this|those|"
    r"through|too|true|try|two|under|until|use|very|was|way|want|were|what|when|where|whether|"
    r"which|while|who|why|will|with|work|would|yet|you|your"
)

DECISION_KEY = "decision"
BLOCK_DECISION = "block"
REASON_KEY = "reason"
BLOCK_REASON_TEMPLATE = (
    "This {tool_name} call ran with an unchecked claim behind it. "
    "Check the claims it rests on now with a read-only tool, then continue. "
    "If a check contradicts the call, undo this change first."
)
ADVISORY_CONTEXT_TEMPLATE = (
    "This {tool_name} call started with an unchecked claim behind it. "
    "Check the claims it rests on with a read-only tool before you act on the agent's result. "
    "If one is wrong, send the agent a correction or stop it."
)

UNLINKED_CONTEXT_TEMPLATE = (
    "This {tool_name} call followed an unchecked claim that names nothing the call changed. "
    "If the call rests on that claim, check it with a read-only tool."
)

DECISION_LOG_RELATIVE_PATH = ".claude/logs/verify-before-acting.jsonl"
LOG_APPEND_MODE = "a"
LOG_LINE_END = "\n"
LOG_TIMESTAMP_KEY = "timestamp"
LOG_TOOL_NAME_KEY = "tool_name"
LOG_TOOL_USE_ID_KEY = "tool_use_id"
LOG_OUTCOME_KEY = "outcome"
LOG_HEDGE_PHRASE_KEY = "hedge_phrase"
OUTCOME_BLOCKED = "blocked"
OUTCOME_ADVISED = "advised"
OUTCOME_ALLOWED_CLEAN = "allowed_clean"
OUTCOME_REASONING_UNSEEN = "reasoning_unseen"

CLAIM_MARKER_DIRECTORY_RELATIVE_PATH = ".claude/state/verify-before-acting"
CLAIM_MARKER_MAXIMUM_AGE_SECONDS = 86400
CLAIM_MARKER_FILE_MODE = 0o600
CLAIM_SWEEP_STAMP_NAME = ".swept"
CLAIM_SWEEP_INTERVAL_SECONDS = 3600
