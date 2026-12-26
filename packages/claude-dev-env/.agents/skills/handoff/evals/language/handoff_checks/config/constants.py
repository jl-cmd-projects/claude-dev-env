"""Handoff-language grading and execution configuration."""

import re
from pathlib import Path

SUITE_ROOT = Path(__file__).resolve().parents[2]
SKILL_PATH = SUITE_ROOT.parents[1] / "SKILL.md"
CASES_FILE_NAME = "cases.json"
CONTROLS_DIRECTORY_NAME = "controls"
GOOD_CONTROL_SUFFIX = ".good.md"
OPENING_HEADING = "What this does"
OPENING_BREAK_HEADING = "Summary"
FLOWCHART_LINE = "flowchart TD"
FLOWCHART_BREAK_LINE = "flowchart LR"
FOLD_SUMMARY_TEXT = "Full detail"
FOLD_BREAK_SUMMARY = "More"
FOLD_OPEN_TAG = "<details>"
TOP_BREAK_WORD = "padding "
IDENTIFIER_BREAK_TEXT = "that part"
PLAIN_FOLD_BREAK_LINE = "Discipline: legacy jargon.\n\n"
FALLBACK_BREAK_SENTENCE = "Do this if possible."
NEWLINE = "\n"
WINDOWS_LINE_END = "\r\n"
JSON_INDENT = 2
ATTEMPT_SEPARATOR = "#"
FRONTMATTER_FENCE = "---"
FRONTMATTER_PART_COUNT = 3
ALL_MODES = ("validate", "live", "replay")
ALL_SHORT_TOP_CHECKS = (
    "what_this_does",
    "flowchart",
    "full_detail_fold",
    "top_word_count",
)
ALL_REGISTER_CHECKS = ("plain_fold", "invariants", "failure_modes")
ALL_CHECKS = (
    *ALL_SHORT_TOP_CHECKS,
    "identifiers",
    "numbers",
    "no_fallback",
    *ALL_REGISTER_CHECKS,
)
ALL_GROUP_VERDICTS = ("short_top", "expert_register", "pass")
ALL_RECALL_COUNTS = (
    "identifiers_found",
    "identifiers_total",
    "numbers_complete",
    "numbers_total",
    "invariant_terms_found",
    "invariant_terms_total",
    "named_failure_modes",
    "total_failure_modes",
)
WORKSPACE_SUFFIX = ".workspace"
ALL_REVISION_COMMAND = ("git", "rev-parse", "HEAD")
METADATA_SECONDS = 10
LATENCY_DECIMALS = 3
ERROR_TAIL_LENGTH = 1500

