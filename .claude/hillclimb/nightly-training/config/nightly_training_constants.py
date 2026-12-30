"""Centralized constants for the nightly setup training loop."""

from __future__ import annotations

import re
from decimal import Decimal

ALL_VALID_SPLITS: frozenset[str] = frozenset({"train", "holdout"})
ALL_VALID_TEST_RUNNERS: frozenset[str] = frozenset({"pytest", "node", "mixed"})
ALL_VALID_MCP_MODES: frozenset[str] = frozenset({"default", "none"})
ALL_VALID_REASONING_EFFORTS: frozenset[str] = frozenset(
    {"low", "medium", "high", "xhigh", "max"}
)

DEFAULT_MAX_TURNS: int = 40
CONFIG_DIGEST_LENGTH: int = 16
REACTION_ID_LENGTH: int = 10
JSON_INDENT: int = 2

ONE_MILLION: Decimal = Decimal(1000000)
DEFAULT_MIN_GAIN_RATIO: Decimal = Decimal("1.05")
DEFAULT_HOLDOUT_TARGET_GAIN: Decimal = Decimal("4.0")
DEFAULT_PUBLISH_MIN_GAIN: Decimal = Decimal("1.10")
DEFAULT_MAX_SPEND_PER_ACCOUNT_USD: Decimal = Decimal("2.00")

ALL_DEFAULT_MODEL_RATE_SPECS: tuple[tuple[str, str, str, str, str], ...] = (
    ("claude-opus-5-5", "15.00", "18.75", "1.50", "75.00"),
    ("claude-sonnet-5-5", "3.00", "3.75", "0.30", "15.00"),
    ("claude-haiku-5-5", "0.80", "1.00", "0.08", "4.00"),
    ("gpt-6.2-sol", "2.50", "2.50", "0.25", "10.00"),
)
ALL_FAMILY_FALLBACKS: tuple[tuple[str, str], ...] = (
    ("fable", "claude-opus-5-5"),
    ("opus", "claude-opus-5-5"),
    ("sonnet", "claude-sonnet-5-5"),
    ("haiku", "claude-haiku-5-5"),
    ("gpt-", "gpt-6.2-sol"),
)

DEFAULT_MIN_PAIRS: int = 20
DEFAULT_PAIRS_PER_VERDICT: int = 200
DEFAULT_MAX_VERDICTS: int = 2
DEFAULT_BOOTSTRAP_RESAMPLES: int = 2000
DEFAULT_BOOTSTRAP_SEED: int = 20261229
BOOTSTRAP_LOW_QUANTILE: float = 0.025
BOOTSTRAP_HIGH_QUANTILE: float = 0.975
BOOTSTRAP_CI_DECIMALS: int = 4
MAX_PASS_RATE_DROP: float = 0.0
MCNEMAR_ALPHA: float = 0.05
BINOMIAL_BASE: int = 2
DURATION_DECIMALS: int = 3
VERDICT_KEEP: str = "keep"
VERDICT_REVERT: str = "revert"
VERDICT_INCONCLUSIVE: str = "inconclusive"
PAIR_ALTERNATION_MODULUS: int = 2
HOLDOUT_ROTATION_MODULUS: int = 3
BINARY_ABLATION_DIVISOR: int = 2

ALL_BROKER_QUOTA_EXIT_CODES: frozenset[int] = frozenset({3, 4})
ALL_BROKER_ERROR_EXIT_CODES: frozenset[int] = frozenset({2, 6, 127})
BROKER_WAIT_STATUS: str = "wait"
BROKER_NO_USABLE_ACCOUNT_STATUS: str = "no_usable_account"
ALL_BROKER_QUOTA_STATUSES: frozenset[str] = frozenset(
    {BROKER_WAIT_STATUS, BROKER_NO_USABLE_ACCOUNT_STATUS}
)
CLAUDE_CONFIG_DIR_ENV_KEY: str = "CLAUDE_CONFIG_DIR"
DEFAULT_TRIAL_TIMEOUT_SECONDS: int = 300
STDERR_TAIL_LIMIT: int = 240
GRADER_STDERR_TAIL_LIMIT: int = 500
DOCKER_BUILD_TAIL_LIMIT: int = 400
PREREQ_DETAIL_LIMIT: int = 200
DEFAULT_GRADE_TIMEOUT_SECONDS: int = 120
TIMEOUT_EXIT_CODE: int = 124
PATCH_APPLY_ERROR_EXIT_CODE: int = 2
TEST_PATCH_APPLY_ERROR_EXIT_CODE: int = 3
PREREQ_FAILURE_EXIT_CODE: int = 2
DOCKER_BUILD_FAILURE_EXIT_CODE: int = 3
DEFAULT_CERTIFY_WORKERS: int = 4

