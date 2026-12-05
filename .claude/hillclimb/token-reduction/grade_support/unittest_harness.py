"""Run a unittest check the way ``python -m unittest`` does, then report its result under the grader's nonce.

The grader starts it in place of ``-m unittest`` and writes one line, a fresh
random nonce, to its stdin::

    <python> unittest_harness.py [unittest arguments ...]

    1. take references to the unittest classes, ``TestResult.wasSuccessful``,
       ``json.dumps`` and ``os.write`` it uses, before any test or production
       module loads
    2. read the nonce from stdin, then point descriptor 0 at the null device
    3. copy descriptor 1, the grader's result pipe, to a private descriptor,
       then point descriptor 1 at the null device, so a print from production
       code never reaches the pipe
    4. put the working directory first on sys.path, as ``-m unittest`` does
    5. run the tests through the saved ``TestProgram`` and ``TextTestRunner``
    6. write one line {"nonce", "tests_run", "was_successful"} to the private
       descriptor, ``was_successful`` from the saved method on a result whose
       type is the saved ``TextTestResult``
    7. exit 0 when the run succeeded, else 1

The grader passes the check only when the pipe holds exactly that one line
with its nonce, at least one test run and success. The result never touches a
file or argv, so code that runs after step 6 cannot rewrite it, and a line
written before or after it makes the pipe hold more than one line. Code that
patches unittest after step 1 leaves the saved references unchanged. Code in
this process can still read its memory; ``grade_support.tamper_screen``
refuses the primitives that reach it before the check starts.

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

SAVED_TEST_PROGRAM = unittest.TestProgram
SAVED_TEXT_RUNNER = unittest.TextTestRunner
SAVED_TEXT_RESULT = unittest.TextTestResult
SAVED_WAS_SUCCESSFUL = unittest.TestResult.wasSuccessful
SAVED_DUMPS = json.dumps
SAVED_WRITE = os.write
SAVED_CLOSE = os.close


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


def main() -> int:
    """Run the check and write its result line.

    Returns:
        0 when every test passed, 1 when one failed or errored or the runner
        returned a result of another type.
    """
    nonce = _read_nonce()
    result_descriptor = _private_result_descriptor()
    sys.path[0] = os.getcwd()
    all_unittest_arguments = [UNITTEST_PROGRAM_NAME, *sys.argv[1:]]
    sys.argv = list(all_unittest_arguments)
    test_result = SAVED_TEST_PROGRAM(
        module=None, argv=all_unittest_arguments, exit=False, testRunner=SAVED_TEXT_RUNNER
    ).result
    is_saved_type = type(test_result) is SAVED_TEXT_RESULT
    was_successful = is_saved_type and SAVED_WAS_SUCCESSFUL(test_result) is True
    report = {
        "nonce": nonce,
        "tests_run": test_result.testsRun if is_saved_type else 0,
        "was_successful": was_successful,
    }
    _write_result(result_descriptor, SAVED_DUMPS(report).encode(RESULT_ENCODING) + RESULT_LINE_END)
    return 0 if was_successful else 1


if __name__ == "__main__":
    sys.exit(main())
