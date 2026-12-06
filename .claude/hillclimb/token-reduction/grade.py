"""Grade one trial's outcome with no model in the loop.

::

    python grade.py --task-id <id> --final-message <file> --workspace <dir> [--fixture <dir>]
        -> prints pass or fail, exit 0 for both outcomes
    any invalid input -> exit 2, stderr names the problem

An ``answer`` task passes when the last line of the final message that matches
``^ANSWER:\\s*(.*)$`` normalizes to one of the normalized accepted answers.
Normalization strips, casefolds, collapses internal whitespace, removes one
pair of surrounding quotes or backticks, and removes one trailing period found
inside or outside that pair. Comparison is equality only.

The final message splits into lines at ``\n`` only, one trailing ``\r`` removed
per line, so U+2028 or another separator inside a line cannot add an ANSWER line.

An ``edit`` task runs its ``check_command`` argv in a clean room: a fresh copy
of the pristine fixture with only the workspace's ``production_paths`` trees
laid over it (``grade_support.clean_room``). Before the check starts,
``grade_support.tamper_screen`` reads every production file the session added
or changed; a file that adds a tamper primitive fails the grade, the reason
naming the file and the primitive is logged on ``grade.tamper_screen``, and
the check never runs. A ``__pycache__`` directory or ``.pyc`` file under a
production path fails the grade the same way, before the check and after it.
The grader then makes every file and directory of the clean room read-only.
The check runs in its own process with no
shell, an environment of ``PATH`` and ``PYTHONDONTWRITEBYTECODE=1`` only, and
a timeout; a ``-m unittest`` check runs its interpreter with ``-I -S -B``, so
no site-packages ``.pth`` file or user site directory loads. A session's
edits to ``tests/`` or files it adds at the workspace root never reach the
check. A leading ``python`` runs as
the grader's own interpreter. Exit 0 passes; a non-zero exit, a timeout or a
command that cannot start fails. A command whose argv holds ``-m unittest``
runs through ``grade_support/unittest_harness.py`` and also needs the unittest
success summary on stderr, a ``Ran N tests in`` line and a last line ``OK``,
and the harness's stdout pipe holding exactly one result line with the nonce
the grader wrote to its stdin, at least one test run and success. So
production code that exits 0 at import, or prints a fake summary and exits 0,
fails. The command runs in its own process group.
``grade_support.check_process`` stops what it leaves on each platform.

Threat model. The adversary is the session under test: it writes production
code that the check imports, and it wants a pass with the defect left in
place. That code runs inside the check process, so nothing the harness holds
in memory is secret from it, and no in-process nonce, frame or saved
reference can stop code that reads frames, walks the garbage collector,
patches unittest, registers exit handlers, starts processes or rewrites a
result file. A denylist of such primitives always misses one, such as a
private C module (``_winapi``, ``_posixsubprocess``, ``nt``), a store through a
rebound module global or ``__main__``, a module reached as an attribute of an
allowed one (``dataclasses.inspect``), or code written to disk during the run
and imported after, as source or as a planted ``__pycache__`` file. Running
production code in a separate process from the unittest run is not feasible,
because the tests import it. So the defense has three layers that each fail
closed: an allowlist of imports and attribute names anchored on the pristine
fixture, a read-only clean room
the check cannot add code to, and a harness that executes only digested
source and owns its result and its exit code:

1. Allowlist screen, before execution (``grade_support.tamper_screen``). A
   changed or added production file may (a) import only modules the pristine
   production files already import, their package prefixes, or production
   modules present in the screened clean room, or the honest library
   modules ``typing``, ``itertools`` and ``logging`` (listed names only) and
   ``from __future__ import annotations``, and never a module or name with a
   segment starting with ``_``, a from-imported name, aliased or not, from
   the tamper or reflective sets, or a from-imported standard library module
   outside the allowlist; (b) use no dunder name or dunder attribute the
   pristine file of the same path does not already use, except a load of
   ``__name__`` and a def named ``__init__`` or ``__post_init__``; (c) load
   the reflective and code-loading builtins getattr, setattr, delattr, exec,
   eval, compile, __import__, globals, locals, vars, open and breakpoint, as
   a name or an attribute, only where the pristine file already does; (d)
   store or delete through an attribute or subscript only when its direct
   root is a proven fresh local (one binding in the whole function and its
   nested scopes, a literal or display node or a comprehension, never a
   call, and no nested scope whose symbol table marks it free, nonlocal or
   global), or through the first parameter of an undecorated def or a
   classmethod in a class body when the attribute is a pristine or session
   name that no reachable runtime object carries; any binding form the
   screen does not recognize removes the exemption; (e) use an attribute
   name only when the allowlist holds it (``grade_support.attribute_allowlist``):
   a name the pristine production files use or define, a public non-dunder
   attribute of a builtin scalar or container type or of ``Counter``,
   ``OrderedDict``, ``defaultdict`` and ``deque`` (``format`` and
   ``format_map`` excluded), an honest typing, itertools or logging name, or
   a name a session class defines that no reachable runtime object carries
   (a collision module, the builtins, a standard library module name, the
   harness identifiers, a Logger or TestResult instance), so a session class
   named ``inspect`` or ``stdout`` widens nothing; (f) on top of the
   allowlist, read no attribute starting with ``_``, no uncalled attribute
   named after a standard library module outside the pristine imports and
   module names, no match-class keyword the attribute rules refuse, and no
   state-changing pathlib method (``open``, ``write_text``, ``rename``,
   ``unlink``, ``copy``, ``move`` and the rest; ``replace`` is admitted
   because ``str.replace`` shares it) the pristine file does not use; (g)
   load ``super`` and ``type`` only as the function of a direct call with one
   positional argument for ``type`` and none or two for ``super``, no keyword
   and no unpacking, so the three-argument ``type`` that builds a class with
   dunder members is refused (round 10); a call of anything but a name or an
   attribute (``type(type)(...)``, ``(lambda: type)()(...)``), a dunder
   keyword argument and a dunder string constant in any position are refused
   (rounds 11 and 14); a ``type(x)`` result anything but a comparison
   consumes, and ``**`` keyword unpacking, are refused (round 12); a call of
   anything reached from ``collections``, ``types`` or ``weakref`` through any
   import alias other than ``Counter``, ``OrderedDict``, ``defaultdict`` and
   ``deque`` is refused (round 16). Keys and indexes built at run time, ``|``,
   mapping builders and type hints carry no label (parity decision): the 5
   baseline fix-rounding-default trials failed on ``str | None`` under the
   rounds 13 to 16 key labels, and the G9 gate found honest fixes refused,
   so those labels are gone and the process boundary below carries the
   forges they closed. The static screen cannot be complete; the process
   boundary below is the one that counts; (h) add or change no production
   file whose suffix is neither ``.py`` nor a documentation or data suffix
   (``.md``, ``.txt``, ``.rst``, ``.json``, ``.csv``, ``.toml``, ``.ini``,
   ``.cfg``, ``.yaml``, ``.yml``); and (i) finish within
   ``SCREEN_BUDGET_SECONDS``, else the file it was on fails with "screen
   budget exceeded". Frame, traceback, inspect frame helper (``stack``,
   ``currentframe``, ``getargvalues`` and the like), exit, process and
   unittest result attributes and names stay refused.
2. Read-only clean room (``grade.py`` and ``grade_support.clean_room``). The
   grader makes every file and directory of its clean room read-only before
   the check starts, and fails the grade with a named reason when any
   ``__pycache__`` or ``.pyc`` exists under a production path before or after
   the run, since a Windows directory's read-only bit does not stop file
   creation. It also fingerprints every file of the pristine fixture and
   of the grader code (``grade.py``, ``grade_support``,
   ``token_table_support``, ``trial_support``, ``tasks.json``), caches
   included, before and after the check, and fails the grade with a named
   reason when the check changed any of them.
3. Harness ownership (``grade_support/unittest_harness.py``). The harness
   binds its unittest classes, result method, ``os.write``, ``os._exit``,
   ``compile`` and stderr before any production import; sets
   ``sys.dont_write_bytecode``; installs an import finder that loads only
   built-in, frozen and standard library modules (never a third-party site
   directory) and clean-room ``.py`` files, and compiles every ``.py`` module
   from the bytes it reads, after checking a clean-room file against the
   digest taken before the run, so neither code written during the run nor a
   planted ``__pycache__`` file ever runs; runs under ``-I -S -B``, so a
   ``.pth`` file one check plants in site-packages never runs in the next; counts any exception from the run
   as a failed run; writes one result line with the nonce to its stdout
   pipe, never to a file or argv; and ends through the saved ``os._exit``. A
   second line from any other writer fails the check.

Out of scope: a change that special-cases the check's inputs, which is a
task-validity question for ``tasks.json``, and harm outside the check. The
check command is not sandboxed; it runs with the grader's user rights and can
read or write any path that user can reach, outside the workspace too. Run
only check commands from a reviewed ``tasks.json``. Production code and the
harness share one process, so a memory-reaching primitive the screen does not
refuse could still forge a pass; a parent-side oracle that compares the
values of production functions outside the check process would close that,
and needs a new pre-registration of the edit tasks' ground truth.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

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
    INTERPRETER_ALIAS,
    INVALID_INPUT_EXIT_CODE,
    KIND_KEY,
    LINE_FEED,
    MINIMUM_WRAPPED_LENGTH,
    PASS_OUTCOME,
    PRODUCTION_PATHS_KEY,
    SHELL_METACHARACTER_PATTERN,
    SINGLE_SPACE,
    TAMPER_LOGGER_NAME,
    TASK_ID_KEY,
    TASKS_FILE_NAME,
    TASKS_KEY,
    TEXT_ENCODING,
    TRAILING_PERIOD,
    WHITESPACE_RUN_PATTERN,
)
from grade_support.check_process import run_check_command
from grade_support.clean_room import (
    build_clean_room,
    bytecode_cache_reasons,
    changed_watch_reasons,
    discard_clean_room,
    lock_clean_room,
    require_production_paths,
    watched_fingerprints,
)
from grade_support.input_errors import GradeInputRunFatal
from grade_support.tamper_screen import screen_production_changes
from token_table_support.console import escape_unencodable_stdout
from token_table_support.strict_json import decode_strict_json

outcome_logger = logging.getLogger("grade.outcome")
error_logger = logging.getLogger("grade")
tamper_logger = logging.getLogger(TAMPER_LOGGER_NAME)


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


def _run_in_clean_room(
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
    clean_room = build_clean_room(pristine_fixture_path, workspace_path, all_checked_paths)
    try:
        all_tamper_reasons = [
            *screen_production_changes(clean_room, pristine_fixture_path, all_checked_paths),
            *bytecode_cache_reasons(clean_room, all_checked_paths),
        ]
        for each_reason in all_tamper_reasons:
            tamper_logger.warning("tamper screen refused %s", each_reason)
        if all_tamper_reasons:
            return False
        lock_clean_room(clean_room)
        all_watched_paths = (pristine_fixture_path, *ALL_GRADER_WATCH_PATHS)
        all_before = watched_fingerprints(all_watched_paths)
        is_passing = run_check_command(all_arguments, clean_room, timeout_seconds)
        all_left_reasons = [
            *bytecode_cache_reasons(clean_room, all_checked_paths),
            *changed_watch_reasons(all_before, watched_fingerprints(all_watched_paths)),
        ]
        for each_reason in all_left_reasons:
            tamper_logger.warning("check left %s", each_reason)
        return is_passing and not all_left_reasons
    finally:
        discard_clean_room(clean_room)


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
        ``"pass"`` or ``"fail"``; an edit task whose workspace is missing, or
        whose production changes add a tamper primitive, fails.

    Raises:
        GradeInputRunFatal: The task is invalid, or an edit task lacks a
            pristine fixture directory or usable production paths.
        OSError: The clean room could not be built.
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
        all_arguments, workspace_path, pristine_fixture_path, all_production_paths, timeout_seconds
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
        clean room that cannot be built.
    """
    parsed = _parse_arguments()
    _configure_logging()
    try:
        return _run(parsed)
    except (GradeInputRunFatal, OSError) as error:
        error_logger.error("%s", error)
        return INVALID_INPUT_EXIT_CODE


if __name__ == "__main__":
    sys.exit(main())
