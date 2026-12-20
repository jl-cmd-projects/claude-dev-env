# Tests & evals

Apply [../shared-rules.md](../shared-rules.md) and [../inverse-trust-pyramid.md](../inverse-trust-pyramid.md).

## Use when

- Companion: `tests/`, `test_*.py`, `review_model_eval.py`, `convert-evals`.
- Companion guards: `check_test_quality.py`, `hung_test_guard.py`.
- `claude-dev-env`: `tests/`, `bin/*.test.mjs`, `.agents/skills/**/*.test.mjs`, `scripts/ci/*.test.mjs`, `build-eval`.
- Triggers: rising suite wall time, retry-masked flakes, mock-only suites, fixed sleeps, or uncovered features.

## Baseline & P95 target

- Suite wall time P50/P95 with worker count (`pytest` workers or `--test-concurrency=4`).
- Slowest 10 tests (`pytest --durations=10` or Node reporter) and their share of wall time.
- Flaky retry rate, uncovered verification-surface features, and mock-only vs artifact test ratio.
- Limiter: wall-clock sleeps, repeated browser/fixture startup, or unparallelized lanes.

## Consolidate & cut

- Delete duplicate and implementation-coupled tests that stay green when behavior breaks.
- Share read-only fixtures at session/module scope; isolate mutable state, ports, and caches per test.
- Replace `time.sleep` and fixed `setTimeout` polls with event/frame/file/condition waits that fail loudly.
- Collapse one-off harnesses into shared helpers driving production entry points.

## Structural guards

- Ban unguarded `time.sleep` and fixed `setTimeout` waits unless allowlisted with owner and expiry.
- Block live network, credential reads, and production writes by default.
- Collection parity: companion `.github/ci/collected_test_counts.py`; `package.json` `scripts.test` matches `*.test.mjs`.
- Enforce teardown of watchers, SSE, browsers, and child processes (`.github/ci/hung_test_guard.py`).
- Lint test quality with `.github/ci/check_test_quality.py` (or repo equivalent).

## Testing & verify

- Property tests: pure invariants via `hypothesis` or `fast-check` (`claude-dev-env` `devDependencies`).
- E2E: built-artifact CLI stdout/exit, file bytes, Playwright DOM, or local HTTP/SSE per user feature.
- Separate byte tests from rubric evals (`review_model_eval.py`, `convert-evals`, `build-eval`); draft criteria `WARN`.
- Mutation proof: confirm new guards/tests fail on a past defect or reverted fix before trusting green.
- Run matching suite: companion verify playbook/`pytest`; `claude-dev-env` `npm test`, `test-runner`, `build-eval`.

## Pitfalls

- Node ESM ignores `NODE_PATH`; resolve via local `node_modules` or `pathToFileURL`, join with `join`.
- Inherited env vars (`ANTIGRAVITY_LS_ADDRESS`, `GITHUB_TOKEN`) turn isolated tests live; scrub per test.
- Mock call-order assertions lock tests to internals while missing wrong output bytes or exit codes.
- Over-mocked tests and broad `except Exception` hide renamed/removed API signatures.
