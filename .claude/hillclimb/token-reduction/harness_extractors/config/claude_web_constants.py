"""Harness name, events-page field names and reconciliation sources for the Claude web extractor."""

CLAUDE_WEB_HARNESS = "claude-web"

EVENTS_PAGE_LIST_KEY = "data"
ENVELOPE_EVENT_TYPE_KEY = "event_type"
ENVELOPE_PAYLOAD_KEY = "payload"
ENVELOPE_SEQUENCE_KEY = "sequence_num"
FIRST_SEQUENCE_NUMBER = 1

PAYLOAD_TYPE_KEY = "type"
PAYLOAD_SUBTYPE_KEY = "subtype"
PAYLOAD_SESSION_KEY = "session_id"
SYSTEM_EVENT_TYPE = "system"
INIT_SUBTYPE = "init"
ASSISTANT_EVENT_TYPE = "assistant"
RESULT_EVENT_TYPE = "result"
PARENT_TOOL_USE_KEY = "parent_tool_use_id"
MESSAGE_KEY = "message"
MESSAGE_ID_KEY = "id"
CONTROL_REQUEST_EVENT_TYPE = "control_request"
CONTROL_REQUEST_KEY = "request"
FLAG_SETTINGS_SUBTYPE = "apply_flag_settings"
FLAG_SETTINGS_KEY = "settings"
EFFORT_SETTING_KEY = "effortLevel"

RESULT_USAGE_KEY = "usage"
RESULT_MODEL_USAGE_KEY = "modelUsage"
RECORD_INPUT = "input_tokens"
RECORD_CACHE_WRITE = "cache_creation_input_tokens"
RECORD_CACHE_READ = "cache_read_input_tokens"
RECORD_OUTPUT = "output_tokens"
ALL_INPUT_SIDE_RECORD_KEYS = (RECORD_INPUT, RECORD_CACHE_WRITE, RECORD_CACHE_READ)
ALL_BILLED_KEYS_BY_RECORD_KEY = {
    RECORD_INPUT: "inputTokens",
    RECORD_CACHE_WRITE: "cacheCreationInputTokens",
    RECORD_CACHE_READ: "cacheReadInputTokens",
    RECORD_OUTPUT: "outputTokens",
}

RESULT_USAGE_SOURCE = "result.usage"
RESULT_MODEL_USAGE_SOURCE = "result.modelUsage"
