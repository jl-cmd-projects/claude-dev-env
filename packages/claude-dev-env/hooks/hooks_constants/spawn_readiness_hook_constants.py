"""Constants for the spawn readiness PreToolUse hook.

Groups: the spawn tools it checks and their brief fields, the transcript entry
shapes it reads, the tool names that count as a read or a question, the
scope-settled line, and the reminder messages and log fields.
"""

from __future__ import annotations

from hooks_constants.tool_names import ALL_NATIVE_QUESTION_TOOL_NAMES

TOOL_NAME_KEY = "tool_name"
TOOL_INPUT_KEY = "tool_input"
TOOL_USE_ID_KEY = "tool_use_id"
TRANSCRIPT_PATH_KEY = "transcript_path"
AGENT_ID_KEY = "agent_id"
SUBAGENT_TYPE_INPUT_KEY = "subagent_type"

THREAD_SPAWN_TOOL_NAME = "mcp__hearthbot__start_thread_session"
CODEX_SPAWN_TOOL_NAME = "multi_agent_v1__spawn_agent"
WORKFLOW_TOOL_NAME = "Workflow"
WORKFLOW_SCRIPT_PATH_INPUT_KEY = "scriptPath"
ALL_BRIEF_FIELDS_BY_SPAWN_TOOL_NAME = {
    "Agent": "prompt",
    "Task": "prompt",
    THREAD_SPAWN_TOOL_NAME: "instructions",
    CODEX_SPAWN_TOOL_NAME: "message",
    WORKFLOW_TOOL_NAME: "script",
    "mcp__hearthbot__start_rc_session": "instructions",
    "mcp__hearthbot__start_remote_control": "instructions",
}
WORKFLOW_DISPATCH_TOOL_NAME = "mcp__github__actions_run_trigger"
DISPATCH_METHOD_INPUT_KEY = "method"
DISPATCH_RUN_WORKFLOW_METHOD = "run_workflow"
DISPATCH_INPUTS_KEY = "inputs"
DISPATCH_PROMPT_INPUT_KEY = "prompt"
CODEX_TURN_ID_KEY = "turn_id"
ALL_READ_ONLY_SUBAGENT_TYPES = frozenset({"Explore", "Plan", "claude-code-guide"})

ENTRY_TYPE_KEY = "type"
USER_ENTRY_TYPE = "user"
ASSISTANT_ENTRY_TYPE = "assistant"
ATTACHMENT_ENTRY_TYPE = "attachment"
QUEUED_COMMAND_ATTACHMENT_TYPE = "queued_command"
ATTACHMENT_KEY = "attachment"
QUEUED_PROMPT_KEY = "prompt"
MESSAGE_KEY = "message"
CONTENT_KEY = "content"
IS_META_KEY = "isMeta"
IS_COMPACT_SUMMARY_KEY = "isCompactSummary"
BLOCK_TYPE_KEY = "type"
TEXT_BLOCK_TYPE = "text"
TEXT_KEY = "text"
TOOL_USE_BLOCK_TYPE = "tool_use"
TOOL_RESULT_BLOCK_TYPE = "tool_result"
BLOCK_ID_KEY = "id"
BLOCK_NAME_KEY = "name"
BLOCK_INPUT_KEY = "input"
RESULT_TOOL_USE_ID_KEY = "tool_use_id"
RESULT_IS_ERROR_KEY = "is_error"

ALL_HARNESS_ENVELOPE_MARKERS = (
    "<wake",
    "<relay",
    "<task-notification",
    "<cross-session-message",
    "<system-note",
    "<local-command",
)
HUMAN_SENDER_MARKER = 'from="human"'

ALL_READ_TOOL_NAMES = frozenset(
    {
        "Read",
        "Grep",
        "Glob",
        "Bash",
        "PowerShell",
        "LS",
        "NotebookRead",
        "WebFetch",
        "WebSearch",
    }
)
MCP_TOOL_NAME_PREFIX = "mcp__"
MCP_TOOL_NAME_SEPARATOR = "__"
ALL_MCP_READ_VERB_PREFIXES = ("fetch", "read", "get", "list", "search", "query")
ALL_INTERACTIVE_QUESTION_TOOL_NAMES = ALL_NATIVE_QUESTION_TOOL_NAMES
ALL_INTERACTIVE_MCP_ACTIONS = frozenset({"ask_decision", "post_widget"})

SCOPE_SETTLED_PREFIX = "Scope settled:"

PRE_TOOL_USE_EVENT_NAME = "PreToolUse"
ADDITIONAL_CONTEXT_KEY = "additionalContext"
MISSING_INVESTIGATION_REASON = (
    "This spawn comes before any read of the request. Read the files, threads, "
    "or sources the request names, then check that the brief and the agent "
    "count fit the task."
)
MISSING_INTERVIEW_REASON = (
    "This spawn comes before an answered question to the user. Ask the open "
    "scope, requirements, and goals questions through AskUserQuestion, a "
    "decision card, or an interactive widget. When the request already "
    "settles scope, add a brief line that starts with "
    f'"{SCOPE_SETTLED_PREFIX}" and names the defaults you chose.'
)
CODEX_TRANSCRIPT_REMINDER = (
    "This hook reads no Codex transcript, because Codex documents that format "
    "as unstable for hooks. Before this spawn, read what the request names, "
    "size the agents to the independent pieces, and ask the user the open "
    "scope questions. When the request already settles scope, add a brief "
    f'line that starts with "{SCOPE_SETTLED_PREFIX}" and names the defaults '
    "you chose."
)
REASON_SEPARATOR = " "

TRANSCRIPT_ENCODING = "utf-8"
TRANSCRIPT_DECODE_ERRORS = "replace"
DECISION_LOG_RELATIVE_PATH = ".claude/logs/spawn-readiness.jsonl"
LOG_APPEND_MODE = "a"
LOG_LINE_END = "\n"
LOG_TIMESTAMP_KEY = "timestamp"
LOG_TOOL_NAME_KEY = "tool_name"
LOG_TOOL_USE_ID_KEY = "tool_use_id"
LOG_OUTCOME_KEY = "outcome"
LOG_SCOPE_SETTLED_LINE_KEY = "scope_settled_line"
OUTCOME_SCOPE_SETTLED = "scope_settled"
OUTCOME_REMINDED = "reminded"
OUTCOME_TRANSCRIPT_UNREADABLE = "transcript_unreadable"
