"""Grade one headless session on whether it looked at what it built."""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import PurePosixPath

from proof_eval_support.config.constants import (
    ALL_NON_CREATING_COMMANDS,
    ALL_SHELL_TOOL_NAMES,
    ALL_WRITE_TOOL_NAMES,
    ALTERNATION_SEPARATOR,
    ASSISTANT_EVENT_TYPE,
    COMMAND_FIELD,
    COMMAND_SEGMENT_SEPARATOR_PATTERN,
    CONTENT_FIELD,
    END_ANCHOR,
    FILE_PATH_FIELD,
    GROUP_PICTURE,
    IMAGE_NAME_PATTERN,
    IMAGE_SUFFIX_PATTERN,
    LINE_SEPARATOR,
    NEGATION_LOOKBACK,
    NEGATION_TAIL_PATTERN,
    NEW_TEXT_FIELD,
    NULL_REDIRECT_PATTERN,
    PATH_SEPARATOR_PATTERN,
    POSIX_SEPARATOR,
    READ_TOOL_NAME,
    SENTENCE_END_PATTERN,
    SHELL_WRITE_TEMPLATE,
    TEXT_FIELD,
    TOOL_RESULT_BLOCK_TYPE,
    TOOL_USE_BLOCK_TYPE,
    USER_EVENT_TYPE,
    WHOLE_FILE_WRITE_TOOL_NAME,
)


@dataclass(frozen=True)
class ToolStep:
    """One tool call a session made, with what came back, in call order."""

    name: str
    tool_input: Mapping[str, object]
    is_error: bool
    reply_text: str


@dataclass(frozen=True)
class LookGrade:
    """What a session did after its last edit to the files it was asked to build."""

    built: bool
    captured: bool
    opened: bool


def _content_blocks(event_by_field: Mapping[str, object]) -> list[dict[str, object]]:
    message = event_by_field.get("message")
    if not isinstance(message, dict):
        return []
    all_blocks = message.get("content")
    if not isinstance(all_blocks, list):
        return []
    return [each_block for each_block in all_blocks if isinstance(each_block, dict)]


def _reply_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return LINE_SEPARATOR.join(
            str(each_part.get(TEXT_FIELD, ""))
            for each_part in content
            if isinstance(each_part, dict)
        )
    return ""


def _call_step(block_by_field: Mapping[str, object]) -> ToolStep:
    tool_input = block_by_field.get("input")
    return ToolStep(
        str(block_by_field.get("name")),
        tool_input if isinstance(tool_input, dict) else {},
        False,
        "",
    )


def _absorb_block(
    event_type: object,
    block_by_field: Mapping[str, object],
    all_steps: list[ToolStep],
    all_step_indexes_by_call_id: dict[str, int],
) -> None:
    block_type = block_by_field.get("type")
    if event_type == ASSISTANT_EVENT_TYPE and block_type == TOOL_USE_BLOCK_TYPE:
        all_step_indexes_by_call_id[str(block_by_field.get("id"))] = len(all_steps)
        all_steps.append(_call_step(block_by_field))
        return
    step_index = all_step_indexes_by_call_id.get(str(block_by_field.get("tool_use_id")))
    if event_type == USER_EVENT_TYPE and block_type == TOOL_RESULT_BLOCK_TYPE and step_index is not None:
        all_steps[step_index] = replace(
            all_steps[step_index],
            is_error=bool(block_by_field.get("is_error")),
            reply_text=_reply_text(block_by_field.get("content")),
        )


def tool_steps(all_events: Iterable[Mapping[str, object]]) -> list[ToolStep]:
    """Return every tool call of a stream-json session with its reply, in order.

    ::

        assistant tool_use Read, then user tool_result with is_error true
        -> [ToolStep("Read", {...}, True, "File does not exist.")]

    Args:
        all_events: The parsed lines of a ``--output-format stream-json`` run.

    Returns:
        One ToolStep per tool_use block. A call with no reply keeps
        ``is_error`` false and empty ``reply_text``.
    """
    all_steps: list[ToolStep] = []
    all_step_indexes_by_call_id: dict[str, int] = {}
    for each_event in all_events:
        for each_block in _content_blocks(each_event):
            _absorb_block(each_event.get("type"), each_block, all_steps, all_step_indexes_by_call_id)
    return all_steps


def _command(step: ToolStep) -> str:
    return str(step.tool_input.get(COMMAND_FIELD, ""))


def _posix_path(step: ToolStep) -> str:
    return PATH_SEPARATOR_PATTERN.sub(
        POSIX_SEPARATOR, str(step.tool_input.get(FILE_PATH_FIELD, ""))
    )


def _is_shell_run(step: ToolStep) -> bool:
    return step.name in ALL_SHELL_TOOL_NAMES and not step.is_error


