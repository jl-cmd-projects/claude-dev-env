"""Reduce one claude-daytoday trial's stream and transcripts to usage records.

A ``claude -p`` trial writes its requests to three places. Default stream-json
stdout holds the main thread's requests and the subagent requests that call a
tool. The main transcript ``<config>/projects/<project>/<session>.jsonl``
holds every main-thread request. Each subagent transcript
``<config>/projects/<project>/<session>/subagents/agent-*.jsonl`` holds every
request of one subagent, text-only requests included. This module reads all
of them and keeps one record per ``message.id``::

    stdout       msg_a (main), msg_b (subagent tool call)
    transcripts  msg_a (main), msg_b, msg_c (subagent text only)
    records      msg_a, msg_b, msg_c in first-occurrence order, stdout first

Each assistant line goes through ``extract_usage.parse_record``, so ids,
models and counts follow the grammar and bound the table builder enforces,
and a ``<synthetic>`` placeholder is dropped. Two lines of one id must agree
on model, on the three input-side counts and on the thread; any difference
stops the extraction. Their generated count is the largest one seen, since
stream snapshots carry partial counts. A stdout event is main-thread when its
``parent_tool_use_id`` is null; a transcript line is main-thread when its
``isSidechain`` boolean is false. Every main-thread request must use the step
model; subagent requests may use another.

The last stdout ``result`` event is the billing total. Its subtype and
``is_error`` follow ``trial_support.reconcile``: ``success`` and
``error_max_turns`` are kept, ``success`` with ``is_error`` set stops the
extraction, ``error_max_turns`` after a ``<synthetic>`` placeholder in any
source stops it, and any other subtype stops it. For each model, each of the
three input-side counts summed over its requests is compared with
``result.modelUsage``:

    equal                     no aggregate record
    records above modelUsage  stop
    records below modelUsage  one record "modelusage.<model>" holding the
                              three differences and 0 generated tokens
    model with no request     one record "modelusage.<model>" holding the
                              four modelUsage counts, as reconcile writes

The table builder counts a ``modelusage.`` record in the token sums and never
as a request, so the cumulative input of the records equals the billed input.
A request model with no ``modelUsage`` entry stops the extraction.
``output_tokens_final`` is set only when each billed model's generated sum
over all records equals its ``outputTokens``. Every stop raises
``ClaudeDaytodayUsageRunFatal``, which names the ``trial_support`` failure label.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from extract_usage import UsageExtractionRunFatal, UsageRecord, parse_record
from harness_extractors.config.claude_daytoday_constants import (
    ALL_BILLED_KEYS_BY_RECORD_KEY,
    ALL_INPUT_RECORD_KEYS,
    CLAUDE_DAYTODAY_HARNESS,
    COMPACT_BOUNDARY_SUBTYPE,
    EVENT_SUBTYPE_KEY,
    EVENT_TYPE_KEY,
    GENERATED_RECORD_KEY,
    PROJECTS_DIRECTORY_NAME,
    RESULT_IS_ERROR_KEY,
    RESULT_MODEL_USAGE_KEY,
    RESULT_MODEL_USAGE_SOURCE,
    RESULT_SUBTYPE_KEY,
    SIDECHAIN_KEY,
    STDOUT_SOURCE,
    SUBAGENT_TRANSCRIPT_PATTERN,
    SUBAGENTS_DIRECTORY_NAME,
    SYSTEM_EVENT_TYPE,
    TRANSCRIPT_SOURCE_PREFIX,
    TRANSCRIPT_SUFFIX,
)
from harness_extractors.telemetry_lines import (
    HarnessExtraction,
    iter_telemetry_objects,
    require_count,
    require_object,
)
from token_table_support.config.constants import (
    IDENTIFIER_PATTERN,
    MODEL_USAGE_RECORD_PREFIX,
)
from trial_support.config.constants import (
    ASSISTANT_EVENT_TYPE,
    FAILURE_API_ERROR,
    FAILURE_INPUT_MISMATCH,
    FAILURE_MODEL_MISMATCH,
    FAILURE_NO_REQUESTS,
    FAILURE_NO_TERMINAL_EVENT,
    FAILURE_TERMINAL_SUBTYPE,
    FAILURE_UNUSABLE_STREAM,
    MAX_TURNS_SUBTYPE,
    PARENT_TOOL_USE_KEY,
    SUCCESS_SUBTYPE,
    TERMINAL_EVENT_TYPE,
)


class ClaudeDaytodayUsageRunFatal(UsageExtractionRunFatal):
    """Stop the extraction and name the ``trial_support`` failure label for the trial log."""

    def __init__(self, failure_code: str, detail: str) -> None:
        super().__init__(f"{failure_code}: {detail}")
        self.failure_code = failure_code


@dataclass(frozen=True)
class _Request:
    record: UsageRecord
    is_main_thread: bool
    source: str


@dataclass(frozen=True)
class _SourceLines:
    source: str
    is_stdout: bool
    all_lines: tuple[tuple[int, dict[str, object]], ...]


def main_transcript_path(
    config_dir: Path, project_dir_name: str, session_id: str
) -> Path:
    """Return the main transcript path of one session.

    Args:
        config_dir: The account's ``CLAUDE_CONFIG_DIR``.
        project_dir_name: The session's folder name under ``projects``.
        session_id: The session id.

    Returns:
        ``<config_dir>/projects/<project_dir_name>/<session_id>.jsonl``.

    Raises:
        UsageExtractionRunFatal: The folder name or the session id is empty,
            ``.``, ``..`` or holds a path separator.
    """
    project_directory = _project_directory(config_dir, project_dir_name)
    return project_directory / f"{_path_component(session_id)}{TRANSCRIPT_SUFFIX}"


def subagent_transcript_paths(
    config_dir: Path, project_dir_name: str, session_id: str
) -> tuple[Path, ...]:
    """Return the session's subagent transcripts in sorted order.

    Args:
        config_dir: The account's ``CLAUDE_CONFIG_DIR``.
        project_dir_name: The session's folder name under ``projects``.
        session_id: The session id.

    Returns:
        Every ``agent-*.jsonl`` file under
        ``<config_dir>/projects/<project_dir_name>/<session_id>/subagents/``,
        or no path when that folder is missing.

    Raises:
        UsageExtractionRunFatal: The folder name or the session id is empty,
            ``.``, ``..`` or holds a path separator.
    """
    project_directory = _project_directory(config_dir, project_dir_name)
    subagents_directory = (
        project_directory / _path_component(session_id) / SUBAGENTS_DIRECTORY_NAME
    )
    return tuple(
        sorted(
            each_path
            for each_path in subagents_directory.glob(SUBAGENT_TRANSCRIPT_PATTERN)
            if each_path.is_file()
        )
    )


def _project_directory(config_dir: Path, project_dir_name: str) -> Path:
    return config_dir / PROJECTS_DIRECTORY_NAME / _path_component(project_dir_name)


def _path_component(name: str) -> str:
    if (
        name in ("", ".", "..")
        or "/" in name
        or "\\" in name
        or Path(name).name != name
    ):
        raise UsageExtractionRunFatal(f"{name!r} is not a single path component")
    return name


def unlogged_input_tokens_by_model(extraction: HarnessExtraction) -> dict[str, int]:
    """Return the billed input-side tokens no logged request carries, by model.

    Args:
        extraction: The result of ``extract_claude_daytoday_usage``.

    Returns:
        For each model with a ``modelusage.`` aggregate record, the sum of that
        record's uncached input, cache write and cache read tokens.
    """
    return {
        each_record.model: _input_side_total(each_record)
        for each_record in extraction.all_records
        if each_record.message_id.startswith(MODEL_USAGE_RECORD_PREFIX)
    }


def _input_side_total(record: UsageRecord) -> int:
    return (
        record.uncached_input_tokens
        + record.cache_write_tokens
        + record.cache_read_tokens
    )


def _source_lines(source: str, text: str, is_stdout: bool) -> _SourceLines:
    try:
        all_lines = tuple(iter_telemetry_objects(text))
    except UsageExtractionRunFatal as error:
        raise ClaudeDaytodayUsageRunFatal(
            FAILURE_UNUSABLE_STREAM, f"{source} {error}"
        ) from error
    return _SourceLines(source=source, is_stdout=is_stdout, all_lines=all_lines)


def _is_main_thread(
    all_line_fields: Mapping[str, object], source_lines: _SourceLines, line_number: int
) -> bool:
    if source_lines.is_stdout:
        return all_line_fields.get(PARENT_TOOL_USE_KEY) is None
    is_sidechain = all_line_fields.get(SIDECHAIN_KEY)
    if not isinstance(is_sidechain, bool):
        raise ClaudeDaytodayUsageRunFatal(
            FAILURE_UNUSABLE_STREAM,
            f"{source_lines.source} line {line_number}: {SIDECHAIN_KEY} must be a boolean",
        )
    return not is_sidechain


def _input_side(record: UsageRecord) -> tuple[int, int, int]:
    return (
        record.uncached_input_tokens,
        record.cache_write_tokens,
        record.cache_read_tokens,
    )


def _merged(earlier: _Request, later: _Request, location: str) -> _Request:
    message_id = earlier.record.message_id
    if earlier.record.model != later.record.model:
        raise ClaudeDaytodayUsageRunFatal(
            FAILURE_UNUSABLE_STREAM,
            f"{location}: message.id {message_id} seen with models"
            f" {earlier.record.model} in {earlier.source} and {later.record.model}",
        )
    if _input_side(earlier.record) != _input_side(later.record):
        raise ClaudeDaytodayUsageRunFatal(
            FAILURE_UNUSABLE_STREAM,
            f"{location}: message.id {message_id} seen with input-side counts"
            f" {_input_side(earlier.record)} in {earlier.source}"
            f" and {_input_side(later.record)}",
        )
    if earlier.is_main_thread != later.is_main_thread:
        raise ClaudeDaytodayUsageRunFatal(
            FAILURE_UNUSABLE_STREAM,
            f"{location}: message.id {message_id} is main-thread in one source"
            f" and a subagent request in another, first seen in {earlier.source}",
        )
    if later.record.generated_tokens > earlier.record.generated_tokens:
        return replace(earlier, record=later.record)
    return earlier


def _collect_requests(
    all_source_lines: Sequence[_SourceLines],
) -> tuple[list[_Request], int]:
    requests_by_id: dict[str, _Request] = {}
    placeholder_count = 0
    for each_source_lines in all_source_lines:
        for each_line_number, each_fields in each_source_lines.all_lines:
            if each_fields.get(EVENT_TYPE_KEY) != ASSISTANT_EVENT_TYPE:
                continue
            location = f"{each_source_lines.source} line {each_line_number}"
            try:
                record = parse_record(each_fields, each_line_number)
            except UsageExtractionRunFatal as error:
                raise ClaudeDaytodayUsageRunFatal(
                    FAILURE_UNUSABLE_STREAM, f"{each_source_lines.source} {error}"
                ) from error
            if record is None:
                placeholder_count += 1
                continue
            request = _Request(
                record=record,
                is_main_thread=_is_main_thread(
                    each_fields, each_source_lines, each_line_number
                ),
                source=each_source_lines.source,
            )
            earlier = requests_by_id.get(record.message_id)
            requests_by_id[record.message_id] = (
                request if earlier is None else _merged(earlier, request, location)
            )
    return list(requests_by_id.values()), placeholder_count


def _require_requests(all_requests: list[_Request], placeholder_count: int) -> None:
    if all_requests:
        return
    if placeholder_count:
        raise ClaudeDaytodayUsageRunFatal(
            FAILURE_API_ERROR,
            f"only {placeholder_count} API-error placeholder messages",
        )
    raise ClaudeDaytodayUsageRunFatal(
        FAILURE_NO_REQUESTS, "the stream and transcripts hold no assistant requests"
    )


def _terminal_event(
    stdout_lines: _SourceLines, placeholder_count: int
) -> tuple[int, dict[str, object]]:
    all_terminal = [
        each_line
        for each_line in stdout_lines.all_lines
        if each_line[1].get(EVENT_TYPE_KEY) == TERMINAL_EVENT_TYPE
    ]
    if not all_terminal:
        raise ClaudeDaytodayUsageRunFatal(
            FAILURE_NO_TERMINAL_EVENT, "the stream has no result event"
        )
    line_number, all_terminal_fields = all_terminal[-1]
    subtype = all_terminal_fields.get(RESULT_SUBTYPE_KEY)
    is_error = all_terminal_fields.get(RESULT_IS_ERROR_KEY)
    if subtype == SUCCESS_SUBTYPE and is_error is True:
        raise ClaudeDaytodayUsageRunFatal(
            FAILURE_API_ERROR,
            f"result event subtype {subtype!r}, is_error {is_error!r}",
        )
    if subtype == MAX_TURNS_SUBTYPE and placeholder_count:
        raise ClaudeDaytodayUsageRunFatal(
            FAILURE_API_ERROR,
            f"result event subtype {subtype!r} after an API-error placeholder",
        )
    if subtype not in (SUCCESS_SUBTYPE, MAX_TURNS_SUBTYPE):
        raise ClaudeDaytodayUsageRunFatal(
            FAILURE_TERMINAL_SUBTYPE,
            f"result event subtype {subtype!r}, is_error {is_error!r}",
        )
    return line_number, all_terminal_fields


def _require_served_model(all_requests: list[_Request], step_model: str) -> None:
    all_main_models = sorted(
        {each.record.model for each in all_requests if each.is_main_thread}
    )
    if all_main_models != [step_model]:
        raise ClaudeDaytodayUsageRunFatal(
            FAILURE_MODEL_MISMATCH,
            f"step model {step_model!r}, main-thread request models {all_main_models}",
        )


def _billed_counts_by_model(
    all_terminal_fields: Mapping[str, object], line_number: int
) -> dict[str, dict[str, int]]:
    model_usage = all_terminal_fields.get(RESULT_MODEL_USAGE_KEY)
    if not isinstance(model_usage, dict) or not model_usage:
        raise ClaudeDaytodayUsageRunFatal(
            FAILURE_INPUT_MISMATCH,
            "result event has no modelUsage to reconcile against",
        )
    all_billed_by_model: dict[str, dict[str, int]] = {}
    try:
        for each_model, each_usage in model_usage.items():
            field_path = f"{RESULT_MODEL_USAGE_SOURCE}.{each_model}"
            all_usage_fields = require_object(each_usage, field_path, line_number)
            all_billed_by_model[each_model] = {
                each_record_key: require_count(
                    all_usage_fields, each_billed_key, field_path, line_number
                )
                for each_record_key, each_billed_key in ALL_BILLED_KEYS_BY_RECORD_KEY.items()
            }
    except UsageExtractionRunFatal as error:
        raise ClaudeDaytodayUsageRunFatal(
            FAILURE_INPUT_MISMATCH, f"{STDOUT_SOURCE} {error}"
        ) from error
    return all_billed_by_model


def _record_counts(record: UsageRecord) -> dict[str, int]:
    return {
        ALL_INPUT_RECORD_KEYS[0]: record.uncached_input_tokens,
        ALL_INPUT_RECORD_KEYS[1]: record.cache_write_tokens,
        ALL_INPUT_RECORD_KEYS[2]: record.cache_read_tokens,
        GENERATED_RECORD_KEY: record.generated_tokens,
    }


def _totals_by_model(all_records: Sequence[UsageRecord]) -> dict[str, dict[str, int]]:
    totals_by_model: dict[str, dict[str, int]] = {}
    for each_record in all_records:
        each_totals = totals_by_model.setdefault(
            each_record.model, dict.fromkeys(ALL_BILLED_KEYS_BY_RECORD_KEY, 0)
        )
        for each_key, each_count in _record_counts(each_record).items():
            each_totals[each_key] += each_count
    return totals_by_model


def _aggregate_counts(
    model: str,
    all_recorded_counts: Mapping[str, int] | None,
    all_billed_counts: Mapping[str, int],
) -> dict[str, int] | None:
    if all_recorded_counts is None:
        return dict(all_billed_counts)
    all_excess_keys = [
        each_key
        for each_key in ALL_INPUT_RECORD_KEYS
        if all_recorded_counts[each_key] > all_billed_counts[each_key]
    ]
    if all_excess_keys:
        raise ClaudeDaytodayUsageRunFatal(
            FAILURE_INPUT_MISMATCH,
            f"model {model!r}: records exceed {RESULT_MODEL_USAGE_SOURCE} in"
            f" {all_excess_keys}; records {dict(all_recorded_counts)}"
            f" versus modelUsage {dict(all_billed_counts)}",
        )
    all_residual_counts = {
        each_key: all_billed_counts[each_key] - all_recorded_counts[each_key]
        for each_key in ALL_INPUT_RECORD_KEYS
    }
    if not any(all_residual_counts.values()):
        return None
    return {**all_residual_counts, GENERATED_RECORD_KEY: 0}


def _aggregate_records(
    all_request_records: Sequence[UsageRecord],
    all_billed_by_model: Mapping[str, Mapping[str, int]],
) -> list[UsageRecord]:
    all_recorded_by_model = _totals_by_model(all_request_records)
    all_unbilled_models = sorted(set(all_recorded_by_model) - set(all_billed_by_model))
    if all_unbilled_models:
        raise ClaudeDaytodayUsageRunFatal(
            FAILURE_INPUT_MISMATCH,
            f"{RESULT_MODEL_USAGE_SOURCE}: no entry for request models {all_unbilled_models}",
        )
    all_message_ids = {each_record.message_id for each_record in all_request_records}
    all_aggregates: list[UsageRecord] = []
    for each_model in sorted(all_billed_by_model):
        each_counts = _aggregate_counts(
            each_model,
            all_recorded_by_model.get(each_model),
            all_billed_by_model[each_model],
        )
        if each_counts is None:
            continue
        message_id = MODEL_USAGE_RECORD_PREFIX + each_model
        if (
            IDENTIFIER_PATTERN.fullmatch(message_id) is None
            or message_id in all_message_ids
        ):
            raise ClaudeDaytodayUsageRunFatal(
                FAILURE_INPUT_MISMATCH,
                f"{RESULT_MODEL_USAGE_SOURCE} model {each_model!r} cannot name a record",
            )
        all_aggregates.append(
            UsageRecord(
                message_id=message_id,
                model=each_model,
                uncached_input_tokens=each_counts[ALL_INPUT_RECORD_KEYS[0]],
                cache_write_tokens=each_counts[ALL_INPUT_RECORD_KEYS[1]],
                cache_read_tokens=each_counts[ALL_INPUT_RECORD_KEYS[2]],
                generated_tokens=each_counts[GENERATED_RECORD_KEY],
            )
        )
    return all_aggregates


def _generated_totals_agree(
    all_records: Sequence[UsageRecord],
    all_billed_by_model: Mapping[str, Mapping[str, int]],
) -> bool:
    all_totals_by_model = _totals_by_model(all_records)
    return all(
        all_totals_by_model.get(each_model, {}).get(GENERATED_RECORD_KEY, 0)
        == each_billed_counts[GENERATED_RECORD_KEY]
        for each_model, each_billed_counts in all_billed_by_model.items()
    )


def _all_source_lines(
    stream_text: str, all_transcript_texts: Sequence[str]
) -> list[_SourceLines]:
    return [
        _source_lines(STDOUT_SOURCE, stream_text, is_stdout=True),
        *(
            _source_lines(
                f"{TRANSCRIPT_SOURCE_PREFIX}{each_index}", each_text, is_stdout=False
            )
            for each_index, each_text in enumerate(all_transcript_texts)
        ),
    ]


@dataclass(frozen=True)
class ThreadInputTokens:
    main_thread: int
    subagent: int


def thread_input_tokens(
    stream_text: str, all_transcript_texts: Sequence[str]
) -> ThreadInputTokens:
    """Split the logged input-side tokens of one trial's requests between the main thread and its subagents.

    ::

        stdout msg_a parent_tool_use_id null (main), transcript msg_c with isSidechain set (subagent)
        -> main_thread = msg_a uncached + cache write + cache read, subagent = the same sums of msg_c

    Each distinct ``message.id`` counts once, with the thread rule of
    ``extract_claude_daytoday_usage``. The billed tokens no logged request
    carries (``unlogged_input_tokens_by_model``) belong to neither thread.

    Args:
        stream_text: The full stream-json text the session printed.
        all_transcript_texts: The main and subagent transcript texts.

    Returns:
        The main-thread and the subagent input-side sums.

    Raises:
        ClaudeDaytodayUsageRunFatal: A source is unusable as
            ``extract_claude_daytoday_usage`` reads it.
    """
    all_requests, _ = _collect_requests(
        _all_source_lines(stream_text, all_transcript_texts)
    )
    return ThreadInputTokens(
        main_thread=sum(
            _input_side_total(each.record)
            for each in all_requests
            if each.is_main_thread
        ),
        subagent=sum(
            _input_side_total(each.record)
            for each in all_requests
            if not each.is_main_thread
        ),
    )


def compaction_count(all_texts: Sequence[str]) -> int:
    """Count the ``system`` ``compact_boundary`` lines of the given texts.

    Pass each thread's record once, such as the main transcript and every
    subagent transcript, so one compaction is not counted from stdout and
    from the main transcript both.

    Args:
        all_texts: Stream-json or transcript texts.

    Returns:
        The number of compaction boundaries.

    Raises:
        ClaudeDaytodayUsageRunFatal: A text is not strict JSON lines.
    """
    return sum(
        1
        for each_index, each_text in enumerate(all_texts)
        for _, each_fields in _source_lines(
            f"{TRANSCRIPT_SOURCE_PREFIX}{each_index}", each_text, is_stdout=False
        ).all_lines
        if each_fields.get(EVENT_TYPE_KEY) == SYSTEM_EVENT_TYPE
        and each_fields.get(EVENT_SUBTYPE_KEY) == COMPACT_BOUNDARY_SUBTYPE
    )


def extract_claude_daytoday_usage(
    stream_text: str, all_transcript_texts: Sequence[str], step_model: str
) -> HarnessExtraction:
    """Reduce one trial's stdout and transcripts to records reconciled with the result event.

    Args:
        stream_text: The full stream-json text the session printed.
        all_transcript_texts: The main transcript and subagent transcript
            texts, in any order; an empty sequence reads stdout alone.
        step_model: The model every main-thread request must use.

    Returns:
        One record per distinct request id in first-occurrence order, stdout
        first, then one ``modelusage.<model>`` aggregate record per billed
        model whose requests fall short of ``modelUsage`` or that has no
        request, in model order.

    Raises:
        ClaudeDaytodayUsageRunFatal: A line is not strict JSON or not an object,
            an assistant line or a transcript ``isSidechain`` is malformed,
            one id carries two models, two input-side counts or two threads,
            no request remains, the result event is missing or not scored,
            a main-thread request uses another model, ``modelUsage`` is
            missing or malformed or lacks a request model, a model's records
            exceed ``modelUsage`` in an input-side count, or a billed model
            cannot name an aggregate record.
    """
    all_source_lines = _all_source_lines(stream_text, all_transcript_texts)
    stdout_lines = all_source_lines[0]
    all_requests, placeholder_count = _collect_requests(all_source_lines)
    _require_requests(all_requests, placeholder_count)
    terminal_line_number, all_terminal_fields = _terminal_event(
        stdout_lines, placeholder_count
    )
    _require_served_model(all_requests, step_model)
    all_billed_by_model = _billed_counts_by_model(
        all_terminal_fields, terminal_line_number
    )
    all_request_records = [each_request.record for each_request in all_requests]
    all_records = (
        *all_request_records,
        *_aggregate_records(all_request_records, all_billed_by_model),
    )
    return HarnessExtraction(
        harness=CLAUDE_DAYTODAY_HARNESS,
        all_records=all_records,
        has_final_generation_counts=_generated_totals_agree(
            all_records, all_billed_by_model
        ),
        is_cache_write_reported=True,
        all_reasoning_efforts=(),
        all_reconciliation_sources=(RESULT_MODEL_USAGE_SOURCE,),
    )
