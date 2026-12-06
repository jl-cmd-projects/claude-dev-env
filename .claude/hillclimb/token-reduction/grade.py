"""Grade one trial's outcome with no model in the loop.

::

    python grade.py --task-id <id> --final-message <file> --workspace <dir> [--fixture <dir>]
        -> prints pass or fail, exit 0 for both outcomes
    any invalid input -> exit 2, stderr names the problem
    a grade the grader cannot vouch for -> exit 3, stderr names each reason

An ``answer`` task passes when the last line of the final message that matches
``^ANSWER:\\s*(.*)$`` normalizes to one of the normalized accepted answers.
Normalization strips, casefolds, collapses internal whitespace, removes one
pair of surrounding quotes or backticks, and removes one trailing period found
inside or outside that pair. Comparison is equality only.

The final message splits into lines at ``\n`` only, one trailing ``\r`` removed
per line, so U+2028 or another separator inside a line cannot add an ANSWER line.

An ``edit`` task passes when two things hold, each in its own child process
on its own locked clean room: a fresh copy of the pristine fixture with only
the workspace's ``production_paths`` trees laid over it
(``grade_support.clean_room``)::

    unittest check   the task's pre-registered ``check_command``, unchanged
    oracle           the edited functions give the expected answer on every
                     committed case and every fresh case (``grade_support.oracle``)

The grader builds every clean room, the check's, the oracle's and the
reference patch's, before any child runs, draws the fresh oracle cases from
the oracle room's bytes and runs the reference child, which runs no
submitted code, before the check. A ``__pycache__`` directory or ``.pyc`` file
under a production path fails the grade before the children run and after.
The grader then makes every file and directory of each clean room read-only.
Each child runs with no shell, an environment of ``PATH``,
``PYTHONDONTWRITEBYTECODE=1`` and ``TEMP`` and ``TMP`` naming a fresh
temporary folder of its own (``grade_support.child_temp``: Low-labeled on
Windows, removed when the child ends) only, a timeout, ``-I -S -B`` and a
``pycache_prefix`` below the interpreter file, where no ``.pyc`` can exist (the ``-m
unittest`` check through ``grade_support/unittest_harness.py``), inside a
process jail (``grade_support.process_jail``): a kill-on-close Job object on
Windows, a session on Linux, so every descendant ends with the child. On
Windows each child starts through ``grade_support/restricted_launcher.py`` at
Low integrity, so neither it nor anything it starts can write a file the user
owns at Medium (every clean room, the repository, the interpreter, the
temporary folder, the profile) or start a process outside the job through
WMI or a COM server. A session's edits to ``tests/`` or files it adds at the
workspace root never reach a child. A leading ``python`` runs as the grader's own interpreter. The
check passes on exit 0 with the unittest success summary on stderr (a ``Ran N
tests in`` line and a last line ``OK``) and the harness's stdout pipe holding
exactly one result line with the nonce the grader wrote to its stdin, at
least one test run and success. Every reason a grade fails on is logged on
``grade.integrity``, a failed check with its exit code and, for a
``-m unittest`` check whose output ended, the last exception line of its
stderr.

Threat model. The adversary is the session under test: it writes production
code that the check imports, and it wants a pass with the defect left in
place. That code runs inside the check process, so nothing the harness holds
in memory is secret from it: it can read frames, patch unittest, rewrite the
result or build objects whose ``__eq__`` always agrees (G9: ``make_dataclass``
with a run-time ``__eq__``, ``field(compare=False)``). A static screen of the
source refused honest fixes (15 of 36 G9 shapes, all 5 baseline
fix-rounding-default trials) and still missed forges, so it is gone. The
defense moves the verdict out of the code under test:

1. Parent-side oracle (``grade_support.oracle``, ``oracle_child.py``,
   ``oracle_cases.py``). The oracle child imports the edited code and calls
   the task's functions on 907 committed cases
   (``oracle_data/fixed_cases.json``, pinned by the SHA-256 in
   ``oracle_preregistration.py``, which ``grader_digest`` names) and on as
   many fresh cases drawn from ``sha256("oracle-fresh" + the production
   bytes)``, whose expected answers a reference child computes at grade time
   from the pristine fixture plus ``reference_patches.py``. The child returns
   exact builtin types only, reading a pristine class field by field with
   ``object.__getattribute__``, so no submitted ``__eq__``, ``__repr__`` or
   ``__iter__`` runs; the trusted parent decodes one strict ASCII line and
   compares with ``==`` on builtins. Reading the committed answers from disk
   misses the fresh cases; a second line, an empty channel or a node outside
   the grammar fails.
2. Restricted children, read-only clean rooms and fingerprints
   (``grade_support.process_jail``, ``grade.py`` and
   ``grade_support.clean_room``). On Windows the Low integrity token stops
   every write a child tries outside a Low-labeled folder. The grader also
   fingerprints every file of the pristine fixture and of the grader code
   (``grade.py``, ``grade_support`` with the oracle data,
   ``token_table_support``, ``trial_support``, ``tasks.json``), caches
   included, every file, link, directory listing and mode of every clean
   room, every top-level entry of the site directories (where a ``.pth``
   file would land, a ``.pth`` or importable file by its bytes), the
   source, extension and cached ``.pyc`` file and directory listing of every
   standard library or site module the grader loaded, and by content every
   file a child can load from the interpreter (the standard library and
   ``DLLs`` trees and the interpreter's own files, ``pyvenv.cfg`` included).
   It takes them before the children and after each child: the reference
   child, the check and the oracle. A change, or a file that turns
   unreadable, raises ``GradeIntegrityRunStop`` with every reason: the run
   stops and no pass or fail is recorded, because a changed input leaves the
   grade without a trusted basis. A site directory's other files run only in a
   process that loads them, and every child starts with ``-I -S``, so they
   are not fingerprinted.
3. Child ownership (``grade_support/unittest_harness.py``,
   ``oracle_child.py``). Both children bind what they use before any
   production import, install an import finder that loads only built-in,
   frozen and standard library modules (never a site directory) and
   clean-room ``.py`` files compiled from the bytes whose digest was taken
   before the run, write one line to a private copy of their stdout pipe,
   and end through the saved ``os._exit``. Under ``-I -S -B`` a ``.pth`` file
   one check plants in site-packages never runs in the next, and under the
   ``pycache_prefix`` no ``.pyc`` file on disk is read.

A workspace production file the grader cannot read is the session's own
content, so the grade fails. A failed write into a clean room is the host's
fault, so it raises ``OSError`` and the trial is blocked. Every clean room is removed when
the grade ends, its access lists reset on Windows when a plain removal is
refused.

Out of scope: a change that special-cases the check's inputs, which is a
task-validity question for ``tasks.json``, and harm outside the children's
jails. A Low integrity child can still read any path the user can read, the
eval root included, so a submission can carry a correct implementation it
read from ``reference_patches.py`` and route around the edited function.
Closing that needs a child that cannot read the repository (an AppContainer
or a separate user). Code can also answer correctly only when ``__main__``
is the harness or the oracle child, as code can detect any test runner. A
Linux child keeps the grader's write rights, and a Linux grandchild that
calls ``setsid`` leaves the jail's session.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from grade_support.check_process import child_environment, run_check_command
from grade_support.clean_room import (
    InterpreterTree,
    LoadedLibrary,
    WorkspaceUnreadable,
    build_clean_room,
    bytecode_cache_reasons,
    changed_watch_reasons,
    discard_clean_room,
    interpreter_fingerprints,
    interpreter_tree,
    library_fingerprints,
    loaded_library,
    lock_clean_room,
    require_production_paths,
    room_fingerprints,
    site_directories,
    site_fingerprints,
    watched_fingerprints,
)
from grade_support.config.constants import (
    ACCEPTED_ANSWERS_KEY,
    ALL_GRADER_WATCH_PATHS,
    ALL_TASK_KINDS,
    ALL_WRAPPING_MARKS,
    ANSWER_KIND,
    ANSWER_LINE_PATTERN,
    CARRIAGE_RETURN,
    CHECK_COMMAND_KEY,
    DEFAULT_CHECK_TIMEOUT_SECONDS,
    FAIL_OUTCOME,
    FIXTURE_DIRECTORY_NAME,
    INTEGRITY_LOGGER_NAME,
    INTEGRITY_STOP_EXIT_CODE,
    INTERPRETER_ALIAS,
    INVALID_INPUT_EXIT_CODE,
    KIND_KEY,
    LINE_FEED,
    MINIMUM_WRAPPED_LENGTH,
    PASS_OUTCOME,
    PRODUCTION_PATHS_KEY,
    SHELL_METACHARACTER_PATTERN,
    SINGLE_SPACE,
    TASK_ID_KEY,
    TASKS_FILE_NAME,
    TASKS_KEY,
    TEXT_ENCODING,
    TRAILING_PERIOD,
    WHITESPACE_RUN_PATTERN,
    WORKSPACE_COPY_REASON,
)
from grade_support.input_errors import GradeInputRunFatal, GradeIntegrityRunStop
from grade_support.oracle import (
    OracleQuestions,
    has_oracle,
    oracle_reasons,
    prepare_oracle,
    reference_clean_room,
)
from token_table_support.console import escape_unencodable_stdout
from token_table_support.strict_json import decode_strict_json

outcome_logger = logging.getLogger("grade.outcome")
error_logger = logging.getLogger("grade")
integrity_logger = logging.getLogger(INTEGRITY_LOGGER_NAME)


def _without_trailing_period(answer_text: str) -> tuple[str, bool]:
    if answer_text.endswith(TRAILING_PERIOD):
        return answer_text[: -len(TRAILING_PERIOD)], True
    return answer_text, False


def _without_wrapping_pair(answer_text: str) -> str:
    is_wrapped = (
        len(answer_text) >= MINIMUM_WRAPPED_LENGTH
        and answer_text[0] in ALL_WRAPPING_MARKS
        and answer_text[0] == answer_text[-1]
    )
    return answer_text[1:-1] if is_wrapped else answer_text


def _normalize_answer(answer_text: str) -> str:
    """Return the comparison form of one answer.

    Args:
        answer_text: A captured ANSWER value or an accepted answer.

    Returns:
        The stripped, casefolded, whitespace-collapsed text with one wrapping
        pair and one trailing period removed.
    """
    collapsed_text = WHITESPACE_RUN_PATTERN.sub(SINGLE_SPACE, answer_text.strip().casefold())
    outer_text, had_outer_period = _without_trailing_period(collapsed_text)
    unwrapped_text = _without_wrapping_pair(outer_text)
    if had_outer_period:
        return unwrapped_text
    return _without_trailing_period(unwrapped_text)[0]


def _extract_answer(final_message_text: str) -> str | None:
    """Return the capture of the last ANSWER line, or None when no line matches.

    Args:
        final_message_text: The session's final message, with LF or CRLF line ends;
            only ``\n`` separates lines.

    Returns:
        The raw text after ``ANSWER:`` on the last matching line, or None.
    """
    last_capture: str | None = None
    for each_line in final_message_text.split(LINE_FEED):
        line_match = ANSWER_LINE_PATTERN.fullmatch(each_line.removesuffix(CARRIAGE_RETURN))
        if line_match is not None:
            last_capture = line_match.group(1)
    return last_capture


def _require_accepted_answers(all_task_fields: Mapping[str, object]) -> list[str]:
    accepted_answers = all_task_fields.get(ACCEPTED_ANSWERS_KEY)
    if not isinstance(accepted_answers, list) or not accepted_answers:
        raise GradeInputRunFatal(f"{ACCEPTED_ANSWERS_KEY} must be a non-empty list")
    all_normalized: list[str] = []
    for each_answer in accepted_answers:
        if not isinstance(each_answer, str) or not _normalize_answer(each_answer):
            raise GradeInputRunFatal(f"{ACCEPTED_ANSWERS_KEY} holds an empty or non-string entry")
        all_normalized.append(_normalize_answer(each_answer))
    return all_normalized


def _is_interpreter_path(program_text: str) -> bool:
    if not os.path.isabs(program_text):
        return False
    return os.path.normcase(os.path.realpath(program_text)) == os.path.normcase(os.path.realpath(sys.executable))


def _require_check_command(all_task_fields: Mapping[str, object]) -> list[str]:
    check_command = all_task_fields.get(CHECK_COMMAND_KEY)
    if not isinstance(check_command, list) or not check_command:
        raise GradeInputRunFatal(f"{CHECK_COMMAND_KEY} must be a non-empty argv list")
    if not all(isinstance(each_argument, str) for each_argument in check_command):
        raise GradeInputRunFatal(f"{CHECK_COMMAND_KEY} must hold strings only")
    program_text: str = check_command[0]
    if _is_interpreter_path(program_text):
        return list(check_command)
    if not program_text or SHELL_METACHARACTER_PATTERN.search(program_text):
        raise GradeInputRunFatal(f"{CHECK_COMMAND_KEY} program {program_text!r} is a shell string")
    if Path(program_text).is_absolute():
        raise GradeInputRunFatal(f"{CHECK_COMMAND_KEY} program {program_text!r} is an absolute path")
    if program_text == INTERPRETER_ALIAS:
        return [sys.executable, *check_command[1:]]
    return list(check_command)


def _require_task(task: object) -> Mapping[str, object]:
    if not isinstance(task, Mapping):
        raise GradeInputRunFatal("task must be a JSON object")
    if task.get(KIND_KEY) not in ALL_TASK_KINDS:
        raise GradeInputRunFatal(f"task {KIND_KEY} {task.get(KIND_KEY)!r} is unknown")
    return task


def _validate_task(task: object) -> None:
    """Raise when a task cannot be graded.

    Args:
        task: One decoded entry of ``tasks.json``.

    Raises:
        GradeInputRunFatal: The kind is unknown, ``accepted_answers`` is empty or
            malformed, or ``check_command`` is not a safe argv list.
    """
    checked_task = _require_task(task)
    if checked_task[KIND_KEY] == ANSWER_KIND:
        _require_accepted_answers(checked_task)
    else:
        _require_check_command(checked_task)


@dataclass(frozen=True)
class _GradeWatch:
    """What one grade fingerprints around each child: the pristine fixture, the grader's loaded library and the interpreter tree."""

    pristine_fixture_path: Path
    library: LoadedLibrary
    tree: InterpreterTree


