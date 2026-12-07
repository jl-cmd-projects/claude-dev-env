"""Read a saved Claude web events page as one trial's telemetry, and refuse a page that is not one complete single-prompt chat.

::

    events page -> harness_extractors.claude_web_events.ordered_payloads
        malformed, or a sequence that does not start at 1     refused: capture-unusable
        more than max_capture_events events                    refused: capture-too-long
        no init event, two init events, or two sessions        refused: capture-unusable
        prompts: user events outside a subagent that hold
        no tool_result; none, or more than max_turns           refused: capture-turns
    efforts -> the effortLevel values of the apply_flag_settings requests
        any value other than the step's effort                 TrialItemBlocked: served-model-mismatch
        no value, so nothing confirms the step's effort        TrialItemBlocked: served-model-mismatch
    stream  -> the payloads as stream-json, then trial_support.reconcile.reduce_stream
        served model, input-side totals, terminal subtype      TrialItemBlocked, as for a Claude Code trial

A refused page raises ``CaptureRunFatal``, and the import exits 2. A blocked
trial raises ``TrialItemBlocked``, and the import exits 1. Neither writes a
record. The init event names the chat's session. Only the first 12 hex
digits of its SHA-256 leave this module, so no session id reaches a record.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass

from extract_usage import UsageExtractionRunFatal
from harness_extractors.claude_web_events import (
    only_event,
    ordered_payloads,
    reasoning_efforts,
    require_one_session,
    stream_text,
)
from harness_extractors.config.claude_web_constants import (
    INIT_SUBTYPE,
    MESSAGE_KEY,
    PARENT_TOOL_USE_KEY,
    PAYLOAD_SESSION_KEY,
    PAYLOAD_TYPE_KEY,
    SYSTEM_EVENT_TYPE,
)
from harness_suites.web_suite import ClaudeWebSuite
from token_table_support.config.constants import TEXT_ENCODING
from trial_support.config.constants import FAILURE_MODEL_MISMATCH
from trial_support.config.web_capture_constants import (
    BLOCK_TEXT_KEY,
    BLOCK_TYPE_KEY,
    FAILURE_CAPTURE_TOO_LONG,
    FAILURE_CAPTURE_TURNS,
    FAILURE_CAPTURE_UNUSABLE,
    MESSAGE_CONTENT_KEY,
    PROMPT_TEXT_SEPARATOR,
    SESSION_DIGEST_LENGTH,
    TEXT_BLOCK_TYPE,
    TOOL_RESULT_BLOCK_TYPE,
    USER_EVENT_TYPE,
)
from trial_support.definitions import TrialItemBlocked, TrialRunFatal
from trial_support.reconcile import StreamReduction, reduce_stream


class CaptureRunFatal(TrialRunFatal):
    """A saved page is not one complete single-prompt chat, so the import exits 2 and writes nothing."""

    def __init__(self, label: str, detail: str) -> None:
        super().__init__(f"{label}: {detail}")
        self.label = label


@dataclass(frozen=True)
class WebCapture:
    event_count: int
    prompt_count: int
    prompt_text: str
    session_digest: str
    all_reasoning_efforts: tuple[str, ...]
    reduction: StreamReduction


def _ordered(capture_text: str, max_capture_events: int) -> list[dict[str, object]]:
    try:
        all_payloads = ordered_payloads(capture_text)
    except UsageExtractionRunFatal as error:
        raise CaptureRunFatal(FAILURE_CAPTURE_UNUSABLE, str(error)) from error
    if len(all_payloads) > max_capture_events:
        raise CaptureRunFatal(
            FAILURE_CAPTURE_TOO_LONG,
            f"{len(all_payloads)} events; the suite allows {max_capture_events}",
        )
    return all_payloads


def _session_digest(all_payloads: list[dict[str, object]]) -> str:
    try:
        _, all_init_fields = only_event(all_payloads, SYSTEM_EVENT_TYPE, INIT_SUBTYPE)
        require_one_session(all_payloads)
    except UsageExtractionRunFatal as error:
        raise CaptureRunFatal(FAILURE_CAPTURE_UNUSABLE, str(error)) from error
    session_identity = str(all_init_fields.get(PAYLOAD_SESSION_KEY))
    return hashlib.sha256(session_identity.encode(TEXT_ENCODING)).hexdigest()[
        :SESSION_DIGEST_LENGTH
    ]


def _prompt_blocks(all_payload_fields: Mapping[str, object]) -> list[object] | None:
    if all_payload_fields.get(PAYLOAD_TYPE_KEY) != USER_EVENT_TYPE:
        return None
    if all_payload_fields.get(PARENT_TOOL_USE_KEY) is not None:
        return None
    message = all_payload_fields.get(MESSAGE_KEY)
    content = message.get(MESSAGE_CONTENT_KEY) if isinstance(message, dict) else None
    if isinstance(content, str):
        return [{BLOCK_TYPE_KEY: TEXT_BLOCK_TYPE, BLOCK_TEXT_KEY: content}]
    all_blocks = content if isinstance(content, list) else []
    is_tool_answer = any(
        isinstance(each_block, dict)
        and each_block.get(BLOCK_TYPE_KEY) == TOOL_RESULT_BLOCK_TYPE
        for each_block in all_blocks
    )
    return None if is_tool_answer else all_blocks


def prompt_texts(all_payloads: list[dict[str, object]]) -> list[str]:
    """List the text of every prompt the chat's user sent.

    ::

        {"type": "user", "message": {"content": [{"type": "text", "text": "Count..."}]}}   a prompt
        {"type": "user", "message": {"content": [{"type": "tool_result", ...}]}}          a tool answer
        {"type": "user", "parent_tool_use_id": "toolu_1", ...}                           a subagent turn

    Args:
        all_payloads: The payloads in sequence order.

    Returns:
        One entry per prompt: its text blocks joined by newlines.
    """
    all_prompts: list[str] = []
    for each_payload in all_payloads:
        all_blocks = _prompt_blocks(each_payload)
        if all_blocks is None:
            continue
        all_prompts.append(
            PROMPT_TEXT_SEPARATOR.join(
                each_block[BLOCK_TEXT_KEY]
                for each_block in all_blocks
                if isinstance(each_block, dict)
                and each_block.get(BLOCK_TYPE_KEY) == TEXT_BLOCK_TYPE
                and isinstance(each_block.get(BLOCK_TEXT_KEY), str)
            )
        )
    return all_prompts


def _efforts(
    all_payloads: list[dict[str, object]], step_effort: str
) -> tuple[str, ...]:
    try:
        all_efforts = reasoning_efforts(all_payloads)
    except UsageExtractionRunFatal as error:
        raise CaptureRunFatal(FAILURE_CAPTURE_UNUSABLE, str(error)) from error
    if not all_efforts:
        raise TrialItemBlocked(
            FAILURE_MODEL_MISMATCH,
            f"the chat set no effort, so nothing confirms the step's {step_effort}",
        )
    if any(each_effort != step_effort for each_effort in all_efforts):
        raise TrialItemBlocked(
            FAILURE_MODEL_MISMATCH,
            f"the chat set effort {list(all_efforts)}; the step runs {step_effort}",
        )
    return all_efforts


def read_web_capture(capture_text: str, suite: ClaudeWebSuite) -> WebCapture:
    """Check a saved events page and reduce it to one trial's records.

    Args:
        capture_text: The events page response body.
        suite: The Claude web suite at the import's ladder step.

    Returns:
        The page's event and prompt counts, its one prompt's text, its session
        digest, the efforts it set, and the reduction of its stream.

    Raises:
        CaptureRunFatal: The page breaks a rule the module docstring lists.
        TrialItemBlocked: The chat set another effort or none, or ``reduce_stream`` blocks the trial.
    """
    all_payloads = _ordered(capture_text, suite.max_capture_events)
    session_digest = _session_digest(all_payloads)
    all_prompts = prompt_texts(all_payloads)
    if not 1 <= len(all_prompts) <= suite.max_turns:
        raise CaptureRunFatal(
            FAILURE_CAPTURE_TURNS,
            f"{len(all_prompts)} prompts; the suite allows 1 to {suite.max_turns}",
        )
    all_efforts = _efforts(all_payloads, suite.reasoning_effort)
    reduction = reduce_stream(stream_text(all_payloads), suite.model)
    return WebCapture(
        len(all_payloads),
        len(all_prompts),
        all_prompts[0],
        session_digest,
        all_efforts,
        reduction,
    )
