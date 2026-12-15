# Execution plan for Open route

Write only the rows needed to finish this task. Include enough detail to act without access to this skill. For completed work, give the verified outcome and omit empty assignments.

Name the receiving app, local or hosted environment and tools each owner needs in the handoff. When only an environment description is known, use it and mark the app name unknown. State shared settings once and mark exceptions on the affected rows.

Give every agent assignment its owner, exact model name or ID, exact effort setting, first proof and finish. Resolve these before writing. A capability, family, placeholder or "same as above" leaves the assignment incomplete. Include both benchmark links and the cost calculations even when access is unavailable. For each planned PR include a size target, scope and base.

## Time and ownership

Carry my hard deadlines, time zone, elapsed time and remaining budget forward. Preserve the original clock across sessions. Label missing timing evidence unknown. Give each remaining item a start trigger, owner, first checkable result and verified finish with time targets for both. Include review, publication and verification. Separate time to submit from an external wait and give the next check time.

Start new estimates at dispatch. Prefer measured runtimes. For longer work, check progress at 30, 60 and 90 minutes and every 30 minutes thereafter. On a miss, inspect evidence within two minutes, update the forecast and split, unblock or take over stalled work. Keep independent work moving. Preserve coverage and the original acceptance checks.

## Select models for the receiving environment

Use capabilities to choose. Keep the baseline independent of providers. For each assignment, match the work to the capabilities below. The effort column describes relative reasoning needs. Translate it to the receiving app's supported settings.

| Work | Capability needed | Effort | First proof / finish per item |
| --- | --- | --- | --- |
| Exact counts, diffs and test commands | Direct tools, no agent | None | 1 / 3 min |
| Extract fields with independent checks | Fast structured extraction with reliable schema adherence | Low | 2 / 5 min |
| Check a screen against a visible condition | Image understanding and browser control | Low | 3 / 8 min |
| Bounded edit with a decisive test | Focused code editing and test execution | Medium | 3 / 10 min |
| Diagnose, implement or independently review | Trace callers, reason about edge cases and verify behavior | High | 4 / 15 min |
| Resolve conflicting evidence across components | Synthesize multiple sources with enough context for dependencies | High | 5 / 20 min |
| Lead, integrate and settle high-risk decisions | Strong planning, tool use and judgment under uncertainty | High | 5 / 30 min |

1. Separate my explicit requirements for the receiving session from the departing session's local defaults. Carry my task choices and effort ceilings through retries and inheritance. A handoff cannot switch a running lead.
2. Check the receiving app's current picker, model list or supplied configuration. Filter by effort support, context, modalities, permissions, quotas and worker slots. Confirm local or hosted access to the same checkout, build and tools. Keep work on the lead when delegation is unavailable or costs more than it saves.
3. Compare eligible pairs using the evidence below and a representative acceptance check. Preserve quality, maximize accepted results per hour, then minimize tokens per accepted result. Count review and retries. For high-risk work favor demonstrated reasoning and reliability. Use a faster worker when its output can be checked independently.
4. Write the selected pair on every agent row. Copy exact labels from the destination. For a fixed control, state its fixed value or that the app exposes no effort control. When direct access is missing, use documented compatible choices, label them unverified and give the startup check. Verify effective settings at dispatch, including automatic routing.

If remaining work needs an agent and the record, available tools and current documentation cannot identify a compatible pair, ask once for the missing destination app or supported model and effort options. Ask before you pause workers or stop jobs, and keep them running while you wait. Wait for that answer before issuing the handoff. Missing benchmark scores alone never require a question.

Before sending, check every assignment against the destination catalog, including review and retry instructions outside the table. Discard source-only defaults. With one available pair and no workers, repeat that exact pair on every agent row and keep work on the lead. If a binding requirement conflicts with the catalog, flag the conflict, name the required setting and leave that assignment blocked. Never silently substitute.

Parallelize disjoint work only. Give each worker its dependencies, write boundary and proof to return. Keep one integrator. Give independent review a fresh context and the candidate diff.

## Check the model evidence

When recommending models, include a compact refresh procedure with both links. Use the connected browser and the signed-in tab when available. Check within five minutes of starting. Record source, UTC retrieval time, data date, benchmark version, model, effort and harness. Mark inaccessible or missing values unknown. Label dated snapshots and keep going with permitted local checks.

1. In [Artificial Analysis Models](https://artificialanalysis.ai/leaderboards/models), compare matching effort rows. Open model details for Intelligence Index, USD per task, minutes per task, context window and input modalities. Check relevant capability and evaluation scores, such as Engineering and Frontier Code for edits, Terminal-Bench for shell work or MMMU-Pro for images. Map each subsystem to its task and local acceptance test. A general index cannot establish repository-specific skill.
2. In [Coding Agents](https://artificialanalysis.ai/agents/coding-agents), match model, effort and agent harness. Read solve rate, time and cost per task together. Keep CLI results separate from Desktop trials. Check tool access and quota locally.
3. For cost per intelligence point, divide model benchmark USD/task by the positive Intelligence Index from the same row. Label this a derived ratio. For estimated USD per solve, divide the agent row's USD/task by its positive solve fraction (percent divided by 100). Never mix suites or substitute token prices. Prefer matched local trials for the final choice.

## Pull requests

For repository changes, name each PR's purpose, head, base, proof, rollback and requested finish (open, merge or verify deployment). Target `main` unless instructed otherwise. Preserve existing bases, approvals and holds. Raise a mismatch without silently retargeting. Start dependent work after its parent merges into the target branch.

Give each PR one purpose that can merge, pass its checks and revert independently. Aim for 100 changed lines including tests. Above 400, look for a split. Above 1,000, split first. Explain any indivisible exception. Count additions plus deletions from the target merge base, excluding lockfiles and files marked `linguist-generated`. Count only edits for moves. Follow repository rules. Verify the requested state on GitHub at the candidate head.
