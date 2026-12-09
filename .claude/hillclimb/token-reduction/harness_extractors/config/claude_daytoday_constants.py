"""Harness name, transcript layout, field names and record keys for the claude-daytoday extractor."""

from trial_support.config.constants import (
    ALL_GENERATED_FIELD_NAMES,
    ALL_INPUT_FIELD_PAIRS,
)

CLAUDE_DAYTODAY_HARNESS = "claude-daytoday"

PROJECTS_DIRECTORY_NAME = "projects"
SUBAGENTS_DIRECTORY_NAME = "subagents"
SUBAGENT_TRANSCRIPT_PATTERN = "agent-*.jsonl"
TRANSCRIPT_SUFFIX = ".jsonl"

EVENT_TYPE_KEY = "type"
EVENT_SUBTYPE_KEY = "subtype"
SYSTEM_EVENT_TYPE = "system"
COMPACT_BOUNDARY_SUBTYPE = "compact_boundary"
SIDECHAIN_KEY = "isSidechain"
RESULT_SUBTYPE_KEY = "subtype"
RESULT_IS_ERROR_KEY = "is_error"
RESULT_MODEL_USAGE_KEY = "modelUsage"

STDOUT_SOURCE = "stdout"
TRANSCRIPT_SOURCE_PREFIX = "transcript "
RESULT_MODEL_USAGE_SOURCE = "result.modelUsage"

ALL_INPUT_RECORD_KEYS = tuple(each_pair[0] for each_pair in ALL_INPUT_FIELD_PAIRS)
GENERATED_RECORD_KEY = ALL_GENERATED_FIELD_NAMES[0]
ALL_BILLED_KEYS_BY_RECORD_KEY = dict(
    (*ALL_INPUT_FIELD_PAIRS, ALL_GENERATED_FIELD_NAMES)
)
