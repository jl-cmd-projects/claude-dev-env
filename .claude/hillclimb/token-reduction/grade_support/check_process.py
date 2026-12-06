"""Run one edit task's check command restricted in a process jail and stop everything it starts.

::

    platform  start option                 jail                              stop, on timeout or after exit
    Linux     start_new_session=True       the session                       os.killpg(pid, SIGKILL)
    Windows   new process group flag       a kill-on-close Job object        TerminateJobObject

``grade_support.process_jail.run_jailed`` starts the check through the
restricted launcher (Low integrity on Windows) and holds it before it reads
its nonce, so a grandchild the check starts dies with it, never holds an
inherited pipe open past the grade, and cannot write a Medium path.

A check whose argv holds ``-m unittest`` runs through
``grade_support/unittest_harness.py`` in place of ``-m unittest``, with the
same arguments and working directory, and with ``-I -S -B`` right after the
interpreter, so no site-packages ``.pth`` file, user site directory,
``PYTHON*`` variable or bytecode write reaches the check::

    python -m unittest -q tests.check_parser
    python -I -S -B <eval root>/grade_support/unittest_harness.py -q tests.check_parser

The grader writes a fresh 64-hex-digit
nonce to the harness's stdin and reads the harness's result from its stdout
pipe. No result path exists in argv, the environment or a file. The check
passes only when all three hold::

    exit code 0
    stderr ends with the unittest success summary
        Ran 3 tests in 0.004s      a line matching ^Ran [1-9][0-9]* tests? in
        OK                         the last line with text
    stdout is exactly one line, at most 4096 bytes, ending with a newline, that
        decodes to {"nonce": <this run's nonce>, "tests_run": >= 1, "was_successful": true}
        with no other key

So production code that prints a fake summary and exits 0 fails: the
harness writes its result only after the test run returns. Production code
that writes to the pipe before or after the harness adds a second line, and
bytes already in a pipe cannot be taken back. One thread drains stderr to its
end and keeps only the last 1 MiB; another reads stdout up to 4097 bytes.
A command without ``-m unittest`` passes on exit 0 in time alone.

A check that fails logs why on ``grade.integrity``. A ``-m unittest`` check
whose output ended logs its exit code and the last exception line and last
line of its stderr, each cut to 400 characters and then ASCII-escaped, so a
production module that crashed on its environment names the exception.
A ``-m unittest`` check whose output never ended logs its exit code and
that fact; any other failed check logs its exit code alone::

    check failed: exit code 1, stderr ends 'OSError: ...' | 'FAILED (errors=1)'
"""

from __future__ import annotations

import itertools
import json
import logging
import os
import secrets
from pathlib import Path

from grade_support.config.constants import (
    ALL_CHILD_INTERPRETER_FLAGS,
    ALL_HARNESS_RESULT_KEYS,
    CHECK_FAILURE_TEXT_LIMIT,
    CHECK_PATH_FALLBACK,
    EXCEPTION_LINE_PATTERN,
    FAILURE_SUMMARY_SEPARATOR,
    HARNESS_NONCE_BYTE_COUNT,
    HARNESS_RESULT_BYTE_LIMIT,
    HARNESS_RESULT_ENCODING,
    INTEGRITY_LOGGER_NAME,
    LINE_FEED,
    MINIMUM_TESTS_RUN,
    MODULE_FLAG,
    NO_BYTECODE_FLAG,
    STDERR_DECODE_ERRORS,
    STDERR_ENCODING,
    STDERR_RETAINED_BYTES,
    UNITTEST_HARNESS_PATH,
    UNITTEST_MODULE,
    UNITTEST_PAIR_LENGTH,
    UNITTEST_RAN_PATTERN,
    UNITTEST_SUCCESS_LINE,
)
from grade_support.process_jail import run_jailed

integrity_logger = logging.getLogger(INTEGRITY_LOGGER_NAME)


def is_unittest_command(all_arguments: list[str]) -> bool:
    """Report whether an argv list runs the ``unittest`` module.

    Args:
        all_arguments: The check command argv.

    Returns:
        True when ``-m`` is directly followed by ``unittest``.
    """
    return any(
        each_flag == MODULE_FLAG and each_module == UNITTEST_MODULE
        for each_flag, each_module in zip(all_arguments, all_arguments[1:])
    )


def has_unittest_success_summary(stderr_text: str) -> bool:
    """Report whether stderr ends with the unittest success summary.

    Args:
        stderr_text: The retained tail of the check's stderr.

    Returns:
        True when a line matches ``^Ran [1-9][0-9]* tests? in `` and the last
        line with text is ``OK``.
    """
    all_lines = stderr_text.splitlines()
    all_text_lines = [each_line.strip() for each_line in all_lines if each_line.strip()]
    has_ran_line = any(UNITTEST_RAN_PATTERN.match(each_line) for each_line in all_lines)
    return has_ran_line and bool(all_text_lines) and all_text_lines[-1] == UNITTEST_SUCCESS_LINE


def harness_arguments(all_arguments: list[str]) -> list[str]:
    """Replace the first ``-m unittest`` pair with the harness script and isolate the interpreter.

    Args:
        all_arguments: The check command argv, holding ``-m unittest``.

    Returns:
        The interpreter, then ``-I -S -B`` and a ``pycache_prefix`` below the
        interpreter file, where no directory can exist, so no ``.pyc`` file is
        read or written; then the other interpreter options before the pair,
        the harness script, and the unittest arguments after it.
    """
    pair_index = next(
        each_index
        for each_index, (each_flag, each_module) in enumerate(itertools.pairwise(all_arguments))
        if each_flag == MODULE_FLAG and each_module == UNITTEST_MODULE
    )
    return [
        all_arguments[0],
        *ALL_CHILD_INTERPRETER_FLAGS,
        *all_arguments[1:pair_index],
        str(UNITTEST_HARNESS_PATH),
        *all_arguments[pair_index + UNITTEST_PAIR_LENGTH :],
    ]


