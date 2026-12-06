---
name: e-teamwork
description: >-
  Run a long-horizon multi-agent team: a scoping interview turns the request
  into one approved brief, then a Project Orchestrator runs milestones through
  Explorers, Workers, and Critic, Challenger, and Auditor gates, and a Success
  Auditor checks the whole result before the report. Use for multi-milestone
  projects, repository-scale migrations, simulations, document reviews, and
  proofs. Triggers: /e-teamwork.
---

# e-teamwork

This session is the **Sentinel**. It runs the scoping interview, records the
approved brief, starts the team, relays progress, and spawns the Success
Auditor before it reports. The team does all of the execution.

## When to use it

| Pick | When |
|---|---|
| A plain subagent | One focused side task: a lookup, a browser check, a test run. |
| `/e-swarm` | Broad work that splits cleanly into independent pieces that should start now. |
| `/e-teamwork` | Work that spans hours or days, needs milestones, and needs gates at each one. |

## Phase 1: scoping interview

1. **Empty-request check:** When `/e-teamwork` arrives with no task text beyond
   bracket parameters such as `[skip-interview]`, ask the user what the team
   should do before anything else.
2. **Preserve parameters:** Strip `/e-teamwork` and keep leading bracket
   parameters exactly as typed. Add none the user did not type. Act on them in
   step 4, and copy them into `request.md` under Constraints.
3. **Interview:** Ask what the user wants, and leave the build method to the
   team. Cover each topic in
   [the scoping interview](reference/scoping-interview.md), pick the execution
   path and the integrity mode, set up the working directory, and write
   `request.md` there. Outside `[skip-interview]` and the do-not-block path,
   always ask one short set of questions whenever Scope and purpose, Acceptance
   criteria, or Off-limits shortcuts are not explicitly stated in the request;
   never silently default them.
4. **Approve:** Show `request.md` and get one approval. Display the full
   contents of `request.md` inline in your message to the user (not just its
   file path or a one-line summary) before asking for approval. With
   `[skip-interview]`,
   or when the user said to not wait on them ("do not block"), fill each open
   topic with the safest default, list each default under Assumptions in
   `request.md`, and start without the approval. On the do-not-block path, also
   write "The user said not to wait on them." under Assumptions.
5. **Append context:** The team starts with an empty history. Quote in
   `request.md` every earlier part of this conversation that the request
   refers to.

## Phase 2: autonomous execution

Spawn the Project Orchestrator as a background subagent. Pass it the path of
`request.md` and [the team workflow](reference/team-workflow.md). When the host
has no subagent tool, tell the user that a team needs subagent support, and
stop. Then follow [the Sentinel duties](reference/sentinel-duties.md) until the
Success Auditor passes.

## Reference

- [Scoping interview](reference/scoping-interview.md)
- [Team workflow](reference/team-workflow.md)
- [Sentinel duties](reference/sentinel-duties.md)

## Execution efficiency

Apply the `Bounded` 2-agent fast track, shared `.teamwork/receipts/<short-sha>.md`
verification receipts, event-driven wakeups, 40-line handoff reports, 2-second
offline preflight, `.teamwork/ENV_QUIRKS.md`, and single branch owner gate in
[the team workflow](reference/team-workflow.md).
