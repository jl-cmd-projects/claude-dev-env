"""Suite file paths, schema keys and the values a harness suite may name."""

from pathlib import Path

from harness_extractors.config.constants import ANTIGRAVITY_HARNESS, CODEX_HARNESS

EVAL_ROOT = Path(__file__).resolve().parents[2]
SUITE_DIRECTORY = EVAL_ROOT / "harness_suites"
TASKS_PATH = EVAL_ROOT / "tasks.json"
CODEX_SUITE_PATH = SUITE_DIRECTORY / "codex.json"
ANTIGRAVITY_SUITE_PATH = SUITE_DIRECTORY / "antigravity.json"
ALL_SUITE_PATHS_BY_HARNESS = {
    CODEX_HARNESS: CODEX_SUITE_PATH,
    ANTIGRAVITY_HARNESS: ANTIGRAVITY_SUITE_PATH,
}

ALL_SUITE_KEYS = frozenset(
    {
        "harness",
        "model",
        "reasoning_effort",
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

BROKER_ROUTE = "broker"
DIRECT_ROUTE = "direct"
ALL_ROUTES_BY_HARNESS = {
    CODEX_HARNESS: frozenset({BROKER_ROUTE, DIRECT_ROUTE}),
    ANTIGRAVITY_HARNESS: frozenset({DIRECT_ROUTE}),
}

ALL_CODEX_REASONING_EFFORTS = frozenset(
    {"low", "medium", "high", "xhigh", "max", "ultra"}
)
ALL_ANTIGRAVITY_REASONING_EFFORTS = frozenset({"low", "medium", "high", "xhigh", "max"})
ALL_EFFORTS_BY_HARNESS = {
    CODEX_HARNESS: ALL_CODEX_REASONING_EFFORTS,
    ANTIGRAVITY_HARNESS: ALL_ANTIGRAVITY_REASONING_EFFORTS,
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
    }
)
ALL_RESERVED_FLAGS_BY_HARNESS = {
    CODEX_HARNESS: ALL_CODEX_RESERVED_FLAGS,
    ANTIGRAVITY_HARNESS: ALL_ANTIGRAVITY_RESERVED_FLAGS,
}
FLAG_VALUE_SEPARATOR = "="
LONG_FLAG_PREFIX = "--"
SHORT_FLAG_PREFIX = "-"
SHORT_FLAG_LENGTH = 2