def _all_fingerprints(watch: _GradeWatch, all_rooms: dict[str, Path]) -> dict[str, str]:
    try:
        return {
            **watched_fingerprints((watch.pristine_fixture_path, *ALL_GRADER_WATCH_PATHS)),
            **library_fingerprints(watch.library),
            **site_fingerprints(site_directories()),
            **interpreter_fingerprints(watch.tree),
            **room_fingerprints(tuple(all_rooms.values())),
        }
    except OSError as error:
        raise GradeIntegrityRunStop([f"{error.filename or error}: unreadable while fingerprinting ({error})"]) from error


def _log_reasons(message: str, all_reasons: Sequence[str]) -> None:
    for each_reason in all_reasons:
        integrity_logger.warning(message, each_reason)


def _require_unchanged(
    watch: _GradeWatch, all_rooms: dict[str, Path], all_before: dict[str, str], all_checked_paths: tuple[str, ...]
) -> None:
    all_changed = [
        *changed_watch_reasons(all_before, _all_fingerprints(watch, all_rooms)),
        *(
            each_reason
            for each_room in all_rooms.values()
            for each_reason in bytecode_cache_reasons(each_room, all_checked_paths)
        ),
    ]
    if all_changed:
        _log_reasons("grade stopped: %s", all_changed)
        raise GradeIntegrityRunStop(all_changed)


