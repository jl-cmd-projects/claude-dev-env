"""Harness names, telemetry field names and summary keys for the harness extractors."""

CODEX_HARNESS = "codex-cli"
ANTIGRAVITY_HARNESS = "antigravity-cli"

CODEX_REQUEST_LINE_TYPE = "token_usage_record"
CODEX_EVENT_LINE_TYPE = "event_msg"
CODEX_TOKEN_COUNT_TYPE = "token_count"
CODEX_TURN_CONTEXT_TYPE = "turn_context"
CODEX_EXEC_TURN_COMPLETED_TYPE = "turn.completed"
CODEX_INPUT = "input_tokens"
CODEX_CACHED_INPUT = "cached_input_tokens"
CODEX_CACHE_WRITE_INPUT = "cache_write_input_tokens"
CODEX_OUTPUT = "output_tokens"
CODEX_REASONING_OUTPUT = "reasoning_output_tokens"
CODEX_TOTAL = "total_tokens"
ALL_CODEX_REQUIRED_USAGE_KEYS = (
    CODEX_INPUT,
    CODEX_CACHED_INPUT,
    CODEX_OUTPUT,
    CODEX_REASONING_OUTPUT,
    CODEX_TOTAL,
)
ALL_CODEX_USAGE_KEYS = frozenset({*ALL_CODEX_REQUIRED_USAGE_KEYS, CODEX_CACHE_WRITE_INPUT})
ALL_CODEX_EXEC_REQUIRED_USAGE_KEYS = (
    CODEX_INPUT,
    CODEX_CACHED_INPUT,
    CODEX_OUTPUT,
    CODEX_REASONING_OUTPUT,
)
ALL_CODEX_EXEC_USAGE_KEYS = frozenset({*ALL_CODEX_EXEC_REQUIRED_USAGE_KEYS, CODEX_CACHE_WRITE_INPUT})
CODEX_THREAD_SOURCE = "thread_token_usage"
CODEX_TOKEN_COUNT_SOURCE = "token_count.total_token_usage"
CODEX_EXEC_SOURCE = "exec turn.completed usage"

ANTIGRAVITY_INIT_EVENT = "init"
ANTIGRAVITY_STEP_EVENT = "step_update"
ANTIGRAVITY_RESULT_EVENT = "result"
ANTIGRAVITY_CONVERSATION_KEY = "conversation_id"
ANTIGRAVITY_INPUT = "input_tokens"
ANTIGRAVITY_OUTPUT = "output_tokens"
ANTIGRAVITY_THINKING = "thinking_tokens"
ANTIGRAVITY_CACHE_READ = "cache_read_tokens"
ANTIGRAVITY_TOTAL = "total_tokens"
ALL_ANTIGRAVITY_USAGE_KEYS = (
    ANTIGRAVITY_INPUT,
    ANTIGRAVITY_OUTPUT,
    ANTIGRAVITY_THINKING,
    ANTIGRAVITY_CACHE_READ,
    ANTIGRAVITY_TOTAL,
)
ANTIGRAVITY_REQUEST_ID_PREFIX = "step-"
ANTIGRAVITY_RESULT_SOURCE = "result.usage"

SUMMARY_TOTAL_KEYS = (
    "input_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
    "output_tokens",
)
