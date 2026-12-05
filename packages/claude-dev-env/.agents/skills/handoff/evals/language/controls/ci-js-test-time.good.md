## What this does

My automatic checks finish in half the time. Every test still runs.

```mermaid
%%{init: {"themeVariables": {"fontSize": "13px"}, "flowchart": {"wrappingWidth": 260, "padding": 6, "nodeSpacing": 24, "rankSpacing": 22, "diagramPadding": 4}}}%%
flowchart TD
  A[One check is fast enough now] --> B[Speed up the other check]
  B --> C{Other check at half the time?}
  C -- no --> B
  C -- yes --> D[Merge the change]
  classDef step fill:#dbeafe,color:#1e3a8a
  classDef ask fill:#ede9fe,color:#4c1d95
  classDef done fill:#dcfce7,color:#14532d
  class A,B step
  class C ask
  class D done
```

<details><summary>Full detail</summary>

## The goal

Discipline: CI and build engineering, test suite duration.

The elapsed time of the Ubuntu JS check and of the Windows installer lifecycle check drops by 50%. Invariant: all 711 JS tests keep running with the same assertions, globs and timeouts.

## Open route

Reach the goal any way that works. Use the world as your oyster. Rebuild, replace or question anything I built. What I built is a starting point.

## Where it stands

One run per setting on a fresh GitHub-hosted runner, 711 tests each.

- Ubuntu, concurrency one: 129.12 s. https://github.com/jl-cmd-projects/claude-dev-env/actions/runs/39315143620
- Ubuntu, concurrency four: 70.07 s, a 45.7% reduction. `Duration ratio 0.543, limit 0.600`. Under a 0.5 limit the comparison fails.
- Windows, prior completed serial check: 851.50 s.
- Windows, concurrency four with `TEMP` and `TMP` at `runner.temp`: 179.42 s, a 78.9% reduction. `Duration ratio 0.211, limit 0.500`. https://github.com/jl-cmd-projects/claude-dev-env/actions/runs/39316512989

## What I built and tried

- https://github.com/jl-cmd-projects/claude-dev-env/pull/2087, base main, head codex/speed-up-ci, open. The full test workflow passes every job: https://github.com/jl-cmd-projects/claude-dev-env/actions/runs/39317511912
- `python .github/ci/compare_js_test_runs.py before.log after.log --max-ratio <limit>` compares test counts, passed-test names, failures, cancellations and elapsed time. It prints `Same 711 tests, 711 passed` for the Ubuntu pair and exits 2 for a faster report that is missing a test.
- Windows with concurrency four and the OS temp volume took 754.75 s for the 711 tests in one run. The temp volume is the cause of most of the Windows time.

## Done when

- `compare_js_test_runs.py` passes with `--max-ratio 0.5` for the Ubuntu pair.
- It prints `Same 711 tests, 711 passed` for both pairs.
- Pull request 2087 is merged with CI green.

</details>