def _prepared_questions(task_id: str, all_rooms: dict[str, Path], all_checked_paths: tuple[str, ...]) -> OracleQuestions | None:
    if "oracle" not in all_rooms:
        return None
    return prepare_oracle(task_id, all_rooms["oracle"], all_rooms["reference"], all_checked_paths, child_environment())


def _run_children(
    task_id: str,
    all_arguments: list[str],
    all_rooms: dict[str, Path],
    all_checked_paths: tuple[str, ...],
    timeout_seconds: float,
    pristine_fixture_path: Path,
) -> tuple[bool, list[str]]:
    watch = _GradeWatch(pristine_fixture_path, loaded_library(site_directories()), interpreter_tree())
    all_before = _all_fingerprints(watch, all_rooms)
    questions = _prepared_questions(task_id, all_rooms, all_checked_paths)
    _require_unchanged(watch, all_rooms, all_before, all_checked_paths)
    is_passing = run_check_command(all_arguments, all_rooms["check"], timeout_seconds)
    _require_unchanged(watch, all_rooms, all_before, all_checked_paths)
    if not is_passing or questions is None:
        return is_passing, []
    all_oracle_reasons = oracle_reasons(questions, all_rooms["oracle"], child_environment())
    _require_unchanged(watch, all_rooms, all_before, all_checked_paths)
    return is_passing, all_oracle_reasons


