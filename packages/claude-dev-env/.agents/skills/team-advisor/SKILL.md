---
name: team-advisor
description: Bind one advisor for a requested second opinion.
---

Use the [host protocol](../../../_shared/advisor/advisor-protocol.md) and [consult guide](../../../docs/references/advisor-tool.md). Include `## Working principles` verbatim from `~/.claude/_shared/prompt-principles/principles.md` in each advisor charter and executor spawn prompt. The session owns decisions and tool actions. Keep one binding. Report failed binds or invalid replies.

Built-in `advisor()` forwards the whole transcript. Otherwise use the [consult format](../../../_shared/advisor/reference/consult-format.md), then send only changed evidence. For [third-party hosts](../../../_shared/advisor/reference/third-party-bind.md) use the [Astra helper](../../../_shared/advisor/reference/astra-rung.md) with the charter on stdin.

In `model-tier-run.json` keep a reference gap and bind status separate. On Codex record `selected_tier: Astra` and `reply_path: native` after successful validation, with advisor flag availability.
Mark `fallback_kind: broken` only when the selected bind or reply path fails. Record the selected tier, fallback reason, and reply path together.
Record first, recovery and completion consults with changed evidence, validation, unresolved risks, and report-back status.
