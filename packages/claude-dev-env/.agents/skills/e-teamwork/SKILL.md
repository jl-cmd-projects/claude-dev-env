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
   parameters exactly as typed. Add none the user did not type.
3. **Interview:** Ask what the user wants, and leave the build method to the
   team. Cover each topic in
   [the scoping interview](reference/scoping-interview.md), pick the execution
   path and the integrity mode, and write `request.md`.
4. **Approve:** Show `request.md` and get one approval. With `[skip-interview]`,
   or when the user said to not wait on them ("do not block"), fill each open
   topic with the safest default, list each default under Assumptions in
   `request.md`, and start without the approval.
5. **Append context:** The team starts with an empty history. Quote in
   `request.md` every earlier part of this conversation that the request
   refers to.

## Phase 2: autonomous execution

Spawn the Project Orchestrator as a background subagent. Pass it the path of
`request.md` and [the team workflow](reference/team-workflow.md). When the host
has no subagent tool, tell the user that a team needs subagent support, and
stop.

While it runs:

- **Progress:** Relay milestone changes from `progress.md` to the user, and
  answer status questions from that file.
- **Questions:** Pass an Orchestrator question to the user only when the answer
  changes scope. Pass the answer back to the active Orchestrator.
- **Steering:** Write a new user instruction into `request.md` under Changes,
  then tell the active Orchestrator to read it again.
- **Finish:** When the Orchestrator reports the last milestone done, spawn the
  Success Auditor. The Success Auditor passes before you tell the user the
  work is done. Name each item that failed its check.

## Reference

- [Scoping interview](reference/scoping-interview.md)
- [Team workflow](reference/team-workflow.md)
