"""Constants for the feature pull request end-to-end test proof check."""

from __future__ import annotations

import re

FEAT_TITLE_PATTERN: re.Pattern[str] = re.compile(r"^feat(\([^)]*\))?!?:")
ALL_E2E_MARKERS: frozenset[str] = frozenset({"e2e", "end_to_end"})
E2E_STEM_PATTERN: re.Pattern[str] = re.compile(r"(?:^|[_.-])(?:e2e|end[_-]to[_-]end)(?:[_.-]|$)")
PYTEST_MODULE_ARGS: tuple[str, ...] = ("-m", "pytest")
PASSED_EXIT_CODE: int = 0
FAILED_EXIT_CODE: int = 1

NOT_A_FEATURE_MESSAGE: str = (
    "feature_e2e_proof: the title is outside the feat type; nothing to prove."
)
NO_PRODUCTION_CHANGE_MESSAGE: str = (
    "feature_e2e_proof: the feature changes no production code; nothing to prove."
)
NO_E2E_TEST_MESSAGE: str = (
    "feature_e2e_proof: this feature changes production code and no end-to-end test. "
    "Add a user-based end-to-end test (named with e2e or end_to_end, or placed under an e2e/ folder) "
    "that exercises the feature through the entry point a user runs or clicks."
)
HEAD_FAILURE_MESSAGE: str = (
    "feature_e2e_proof: a changed end-to-end test fails on the head in {group_root}."
)
PROVEN_MESSAGE: str = (
    "feature_e2e_proof: {count} changed end-to-end test(s) pass on the head."
)
