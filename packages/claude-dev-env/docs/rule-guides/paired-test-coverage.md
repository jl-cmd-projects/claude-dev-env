# Public-Function Paired-Test Coverage

Full text behind [`rules/paired-test-coverage.md`](../../rules/paired-test-coverage.md), which loads in sessions as the short form.

**When this applies:** Either side of a paired module/test pair, so the check fires whichever file the write touches:

- A Write or Edit to a production Python module that already has a dedicated stem-matched test file — `test_<stem>.py` beside the module or under an ancestor `tests/` directory — whose paired suite already exercises the module, either by covering at least one of its public functions or by referencing one of its private helpers by name.
- A Write or Edit to a stem-matched test file (`test_<stem>.py` or `<stem>_test.py`) whose paired production module exists on disk and whose post-edit suite already exercises at least one of that module's public functions.

## Rule

Every public function a production module defines is reached by a behavioral test. A suite that covers the module function by function leaves a forgotten test when it omits a public entry point: a reader who trusts the suite to cover the module's public surface misses that gap. An end-to-end test that drives the job's entry point through every layer against a local stand-in closes the same gap with no per-function test, and the alwaysfix skill prefers it.

When you add a public function to a module whose test suite already exercises that module — covering a sibling public function, or testing one of its private helpers — reach it from the suite's end-to-end test, or add a behavioral test that calls the new function and asserts on its return value or side effect, in the same change that adds the function. A suite that exercises only a private helper (such as a color-conversion helper) while leaving the module's public renderers untested is the exact gap this rule closes. This is the function-level half of the project rule "Every new production code path gets a paired behavioral test ... call the path and assert on what it does."

## What the check covers

Two complementary checks in `code_rules_paired_test.py` reach changed files through `code_rules_enforcer.py`, which the staged policy lint runs under its `code-rules` rule. No write-time hook runs them, so CI is where they report, against the merge base. The two checks cover the two write orders.

Both checks record smells, per [`flag-non-breaking-findings.md`](../../rules/flag-non-breaking-findings.md). `SEVERITY_BY_CHECK_ID` in `scripts/policy_lint/config/check_catalog_constants.py` declares `code-rules/paired-test-missing-function` and `code-rules/paired-test-omitted-function` as smells. The lint prints each finding as a warning, records it as one file in `.claude/followups/`, and exits zero when every finding is a warning. A later pull request covers each function, through an end-to-end test where the module serves a job.

`check_public_function_missing_paired_test` runs on a production Python write or edit and flags a public function when all of these hold:

1. The target is production code — not a test module, hook infrastructure, config module, migration, workflow registry, or `__init__.py`.
2. A stem-matched test file exists for the module — `test_<stem>.py` or `<stem>_test.py` beside the module, or `test_<stem>.py` under an ancestor `tests/` directory.
3. That suite already exercises the module — referencing at least one public function the module defines, or referencing one of its private (underscore-prefixed) helper functions by name — the signature of a maintained per-module suite.
4. The public function is referenced by no test file in the directory that holds the stem-matched test.

`check_test_file_omits_module_public_function` runs on a stem-matched test-file write or edit and closes the reverse order, in which the production module is written before its test file exists. It resolves the production module the written `test_<stem>.py` or `<stem>_test.py` file pairs with — beside the test file, or in the parent of the `tests/` directory that holds it — reads that module from disk, and flags every public function the post-edit suite references nowhere, subject to the same established-suite precondition (the suite already covers at least one of the module's public functions). A production module that is itself exempt — a test module, hook infrastructure, config module, migration, workflow registry, or `__init__.py` — is skipped.

A public function counts as covered when its name appears — imported, called, or named — in any `test_*.py` or `*_test.py` file in the suite directory, so a function exercised by a differently-named sibling test still counts. An end-to-end test of the suite, a test file whose stem carries `e2e` or `end_to_end` as whole words or a test file in an `e2e` or `end_to_end` folder of the suite, covers every public function of a module it names by the module's stem or an import path inside its package, such as `pkg.job`, and both checks stay silent for that module. `main` and underscore-prefixed functions are never required to carry a test.

## Relationship to the file-level TDD order

No hook or lint checks the order in which a test and its module are written. Red-green-refactor is the default loop, and the TDD skill (`pstack:tdd`) carries it; a prototype may run ahead of its tests and adds them before the pull request goes ready. This check judges coverage one function at a time for a module that already carries a stem-matched test file, and reports any public function that file leaves uncovered.

## Why this check is mechanical

A public function with no test reads as covered when the module's test file sits right beside it and exercises its siblings. The gap survives review because the suite looks complete. Running the lint on every staged change records each gap in the follow-up ledger, where `cde followup list` names it until a pull request closes it.
