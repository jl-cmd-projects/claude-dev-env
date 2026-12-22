# Execution plan for Open route

Write only the rows this task still needs, with enough detail to act without this skill. Completed work gets its verified outcome and no row.

## What the plan states

- **Where it runs:** the receiving app, local or hosted, and the tools each owner needs. When you know only the environment, name it and mark the app name unknown. State shared settings once and mark exceptions on their rows.
- **Each agent row:** owner and start trigger, exact model name or ID, exact effort setting, first proof, and verified finish, with a time target for both. A capability, a family name, a placeholder or "same as above" leaves the row unfinished.
- **The clock:** my hard deadlines, time zone, elapsed time and remaining budget, carried on from the first session. Label missing timing evidence unknown.
- **Waits:** review, publication and verification get rows too. Time to submit is separate from an external wait, which gets its next check time.
- **Each planned pull request:** its size target, scope and base.
- **Benchmarks:** both links and the cost sums below, even when you cannot open them.

Estimates start at dispatch and use measured runtimes where they exist. Longer work gets a check at 30, 60 and 90 minutes and every 30 minutes after. On a miss, look at the evidence within two minutes, update the forecast, then split, unblock or take over the stalled work while independent work keeps moving. Coverage and acceptance checks stay as they were.

## Pick the model and effort

Match each assignment to a capability. Keep the baseline independent of providers. The effort column is relative, so translate it to the settings the receiving app offers.

| Work | Capability needed | Effort | First proof / finish per item |
| --- | --- | --- | --- |
| Exact counts, diffs and test commands | Direct tools, no agent | None | 1 / 3 min |
| Extract fields with independent checks | Fast structured extraction with reliable schema adherence | Low | 2 / 5 min |
| Check a screen against a visible condition | Image understanding and browser control | Low | 3 / 8 min |
| Bounded edit with a decisive test | Focused code editing and test execution | Medium | 3 / 10 min |
| Diagnose, implement or independently review | Trace callers, reason about edge cases and verify behavior | High | 4 / 15 min |
| Resolve conflicting evidence across components | Synthesize multiple sources with enough context for dependencies | High | 5 / 20 min |
| Lead, integrate and settle high-risk decisions | Strong planning, tool use and judgment under uncertainty | High | 5 / 30 min |

1. **Sort the requirements.** Carry over what I asked for in the receiving session, my effort ceilings included, through retries and inheritance. Drop the departing session's own defaults. A handoff cannot switch a running lead.
2. **Read the destination's catalog:** its picker, model list or supplied configuration. Filter by effort support, context, input types, permissions, quotas and worker slots, and confirm that each worker reaches the same checkout, build and tools.
3. **Compare the pairs that fit** on the evidence below and one representative acceptance check. Hold quality, then maximize accepted results per hour, then minimize tokens per accepted result, counting review and retries. High-risk work goes to demonstrated reasoning. Work that can be checked independently can go to a faster worker.
4. **Write the exact pair on every row,** copied from the destination. For a fixed control, give its fixed value or say the app exposes none. Without direct access, use documented compatible choices, label them unverified and give the startup check. Settings are verified at dispatch, automatic routing included.

Keep work on the lead when delegation is unavailable or costs more than it saves. With one available pair and no workers, that pair goes on every row.
Parallel workers get disjoint work, their dependencies, a write boundary and the proof to return. There is one integrator, and an independent reviewer starts with a fresh context and the candidate diff.

When the record, the tools and current documentation name no compatible pair for remaining work, ask me once for the missing app or supported options before you pause any worker, and wait for the answer before you issue the handoff.
When a binding requirement conflicts with the catalog, name the required setting and leave that assignment blocked. Never silently substitute.
Before sending, check every assignment against the catalog, review and retry instructions included.

## Check the model evidence

When you recommend a model, include this procedure with both links. Use the connected browser and its signed-in tab when there is one, within five minutes of starting. Record source, UTC retrieval time, data date, benchmark version, model, effort and harness. Mark missing values unknown, label dated snapshots, and keep going with the local checks you may run.

1. [Artificial Analysis Models](https://artificialanalysis.ai/leaderboards/models): compare rows at the matching effort on Intelligence Index, USD per task, minutes per task, context window and input types. Then read the score that fits the work, such as Engineering and Frontier Code for edits, Terminal-Bench for shell work or MMMU-Pro for images. Map each part of the system to its task and local acceptance test. A general index does not show skill in this repository.
2. [Coding Agents](https://artificialanalysis.ai/agents/coding-agents): match model, effort and agent harness, and read solve rate, time and cost per task together. Keep CLI results apart from Desktop trials. Check tool access and quota locally.
3. Cost per intelligence point is the model's USD per task divided by the Intelligence Index on the same row, labelled a derived ratio. Estimated USD per solve is the agent's USD per task divided by its solve fraction (percent divided by 100). Divide only by positive values from the same suite, and never stand in token prices. Matched local trials decide the final choice.

## Pull requests

Name each one's purpose, head, base, proof, rollback and requested finish (open, merge or verify deployment). Target `main` unless instructed otherwise. Keep existing bases, approvals and holds, and raise a mismatch without silently retargeting. Dependent work starts after its parent merges into the target branch.

Each has one purpose and can merge, pass its checks and revert on its own. Aim for 100 changed lines including tests, look for a split above 400, and split first above 1,000. Explain any exception that cannot be split. Count additions plus deletions from the target merge base, leave out lockfiles and files marked `linguist-generated`, and count only edits for moves. The repository's own rules win. Verify the requested state on GitHub at the candidate head.