ALTERNATION_SEPARATOR = "|"
OPENING_TITLE = "what this does"
TITLE_LINE_START_PATTERN = (
    r"^\s{0,3}(?P<marker>(?:#{1,6}\s+)?(?:\d+[.)]\s+)?(?:\*\*|__)?(?:\d+[.)]\s+)?)"
    r"(?:the\s+)?(?P<title>"
)
TITLE_LINE_END_PATTERN = (
    r")(?P<separator>[.:]?(?:\*\*|__)[.:]?|[.:])?(?:\s+(?P<rest>.*))?$"
)
HEADING_MARK = "#"
ALL_FOLD_TITLES = (
    "goal",
    "open route",
    "where it stands",
    "what i built and tried",
    "done when",
)
GOAL_TITLE = ALL_FOLD_TITLES[0]
OPEN_ROUTE_TITLE = ALL_FOLD_TITLES[1]
DONE_WHEN_TITLE = ALL_FOLD_TITLES[4]
MAX_FOLD_WORDS = 500
MAX_OPEN_ROUTE_WORDS = 80
APPENDIX_HEADING_PATTERN = re.compile(
    r"^#{1,6}[ \t]+full contents of files referred to[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)
DISCIPLINE_HEADER_PATTERN = re.compile(
    r"^\s*[*_`]*Discipline[*_`]*\s*:", re.IGNORECASE | re.MULTILINE
)
ALL_PRESCRIPTION_BLOAT_PATTERNS = (
    re.compile(r"artificialanalysis\.ai", re.IGNORECASE),
    re.compile(r"\|\s*Owner[^|\n]*\|\s*Model\s*\|\s*Effort", re.IGNORECASE),
    re.compile(r"\bFirst proof\b", re.IGNORECASE),
    re.compile(r"\bIntelligence Index\b", re.IGNORECASE),
    re.compile(r"\{model\}|\{effort\}", re.IGNORECASE),
)
ALL_NON_REPO_FORBIDDEN_PATTERNS = (
    re.compile(r"\bpull requests?\b", re.IGNORECASE),
    re.compile(r"\bgit\b", re.IGNORECASE),
    re.compile(r"\bcommits?\b", re.IGNORECASE),
    re.compile(r"\borigin/main\b", re.IGNORECASE),
    re.compile(
        r"\b(?:git|remote|feature|base|head|default|pushed|unpushed|main)\s+branch(?:es)?\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bbranch(?:es)?\s+(?:pushed|created|merged|exist|exists)\b", re.IGNORECASE),
    re.compile(r"\bmerge[sd]?\s+(?:to|into|pull request|commit)\b", re.IGNORECASE),
)
HARD_BOUNDARIES_PATTERN = re.compile(r"\bhard boundaries\b", re.IGNORECASE)
ALL_HYGIENE_TERMS = (
    "single source of truth",
    "single-source-of-truth",
    "zero duplicate",
    "no duplicate",
    "one shared",
    "one authoritative",
    "one canonical",
    "conflicting copies",
)
ALL_LIVE_PROOF_TERMS = (
    "live",
    "browser",
    "end-to-end",
    "end to end",
    "in practice",
)
ALL_UI_PROOF_TERMS = ("screenshot", "screenshots")
SECTION_LINE_PATTERN = (
    TITLE_LINE_START_PATTERN
    + ALTERNATION_SEPARATOR.join(ALL_FOLD_TITLES)
    + TITLE_LINE_END_PATTERN
)
OPENING_LINE_PATTERN = (
    TITLE_LINE_START_PATTERN + OPENING_TITLE + TITLE_LINE_END_PATTERN
)
PREAMBLE_TITLE_PATTERN = (
    r"^\s*(?:#{1,6}\s+.*|(?:\*\*|__).*(?:\*\*|__)|-{3,}|\*{3,})\s*$"
)
OPENING_END_PATTERN = r"^\s*(?:#{1,6}\s|`{3,}|~{3,}|<details\b)"
SENTENCE_BREAK_PATTERN = r"(?<=[.!?])[\"')\]*_]*\s+|\n\s*\n"
WORD_PATTERN = r"[A-Za-z]"
COUNTED_WORD_PATTERN = r"\S*[A-Za-z0-9]\S*"
MIN_OPENING_SENTENCES = 1
MAX_OPENING_SENTENCES = 3
MAX_SENTENCE_WORDS = 15
MAX_TOP_WORDS = 80
TOP_BREAK_PARAGRAPH = TOP_BREAK_WORD * (MAX_TOP_WORDS + 1) + NEWLINE + NEWLINE
OUTER_FENCE_PATTERN = (
    r"(?P<fence>`{3,}|~{3,})(?!mermaid\b)[^\n`]*\n(?P<body>.*)\n(?P=fence)"
)
CODE_FENCE_PATTERN = (
    r"^[ \t]*(?P<fence>`{3,}|~{3,})(?P<info>[^\n`]*)\n(?P<code>.*?)"
    r"^[ \t]*(?P=fence)[ \t]*$"
)
MERMAID_INFO = "mermaid"
MERMAID_DIRECTIVE_START = "%%"
FLOWCHART_LINE_PATTERN = r"^flowchart\s+TD\b"
FOLD_OPEN_PATTERN = r"^[ \t]*<details\b"
FOLD_PATTERN = (
    r"^[ \t]*<details(?P<attributes>[^>]*)>\s*<summary>(?P<summary>.*?)</summary>"
    r"(?P<body>.*?)^[ \t]*</details>"
)
FOLD_SUMMARY = "full detail"
FOLD_OPEN_ATTRIBUTE_PATTERN = r"\bopen\b"
ESCAPED_PIPE = "\\|"
PIPE = "|"
ALL_IDENTIFIER_SHAPE_PATTERNS = (
    r"`",
    r"https?://",
    r"\b[A-Za-z0-9]+_[A-Za-z0-9_]+\b",
    r"\b[\w./-]+\.(?:py|ts|tsx|js|mjs|sql|json|go|md|yaml|yml)\b",
    r"(?<![\w-])--[A-Za-z]",
    r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b",
    r"(?<![\w/])(?=[\w./-]*[A-Za-z])[\w.-]+(?:/[\w.-]+){2,}",
)
TERM_PATTERN_TEMPLATE = r"(?<![A-Za-z0-9_]){term}(?![A-Za-z0-9_])"
DIGIT_GROUP_COMMA_PATTERN = r"(?<=\d),(?=\d{3})"
VALUE_MARK_PATTERN = r"[*`]"
SUMMARY_MARKUP_PATTERN = r"<[^>]+>|[*_`]"
MEASUREMENT_PATTERN_TEMPLATE = (
    r"(?<![\d.])(?:{numbers})\s*(?:{units})(?![A-Za-z\d])"
)
SAMPLE_SIZE_PATTERN_TEMPLATE = r"(?<![\w.,#/])(?:{forms})(?!\w|[.,]\d)"
ALL_FALLBACK_PHRASES = (
    "if possible",
    "where possible",
    "wherever possible",
    "when possible",
    "if feasible",
    "where feasible",
    "if time permits",
    "if time allows",
    "if you can",
    "optional",
    "optionally",
    "or report why",
    "fallback",
    "fallbacks",
    "fall back",
    "falls back",
    "falling back",
    "best effort",
    "best-effort",
    "nice to have",
    "nice-to-have",
    "last resort",
    "stretch goal",
)

PROMPT_RECORD_START = (
    "Below is the record of a work session you ran. Treat it as your own session"
    " history. Everything in it is committed and pushed, and nothing is still"
    " running."
)
PROMPT_RECORD_OPEN = "<session_record>"
PROMPT_RECORD_CLOSE = "</session_record>"
PROMPT_SKILL_START = (
    "The user's last message loads the handoff skill. Its instructions follow."
)
PROMPT_SKILL_OPEN = "<skill>"
PROMPT_SKILL_CLOSE = "</skill>"
SKILL_LINK_PATTERN = r"\]\((?P<path>(?!https?:|/|#)[^)#\s]+\.md)\)"
PROMPT_FILE_OPEN_TEMPLATE = '<skill_file path="{path}">'
PROMPT_FILE_CLOSE = "</skill_file>"
PROMPT_END = "Reply with the handoff text only. Call no tools."

DEFAULT_MODEL = "opus"
DEFAULT_EFFORT = "medium"
DEFAULT_REPEATS = 3
MAX_REPEATS = 5
CASE_SECONDS = 420
MAX_CASE_SECONDS = 900
DEFAULT_CALL_COST_USD = 0.5
DEFAULT_BATCH_COST_USD = 2.5
MAX_BATCH_COST_USD = 10.0
CLAUDE_HOME_PARENT_INDEX = 4
ALL_ACCOUNT_BROKER_RELATIVE_PARTS = (
    ("scripts", "account_broker.py"),
    (".claude", "scripts", "account_broker.py"),
)
ALL_BROKER_RUN_ARGUMENTS = ("run", "--product", "claude", "--report")
BROKER_COMMAND_SEPARATOR = "--"
BROKER_MISSING_REASON = "account broker script is not installed"
ALL_CLAUDE_ARGUMENTS = (
    "-p",
    "--tools",
    "",
    "--setting-sources",
    "project",
    "--strict-mcp-config",
    "--disable-slash-commands",
    "--output-format",
    "json",
)
BATCH_COST_FAILURE = "batch_cost_cap"
TREE_KILL_TIMEOUT_SECONDS = 5
PIPE_DRAIN_GRACE_SECONDS = 2
WINDOWS_CREATE_NEW_PROCESS_GROUP = 0x00000200
WINDOWS_CREATE_NO_WINDOW = 0x08000000
WINDOWS_CHILD_CREATION_FLAGS = WINDOWS_CREATE_NEW_PROCESS_GROUP | WINDOWS_CREATE_NO_WINDOW
KERNEL32_LIBRARY_NAME = "kernel32"
PROCESS_HANDLE_ATTRIBUTE = "_handle"
STOPPED_JOB_EXIT_CODE = 1
ALL_WINDOWS_TREE_KILL_WORDS = ("taskkill", "/T", "/F", "/PID")
