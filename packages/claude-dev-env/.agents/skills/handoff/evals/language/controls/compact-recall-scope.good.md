## What this does

After a long job gets squeezed, my helper looks up my own words first. Then it does the job I asked for, at the size I asked for.

```mermaid
%%{init: {"themeVariables": {"fontSize": "13px"}, "flowchart": {"wrappingWidth": 260, "padding": 6, "nodeSpacing": 24, "rankSpacing": 22, "diagramPadding": 4}}}%%
flowchart TD
  A[Helper reads my own words after a squeeze] --> B[Show the squeeze signal reaches the helper]
  B --> C{Signal seen in a live run?}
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

Discipline: agent context compaction, measured with behavior evaluation.

After a compaction, a Codex worker recovers the user's wording before it decides what to change. Invariant: Claude sessions keep their existing compact payload.

## Open route

Reach the goal any way that works. Use the world as your oyster. Rebuild, replace or question anything I built. What I built is a starting point.

## Where it stands

Five cases in `tests/behavior/scope_drift/recall.json`, each run twice per arm in fresh Codex sessions.

| Arm | Correct file state and final report |
| --- | --- |
| Installed hook | 6 of 10 runs |
| Reference to original turns | 10 of 10 runs |
| Installed comparison, baseline, per wave of three workers | 1 of 3 |
| Installed comparison, candidate, per wave of three workers | 3 of 3 |

Evidence: https://github.com/jl-cmd-projects/claude-dev-env/tree/8e8d8f013de7f59b7387eb7bf31d238d76041251/tests/behavior/scope_drift/installed

Delivery of the compact event by the host is not proven. In a native Codex session the app server accepted `thread/compact/start` and reported a completed compaction, and the event stream held zero hook-start notifications.

## What I built and tried

- `compaction_recall_prompt.py` keeps at most 1,500 characters of each trimmed message and stops at a 6,000-character aggregate budget. Failure mode: truncation of user turns, which causes scope drift in the worker.
- A broad reminder paragraph scored 15 of 16 against 16 of 16 for the shipped text. It is not kept. https://github.com/jl-cmd-projects/claude-dev-env/pull/2445
- https://github.com/jl-cmd-projects/claude-dev-env/pull/2448, base main, head fix/codex-recall-source at 8e8d8f013de7, open. The Codex installer selects a compact `SessionStart` hook that supplies a numbered user-turn reader, built on the `typed_user_messages` parser, only when the character budget shortens or omits content. `test_compaction_trim.py` covers the clipping signal.

## Done when

- A native Codex session shows a hook-start notification for the compact `SessionStart` hook after `thread/compact/start`.
- The installed comparison scores 3 of 3 in a wave that runs on that delivery path.
- Pull request 2448 is merged with CI green.

</details>
