"""Constants for the public-function paired-test coverage check in ``code_rules_enforcer``.

Lives under the hooks-tree ``hooks_constants`` package so its module-level
UPPER_SNAKE constants satisfy the CODE_RULES "constants live in config"
requirement and share a home with the other hook-tree configuration.
"""

from __future__ import annotations


PYTHON_SOURCE_SUFFIX: str = ".py"
TESTS_DIRECTORY_NAME: str = "tests"
INIT_MODULE_FILENAME: str = "__init__.py"
STEM_TEST_FILENAME_PREFIX: str = "test_"
STEM_TEST_FILENAME_SUFFIX: str = "_test.py"
ALL_TEST_FILENAME_GLOBS: tuple[str, ...] = ("test_*.py", "*_test.py")
ALL_END_TO_END_TEST_MARKERS: tuple[str, ...] = ("e2e", "end_to_end")
EXEMPT_PUBLIC_FUNCTION_NAMES: frozenset[str] = frozenset({"main"})
ANCESTOR_DIRECTORY_WALK_LIMIT: int = 10
MAX_TEST_FILES_SCANNED: int = 200
MINIMUM_COVERED_PUBLIC_FUNCTIONS: int = 1
MAX_PAIRED_TEST_COVERAGE_ISSUES: int = 25
MISSING_PAIRED_TEST_GUIDANCE: str = (
    "is exercised by no test in the module's paired test suite, though that"
    " suite already exercises this module (covering another public function or"
    " referencing a private helper) - reach it through an end-to-end test that"
    " drives the job's entry point against a local stand-in, named with e2e or"
    " placed under an e2e folder of the suite, or, for a boundary that test"
    " cannot reach, add a behavioral test that calls it and asserts on its"
    " result (CODE_RULES paired-test rule)"
)
TEST_SUITE_OMITS_FUNCTION_GUIDANCE: str = (
    "is a public function this stem-matched test suite defines its module for"
    " but exercises nowhere, though the suite already covers another public"
    " function in that module - reach it through an end-to-end test that"
    " drives the job's entry point against a local stand-in, named with e2e or"
    " placed under an e2e folder of the suite, remove the function, or, for a"
    " boundary that test cannot reach, add a behavioral test of it (CODE_RULES"
    " paired-test rule)"
)