def has_harness_success(harness_stdout: bytes, nonce: str) -> bool:
    """Report whether the harness's stdout is its one successful result line under this run's nonce.

    Args:
        harness_stdout: Everything the check wrote to its stdout pipe, up to one byte past the limit.
        nonce: The nonce written to the harness's stdin.

    Returns:
        True when the bytes are one newline-terminated line of at most 4096
        bytes decoding to exactly the keys nonce, tests_run and was_successful,
        with this nonce, at least one test run, and success.
    """
    line_end = LINE_FEED.encode(HARNESS_RESULT_ENCODING)
    if len(harness_stdout) > HARNESS_RESULT_BYTE_LIMIT or not harness_stdout.endswith(line_end):
        return False
    if line_end in harness_stdout[: -len(line_end)]:
        return False
    try:
        report = json.loads(harness_stdout.decode(HARNESS_RESULT_ENCODING))
    except ValueError:
        return False
    if not isinstance(report, dict) or set(report) != ALL_HARNESS_RESULT_KEYS:
        return False
    tests_run = report.get("tests_run")
    return (
        isinstance(report.get("nonce"), str)
        and report["nonce"].isascii()
        and secrets.compare_digest(report["nonce"], nonce)
        and isinstance(tests_run, int)
        and not isinstance(tests_run, bool)
        and tests_run >= MINIMUM_TESTS_RUN
        and report.get("was_successful") is True
    )


def child_environment() -> dict[str, str]:
    """Return the base environment of a check or oracle child.

    ``run_jailed`` adds ``TEMP`` and ``TMP``, naming the child's own temporary
    folder, so the child sees those four variables only.

    Returns:
        ``PATH`` and ``PYTHONDONTWRITEBYTECODE=1``.
    """
    return {
        "PATH": os.environ.get("PATH", CHECK_PATH_FALLBACK),
        "PYTHONDONTWRITEBYTECODE": NO_BYTECODE_FLAG,
    }


def run_check_command(all_arguments: list[str], workspace_path: Path, timeout_seconds: float) -> bool:
    """Run one check command and report whether it exited 0 in time.

    Args:
        all_arguments: The argv list, its program already resolved.
        workspace_path: The working directory.
        timeout_seconds: Seconds before the command and what it started are killed.

    Returns:
        Whether the command exited 0 before the timeout; a ``-m unittest``
        command also needs the success summary on stderr and the harness's
        one successful result line under this run's nonce on stdout.

    Raises:
        GradeIntegrityRunStop: The check could not start restricted in its jail.
    """
    if not is_unittest_command(all_arguments):
        return _run_and_judge(all_arguments, workspace_path, timeout_seconds, None)
    nonce = secrets.token_hex(HARNESS_NONCE_BYTE_COUNT)
    return _run_and_judge(harness_arguments(all_arguments), workspace_path, timeout_seconds, nonce)


def _run_and_judge(all_arguments: list[str], workspace_path: Path, timeout_seconds: float, nonce: str | None) -> bool:
    should_require_summary = nonce is not None
    jailed_run = run_jailed(
        all_arguments,
        workspace_path,
        child_environment(),
        (nonce + LINE_FEED).encode(HARNESS_RESULT_ENCODING) if should_require_summary else b"",
        timeout_seconds,
        HARNESS_RESULT_BYTE_LIMIT,
        STDERR_RETAINED_BYTES if should_require_summary else None,
    )
    if not should_require_summary:
        if jailed_run.exit_code != 0:
            integrity_logger.warning("check failed: exit code %s", jailed_run.exit_code)
        return jailed_run.exit_code == 0
    if not (jailed_run.is_stderr_complete and jailed_run.is_stdout_complete):
        integrity_logger.warning("check failed: exit code %s, its output never ended", jailed_run.exit_code)
        return False
    stderr_text = jailed_run.stderr_tail.decode(STDERR_ENCODING, STDERR_DECODE_ERRORS)
    is_passing = (
        jailed_run.exit_code == 0
        and has_unittest_success_summary(stderr_text)
        and has_harness_success(jailed_run.stdout_head, nonce)
    )
    if not is_passing:
        integrity_logger.warning("check failed: exit code %s, stderr ends %s", jailed_run.exit_code, failure_summary(stderr_text))
    return is_passing


def failure_summary(stderr_text: str) -> str:
    """Name what a failed check's stderr ends with, each line cut to 400 characters and then ASCII-escaped.

    Args:
        stderr_text: The retained tail of the check's stderr.

    Returns:
        The last exception line, such as ``OSError: ...`` from a production
        module that crashed on its environment, then the last line with text,
        each as an ASCII ``repr``; ``''`` for an empty stderr.
    """
    all_text_lines = [each_line.strip() for each_line in stderr_text.splitlines() if each_line.strip()]
    if not all_text_lines:
        return repr("")
    all_exception_lines = [each_line for each_line in all_text_lines if EXCEPTION_LINE_PATTERN.fullmatch(each_line)]
    all_shown = [*all_exception_lines[-1:], all_text_lines[-1]]
    return FAILURE_SUMMARY_SEPARATOR.join(ascii(each_line[:CHECK_FAILURE_TEXT_LIMIT]) for each_line in dict.fromkeys(all_shown))
