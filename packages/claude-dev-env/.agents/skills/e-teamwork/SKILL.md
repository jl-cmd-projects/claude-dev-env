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
   contents of `request.md` inline in your message to the user before asking
   for approval. With `[skip-interview]`,
   or when the user said to not wait on them ("do not block"), fill each open
   topic with the safest default, list each default under Assumptions in
   `request.md`, and start without the approval. On the do-not-block path, also
   write "The user said not to wait on them." under Assumptions.
5. **Append context:** The team starts with an empty history. Quote in
   `request.md` every earlier part of this conversation that the request
   refers to.

## Phase 2: autonomous execution

1. **Seats:** On a host with a session-start tool, the Project Orchestrator and
   each Worker run as visible sessions the user can open and message, in
   [the session spawn format](reference/session-spawn-format.md). On Claude
   desktop the tool is `mcp__ccd_session__start_session`; load it with
   ToolSearch query `select:mcp__ccd_session__start_session`. Explorers and the
   Critic, Challenger, Auditor, and Verifier-Challenger gates run as background
   subagents inside the Orchestrator session. The Success Auditor runs as a
   background subagent of the Sentinel.
2. **Build the call:** Write the part files that
   [Starting seats](reference/team-workflow.md#starting-seats) lists, then run
   `python "${CLAUDE_SKILL_DIR}/scripts/session_spawn.py" build --role orchestrator ...`.
   Pass `--worker-md` with the absolute path of the pstack plugin's
   `skills/poteto-mode/worker.md` when that plugin is installed, and leave it
   out otherwise. It prints the session-start JSON, or one line per defect and
   exit 1. Save the call with `--out <path>`, which writes UTF-8 whatever the locale.
   Write a bold title line and one sentence on what the session will
   do, then pass the printed JSON to the session-start tool unchanged.
3. **Link and follow:** Link the returned session as `[title](#local_...)` in
   chat. Send follow-ups by session id. `wake_when_done` continues you at each
   session's end-of-turn note, which makes polling unnecessary.
4. **Fallback:** On any other host, or when the tool refuses, start the
   Orchestrator as a background subagent with the brief that
   `session_spawn.py brief <call.json>` prints: the `worker.md` line when the `prompt` starts with one, then the `background` text, then the rest of the `prompt`.
   When the host has no subagent tool either, tell the user that a team needs
   session or subagent support, and stop.

Then follow [the Sentinel duties](reference/sentinel-duties.md) until the
Success Auditor passes.

## Reference

- [Scoping interview](reference/scoping-interview.md)
- [Team workflow](reference/team-workflow.md)
- [Sentinel duties](reference/sentinel-duties.md)
- [Session spawn format](reference/session-spawn-format.md)

## Layout

| File | What it holds |
|---|---|
| `reference/session-spawn-format.md` | Which seat is a session, the call's fields, the brief's nine parts, and the fallback |
| `scripts/session_spawn.py` | `build` prints one seat's session-start JSON, or writes it to `--out`; `check` lists each defect in one; `brief` prints the fallback subagent brief |
| `scripts/session_spawn_constants/config/constants.py` | Field values, brief headings, limits, and defect lines |
| `scripts/test_session_spawn.py` | Runs `check` against one defect at a time in a built call |
| `test_e_teamwork_skill_contract.py` | Checks the skill text names every role, path, mode, and spawn rule |

## Execution efficiency

Apply the `Bounded` 2-agent fast track, shared `.teamwork/receipts/<short-sha>.md`
verification receipts, event-driven wakeups, 40-line handoff reports, 2-second
offline preflight, `.teamwork/ENV_QUIRKS.md`, and single branch owner gate in
[the team workflow](reference/team-workflow.md).
