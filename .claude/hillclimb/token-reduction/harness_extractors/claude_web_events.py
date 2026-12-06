"""Read a saved claude.ai session events page as Claude Code stream-json events.

A claude.ai chat runs as a cloud Claude Code session. The page's
``GET /v1/code/sessions/<id>/events?limit=200`` call, sent from inside the
signed-in page with the header ``anthropic-version: 2023-06-01``, answers
with one JSON object whose ``data`` list holds the session's events newest
first. Each entry is an envelope around one Claude Code stream-json event::

    {"data": [{"event_type": "result", "sequence_num": "25", "payload": {"type": "result", ...}},
              {"event_type": "assistant", "sequence_num": "24", "payload": {"type": "assistant",
               "message": {"id": "msg_a", "model": "m", "usage": {...}}}}, ...]}

``ordered_payloads`` checks each envelope and returns the payloads in
``sequence_num`` order, so payload N is sequence number N and line N of
``session_events_stream`` text. The ``sequence_num`` values must be ASCII
decimal strings that run 1 to N with no gap or repeat, which refuses a
capture that lost its oldest events to the page limit. Each envelope's
``event_type`` must equal its payload's ``type``.

The event readers take the ordered payloads. ``only_event`` returns the one
event of a type and subtype. ``require_one_session`` requires the ``system``
init, assistant and ``result`` events to name one ``session_id``; other
events may name another. ``main_thread_message_ids`` lists the message ids of
assistant events whose ``parent_tool_use_id`` is null or absent.
``reasoning_efforts`` lists the distinct ``effortLevel`` values of the
``control_request`` events whose request subtype is ``apply_flag_settings``,
in first-occurrence order.
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from extract_usage import UsageExtractionRunFatal
from harness_extractors.config.claude_web_constants import (
    ASSISTANT_EVENT_TYPE,
    CONTROL_REQUEST_EVENT_TYPE,
    CONTROL_REQUEST_KEY,
    EFFORT_SETTING_KEY,
    ENVELOPE_EVENT_TYPE_KEY,
    ENVELOPE_PAYLOAD_KEY,
    ENVELOPE_SEQUENCE_KEY,
    EVENTS_PAGE_LIST_KEY,
    FIRST_SEQUENCE_NUMBER,
    FLAG_SETTINGS_KEY,
    FLAG_SETTINGS_SUBTYPE,
    INIT_SUBTYPE,
    MESSAGE_ID_KEY,
    MESSAGE_KEY,
    PARENT_TOOL_USE_KEY,
    PAYLOAD_SESSION_KEY,
    PAYLOAD_SUBTYPE_KEY,
    PAYLOAD_TYPE_KEY,
    RESULT_EVENT_TYPE,
    SYSTEM_EVENT_TYPE,
)
from harness_extractors.telemetry_lines import (
    require_identifier,
    require_object,
    require_text,
)
from token_table_support.config.constants import LINE_TERMINATOR
from token_table_support.strict_json import decode_strict_json


def _page_entries(capture_text: str) -> list[object]:
    try:
        decoded_page = decode_strict_json(capture_text)
    except json.JSONDecodeError as error:
        raise UsageExtractionRunFatal(
            f"events page: malformed JSON: {error.msg}"
        ) from error
    except ValueError as error:
        raise UsageExtractionRunFatal(f"events page: unusable JSON: {error}") from error
    if not isinstance(decoded_page, dict):
        raise UsageExtractionRunFatal("events page must be a JSON object")
    all_entries = decoded_page.get(EVENTS_PAGE_LIST_KEY)
    if not isinstance(all_entries, list) or not all_entries:
        raise UsageExtractionRunFatal(
            f"events page.{EVENTS_PAGE_LIST_KEY} must be a nonempty list"
        )
    return all_entries


def _sequence_number(
    all_envelope_fields: Mapping[str, object], entry_number: int
) -> int:
    sequence_text = all_envelope_fields.get(ENVELOPE_SEQUENCE_KEY)
    if (
        not isinstance(sequence_text, str)
        or not sequence_text.isascii()
        or not sequence_text.isdecimal()
    ):
        raise UsageExtractionRunFatal(
            f"entry {entry_number}: {ENVELOPE_SEQUENCE_KEY} must be a decimal string"
        )
    return int(sequence_text)


def _envelope_payload(
    all_envelope_fields: Mapping[str, object], entry_number: int
) -> dict[str, object]:
    all_payload_fields = all_envelope_fields.get(ENVELOPE_PAYLOAD_KEY)
    if not isinstance(all_payload_fields, dict):
        raise UsageExtractionRunFatal(
            f"entry {entry_number}: {ENVELOPE_PAYLOAD_KEY} must be an object"
        )
    event_type = all_envelope_fields.get(ENVELOPE_EVENT_TYPE_KEY)
    if not isinstance(event_type, str) or event_type != all_payload_fields.get(
        PAYLOAD_TYPE_KEY
    ):
        raise UsageExtractionRunFatal(
            f"entry {entry_number}: {ENVELOPE_EVENT_TYPE_KEY} must be a string equal to {ENVELOPE_PAYLOAD_KEY}.type"
        )
    return all_payload_fields


def ordered_payloads(capture_text: str) -> list[dict[str, object]]:
    """Check each envelope of a saved events page and return the payloads in sequence order.

    Args:
        capture_text: The events page response body.

    Returns:
        The payloads, payload N holding sequence number N.

    Raises:
        UsageExtractionRunFatal: The page is not a JSON object with a
            nonempty ``data`` list, an entry is malformed, an envelope's
            ``event_type`` differs from its payload's ``type``, or the
            sequence numbers repeat, skip, or do not start at 1.
    """
    payload_by_sequence: dict[int, dict[str, object]] = {}
    for each_entry_number, each_entry in enumerate(
        _page_entries(capture_text), start=1
    ):
        if not isinstance(each_entry, dict):
            raise UsageExtractionRunFatal(
                f"entry {each_entry_number}: must be an object"
            )
        sequence_number = _sequence_number(each_entry, each_entry_number)
        if sequence_number in payload_by_sequence:
            raise UsageExtractionRunFatal(
                f"entry {each_entry_number}: sequence_num {sequence_number} repeats"
            )
        payload_by_sequence[sequence_number] = _envelope_payload(
            each_entry, each_entry_number
        )
    all_expected_numbers = range(
        FIRST_SEQUENCE_NUMBER, FIRST_SEQUENCE_NUMBER + len(payload_by_sequence)
    )
    if sorted(payload_by_sequence) != list(all_expected_numbers):
        raise UsageExtractionRunFatal(
            f"sequence_num values must run {FIRST_SEQUENCE_NUMBER} to {len(payload_by_sequence)} with no gap,"
            " so the capture holds every event from the session start"
        )
    return [payload_by_sequence[each_number] for each_number in all_expected_numbers]


def stream_text(all_payloads: list[dict[str, object]]) -> str:
    """Render ordered payloads as stream-json text.

    Args:
        all_payloads: The payloads in sequence order.

    Returns:
        One ASCII JSON payload per line, each ending with a newline.
    """
    return "".join(
        json.dumps(each_payload, ensure_ascii=True) + LINE_TERMINATOR
        for each_payload in all_payloads
    )


def session_events_stream(capture_text: str) -> str:
    """Turn a saved events page into stream-json text in sequence order.

    Args:
        capture_text: The events page response body.

    Returns:
        One ASCII JSON payload per line; line N holds sequence number N.

    Raises:
        UsageExtractionRunFatal: The page fails a check ``ordered_payloads``
            applies.
    """
    return stream_text(ordered_payloads(capture_text))


def only_event(
    all_payloads: list[dict[str, object]], payload_type: str, subtype: str | None
) -> tuple[int, dict[str, object]]:
    """Return the one event of a type, and of a subtype when one is named.

    Args:
        all_payloads: The payloads in sequence order.
        payload_type: The payload ``type`` to match.
        subtype: The payload ``subtype`` to match, or None to match any.

    Returns:
        The event's sequence number and payload.

    Raises:
        UsageExtractionRunFatal: No event or more than one event matches.
    """
    all_matches = [
        (each_line_number, each_payload)
        for each_line_number, each_payload in enumerate(all_payloads, start=1)
        if each_payload.get(PAYLOAD_TYPE_KEY) == payload_type
        and (subtype is None or each_payload.get(PAYLOAD_SUBTYPE_KEY) == subtype)
    ]
    event_name = payload_type if subtype is None else f"{payload_type} {subtype}"
    if len(all_matches) != 1:
        raise UsageExtractionRunFatal(
            f"the capture must hold one {event_name} event, found {len(all_matches)}"
        )
    return all_matches[0]


def _is_session_bound(all_payload_fields: Mapping[str, object]) -> bool:
    payload_type = all_payload_fields.get(PAYLOAD_TYPE_KEY)
    if payload_type in (ASSISTANT_EVENT_TYPE, RESULT_EVENT_TYPE):
        return True
    return (
        payload_type == SYSTEM_EVENT_TYPE
        and all_payload_fields.get(PAYLOAD_SUBTYPE_KEY) == INIT_SUBTYPE
    )


def require_one_session(all_payloads: list[dict[str, object]]) -> None:
    """Require the init, assistant and result events to name one session.

    Args:
        all_payloads: The payloads in sequence order.

    Raises:
        UsageExtractionRunFatal: One of those events lacks a ``session_id``
            or names a second one.
    """
    session_identity: str | None = None
    for each_line_number, each_payload in enumerate(all_payloads, start=1):
        if not _is_session_bound(each_payload):
            continue
        line_session = require_text(
            each_payload.get(PAYLOAD_SESSION_KEY), PAYLOAD_SESSION_KEY, each_line_number
        )
        if session_identity is not None and line_session != session_identity:
            raise UsageExtractionRunFatal(
                f"line {each_line_number}: session_id differs from an earlier event"
            )
        session_identity = line_session


def main_thread_message_ids(all_payloads: list[dict[str, object]]) -> set[object]:
    """List the message ids of the assistant events outside any subagent.

    Args:
        all_payloads: The payloads in sequence order.

    Returns:
        The ``message.id`` of each assistant event whose
        ``parent_tool_use_id`` is null or absent.
    """
    all_message_ids: set[object] = set()
    for each_payload in all_payloads:
        if each_payload.get(PAYLOAD_TYPE_KEY) != ASSISTANT_EVENT_TYPE:
            continue
        if each_payload.get(PARENT_TOOL_USE_KEY) is not None:
            continue
        message = each_payload.get(MESSAGE_KEY)
        if isinstance(message, dict):
            all_message_ids.add(message.get(MESSAGE_ID_KEY))
    return all_message_ids


def _flag_settings(
    all_payload_fields: Mapping[str, object], line_number: int
) -> dict[str, object] | None:
    if all_payload_fields.get(PAYLOAD_TYPE_KEY) != CONTROL_REQUEST_EVENT_TYPE:
        return None
    all_request_fields = all_payload_fields.get(CONTROL_REQUEST_KEY)
    if not isinstance(all_request_fields, dict):
        return None
    if all_request_fields.get(PAYLOAD_SUBTYPE_KEY) != FLAG_SETTINGS_SUBTYPE:
        return None
    field_path = (
        f"{CONTROL_REQUEST_EVENT_TYPE}.{CONTROL_REQUEST_KEY}.{FLAG_SETTINGS_KEY}"
    )
    return require_object(
        all_request_fields.get(FLAG_SETTINGS_KEY), field_path, line_number
    )


def reasoning_efforts(all_payloads: list[dict[str, object]]) -> tuple[str, ...]:
    """List the effort levels the session's flag-settings requests set.

    Args:
        all_payloads: The payloads in sequence order.

    Returns:
        The distinct ``effortLevel`` values in first-occurrence order.

    Raises:
        UsageExtractionRunFatal: A flag-settings request's ``settings`` is
            not an object, or an ``effortLevel`` breaks the identifier grammar.
    """
    all_efforts: list[str] = []
    for each_line_number, each_payload in enumerate(all_payloads, start=1):
        all_settings = _flag_settings(each_payload, each_line_number)
        if all_settings is None or EFFORT_SETTING_KEY not in all_settings:
            continue
        field_path = f"{CONTROL_REQUEST_EVENT_TYPE}.{CONTROL_REQUEST_KEY}.{FLAG_SETTINGS_KEY}.{EFFORT_SETTING_KEY}"
        all_efforts.append(
            require_identifier(
                all_settings[EFFORT_SETTING_KEY], field_path, each_line_number
            )
        )
    return tuple(dict.fromkeys(all_efforts))
