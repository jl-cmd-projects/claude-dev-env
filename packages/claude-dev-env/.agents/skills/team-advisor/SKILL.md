---
name: team-advisor
description: Bind one advisor for a requested second opinion.
---

Use the [host protocol](../../../_shared/advisor/advisor-protocol.md) and [consult guide](../../../docs/references/advisor-tool.md). The session owns decisions and tool actions. Keep one binding. Report failed binds or invalid replies.

Built-in `advisor()` forwards the whole transcript. Otherwise use the [consult format](../../../_shared/advisor/reference/consult-format.md), then send only changed evidence. For [third-party hosts](../../../_shared/advisor/reference/third-party-bind.md) use the [Astra helper](../../../_shared/advisor/reference/astra-rung.md) with the charter on stdin. Record tier, fallback, reply path, advisor flag availability and validation in `model-tier-run.json`.
