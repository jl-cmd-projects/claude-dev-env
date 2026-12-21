---
paths:
  - "**/test_*.py"
  - "**/*_test.py"
  - "**/*.test.*"
  - "**/*.spec.*"
  - "**/conftest.py"
  - "**/tests/**"
---

# Testing standards

**When:** Write or review behavior tests.

Use red, green, refactor for fixes and new behavior. Start at the public entry point and assert the result the caller sees. For each isolated test, name the uncovered boundary or prohibitive cost that warrants it. For a live job fix, follow `alwaysfix`. Read [`TEST_QUALITY.md`](../docs/TEST_QUALITY.md) for assertion guidance. A production fix titled `fix` needs a changed Python or Node test that fails on base and passes on head. Every feature PR titled `feat` needs a passing user-based end-to-end test (named with `e2e`, `end_to_end`, or `end-to-end`, or placed under `e2e/`, `end_to_end/`, or `end-to-end/`) that exercises the entry point a user runs or clicks.

**Enforcement:** `useless_test_checks.py` and `code_rules_test_assertions.py` catch weak assertions; `Fix test proof` checks fix tests; `Feature E2E proof` checks feature end-to-end tests.

**Full text:** [guide](../docs/rule-guides/testing.md). Read it for test boundaries, worker briefs, test order, and fix proof.
