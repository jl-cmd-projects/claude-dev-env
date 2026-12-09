"""Suite file paths, schema keys and the values a harness suite may name."""

from pathlib import Path

from harness_extractors.config.claude_web_constants import CLAUDE_WEB_HARNESS
from harness_extractors.config.constants import ANTIGRAVITY_HARNESS, CODEX_HARNESS

EVAL_ROOT = Path(__file__).resolve().parents[2]
SUITE_DIRECTORY = EVAL_ROOT / "harness_suites"
TASKS_PATH = EVAL_ROOT / "tasks.json"
CODEX_SUITE_PATH = SUITE_DIRECTORY / "codex.json"
ANTIGRAVITY_SUITE_PATH = SUITE_DIRECTORY / "antigravity.json"
CHATGPT_SUITE_PATH = SUITE_DIRECTORY / "chatgpt.json"
CLAUDE_WEB_SUITE_PATH = SUITE_DIRECTORY / "claude_web.json"
CLAUDE_WEB_TASKS_PATH = SUITE_DIRECTORY / "claude_web_tasks.json"
FIXTURE_DIRECTORY = EVAL_ROOT / "fixture"

CHATGPT_HARNESS = "chatgpt-codex-exec"
ALL_SUITE_PATHS_BY_HARNESS = {
    CODEX_HARNESS: CODEX_SUITE_PATH,
    CHATGPT_HARNESS: CHATGPT_SUITE_PATH,
    ANTIGRAVITY_HARNESS: ANTIGRAVITY_SUITE_PATH,
}
CHATGPT_RECORD_HARNESS = "chatgpt"
ALL_RECORD_HARNESSES_BY_SUITE = {
    CODEX_HARNESS: CODEX_HARNESS,
    CHATGPT_HARNESS: CHATGPT_RECORD_HARNESS,
    ANTIGRAVITY_HARNESS: ANTIGRAVITY_HARNESS,
}
CODEX_CLI = "codex"
ANTIGRAVITY_CLI = "agy"
ALL_CLIS_BY_HARNESS = {
    CODEX_HARNESS: CODEX_CLI,
    CHATGPT_HARNESS: CODEX_CLI,
    ANTIGRAVITY_HARNESS: ANTIGRAVITY_CLI,
}

ALL_SUITE_KEYS = frozenset(
    {
        "harness",
        "ladder",
        "account_route",
        "max_turns",
        "timeout_seconds",
        "trials_per_task_per_arm",
        "task_ids",
        "parity_caveats",
        "arms",
    }
)
ALL_SUITE_ARM_KEYS = frozenset(
    {"arm", "hypothesis", "extra_cli_arguments", "prompt_prefix"}
)
ALL_LADDER_STEP_KEYS = frozenset({"ladder_step", "model", "reasoning_effort"})
FIRST_LADDER_STEP = 1

ALL_WEB_SUITE_KEYS = frozenset(
    {
        "harness",
        "ladder",
        "account_route",
        "max_turns",
        "max_capture_events",
        "trials_per_task_per_arm",
        "task_ids",
        "fixture_archive_sha256_prefix",
        "parity_caveats",
        "arms",
    }
)
ALL_WEB_SUITE_ARM_KEYS = frozenset({"arm", "hypothesis", "settings", "run_approved"})
ALL_WEB_SETTING_NAMES = frozenset({"memory", "web_search", "connectors"})
WEB_SETTING_OFF = "off"
ANSWER_TASK_KIND = "answer"
ALL_CLAUDE_WEB_REASONING_EFFORTS = frozenset({"low", "medium", "high", "xhigh", "max"})
FIXTURE_ARCHIVE_SHA256_PREFIX_LENGTH = 12
FIXTURE_ARCHIVE_ROOT_NAME = "fixture/"
ALL_FIXTURE_ARCHIVE_DATE_TIME_PARTS = (2026, 1, 1, 0, 0, 0)
FIXTURE_ARCHIVE_CREATE_SYSTEM = 0
FIXTURE_ARCHIVE_EXTERNAL_ATTRIBUTES = 0

BROKER_ROUTE = "broker"
DIRECT_ROUTE = "direct"
SIGNED_IN_ROUTE = "signed-in"
ALL_ROUTES_BY_HARNESS = {
    CODEX_HARNESS: frozenset({BROKER_ROUTE, DIRECT_ROUTE}),
    CHATGPT_HARNESS: frozenset({BROKER_ROUTE, DIRECT_ROUTE}),
    ANTIGRAVITY_HARNESS: frozenset({SIGNED_IN_ROUTE}),
    CLAUDE_WEB_HARNESS: frozenset({SIGNED_IN_ROUTE}),
}

ALL_CODEX_REASONING_EFFORTS = frozenset(
    {"low", "medium", "high", "xhigh", "max", "ultra"}
)
ALL_ANTIGRAVITY_REASONING_EFFORTS = frozenset({"low", "medium", "high", "xhigh", "max"})
ALL_EFFORTS_BY_CLI = {
    CODEX_CLI: ALL_CODEX_REASONING_EFFORTS,
    ANTIGRAVITY_CLI: ALL_ANTIGRAVITY_REASONING_EFFORTS,
}
MODEL_EFFORT_SEPARATOR = "-"

BASELINE_ARM = "baseline"
BASELINE_HYPOTHESIS = "baseline"
ALL_HYPOTHESES = frozenset(
    {
        BASELINE_HYPOTHESIS,
        "tool-schema-pruning",
        "mcp-connector-gating",
        "user-config-gating",
        "context-compaction",
        "request-count-compression",
        "output-hygiene",
        "combined-gating",
    }
)
MINIMUM_SUITE_TASKS = 5

ALL_CODEX_RESERVED_FLAGS = frozenset(
    {
        "-m",
        "--model",
        "-c",
        "--config",
        "--json",
        "-C",
        "--cd",
        "-s",
        "--sandbox",
        "-o",
        "--output-last-message",
        "-p",
        "--profile",
        "--ephemeral",
        "--skip-git-repo-check",
        "--dangerously-bypass-approvals-and-sandbox",
        "--approve-for-me",
        "--remote",
        "--oss",
        "--worktree",
        "--enable",
        "--trust",
    }
)
ALL_ANTIGRAVITY_RESERVED_FLAGS = frozenset(
    {
        "-p",
        "--print",
        "--prompt",
        "-i",
        "--prompt-interactive",
        "--model",
        "--effort",
        "--output-format",
        "--input-format",
        "--dangerously-skip-permissions",
        "--mode",
        "--settings",
        "-c",
        "--continue",
        "-r",
        "--conversation",
        "--resume",
        "--print-timeout",
        "--project",
        "--remote-agent",
        "--agent",
        "--log-file",
    }
)
ALL_RESERVED_FLAGS_BY_CLI = {
    CODEX_CLI: ALL_CODEX_RESERVED_FLAGS,
    ANTIGRAVITY_CLI: ALL_ANTIGRAVITY_RESERVED_FLAGS,
}
FLAG_VALUE_SEPARATOR = "="
LONG_FLAG_PREFIX = "--"
SHORT_FLAG_PREFIX = "-"
SHORT_FLAG_LENGTH = 2
