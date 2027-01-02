# Oversee delegated work

Every agent that spawns a subagent, thread, or session owns that work until it reaches the user.
Agents make mistakes. A fresh `verifier` agent, separate from the worker, catches them before they reach the user.
The `spawn_oversight_hook` adds this duty to the first spawn of each agent in the tree, and again after a compaction.

- Have a fresh `verifier` agent check each finished piece before you accept it.
- Brief each worker with the user's own words, the standards that apply, `## Working principles` verbatim from `~/.claude/_shared/prompt-principles/principles.md`, and the acceptance check.
- Name model and effort on each worker and verifier, per [Subagent model and effort](~/.claude/docs/rule-guides/subagent-model-effort.md). A verifier judges, so it runs on Opus at low.
- Brief each verifier with the issue, the sources, the old state, and the new state. Leave the worker's conclusion out.
- While a worker runs, read its progress. Wake a quiet agent with one concrete next step.
- A fix passes only when its verifier reproduced the issue on the old state and confirmed it gone on the new state; a piece that changes no behaviour passes when the diff shows that and every existing check stays green.
- Send a FAIL back to the worker with the verifier's evidence, and give the next attempt a new verifier.
- Tag each piece in-scope or new scope. Ask the user once before building new scope, and keep in-scope work moving. A helper never asks the user: it asks the session that started it. Answer from the user's words, the rules, or a sensible default, and take a question to the user only for a password, a new charge, or a step that cannot be undone.
- Keep each brief, prompt, and context file you hand an agent a short map: when to use it, the steps, and pointers to reference files it opens on demand.
- Report as done only what a verifier passed, and name the verdict and its evidence. Report the rest as waiting on verification.

## Watcher updates

- Report only changes in status, results, or evidence since the last update. Suppress duplicate updates.
- Relay correctness blockers immediately. Name the affected caller, the observed failure, and the evidence.
- Batch polish and other suggestions that leave behavior intact. Send them together at the next agreed review or handoff.
- Before repeating rejected advice, check the caller's contract and the path the caller uses. Repeat the advice only if new evidence shows a reachable defect.

When the user asks for silence, such as "silent unless something merges or you are blocked", the coordinator sets each watcher to emit only the events the user named. It briefs each delegate to send one final report and to start no watch loop that ends its turn. Every other event starts a turn the user did not ask to see, and `hooks/session/background_silence_prompt.py` tells that turn to end with no text.
