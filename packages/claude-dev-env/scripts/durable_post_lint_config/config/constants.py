"""Configuration constants for durable GitHub post validation."""

import re

ACTION_GITHUB_MCP_COMMENT = "github-mcp-comment"
ACTION_GITHUB_MCP_POST = "github-mcp-post"
ACTION_ISSUE_COMMENT = "issue-comment"
ACTION_ISSUE_CREATE = "issue-create"
ACTION_ISSUE_EDIT = "issue-edit"
ACTION_PR_COMMENT = "pr-comment"
ACTION_PR_CREATE = "pr-create"
ACTION_PR_EDIT = "pr-edit"
ACTION_PR_REVIEW = "pr-review"

ALL_POST_ACTIONS: frozenset[str] = frozenset(
    {
        ACTION_GITHUB_MCP_COMMENT,
        ACTION_GITHUB_MCP_POST,
        ACTION_ISSUE_COMMENT,
        ACTION_ISSUE_CREATE,
        ACTION_ISSUE_EDIT,
        ACTION_PR_COMMENT,
        ACTION_PR_CREATE,
        ACTION_PR_EDIT,
        ACTION_PR_REVIEW,
    }
)
ALL_BODY_REQUIRED_ACTIONS: frozenset[str] = frozenset(
    {
        ACTION_GITHUB_MCP_COMMENT,
        ACTION_GITHUB_MCP_POST,
        ACTION_ISSUE_COMMENT,
        ACTION_ISSUE_CREATE,
        ACTION_ISSUE_EDIT,
        ACTION_PR_COMMENT,
        ACTION_PR_CREATE,
        ACTION_PR_REVIEW,
    }
)
ALL_TITLE_ACTIONS: frozenset[str] = frozenset({ACTION_PR_CREATE, ACTION_PR_EDIT})
ALL_CONVENTIONAL_TITLE_TYPES: tuple[str, ...] = (
    "build",
    "chore",
    "ci",
    "docs",
    "feat",
    "fix",
    "perf",
    "refactor",
    "revert",
    "style",
    "test",
)
CONVENTIONAL_TITLE_PATTERN: re.Pattern[str] = re.compile(
    rf"^(?:{'|'.join(ALL_CONVENTIONAL_TITLE_TYPES)})(?:\([^)\r\n]+\))?!?: [^\s].*$"
)
ALL_REQUIRED_PR_DESCRIPTION_HEADINGS: tuple[str, ...] = (
    "What this does",
    "Risk",
    "How to revert",
)
ALL_PATH_ANCHORED_VOLATILE_PATH_MARKERS: tuple[str, ...] = (
    ".claude-profile-a/jobs/",
    ".claude/worktrees/",
)
ALL_BARE_VOLATILE_PATH_MARKERS: tuple[str, ...] = (
    "appdata/local/temp",
    "/tmp/",
    "%temp%",
    "$env:temp",
    "$claude_job_dir",
)
BODY_FILE_ENCODING = "utf-8"
CLEAN_EXIT_CODE = 0
CONTENT_FINDING_EXIT_CODE = 1
EMPTY_BODY_CODE = "empty-body"
INPUT_ERROR_EXIT_CODE = 2
PATH_ANCHOR_CHARACTER = "/"
PATH_SEGMENT_START_CHARACTERS = "_-"
BODY_FILE_UNREADABLE_MESSAGE = "body file is not readable UTF-8 text"
BODY_REQUIRED_MESSAGE = "this action requires a body file"
BODY_MUST_NOT_BE_EMPTY_MESSAGE = "body file must contain text"
EDIT_INPUT_REQUIRED_MESSAGE = "pr-edit requires a title or body file"
INVALID_ACTION_MESSAGE = "unsupported durable post action"
INVALID_TITLE_CODE = "invalid-pr-title"
INVALID_TITLE_MESSAGE = (
    "pull request title does not use the repository Conventional Commit form"
)
MISSING_HEADING_CODE = "missing-pr-description-heading"
MISSING_HEADING_MESSAGE_TEMPLATE = "body is missing required heading: {heading}"
TITLE_NOT_ALLOWED_MESSAGE = "this action does not accept a title"
ALL_FINDINGS_CHECKER_PARTS: tuple[str, ...] = (
    "tools",
    "pr_body_preview",
    "all_findings.py",
)
ALL_FINDINGS_MODULE = "tools.pr_body_preview"
ALL_FINDINGS_FLAG = "--all-findings"
ALL_FINDINGS_STANDARD_INPUT = "-"
ALL_FINDINGS_HOOK_PARTS: tuple[str, ...] = (
    ".claude",
    "hooks",
    "request_section_gate.py",
)
ALL_PR_DESCRIPTION_CHECKER_PARTS: tuple[str, ...] = (
    ".github",
    "ci",
    "pr_description_check.py",
)
ALL_REQUEST_GATE_BODY_PARTS: tuple[str, ...] = (
    ".claude",
    "hooks",
    "request_section_gate_body.py",
)
PR_DESCRIPTION_CHECK_RUNNER = (
    "import sys; "
    "sys.path.insert(0, '.github/ci'); "
    "import pr_description_check as c; "
    "title = sys.argv[1] if len(sys.argv) > 1 else ''; "
    "body = sys.stdin.read(); "
    "v = c.description_verdict(title, body); "
    "print(v.summary) if not v.is_ok else None; "
    "raise SystemExit(0 if v.is_ok else 1)"
)
GIT_FOLDER_NAME = ".git"
ALL_FINDINGS_TIMEOUT_SECONDS = 120
ALL_FINDINGS_CODE = "pr-open-hook-finding"
ALL_FINDINGS_UNAVAILABLE_CODE = "pr-open-hook-checker-failed"
ALL_FINDINGS_UNAVAILABLE_MESSAGE_TEMPLATE = (
    "the PR-open hook checker at {root} could not grade this title and body: {detail}"
)
TITLE_REQUIRED_MESSAGE = "pr-create requires a title"
VOLATILE_PATH_CODE = "volatile-local-path"
VOLATILE_PATH_MESSAGE = "body contains a volatile local artifact path"
RELEASE_BRANCH_PREFIX = "release-please--branches--"
ALL_RELEASE_BODY_MARKERS: tuple[str, ...] = (
    ":robot: I have created a release",
    "This PR was generated with [Release Please]",
)
REWRITTEN_RELEASE_BODY_CODE = "rewritten-release-body"
REWRITTEN_RELEASE_BODY_MESSAGE = (
    "release automation reads this body back to recognize its own merge; "
    "keep the generated text whole"
)
ALL_DRAWING_CHECK_ACTIONS: frozenset[str] = frozenset(
    {
        ACTION_GITHUB_MCP_POST,
        ACTION_ISSUE_CREATE,
        ACTION_ISSUE_EDIT,
        ACTION_PR_CREATE,
        ACTION_PR_EDIT,
    }
)
MERMAID_BLOCK_PATTERN: re.Pattern[str] = re.compile(
    r"^[ \t]*(?P<fence>`{3,}|~{3,})[ \t]*mermaid\b[^\n]*$(?P<drawing>.*?)^[ \t]*(?P=fence)",
    re.DOTALL | re.MULTILINE | re.IGNORECASE,
)
MERMAID_DRAWING_GROUP = "drawing"
TOP_SECTION_PATTERN: re.Pattern[str] = re.compile(
    r"^##[ \t]+What this does\b[^\n]*$(?P<top>.*?)(?=^##[ \t]+(?!Why now\b)|\Z)",
    re.DOTALL | re.MULTILINE | re.IGNORECASE,
)
TOP_SECTION_GROUP = "top"
HTML_TAG_PATTERN: re.Pattern[str] = re.compile(r"<[^<>]*>")
DRAWING_TEXT_SEPARATOR = " "
ALL_THEME_LINE_STAGE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(
        rf"(?<![0-9A-Za-z]){each_number}[^0-9A-Za-z\n]{{1,8}}{each_name}(?![0-9A-Za-z])",
        re.IGNORECASE,
    )
    for each_number, each_name in (
        ("1", "Plan"),
        ("2", "Draw"),
        ("3", "Preview"),
        ("5", "Convert"),
        ("6", "Store"),
    )
)
REPOSITORY_PREFIX_PATTERN: re.Pattern[str] = re.compile(
    r"^(?:[A-Za-z][A-Za-z0-9+.-]*://)?(?:[^/@]+@)?(?:[^/:]*\.[^/:]*[/:])?"
)
REPOSITORY_PATH_SEPARATOR = "/"
GIT_SUFFIX = ".git"
REPOSITORY_SEGMENT_COUNT = 2
MINIMUM_THEME_LINE_STAGE_COUNT = 4
FOREIGN_PRODUCTION_LINE_CODE = "foreign-production-line"
FOREIGN_PRODUCTION_LINE_MESSAGE = (
    "the drawing shows the theme production line, which belongs to another "
    "system; draw the flow of the system that holds this pull request, as the "
    "Big picture part of the pr-lifecycle skill's body-sections guide says"
)