TAR_DRAIN_CHUNK_BYTES: int = 65536
ALL_STRIPPED_ENV_KEYS: tuple[str, ...] = (
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "NPM_TOKEN",
    "PIP_INDEX_URL",
    "PIP_EXTRA_INDEX_URL",
)
GIT_AUTHOR_NAME_ENV_KEY: str = "GIT_AUTHOR_NAME"
GIT_AUTHOR_EMAIL_ENV_KEY: str = "GIT_AUTHOR_EMAIL"
GIT_COMMITTER_NAME_ENV_KEY: str = "GIT_COMMITTER_NAME"
GIT_COMMITTER_EMAIL_ENV_KEY: str = "GIT_COMMITTER_EMAIL"
PIP_NO_INDEX_ENV_KEY: str = "PIP_NO_INDEX"
PYTHONDONTWRITEBYTECODE_ENV_KEY: str = "PYTHONDONTWRITEBYTECODE"
PYTEST_DISABLE_PLUGIN_AUTOLOAD_ENV_KEY: str = "PYTEST_DISABLE_PLUGIN_AUTOLOAD"
NPM_CONFIG_OFFLINE_ENV_KEY: str = "NPM_CONFIG_OFFLINE"
GIT_TERMINAL_PROMPT_ENV_KEY: str = "GIT_TERMINAL_PROMPT"
GIT_CONFIG_NOSYSTEM_ENV_KEY: str = "GIT_CONFIG_NOSYSTEM"
GIT_CONFIG_GLOBAL_ENV_KEY: str = "GIT_CONFIG_GLOBAL"

ALL_GIT_INIT_CMD: tuple[str, ...] = ("git", "init", "-q")
ALL_GIT_ADD_ALL_CMD: tuple[str, ...] = ("git", "add", "-A")
ALL_GIT_COMMIT_BASE_CMD: tuple[str, ...] = ("git", "commit", "-q", "-m", "base")
ALL_GIT_ROOT_REV_CMD: tuple[str, ...] = ("git", "rev-list", "--max-parents=0", "HEAD")
ALL_GIT_APPLY_CMD: tuple[str, ...] = ("git", "apply", "--whitespace=nowarn", "-")
ALL_GIT_APPLY_FALLBACK_CMD: tuple[str, ...] = (
    "git",
    "apply",
    "--whitespace=nowarn",
    "--ignore-whitespace",
    "-",
)
ALL_STRICT_MCP_CLI_FLAGS: tuple[str, ...] = (
    "--mcp-config",
    '{"mcpServers":{}}',
    "--strict-mcp-config",
)
ALL_CORE_BUILT_IN_TOOLS: tuple[str, ...] = (
    "Read",
    "Edit",
    "Write",
    "Glob",
    "Grep",
    "Bash",
)

MODEL_OPUS: str = "opus"
MODEL_SONNET: str = "sonnet"
MODEL_HAIKU: str = "haiku"
ALL_COARSE_MODEL_CANDIDATES: tuple[tuple[str, str], ...] = (
    (MODEL_SONNET, "medium"),
    (MODEL_SONNET, "high"),
    (MODEL_HAIKU, "high"),
    (MODEL_OPUS, "medium"),
)

HOOK_SCRIPT_RE: re.Pattern[str] = re.compile(
    r"([A-Za-z0-9_.-]+\.(?:py|mjs|js|sh|ts))"
)
AGENTS_DIR_NAME: str = ".agents"
CLAUDE_DIR_NAME: str = ".claude"
GIT_DIR_NAME: str = ".git"
TEMP_FILE_SUFFIX: str = ".tmp"

DECISION_HEADER: str = "ts\tphase\tdecision\twhy\tevidence\tresult\n"
PAUSE_FILENAME: str = "PAUSE"
REACTIONS_FILENAME: str = "reactions.jsonl"
TAB_SEPARATOR: str = "\t"
NEWLINE_SEPARATOR: str = "\n"
DOUBLE_NEWLINE_SEPARATOR: str = "\n\n"
COMMA_SEPARATOR: str = ","
COMMA_SPACE_SEPARATOR: str = ", "
SPACE_SEPARATOR: str = " "

FIX_SUBJECT_RE: re.Pattern[str] = re.compile(r"\bfix\b", re.IGNORECASE)
PR_NUMBER_RE: re.Pattern[str] = re.compile(r"\(#(\d+)\)")
RELEASE_SUBJECT_RE: re.Pattern[str] = re.compile(
    r"^chore\(main\):\s*release\b", re.IGNORECASE
)
SHA_RE: re.Pattern[str] = re.compile(r"\b[0-9a-f]{7,40}\b")
GITHUB_URL_RE: re.Pattern[str] = re.compile(r"https?://github\.com/\S+")
PR_REF_RE: re.Pattern[str] = re.compile(r"\s*\(#\d+\)|\b#\d+\b")
FIX_PREFIX_RE: re.Pattern[str] = re.compile(
    r"^fix(?:\([^)]*\))?:\s*", re.IGNORECASE
)