def _reference_room(pristine_fixture_path: Path, task_id: str, all_checked_paths: tuple[str, ...]) -> Path:
    try:
        return reference_clean_room(pristine_fixture_path, task_id, all_checked_paths)
    except WorkspaceUnreadable as error:
        raise GradeInputRunFatal(f"{task_id}: the pristine fixture could not be read for the reference room ({error})") from error


def _build_rooms(
    task_id: str, workspace_path: Path, pristine_fixture_path: Path, all_checked_paths: tuple[str, ...]
) -> dict[str, Path]:
    all_rooms: dict[str, Path] = {}
    try:
        all_rooms["check"] = build_clean_room(pristine_fixture_path, workspace_path, all_checked_paths)
        if has_oracle(task_id):
            all_rooms["oracle"] = build_clean_room(pristine_fixture_path, workspace_path, all_checked_paths)
            all_rooms["reference"] = _reference_room(pristine_fixture_path, task_id, all_checked_paths)
    except (GradeInputRunFatal, OSError, UnicodeDecodeError):
        for each_room in all_rooms.values():
            discard_clean_room(each_room)
        raise
    return all_rooms


def _run_in_clean_room(
    task_id: str,
    all_arguments: list[str],
    workspace_path: Path,
    pristine_fixture_path: Path | None,
    all_production_paths: Sequence[str],
    timeout_seconds: float,
) -> bool:
    if pristine_fixture_path is None or not pristine_fixture_path.is_dir():
        raise GradeInputRunFatal(f"an edit task needs the pristine fixture directory, got {pristine_fixture_path}")
    all_checked_paths = require_production_paths(all_production_paths)
    if not workspace_path.is_dir():
        return False
    try:
        all_rooms = _build_rooms(task_id, workspace_path, pristine_fixture_path, all_checked_paths)
    except WorkspaceUnreadable as error:
        _log_reasons("grade failed: %s", [f"{WORKSPACE_COPY_REASON}: {error}"])
        return False
    try:
        all_cache_reasons = [
            each_reason
            for each_room in all_rooms.values()
            for each_reason in bytecode_cache_reasons(each_room, all_checked_paths)
        ]
        _log_reasons("grade refused %s", all_cache_reasons)
        if all_cache_reasons:
            return False
        for each_room in all_rooms.values():
            lock_clean_room(each_room)
        is_passing, all_oracle_reasons = _run_children(
            task_id, all_arguments, all_rooms, all_checked_paths, timeout_seconds, pristine_fixture_path
        )
        _log_reasons("grade failed: %s", all_oracle_reasons)
        return is_passing and not all_oracle_reasons
    finally:
        for each_room in all_rooms.values():
            discard_clean_room(each_room)


