---
paths:
  - "**/*.py"
  - "**/*.mjs"
  - "**/*.js"
  - "**/*.ts"
  - "**/*.ps1"
---

# Failure Blast Radius

**When this applies:** Batch code that processes assets, rows, accounts, messages, or files where one member can fail while the others are fine.

Every raise reached through per-member work names what stops. A type ending in `RunFatal` stops the whole run. A type ending in `ItemBlocked` stops one member, and the batch carries on. Define `RunFatal` outside the `ItemBlocked` branch, and put the `try`/`except` inside the loop body with the `RunFatal` re-raise first.

Four failures end a run: the source bytes changed, a provenance or digest mismatch, authentication is required, or a runtime crash such as `TypeError`. Park every other failure with its log and evidence, and move on. The batch always reaches a deliverable. Read the evidence before you name a cause, and rule out each cause with evidence before the next. Change no member by hand. Each cause lands as a pull request whose end-to-end test fails on the old code, runs live, and merges; the parked members then run again through the job. Three members parked with the same signature share one cause. The closing report gives every issue one line with how it ended and its pull request.

**Enforcement:** `code_rules_blast_radius.py`, which the staged policy lint runs through `code_rules_enforcer.py` under its `code-rules` rule. CI runs it against the merge base.

**Full text:** [guide](../docs/rule-guides/failure-blast-radius.md), with the boundary example and the Codex excerpt.
