"""Build the ``agy`` print-mode command of one trial, count its turns, and read its result.

::

    agy --output-format stream-json --model <step model> --effort <step effort>
        --dangerously-skip-permissions --log-file <trial log> <arm extra words> --print <prefix + prompt>

``agy -p`` takes the prompt as the flag's value and reads nothing from stdin
in text input mode, so the prompt is the last word. ``agy`` is a native
executable, so the prompt's quote marks reach it intact. The model name
already carries the effort, such as ``claude-opus-5-5-high``, and ``--effort``
repeats it so the session cannot fall back to another effort.

The stream is the telemetry: each ``step_update`` that carries ``usage`` is
one model request, and the ``result`` event holds the session total, the final
response and the status.

The trial's own log names the account ``agy`` signed in with, on its
``applyAuthResult: email=<account>,`` line. The launcher records only the
first 12 hex digits of that name's sha256, the digest the account broker and
``trial_support/provenance.py`` use, so a pair that mixes accounts can be refused.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from harness_launchers.config.constants import (
    ACCOUNT_DIGEST_HEX_LENGTH,
    ALL_ANTIGRAVITY_OUTPUT_WORDS,
    ANTIGRAVITY_EFFORT_FLAG,
    ANTIGRAVITY_EVENT_KEY,
    ANTIGRAVITY_LOG_FILE_FLAG,
    ANTIGRAVITY_MODEL_FLAG,
    ANTIGRAVITY_PERMISSION_FLAG,
    ANTIGRAVITY_PROMPT_FLAG,
    ANTIGRAVITY_RESPONSE_KEY,
    ANTIGRAVITY_RESULT_EVENT,
    ANTIGRAVITY_SIGNED_IN_ACCOUNT_PATTERN,
    ANTIGRAVITY_STATUS_KEY,
    ANTIGRAVITY_STEP_EVENT,
    ANTIGRAVITY_STEP_INDEX_KEY,
    ANTIGRAVITY_USAGE_KEY,
    DECODE_ERROR_HANDLER,
    TEXT_ENCODING,
)
from harness_suites.suite import HarnessSuite, SuiteArm


@dataclass(frozen=True)
class AntigravitySessionEnd:
    status: str
    final_text: str


def antigravity_words(
    suite: HarnessSuite, arm: SuiteArm, prompt: str, log_path: Path, all_executable_words: tuple[str, ...]
) -> list[str]:
    """Return the ``agy`` command of one trial.

    Args:
        suite: The suite at the ladder step that fixes the model and effort.
        arm: The arm whose extra words come before the prompt.
        prompt: The arm's prompt prefix followed by the task prompt.
        log_path: The trial's own ``agy`` log, which names the signed-in account.
        all_executable_words: The words that start ``agy``, its resolved path.

    Returns:
        The words, ending with ``--print <prompt>``.
    """
    return [
        *all_executable_words,
        *ALL_ANTIGRAVITY_OUTPUT_WORDS,
        ANTIGRAVITY_MODEL_FLAG,
        suite.model,
        ANTIGRAVITY_EFFORT_FLAG,
        suite.reasoning_effort,
        ANTIGRAVITY_PERMISSION_FLAG,
        ANTIGRAVITY_LOG_FILE_FLAG,
        str(log_path),
        *arm.extra_cli_arguments,
        ANTIGRAVITY_PROMPT_FLAG,
        prompt,
    ]


def antigravity_turn_key(all_line_fields: dict[str, object]) -> str | None:
    """Return the turn key of one Antigravity stream event, or None when it is no model request.

    ::

        {"event": "step_update", "step_update": {"step_index": 3, "usage": {...}}}  ->  "3"
        {"event": "step_update", "step_update": {"step_index": 2, "step_type": "tool"}}  ->  None

    Args:
        all_line_fields: One decoded stream line.

    Returns:
        The step index as text when the step carries usage, else None.
    """
    if all_line_fields.get(ANTIGRAVITY_EVENT_KEY) != ANTIGRAVITY_STEP_EVENT:
        return None
    step = all_line_fields.get(ANTIGRAVITY_STEP_EVENT)
    if not isinstance(step, dict) or not isinstance(
        step.get(ANTIGRAVITY_USAGE_KEY), dict
    ):
        return None
    step_index = step.get(ANTIGRAVITY_STEP_INDEX_KEY)
    return (
        str(step_index)
        if isinstance(step_index, int) and not isinstance(step_index, bool)
        else None
    )


def antigravity_session_end(stream_path: Path) -> AntigravitySessionEnd | None:
    """Return the status and final response of the stream's last ``result`` event.

    Args:
        stream_path: The captured ``agy --output-format stream-json`` stdout.

    Returns:
        The result, or None when the stream is missing or holds no usable ``result`` event.
    """
    try:
        all_lines = (
            stream_path.read_bytes()
            .decode(TEXT_ENCODING, DECODE_ERROR_HANDLER)
            .splitlines()
        )
    except OSError:
        return None
    last_session_end: AntigravitySessionEnd | None = None
    for each_line in all_lines:
        try:
            all_line_fields = json.loads(each_line)
        except ValueError:
            continue
        if (
            not isinstance(all_line_fields, dict)
            or all_line_fields.get(ANTIGRAVITY_EVENT_KEY) != ANTIGRAVITY_RESULT_EVENT
        ):
            continue
        all_end_fields = all_line_fields.get(ANTIGRAVITY_RESULT_EVENT)
        if not isinstance(all_end_fields, dict):
            continue
        status = all_end_fields.get(ANTIGRAVITY_STATUS_KEY)
        final_text = all_end_fields.get(ANTIGRAVITY_RESPONSE_KEY)
        last_session_end = AntigravitySessionEnd(
            status if isinstance(status, str) else "",
            final_text if isinstance(final_text, str) else "",
        )
    return last_session_end


def antigravity_account_digest(log_path: Path) -> str | None:
    """Return the digest of the account a trial's ``agy`` log names.

    ::

        ... applyAuthResult: email=someone@example.invalid, authMethod=consumer ...
            ->  sha256(b"someone@example.invalid").hexdigest()[:12]

    Args:
        log_path: The trial's ``agy`` log.

    Returns:
        The 12-hex-digit digest, or None when the log is missing, names no
        account, or names two.
    """
    try:
        log_text = log_path.read_bytes().decode(TEXT_ENCODING, DECODE_ERROR_HANDLER)
    except OSError:
        return None
    all_accounts = set(ANTIGRAVITY_SIGNED_IN_ACCOUNT_PATTERN.findall(log_text))
    if len(all_accounts) != 1:
        return None
    signed_in_account = all_accounts.pop()
    return hashlib.sha256(signed_in_account.encode(TEXT_ENCODING)).hexdigest()[:ACCOUNT_DIGEST_HEX_LENGTH]
