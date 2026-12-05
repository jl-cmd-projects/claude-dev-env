"""Run a unittest check the way ``python -m unittest`` does, then report its result under the grader's nonce.

The grader starts it in place of ``-m unittest`` and writes one line, a fresh
random nonce, to its stdin::

    <python> unittest_harness.py <result path> [unittest arguments ...]

    1. read the nonce from stdin, then point descriptor 0 at the null device,
       before any test or production module loads
    2. put the working directory first on sys.path, as ``-m unittest`` does
    3. run ``unittest.main(module=None, exit=False)`` with the arguments
    4. write {"nonce", "tests_run", "was_successful"} as JSON to the result path
    5. exit 0 when the run succeeded, else 1

The grader passes the check only when the result file holds its nonce, at
least one test ran and the run succeeded. Production code that prints a fake
summary and exits early never reaches step 4, and it cannot read the nonce
from stdin, argv, the environment or a file. It still runs in this process,
so code written to search this process's memory for the nonce is out of
scope; ``grade.py`` states that limit.

Only the standard library loads before step 3, so nothing from the eval root
shadows a module the check imports.
"""

import json
import os
import sys
import unittest

UNITTEST_PROGRAM_NAME = "python -m unittest"
RESULT_ENCODING = "utf-8"
MINIMUM_ARGUMENT_COUNT = 2
USAGE_EXIT_CODE = 2


def _read_nonce() -> str:
    nonce = sys.stdin.readline().strip()
    null_descriptor = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null_descriptor, 0)
    os.close(null_descriptor)
    return nonce


def main() -> int:
    """Run the check and write its result.

    Returns:
        0 when every test passed, 1 when one failed or errored, 2 on a usage error.
    """
    if len(sys.argv) < MINIMUM_ARGUMENT_COUNT:
        return USAGE_EXIT_CODE
    result_path = sys.argv[1]
    all_unittest_arguments = sys.argv[2:]
    nonce = _read_nonce()
    sys.path[0] = os.getcwd()
    sys.argv = [UNITTEST_PROGRAM_NAME, *all_unittest_arguments]
    test_result = unittest.main(module=None, argv=sys.argv, exit=False).result
    was_successful = test_result.wasSuccessful()
    report = {
        "nonce": nonce,
        "tests_run": test_result.testsRun,
        "was_successful": was_successful,
    }
    with open(result_path, "wb") as result_file:
        result_file.write(json.dumps(report).encode(RESULT_ENCODING))
    return 0 if was_successful else 1


if __name__ == "__main__":
    sys.exit(main())