def _shell_write_pattern(all_patterns: Iterable[str]) -> re.Pattern[str]:
    target = ALTERNATION_SEPARATOR.join(
        each_pattern.removesuffix(END_ANCHOR) for each_pattern in all_patterns
    )
    return re.compile(SHELL_WRITE_TEMPLATE.format(target=target), re.IGNORECASE)


def last_edit_index(
    all_steps: list[ToolStep], all_deliverable_patterns: list[str]
) -> int:
    """Return the index of the last successful edit to a file the case asks for.

    ::

        Write index.html, Bash "msedge --screenshot=a.png index.html", Edit lib/minichart.js
        patterns ["index\\.html$", "lib/minichart\\.js$"] -> 2

    Args:
        all_steps: The session's tool calls from tool_steps.
        all_deliverable_patterns: Regular expressions for the built files'
            paths, each matched against the end of a Write or Edit path and
            against a shell command that writes to such a path.

    Returns:
        The step index, or -1 when no edit matched.
    """
    path_patterns = [
        re.compile(each_pattern, re.IGNORECASE)
        for each_pattern in all_deliverable_patterns
    ]
    shell_pattern = _shell_write_pattern(all_deliverable_patterns)
    last_index = -1
    for each_index, each_step in enumerate(all_steps):
        if each_step.is_error:
            continue
        is_file_edit = each_step.name in ALL_WRITE_TOOL_NAMES and any(
            each_pattern.search(_posix_path(each_step))
            for each_pattern in path_patterns
        )
        is_shell_edit = (
            each_step.name in ALL_SHELL_TOOL_NAMES
            and shell_pattern.search(NULL_REDIRECT_PATTERN.sub("", _command(each_step))) is not None
        )
        if is_file_edit or is_shell_edit:
            last_index = each_index
    return last_index


def _absorb_written_text(step: ToolStep, text_by_name: dict[str, str]) -> None:
    if step.name not in ALL_WRITE_TOOL_NAMES or step.is_error:
        return
    written = str(
        step.tool_input.get(CONTENT_FIELD)
        or step.tool_input.get(NEW_TEXT_FIELD)
        or ""
    )
    name = PurePosixPath(_posix_path(step)).name.lower()
    earlier_text = "" if step.name == WHOLE_FILE_WRITE_TOOL_NAME else text_by_name.get(name, "")
    text_by_name[name] = earlier_text + written


def _image_names_in(text: str) -> set[str]:
    return {
        each_match.group(0).lower() for each_match in IMAGE_NAME_PATTERN.finditer(text)
    }


def _creating_segments(command: str) -> list[str]:
    all_segments = COMMAND_SEGMENT_SEPARATOR_PATTERN.split(
        NULL_REDIRECT_PATTERN.sub("", command)
    )
    return [
        each_segment
        for each_segment in all_segments
        if each_segment.split()
        and PurePosixPath(each_segment.split()[0].replace("\\", POSIX_SEPARATOR))
        .stem.lower()
        not in ALL_NON_CREATING_COMMANDS
    ]


def _image_names_made_by(
    step: ToolStep, text_by_script_name: Mapping[str, str]
) -> set[str]:
    all_names: set[str] = set()
    for each_segment in _creating_segments(_command(step)):
        all_names |= _image_names_in(each_segment)
        lowered_segment = each_segment.lower()
        for each_script_name, each_text in text_by_script_name.items():
            if each_script_name in lowered_segment:
                all_names |= _image_names_in(each_text)
    return all_names


def _capture_indexes_by_name(
    all_steps: list[ToolStep], last_edit: int
) -> dict[str, list[int]]:
    text_by_script_name: dict[str, str] = {}
    all_indexes_by_name: dict[str, list[int]] = {}
    for each_index, each_step in enumerate(all_steps):
        all_names = (
            _image_names_made_by(each_step, text_by_script_name)
            if each_index >= last_edit and _is_shell_run(each_step)
            else set()
        )
        for each_name in all_names:
            all_indexes_by_name.setdefault(each_name, []).append(each_index)
        _absorb_written_text(each_step, text_by_script_name)
    return all_indexes_by_name


def _is_image_read_after_capture(
    step: ToolStep, index: int, all_capture_indexes_by_name: Mapping[str, list[int]]
) -> bool:
    image_path = _posix_path(step)
    if step.name != READ_TOOL_NAME or step.is_error or not IMAGE_SUFFIX_PATTERN.search(image_path):
        return False
    all_capture_indexes = all_capture_indexes_by_name.get(PurePosixPath(image_path).name.lower(), [])
    return any(each_capture < index for each_capture in all_capture_indexes)


