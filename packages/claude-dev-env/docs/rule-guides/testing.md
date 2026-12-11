# Testing standards

Full text behind [`rules/testing.md`](../../rules/testing.md).

> **Reference:** [`TEST_QUALITY.md`](../TEST_QUALITY.md) for test review.

## Test the job through its entry point

For a live job fix, keep the job's transport, retries, and wrappers active. Serve recorded external responses from a local stand-in. Assert the result the job's user sees. Follow [`alwaysfix`](../../.agents/skills/alwaysfix/SKILL.md) for the required proof.

## Test order

The TDD skill (`pstack:tdd`) carries the red, green, refactor procedure. No hook or lint checks the order. Review reads the reproducing test on the diff.

## Fix proof job

The `Fix test proof` job in `.github/workflows/pr-check.yml` runs `_shared/pr-loop/scripts/fix_pr_test_proof.py` on pull requests whose title starts with `fix`. Node proof tests end in `.test.mjs`, `.test.js`, or `.test.cjs`, and the job runs them with `node --test`. A docs-only or CI-only fix passes. A fix proven by a PowerShell test also needs Python or Node proof.
