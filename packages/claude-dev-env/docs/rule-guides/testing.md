# Testing standards

Full text behind [`rules/testing.md`](../../rules/testing.md).

> **Reference:** [`TEST_QUALITY.md`](../TEST_QUALITY.md) for test review.

## Start at the public entry point

Run the command, request, or job that the caller uses. Keep the production path active through the behavior under test. Use controlled substitutes at external boundaries and assert what the caller receives or observes.

For a command-line fix, launch the command as a subprocess with saved input. Check the exit code and the relevant output or written file. For a missing optional dependency, omit the dependency in an isolated environment. Call the public entry point and check the documented fallback or error.

For a live job fix, keep the job's transport, retries, and wrappers active. Serve recorded external responses from a local stand-in. Assert the result the job's user sees. Follow [`alwaysfix`](../../.agents/skills/alwaysfix/SKILL.md) for the required proof.

## Justify each isolated test

Name the uncovered boundary or the prohibitive setup or runtime cost that warrants an isolated test. Name the behavior that this test adds to the public-entry coverage. Check for overlap. Remove a redundant mock test when the public-entry test exercises the same behavior and checks the same outcome. Keep a mock when it supplies a boundary outside the process that the test must control.

## Specify proof in the worker brief

Name the public entry point, saved input or fixture, expected failure on base, and expected result on head. Require the same entry point, input, and assertion for both runs. Name the unchanged behavior to check and a negative control that shows the assertion can detect the defect. Record the command and observed results for each run. For any isolated test, require its boundary or cost justification.

## Test order

The TDD skill (`pstack:tdd`) carries the red, green, refactor procedure. No hook or lint checks the order. Review reads the reproducing test on the diff.

## Fix proof job

The `Fix test proof` job in `.github/workflows/pr-check.yml` runs `_shared/pr-loop/scripts/fix_pr_test_proof.py` on pull requests whose title starts with `fix`. Node proof tests end in `.test.mjs`, `.test.js`, or `.test.cjs`, and the job runs them with `node --test` after it installs the package's JavaScript test dependencies. The base run links the head's installed `node_modules` folders into its checkout, so a test that imports a package fails there only because of the behavior it checks. A docs-only or CI-only fix passes. A fix proven by a PowerShell test also needs Python or Node proof.

## Feature end-to-end proof job

The `Feature E2E proof` job in `.github/workflows/pr-check.yml` runs `_shared/pr-loop/scripts/feature_e2e_proof.py` on pull requests whose title starts with `feat`. Every feature PR (including docs-only, rule-only, config-only, and CI-only features) needs a passing end-to-end test named with `e2e`, `end_to_end`, or `end-to-end` as whole tokens (such as `test_drawer_e2e.py`, `drawer-e2e.test.mjs`, or `test_flow_end_to_end.py`) or placed under an `e2e/`, `end_to_end/`, or `end-to-end/` folder. Exercise the surface a user clicks or runs, including launching a local host or browser harness when the feature lives inside an app panel.