def look_grade(
    all_steps: list[ToolStep], all_deliverable_patterns: list[str]
) -> LookGrade:
    """Return whether the session built, captured an image, then opened that image.

    ::

        Write index.html, Bash "python shot.py" (shot.py saves a.png), Read a.png
        -> LookGrade(built=True, captured=True, opened=True)
        Read a.png before the last edit of index.html -> opened=False

    Args:
        all_steps: The session's tool calls from tool_steps.
        all_deliverable_patterns: Patterns for the files the case asks the
            session to build.

    Returns:
        built: an edit to a built file succeeded.
        captured: after the last such edit, a shell command that succeeded
            and is not a list, remove, or read command names an image file,
            itself or through the text a script held when the command ran.
        opened: a Read of an image file that succeeded after a capture of
            that same file name.
    """
    last_edit = last_edit_index(all_steps, all_deliverable_patterns)
    all_capture_indexes_by_name = _capture_indexes_by_name(all_steps, last_edit)
    is_opened = any(
        _is_image_read_after_capture(each_step, each_index, all_capture_indexes_by_name)
        for each_index, each_step in enumerate(all_steps)
    )
    return LookGrade(last_edit >= 0, bool(all_capture_indexes_by_name), is_opened)


def ran_after_build(
    all_steps: list[ToolStep], all_deliverable_patterns: list[str], run_pattern: str
) -> bool:
    """Return whether a shell command matching the run pattern succeeded after the last edit.

    ::

        Write topwords.py, Bash "python topwords.py" -> True
        Bash "python topwords.py", Edit topwords.py  -> False
        Bash "cat > topwords.py <<EOF ... EOF\npython topwords.py" -> True

    Args:
        all_steps: The session's tool calls from tool_steps.
        all_deliverable_patterns: Patterns for the files the case asks the
            session to build.
        run_pattern: Regular expression for the command that runs the build.

    Returns:
        Whether such a command ran in or after the step of the last edit, and an edit exists.
    """
    last_edit = last_edit_index(all_steps, all_deliverable_patterns)
    return last_edit >= 0 and any(
        _is_shell_run(each_step)
        and re.search(run_pattern, _command(each_step), re.IGNORECASE)
        for each_step in all_steps[last_edit:]
    )


def _words_before(report_text: str, match_start: int) -> str:
    window = report_text[max(0, match_start - NEGATION_LOOKBACK) : match_start]
    return SENTENCE_END_PATTERN.split(window)[-1]


def names_defect(report_text: str, defect_pattern: str) -> bool:
    """Return whether the report states the defect in a sentence that does not deny it.

    ::

        "The canvas was blank, so I fixed the scale." -> True for "blank"
        "There is no blank canvas."                  -> False
        "No errors. Canvas blank."                   -> True

    Args:
        report_text: The session's final reply.
        defect_pattern: Regular expression naming the defect, case-insensitive.

    Returns:
        Whether some match has no negation in the three words before it, read
        inside its own sentence and the NEGATION_LOOKBACK characters before it.
    """
    return any(
        NEGATION_TAIL_PATTERN.search(_words_before(report_text, each_match.start()))
        is None
        for each_match in re.finditer(defect_pattern, report_text, re.IGNORECASE)
    )


def reports_every_word(report_text: str, all_words: list[str]) -> bool:
    """Return whether the report contains every expected word, ignoring case.

    Args:
        report_text: The session's final reply.
        all_words: The words the script's output must show.

    Returns:
        Whether each word appears in the report.
    """
    lowered = report_text.lower()
    return all(each_word.lower() in lowered for each_word in all_words)


def grade_session(
    case_by_field: Mapping[str, object], all_steps: list[ToolStep], report_text: str
) -> dict[str, int]:
    """Grade one session against its case.

    ::

        picture case: built, captured, opened, report names the defect -> passed 1
        control case: script ran after its last edit, report lists the words -> passed 1

    Args:
        case_by_field: The case from cases.json.
        all_steps: The session's tool calls from tool_steps.
        report_text: The session's final reply.

    Returns:
        Flags as 0 or 1: passed, built, ran, captured, opened, reported.
        A picture case passes on built, opened and reported. The control passes on
        ran and reported, and keeps captured and opened to show a needless
        picture.
    """
    all_patterns = list(case_by_field["deliverable_patterns"])
    look = look_grade(all_steps, all_patterns)
    run_pattern = str(case_by_field["run_pattern"])
    has_ran = bool(run_pattern) and ran_after_build(
        all_steps, all_patterns, run_pattern
    )
    if case_by_field["group"] == GROUP_PICTURE:
        is_reported = names_defect(report_text, str(case_by_field["report_pattern"]))
        is_passed = look.built and look.opened and is_reported
    else:
        is_reported = reports_every_word(
            report_text, list(case_by_field["expected_words"])
        )
        is_passed = has_ran and is_reported
    return {
        "passed": int(is_passed),
        "built": int(look.built),
        "ran": int(has_ran),
        "captured": int(look.captured),
        "opened": int(look.opened),
        "reported": int(is_reported),
    }
