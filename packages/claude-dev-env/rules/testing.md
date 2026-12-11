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

Use red, green, refactor for fixes and new behavior. For a live job fix, follow `alwaysfix`: write the failing end-to-end test first and drive the job's entry point against a local stand-in. Read [`TEST_QUALITY.md`](../docs/TEST_QUALITY.md) for assertion guidance. A production fix titled `fix` needs a changed Python or Node test that fails on base and passes on head.

**Enforcement:** `useless_test_checks.py` and `code_rules_test_assertions.py` catch weak assertions; `Fix test proof` checks fix tests.

**Full text:** [guide](../docs/rule-guides/testing.md). Read it for test boundaries, test order, and fix proof.
