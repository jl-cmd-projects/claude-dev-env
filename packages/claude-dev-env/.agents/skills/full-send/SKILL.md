---
name: full-send
description: >-
  Draft, upgrade, or audit fire-and-forget autonomous agent prompts designed to
  run end-to-end without user input until all applicable work is verified,
  pushed, and opened as a live PR, hardened through the 3-loop gauntlet judge
  gate to verified 10/10. Use when the user asks to write a prompt with
  full-send, turn a rough goal into an autonomous execution prompt, strip
  interactive blockers from an existing prompt, or audit and stress-test a
  prompt before handoff.
---

# Full Send

Turn a rough goal or existing prompt into an autonomous, fire-and-forget execution contract, then stress-test it through three independent 10/10 judge loops before delivery. Separate what good looks like (declarative target state) from how to deliver it unattended (silent inspection, autonomous assumption resolution, isolated execution, clean-room dual proof, and a live PR).

## When to Use

* The user wants a new prompt for an unattended or long-running agent task that must finish with an open PR.
* The user wants to strip autonomy blockers (interactive questions, per-diff approvals, manual escape hatches, push bans) from an existing prompt.
* The user wants to audit, harden, or judge-loop a prompt for missing guardrails, privacy redlines, anti-workaround rules, efficiency, or positive and negative verification proof.

## Core Invariants & Output Formatting

* Verbatim sources & precedence: Record the initial user message verbatim as `ORIGINAL_ASK` and any scoping turns verbatim as `SCOPE_TRANSCRIPT`. Explicit approved revisions override `ORIGINAL_ASK`; otherwise both apply in full.
* No intermediate leaks: Never show Draft 1, intermediate repaired drafts, or raw judge transcripts unless explicitly requested.
* Mandatory isolated subagent judges (NO simulated shortcuts): Whenever a delegation tool is available, launch a fresh, isolated subagent for every judge round across Loops 1, 2, and 3. Pass only that loop's clean Judge Packet. Never simulate judge loops in your own thoughts. Only if no delegation tool exists may you run a cold-judge pass, and you must disclose the simulated isolation on delivery.
* Never return before zero-edit 10/10: Keep iterating across Loops 1-3 until every loop exits with `SCORE == 10` (and `COMBINED_SCORE == 10` in Loop 3), gaps are `None`, and `REPAIRED_PROMPT` is `UNCHANGED`. On plateau, synthesize the remaining gaps and launch a new fresh judge without pausing.
* Plain-language delivery frame: Outside the code block, use everyday language with no filenames, paths, scripts, flags, env vars, or IDs. Keep bullets to one short line with bold lead-in labels and no Markdown tables.
* Single copy-ready code block (60-char wrap): Deliver `FINAL_PROMPT` in one outer fenced code block for one-click copy, hard-wrapped at 60 characters on word boundaries.

## Steps

1. Strip autonomy blockers and draft `CURRENT_PROMPT`: see [reference/strip-and-draft.md](reference/strip-and-draft.md).
2. Audit mode, when reviewing an existing prompt: see [reference/audit-mode.md](reference/audit-mode.md).
3. Shared judge loop engine (Loops 1-3): see [reference/judge-loop-engine.md](reference/judge-loop-engine.md).
4. Run the three judge loops: see [reference/judge-loops.md](reference/judge-loops.md).
5. Deliver `FINAL_PROMPT` only after all three loops return verified zero-edit 10/10: see [reference/deliver.md](reference/deliver.md).

## Gotchas

See [reference/gotchas.md](reference/gotchas.md) before delivering a prompt.
