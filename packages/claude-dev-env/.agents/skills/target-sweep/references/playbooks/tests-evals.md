# Tests & evals

Cut redundant and flaky tests, tighten suite P95, block slow or unsafe test patterns structurally, and prove every user-facing feature against real artifacts. Follow [`../inverse-trust-pyramid.md`](../inverse-trust-pyramid.md) for layering, Performance Mantras, and the frozen 5-round benchmark checklist.

## Use when

- `python-automation`: `tests/`, co-located `test_*.py`, `tools/review_model_eval.py`, `.claude/skills/convert-evals`, `.github/ci/check_test_quality.py`, `.github/ci/hung_test_guard.py`, or pytest/eval fixture work.
- `claude-dev-env`: `tests/`, `bin/*.test.mjs`, `.agents/skills/**/*.test.mjs`, `scripts/ci/*.test.mjs`, `hooks/lifecycle/*.test.mjs`, `tests/fresh-session/**/*.test.mjs`, `.agents/skills/build-eval`, `.agents/skills/test-runner`, or hook/skill test suites.
- Trigger when suite wall time drifts up, retries mask flakes, changes ship without observable proof, or tests rely on mocks or fixed sleeps.

## Baseline & P95 target

Freeze one repeatable harness (≥5 alternating A/B rounds, identical test selection, `errors === 0`) and record:

- **Suite wall time P50 / P95:** measure the targeted lane and note worker count (`pytest` workers or `--test-concurrency=4`).
- **Per-test tail latency:** capture the slowest 10 tests (`pytest --durations=10` or Node test reporter durations) and their share of wall time.
- **Flaky retry rate:** count reruns, timeouts, and intermittent failures across the baseline rounds.
- **Uncovered user-facing features:** count features in the target's verification surface that lack a real E2E test.
- **Mock-only vs real-artifact ratio:** compare tests that only assert doubles against tests exercising real files, processes, browsers, or HTTP/SSE servers.
- **Named limiter:** isolate whether tail latency comes from real sleeps, repeated browser/fixture startup, or unparallelized tests before changing code.

Hold any change that stays within noise or raises P95 or error count.

## Consolidate & cut

Delegate the first cut pass to `cleanup` (try deleting 90% or cutting P95 by 90% without breaking behavior; revert at the first failing gate):

- Delete duplicate tests and implementation-coupled tests that stay green when observable behavior breaks.
- Share expensive read-only fixtures at session or module scope while keeping mutable state, ports, and caches isolated per test.
- Replace `time.sleep` and fixed `setTimeout` polling loops with explicit event, frame, file, or condition waits that fail on timeout with diagnostic output.
- Isolate temporary files per test (`tmp_path` in pytest; `mkdtempSync` with `rmSync` in `finally` in Node) and never write into repo roots or theme directories.
- Collapse one-off test harness wrappers into shared helpers that drive the real entry point instead of a parallel copy.

## Structural guards

Turn every recurring test failure into an automatic check instead of a prose reminder:

- Block unguarded `time.sleep` and fixed `setTimeout` waits in test files; allow real-clock waits only via an explicit allowlist entry with owner and expiry.
- Block live network calls, credential reads, and production writes by default so tests fail closed unless explicitly opted in.
- Enforce test registration in CI: verify every `test_*.py` is collected (e.g., `.github/ci/collected_test_counts.py`) and every `*.test.mjs` matches a glob in `package.json` `scripts.test`.
- Enforce clean teardown of file watchers, SSE streams, headless browsers, and child processes; fail on leaked handles or hung workers (e.g., `.github/ci/hung_test_guard.py`).
- Run `.github/ci/check_test_quality.py` (or the repo's matching lint rule) so low-signal assertions and unguarded sleeps cannot re-enter.

## Testing net

- **Property tests:** cover every pure domain invariant (parsing, normalization, path safety, idempotence, round-trip formatting, grading math) with `hypothesis` in Python or `fast-check` (in `claude-dev-env` `devDependencies`) in Node.
- **True E2E tests:** add at least one end-to-end test per user-facing feature asserting observable behavior on the real artifact — CLI stdout and exit code, generated file bytes, Playwright DOM interaction, or live local HTTP/SSE responses.
- **Eval separation:** keep deterministic byte/format tests separate from rubric-graded AI evals (`tools/review_model_eval.py`, `convert-evals`, `build-eval`); preserve grader-validation vs stored-replay vs fresh-run labels, and keep draft eval criteria strictly `WARN`.
- **Mutation proof:** prove every new guard, property test, and E2E test fails on a real past defect (or a temporary reverted fix) before trusting a green run.

## Verify & handoff

1. Re-run the exact frozen 5-round harness and report before/after P50, P95, tail tests, flaky retry rate, and mock-only vs real-artifact ratio; remove temporary backups.
2. Run the matching suite for every touched target:
   - `python-automation`: matching `.claude/skills/verify` playbook, targeted `pytest`, `tools/review_model_eval.py`, or `convert-evals` recipe.
   - `claude-dev-env`: `npm test` (matching globs), `test-runner` for pytest or Playwright targets, and `build-eval` validation plus smoke for skill evals.
3. Update the target's verification skill when commands, markers, or covered features change.
4. Run `deslop` and `no-comments` to remove dead code and excuse comments.
5. Finish with `suggest` naming the single highest-impact follow-up.

## Pitfalls

- **Windows `NODE_PATH` and ESM package resolution:** Node ESM ignores `NODE_PATH` for bare specifiers; resolve dependencies via local `node_modules` or `pathToFileURL`, and build paths with `join` instead of hardcoded slashes.
- **Leaked live environment variables:** inherited vars like `ANTIGRAVITY_LS_ADDRESS` or `GITHUB_TOKEN` turn isolated tests into live calls or flip conditional branches; scrub or override them per test with `monkeypatch.delenv` or an explicit child `env`.
- **Asserting mock call order instead of user-visible output:** verifying call sequences locks tests to internals, breaks valid refactors, and stays green when output bytes, exit codes, or rendered states are wrong.
- **Stale passing tests after API signature changes:** over-mocked tests and broad `except Exception` blocks stay green after parameters are renamed, removed, or reordered; call the real entry point and assert exact outputs or typed errors.