PYTHON_EXTENSION: str = ".py"
ALL_JS_EXTENSIONS: tuple[str, ...] = (".js", ".mjs", ".cjs", ".ts", ".tsx")
ALL_CODE_EXTENSIONS: frozenset[str] = frozenset(
    {PYTHON_EXTENSION, *ALL_JS_EXTENSIONS, ".sh"}
)
ALL_EXCLUDED_PREFIXES: tuple[str, ...] = (
    ".claude/hillclimb/",
    "skill-archive/",
    "hooks-archived/",
    "rules-archived/",
    "audit-rubrics-archived/",
)
MAX_PROMPT_BODY_LINES: int = 4
MIN_LOG_ENTRY_FIELDS: int = 5

PUBLISHED_DIGESTS_FILENAME: str = "published_digests.json"
PR_DRAFT_FILENAME_PREFIX: str = "pr-draft-"
PR_BRANCH_PREFIX: str = "chore/nightly-trim-"
DEFAULT_PR_BASE_BRANCH: str = "main"
ALL_WINNERS_RELATIVE_PARTS: tuple[str, ...] = (
    ".claude",
    "hillclimb",
    "nightly-training",
    "winners",
)
ALL_PR_LIFECYCLE_SCRIPT_PARTS: tuple[str, ...] = (
    ".agents",
    "skills",
    "pr-lifecycle",
    "scripts",
    "pull_request.py",
)
GITHUB_REPO_SLUG_RE: re.Pattern[str] = re.compile(
    r"github\.com[:/](?P<slug>[^/]+/[^/]+?)(?:\.git)?$"
)
PUBLISH_STATUS_PUBLISHED: str = "published"
PUBLISH_STATUS_HOLDOUT_REJECTED: str = "holdout_rejected"
PUBLISH_STATUS_MATCHES_DEFAULT: str = "matches_default"
PUBLISH_STATUS_ALREADY_PROCESSED: str = "already_processed"
ALL_GIT_WORKTREE_ADD_PREFIX: tuple[str, ...] = ("git", "worktree", "add", "-B")
ALL_GIT_WORKTREE_REMOVE_PREFIX: tuple[str, ...] = (
    "git",
    "worktree",
    "remove",
    "--force",
)
ALL_GIT_PUSH_PREFIX: tuple[str, ...] = ("git", "push", "-u", "origin")
ALL_GIT_ORIGIN_URL_CMD: tuple[str, ...] = ("git", "remote", "get-url", "origin")
GAIN_DISPLAY_DECIMALS: int = 2
HOLDOUT_PUBLISH_DIRNAME: str = "holdout-publish"
HOLDOUT_REPORT_FILENAME: str = "holdout_report.json"
REMOVAL_KEY_HOOKS: str = "removed_hooks"
REMOVAL_KEY_RULES: str = "removed_rules"
REMOVAL_KEY_SKILLS: str = "removed_skills"
REMOVAL_KEY_PLUGINS: str = "removed_plugins"
ALL_REMOVAL_LABELS: tuple[tuple[str, str], ...] = (
    (REMOVAL_KEY_HOOKS, "Removed hooks"),
    (REMOVAL_KEY_RULES, "Removed rules"),
    (REMOVAL_KEY_SKILLS, "Removed skills"),
    (REMOVAL_KEY_PLUGINS, "Removed plugins"),
)
ALL_REMOVAL_NOUNS: tuple[tuple[str, str, str], ...] = (
    (REMOVAL_KEY_HOOKS, "hook", "hooks"),
    (REMOVAL_KEY_RULES, "rule", "rules"),
    (REMOVAL_KEY_SKILLS, "skill", "skills"),
    (REMOVAL_KEY_PLUGINS, "plugin", "plugins"),
)
CHANGE_KEY_MODEL: str = "model_change"
CHANGE_KEY_EFFORT: str = "effort_change"
CHANGE_KEY_MCP: str = "mcp_change"
CHANGE_KEY_TOOLS: str = "tools_change"
ALL_SETTING_CHANGE_PHRASES: tuple[tuple[str, str], ...] = (
    (CHANGE_KEY_MODEL, "model selection"),
    (CHANGE_KEY_EFFORT, "reasoning effort"),
    (CHANGE_KEY_MCP, "tool server configuration"),
    (CHANGE_KEY_TOOLS, "built-in tool list"),
)
ALL_SETTING_CHANGE_LABELS: tuple[tuple[str, str], ...] = (
    (CHANGE_KEY_MODEL, "Model"),
    (CHANGE_KEY_EFFORT, "Reasoning effort"),
    (CHANGE_KEY_MCP, "Tool servers"),
    (CHANGE_KEY_TOOLS, "Built-in tools"),
)
