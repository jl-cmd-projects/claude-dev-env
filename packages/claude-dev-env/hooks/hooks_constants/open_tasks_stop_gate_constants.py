"""Constants for the open tasks Stop gate."""

import re

from hooks_constants.tool_names import ALL_USER_FACING_TOOL_NAMES

HOOK_EVENT_NAME = "Stop"
TRANSCRIPT_PATH_KEY = "transcript_path"
ALLOW_EXIT_CODE = 0
STOP_HOOK_ACTIVE_KEY = "stop_hook_active"
UTF8_ENCODING = "utf-8"
WORD_SEPARATOR = " "
TASK_LIST_ID_ENVIRONMENT_VARIABLE = "CLAUDE_CODE_TASK_LIST_ID"
CLAUDE_CONFIG_DIRECTORY_ENVIRONMENT_VARIABLE = "CLAUDE_CONFIG_DIR"
CLAUDE_HOME_DIRECTORY_NAME = ".claude"
TASKS_DIRECTORY_NAME = "tasks"
TASK_FILE_GLOB = "*.json"
TASK_ID_KEY = "id"
TASK_SUBJECT_KEY = "subject"
TASK_DESCRIPTION_KEY = "description"
TOOL_RESULT_IS_ERROR_KEY = "is_error"
CODEX_QUESTION_CALL_ID = "codex_question"
USER_DISMISSAL_TEXT = "doesn't want to proceed with this tool use"
TASK_STATUS_KEY = "status"
PENDING_STATUS = "pending"
INCOMPLETE_STATUSES = frozenset({PENDING_STATUS, "in_progress"})
RECORD_TYPE_KEY = "type"
RECORD_UUID_KEY = "uuid"
MESSAGE_KEY = "message"
CONTENT_KEY = "content"
TEXT_KEY = "text"
TOOL_NAME_KEY = "name"
TOOL_INPUT_KEY = "input"
TOOL_USE_ID_KEY = "tool_use_id"
TODOS_KEY = "todos"
TODO_CONTENT_KEY = "content"
TODO_ID_KEY = "id"
TODO_MERGE_KEY = "merge"
ROLE_KEY = "role"
ASSISTANT_ROLE = "assistant"
CURSOR_CONVERSATION_ID_KEY = "conversation_id"
CURSOR_STATUS_KEY = "status"
CURSOR_COMPLETED_STATUS = "completed"
CURSOR_LOOP_COUNT_KEY = "loop_count"
TASK_UPDATE_ID_KEY = "taskId"
TODO_WRITE_TOOL_NAME = "TodoWrite"
DYNAMIC_TOOL_CALL_NAME = "CallDynamicTool"
DYNAMIC_TOOL_NAME_KEY = "toolName"
DYNAMIC_TOOL_ARGUMENTS_KEY = "arguments"
TASK_CREATE_TOOL_NAME = "TaskCreate"
TASK_UPDATE_TOOL_NAME = "TaskUpdate"
TOOL_USE_BLOCK_TYPE = "tool_use"
TOOL_RESULT_BLOCK_TYPE = "tool_result"
CODEX_RESPONSE_ITEM_TYPE = "response_item"
CODEX_FUNCTION_CALL_TYPE = "function_call"
CODEX_PAYLOAD_KEY = "payload"
CODEX_ARGUMENTS_KEY = "arguments"
CODEX_PLAN_TOOL_NAME = "update_plan"
CODEX_PLAN_KEY = "plan"
CODEX_STEP_KEY = "step"
FIRST_ITEM_NUMBER = 1
TASK_CREATED_PATTERN = r"Task #(\d+) created"
CREATED_TASK_ID_GROUP_INDEX = 1
TASK_NUMBER_REFERENCE_TEMPLATE = "#{task_id}"
ALL_SKIPPED_PROMPT_FLAGS = ("isMeta", "isSidechain", "isCompactSummary")
ALL_REQUEST_MIRROR_RECORD_TYPES = ("api-request-blob",)
USER_ROLE = "user"
USER_RECORD_TYPE = "user"
CODEX_MESSAGE_TYPE = "message"
STOP_HOOK_FEEDBACK_PREFIX = "Stop hook feedback"
COMPLETED_STATUS = "completed"
IN_PROGRESS_STATUS = "in_progress"
ASSISTANT_RECORD_TYPE = "assistant"
CCD_PLAN_TOOL_NAME = "mcp__ccd_turn__update_plan"
CCD_PLAN_ITEMS_KEY = "items"
CCD_PLAN_CONTENT_KEY = "content"
CCD_PLAN_DONE_KEY = "done"
CCD_PLAN_START_KEY = "start"
CCD_PLAN_ADVANCE_KEY = "advance"
CCD_PLAN_ITEM_ID_TEMPLATE = "plan-{position}"
PROMPT_KEY = "prompt"
SENTENCE_SPLIT_PATTERN = r"(?<=[.!?])\s+|\n+"
QUESTION_END_PATTERN = r"\?\s*$"
YES_OR_NO_END_PATTERN = r"\byes\s+or\s+no\W*$"
INTERROGATIVE_START_PATTERN = (
    r"^\s*(?:\w+,\s*)?(?:are|is|am|was|were|do|does|did|have|has|had|can|could|will|would"
    r"|should|shall|may|what|why|how|when|where|which|who|whose)\b"
)
ALL_ASK_ONLY_ENVELOPE_MARKERS = ("<agent-message",)
SYSTEM_REMINDER_BLOCK_PATTERN = r"<system-reminder>.*?</system-reminder>"
ACKNOWLEDGEMENT_PATTERN = (
    r"^\s*(?:ok(?:ay)?|k|thanks?|thank\s+you|thx|ty|cool|great|nice|perfect|awesome|got\s+it"
    r"|sounds\s+good|looks\s+good|lgtm)(?:[\s,]+(?:thanks?|thank\s+you))?\W*$"
)
POLITE_REQUEST_START_PATTERN = r"^\s*(?:please\b|(?:can|could|would|will)\s+you\b)"
ALL_TRACKER_TOOL_NAMES = frozenset({TODO_WRITE_TOOL_NAME, TASK_CREATE_TOOL_NAME, TASK_UPDATE_TOOL_NAME})
ALL_NON_WORK_TOOL_NAMES = ALL_USER_FACING_TOOL_NAMES | {"ToolSearch", "TaskList", "TaskGet"}
ALL_TRACKER_TOOL_LISTING_NAMES = frozenset({*ALL_TRACKER_TOOL_NAMES, CCD_PLAN_TOOL_NAME, CODEX_PLAN_TOOL_NAME})
ATTACHMENT_KEY = "attachment"
PROMPT_SNAPSHOT_ATTACHMENT_TYPE = "prompt_snapshot"
PROMPT_SNAPSHOT_TOOLS_KEY = "tools"
DEFERRED_TOOLS_DELTA_ATTACHMENT_TYPE = "deferred_tools_delta"
ALL_DEFERRED_TOOLS_DELTA_NAME_KEYS = ("addedNames", "readdedNames", "surfacedNames", "loadedBeforeSummaryNames")
DEFERRED_TOOLS_RECORD_ATTACHMENT_TYPE = "deferred_tools_record"
DEFERRED_TOOLS_RECORD_ENTRIES_KEY = "entries"
SESSION_TITLE_TOOL_SUFFIX = "__set_session_title"
CODEX_LOCAL_SHELL_CALL_TYPE = "local_shell_call"
ALL_CODEX_TOOL_CALL_TYPES = frozenset({CODEX_FUNCTION_CALL_TYPE, "custom_tool_call", CODEX_LOCAL_SHELL_CALL_TYPE})
UNTRACKED_WORK_REASON = (
    "This turn worked on the user's ask and left the task list unchanged. The user follows your work"
    " there. Update it now: TaskCreate the ask if it has no item, and TaskUpdate each item to its"
    " current status (TodoWrite or update_plan where that is the tracker)."
)
COMPLETED_ITEMS_REASON_TEMPLATE = (
    "The task list shows completed work beside open items ({completed_count} of {item_count} items"
    " are completed). The user reads that list to see what is open. Remove each completed item now:"
    " TaskUpdate with status deleted (TodoWrite or update_plan: send the list without it)."
)
KEEP_REPLY_INSTRUCTION = "Leave the reply as it stands."
USER_STEP_NOTE_TEMPLATE = (
    'Your last reply told the user that something waits on them ("{phrase}"). An item can close while it'
    " sits on a list, so before you show an item as open again, read its live state: the pull request, the"
    " session, the setting, or the log. Show the user only what still stands open."
)
UNREAD_STEP_NOTE = "That turn ran no read call."
UNASKED_STEP_NOTE = (
    "That turn sent no question through the native question tool. Hand over each step that still stands"
    " through AskUserQuestion (Codex: request_user_input), one step per question: one short sentence on what"
    " the step does, with the command block to paste or the link to open inside the question. Where the host"
    " has no question tool, give each step its own short paragraph with its block or link."
)
OPERATOR_ROUTE_NOTE_TEMPLATE = (
    'Your last reply sent work outside your environment ("{phrase}"): to the user\'s own computer, to a secret'
    " the user hands over, or to a service the user runs. Now check each route inside your environment: the"
    " connectors and their share, export, and download tools; the network allow-list, where one setting from"
    " the user opens a host; the skills and scripts already installed; and the browser. When a route works,"
    " take it, and ask the user only for the one setting or yes it needs. When none works, name each route you"
    " checked and what it returned."
)
INABILITY_CLAIM_NOTE_TEMPLATE = (
    'Your last reply said something cannot be done ("{phrase}"). Now try the routes that reach the same result:'
    " a setting or variable you can change with the logins already on this machine (gh and the other signed-in"
    " CLIs), plus a workflow or job that reads it; each browser you have, including the one that can click and"
    " type; the service's own API with a login already stored here; the job's own logs and records; and the"
    " skills and scripts already installed. When a route works, take it and report the result. When none works,"
    " name each route you tried and what it returned. A step that needs the user's own password, permission"
    " approval, or consent stays with the user."
)
WORKING_DIRECTORY_KEY = "cwd"
SENT_FILES_KEY = "files"
ALL_READ_TOOL_NAMES = frozenset(
    {
        "Bash",
        "PowerShell",
        "Shell",
        "shell",
        "shell_command",
        "exec_command",
        "Read",
        "Grep",
        "Glob",
        "WebFetch",
        "WebSearch",
        "Agent",
        "Task",
    }
)
ALL_READ_WORDS = frozenset(
    {"get", "list", "read", "view", "search", "fetch", "query", "describe", "status", "log", "logs", "diff", "show"}
)
ALL_WRITE_WORDS = frozenset(
    {
        "update", "set", "create", "delete", "write", "append", "add", "remove", "send", "post", "edit",
        "put", "patch", "save", "insert", "reset", "apply", "replace",
    }
)
TOOL_NAME_SERVER_SEPARATOR = "__"
RECORD_SEPARATOR = "\n"
TOOL_NAME_WORD_BREAK_PATTERN = r"[_\-]+|(?<=[a-z0-9])(?=[A-Z])"
PROMPT_SUBMIT_EVENT_NAME = "UserPromptSubmit"
TASK_LIST_NUDGE = (
    "The user follows your work in the task list. Give each ask an item in the session's task list"
    " tool and keep each item's status current as the work moves. Remove completed items before the"
    " turn ends, so the list shows only open work."
)
TASK_LIST_NUDGE_ONCE_MARKER_NAME = "tracking_nudge"
FAULT_NOTE_ONCE_MARKER_NAME = "fault_note"
FAULT_NOTE = (
    "Whenever the user names a fault, even as a question, trace and fix it without asking."
    " Generated output needs a step that prevents it and one that repairs it,"
    " for every output of that kind; a code bug needs a fix and a test."
    " Use the open pull request that holds the code."
    " Steps: ~/.claude/docs/rule-guides/fault-reports.md. Any other question gets only an answer."
)
WAKE_OPENING_PATTERN = re.compile(r"<wake\b[^>]*>")
THREAD_MESSAGE_PATTERN = re.compile(
    r"\s*(?:</?(?:project|thread)\b[^>]*>\s*)*<message\s([^>]*)>(.*?)</message>", re.DOTALL
)
TRIGGERING_MESSAGE_MARKER = 'trigger="true"'
SMALLEST_CHANGE_NOTE = (
    "For code changes, make the smallest edit that does what was asked. Unless asked, do not add"
    " documentation, type annotations, options, refactoring, or defensive checks. Handle failures"
    " only when external inputs, files, or calls can corrupt state, lose work, or return wrong"
    " results. Include tests for the change. Copy these lines into the brief of any helper that"
    " builds the change."
)
APOSTROPHE_CLASS = "['’]"
ALL_PROMISED_REPORT_PATTERNS = tuple(
    re.compile(each_pattern, re.IGNORECASE)
    for each_pattern in (
        rf"\bwhen you(?:{APOSTROPHE_CLASS}re| are| get| come) back\b",
        r"\b(?:report|summary|write-?up|recap|results?)\b[^.!?\n]{0,80}?"
        r"\bwill (?:be (?:here|waiting|ready|posted)|follow|land|arrive|come)\b",
        rf"\bI(?:{APOSTROPHE_CLASS}ll| will| am going to)\s+(?:report|post|send|share|update you|let you know"
        r"|follow up|circle back|check back|get back to you)\b[^.!?\n]{0,80}?"
        r"\b(?:when|once|after|later|tomorrow|in the morning)\b",
        rf"\bI(?:{APOSTROPHE_CLASS}ll| will| am going to)\s+report back\b",
    )
)
PROMISE_NEGATOR_PATTERN = re.compile(r"\b(?:no|not|never|none|nothing)\b", re.IGNORECASE)
REPLY_SENTENCE_END_PATTERN = re.compile(r"[.!?\n]")
LIST_ITEM_LINE_PATTERN = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S")
TABLE_ROW_LINE_PATTERN = re.compile(r"^\s*\|.*\|\s*$")
TABLE_SEPARATOR_LINE_PATTERN = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$")
CODE_FENCE_LINE_PATTERN = re.compile(r"^\s*(?:```|~~~)")
REPORT_VERB_ASK_PATTERN = re.compile(
    r"\b(?:report back|summari[sz]e|update me|let me know|tell me (?:when|once|how))\b", re.IGNORECASE
)
REPORT_NOUN_ASK_PATTERN = re.compile(r"\b(?:report|summary|recap)\b", re.IGNORECASE)
LATER_TIME_PATTERN = re.compile(r"\b(?:when|once|after|later|tomorrow|then|at the end)\b", re.IGNORECASE)
LIST_ASK_PATTERN = re.compile(
    r"\blist\s+(?:the|them|all|each|every|what|out)\b"
    r"|\b(?:as|in|into)\s+(?:a\s+)?(?:list|bullets?|table)\b"
    r"|\ba\s+list\s+of\b"
    r"|\bgive\s+me\s+(?:a|the)\s+(?:list|table|bullets?)\b"
    r"|\bbulleted\b",
    re.IGNORECASE,
)
ASK_NEGATOR_PATTERN = re.compile(
    rf"\b(?:no|not|never|none|nothing|without|don{APOSTROPHE_CLASS}t|do not|no need|never mind)\b", re.IGNORECASE
)
PROMPT_CLAUSE_SPLIT_PATTERN = re.compile(r"[.!?;,\n]|(?=\bthen\b)", re.IGNORECASE)
QUOTED_PROMPT_LINE_PATTERN = re.compile(r"^[ \t]*>.*$", re.MULTILINE)
BACKTICK_TEXT_PATTERN = re.compile(r"`[^`]*`")
SPACED_QUOTE_PATTERN = re.compile(r'"[^"]*\s[^"]*"|“[^”]*\s[^”]*”')
REMOVED_PROMPT_TEXT = " "
OPEN_ITEM_LEAD_PATTERN = re.compile(
    r"\b(?:deferred|defer|sidestepped|not (?:yet )?done|left open|still open|remaining|outstanding|open items?"
    r"|unfinished|unresolved|pending|parked|postponed|follow-?ups?|next steps|to-?dos?|loose ends)\b",
    re.IGNORECASE,
)
LEAD_NEGATOR_PATTERN = re.compile(r"\b(?:no|none|nothing|nobody|zero)\b", re.IGNORECASE)
QUOTED_REPLY_LINE_PATTERN = re.compile(r"^\s*>")
ALL_INDENTED_LINE_PREFIXES = (" ", "\t")
OPEN_ITEM_LIST_MINIMUM = 3
LEAD_QUOTED_TEXT_PATTERN = re.compile(r'`[^`]*`|"[^"]*"|“[^”]*”')
COMPLETION_WORD_PATTERN = re.compile(
    rf"(?P<negator>\b(?:not|never|\w+n{APOSTROPHE_CLASS}t)\s+(?:yet\s+|been\s+)?)?"
    r"\b(?:fixed|closed|resolved|removed|passed|passes|completed|merged|landed|addressed|finished|cleared"
    r"|shipped|handled|done|covers)\b",
    re.IGNORECASE,
)
COMPLETION_NEGATOR_GROUP = "negator"
DONE_LEAD_TAIL_PATTERN = re.compile(r"[\s:*_.]*")
GOVERNANCE_BREAK_PATTERN = re.compile(
    r"[,;:.!?()—–]|\b(?:and|or|but|while|after|before|besides|except|beyond|plus)\b", re.IGNORECASE
)
PROMISED_REPORT_REASON_TEMPLATE = (
    'The closing reply promises the user a later report ("{phrase}"), and no typed prompt in this turn asked'
    " for one. Make no such promise in a later reply, and carry the work to completion. If work is still open, do it now. If the"
    " turn waits on a run or a wake you armed, say in one sentence what runs and what you do when it ends."
)
PROMISED_REPORT_KEEP_CONDITION = (
    "Leave the promise as it is only when the reply already says that in one sentence, or when the user's"
    " typed words in this turn asked for a report later."
)
OPEN_ITEM_LIST_REASON_TEMPLATE = (
    'The closing reply lists {count} items under "{lead}", and this turn sent no question through the'
    " native question tool. Read the live state of each item and drop the ones that are done. Act now on each"
    " item you can settle yourself. Put each item that needs the user's judgment in its own AskUserQuestion"
    " call (Codex: request_user_input), with the context in the question text and two or three options whose"
    " effects sit in their descriptions. The first question call after this note can be refused once for the"
    " length of the earlier reply; send the same call again."
)
OPEN_ITEM_LIST_KEEP_CONDITION = (
    "Leave the list as it is only when every listed item is finished work or plain status that needs no"
    " decision from the user, or when the user's typed words in this turn asked for the items as a list or a"
    ' table in chat. A question such as "what did you defer?" asks for an answer, and the open decisions in'
    " that answer still go out as question cards."
)
REWORKED_REPLY_INSTRUCTION = (
    "The user has already read that reply, so leave it as it is and apply this rule in your next reply."
)
SHORT_REPLY_INSTRUCTION = "In your next reply, name what you did in one short line."
CLOSING_REPLY_HOLD_MARKER_NAME = "closing_reply_hold"
ALL_OWN_REASON_OPENINGS = (
    "This turn worked on the user's ask and left the task list unchanged.",
    "The task list shows completed work beside open items",
    "The closing reply promises the user a later report",
    "The closing reply lists",
)
