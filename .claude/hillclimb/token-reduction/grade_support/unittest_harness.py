"""Run a unittest check the way ``python -m unittest`` does, then report its result under the grader's nonce.

The grader starts it in place of ``-m unittest`` and writes one line, a fresh
random nonce, to its stdin::

    <python> unittest_harness.py [unittest arguments ...]

    1. take references to the unittest classes, ``TestResult.wasSuccessful``,
       ``json.dumps``, ``os.write``, ``os._exit`` and stderr it uses, before
       any test or production module loads
    2. read the nonce from stdin, then point descriptor 0 at the null device
    3. copy descriptor 1, the grader's result pipe, to a private descriptor,
       then point descriptor 1 at the null device, so a print from production
       code never reaches the pipe
    4. put the working directory first on sys.path, as ``-m unittest`` does
    5. run the tests through the saved ``TestProgram`` and ``TextTestRunner``;
       any exception the run raises, ``SystemExit`` from production code
       included, counts as a failed run
    6. write one line {"nonce", "tests_run", "was_successful"} to the private
       descriptor, ``was_successful`` from the saved method on a result whose
       type is the saved ``TextTestResult``; a failed write counts as a failed run
    7. flush the saved stderr and end the process through the saved
       ``os._exit``: 0 when the run succeeded, else 1, so no exit handler,
       finalizer or replaced ``sys.exit`` runs after the result

The grader passes the check only when the pipe holds exactly that one line
with its nonce, at least one test run and success. The result never touches a
file or argv, so code that runs after step 6 cannot rewrite it, and a line
written before or after it makes the pipe hold more than one line. The exit
code belongs to the harness too: production code that writes a line and
raises ``SystemExit(0)``, or assigns its own function to ``sys.exit``, still ends in exit 1 for a
failing run, and the grader needs exit 0. Code that patches unittest after
step 1 leaves the saved references unchanged. Code in this process can still
read its memory; ``grade_support.tamper_screen`` refuses the primitives that
reach it before the check starts.

Only the standard library loads before step 5, so nothing from the eval root
shadows a module the check imports.
"""

import json
import os
import sys
import unittest

UNITTEST_PROGRAM_NAME = "python -m unittest"
RESULT_ENCODING = "utf-8"
RESULT_LINE_END = b"\n"
STANDARD_INPUT_DESCRIPTOR = 0
STANDARD_OUTPUT_DESCRIPTOR = 1
SUCCESS_EXIT_CODE = 0
FAILURE_EXIT_CODE = 1

SAVED_TEST_PROGRAM = unittest.TestProgram
SAVED_TEXT_RUNNER = unittest.TextTestRunner
SAVED_TEXT_RESULT = unittest.TextTestResult
SAVED_WAS_SUCCESSFUL = unittest.TestResult.wasSuccessful
SAVED_DUMPS = json.dumps
SAVED_WRITE = os.write
SAVED_CLOSE = os.close
SAVED_EXIT = os._exit
SAVED_STDERR = sys.stderr


def _point_at_null(descriptor: int, open_flags: int) -> None:
    null_descriptor = os.open(os.devnull, open_flags)
    os.dup2(null_descriptor, descriptor)
    os.close(null_descriptor)


def _read_nonce() -> str:
    nonce = sys.stdin.readline().strip()
    _point_at_null(STANDARD_INPUT_DESCRIPTOR, os.O_RDONLY)
    return nonce


def _private_result_descriptor() -> int:
    sys.stdout.flush()
    result_descriptor = os.dup(STANDARD_OUTPUT_DESCRIPTOR)
    _point_at_null(STANDARD_OUTPUT_DESCRIPTOR, os.O_WRONLY)
    return result_descriptor


def _write_result(result_descriptor: int, result_bytes: bytes) -> None:
    written_count = 0
    while written_count < len(result_bytes):
        written_count += SAVED_WRITE(result_descriptor, result_bytes[written_count:])
    SAVED_CLOSE(result_descriptor)


def _run_tests(all_unittest_arguments: list[str]) -> object:
    try:
        return SAVED_TEST_PROGRAM(
            module=None, argv=all_unittest_arguments, exit=False, testRunner=SAVED_TEXT_RUNNER
        ).result
    except BaseException:
        return None


def main() -> int:
    """Run the check and write its result line.

    Returns:
        0 when every test passed, 1 when one failed or errored, the run
        raised, the runner returned a result of another type, or the result
        line could not be written.
    """
    nonce = _read_nonce()
    result_descriptor = _private_result_descriptor()
    sys.path[0] = os.getcwd()
    all_unittest_arguments = [UNITTEST_PROGRAM_NAME, *sys.argv[1:]]
    sys.argv = list(all_unittest_arguments)
    test_result = _run_tests(all_unittest_arguments)
    is_saved_type = type(test_result) is SAVED_TEXT_RESULT
    was_successful = is_saved_type and SAVED_WAS_SUCCESSFUL(test_result) is True
    report = {
        "nonce": nonce,
        "tests_run": test_result.testsRun if is_saved_type else 0,
        "was_successful": was_successful,
    }
    try:
        _write_result(result_descriptor, SAVED_DUMPS(report).encode(RESULT_ENCODING) + RESULT_LINE_END)
    except OSError:
        return FAILURE_EXIT_CODE
    return SUCCESS_EXIT_CODE if was_successful else FAILURE_EXIT_CODE


def _exit_through_saved_references(exit_code: int) -> None:
    try:
        SAVED_STDERR.flush()
    except (OSError, ValueError):
        exit_code = FAILURE_EXIT_CODE
    SAVED_EXIT(exit_code)


if __name__ == "__main__":
    try:
        harness_exit_code = main()
    except BaseException:
        harness_exit_code = FAILURE_EXIT_CODE
    _exit_through_saved_references(harness_exit_code)
