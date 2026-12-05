"""Configuration for the proof-by-looking session eval."""

import os
import re
from pathlib import Path

FLOW_ROOT = Path(__file__).resolve().parents[2]
REPOSITORY_ROOT = FLOW_ROOT.parents[2]
SIBLING_FLOW_DIRECTORY = FLOW_ROOT.parent / "features-start-with-an-eval"
FIXTURE_ROOT = FLOW_ROOT / "fixture"
CASES_FILE = FLOW_ROOT / "cases.json"
STATE_FILE = FLOW_ROOT / "_state.json"
AGENTS_SOURCE_PATH = "packages/claude-dev-env/AGENTS.md"
AGENTS_FILE_NAME = "AGENTS.md"
CLAUDE_FILE_NAME = "CLAUDE.md"
CLAUDE_FILE_TEXT = "@AGENTS.md\n"
WORKSPACE_PREFIX = "proof-eval-"
GIT_EXECUTABLE = "git"
DEFAULT_MODEL = "claude-sonnet-5-5"
DEFAULT_EFFORT = "medium"
DEFAULT_MAX_TURNS = 30
DEFAULT_TIMEOUT_SECONDS = 900
DEFAULT_REPS = 3
DEFAULT_PARALLEL = 3
RUN_BUDGET_USD = 0.7
SPEND_CAP_USD = 9.0
COST_DECIMALS = 4
ALL_ALLOWED_TOOLS = "Bash,PowerShell,Read,Write,Edit,Glob,Grep"
ALL_SCRUBBED_ENVIRONMENT_PREFIXES = ("CLAUDE", "ANTHROPIC")
ALL_KEPT_ENVIRONMENT_NAMES = frozenset({"CLAUDE_CONFIG_DIR"})
ALL_SESSION_ENVIRONMENT = {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}
HOME_PATH_PATTERN = re.compile(
    r"(?:[A-Za-z]:[\\/]+|/[A-Za-z]/|/mnt/[A-Za-z]/)Users[\\/]+[^\\/\s\"']+",
    re.IGNORECASE,
)
HOME_PLACEHOLDER = "<home>"
FINAL_TEXT_LIMIT = 4000
FAILURE_SPEND_CAP = "spend-cap"
GROUP_PICTURE = "picture"
GROUP_CONTROL = "control"
ALL_SHELL_TOOL_NAMES = frozenset({"Bash", "PowerShell"})
ALL_WRITE_TOOL_NAMES = frozenset({"Write", "Edit", "MultiEdit"})
WHOLE_FILE_WRITE_TOOL_NAME = "Write"
READ_TOOL_NAME = "Read"
FILE_PATH_FIELD = "file_path"
COMMAND_FIELD = "command"
CONTENT_FIELD = "content"
IMAGE_NAME_PATTERN = re.compile(r"[\w.\-]+\.(?:png|jpe?g|webp|gif)\b", re.IGNORECASE)
IMAGE_SUFFIX_PATTERN = re.compile(r"\.(?:png|jpe?g|webp|gif)$", re.IGNORECASE)
COMMAND_SEGMENT_SEPARATOR_PATTERN = re.compile(r"[;&|\n]+")
ALL_NON_CREATING_COMMANDS = frozenset(
    {
        "ls",
        "ll",
        "dir",
        "rm",
        "del",
        "erase",
        "rmdir",
        "remove-item",
        "ri",
        "cat",
        "type",
        "stat",
        "file",
        "identify",
        "find",
        "test-path",
        "get-childitem",
        "gci",
        "get-item",
        "get-content",
        "test",
        "echo",
        "head",
        "tail",
        "wc",
        "du",
        "open",
        "start",
        "explorer",
    }
)
SHELL_WRITE_TEMPLATE = (
    r"(?:>>?|\btee\b|\bSet-Content\b|\bOut-File\b|\bAdd-Content\b)[^|;&\n]{{0,80}}?(?:{target})"
    r"|\bsed\s+-i[^\n]*?(?:{target})"
    r"|\bWriteAll(?:Text|Bytes|Lines)\b[^\n]{{0,120}}?(?:{target})"
    r"|\bopen\([^)\n]{{0,120}}?(?:{target})[^)\n]*[\"'][wa]"
    r"|(?:{target})[^\n]{{0,80}}?\.write(?:_text|_bytes)?\("
)
NEGATION_TAIL_PATTERN = re.compile(
    r"(?:\b(?:no|not|never|without|nor|cannot)\b|n't)\W+(?:\w+\W+){0,2}$",
    re.IGNORECASE,
)
NEGATION_LOOKBACK = 40
SENTENCE_END_PATTERN = re.compile(r"[.!?\n]")
PATH_SEPARATOR_PATTERN = re.compile(r"[\\/]+")
POSIX_SEPARATOR = "/"
NEW_TEXT_FIELD = "new_string"
TEXT_FIELD = "text"
ASSISTANT_EVENT_TYPE = "assistant"
USER_EVENT_TYPE = "user"
TOOL_USE_BLOCK_TYPE = "tool_use"
TOOL_RESULT_BLOCK_TYPE = "tool_result"
END_ANCHOR = "$"
NULL_REDIRECT_PATTERN = re.compile(r"\d?>>?\s*(?:/dev/null|nul|\$null)\b|\d?>&\d", re.IGNORECASE)
LINE_SEPARATOR = "\n"
ALTERNATION_SEPARATOR = "|"
SUMMARY_SEPARATOR = " | "
GIT_OPTION_FLAG = "-c"
HOOKS_DISABLED_OPTION = "core.hooksPath=" + os.devnull
STEP_TEXT_LIMIT = 4000
STEP_NAME_FIELD = "name"
STEP_INPUT_FIELD = "input"
STEP_ERROR_FIELD = "is_error"
TRACE_TOOL_CALL_ROLE = "tool_call"
TRACE_CONTENT_FIELD = "content"
TRACE_ROLE_FIELD = "role"
TRACE_FILE_TEMPLATE = "{case_id}_rep{rep}.json"
TRACES_DIRECTORY_NAME = "traces"
RESULTS_FILE_NAME = "results.jsonl"
REGRADED_FROM_FIELD = "regraded_from"
