---
paths:
  - "**/*.py"
---

# Public-Function Paired-Test Coverage

**When this applies:** Writing a production Python module whose stem-matched test file (`test_<stem>.py` or `<stem>_test.py`) already exercises it, or writing that test file.

Every public function such a module defines is reached by a behavioral test. An end-to-end test in the suite, named with `e2e` or placed under an `e2e` folder, that drives the job's entry point against a local stand-in and names the module or its package's import path covers every public function of that module, and the alwaysfix skill prefers it. When no end-to-end test reaches a new public function there, extend one to reach it in the same change. Write an isolated test only for a boundary the end-to-end test cannot reach. `main` and underscore-prefixed functions need none.

**Enforcement:** `check_public_function_missing_paired_test` and `check_test_file_omits_module_public_function` in `code_rules_paired_test.py`, which the staged policy lint runs through `code_rules_enforcer.py`. Both record smells per [`flag-non-breaking-findings.md`](flag-non-breaking-findings.md).

**Full text:** [guide](../docs/rule-guides/paired-test-coverage.md).
