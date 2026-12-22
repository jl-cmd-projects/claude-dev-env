"""Settings, strip texts, and journey prompts for the session-strip terminal drive."""

import re

PLUGIN_RELATIVE_PATH = "packages/session-strip"
EVIDENCE_FOLDER_NAME = "verify-session-strip"
EVIDENCE_STAMP_FORMAT = "%Y%m%d-%H%M%S"
MODEL_NAME = "haiku"
SCREEN_ROWS = 50
SCREEN_COLUMNS = 140
READ_SIZE = 65536
POLL_SECONDS = 0.2
SETTLE_SECONDS = 3.0
SUBMIT_DELAY_SECONDS = 1.0
START_TIMEOUT_SECONDS = 12.0
READY_TIMEOUT_SECONDS = 90.0
TURN_TIMEOUT_SECONDS = 240.0
COMMAND_TIMEOUT_SECONDS = 120.0
ENTER_KEY = "\r"

CLAUDE_EXECUTABLE = "claude"
ALL_STOP_COMMAND_PARTS = ("taskkill", "/T", "/F", "/PID")
TERMINAL_MODULE = "winpty"
ENABLE_TASK_TOOLS_VARIABLE = "CLAUDE_CODE_ENABLE_TODO_TOOLS"
INHERITED_VARIABLE_PATTERN = re.compile(r"^(CLAUDECODE$|CLAUDE_(?!CONFIG_DIR$))")

ALL_SESSION_ARGUMENTS = (
    "--model",
    MODEL_NAME,
    "--setting-sources",
    "local",
    "--strict-mcp-config",
    "--permission-mode",
    "default",
    "--tools",
    "TaskCreate,TaskUpdate,TodoWrite",
)

HEADLINE_NEEDS = "I need you"
HEADLINE_WORKING = "I am working"
HEADLINE_DONE = "I am done. Nothing needed."
HEADLINE_STOPPED = "I stopped before finishing"
ALL_HEADLINES = (HEADLINE_NEEDS, HEADLINE_WORKING, HEADLINE_DONE, HEADLINE_STOPPED)
TRUST_DIALOG_TEXT = "trust this folder"
PROMPT_MARK = "❯"

ASK_PROMPT = (
    "Use your task tools now. Create two tasks named exactly Alpha step and Beta step. "
    "Set Alpha step to in_progress. Then reply with exactly this one line: Ship the strip?"
)
ALL_ASK_SCREEN_TEXTS = (
    HEADLINE_NEEDS,
    "→ Ship the strip?",
    "▶ Alpha step",
    "○ Beta step",
)
FINISH_PROMPT = (
    "Yes. Use your task tools now to set Alpha step and Beta step to completed. "
    "Then reply with exactly one word: finished"
)
ALL_FINISH_SCREEN_TEXTS = (HEADLINE_DONE, "✓ Alpha step", "✓ Beta step")

CONTROL_SEQUENCE_PATTERN = re.compile(
    r"\x1b(?:"
    r"\[(?P<parameters>[0-?]*)[ -/]*(?P<final>[@-~])"
    r"|\][^\x07\x1b]*(?:\x07|\x1b\\)"
    r"|[()][0-9A-Za-z]"
    r"|[@-_=>78]"
    r")"
)
ALL_WIDE_WIDTH_CLASSES = ("W", "F")

SCREEN_LINE_SEPARATOR = "\n"
WIDE_CHARACTER_COLUMNS = 2
NONSPACING_CATEGORY = "Mn"
ALL_PRIVATE_PARAMETER_MARKS = ("?", ">", "<", "=")
ALL_CURSOR_DIRECTIONS = {"A": (-1, 0), "B": (1, 0), "C": (0, 1), "D": (0, -1)}

DOCTOR_COMMAND = "doctor"
RUN_COMMAND = "run"
ENGINE_SCAFFOLD_FILE_NAME = "tsconfig.json"
RAW_LOG_FILE_NAME = "terminal.raw.log"
DEBUG_LOG_FILE_NAME = "claude-debug.log"
REPORT_FILE_NAME = "report.json"
JSON_INDENT = 2
EXPECTED_CHECKPOINT_COUNT = 3