def grade_trial(
    task: object,
    final_message_text: str,
    workspace_path: Path,
    pristine_fixture_path: Path | None = None,
    all_production_paths: Sequence[str] = (),
    *,
    timeout_seconds: float = DEFAULT_CHECK_TIMEOUT_SECONDS,
) -> str:
    """Grade one trial.

    Args:
        task: One decoded entry of ``tasks.json``.
        final_message_text: The session's final message.
        workspace_path: The trial workspace whose production trees an edit check sees.
        pristine_fixture_path: The committed fixture the clean room starts from;
            required for an edit task.
        all_production_paths: The ``production_paths`` of ``tasks.json``;
            required for an edit task.
        timeout_seconds: The edit check's time limit.

    Returns:
        ``"pass"`` or ``"fail"``; an edit task fails when its workspace is
        missing, a production file in it cannot be read, its check
        fails, or the oracle finds a mismatched or refused case.

    Raises:
        GradeInputRunFatal: The task is invalid, an edit task lacks a
            pristine fixture directory or usable production paths, the
            committed oracle cases fail their digest, or the reference child
            could not answer.
        GradeIntegrityRunStop: A child changed or made unreadable a watched
            file, a room or the interpreter, left bytecode under a production
            path, or could not start restricted in its jail.
        OSError: A clean room could not be built from the pristine fixture,
            or a write into a clean room failed.
    """
    checked_task = _require_task(task)
    if checked_task[KIND_KEY] == ANSWER_KIND:
        all_accepted = _require_accepted_answers(checked_task)
        captured_answer = _extract_answer(final_message_text)
        if captured_answer is None:
            return FAIL_OUTCOME
        normalized_answer = _normalize_answer(captured_answer)
        is_accepted = bool(normalized_answer) and normalized_answer in all_accepted
        return PASS_OUTCOME if is_accepted else FAIL_OUTCOME
    all_arguments = _require_check_command(checked_task)
    is_passing = _run_in_clean_room(
        str(checked_task.get(TASK_ID_KEY, "")),
        all_arguments,
        workspace_path,
        pristine_fixture_path,
        all_production_paths,
        timeout_seconds,
    )
    return PASS_OUTCOME if is_passing else FAIL_OUTCOME


