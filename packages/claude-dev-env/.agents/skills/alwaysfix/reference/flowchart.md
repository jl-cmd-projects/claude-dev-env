# Flowchart

Each box is a step of [the loop](../SKILL.md#the-loop).

```mermaid
%%{init: {"themeVariables": {"fontSize": "13px"}, "flowchart": {"wrappingWidth": 260, "padding": 6, "nodeSpacing": 24, "rankSpacing": 22, "diagramPadding": 4}}}%%
flowchart TD
  A[Job runs and is watched] --> B{Something went wrong?}
  B -- no --> A
  B -- yes --> C[Pause safely and look at the proof]
  C --> D[Find the root cause]
  D --> E[Write a whole-job test that fails, then the fix]
  E --> F[Try the fix on the live job, or in the offline proof the repository requires]
  F --> G{Works there?}
  G -- no --> D
  G -- yes --> H[Fix reviewed and merged]
  H --> A
  classDef step fill:#dbeafe,color:#1e3a8a
  classDef ask fill:#ede9fe,color:#4c1d95
  classDef done fill:#dcfce7,color:#14532d
  class A,C,D,E,F step
  class B,G ask
  class H done
```
