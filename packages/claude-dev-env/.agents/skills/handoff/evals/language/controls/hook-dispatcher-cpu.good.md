## What this does

Every command I run starts far fewer helper programs. Each command uses under a third of the computer time it uses today. No check is lost.

```mermaid
%%{init: {"themeVariables": {"fontSize": "13px"}, "flowchart": {"wrappingWidth": 260, "padding": 6, "nodeSpacing": 24, "rankSpacing": 22, "diagramPadding": 4}}}%%
flowchart TD
  A[Helper checks run inside two programs] --> B[Wait for the automatic checks]
  B --> C{Every check green?}
  C -- no --> D[Repair what failed]
  D --> B
  C -- yes --> E[Merge the change]
  classDef step fill:#dbeafe,color:#1e3a8a
  classDef ask fill:#ede9fe,color:#4c1d95
  classDef done fill:#dcfce7,color:#14532d
  class A,B,D step
  class C ask
  class E done
```

<details><summary>Full detail</summary>

## The goal

Discipline: Claude Code hook dispatch, process and CPU cost.

Hooks cost less CPU per Bash call than on main, where they start 11 Python processes per call. Invariant: Claude Code receives the same decision, reasons and notes as on main.

## Open route

Reach the goal any way that works. Use the world as your oyster. Rebuild, replace or question anything I built. What I built is a starting point.

## Where it stands

Job-object CPU accounting over 10 rounds of a `git status` call, measured while other sessions ran test suites on the same PC. Failure mode: measurement noise from CPU contention on a shared host.

| Commit | PreToolUse CPU | PostToolUse CPU | Per Bash call | Processes |
| --- | --- | --- | --- | --- |
| main at 114d690ef02 | 1,669 ms | 612 ms | 2,281 ms | 27 |
| c3e590487 | 417 ms | 223 ms | 640 ms | 6 |

The differential check on c3e590487 shows 0 differences in 36 cases. CI on the pull request has not finished.

## What I built and tried

- https://github.com/jl-cmd-projects/claude-dev-env/pull/2563, base main, head perf/fold-shell-hooks-into-dispatchers, open.
- Five hooks run inside `blocking/bash_pre_tool_use_dispatcher.py` and two inside `blocking/bash_post_call_dispatcher.py`. `hooks.json` has no `Bash|PowerShell` matcher of their own for them.
- Commit 00b1c7376 ran the note hooks after the gates. The differential check found 6 differences in 36 cases. Failure mode: a regression where each deny suppressed the note. On c3e590487 the two note hooks run before every gate, and the dispatcher writes an `additionalContext` note when no hook decides.
- The PreToolUse dispatcher timeout is 120 seconds. `test_gate_run_reads.py` checks the sum of the gate read budgets. The resolve thread gate took 46 seconds on a 169 MB transcript and runs last in the chain.
- An install of main and then c3e590487 left `PreToolUse 'Bash|PowerShell' npx_pele_guidance.py` in settings. Failure mode: a stale registration after an upgrade. `session/npx_pele_guidance.py` is now in `FOLDED_HOOK_RELATIVE_PATHS`, and no such registration stays.

## Done when

- CI is green on pull request 2563 and it is merged.
- The differential check shows 0 differences in 36 cases on the merged head.
- CPU per Bash call on the merged head is at or under 640 ms over 10 rounds.

</details>