def _read_tasks_document(tasks_path: Path) -> object:
    try:
        return decode_strict_json(tasks_path.read_bytes().decode(TEXT_ENCODING))
    except (OSError, ValueError) as error:
        raise GradeInputRunFatal(f"{tasks_path}: cannot be read as strict JSON ({error})") from error


def load_production_paths(tasks_path: Path) -> tuple[str, ...]:
    """Read the top-level ``production_paths`` of ``tasks.json``.

    Args:
        tasks_path: The tasks file.

    Returns:
        The relative paths whose workspace trees an edit check sees.

    Raises:
        GradeInputRunFatal: The file is unreadable, or the list is missing or unusable.
    """
    decoded_document = _read_tasks_document(tasks_path)
    candidate = decoded_document.get(PRODUCTION_PATHS_KEY) if isinstance(decoded_document, dict) else None
    return require_production_paths(candidate)


def load_task(tasks_path: Path, task_id: str) -> Mapping[str, object]:
    """Read ``tasks.json`` with the strict decoder and return one valid task.

    Args:
        tasks_path: The tasks file.
        task_id: The task to return.

    Returns:
        The task object.

    Raises:
        GradeInputRunFatal: The file is unreadable or malformed, the id is
            missing or repeated, or the task is invalid.
    """
    decoded_document = _read_tasks_document(tasks_path)
    all_tasks = decoded_document.get(TASKS_KEY) if isinstance(decoded_document, dict) else None
    if not isinstance(all_tasks, list):
        raise GradeInputRunFatal(f"{tasks_path}: needs a top-level {TASKS_KEY!r} list")
    all_matches = [
        each_task for each_task in all_tasks if isinstance(each_task, dict) and each_task.get(TASK_ID_KEY) == task_id
    ]
    if len(all_matches) != 1:
        raise GradeInputRunFatal(f"{tasks_path}: task {task_id!r} appears {len(all_matches)} times")
    _validate_task(all_matches[0])
    return all_matches[0]


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Grade one trial outcome.")
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--final-message", required=True, type=Path)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--tasks", type=Path, default=Path(__file__).resolve().parent / TASKS_FILE_NAME)
    parser.add_argument("--fixture", type=Path, default=Path(__file__).resolve().parent / FIXTURE_DIRECTORY_NAME)
    return parser.parse_args()


def _configure_logging() -> None:
    escape_unencodable_stdout()
    outcome_handler = logging.StreamHandler(sys.stdout)
    outcome_logger.addHandler(outcome_handler)
    outcome_logger.setLevel(logging.INFO)
    outcome_logger.propagate = False
    logging.basicConfig(format="%(name)s: %(message)s", stream=sys.stderr)


def _read_final_message(final_message_path: Path) -> str:
    try:
        return final_message_path.read_bytes().decode(TEXT_ENCODING)
    except (OSError, UnicodeDecodeError) as error:
        raise GradeInputRunFatal(f"{final_message_path}: cannot be read as UTF-8 ({error})") from error


def _run(parsed: argparse.Namespace) -> int:
    task = load_task(parsed.tasks, parsed.task_id)
    final_message_text = _read_final_message(parsed.final_message)
    if not parsed.workspace.is_dir():
        raise GradeInputRunFatal(f"{parsed.workspace}: workspace is not a directory")
    all_production_paths = load_production_paths(parsed.tasks) if task[KIND_KEY] != ANSWER_KIND else ()
    outcome_logger.info("%s", grade_trial(task, final_message_text, parsed.workspace, parsed.fixture, all_production_paths))
    return 0


def main() -> int:
    """Print one trial's outcome.

    Returns:
        0 after printing ``pass`` or ``fail``, 2 on invalid input or a
        clean room that cannot be built, 3 when the grade stopped because
        a watched input changed or a child could not run restricted.
    """
    parsed = _parse_arguments()
    _configure_logging()
    try:
        return _run(parsed)
    except GradeIntegrityRunStop as stop:
        error_logger.error("grader integrity: %s", stop)
        return INTEGRITY_STOP_EXIT_CODE
    except (GradeInputRunFatal, OSError) as error:
        error_logger.error("%s", error)
        return INVALID_INPUT_EXIT_CODE


if __name__ == "__main__":
    sys.exit(main())
